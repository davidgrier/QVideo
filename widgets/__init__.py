'''Finished widgets that an application places beside the video.

Each shows or measures what a
:class:`~QVideo.screens.qvideoscreen.QVideoScreen` displays, or helps
to lay out a window; none is a base class.

Classes
-------
QHistogramWidget
    Live histogram of the pixel intensities on a screen.
QUniformityWidget
    Mean intensity along x and along y, to check the illumination.
QScrollPanel
    A panel of controls that scrolls when the window is too short.
QCameraChooser
    A combo box of the cameras that work.
QWebShareDialog
QWebSharePanel
    The QR code that pairs a tablet with a ``QWebScreen``.
QSliderSpinBox
    A slider and a spin box for one number, kept in step.
'''
from .qhistogramwidget import QHistogramWidget
from .quniformitywidget import QUniformityWidget
from .qscrollpanel import QScrollPanel
from .qcamerachooser import QCameraChooser
from .qwebsharedialog import QWebShareDialog
from .qwebsharepanel import QWebSharePanel
from .qsliderspinbox import QSliderSpinBox

__all__ = ['QHistogramWidget', 'QUniformityWidget', 'QScrollPanel',
           'QCameraChooser', 'QWebShareDialog', 'QWebSharePanel',
           'QSliderSpinBox']
