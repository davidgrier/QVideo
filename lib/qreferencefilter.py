'''The widget of a :class:`~QVideo.lib.referencefilter.ReferenceFilter`.'''
from __future__ import annotations

from typing import cast

from qtpy import QtCore, QtWidgets
from pyqtgraph import SpinBox

from QVideo.lib.qvideofilter import QVideoFilter
from QVideo.lib.referencefilter import ReferenceFilter


__all__ = ['QReferenceFilter']


class QReferenceFilter(QVideoFilter):

    '''Widget of a :class:`~QVideo.lib.referencefilter.ReferenceFilter`, with
    its capture controls.

    A checkable group box with a *frames* spinbox that sets how many
    frames are averaged, a *Capture* button that starts the capture and a
    *Reset* button that forgets the reference.  Pressing *Capture* again
    during a capture starts the average over.

    A subclass sets ``display_name``, which is also the title of the
    box, and :attr:`filterClass`::

        class QBiasFilter(QReferenceFilter):
            display_name = 'Bias'
            filterClass = BiasFilter

    Parameters
    ----------
    parent : QtWidgets.QWidget or None
        Parent widget.

    Class Attributes
    ----------------
    filterClass : type
        The :class:`~QVideo.lib.referencefilter.ReferenceFilter` that the
        widget makes and controls.
    display_category : str
        Defaults to ``'Calibration'``.
    '''

    display_category = 'Calibration'
    filterClass = ReferenceFilter

    def __init__(self,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent, self.display_name)

    @property
    def videoFilter(self) -> ReferenceFilter:
        '''The :class:`~QVideo.lib.referencefilter.ReferenceFilter` that this
        widget controls.'''
        return cast(ReferenceFilter, super().videoFilter)

    def _setupUi(self) -> None:
        super()._setupUi()
        self._layout.addWidget(QtWidgets.QLabel('frames'))
        self._nFramesBox = SpinBox(
            value=self.videoFilter.nFrames,
            bounds=(1, 256), int=True)
        self._layout.addWidget(self._nFramesBox)
        self._captureButton = QtWidgets.QPushButton('Capture', self)
        self._layout.addWidget(self._captureButton)
        self._resetButton = QtWidgets.QPushButton('Reset', self)
        self._layout.addWidget(self._resetButton)

    def _connectSignals(self) -> None:
        super()._connectSignals()
        self._nFramesBox.valueChanged.connect(self._setNFrames)
        self._captureButton.clicked.connect(self._capture)
        self._resetButton.clicked.connect(self._reset)

    @QtCore.Slot(object)
    def _setNFrames(self, value: int) -> None:
        self.videoFilter.nFrames = int(value)
        with QtCore.QSignalBlocker(self._nFramesBox):
            self._nFramesBox.setValue(self.videoFilter.nFrames)

    @QtCore.Slot(bool)
    def _capture(self, _checked: bool = False) -> None:
        self.videoFilter.capture()

    @QtCore.Slot(bool)
    def _reset(self, _checked: bool = False) -> None:
        self.videoFilter.reset()
