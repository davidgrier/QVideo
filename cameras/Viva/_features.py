'''Every feature of a GenICam camera, arranged by category.'''
import textwrap
from typing import Any, ClassVar

from qtpy import QtCore, QtWidgets
from pyqtgraph.parametertree import Parameter

from QVideo.cameras.Viva._tree import QVivaTree
from QVideo.lib.qcameratree import Changes, Description
from QVideo.lib._writequeue import Batch


__all__ = ['QVivaFeatureTree']

#: The rows at the top, which are not features of the camera.
_LEVEL, _SEARCH = '(level)', '(search)'

#: The request to read the open categories, in the queue of the writes.
_READ = ''

#: The widest range of whole numbers that gets a slider.
_MAX_SLIDER_RANGE = 1e9


class QVivaFeatureTree(QVivaTree):

    '''Every feature of a :class:`~QVideo.cameras.Viva.QVivaCamera`.

    Arranges the features in the categories of the camera, as the programs of
    the vendors do, for a setting that :class:`QVivaTree` does not show.  The
    categories are closed at first.  The row *Show* selects how much to show:
    GenICam gives every feature a level, ``Beginner``, ``Expert`` or
    ``Guru``.  The row *Search* shows the features whose name contains the
    text, of every level, and opens their categories.

    Only the features in open categories are read from the camera and
    follow it: a camera has hundreds.  The others have the values that they
    had when their category was last open.

    Commands are not shown, because some have lasting effects
    (``UserSetSave``, ``DeviceReset``); a script runs one with
    ``camera.execute(name)``.

    The tree applies the same settings to the camera as :class:`QVivaTree`
    when it opens.

    Parameters
    ----------
    visibility : str
        The highest level to show, one of :attr:`LEVELS`.  Default:
        ``'Beginner'``.
    *args, **kwargs :
        Forwarded to :class:`QVivaTree`: ``camera`` or ``cameraID``.
    '''

    #: The levels of GenICam, each of which includes the ones before it.
    LEVELS: ClassVar[tuple[str, ...]] = ('Beginner', 'Expert', 'Guru')

    def __init__(self, *args, visibility: str = 'Beginner',
                 **kwargs) -> None:
        self._checkLevel(visibility)
        self._firstLevel = visibility
        self._levels: dict[str, int] = {}       # of each feature
        self._labels: dict[str, str] = {}       # what a search looks at
        self._open: list[str] = []              # features that can be seen
        self._watching: list[str] = []
        self._text = ''
        self._opened: list[Parameter] | None = None     # before the search
        self._arranging = False
        super().__init__(*args, **kwargs)

    # ------------------------------------------------------------------
    # What the user chooses
    # ------------------------------------------------------------------

    @classmethod
    def _checkLevel(cls, level: str) -> None:
        if level not in cls.LEVELS:
            raise ValueError(f'{level!r} is not one of '
                             + ', '.join(cls.LEVELS))

    @property
    def visibility(self) -> str:
        '''The highest level of the features that are shown.'''
        return self._level.value()

    @visibility.setter
    def visibility(self, level: str) -> None:
        self._checkLevel(level)
        self._level.setValue(level)

    @property
    def search(self) -> str:
        '''The text that the names of the features must contain.'''
        return self._text

    @search.setter
    def search(self, text: str) -> None:
        self._search.setValue(text)

    # ------------------------------------------------------------------
    # The tree
    # ------------------------------------------------------------------

    def _describe(self, camera: Any, controls: Any) -> Description:
        '''Describe the features in their categories.'''
        entries = {entry['name']: entry for entry in super()._describe(
            camera, controls or list(camera.properties))}
        groups = self._describeGroup(camera.nodeTree(), entries)
        return [{'name': _LEVEL, 'title': 'Show', 'type': 'list',
                 'limits': list(self.LEVELS), 'value': self._firstLevel},
                {'name': _SEARCH, 'title': 'Search', 'type': 'str',
                 'value': ''},
                *groups]

    def _describeGroup(self, node: dict[str, Any],
                       entries: dict[str, dict]) -> Description:
        '''Describe the children of the category *node*.'''
        children = []
        for child in node['children']:
            name = child['name']
            if 'children' in child:
                inside = self._describeGroup(child, entries)
                if inside:
                    children.append({
                        'name': name, 'title': child['title'],
                        'type': 'group', 'expanded': False,
                        'syncExpanded': True, 'children': inside})
            elif name in entries:
                entry = self._plain(entries[name])
                if child['tip']:
                    entry['tip'] = textwrap.fill(child['tip'], 60)
                self._levels[name] = child['visibility']
                self._labels[name] = self._squeeze(name + ' '
                                                   + child['title'])
                children.append(entry)
        return children

    @staticmethod
    def _plain(entry: dict[str, Any]) -> dict[str, Any]:
        '''Make a whole number whose range is billions, such as an address, a
        spin box: a slider is of no use for it.'''
        if entry['type'] == 'sliderspin' and entry['int']:
            low, high = entry['limits']
            if high - low > _MAX_SLIDER_RANGE:
                entry['type'] = 'int'
        return entry

    @staticmethod
    def _squeeze(text: str) -> str:
        '''Return *text* as a search compares it: "frame rate" finds
        ``AcquisitionFrameRate``.'''
        return ''.join(text.split()).lower()

    def _createTree(self, description: Description | None) -> None:
        super()._createTree(description)
        self._level = self._parameters.pop(_LEVEL)
        self._search = self._parameters.pop(_SEARCH)
        for param in self._parameters.values():     # on the name, too
            for item in param.items:
                item.setToolTip(0, param.opts.get('tip', ''))
        self._arrange()

    def _setupUi(self) -> None:
        super()._setupUi()
        for param, tip in (
                (self._level, 'How much to show'),
                (self._search, 'Show the features, of every level, whose '
                 'name contains this')):
            for item in param.items:    # look like controls, always
                item.hideWidget = False
                item.widget.show()
                item.displayLabel.hide()
                item.widget.setToolTip(tip)
        self._widen()

    def _widen(self) -> None:
        '''Make room for the names that can be seen, up to half of the
        width.'''
        width = 0
        for item in self.listAllItems():
            if item.sizeHint(0).isValid() and self.visualItemRect(
                    item).isValid():
                width = max(width, item.sizeHint(0).width()
                            + (item.depth + 1) * self.indentation())
        self.setColumnWidth(0, max(self.columnWidth(0),
                                   min(width, self.width() // 2)))

    def _connectSignals(self) -> None:
        super()._connectSignals()
        self._search.sigValueChanging.connect(self._typed)
        self.itemExpanded.connect(self._follow)
        self.itemCollapsed.connect(self._follow)

    @QtCore.Slot(object, object)
    def _sync(self, root: Parameter, changes: Changes) -> None:
        '''Send the changes of the features to the camera, and follow those
        of the rows at the top.'''
        features = []
        for change in changes:
            if change[0] is self._level or change[0] is self._search:
                if change[1] == 'value':
                    self._text = self._search.value()
                    self._arrange()
            else:
                features.append(change)
        super()._sync(root, features)

    @QtCore.Slot(object, object)
    def _typed(self, param: Parameter, text: str) -> None:
        '''Search while the user types.'''
        if text != self._text:
            self._text = text
            self._arrange()

    # ------------------------------------------------------------------
    # Which rows are shown
    # ------------------------------------------------------------------

    def _groups(self, parent: Parameter | None = None) -> list[Parameter]:
        '''Return the categories.'''
        found = []
        for child in (parent or self._tree).children():
            if child.hasChildren():
                found += [child, *self._groups(child)]
        return found

    def _arrange(self) -> None:
        '''Show the features that the level or the search selects.  A search
        opens the categories, and its end closes them again.'''
        text = self._squeeze(self._text)
        level = self.LEVELS.index(self.visibility)
        shown = {name for name in self._parameters
                 if (text in self._labels[name] if text
                     else self._levels[name] <= level)}
        self._arranging = True
        try:
            groups = self._groups()
            if text and self._opened is None:
                self._opened = [g for g in groups if g.opts['expanded']]
            self._showRows(self._tree, shown)
            if text or self._opened is not None:
                for group in groups:
                    group.setOpts(expanded=bool(text)
                                  or group in self._opened)
            if not text:
                self._opened = None
        finally:
            self._arranging = False
        self._follow()

    def _showRows(self, parent: Parameter, shown: set[str]) -> bool:
        '''Show the features *shown* and the categories that have any.'''
        some = False
        for child in parent.children():
            if child is self._level or child is self._search:
                continue
            visible = (self._showRows(child, shown) if child.hasChildren()
                       else child.name() in shown)
            child.setOpts(visible=visible)
            some = some or visible
        return some

    # ------------------------------------------------------------------
    # The camera is asked about the open categories only
    # ------------------------------------------------------------------

    def _inOpen(self, parent: Parameter) -> list[str]:
        '''Return the names of the features under *parent* that are shown and
        whose categories are open.'''
        names = []
        for child in parent.children():
            if not child.opts['visible']:
                continue
            if child.hasChildren():
                if child.opts['expanded']:
                    names += self._inOpen(child)
            elif child.name() in self._parameters:
                names.append(child.name())
        return names

    def _followed(self) -> list[str]:
        return self._open

    @QtCore.Slot(QtWidgets.QTreeWidgetItem)
    def _follow(self, item: QtWidgets.QTreeWidgetItem | None = None) -> None:
        '''Follow the features that can be seen now, and read them.

        The worker thread reads them, because a read waits for a frame.
        '''
        if self._arranging:
            return
        names = self._inOpen(self._tree)
        if names == self._open:
            return
        self._open = names
        self._widen()
        if self._queue is None:
            self._show(*self._write({_READ: (None, 0)}))
        else:
            self._queue.put(_READ, None)

    def _write(self, batch: Batch) -> tuple[dict, dict[str, int]]:
        return super()._write({key: change for key, change in batch.items()
                               if key != _READ})

    def _readback(self) -> dict:
        names = self._open
        if names != self._watching:
            self.camera.watch(names)
            self._watching = names
        return self.camera.state(names)


if __name__ == '__main__':  # pragma: no cover
    QVivaFeatureTree.example()
