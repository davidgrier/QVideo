'''A rack of filter widgets that filters a live source on a worker thread.'''
from collections.abc import Iterator
from typing import TYPE_CHECKING, cast

from qtpy import QtCore, QtWidgets, QtGui
import pyqtgraph as pg

from QVideo.lib.videofilter import VideoFilter, prepare, renderPipeline

from QVideo.lib.qvideofilter import QVideoFilter
from QVideo.lib.qfilterpipeline import QFilterPipeline
from QVideo.lib.videotypes import Image

if TYPE_CHECKING:
    from QVideo.lib.qvideosource import QVideoSource


__all__ = ['QFilterRack']


class _DragHandle(QtWidgets.QLabel):
    '''Grip that initiates slot reordering via mouse drag.

    Signals
    -------
    dragging : QtCore.QPoint
        Global cursor position, emitted continuously during a left-button drag.
    dropped : QtCore.QPoint
        Global cursor position, emitted on left-button release.
    '''

    dragging = QtCore.Signal(QtCore.QPoint)
    dropped = QtCore.Signal(QtCore.QPoint)

    def __init__(self, parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__('⋮', parent)
        self.setFixedWidth(14)
        self.setAlignment(QtCore.Qt.AlignmentFlag.AlignCenter)
        self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)

    def mousePressEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.setCursor(QtCore.Qt.CursorShape.ClosedHandCursor)
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QtGui.QMouseEvent) -> None:
        if event.buttons() & QtCore.Qt.MouseButton.LeftButton:
            self.dragging.emit(QtGui.QCursor.pos())
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QtGui.QMouseEvent) -> None:
        self.setCursor(QtCore.Qt.CursorShape.OpenHandCursor)
        if event.button() == QtCore.Qt.MouseButton.LeftButton:
            self.dropped.emit(QtGui.QCursor.pos())
        super().mouseReleaseEvent(event)


