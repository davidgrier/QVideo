'''QVideo: scientific cameras in Qt applications.

A camera runs in a thread (:class:`~QVideo.lib.qvideosource.QVideoSource`),
filters transform its frames, and screens, recorders and overlays show or
save them.  :func:`~QVideo.interactive.Camera` is the front door for
notebooks and scripts.
'''

from importlib.metadata import version, PackageNotFoundError
try:
    import qtpy
except RuntimeError as error:
    raise ImportError(
        'QVideo needs a Qt binding.  Install one with '
        'pip install "QVideo[pyqt6]" (recommended) or '
        'pip install "QVideo[pyqt5]"') from error
from QVideo import _oldnames
from QVideo.interactive import Camera, Filter, available_cameras

_oldnames.install()

try:
    __version__ = version('QVideo')
except PackageNotFoundError:  # not installed (e.g. bare source checkout)
    __version__ = 'unknown'

__all__ = ['Camera', 'Filter', 'available_cameras', '__version__']
