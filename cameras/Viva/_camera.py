'''GenICam cameras and sources, driven through viva-genicam.'''
from collections.abc import Iterable
from contextlib import suppress
from functools import partial
import logging
import re
import time
from QVideo.lib import QCamera
from QVideo.lib.errors import DeviceError
from typing import ClassVar

try:
    import viva_genicam as vg
except (ImportError, ModuleNotFoundError) as exc:
    raise ImportError(
        f"QVivaCamera could not import 'viva_genicam': {exc}\n"
        '\tInstall it with: pip install "QVideo[genicam]"') from exc


logger = logging.getLogger(__name__)


__all__ = ['QVivaCamera']

#: The feature kinds that become properties: the Python type of each, and
#: the camera calls that read and write it.
_KINDS = {'Integer': (int, 'integer'),
          'IntConverter': (int, 'integer'),
          'Float': (float, 'float'),
          'Converter': (float, 'float'),
          'Boolean': (bool, 'bool'),
          'Enumeration': (str, 'enum'),
          'StringReg': (str, 'string')}


#: The visibilities of GenICam for features that a user may see.
_LEVELS = ('Beginner', 'Expert', 'Guru')

_DEEP_FORMAT = re.compile(r'(?:Mono|Bayer[A-Z]{2})(\d+)')


def _pixelLevels(pixelFormat: str | None) -> tuple[int, int] | None:
    '''Return the levels of the pixel format, ``None`` if it fills its type.

    A format of more than 8 and fewer than 16 bits (``Mono12``,
    ``Mono10p``, ``BayerRG12Packed``) is delivered as counts, right
    justified in ``uint16``: ``Mono12`` has levels ``(0, 4095)``.
    '''
    match = _DEEP_FORMAT.match(str(pixelFormat))
    bits = int(match[1]) if match else 8
    return (0, 2**bits - 1) if 8 < bits < 16 else None


