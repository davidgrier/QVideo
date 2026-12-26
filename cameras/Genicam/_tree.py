'''Camera property tree for GenICam cameras.'''
from typing import Any, ClassVar
import math
import threading
import time
from collections.abc import Sequence
from qtpy import QtCore
from QVideo.lib import QCameraTree
from QVideo.lib._writequeue import Batch, WriteQueue
from QVideo.cameras.Genicam import QGenicamCamera
from genicam.genapi import EAccessMode, EVisibility
import logging


logger = logging.getLogger(__name__)

_MICROSECOND_UNITS = frozenset({'us', 'µs', 'μs'})

#: The widest range of whole numbers that gets a slider.
_MAX_SLIDER_RANGE = 1e9

__all__ = ['QGenicamTree']


class QGenicamTree(QCameraTree):

    '''Camera property tree for
    :class:`~QVideo.cameras.Genicam.QGenicamCamera`.

    Builds a :class:`~QVideo.lib.qcameratree.QCameraTree` from the camera's
    GenICam node map and exposes visibility and per-feature enable/disable
    controls.

    The tree follows a camera that changes by itself (``Gain`` adjusted by
    auto-exposure, ``GainAuto`` reverting from ``"Once"`` to ``"Off"``):
    it names the nodes that it shows to the camera
    (:meth:`~QVideo.lib.qcamera.QCamera.watch`), which asks the device what
    changed only when something can have, and the tree refreshes values,
    limits and which nodes are writable when the camera reports a change
    (``propertiesChanged``).  Nothing polls.

    Parameters
    ----------
    camera : QGenicamCamera or None
        Camera instance to use.  If ``None``, the tree opens a camera of
        its :attr:`_cameraClass` from ``cameraID``.
    cameraID : int
        Index of the camera to open.  Used only when *camera* is
        ``None``.  Default: ``0``.
    visibility : EVisibility
        Maximum GenICam visibility level to display.
        Default: ``EVisibility.Guru``.
    controls : list of str or None
        If given, only nodes whose names appear in this list are shown;
        all others are hidden.  Default: :attr:`_DEFAULT_CONTROLS`, which
        is ``None`` (show all) unless a subclass sets it.
    *args :
        Forwarded to :class:`~QVideo.lib.qcameratree.QCameraTree`.
    **kwargs :
        Forwarded to :class:`~QVideo.lib.qcameratree.QCameraTree`.
    '''

    #: The controls that most cameras offer, by their SFNC names.
    STANDARD_CONTROLS = (
        'ReverseX',
        'ReverseY',
        'AcquisitionFrameRate',
        'AcquisitionResultingFrameRate',
        'ExposureTime',
        'ExposureAuto',
        'Gain',
        'GainAuto',
        'GammaEnable',
        'Gamma',
        'BlackLevel',
        'Width',
        'Height',
        'OffsetX',
        'OffsetY',
    )

    #: The camera class of a tree for one vendor; its subclass sets it.
    _cameraClass: type[QGenicamCamera] | None = None

    #: The controls to show when the caller names none, or ``None`` for
    #: all of them.
    _DEFAULT_CONTROLS: tuple[str, ...] | None = None

    #: Settings that the tree applies to the camera, those that the camera
    #: has, so that the controls start in a known state.  Gamma is 1 and
    #: off, as scientific applications expect.  The frame rate is enabled:
    #: while it is not, the camera makes the frame rate read-only and the
    #: tree shows no control that could enable it.  A vendor tree that sets
    #: its own defaults starts from these.
    _DEFAULT_SETTINGS: ClassVar[dict[str, object]] = dict(
        Gamma=1.0,
        GammaEnable=False,
        AcquisitionFrameRateEnable=True,
    )

    #: Emitted, from the worker thread, with the states of the nodes
    #: that it read: ``(states, values)``.
    _refreshed = QtCore.Signal(object)

    def __init__(self, *args,
                 camera: QGenicamCamera | None = None,
                 cameraID: int = 0,
                 visibility: EVisibility = EVisibility.Guru,
                 controls: Sequence[str] | None = None,
                 **kwargs) -> None:
        if camera is None:
            camera = self._cameraClass(cameraID=cameraID)
        present = camera.state(self._DEFAULT_SETTINGS)
        settings = {key: value
                    for key, value in self._DEFAULT_SETTINGS.items()
                    if key in present}
        if settings:
            camera.settings = settings
        controls = controls or self._DEFAULT_CONTROLS
        self._scaleFactors: dict[str, float] = {}
        self._decParams: set[str] = set()
        self._unknown: set[str] = set()     # not offered by the camera yet
        self._visibilities: dict[str, int] = {}
        # The nodes are read in a worker thread (see _refresh); until the
        # tree is built, and in a tree that is not threaded, here.
        self._reads: WriteQueue | None = None
        self._wantValues = False
        self._wantLock = threading.Lock()
        self._readsEmitted = self._readsShown = 0
        description = self.description(camera)
        super().__init__(camera, description, *args, **kwargs)
        if self._queue is not None:
            self._reads = WriteQueue(self._readWork, f'{type(self).__name__} '
                                     'reader')
            self._refreshed.connect(self._showRefreshed)
        self._visibility = visibility
        self.controls = controls
        self.visibility = visibility
        self._updateEnabled()

    def description(self,
                    camera: QGenicamCamera) -> list[dict]:
        '''Return a list of dicts describing the node map.

        The camera describes its nodes as plain data
        (:meth:`~QVideo.cameras.Genicam.QGenicamCamera.nodeTree`), so the
        same tree works for a camera in a process of its own.
        '''
        root = camera.nodeTree()
        if not root:
            return []
        return self.describe(root).get('children', [])

    def describe(self, node: dict[str, Any]) -> dict[str, Any]:
        '''Return the description of *node* for the parameter tree.

        Records the names and visibilities of the nodes, and the scale
        and step of the floats.
        '''
        this = dict(node)
        self._visibilities[node['name']] = node['visibility']
        if node.get('unknown'):
            self._unknown.add(node['name'])
        if 'children' in node:
            this['children'] = [self.describe(c) for c in node['children']]
        elif node.get('type') == 'float':
            self._describeFloat(this)
        self._makeSlider(this)
        return this

    @staticmethod
    def _makeSlider(this: dict[str, Any]) -> None:
        '''Make a number that has a range, and is not read only, a slider.

        A range of billions has no use for a slider, so it stays a spin box.
        '''
        if this.get('type') not in ('int', 'float') or this.get('readonly'):
            return
        low, high = this.get('min'), this.get('max')
        if low is None or high is None or not low < high:
            return
        if not (math.isfinite(low) and math.isfinite(high)):
            return
        if this['type'] == 'int' and high - low > _MAX_SLIDER_RANGE:
            return
        this['int'] = this['type'] == 'int'
        this['type'] = 'sliderspin'

    def _describeFloat(self, this: dict[str, Any]) -> None:
        '''Apply units, scale and step to the float description *this*.'''
        name = this['name']
        unit = this.pop('unit', None)
        step = this.pop('step', None)
        if unit in _MICROSECOND_UNITS:
            scale = 1e-6
            self._scaleFactors[name] = scale
            this['siPrefix'] = True
            unit = 's'
        else:
            scale = 1.0
        value = this['value'] * scale
        this['value'] = this['default'] = value
        lo = this['min'] = this['min'] * scale
        hi = this['max'] = this['max'] * scale
        this['units'] = unit
        if step is not None:
            this['step'] = step * scale
        if lo > 0 and hi / lo > 100:
            self._decParams.add(name)
            if value > 0:
                this['step'] = 10 ** (math.floor(math.log10(value)) - 1)

    def _connectSignals(self) -> None:
        super()._connectSignals()
        for item in self.listAllItems():
            p = item.param
            p.sigValueChanged.connect(self._handleItemChanges)

    def _toCamera(self, key: str, value: Any) -> Any:
        '''Return the value of control *key* in the units of the node.'''
        scale = self._scaleFactors.get(key)
        return value if scale is None else value / scale

    def _fromCamera(self, key: str, value: Any) -> Any:
        '''Return the value of node *key* in the units of the control.'''
        scale = self._scaleFactors.get(key)
        return value if scale is None else value * scale

    def _readback(self) -> dict:
        '''Read all of the properties of the camera (in the worker thread).'''
        return self.camera.state()

    def _announce(self, values: dict) -> None:
        '''Say nothing: the nodes that a change touches are refreshed by
        :meth:`_showChanges`, which reads the camera, and announcing every
        setting after every change would make it do that after every
        change.'''

    @property
    def controls(self) -> Sequence[str] | None:
        '''Names of the nodes to show, or ``None`` to show all of them.'''
        return self._controls

    @controls.setter
    def controls(self, controls: Sequence[str] | None) -> None:
        self._controls = controls
        for item in self.listAllItems()[1:]:
            p = item.param
            name = p.opts['name']
            visible = controls is None or name in controls
            p.opts['visibility'] = (EVisibility(self._visibilities[name])
                                    if visible and name in self._visibilities
                                    else EVisibility.Invisible)
        self._updateVisible()

    @property
    def visibility(self) -> EVisibility:
        '''The highest GenICam visibility level that the tree shows.'''
        return self._visibility

    @visibility.setter
    def visibility(self, visibility: EVisibility) -> None:
        self._visibility = visibility
        self._updateVisible()

    @QtCore.Slot()
    def _handleItemChanges(self) -> None:
        if self._ignoreSync:
            return
        logger.debug('Handling item changes')
        self._updateVisible()

    def _show(self, values: dict, edits: dict[str, int]) -> None:
        '''Show the answer to a write, then refresh the shown nodes: a
        setting can lock others or change their limits, and only a read
        that follows the write sees it.'''
        super()._show(values, edits)
        self._refresh(values=False)

    def _updateVisible(self) -> None:
        '''Show the parameters that should be visible.

        Showing or hiding a row changes no value, but every change that
        pyqtgraph reports would make :meth:`_sync` read all of the
        camera's settings again, once for each row.
        '''
        with self._syncIgnored():
            for item in self.listAllItems()[1:]:
                p = item.param
                p.setOpts(visible=self.visible(p))
        self.camera.watch([name for _, name in self._visibleParams()])

    def visible(self, param) -> bool:
        '''Return whether *param* is shown: it is not an action, its
        visibility does not exceed :attr:`visibility`, and a group has a
        child that is shown.'''
        ptype = param.opts['type']
        if ptype in ('action', None):
            return False
        if ptype == 'group':
            return any(self.visible(c) for c in param.children())
        get = param.opts.get
        visibility = get('visibility', EVisibility.Invisible)
        return visibility <= self.visibility

    def _visibleParams(self) -> list[tuple[Any, str]]:
        '''Return the visible parameters that the camera has, with names.'''
        pairs = ((item.param, item.param.opts.get('name'))
                 for item in self.listAllItems()[1:])
        return [(p, name) for p, name in pairs
                if p.opts.get('visible', False) and name in self._visibilities]

    def _nodeState(self, params: list | None = None) -> tuple[list, dict]:
        '''Read the nodes of *params* together, under one lock.

        The camera thread holds the lock while it waits for a frame, so
        the interface asks for the nodes that it needs in one request.
        '''
        if params is None:
            params = self._visibleParams()
        states = self.camera.nodeState([name for _, name in params])
        return [(p, name) for p, name in params if name in states], states

    def _updateEnabled(self, params: list | None = None,
                       states: dict | None = None) -> None:
        if states is None:
            params, states = self._nodeState(params)
        for p, name in params:
            p.setOpts(enabled=states[name]['writable'])

    def _updateLimits(self, params: list | None = None,
                      states: dict | None = None) -> None:
        '''Refresh Parameter constraints from the live GenICam node values.

        Called after every property change so that dependent nodes (e.g.
        ``OffsetX`` range after a ``Width`` change) reflect the current
        hardware state in the UI.  Only visible leaf parameters are updated.
        '''
        if states is None:
            params, states = self._nodeState(params)
        for p, name in params:
            state = states[name]
            if state['access'] == EAccessMode.NA:
                continue
            kind, inc = state['kind'], state.get('inc')
            if kind == 'int':
                p.setOpts(limits=(state['min'], state['max']), step=inc)
            elif kind == 'float':
                scale = self._scaleFactors.get(name, 1.0)
                opts = {'limits': (state['min'] * scale,
                                   state['max'] * scale)}
                if name in self._decParams:
                    value = p.value()
                    if value > 0:
                        step = 10 ** (math.floor(math.log10(value)) - 1)
                        if inc is not None:
                            step = max(step, inc * scale)
                        opts['step'] = step
                elif inc is not None:
                    opts['step'] = inc * scale
                p.setOpts(**opts)
            elif kind == 'enum':
                p.setOpts(limits=state['entries'])

    def _scaledValue(self, name: str, state: dict) -> object:
        '''Return the value in a node's state, applying any scale factor.'''
        value = state.get('value')
        if value is not None and name in self._scaleFactors:
            value *= self._scaleFactors[name]
        return value

    def _updateValues(self, params: list | None = None,
                      states: dict | None = None) -> None:
        '''Refresh read-only Parameter values from the live GenICam node map.

        Called after every property change so that derived read-only nodes
        (e.g. ``AcquisitionResultingFrameRate``) reflect the current hardware
        state in the UI.  Only visible read-only leaf parameters are updated.
        Signals are blocked during the update to prevent re-entrant calls.
        '''
        if states is None:
            params, states = self._nodeState(params)
        for p, name in params:
            state = states[name]
            if state['access'] != EAccessMode.RO:
                continue
            if state['kind'] == 'register':
                continue
            value = self._scaledValue(name, state)
            if value is None:
                continue
            p.blockSignals(True)
            try:
                p.setValue(value)
            finally:
                p.blockSignals(False)

    @QtCore.Slot(object)
    def _showChanges(self, values: dict) -> None:
        '''Refresh the shown nodes: the camera changed something itself.

        The camera reports the values that changed (an automatic exposure
        settled, or a mode that turns itself off did), and what they
        change besides: the limits of other nodes, and which nodes can be
        written now (``ExposureTime`` again once the exposure is manual).
        All of it is read from the nodes that are shown, in one request, in
        a worker thread (see :meth:`_refresh`).  Nothing is sent back to the
        camera.

        Does nothing if the camera is no longer open (application
        shutdown), which would touch freed GenApi objects.
        '''
        if not self.camera.isOpen():
            return
        self._refresh(values=True)

    def _refresh(self, values: bool) -> None:
        '''Read the shown nodes and show their state: the limits, which
        can be written and the read-only values, and also the values that
        the user can change if *values*.

        The camera thread holds the lock while it waits for a frame, so a
        read in the interface thread would freeze the window for a frame:
        the nodes are read in a worker thread that keeps only the latest
        request, and shown when they arrive.  A tree that is not
        ``threaded`` reads here.
        '''
        names = [name for _, name in self._visibleParams()]
        with self._wantLock:
            self._wantValues = self._wantValues or values
        if self._reads is None:
            self._showStates(self._read(names), self._takeWant())
            return
        self._reads.put('states', names)

    def _takeWant(self) -> bool:
        '''Return whether a request asked for the values, and forget it.'''
        with self._wantLock:
            want, self._wantValues = self._wantValues, False
        return want

    def _read(self, names: list[str]) -> dict:
        '''Read the nodes *names* together, under one lock.'''
        if not self.camera.isOpen():
            return {}
        return self.camera.nodeState(names)

    def _readWork(self, batch: Batch) -> None:
        '''In the worker thread: read the nodes and hand them over.'''
        names, _ = batch['states']
        answer = (self._read(names), self._takeWant())
        self._readsEmitted += 1
        try:
            self._refreshed.emit(answer)
        except RuntimeError:                    # the tree was deleted
            logger.debug('the tree is gone: the nodes are dropped')

    @QtCore.Slot(object)
    def _showRefreshed(self, answer: tuple[dict, bool]) -> None:
        '''In the interface thread: show the nodes that the worker read.'''
        self._readsShown += 1
        self._showStates(*answer)

    def _showStates(self, states: dict, values: bool) -> None:
        '''Show the *states* of nodes; their values only if *values*, and
        never those that the user has changed since the camera last wrote.'''
        if not states or not self.camera.isOpen():
            return
        params = [(p, name) for p, name in self._visibleParams()
                  if name in states]
        with self._syncIgnored():
            self._updateLimits(params, states)
            for p, name in params:
                state = states[name]
                if state['access'] not in (EAccessMode.RO, EAccessMode.RW):
                    continue
                if state['kind'] == 'register':
                    continue  # raw memory: read once, when the tree is built
                fresh = name in self._unknown
                if not (values or fresh or state['access'] == EAccessMode.RO):
                    continue
                if self._outstanding(name):
                    continue
                value = self._scaledValue(name, state)
                if value is None:
                    continue
                p.setValue(value)
                if fresh:
                    p.setDefault(p.value())
                    p.setOpts(unknown=False)
                    self._unknown.discard(name)
            self._updateEnabled(params, states)

    def flush(self, timeout: float = 10.) -> bool:
        '''Wait for the writes, and for the nodes that were asked for, and
        show them (see :meth:`~QVideo.lib.qcameratree.QCameraTree.flush`).'''
        end = time.monotonic() + timeout
        if not super().flush(timeout):
            return False
        reads = self._reads
        if reads is None:
            return True
        while True:
            QtCore.QCoreApplication.processEvents()
            if reads.idle() and self._readsShown == self._readsEmitted:
                return True
            if time.monotonic() >= end:
                return False
            time.sleep(0.001)

    def stop(self) -> None:
        '''Stop the writer and the reader, and the video source.'''
        if self._reads is not None:
            self._reads.close()
        super().stop()


if __name__ == '__main__':  # pragma: no cover
    QGenicamTree.example()
