'''A camera that runs in a process of its own.'''
import contextlib
import logging
import queue
import socket
import subprocess
import sys
import threading
from collections.abc import Iterable
from multiprocessing.connection import Connection
from multiprocessing.shared_memory import SharedMemory

import numpy as np
from qtpy import QtCore

from QVideo.lib.remote.protocol import DTYPES, EVENT, HEADER, NOTICE, REPLY
from QVideo.lib.errors import CameraError
from QVideo.lib.qcamera import QCamera

logger = logging.getLogger(__name__)

__all__ = ['QRemoteCamera']

PTYPES = {'bool': bool, 'int': int, 'float': float, 'str': str}


class QRemoteCamera(QCamera):

    '''Proxy for a camera that runs in a process of its own.

    Another process opens the camera of the backend *key*, reads its
    frames and holds whatever the vendor's library holds, such as the
    interpreter lock.  This object looks like the camera: it has its
    properties and methods, and it is a :class:`~QVideo.lib.qcamera.QCamera`,
    so a
    :class:`~QVideo.lib.qvideosource` and a
    :class:`~QVideo.lib.qcameratree` use it as they use any other.
    Reading a frame waits on a socket, which does not hold the interpreter.

    **Frames.**  A read returns the newest frame.  If the program is slower
    than the camera, the frames in between are lost: the worker never waits
    for the program.  (A camera in the program hands over the frames of its
    driver's queue, late.)  A read that finds no frame within :attr:`TIMEOUT`
    returns ``(False, None)``.

    **Settings.**  A property is read and written in the worker, and the call
    waits for the answer, which waits for the frame that the worker is reading.
    A failure in the worker raises
    :exc:`~QVideo.lib.errors.CameraError` here, with its message.

    **When the worker goes.**  A worker that ends (the vendor's library
    crashed, or the process was killed) makes every request raise
    :exc:`~QVideo.lib.errors.CameraError`, and the next read makes the camera
    lost, as it does for a camera in the program: the camera closes and emits
    ``lost`` with the reason, and the program goes on.  A failure of the
    worker to read a frame is logged here, with its message, at most once a
    second.

    **What the camera must offer.**  The backend runs in the worker as it runs
    in the program, but what crosses the process is plain data: the type of a
    property must be ``bool``, ``int``, ``float`` or ``str`` and its metadata
    must be picklable, a frame is ``uint8`` or ``uint16``, gray or color, and
    the calls that a tree makes of a GenICam camera (``nodeTree``,
    ``hasNode``, ``states``) are forwarded when the camera has them.  The
    camera is made without a ``QApplication``.  The protocol is in
    :mod:`QVideo.lib.remote.protocol`.

    It is available on macOS and Linux.  On Windows opening it raises
    :exc:`~QVideo.lib.errors.CameraError`.

    Parameters
    ----------
    key : str
        Key of the backend in ``QVideo.cameras.chooser.BACKENDS`` (``'flir'``
        names the Flir backend), or ``'module:Class'`` for a camera class that
        is not in the table.
    cameraID : int
        Index of the camera.  Default: ``0``.
    python : str, optional
        Interpreter of the worker, which must have QVideo.  Default: this one.
    only : list of str, optional
        Names of the properties to offer.  Default: all of them.

    Raises
    ------
    QVideo.lib.errors.CameraError
        If the worker does not open the camera within :attr:`OPENING`
        seconds, or ends first, or says that it cannot (no camera, no
        producer), or on Windows.
    '''

    #: How long to wait for a frame before :meth:`read` returns [s].
    TIMEOUT = 0.1
    #: How long to wait for the worker to open the camera [s].
    OPENING = 30.
    #: How long to wait for the listener to end after the worker [s].
    LISTENING = 2.

    #: None: the worker is the authority on the shape and announces it
    #: (:meth:`_changed`), and reading the shape here would take round trips.
    shapeProperties = ()

    def __init__(self, key: str, *args,
                 cameraID: int = 0,
                 python: str | None = None,
                 only: list[str] | None = None,
                 **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._key = key
        self._cameraID = cameraID
        self._python = python or sys.executable
        self._only = only
        self._process: subprocess.Popen | None = None
        self._rpc: Connection | None = None
        self._frames: socket.socket | None = None
        self._lock = threading.RLock()
        self._replies: queue.Queue = queue.Queue()
        self._reader: threading.Thread | None = None
        self._ended = False
        self._closing = False
        self._opened = False
        self._events = {'error': self._onError, 'changes': self._onChanges,
                        'properties': self._registerProperties,
                        'shape': self._changed, 'lost': self._onLost}
        self._shapeLock = threading.Lock()
        self._ring: SharedMemory | None = None
        self._generation = -1
        self._capacity = 0
        self._remoteName = 'QRemoteCamera'
        self._shape = (0, 0)
        self._lostReason: str | None = None
        self.open()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def _initialize(self) -> bool:
        '''Start the worker, wait for it to open the camera and copy its
        properties and methods.'''
        if sys.platform == 'win32':
            raise CameraError('A camera in a process of its own is not '
                               'available on Windows yet')
        self._ended = self._closing = self._opened = False
        self._replies = queue.Queue()
        rpc, theirRpc = socket.socketpair()
        frames, theirFrames = socket.socketpair(socket.AF_UNIX,
                                                socket.SOCK_DGRAM)
        command = [self._python, '-m', 'QVideo.lib.remote',
                   self._key, str(self._cameraID),
                   str(theirRpc.fileno()), str(theirFrames.fileno())]
        self._process = subprocess.Popen(
            command, pass_fds=[theirRpc.fileno(), theirFrames.fileno()])
        theirRpc.close()
        theirFrames.close()
        self._rpc = Connection(rpc.detach())
        frames.settimeout(self.TIMEOUT)
        self._frames = frames
        self._reader = threading.Thread(target=self._listen,
                                        args=(self._rpc, self._replies),
                                        daemon=True)
        self._reader.start()
        try:
            ok, message = self._receive(self.OPENING)
        except queue.Empty:
            ok, message = False, 'it did not answer'
        except EOFError:
            ok, message = False, 'the worker died'
        if not ok:
            self._kill()
            self._release()
            raise CameraError(f'Cannot open the {self._key} camera: '
                               f'{message}')
        self._opened = True
        self._register(self._call('describe'))
        self._shape = tuple(self._call('shape'))
        return True

    def _register(self, description: dict) -> None:
        self._remoteName = description['name']
        self._modelName = description['modelName']
        self.aliases = description['aliases']
        self._registerProperties(description['properties'])
        for name in description['methods']:
            self.registerMethod(name, self._executor(name))

    def _registerProperties(self, properties: dict[str, dict]) -> None:
        '''Register *properties* as the worker describes them.

        It describes all of them at first, and later, in an event, those that
        another setting has locked, unlocked or given another range.
        '''
        for name, spec in properties.items():
            if self._only is not None and name not in self._only:
                continue
            setter = (self._setter(name) if spec['writable'] else None)
            self.registerProperty(name,
                                  getter=self._getter(name),
                                  setter=setter,
                                  ptype=PTYPES[spec['ptype']],
                                  **spec['meta'])

    def _getter(self, name: str):
        return lambda: self._call('get', name)

    def _setter(self, name: str):
        def setter(value):
            self._changed(self._call('set', name, value))
        return setter

    def _executor(self, name: str):
        def execute():
            self._call('execute', name)
            self._changed(self._call('shape'))
        return execute

    def _deinitialize(self) -> None:
        self._closing = True            # the end of the worker is expected
        with contextlib.suppress(CameraError, EOFError, OSError):
            self._call('close')
        process = self._process
        if process is not None:
            try:
                process.wait(10.)
            except subprocess.TimeoutExpired:
                self._kill()
        self._release()

    def _kill(self) -> None:
        if self._process is not None and self._process.poll() is None:
            self._process.kill()
            self._process.wait()

    def _release(self) -> None:
        if self._reader is not None:    # it ends when the worker has gone
            self._reader.join(self.LISTENING)
            self._reader = None
        if self._ring is not None:
            self._ring.close()
            self._ring = None
        for end in (self._rpc, self._frames):
            if end is not None:
                end.close()
        self._rpc = self._frames = None
        self._process = None
        self._generation = -1       # the next worker makes a ring of its own
        self._lostReason = None

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------

    def _call(self, op: str, *args):
        '''Ask the worker to do *op* and return what it answers.'''
        try:
            with self._lock:
                if self._ended or self._rpc is None:
                    raise EOFError
                self._rpc.send((op, args))
                ok, value = self._receive()
        except (EOFError, OSError) as ex:
            raise CameraError(f'The {self._key} camera process '
                               f'has ended ({op})') from ex
        if not ok:
            raise CameraError(f'{self._remoteName}.{op}: {value}')
        return value

    def _receive(self, timeout: float | None = None) -> tuple:
        '''Return the next answer of the worker as ``(ok, value)``.

        Raises
        ------
        queue.Empty
            If *timeout* passes first.
        EOFError
            If the worker has gone.
        '''
        reply = self._replies.get(timeout=timeout)
        if reply is None:
            raise EOFError
        return reply

    def _listen(self, rpc: Connection, replies: queue.Queue) -> None:
        '''Sort what the worker sends until it goes.

        An answer waits in *replies* for the request that asked for it.
        An event is handled here, in this thread.
        '''
        while True:
            try:
                tag, *message = rpc.recv()
            except (EOFError, OSError):
                break
            if tag == REPLY:
                replies.put(message)
            elif tag == EVENT:
                self._handle(*message)
            else:
                logger.warning(f'The {self._key} camera process sent {tag}')
        self._ended = True
        replies.put(None)               # wake the request that waits
        self._gone()

    def _handle(self, kind: str, payload) -> None:
        '''Pass an event of the worker to the method that handles *kind*.'''
        handler = self._events.get(kind)
        if handler is None:
            logger.warning(f'The {self._key} camera process sent '
                           f'the event {kind}')
            return
        try:
            handler(payload)
        except Exception:
            logger.exception(f'Handling the event {kind} failed')

    def _onChanges(self, values: dict) -> None:
        '''Pass on the properties that the camera changed by itself.'''
        self.propertiesChanged.emit(values)

    def _onLost(self, reason: str) -> None:
        '''Remember that the camera of the worker has gone.

        The next read says so (``_deviceLost``), in the thread that reads,
        as a camera that is not remote does.
        '''
        self._lostReason = reason

    def _onError(self, message: str) -> None:
        logger.error(f'{self._remoteName}: {message}')

    def _gone(self) -> None:
        '''Say so, once, if an open camera's worker ended unasked.

        A worker that never opened its camera is not a loss: opening fails
        with its own message.  Neither is the end that :meth:`close` asks for.
        '''
        process = self._process
        if self._closing or not self._opened or process is None:
            return
        try:
            code = process.wait(self.LISTENING)
        except subprocess.TimeoutExpired:
            code = 'not known'
        self._lostReason = f'the camera process ended with code {code}'
        logger.error(f'The {self._key} camera process ended '
                     f'with code {code}')

    def _changed(self, shape) -> None:
        '''Announce a shape that the worker reported, if it is new.

        The worker is the authority: it reports the shape in the answer to
        a request and, whoever changed the shape (a request, or the camera
        itself), in a ``shape`` event ahead of the first frame of the new
        shape.  The shape of a frame that the proxy reads is not: frames of
        the old shape are still on their way for a while after a change.
        The listener thread and the caller of a request both come here.
        '''
        shape = tuple(shape)
        with self._shapeLock:
            if shape == self._shape:
                return
            self._shape = shape
        self.shapeChanged.emit(QtCore.QSize(*shape))

    @property
    def name(self) -> str:
        '''Name of the class of the camera in the worker.'''
        return self._remoteName

    def state(self, names: Iterable[str] | None = None
              ) -> dict[str, QCamera.PropertyValue]:
        '''Return the values of the properties, read in one request.'''
        if not self._isOpen:
            return {}
        if names is not None and not isinstance(names, str):
            names = list(names)         # a str is refused by the camera
        return self._call('state', names)

    @QCamera.settings.setter
    def settings(self, settings: QCamera.Settings) -> None:
        self._changed(self._call('apply', settings))
        for name in settings:
            self.propertySet.emit(self._canonical(name))

    @QtCore.Slot(str, object)
    def set(self, key: str, value: QCamera.PropertyValue) -> None:
        '''Set a property in the worker.

        One that is locked is looked at again first: the camera may have
        unlocked it on its own (an automatic exposure that ends).
        '''
        if self._isOpen and self._isLocked(key):
            self.state([self._canonical(key)])
        super().set(key, value)

    def nodeTree(self) -> dict:
        '''Return the node map of the camera as plain data.'''
        return self._call('nodeTree')

    def hasNode(self, name: str) -> bool:
        '''Return ``True`` if the camera has the node *name*.'''
        return self._call('hasNode', name)

    def watch(self, names) -> None:
        '''Name the nodes whose changes on their own are wanted.

        The worker's camera reports them (``propertiesChanged``), and the
        proxy emits the same signal.
        '''
        self._call('watch', list(names))

    def nodeState(self, names) -> dict:
        '''Return the states of the nodes *names*, read in one request,
        which waits for the frame in progress.'''
        return self._call('nodeState', list(names))

    @property
    def actualFps(self) -> float:
        '''Frame rate that the camera delivers [frames per second].'''
        return self._call('actualFps')

    # ------------------------------------------------------------------
    # Frames
    # ------------------------------------------------------------------

    def saferead(self) -> QCamera.CameraData:
        '''Read the newest frame; see :meth:`read`.'''
        return self.read()

    def read(self) -> QCamera.CameraData:
        '''Wait for a frame and return the newest one.

        The frames that came while the program was busy are skipped.

        Returns
        -------
        ok, frame
            ``(True, frame)``, or ``(False, None)`` if no frame comes within
            :attr:`TIMEOUT` (so that the caller can look at whether it should
            go on), if the worker overwrote the frame before it was copied,
            or if the camera is lost.  A read after the worker has ended makes
            the camera lost.
        '''
        reason = self._lostReason
        if reason is not None:          # the worker says it, or has ended
            self._deviceLost(reason)
            return False, None
        if self._frames is None:
            return False, None
        try:
            notice = self._frames.recv(NOTICE.size)
        except OSError:                     # timed out, or the worker went
            return False, None
        self._frames.settimeout(0.)         # skip to the newest
        try:
            while True:
                try:
                    notice = self._frames.recv(NOTICE.size)
                except OSError:
                    break
        finally:
            self._frames.settimeout(self.TIMEOUT)
        return self._copy(*NOTICE.unpack(notice))

    def _copy(self, number, generation, slot, h, w, channels, code,
              stamp, black, white) -> QCamera.CameraData:
        '''Copy the frame that a notice announces out of the ring.

        Returns ``(False, None)`` if the worker has gone, or has
        overwritten the frame, or replaced the ring, before the copy was done.
        '''
        ring = self._ring
        if ring is None or generation != self._generation:
            try:
                name, capacity, current = self._call('ring')
                attached = _attach(name)
            except CameraError as ex:      # the worker has gone
                logger.warning(f'No ring for the frame: {ex}')
                return False, None
            except FileNotFoundError:   # replaced by a larger one already
                return False, None
            if ring is not None:
                ring.close()
            ring = self._ring = attached
            self._capacity, self._generation = capacity, current
        shape = (h, w, channels) if channels else (h, w)
        start = slot * self._capacity
        header = np.ndarray(1, np.uint64, ring.buf, start)
        frame = np.ndarray(shape, DTYPES[code], ring.buf,
                           start + HEADER).copy()
        if header[0] != number:             # overwritten while we copied
            return False, None
        self.hardwareTimestamp = None if np.isnan(stamp) else stamp
        self.levels = None if np.isnan(black) else (black, white)
        return True, frame

    def __del__(self) -> None:
        with contextlib.suppress(Exception):
            self.close()


def _attach(name: str) -> SharedMemory:
    '''Attach to the ring of the worker, which unlinks it.'''
    try:
        return SharedMemory(name=name, track=False)  # pyright: ignore[reportCallIssue]
    except TypeError:                       # before Python 3.13
        ring = SharedMemory(name=name)
        from multiprocessing import resource_tracker
        resource_tracker.unregister(
            ring._name, 'shared_memory')  # pyright: ignore[reportAttributeAccessIssue]
        return ring
