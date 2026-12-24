'''Headless recorder: records the frames of a source to a file.'''
import logging
from qtpy import QtCore
from QVideo.lib import QCamera, QVideoSource
from QVideo.lib._qapp import stopAtQuit
from QVideo.lib.framesink import FrameSink
from . import formats
from ._changenotes import QChangeNotes
from ._metadata import describe, trace
from .qbacklogmonitor import QBacklogMonitor


__all__ = ['QRecorder']


logger = logging.getLogger(__name__)


class QRecorder(FrameSink, QtCore.QObject):

    '''Records the frames of a source to a file, without a window.

    The file is written by the class that :mod:`~QVideo.dvr.formats` has for
    its extension, on a thread of its own, so the camera and the interface
    do not wait for the encoder.  A recorder must not drop frames, so frames
    queue in memory while the writer is slower than the camera; a
    :class:`~QVideo.dvr.qbacklogmonitor.QBacklogMonitor` measures the
    backlog, and by default the recording stops when it passes *lagLimit*,
    so that a slow disk cannot fill memory.  Stopping waits for the writer
    to finish the frames that were captured, so none of them is lost.

    The recorder follows its source back to the camera, through the filters
    if there are any, and gives the writer their settings, which an HDF5
    file stores.  It also notes in such a file each setting of the camera
    that changes during the recording.  If a filter fails, the pipeline goes
    on without it, and so does the recording: the file notes the frame, if
    it is HDF5, and ``warning`` says so.

    The recorder is a Qt object like any other: the signals of the writer
    and the monitor reach it through the event loop of the application,
    which must be running.  Without one, frames are still written, but the
    backlog is not watched and the recording does not end by itself.

    Parameters
    ----------
    source : QVideoSource or None
        The source that supplies the frames.  Anything with ``newFrame``
        and ``fps`` will do.
    stopWhenBehind : bool
        Stop recording when the writer falls more than *lagLimit* seconds
        behind the camera.  Set ``False`` to record through the backlog.
        Default: ``True``.
    lagLimit : float
        How far [seconds] the writer may fall behind the newest captured
        frame.  Default: ``1.``.
    maxMemory : float or None
        Memory [bytes] that frames waiting for the writer may occupy.  The
        recording is treated as behind as soon as the backlog would exceed
        it, whatever *lagLimit* says.  ``None`` means 80% of the memory
        available when the recording starts.  Default: ``None``.
    parent : QObject or None
        Parent object.

    Signals
    -------
    recording(bool)
        Emitted when recording starts (``True``) or stops (``False``).
    frameNumber(int)
        Emitted with the number of frames recorded so far.
    backlog(float)
        Emitted whenever the backlog changes by 5% of what is allowed,
        as a fraction of the allowance.
    behind(float)
        Emitted once each time the writer falls behind by more than is
        allowed, with the lag in seconds.
    stopped(str)
        Emitted with the reason when the recorder stops a recording by
        itself, just before ``recording(False)``: it fell behind the
        camera, the camera was lost (the frames recorded so far are kept),
        or the writer could not go on (the size of the frames changed, the
        file could not be written).  Also emitted when you stop a recording
        and the end of the file cannot be written.
    warning(str)
        Emitted when something has happened that affects the frames from
        now on, and the recording goes on: a filter failed.

    Examples
    --------
    Record 300 frames in a script, and quit when they are written::

        app = QCoreApplication([])
        recorder = QRecorder(source)
        recorder.recording.connect(lambda on: on or app.quit())
        recorder.start('run.mkv', nframes=300)
        app.exec()
    '''

    #: Emitted when recording starts (``True``) or stops (``False``).
    recording = QtCore.Signal(bool)
    #: Emitted with the number of frames recorded so far.
    frameNumber = QtCore.Signal(int)
    #: Emitted as the backlog changes, as a fraction of what is allowed.
    backlog = QtCore.Signal(float)
    #: Emitted when the recording falls behind the camera, with the lag [s].
    behind = QtCore.Signal(float)
    #: Emitted with the reason when the recorder stops a recording itself.
    stopped = QtCore.Signal(str)
    #: Emitted when the frames change and the recording goes on.
    warning = QtCore.Signal(str)
    _shutdown = QtCore.Signal()

    def __init__(self,
                 source: QVideoSource | None = None,
                 stopWhenBehind: bool = True,
                 lagLimit: float = 1.,
                 maxMemory: float | None = None,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.stopWhenBehind = stopWhenBehind
        self.lagLimit = lagLimit
        self.maxMemory = maxMemory
        self._source = source
        self._writer = None
        self._thread: QtCore.QThread | None = None
        self._pipelines: list = []
        self._camera: QCamera | None = None
        self._notes: QChangeNotes | None = None
        self._nframes = 0
        self._count = 0             # frames that were reported
        self._rate = 1.
        self._monitor = QBacklogMonitor(self)
        self._monitor.backlog.connect(self.backlog)
        self._monitor.behind.connect(self.behind)
        self._monitor.behind.connect(self._fellBehind)
        stopAtQuit(self.stop)

    def _detach(self, source: QVideoSource) -> None:
        '''Changing the source stops a recording that is running.'''
        self.stop()

    def _attach(self, source: QVideoSource) -> None:
        '''Nothing to connect: a recording connects the source itself.'''

    @property
    def nframes(self) -> int:
        '''Number of frames that the current or last recording will have.'''
        return self._nframes

    @property
    def rate(self) -> float:
        '''Frame rate of the current or last recording [frames per second].

        The rate of the camera, divided by the interval at which frames
        were recorded.
        '''
        return self._rate

    def isRecording(self) -> bool:
        '''Return ``True`` if recording is in progress.'''
        return self._writer is not None

    def start(self,
              filename: str,
              nframes: int = 10_000,
              nskip: int = 1,
              overwrite: bool = False,
              metadata: dict | None = None) -> None:
        '''Start recording to *filename*.

        The frame rate and the settings of the camera are read once, here:
        asking takes the camera lock, which a camera that waits for its next
        frame holds, so asking with every frame would stall the interface.

        Parameters
        ----------
        filename : str
            The file to write.  Its extension chooses the format.
        nframes : int
            The number of frames to record; the recording stops by itself
            when it has them.
        nskip : int
            Record every *nskip*-th frame.  The file declares the frame
            rate of the source, so it plays *nskip* times faster, a
            time-lapse.
        overwrite : bool
            Replace *filename* if it exists.  By default an existing file
            is an error, so that a recording cannot destroy another.
        metadata : dict or None
            Anything else that an HDF5 file should say about the recording,
            such as ``{'sample': 'silica'}``.  It is added to what the
            recorder finds by itself: ``QVideo`` (the version), ``started``
            (the date and time), ``camera`` and ``filters``.  A key that is
            one of those replaces it.

        Raises
        ------
        ValueError
            If the extension of *filename* is not supported.
        RuntimeError
            If there is no source, or a recording is already running.
        FileExistsError
            If *filename* exists and *overwrite* is ``False``.
        '''
        if self._source is None:
            raise RuntimeError('there is no source to record')
        if self.isRecording():
            raise RuntimeError('a recording is already running')
        fps = self._source.fps
        writer = formats.openWriter(filename, fps, nframes, nskip,
                                    overwrite)
        self._writer = writer
        self._nframes, self._rate = writer.target, fps / nskip
        self._monitor.start(writer, fps, self.lagLimit, self.maxMemory)
        self._count = 0
        writer.frameNumber.connect(self._counted)
        writer.finished.connect(self._writerFinished)
        self._pipelines, self._camera = trace(self._source)
        for pipeline in self._pipelines:    # before their filters are read
            pipeline.filterFailed.connect(writer.filterFailed)
            pipeline.filterFailed.connect(self._filterFailed)
        filters = [f for pipeline in self._pipelines
                   for f in pipeline.filters]
        found = describe(self._camera, filters)
        writer.metadata = found | (metadata or {})
        self._thread = QtCore.QThread()
        writer.moveToThread(self._thread)
        if self._camera is not None:
            self._notes = QChangeNotes(writer, self._camera,
                                       found['camera']['settings'])
            self._notes.moveToThread(self._thread)
            self._camera.propertySet.connect(self._notes.changed)
            self._shutdown.connect(self._notes.flush)   # before the writer
        self._shutdown.connect(writer.shutdown)
        self._thread.start()
        self._source.newFrame.connect(writer.write)
        self._source.newFrame.connect(self._monitor.check)
        lost = getattr(self._source, 'lost', None)
        if lost is not None:        # a file cannot be lost
            lost.connect(self._sourceLost)
        self.recording.emit(True)

    @QtCore.Slot()
    def stop(self) -> None:
        '''Stop recording, after the frames that were captured are written.

        It does nothing if no recording is running, so it may be called
        again, and it is called when the application is about to quit.
        '''
        self._end()

    def _end(self, reason: str = '') -> None:
        '''Stop recording, and tell why if something went wrong.

        Parameters
        ----------
        reason : str
            Why the recorder stops by itself, or an empty string.
        '''
        if self._thread is None:        # not recording, or already ending
            return
        logger.debug('Stopping recording')
        try:
            self._source.newFrame.disconnect(self._writer.write)
            self._source.newFrame.disconnect(self._monitor.check)
            self._writer.frameNumber.disconnect(self._counted)
            self._writer.finished.disconnect(self._writerFinished)
            lost = getattr(self._source, 'lost', None)
            if lost is not None:
                lost.disconnect(self._sourceLost)
            for pipeline in self._pipelines:
                pipeline.filterFailed.disconnect(self._writer.filterFailed)
                pipeline.filterFailed.disconnect(self._filterFailed)
            if self._camera is not None and self._notes is not None:
                self._camera.propertySet.disconnect(self._notes.changed)
        except (RuntimeError, TypeError):
            logger.debug('Some recording signals were already disconnected')
        self._monitor.stop()
        self._shutdown.emit()  # queued behind the frames already captured
        self._thread.wait()
        # What the writer said about the last frames is still in the queue
        # of the event loop, and this is too late for it.
        if self._writer.recorded > self._count:
            self._counted(self._writer.recorded)
        self._thread = None
        failure = self._writer.failure
        if failure and failure != reason:
            reason = f'{reason}; {failure}' if reason else failure
        if reason:
            logger.error(reason)
            self.stopped.emit(reason)
        self._writer = None
        self._notes = None
        self._camera = None
        self._pipelines = []
        self.recording.emit(False)

    @QtCore.Slot(int)
    def _counted(self, number: int) -> None:
        '''Report *number* frames, unless the recording has ended.'''
        if self._thread is not None:
            self._count = number
            self.frameNumber.emit(number)

    @QtCore.Slot(str)
    def _writerFinished(self, reason: str) -> None:
        '''Stop the recording, saying why if the writer could not go on.'''
        self._end(reason)

    @QtCore.Slot(str)
    def _sourceLost(self, reason: str) -> None:
        '''Stop the recording of a camera that is gone, and keep the frames
        that it recorded: it would wait for frames that will not come.'''
        self._end(f'the camera was lost ({reason}); '
                  'the frames recorded so far are saved')

    @QtCore.Slot(object, object)
    def _filterFailed(self, video_filter: object, error: object) -> None:
        '''Say that the recording goes on without a filter.'''
        if self.isRecording():
            self.warning.emit(f'{type(video_filter).__name__} failed '
                              f'({type(error).__name__}: {error})')

    @QtCore.Slot(float)
    def _fellBehind(self, lag: float) -> None:
        '''Stop the recording, if that is the policy, as it falls behind.'''
        if self.stopWhenBehind:
            self._end(f'recording fell {lag:.1f} s behind the camera; '
                      + self._writer.remedy())
