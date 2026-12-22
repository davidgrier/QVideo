'''A horizontal slider that is drawn correctly by every Qt.'''
import functools
import sys

from qtpy import QT5, QtCore, QtWidgets

__all__ = ['horizontalSlider']

#: The native sliders of Qt 5 share one handle on macOS 12 and later: while
#: one is held, all are drawn at its position and take the mouse there, and
#: they stay so (QTBUG-98093).
_BROKEN = QT5 and sys.platform == 'darwin'


@functools.cache
def _fusion() -> QtWidgets.QStyle | None:
    '''Return the style that Qt draws by itself.  A widget does not own its
    style, so this keeps it.'''
    return QtWidgets.QStyleFactory.create('Fusion')


def horizontalSlider() -> QtWidgets.QSlider:
    '''Return a horizontal slider, in the native style if that works.'''
    slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
    if _BROKEN:
        slider.setStyle(_fusion())
    return slider
