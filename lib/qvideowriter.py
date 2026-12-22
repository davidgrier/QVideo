'''Abstract base class for video file writers.'''
from abc import abstractmethod
from typing import cast
from qtpy import QtCore
from QVideo.lib._qabc import QABCMeta
from QVideo.lib.videotypes import Image, FrameInfo
from time import perf_counter
from pathlib import Path
import errno
import os
import shutil
import numpy as np
import logging


logger = logging.getLogger(__name__)

__all__ = ['QVideoWriter']

#: Space that a recording leaves on the disk, to finish the file in [bytes].
_RESERVE = 2**28
#: How much to write between looks at the space that is left [bytes].
_CHECK_INTERVAL = 2**26


class QVideoWriter(QtCore.QObject, metaclass=QABCMeta):
    '''Abstract base class for saving videos to files.

    Parameters
    ----------
    filename : str
        The output video filename.
    fps : int
        The frame rate of the output video [frames per second].
    nframes : int
        The maximum number of frames to write.
    nskip : int
        Write every *nskip*-th frame received; 1 writes every frame.
        The file declares *fps* whatever *nskip* is, so a recording of
        a source at its own frame rate plays back *nskip* times
        faster than the scene happened (a time-lapse); HDF5 files
        also store each frame's capture time.
    kwargs : dict
        Additional keyword arguments to pass to the QObject constructor.

    Returns
    -------
    QVideoWriter : QObject
        The video writer object.

    Signals
    -------
    frameNumber(int)
        Emitted when a frame is written, providing the number of frames
        written so far.
    finished(str)
        Emitted once when the writer stops, with the reason: an empty
        string when it has the frames that it was asked for, otherwise an
        explanation.  A writer that has stopped ignores the frames that
        follow.

    Slots
    -----
    write(frame: Image, info: FrameInfo | None = None) -> None
        Write a video frame to the file.
    close() -> None
        Close the video file.  It raises an exception if the end of the
        file cannot be written; :meth:`finish` returns the reason instead.
    filterFailed(video_filter: object, error: object) -> None
        Note that a filter failed and that the frames that follow lack it.
    shutdown() -> None
        Close the file and end the writer's thread, after the frames
        already waiting have been written.

    Properties
    ----------
    filename : str
        The output video filename.
    fps : int
        The frame rate of the output video [frames per second].
    nskip : int
        Write every *nskip*-th frame received; 1 writes every frame.
        The file declares *fps* whatever *nskip* is, so a recording of
        a source at its own frame rate plays back *nskip* times
        faster than the scene happened (a time-lapse); HDF5 files
        also store each frame's capture time.
    target : int
        The maximum number of frames to write (the *nframes* argument).
    framenumber : int
        The number of frames received so far, written or not.
    metadata : dict
        What the file should say about the recording, such as the settings
        of the camera; set it before the first frame.  Only a format that
        has a place for it stores it: HDF5.
    received : FrameInfo or None
        Capture metadata of the newest frame handed to :meth:`write`, or
        ``None`` before the first.  Compared with the newest frame the
        camera has captured, it measures how far the writer is behind.
    failure : str
        Why :meth:`finish` could not finish the file, or an empty string.

    Notes
    -----
    A writer must not drop frames, so frames queue in memory while storage
    is slower than the camera.  The writer does not police that backlog;
    the code that owns the recording does (see
    :class:`~QVideo.dvr.qdvrwidget.QDVRWidget`).

    Abstract Methods
    ----------------
    open(frame: Image) -> bool
        Open the video file for writing.
    isOpen() -> bool
        Check if the video file is open.
    _write(frame: Image, info: FrameInfo) -> None
        Write a video frame to the file.
    close() -> None
        Close the video file.
    '''

    #: Emitted when a new frame is written, with the current frame number.
    frameNumber = QtCore.Signal(int)
    #: Emitted when video writing is complete.
    finished = QtCore.Signal(str)

    #: Whether the file has one frame size and type.  A writer that can
    #: store frames of different sizes sets this to ``False``.
    fixedSize = True

    def __init__(self,
                 filename: str,
                 fps: int = 24,
                 nframes: int = 10_000,
                 nskip: int = 1,
                 **kwargs) -> None:
        super().__init__(**kwargs)
        self.filename = filename
        self.fps = fps
        self.framenumber = 0
        self.nskip = nskip
        self.target = nframes
        self.metadata: dict = {}
        self.received: FrameInfo | None = None
        self.failure = ''
        self._frameType: tuple[tuple[int, ...], np.dtype] | None = None
        self._stopped = False
        self._unchecked = _CHECK_INTERVAL   # look before the first frame

    @abstractmethod
    def open(self, frame: Image) -> bool:
        '''Open the output file using frame dimensions from the first frame.

        Called automatically by :meth:`write` on the first frame.

        Parameters
        ----------
        frame : Image
            The first video frame; dimensions and color mode are read
            from this array.

        Returns
        -------
        bool
            ``True`` if the file was opened successfully.
        '''

    @abstractmethod
    def isOpen(self) -> bool:
        '''Return ``True`` if the output file is currently open.'''

    @QtCore.Slot(np.ndarray)
    @QtCore.Slot(np.ndarray, object)
    def write(self, frame: Image, info: FrameInfo | None = None) -> None:
        '''Write a video frame.

        Opens the file on the first call, writes every ``nskip``-th
        frame received (starting with the first), and emits
        :attr:`finished` when ``target`` frames have been written.
        ``framenumber`` counts frames received, written or not.

        The writer stops, with :attr:`finished` saying why (``''`` when all
        is well), when the file cannot be opened, when a frame has a size or
        type other than that of the first (unless :attr:`fixedSize` is
        ``False``), when the disk is nearly full (while there is room to
        finish the file), and when writing raises an exception.  It then
        ignores every frame.

        Parameters
        ----------
        frame : Image
            Video frame to write.
        info : FrameInfo, optional
            Capture metadata for *frame*, as emitted by
            :attr:`~QVideo.lib.qvideosource.QVideoSource.newFrame`.  If
            omitted, the
            frame is stamped with the current time.
        '''
        if self._stopped:
            return
        if info is None:
            info = FrameInfo(self.framenumber, perf_counter())
        self.received = info
        if not self.isOpen() and not self.open(frame):
            logger.warning(f'Could not write to {self.filename}')
            self._stop(f'could not open {self.filename!r}')
            return
        if self._frameType is None:
            self._frameType = frame.shape, frame.dtype
        elif self.fixedSize and (frame.shape,
                                 frame.dtype) != self._frameType:
            self._stop(self._changed(frame, self._frameType))
            return
        if self.framenumber >= self.target * self.nskip:
            self._stop()
            return
        if self.framenumber % self.nskip == 0:
            if not self._hasRoom(frame):
                self._stop('the disk is nearly full; '
                           'the frames recorded so far are saved')
                return
            try:
                self._write(frame, info)
            except Exception as error:
                logger.exception(f'Could not write to {self.filename}')
                self._stop(self._explain(error))
                return
            self.frameNumber.emit(self.framenumber // self.nskip + 1)
        self.framenumber += 1

    @property
    def recorded(self) -> int:
        '''Number of frames in the file, which is that of the next one.'''
        return -(-self.framenumber // self.nskip)

    def note(self, text: str,
             frame: int | None = None,
             level: int = logging.WARNING) -> None:
        '''Note something that happened during the recording.

        A video file has no place for a note, so by default it is only
        logged.  A writer whose format has one overrides this.

        Parameters
        ----------
        text : str
            What happened.
        frame : int or None
            The first frame of the file that it affects.  Default: the next.
        level : int
            The level at which it is logged.
        '''
        frame = self.recorded if frame is None else frame
        logger.log(level, f'{self.filename}, frame {frame}: '
                          f'{text} (the file does not say so)')

    @QtCore.Slot(object, object)
    def filterFailed(self, video_filter: object, error: object) -> None:
        '''Note that a pipeline has removed a filter that failed.

        Connect it to the ``filterFailed`` of a
        :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline`.  The pipeline
        emits that signal before the first frame that lacks the filter, from
        the same thread, so the note is for that frame.
        '''
        self.note(f'{type(video_filter).__name__} failed and was removed: '
                  f'{type(error).__name__}: {error}')

    def _stop(self, reason: str = '') -> None:
        '''Stop writing; *reason* is empty if all is well.'''
        self._stopped = True
        self.finished.emit(reason)

    def _hasRoom(self, frame: Image) -> bool:
        '''Return whether the disk has room for *frame* and to finish.'''
        self._unchecked += frame.nbytes
        if self._unchecked < _CHECK_INTERVAL:
            return True
        self._unchecked = 0
        return shutil.disk_usage(Path(self.filename).parent).free > _RESERVE

    def _explain(self, error: Exception) -> str:
        '''Say why the file could not be written.'''
        if os.strerror(errno.ENOSPC) in str(error):     # HDF5 has no errno
            return f'the disk is full, so {self.filename!r} is incomplete'
        return f'{type(error).__name__}: {error}'

    def _changed(self, frame: Image,
                 expected: tuple[tuple[int, ...], np.dtype]) -> str:
        '''Describe a frame that differs from the frames of the file.'''
        def describe(shape, dtype):
            size = 'x'.join(str(n) for n in reversed(shape))
            return f'{size} {dtype}'
        return (f'the frame size changed from {describe(*expected)} '
                f'to {describe(frame.shape, frame.dtype)} during the '
                'recording, and a file has only one; a filter or a '
                'resized window may have changed it')

    @abstractmethod
    def _write(self, frame: Image, info: FrameInfo) -> None:
        '''Write *frame*, which is open for writing, to the file.'''

    def remedy(self) -> str:
        '''Suggest what to try when the writer cannot keep up.

        A recorder says it when it stops a recording that fell behind the
        camera.  A writer that knows a better way to do it overrides this.
        '''
        return 'lower the frame size or rate'

    @QtCore.Slot()
    @abstractmethod
    def close(self) -> None:
        '''Close the video file.'''

    def finish(self) -> str:
        '''Close the file, and say what went wrong if that fails.

        Closing writes the end of the file, which fails if the disk is full.

        Returns
        -------
        str
            Why the file could not be finished, or an empty string.  It is
            also kept in ``failure``.
        '''
        try:
            self.close()
        except Exception as error:
            logger.exception(f'Could not finish {self.filename}')
            self.failure = self._explain(error)
        return self.failure

    @QtCore.Slot()
    def shutdown(self) -> None:
        '''Finish the file and end the thread this writer lives in.

        Invoke it through a signal, so that it is queued behind the frames
        already waiting and none of them is lost.  The writer must live
        in a worker thread, which ends even if the file cannot be finished
        (see ``failure``).
        '''
        self.finish()
        cast(QtCore.QThread, self.thread()).quit()
