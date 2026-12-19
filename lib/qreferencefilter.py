'''The widget of a :class:`~QVideo.lib.referencefilter.ReferenceFilter`.'''
from __future__ import annotations

from typing import cast

from qtpy import QtCore, QtWidgets
from pyqtgraph import SpinBox

from QVideo.lib.qvideofilter import QVideoFilter
from QVideo.lib.referencefilter import ReferenceFilter


__all__ = ['QReferenceFilter']

#: How often [ms] the widget asks whether a capture is complete.
_WATCH_EVERY = 100


class QReferenceFilter(QVideoFilter):

    '''Widget of a :class:`ReferenceFilter`, with its capture controls.

    A checkable group box with a *frames* spinbox that sets how many
    frames are averaged, a *Capture* button that starts the capture and a
    *Reset* button that forgets the reference.  *Capture* is disabled
    while frames are being averaged.

    A subclass sets :attr:`display_name`, which is also the title of the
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
        The :class:`ReferenceFilter` that the widget makes and controls.
    display_category : str
        Defaults to ``'Calibration'``.
    '''

    display_category = 'Calibration'
    filterClass: type[ReferenceFilter] = ReferenceFilter

    def __init__(self,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent, self.display_name, self.filterClass())

    @property
    def videoFilter(self) -> ReferenceFilter:
        '''The :class:`ReferenceFilter` that this widget controls.'''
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
        # The filter finishes a capture in the thread of the pipeline, and
        # a plain filter cannot queue a call to this one: the widget asks.
        self._watch = QtCore.QTimer(self)
        self._watch.setInterval(_WATCH_EVERY)

    def _connectSignals(self) -> None:
        super()._connectSignals()
        self._nFramesBox.valueChanged.connect(self._setNFrames)
        self._captureButton.clicked.connect(self._capture)
        self._resetButton.clicked.connect(self._reset)
        self._watch.timeout.connect(self._onTimeout)

    @QtCore.Slot(object)
    def _setNFrames(self, value: int) -> None:
        self.videoFilter.nFrames = int(value)
        with QtCore.QSignalBlocker(self._nFramesBox):
            self._nFramesBox.setValue(self.videoFilter.nFrames)

    @QtCore.Slot(bool)
    def _capture(self, _checked: bool = False) -> None:
        self._captureButton.setEnabled(False)
        self.videoFilter.capture()
        self._watch.start()

    @QtCore.Slot()
    def _onTimeout(self) -> None:
        '''Enable *Capture* again when the filter has what it needs.'''
        if not self.videoFilter.isCapturing:
            self._watch.stop()
            self._captureButton.setEnabled(True)

    @QtCore.Slot(bool)
    def _reset(self, _checked: bool = False) -> None:
        self.videoFilter.reset()
        self._onTimeout()           # a capture in progress is over