class QVivaCamera(QCamera):

    '''GenICam camera on USB3 Vision or GigE Vision, via viva-genicam.

    `viva-genicam <https://github.com/VitalyVorobyev/viva-genicam>`_ is a
    GenICam stack written in Rust.  It speaks the camera's protocol
    itself, so it needs no GenTL producer and no vendor SDK, and it
    releases the interpreter lock while it waits for a frame, so the
    interface of a program stays responsive while the camera streams.

    The camera opens USB3 Vision devices first and GigE Vision devices
    after them; *cameraID* indexes that list.  Every feature in the
    categories of the camera's node map that can be read becomes a property,
    and every command a method.

    Requires the ``viva-genicam`` package (``pip install "QVideo[genicam]"``).

    Parameters
    ----------
    cameraID : int
        Index of the camera to open.  Default: ``0``.
    *args :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    **kwargs :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    '''

    #: How long :meth:`read` waits for a frame [ms].
    timeout = 1000

    #: SFNC nodes behind the lowercase names that every camera shares, in
    #: order of preference.
    _ALIAS_NODES: ClassVar[dict[str, tuple[str, ...]]] = {'width': ('Width',),
                    'height': ('Height',),
                    'fps': ('AcquisitionFrameRate',
                            'AcquisitionFrameRateAbs')}

    #: Nodes that report the frame rate that the camera delivers, in order
    #: of preference.
    _ACTUAL_FPS_NODES = ('AcquisitionResultingFrameRate',
                         'ResultingFrameRateAbs',
                         'ResultingFrameRate')

    def __init__(self, *args, cameraID: int = 0, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._cameraID = cameraID
        self._device: vg.Camera | None = None
        self._stream: vg.FrameStream | None = None
        self._kinds: dict[str, str] = {}
        #: The features that the camera has but does not offer now.
        self._absent: set[str] = set()
        self._streamLocked: set[str] = set()
        self._armed = False
        self._quiet = 0
        self._nextPoll = 0.
        self._autos: set[str] = set()
        self._reported: dict[str, QCamera.PropertyValue] = {}
        #: Why the last read failed; the reason when the stream then ends.
        self._readError: str | None = None
        self.open()

    def _initialize(self) -> bool:
        '''Open the device, register its features and start streaming.'''
        try:
            self._device = self._connect()
            self._registerFeatures()
            self._registerAliases()
            self._updateLevels()
            with suppress(Exception):
                self._modelName = self._device.get_string('DeviceModelName')
            try:  # maps frame times to the host clock
                self._device.time_calibrate()
            except Exception as ex:
                # Only GigE Vision cameras can be calibrated, so a USB3
                # Vision camera always lands here, and its frames have no
                # host timestamp: that is no failure to warn of.
                level = (logging.WARNING if self._device.transport == 'gige'
                         else logging.DEBUG)
                logger.log(level, f'Could not calibrate the camera clock: '
                           f'{ex}; the timestamps of the frames are those '
                           'of the clock of the camera')
            self._startStream()
            self._findStreamLocked()
        except Exception:
            self._cleanup()  # a camera that is half open stays claimed
            raise
        return True

    def set(self, key: str, value: QCamera.PropertyValue) -> None:
        '''Set a property; a new pixel format changes the levels.

        A write that touches a watched feature, directly or through the
        features that depend on it, starts asking the camera what changed
        (see :meth:`_changes`).  A property that was read-only is looked at
        again first: the exposure time can be set as soon as the automatic
        exposure is off.
        '''
        spec = self.properties.get(self._canonical(key))
        if spec is not None and spec.setter is None:
            with self._mutex:
                self.updateAccess([self._canonical(key)])
        generation = self._device.generation() if self._isOpen else 0
        super().set(key, value)
        if self._canonical(key) == 'PixelFormat':
            self._updateLevels()
        if self._isOpen:
            touched, _ = self._device.changed_since(generation)
            with self._mutex:   # a mode makes others available, or locks them
                self.updateAccess(touched)
            if self._watched.intersection(touched):
                self._arm()

    def _updateLevels(self) -> None:
        '''Read the pixel format and keep the levels that it implies.

        The source copies :attr:`levels` into every frame, so the format is
        read when it can have changed and not for each frame.
        '''
        if 'PixelFormat' in self.properties:
            self.levels = _pixelLevels(self.get('PixelFormat'))

    def _connect(self) -> 'vg.Camera':
        '''Return the camera that *cameraID* names.

        USB3 Vision devices come first; GigE Vision devices are looked
        for (a broadcast on the network) only if *cameraID* is past them.
        '''
        devices = vg.discover_u3v()
        if self._cameraID >= len(devices):
            devices += vg.discover()
        if self._cameraID >= len(devices):
            raise DeviceError(
                f'{type(self).__name__}: no camera {self._cameraID} '
                f'({len(devices)} found by viva-genicam).\n'
                'Check that the camera is connected and powered, and that '
                'no other program is using it.')
        info = devices[self._cameraID]
        if info.transport == 'u3v':
            self._checkLink(info)
            return vg.connect_u3v(info)
        return vg.connect_gige(info)

    def _checkLink(self, info: 'vg.U3vDeviceInfo') -> None:
        '''Warn if a USB3 Vision camera runs slower than SuperSpeed.

        A camera on a cable or port that lacks the SuperSpeed wires still
        enumerates and answers every command, but its stream is too slow
        or stalls: the first frame may never arrive.
        '''
        speed = info.speed
        if speed and not speed.lower().startswith('super'):
            logger.warning(
                f'{info.model}: the USB link runs at {speed}, not '
                'SuperSpeed.  Use a USB 3 cable and plug the camera into '
                'a USB 3 port, without a hub if possible.')

    # ------------------------------------------------------------------
    # Features
    # ------------------------------------------------------------------

    def _registerFeatures(self) -> None:
        '''Register the readable features as properties and the commands
        as methods.  A feature that is not available now is a property too:
        its value is ``None`` until the camera offers it.

        The features are those in the categories of the node map.  The other
        nodes are how the camera implements them (the register that a
        command writes, the formula of a limit): GenICam does not mean them
        for users, and a Blackfly S has 1800.
        '''
        public = {name for names in self._device.categories().values()
                  for name in names}
        for info in self._device.all_node_info():
            if info.name not in public:
                continue
            if info.kind == 'Command':
                self.registerMethod(
                    info.name, partial(self._device.execute, info.name))
            elif info.kind in _KINDS:
                self._registerFeature(info.name, info.kind)

    def nodeTree(self) -> dict:
        '''Describe the categories of the camera and the properties in them.

        Returns
        -------
        dict
            The category ``Root``, as plain data.  Each node has ``name``,
            ``title``, ``tip`` (the description, which may be empty) and
            ``visibility`` (0, 1 or 2: beginner, expert or guru); a category
            also has ``children``.  A property that is in several categories
            is in the first one only, and commands and what the camera marks as
            invisible are left out.
        '''
        with self._mutex:
            categories = self._device.categories()
            nodes = {node.name: node for node in self._device.all_node_info()}
        seen = {'Root'}

        def describe(name: str) -> dict:
            node = nodes.get(name)
            text = (getattr(node, 'description', None)
                    or getattr(node, 'tooltip', None) or '')
            level = getattr(node, 'visibility', None)
            found = {'name': name,
                     'title': getattr(node, 'display_name', None) or name,
                     'tip': ' '.join(text.split()),
                     'visibility': (_LEVELS.index(level)
                                    if level in _LEVELS else 0)}
            if name in categories:
                found['children'] = children = []
                for child in categories[name]:
                    hidden = getattr(nodes.get(child), 'visibility', None)
                    if (child in seen or hidden == 'Invisible' or not
                            (child in categories or child in self._kinds)):
                        continue
                    seen.add(child)
                    children.append(describe(child))
            return found
        return describe('Root')

    def _registerFeature(self, name: str, kind: str) -> None:
        ptype, call = _KINDS[kind]
        try:
            state = self._device.feature_state(name)
        except vg.GenicamError as ex:
            logger.debug(f'{name} skipped: {ex}')
            return
        if not state.is_available:
            # The camera has it, but does not offer it now: another setting
            # may change that (GammaEnable and Gamma).
            if state.is_implemented:
                self._kinds[name] = kind
                self._absent.add(name)
                self.registerProperty(name, getter=lambda: None, setter=None,
                                      ptype=ptype)
            return
        if state.access not in ('RO', 'RW'):
            return
        self._absent.discard(name)
        self._kinds[name] = kind
        meta = self._range(state, ptype)
        if state.enum_entries:
            meta['choices'] = list(state.enum_entries)
        unit = getattr(state, 'unit', None)
        if unit and isinstance(unit, str):
            meta['unit'] = unit
        setter = (self._setter(name, call, ptype)
                  if self._isWritable(state, name) else None)
        self.registerProperty(name, getter=self._getter(name, call),
                              setter=setter, ptype=ptype, **meta)

    @staticmethod
    def _range(state: 'vg.FeatureState', ptype: type) -> dict:
        '''Return the range that a feature with *state* has now.'''
        if state.range is None:
            return {}
        found = {'minimum': ptype(state.range.min),
                 'maximum': ptype(state.range.max)}
        if state.range.inc:
            found['step'] = ptype(state.range.inc)
        return found

    def _isWritable(self, state: 'vg.FeatureState', name: str) -> bool:
        '''Whether a feature with *state* accepts a value now.

        A feature that the stream locks reads as read-only while it runs,
        but it is written with the stream stopped.
        '''
        return bool(state.is_available) and (
            state.access == 'RW' or name in self._streamLocked)

    def _findStreamLocked(self) -> None:
        '''Find the features that the stream locks: those that were
        writable before it started and are not now.'''
        self._streamLocked = {
            name for name, spec in self.properties.items()
            if spec.setter is not None
            and self._device.feature_state(name).access != 'RW'}

    def updateAccess(self, names: Iterable[str] | None = None) -> None:
        '''Give a setter to the features that are writable now, take it
        from those that are not, and update the range of each number and
        the choices of each enumeration.

        A camera changes what can be written as its settings change: the
        exposure time is read-only while the exposure is automatic, and
        the highest frame rate depends on the pixel format.  Call this
        after a change, and each property is writable exactly when it has a
        setter.

        Parameters
        ----------
        names : iterable of str, optional
            The features to look at.  Default: all of them, which asks the
            camera about each one; a tree that shows a few asks about those.
        '''
        if not self.isOpen():
            return
        kinds = (self._kinds if names is None
                 else {name: self._kinds[name]
                       for name in names if name in self._kinds})
        for name, kind in kinds.items():
            state = self._device.feature_state(name)
            writable = self._isWritable(state, name)
            spec = self.properties[name]
            if (writable != (spec.setter is not None)
                    or state.is_available == (name in self._absent)):
                self._registerFeature(name, kind)
                continue
            for key, value in self._range(state, spec.ptype).items():
                setattr(spec, key, value)
            if state.enum_entries:
                spec.choices = list(state.enum_entries)

    #: Seconds between asking the camera what to read again.  The XML of a
    #: camera declares a ``PollingTime`` for the features that change by
    #: themselves (0.5 s for the exposure, its mode, the gain mode and the
    #: frame rate of a Blackfly S), and a read gives the value from the
    #: camera only after that time has passed.
    POLL_PERIOD = 0.5

    #: An exposure [us] that is longer than this ends when a shorter one is
    #: set.  Starting the stream again takes about 0.05 s, so there is
    #: nothing to gain below it.
    LONG_EXPOSURE = 200_000.

    #: Polls without news after which the camera stops asking, unless a
    #: feature is in an automatic mode.
    QUIET = 2

    def watch(self, names: Iterable[str]) -> None:
        '''Name the features to report, and look at them once.

        The automatic modes among them (SFNC names them ``...Auto``, with
        ``Off`` for manual) keep the camera asking while they are not off.
        '''
        super().watch(names)
        self._autos = {name for name in self._watched
                       if name.endswith('Auto')}
        self._reported = QCamera.state(self, self._watched)
        self._arm()

    def _arm(self) -> None:
        '''Start asking the camera what changed.'''
        self._armed = True
        self._quiet = 0
        self._nextPoll = 0.

    def _changes(self) -> QCamera.Settings | None:
        '''Return the watched features that the camera changed on its own.

        The camera is not asked until something can change: a write to a
        watched feature (or to one that invalidates it) arms it, and an
        automatic mode that is not off keeps it armed.  Then :meth:`poll`
        names the features whose polling time has passed, with everything
        that depends on them; of those only the watched ones are read, in
        the hold of the camera that the frame was read in.  A value that
        differs from the last one is returned, and what is writable is
        looked at again (the exposure time while the exposure is
        automatic).  After :attr:`QUIET` polls without news, and with no
        automatic mode on, the camera is left alone again.
        '''
        now = time.monotonic()
        if not self._armed or now < self._nextPoll:
            return None
        self._nextPoll = now + self.POLL_PERIOD
        try:
            due = set(self._device.poll())
        except vg.GenicamError as ex:
            logger.debug(f'poll failed: {ex}')
            return None
        names = {name for name in self._watched if name in due} | self._autos
        values = QCamera.state(self, names)
        changed = {name: value for name, value in values.items()
                   if self._reported.get(name) != value}
        self._reported.update(values)
        self._quiet = 0 if changed else self._quiet + 1
        automatic = any(values.get(name, 'Off') != 'Off'
                        for name in self._autos)
        if self._quiet >= self.QUIET and not automatic:
            self._armed = False
        if changed:
            self.updateAccess(self._watched)
        return changed or None

    def state(self, names: Iterable[str] | None = None
              ) -> dict[str, QCamera.PropertyValue]:
        '''Read the values of *names* at once, after updating what is
        writable among them, under the same hold of the camera.'''
        if names is not None and not isinstance(names, str):
            names = list(names)         # read twice; a str is refused below
        with self._mutex:
            self.updateAccess(names)
            return super().state(names)

    def _getter(self, name: str, call: str):
        '''Return a reader of feature *name*, ``None`` when it is not
        readable now.'''
        read = getattr(self._device, f'get_{call}')

        def getter():
            try:
                return read(name)
            except vg.GenicamError:
                return None
        return getter

    def _setter(self, name: str, call: str, ptype: type):
        '''Return a writer of feature *name*.

        Only features that were writable when the camera opened get one.
        Of those, a feature that the camera locks while it streams (the
        frame size, the pixel format) is written with the stream
        stopped.  A value that is out of range is refused either way, so
        the stream goes on.  A write that fails is reported and not raised.
        '''
        write = getattr(self._device, f'set_{call}')

        def setter(value):
            value = ptype(value)
            if name == 'ExposureTime' and self._endsLongExposure(value):
                self._writeStopped(write, name, value)
                return
            try:
                write(name, value)
            except vg.GenicamError as ex:
                found = self._device.feature_state(name).range
                if found and not found.min <= value <= found.max:
                    logger.warning(f'{name} was not set: {ex}')
                    return
                logger.debug(f'{name} not written while streaming: {ex}')
                self._writeStopped(write, name, value)
        return setter

    def _endsLongExposure(self, exposure: float) -> bool:
        '''Return whether *exposure* [us] replaces a longer one that the
        user would have to wait for.

        A camera finishes the exposures that it has begun before it uses a
        new time, so the picture would stay frozen for as long.  Stopping
        the stream ends them at once.
        '''
        current = self.properties['ExposureTime'].getter()
        return (current is not None
                and exposure < current and current > self.LONG_EXPOSURE)

    def _writeStopped(self, write, name: str, value) -> None:
        '''Write with the stream stopped, then start it again.

        The new value can change what else is writable (the pixel format
        decides whether the image processor of a Blackfly can be turned
        off), and only a stopped stream shows it.
        '''
        self._stopStream()
        try:
            try:
                write(name, value)
            except vg.GenicamError as ex:
                logger.warning(f'{name} is not currently writable: {ex}')
            self._streamLocked.clear()
            self.updateAccess()
        finally:
            try:
                self._startStream()
                self._findStreamLocked()
            except vg.TransportError as ex:
                self._deviceLost(str(ex))

    def _registerAliases(self) -> None:
        '''Offer the lowercase names for the standard nodes that exist.'''
        for alias, nodes in self._ALIAS_NODES.items():
            for node in nodes:
                if node in self.properties and alias not in self.properties:
                    self.aliases[alias] = node
                    break

    @property
    def actualFps(self) -> float:
        '''Frame rate that the camera reports it delivers.

        The first of :attr:`_ACTUAL_FPS_NODES` that the camera has and
        that reads as a positive number; otherwise ``fps``, the rate that
        was asked for.
        '''
        for name in self._ACTUAL_FPS_NODES:
            if name in self.properties:
                value = self.properties[name].getter()
                if value and value > 0.:
                    return float(value)
        return super().actualFps

    # ------------------------------------------------------------------
    # Streaming
    # ------------------------------------------------------------------

    def _startStream(self) -> None:
        '''Open a stream; this starts the acquisition.'''
        self._stream = self._device.stream()
        self._stream.__enter__()

    def _stopStream(self) -> None:
        '''Stop the acquisition and close the stream.'''
        stream, self._stream = self._stream, None
        if stream is not None:
            with suppress(Exception):
                stream.__exit__(None, None, None)

    def _cleanup(self) -> None:
        '''Release what is open; safe however far initialization got.'''
        self._stopStream()
        self._absent.clear()
        device, self._device = self._device, None
        if device is not None:
            with suppress(Exception):
                device.close()

    def _deinitialize(self) -> None:
        '''Stop the acquisition and release the device.'''
        self._cleanup()

    def read(self) -> QCamera.CameraData:
        '''Read one frame from the camera.

        Waits for the frame with the interpreter lock released.

        Returns
        -------
        tuple[bool, ndarray or None]
            ``(True, frame)`` on success, ``(False, None)`` on timeout.
        '''
        self.hardwareTimestamp = None
        try:
            frame = self._stream.next_frame(timeout_ms=self.timeout)
            if frame is None:
                # A stream that is alive raises when it has no frame (a
                # timeout is an error too) and never returns None: it ends
                # when the device goes, after the error that said why.
                self._deviceLost(
                    'the camera stopped sending frames'
                    + (f' ({self._readError})' if self._readError else ''))
                return False, None
            image = frame.to_numpy()
        except vg.GenicamError as ex:
            self._readError = str(ex)
            logger.warning(f'camera read failed: {ex}')
            return False, None
        self._readError = None
        if image.ndim == 1:         # the raw bytes: it has no conversion
            logger.warning('viva-genicam cannot decode the pixel format '
                           f'{self.get("PixelFormat")}: choose another')
            return False, None
        self.hardwareTimestamp = self._timestamp(frame)
        return True, image

    @staticmethod
    def _timestamp(frame) -> float | None:
        '''Return the time that the camera gave *frame* [s], or ``None``.

        viva-genicam maps the timestamp of the camera to host time (POSIX
        seconds) for a camera that it can calibrate, GigE Vision.  A USB3
        Vision camera cannot be calibrated, so its frames have only the
        ticks of the camera, which are nanoseconds (a Blackfly S counted
        999.8 million of them a second against the clock of the host).  The
        seconds of that clock are good for the time between frames, not for
        the time of day.  Replace this when viva-genicam gives the time.
        '''
        if frame.ts_host is not None:
            return frame.ts_host
        if frame.ts_dev:
            return frame.ts_dev * 1e-9
        return None

