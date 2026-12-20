'''The widget of a filter: an enable box and the controls of its settings.

The filter itself, :class:`~QVideo.lib.videofilter.VideoFilter`, is plain
Python; a :class:`QVideoFilter` holds one and applies it when it is checked.
'''
from __future__ import annotations
import logging
from typing import ClassVar
from qtpy import QtCore, QtWidgets
import pyqtgraph as pg
from QVideo.lib.videotypes import Image
from QVideo.lib.videofilter import FilterCode, VideoFilter  # noqa: F401


logger = logging.getLogger(__name__)

__all__ = ['QVideoFilter']


class QVideoFilter(QtWidgets.QGroupBox):

    '''Widget wrapper for a :class:`~QVideo.lib.videofilter.VideoFilter` with
    an enable checkbox.

    Displays the filter as a checkable
    :class:`~pyqtgraph.Qt.QtWidgets.QGroupBox`.
    When checked the filter is applied to incoming frames; when unchecked
    frames pass through unchanged.

    Subclasses can extend the UI by overriding :meth:`_setupUi`.  The
    override should call ``super()._setupUi()`` first, then add widgets
    to ``self._layout``.

    Subclasses should set :attr:`display_name` to a short human-readable
    label.  :class:`~QVideo.lib.qfilterrack.QFilterRack` uses
    this to populate the "Add filter…" picker.

    Parameters
    ----------
    parent : QtWidgets.QWidget
        Parent widget.
    title : str
        Label displayed in the group box border.
    videoFilter : VideoFilter, optional
        The filter to apply when enabled.  The default is a new
        :attr:`filterClass`.

    Class Attributes
    ----------------
    filterClass : type[VideoFilter]
        The filter that the widget controls.  A widget that sets it needs
        no filter in its constructor, and ``Filter()`` can make the filter
        without the widget (and so without a ``QApplication``).
    display_name : str
        Human-readable name shown in the filter picker.  Empty string
        means the filter will not appear in the picker.
    display_category : str
        Category label used to group filters in the picker tree.
        Defaults to ``'Other'`` in the picker when empty.
    '''

    display_name: str = ''
    display_category: str = ''
    filterClass: ClassVar[type[VideoFilter] | None] = None

    def __init__(self,
                 parent: QtWidgets.QWidget | None,
                 title: str,
                 videoFilter: VideoFilter | None = None) -> None:
        super().__init__(title, parent)
        if videoFilter is None:
            if self.filterClass is None:
                raise TypeError(f'{type(self).__name__} needs a videoFilter '
                                'or a filterClass')
            videoFilter = self.filterClass()
        self._videoFilter = videoFilter
        self._setupUi()
        self._connectSignals()
        self.toggled.connect(self._clearError)

    @property
    def videoFilter(self) -> VideoFilter:
        '''The :class:`~QVideo.lib.videofilter.VideoFilter` applied when this
        widget is enabled.'''
        return self._videoFilter

    @videoFilter.setter
    def videoFilter(self, videoFilter: VideoFilter) -> None:
        if not isinstance(videoFilter, VideoFilter):
            raise TypeError(
                f'expected VideoFilter, got {type(videoFilter).__name__}')
        self._videoFilter = videoFilter

    def __call__(self, image: Image) -> Image | None:
        '''Apply the filter if enabled, otherwise return *image* unchanged.

        A filter that raises is logged once and switched off, so frames
        pass through unchanged until it is checked again.  Call from the
        GUI thread, as it changes the state of the widget.

        Parameters
        ----------
        image : Image
            Input frame.

        Returns
        -------
        Image or None
            Filtered frame if checked, otherwise *image* unchanged.
        '''
        if not self.isChecked():
            return image
        try:
            return self.videoFilter(image)
        except Exception as error:
            logger.exception(f'{type(self.videoFilter).__name__} failed and '
                             'was switched off')
            self.switchOff(error)
            return image

    def switchOff(self, error: Exception) -> None:
        '''Uncheck the filter and show *error* as the reason in its tooltip.

        Checking the filter again clears the message and retries it.

        Parameters
        ----------
        error : Exception
            The exception that made the filter fail.
        '''
        self.setToolTip(f'Switched off after an error: {error}')
        self.setChecked(False)

    def _setupUi(self) -> None:
        '''Configure the group box and create the horizontal layout.

        Subclasses should call ``super()._setupUi()`` and then add their
        own widgets to ``self._layout``.
        '''
        self.setCheckable(True)
        self.setChecked(False)
        self.setFlat(True)
        self._layout = QtWidgets.QHBoxLayout(self)
        self._layout.setContentsMargins(2, 5, 2, 5)

    def _connectSignals(self) -> None:
        '''Connect the signals of the widgets to the filter.

        Subclasses should call ``super()._connectSignals()`` and then
        connect their own signals.
        '''

    @QtCore.Slot(bool)
    def _clearError(self, checked: bool) -> None:
        '''Remove the failure message when the filter is switched on again.'''
        if checked:
            self.setToolTip('')

    @classmethod
    def example(cls: type[QVideoFilter]) -> None:  # pragma: no cover
        '''Demonstrate the filter widget.

        Intended to be called on a concrete subclass that supplies its
        own ``__init__`` defaults, not on :class:`QVideoFilter` directly.
        '''
        pg.mkQApp()
        widget = cls()  # pyright: ignore[reportCallIssue]
        widget.show()
        pg.exec()
