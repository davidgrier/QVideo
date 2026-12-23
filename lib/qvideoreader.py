'''Abstract base class for video file readers.'''
from abc import abstractmethod
from collections.abc import Iterator
from time import perf_counter, sleep
from types import TracebackType
from qtpy import QtCore
from QVideo.lib._qabc import QABCMeta
from QVideo.lib import QCamera
from QVideo.lib.videotypes import Image
import logging


logger = logging.getLogger(__name__)

__all__ = ['QVideoReader']


class QVideoReader(QtCore.QObject, metaclass=QABCMeta):

    '''Abstract base class for video-file readers.

    Provides a unified interface for reading frames from a video file,
    including rate-limited frame delivery and random access via :meth:`seek`.
    Pause/resume control is the responsibility of the enclosing
    :class:`~QVideo.lib.qvideosource`.

    Subclasses implement :meth:`_initialize`, :meth:`_deinitialize`,
    :meth:`read`, and the abstract properties :attr:`fps`, :attr:`width`,
    :attr:`height`, :attr:`framenumber`, and :attr:`length`, as well as
    the :meth:`seek` method.

    Parameters
    ----------
    filename : str
        Path to the video file to open.

    Attributes
    ----------
    metadata : dict
        What the file says about the recording, such as the settings of the
        camera.  Empty for a format that does not store it.
    notes : list[tuple[int, str]]
        What happened during the recording: the number of the first frame
        that it affects, and a text.

    Signals
    -------
    shapeChanged(QSize)
        Emitted when the file is opened and the frame dimensions are known.
    lost(str)
        Emitted, with the reason, when :meth:`saferead` meets a frame that
        cannot be read (the file is damaged).  The reader is closed by then.

    Notes
    -----
    :meth:`saferead` waits until the next frame is due, so that callers
    receive frames at the frame rate of the file.
    '''

    #: Emitted when the file is opened and the frame dimensions are known.
    shapeChanged = QtCore.Signal(QtCore.QSize)
    #: Emitted, with the reason, when a frame cannot be read.
    lost = QtCore.Signal(str)

    #: The frame rate of a file that does not store one [frames per second].
    DEFAULT_FPS = 30.

    def __init__(self, filename: str) -> None:
        '''Initialize and open the video reader.

        Parameters
        ----------
        filename : str
            Path to the video file.
        '''
        super().__init__()
        self.filename = filename
        self.metadata: dict = {}
        self.notes: list[tuple[int, str]] = []
        self._isopen = False
        self._due = 0.      # when saferead() may read the next frame
        self.open()

    def __enter__(self) -> 'QVideoReader':
        return self.open()

    def __exit__(self,
                 exc_type: type[BaseException] | None,
                 exc_val: BaseException | None,
                 exc_tb: TracebackType | None) -> None:
        self.close()

    @QtCore.Slot()
    def open(self) -> 'QVideoReader':
        '''Open the video file.

        Calls :meth:`_initialize` only if not already open.  Emits
        :attr:`shapeChanged` on success and logs a warning on failure.

        Returns
        -------
        QVideoReader
            ``self``, to allow chaining.
        '''
        if not self._isopen:
            self._isopen = bool(self._initialize())
            if self._isopen:
                self.shapeChanged.emit(self.shape)
            else:
                logger.warning(f'{type(self).__name__}: initialization failed')
        return self

    @QtCore.Slot()
    def close(self) -> None:
        '''Close the video file.

        Safe to call on an already-closed reader.
        '''
        if self._isopen:
            self._deinitialize()
        self._isopen = False

    def isOpen(self) -> bool:
        '''Return whether the file is currently open.'''
        return self._isopen

    @abstractmethod
    def _initialize(self) -> bool:
        '''Open the video file so that :meth:`read` will succeed.

        Returns
        -------
        bool
            ``True`` if the file was opened successfully.
        '''

    @abstractmethod
    def _deinitialize(self) -> None:
        '''Close the video file so that deletion or re-opening succeeds.'''

    @abstractmethod
    def read(self) -> QCamera.CameraData:
        '''Read the next frame from the video file.

        Returns
        -------
        tuple[bool, ndarray or None]
            ``(True, frame)`` on success, ``(False, None)`` at end-of-file
            or on error.
        '''

    def saferead(self) -> QCamera.CameraData:
        '''Read one frame, pacing delivery to the file's native frame rate.

        Blocks until the frame is due.  The time that it takes to read the
        frames is part of their period, and a read that is late by more
        than a period (playback was paused, or the disk is too slow) starts
        the clock again instead of hurrying to catch up.

        A frame that cannot be read ends the playback: the file is closed
        and :attr:`lost` says why.

        Returns
        -------
        tuple[bool, ndarray or None]
            Result of :meth:`read`.
        '''
        period = 1. / self.fps
        early = self._due - perf_counter()
        if early > 0.:
            sleep(early)
        elif early < -period:
            self._due -= early      # which makes it now
        self._due += period
        try:
            return self.read()
        except Exception as ex:
            logger.exception(f'{self.filename!r} could not be read')
            number = self.framenumber + 1
            self.close()
            self.lost.emit(f'frame {number} could not be read ({ex})')
            return False, None

    @property
    @abstractmethod
    def fps(self) -> float:
        '''Frame rate of the video file [frames per second].

        A file that does not store a rate has :attr:`DEFAULT_FPS`, so that
        :attr:`delay` and the clock of a player never divide by zero.
        '''

    @property
    def actualFps(self) -> float:
        '''Frame rate of the video file, as :attr:`fps`.'''
        return self.fps

    @property
    @abstractmethod
    def length(self) -> int:
        '''Total number of frames in the video file.'''

    @property
    @abstractmethod
    def framenumber(self) -> int:
        '''Current frame index (zero-based).

        Implementations return a stored integer without touching the
        decoder, so it may be read while another thread is reading.
        '''

    @property
    @abstractmethod
    def width(self) -> int:
        '''Frame width in pixels.'''

    @property
    @abstractmethod
    def height(self) -> int:
        '''Frame height in pixels.'''

    @property
    def delay(self) -> int:
        '''Inter-frame delay in milliseconds, derived from :attr:`fps`.'''
        return int(1000. / self.fps)

    @property
    def shape(self) -> QtCore.QSize:
        '''Frame dimensions as ``QSize(width, height)``.'''
        return QtCore.QSize(int(self.width), int(self.height))

    def __len__(self) -> int:
        '''Number of frames in the file, or 0 if it is not open.'''
        return self.length if self._isopen else 0

    def __bool__(self) -> bool:
        return True  # a reader of an empty file is still a reader

    def __iter__(self) -> Iterator[Image]:
        '''Iterate over all of the frames, from the first.'''
        self.seek(0)
        while True:
            ok, frame = self.read()
            if not ok or frame is None:
                return
            yield frame

    def __getitem__(self, index: int | slice) -> Image | list[Image]:
        '''Return a frame, or a list of frames for a slice.

        Seeking is exact for the formats that store every frame whole;
        in others it lands on the right frame, but may be slow.  Use the
        reader from the thread that owns it, and not while a
        :class:`~QVideo.lib.qvideosource.QVideoSource` plays it.

        A slice ends early, like iteration, at a frame that cannot be
        read, which happens when a file has fewer frames than it claims.
        '''
        n = len(self)
        if isinstance(index, slice):
            start, stop, step = index.indices(n)
            frames = []
            for i in range(start, stop, step):
                if step != 1 or not frames:  # else read on from the last
                    self.seek(i)
                ok, frame = self.read()
                if not ok:
                    break
                frames.append(frame)
            return frames
        if not -n <= index < n:
            raise IndexError(f'frame {index} is not in a video of {n} frames')
        self.seek(index % n)
        ok, frame = self.read()
        if not ok or frame is None:
            raise IndexError(f'frame {index} could not be read')
        return frame

    @QtCore.Slot(int)
    @abstractmethod
    def seek(self, framenumber: int) -> None:
        '''Seek to the specified frame.

        Parameters
        ----------
        framenumber : int
            Target frame index (zero-based).
        '''

    @QtCore.Slot()
    def rewind(self) -> None:
        '''Seek to the first frame.'''
        self.seek(0)
