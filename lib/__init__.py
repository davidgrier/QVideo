'''Core abstractions for the QVideo camera framework.

Provides the base classes, threading infrastructure, and UI widgets
that all camera backends build upon.

Classes
-------
QCamera
    Abstract base class for all camera backends.
PropertySpec
    What a camera says about one of its properties (getter, setter, type
    and limits).
CameraError
    Base class for failures to open a camera (see also
    ``DriverError`` and ``DeviceError``).
QVideoSource
    Thread that reads frames from a :class:`QCamera` and emits them.
FrameSink
    Mixin of what consumes the frames of a source (a screen, a recorder,
    an overlay): the ``source`` property and its two hooks.
QRemoteCamera
    A :class:`QCamera` that runs in a process of its own, so that the
    library of a vendor cannot freeze the program.
QCameraOpener
    Thread that opens the camera that the command line names, so that a
    program can start the rest of its interface meanwhile.
QCameraTree
    :class:`~pyqtgraph.parametertree.ParameterTree` widget auto-built
    from a camera's registered properties.
VideoFilter
    Base class for composable image-processing filters.
QFrameRelay
    Latest-frame handoff from a capture thread to a GUI-thread consumer.
QVideoFilter
    Qt widget wrapper around a :class:`VideoFilter`.
ReferenceFilter
    Filter that corrects frames with a reference that it captured.
QReferenceFilter
    Widget of a :class:`ReferenceFilter`, with its capture controls.
QOverlayWidget
    Control widget of an overlay that analyzes frames on a thread.
QFilterRack
    Dynamic, user-reorderable rack of :class:`QVideoFilter` widgets that
    filters a source on a worker thread.
QFilterPipeline
    Worker thread that applies a pipeline of filters (or a rack) to a source.
    A filter rack that owns a :class:`QFilterPipeline` for a live source.
QVideoReader
    Abstract base class for video file readers.
QVideoWriter
    Abstract base class for video file writers.
QSnapshot
    Hotkey-triggered still-frame capture from any ``newFrame`` signal.
QImageSaver
    Saves any image to a file, with a timestamped default name and a report.
'''
from .videotypes import Image, FrameInfo
from .clickable import clickable
from .qcamera import QCamera, PropertySpec
from . import errors
from .errors import CameraError, DriverError, DeviceError
from .qvideosource import QVideoSource, FrameSource
from .framesink import FrameSink
from .remote import QRemoteCamera
from .qcameratree import QCameraTree
from .qfilterpipeline import QFilterPipeline
from .qfilterrack import QFilterRack
from .qframerelay import QFrameRelay
from .videofilter import VideoFilter
from .qvideofilter import QVideoFilter
from .referencefilter import ReferenceFilter
from .qreferencefilter import QReferenceFilter
from .qoverlaywidget import QOverlayWidget
from .qvideoreader import QVideoReader
from .qvideowriter import QVideoWriter
from .qcameraopener import QCameraOpener
from ._launch import launch
from .qimagesaver import QImageSaver
from .qsnapshot import QSnapshot

__all__ = [
    'Image', 'FrameInfo',
    'clickable', 'launch',
    'QCamera', 'PropertySpec', 'CameraError', 'DriverError', 'DeviceError',
    'QVideoSource', 'FrameSource', 'FrameSink', 'QCameraTree', 'QRemoteCamera',
    'QCameraOpener',
    'QFilterRack', 'QFilterPipeline', 'QFrameRelay',
    'QVideoReader', 'QVideoWriter',
    'QSnapshot', 'QImageSaver',
    'VideoFilter', 'QVideoFilter', 'ReferenceFilter', 'QReferenceFilter',
    'QOverlayWidget',
]


def __getattr__(name: str):
    '''The retired names: the exceptions (not Qt objects) and the screen.'''
    if name in errors._RETIRED:
        return getattr(errors, name)
    if name == 'QVideoScreen':          # lib must not import screens at load
        import warnings
        from QVideo.screens import QVideoScreen
        warnings.warn('QVideo.lib.QVideoScreen is deprecated and will be '
                      'removed in the next major release; use '
                      '"from QVideo.screens import QVideoScreen" instead',
                      DeprecationWarning, stacklevel=2)
        return QVideoScreen
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