class _FilterSlot(QtWidgets.QWidget):
    '''Wraps one :class:`~QVideo.lib.qvideofilter.QVideoFilter` with a
    drag handle and a × close button.

    The drag handle (⋮) and close button are shown only when the slot
    is editable.  A 3 px highlight bar is shown across the top of the
    slot while another slot is being dragged over it.

    Signals
    -------
    removeRequested : object
        Emitted when × is clicked, carrying this slot.
    dropRequested : object, QtCore.QPoint
        Emitted on drag release, carrying this slot and the global drop
        position.
    hoverRequested : object, QtCore.QPoint
        Emitted during drag, carrying this slot and the current global
        position.
    '''

    removeRequested = QtCore.Signal(object)
    dropRequested = QtCore.Signal(object, QtCore.QPoint)
    hoverRequested = QtCore.Signal(object, QtCore.QPoint)

    def __init__(self,
                 widget: QVideoFilter,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.widget = widget
        self._setupUi()
        self._connectSignals()

    def _setupUi(self) -> None:
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._handle = _DragHandle(self)
        layout.addWidget(self._handle)
        layout.addWidget(self.widget)
        self._closeButton = QtWidgets.QPushButton('×', self)
        self._closeButton.setFixedSize(18, 18)
        self._closeButton.setFlat(True)
        self._dropIndicator = QtWidgets.QFrame(self)
        self._dropIndicator.setFixedHeight(3)
        self._dropIndicator.setStyleSheet('background: palette(highlight);')
        self._dropIndicator.setVisible(False)

    def _connectSignals(self) -> None:
        self._closeButton.clicked.connect(self._requestRemove)
        self._handle.dropped.connect(self._requestDrop)
        self._handle.dragging.connect(self._requestHover)

    @QtCore.Slot()
    def _requestRemove(self) -> None:
        self.removeRequested.emit(self)

    @QtCore.Slot(QtCore.QPoint)
    def _requestDrop(self, pos: QtCore.QPoint) -> None:
        self.dropRequested.emit(self, pos)

    @QtCore.Slot(QtCore.QPoint)
    def _requestHover(self, pos: QtCore.QPoint) -> None:
        self.hoverRequested.emit(self, pos)

    def setEditable(self, editable: bool) -> None:
        '''Show or hide the drag handle and close button.

        Parameters
        ----------
        editable : bool
            ``True`` to show edit controls; ``False`` to hide them.
        '''
        self._handle.setVisible(editable)
        self._closeButton.setVisible(editable)

    def setHighlighted(self, highlighted: bool) -> None:
        '''Show or hide the drop-target indicator.

        Parameters
        ----------
        highlighted : bool
            ``True`` to show the 3 px highlight bar; ``False`` to hide it.
        '''
        self._dropIndicator.setVisible(highlighted)

    def resizeEvent(self, event: QtGui.QResizeEvent) -> None:
        super().resizeEvent(event)
        btn = self._closeButton
        btn.move(self.width() - btn.width() - 2, 2)
        btn.raise_()
        self._dropIndicator.resize(self.width(), 3)
        self._dropIndicator.move(0, 0)
        self._dropIndicator.raise_()


class _FilterPicker(QtWidgets.QDialog):
    '''Dialog for choosing a filter to add to the rack, by category.'''

    def __init__(self,
                 registry: dict[str, type[QVideoFilter]],
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self._setupUi(registry)
        self._connectSignals()

    def _setupUi(self, registry: dict[str, type[QVideoFilter]]) -> None:
        self.setWindowTitle('Add Filter')
        layout = QtWidgets.QVBoxLayout(self)
        self._tree = QtWidgets.QTreeWidget()
        self._tree.setHeaderHidden(True)
        self._tree.setRootIsDecorated(True)
        categories: dict[str, QtWidgets.QTreeWidgetItem] = {}
        for name, klass in sorted(registry.items()):
            category = klass.display_category or 'Other'
            if category not in categories:
                cat_item = QtWidgets.QTreeWidgetItem(self._tree, [category])
                cat_item.setFlags(
                    cat_item.flags() & ~QtCore.Qt.ItemFlag.ItemIsSelectable)
                categories[category] = cat_item
            QtWidgets.QTreeWidgetItem(categories[category], [name])
        self._tree.expandAll()
        layout.addWidget(self._tree)
        ok = QtWidgets.QDialogButtonBox.StandardButton.Ok
        cancel = QtWidgets.QDialogButtonBox.StandardButton.Cancel
        self._buttons = QtWidgets.QDialogButtonBox(ok | cancel)
        layout.addWidget(self._buttons)

    def _connectSignals(self) -> None:
        self._tree.itemDoubleClicked.connect(self._chosen)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

    @QtCore.Slot(QtWidgets.QTreeWidgetItem, int)
    def _chosen(self, item: QtWidgets.QTreeWidgetItem, _column: int) -> None:
        '''A filter (not a category) was double-clicked: take it.'''
        if item.parent():
            self.accept()

    def selected(self) -> str | None:
        '''Return the selected filter display name, or ``None``.'''
        items = self._tree.selectedItems()
        if not items:
            return None
        item = items[0]
        return item.text(0) if item.parent() else None


class QFilterRack(QtWidgets.QWidget):

    '''A dynamic, reorderable rack of
    :class:`~QVideo.lib.qvideofilter.QVideoFilter` widgets that filters a
    live source.

    Filters are added interactively via an "Add filter…" toolbar button
    or programmatically via :meth:`add` / :meth:`addByName`.  Each slot
    carries a × button to remove the filter and, when :attr:`editable`
    is ``True``, a ⋮ drag handle to reorder it.  With ``editable=False``
    the rack is a fixed panel of filters.

    The rack owns a :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline`
    that follows it: the pipeline runs the switched-on filters, in order,
    on a worker thread, so a slow filter never stalls the interface or the
    camera, and it keeps the newest frame when it falls behind.
    Connect consumers to ``pipeline``, not to the raw source, so
    that they share one filtered stream::

        rack = QFilterRack(source=camera)
        screen.source = rack.pipeline

    The pipeline stops when the application quits and when the rack is
    deleted, so a rack needs no explicit shutdown.  Closing a window only
    hides the rack: call ``rack.pipeline.stop()`` to stop it sooner.

    Calling the rack applies the filters to a frame in the caller's
    thread, which suits recorded frames.

    Parameters
    ----------
    parent : QtWidgets.QWidget or None
        Parent widget.  Default: ``None``.
    editable : bool
        If ``False``, the toolbar, drag handles, and close buttons are
        all hidden.  Default: ``True``.
    source : QVideoSource or None
        Provider of the frames to filter.  It can be set later.
        Default: ``None``.
    depth : int
        Frames the pipeline may queue while its filters are busy.
        Default: ``1``, which always processes the newest.
    '''

    #: Emitted when the filters or their order change, or one is switched
    #: on or off.
    filtersChanged = QtCore.Signal()

    def __init__(self,
                 parent: QtWidgets.QWidget | None = None,
                 editable: bool = True,
                 source: 'QVideoSource | None' = None,
                 depth: int = 1) -> None:
        super().__init__(parent)
        self._editable = editable
        self._setupUi()
        self.pipeline = QFilterPipeline(source, rack=self, depth=depth)
        self.destroyed.connect(self.pipeline.stop)

    @property
    def source(self) -> 'QVideoSource | None':
        '''The source whose frames are filtered.'''
        return self.pipeline.upstream

    @source.setter
    def source(self, source: 'QVideoSource | None') -> None:
        self.pipeline.upstream = source

    def _setupUi(self) -> None:
        outer = QtWidgets.QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self._toolbar = self._makeToolbar()
        self._toolbar.setVisible(self._editable)
        outer.addWidget(self._toolbar)
        self._slots = QtWidgets.QVBoxLayout()
        self._slots.setContentsMargins(0, 0, 0, 0)
        self._slots.setSpacing(0)
        outer.addLayout(self._slots)
        outer.addStretch()

    def _makeToolbar(self) -> QtWidgets.QWidget:
        bar = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(bar)
        layout.setContentsMargins(4, 4, 4, 0)
        btn = QtWidgets.QPushButton('Add filter…')
        btn.clicked.connect(self._addFilterDialog)
        layout.addWidget(btn)
        export_btn = QtWidgets.QPushButton('Export…')
        export_btn.clicked.connect(self._exportDialog)
        layout.addWidget(export_btn)
        layout.addStretch()
        return bar

    def _slotAt(self, index: int) -> '_FilterSlot | None':
        item = self._slots.itemAt(index)
        return cast('_FilterSlot | None', item.widget()) if item else None

    def _iterSlots(self) -> Iterator['_FilterSlot']:
        for i in range(self._slots.count()):
            if slot := self._slotAt(i):
                yield slot

    def __call__(self, image: Image,
                 levels: tuple[float, float] | None = None
                 ) -> Image | None:
        '''Apply all registered filters to *image* in order.

        A ``uint16`` frame is scaled to ``uint8`` between *levels* before
        any filter that is not
        :attr:`~QVideo.lib.videofilter.VideoFilter.deep`, as the pipeline
        does.

        Parameters
        ----------
        image : Image
            Input frame.
        levels : tuple[float, float], optional
            The pixel values of *image* that are black and white.  The
            default is the whole range of the type.

        Returns
        -------
        Image or None
            Frame after all enabled filters have been applied, or
            ``None`` if a filter has no result yet (a sample-and-hold
            before its first sample); the filters after it are not called.
        '''
        result: Image | None = image
        for slot in self._iterSlots():
            if slot.widget.isChecked():
                result, levels = prepare(slot.widget.videoFilter, result,
                                         levels)
            result = slot.widget(result)
            if result is None:
                return None
        return result

    def __iter__(self) -> Iterator[QVideoFilter]:
        return (slot.widget for slot in self._iterSlots())

    def activeFilters(self) -> list[VideoFilter]:
        '''The filters that are switched on, in pipeline order.

        These are the :class:`~QVideo.lib.videofilter.VideoFilter`
        objects, not the widgets, so they can be handed to a
        :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` on another thread.
        '''
        return [widget.videoFilter for widget in self if widget.isChecked()]

    @QtCore.Slot(object, object)
    def switchOff(self, video_filter: VideoFilter, error: Exception) -> None:
        '''Switch off the widget that holds *video_filter*.

        Connected to
        ``QFilterPipeline.filterFailed``.

        Parameters
        ----------
        video_filter : VideoFilter
            The filter that failed.
        error : Exception
            The exception it raised.
        '''
        for widget in self:
            if widget.videoFilter is video_filter:
                widget.switchOff(error)

    @property
    def filters(self) -> list[QVideoFilter]:
        '''Read-only list of registered filter widgets in pipeline order.'''
        return [slot.widget for slot in self._iterSlots()]

    @property
    def editable(self) -> bool:
        '''bool: whether the user can add, remove, or reorder filters.'''
        return self._editable

    @editable.setter
    def editable(self, value: bool) -> None:
        self._editable = value
        self._toolbar.setVisible(value)
        for slot in self._iterSlots():
            slot.setEditable(value)

    def add(self, video_filter: QVideoFilter) -> None:
        '''Add a filter widget to the end of the rack.

        Parameters
        ----------
        video_filter : QVideoFilter
            Filter widget to add.

        Raises
        ------
        TypeError
            If *video_filter* is not a
            :class:`~QVideo.lib.qvideofilter.QVideoFilter` instance.
        '''
        if not isinstance(video_filter, QVideoFilter):
            raise TypeError(f'expected QVideoFilter, '
                            f'got {type(video_filter).__name__}')
        slot = _FilterSlot(video_filter, self)
        slot.removeRequested.connect(self._removeSlot)
        slot.dropRequested.connect(self._moveSlot)
        slot.hoverRequested.connect(self._hoverSlot)
        slot.setEditable(self._editable)
        self._slots.addWidget(slot)
        video_filter.toggled.connect(self.filtersChanged)
        self.adjustSize()
        self.filtersChanged.emit()

    @classmethod
    def availableFilters(cls) -> dict[str, type[QVideoFilter]]:
        '''Return the filters that the rack can offer, by display name.

        Returns
        -------
        dict[str, type[QVideoFilter]]
            Each
            :attr:`~QVideo.lib.qvideofilter.QVideoFilter.display_name`
            of an exported
            :class:`~QVideo.lib.qvideofilter.QVideoFilter` with a
            non-empty display name, mapped to its class and sorted by
            name.  Iterate it for the names; index it for a class.
        '''
        import QVideo.filters as videofilters  # not at import: it needs lib
        classes = (getattr(videofilters, name, None)
                   for name in videofilters.__all__)
        return dict(sorted(
            (klass.display_name, klass) for klass in classes
            if isinstance(klass, type) and issubclass(klass, QVideoFilter)
            and klass.display_name))

    def addByName(self, name: str) -> None:
        '''Instantiate a filter by display name and add it to the rack.

        Parameters
        ----------
        name : str
            :attr:`~QVideo.lib.qvideofilter.QVideoFilter.display_name` of
            the filter to add.

        Raises
        ------
        ValueError
            If *name* does not match any registered filter.
        '''
        klass = self.availableFilters().get(name)
        if klass is None:
            raise ValueError(f'{name!r} is not a known filter')
        self.add(klass())  # pyright: ignore[reportCallIssue]

    def exportPipeline(self) -> str:
        '''Generate Python source that implements the current enabled pipeline.

        Each enabled filter whose
        :meth:`~QVideo.lib.videofilter.VideoFilter.to_code` returns a
        :class:`~QVideo.lib.videofilter.FilterCode` contributes one code
        block to the generated function.  Filters that are unchecked or
        whose ``to_code`` returns ``None`` are silently skipped with a
        comment.

        Returns
        -------
        str
            Source of a ``filter.py`` module defining
            ``filter(image: np.ndarray) -> np.ndarray``.
        '''
        fragments, skipped = [], []
        for widget in self:
            if widget.isChecked():
                code = widget.videoFilter.to_code()
                if code is None:
                    skipped.append(type(widget.videoFilter).__name__)
                else:
                    fragments.append(code)
        return renderPipeline(fragments, skipped)

    @QtCore.Slot()
    def _exportDialog(self) -> None:
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, 'Export Pipeline', 'filter.py', 'Python files (*.py)')
        if not path:
            return
        try:
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(self.exportPipeline())
        except OSError as error:
            QtWidgets.QMessageBox.warning(
                self, 'Export Pipeline',
                f'The pipeline was not exported: {error}.')

    @QtCore.Slot(object)
    def _removeSlot(self, slot: '_FilterSlot') -> None:
        self._slots.removeWidget(slot)
        slot.deleteLater()
        self.adjustSize()
        self.filtersChanged.emit()

    def _slotUnder(self, global_pos: QtCore.QPoint) -> '_FilterSlot | None':
        '''The slot at *global_pos*, or ``None``.'''
        pos = self.mapFromGlobal(global_pos)
        return next((s for s in self._iterSlots()
                     if s.geometry().contains(pos)), None)

    @QtCore.Slot(object, QtCore.QPoint)
    def _hoverSlot(self,
                   slot: '_FilterSlot',
                   hover_pos: QtCore.QPoint) -> None:
        target = self._slotUnder(hover_pos)
        for s in self._iterSlots():
            s.setHighlighted(s is target and s is not slot)

    @QtCore.Slot(object, QtCore.QPoint)
    def _moveSlot(self,
                  slot: '_FilterSlot',
                  drop_pos: QtCore.QPoint) -> None:
        for s in self._iterSlots():
            s.setHighlighted(False)
        target = self._slotUnder(drop_pos)
        if target is None or target is slot:
            return
        target_index = self._slots.indexOf(target)
        self._slots.removeWidget(slot)
        self._slots.insertWidget(target_index, slot)
        self.filtersChanged.emit()

    @QtCore.Slot()
    def _addFilterDialog(self) -> None:
        available = self.availableFilters()
        if not available:
            return
        picker = _FilterPicker(available, self)
        if picker.exec() == QtWidgets.QDialog.DialogCode.Accepted:
            name = picker.selected()
            if name:
                self.addByName(name)

    @classmethod
    def example(cls) -> None:  # pragma: no cover
        '''Display an empty, editable filter rack.'''
        pg.mkQApp()
        rack = cls()
        rack.show()
        pg.exec()


if __name__ == '__main__':  # pragma: no cover
    QFilterRack.example()
