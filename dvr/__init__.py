'''Digital video recorder (DVR) subsystem.

Provides a composite widget and file I/O classes for recording and
playing back video streams captured from a
:class:`~QVideo.lib.qvideosource.QVideoSource`.

Supported formats:

- **AVI, MKV, MP4** — via :class:`QPyAVWriter` / :class:`QPyAVReader` if
  PyAV is installed, otherwise via :class:`QOpenCVWriter` /
  :class:`QOpenCVReader`
- **HDF5** (``.h5``) — via :class:`QHDF5Writer` / :class:`QHDF5Reader`
  (requires ``h5py``)

Classes
-------
QDVRWidget
    Composite widget with record, play, pause, stop, and rewind controls.
QBacklogMonitor
    Measures how far the writer of a recording is behind the camera.
QSourceSelector
    Radio buttons that choose which stream to record.
QRecorder
    Records the frames of a source to a file, without a window.
QPlayer
    Plays a video file at its own frame rate, without a window.
QCircularBuffer
    Ring buffer that keeps the most recent frames and their capture times.
QCircularDVRWidget
    Widget for saving the last N seconds of video to disk on demand.
QOpenCVWriter
    OpenCV-backed writer for AVI, MKV, and MP4 files.
QOpenCVReader
    OpenCV-backed reader for common video file formats.
QPyAVWriter
    PyAV-backed writer for AVI, MKV, and MP4 files (requires ``av``).
QPyAVReader
    PyAV-backed reader for common video file formats (requires ``av``).
QHDF5Writer
    HDF5-backed writer with per-frame timestamps (requires ``h5py``).
QHDF5Reader
    HDF5-backed reader for files written by :class:`QHDF5Writer`.
'''
from .qdvrwidget import QDVRWidget
from .qbacklogmonitor import QBacklogMonitor
from .qsourceselector import QSourceSelector
from .qrecorder import QRecorder
from .qplayer import QPlayer
from .qcircularbuffer import QCircularBuffer
from .qcirculardvrwidget import QCircularDVRWidget
from .qopencvwriter import QOpenCVWriter
from .qopencvreader import QOpenCVReader
from .qpyavwriter import QPyAVWriter
from .qpyavreader import QPyAVReader
from .qhdf5writer import QHDF5Writer
from .qhdf5reader import QHDF5Reader

__all__ = [
    'QDVRWidget',
    'QBacklogMonitor',
    'QSourceSelector',
    'QRecorder',
    'QPlayer',
    'QCircularBuffer',
    'QCircularDVRWidget',
    'QOpenCVWriter',
    'QOpenCVReader',
    'QPyAVWriter', 'QPyAVReader',
]

try:
    import h5py as _h5py
    __all__ += ['QHDF5Writer', 'QHDF5Reader']
except (ImportError, ModuleNotFoundError):
    pass
