'''The broker between a camera and the browsers that want to control it.

Pairing lets a browser *look*.  To *change* the camera it asks, the operator
answers, and one browser at a time holds control.  The broker keeps that
policy, and carries what is said between the pages and the camera: it
describes the controls to a page, checks and applies each value that a page
sends, and tells the pages what the camera changed by itself or lost.

Plain Python, with no Qt and no ``aiohttp``.  It reports to the screen
through two callbacks (the screen turns them into signals) and speaks to the
pages through a :class:`~QVideo.screens.web._server.Hub`.  The gate on what a
page may set is :mod:`QVideo.screens.web._controls`.

**Threads.**  The camera calls run in a thread of the broker's own (``pool``),
never in the loop of the server or the thread of the interface, because a
call waits for the camera's lock.  :attr:`Access.lock
<QVideo.screens.web._access.Access.lock>` guards the sessions and the
``control`` of each viewer.  A page is not trusted.
'''
from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from QVideo.screens.web import _controls, _touch
from QVideo.screens.web._access import Access, Viewer
from QVideo.screens.web._server import Client, Hub
from QVideo.screens.web._touch import Touch

logger = logging.getLogger(__name__)

__all__ = ['Broker']

#: A browser that was refused control waits this long [s] before it can ask
#: again, so that a paired device cannot fill the screen with prompts.
_RETRY = 10.

#: Seconds that changed values wait, so that a camera that reports every
#: frame sends a page one message in a tenth of a second at most.
_VALUES_EVERY = 0.1


class Broker:

    '''Who controls the camera, and what is said between it and the pages.

    Parameters
    ----------
    access : Access
        The paired browsers.
    hub : Hub
        The way to the pages.
    secure : callable
        Returns whether the connection is encrypted.
    onViewers : callable
        Called without arguments when a browser's control changed.
    onRequest : callable
        Called with the ``id`` of a browser that asks to control the camera.
    onTouch : callable, optional
        Called with the ``id`` of a browser and the
        :class:`~QVideo.screens.web._touch.Touch` that it sent.

    Attributes
    ----------
    camera : QCamera or None
        The camera whose properties a page may change.
    lost : str or None
        Why the camera is gone.
    properties : sequence of str or None
        The names of the properties that a page may change (``None``: the
        usual ones).
    overHttp : bool
        Allow control without encryption.
    touch : str
        What the fingers can do on the page, in words for the operator and
        the page.  Empty: a page does not send touches.
    '''

    def __init__(self, access: Access, hub: Hub,
                 secure: Callable[[], bool],
                 onViewers: Callable[[], object],
                 onRequest: Callable[[str], object],
                 onTouch: Callable[[str, Touch], object] = (
                     lambda ident, touch: None)) -> None:
        self.access = access
        self.hub = hub
        self._secure = secure
        self._onViewers = onViewers
        self._onRequest = onRequest
        self._onTouch = onTouch
        self.camera: Any = None
        self.lost: str | None = None
        self.properties: Sequence[str] | None = None
        self.overHttp = False
        self.touch = ''
        self._marks: str | None = None      # as they were sent last
        self._pool: ThreadPoolExecutor | None = None
        self._held: dict[str, Any] = {}
        self._timer: asyncio.TimerHandle | None = None

    # ------------------------------------------------------------------
    # The thread of the camera
    # ------------------------------------------------------------------

    def open(self) -> None:
        '''Make the thread that talks to the camera (the server is up).'''
        self._pool = ThreadPoolExecutor(
            1, thread_name_prefix='QWebScreen-camera')

    def close(self) -> None:
        '''End it, and forget the values that were waiting.'''
        if self._pool is not None:
            self._pool.shutdown(wait=False, cancel_futures=True)
            self._pool = None
        self._timer = None
        self._held = {}
        self._marks = None

    # ------------------------------------------------------------------
    # Policy
    # ------------------------------------------------------------------

    def exposed(self) -> list[str]:
        '''Return the names of the properties that a page may change.'''
        if self.camera is None:
            return []
        return _controls.choose(self.camera.properties, self.properties)

    def state(self) -> tuple[bool, str]:
        '''Return whether a page can control the camera, and if not, why.'''
        if not self.touch and not self.exposed():
            return False, 'there is nothing to control'
        if self.lost is not None:
            return False, 'the camera was lost'
        if not self.access.required:
            return False, 'pairing is off'
        if not (self._secure() or self.overHttp):
            return False, 'control needs a secure connection (https)'
        return True, ''

    def controller(self) -> str | None:
        '''The ``id`` of the browser that controls the camera, or ``None``.'''
        with self.access.lock:
            for viewer in self.access.sessions.values():
                if viewer.control == 'granted':
                    return viewer.ident
        return None

    def grant(self, ident: str) -> bool:
        '''Let the browser *ident* control the camera, and nobody else.

        A browser that controlled it before is told that it does not.

        Returns
        -------
        bool
            ``False`` if there is no such browser or control is not
            available.
        '''
        if not self.state()[0]:
            return False
        with self.access.lock:
            viewer = self.access.sessions.get(ident)
            if viewer is None:
                return False
            changed = [v for v in self.access.sessions.values()
                       if v.control == 'granted' and v is not viewer]
            for other in changed:
                other.control = 'none'
            viewer.control = 'granted'
        for other in changed:
            self.notify(other, 'revoked')
            self._onTouch(other.ident, Touch('cancel'))
        self.notify(viewer, 'granted')
        self._onViewers()
        return True

    def deny(self, ident: str) -> None:
        '''Refuse the request of the browser *ident* to control the camera.

        The browser can ask again after a few seconds.
        '''
        with self.access.lock:
            viewer = self.access.sessions.get(ident)
            if viewer is None or viewer.control != 'requested':
                return
            viewer.control = 'none'
            viewer.deniedAt = time.monotonic()
        self.notify(viewer, 'denied')
        self._onViewers()

    def revoke(self, ident: str | None = None) -> None:
        '''Take control back from the browser *ident*, or from whichever
        browser has it if *ident* is ``None``.'''
        with self.access.lock:
            gone = [v for v in self.access.sessions.values()
                    if v.control == 'granted'
                    and ident in (None, v.ident)]
            for viewer in gone:
                viewer.control = 'none'
        for viewer in gone:
            self.notify(viewer, 'revoked')
            self._onTouch(viewer.ident, Touch('cancel'))
        if gone:
            self._onViewers()

    def request(self, viewer: Viewer) -> None:
        '''A page asks for control (runs in the thread of the server).'''
        available, _ = self.state()
        with self.access.lock:
            if not available or viewer.control != 'none':
                state = viewer.control
                ask = False
            elif time.monotonic() - viewer.deniedAt < _RETRY:
                state, ask = 'denied', False
            else:
                viewer.control = state = 'requested'
                ask = True
        self.notify(viewer, state if available else 'none')
        if ask:
            self._onViewers()
            self._onRequest(viewer.ident)

    def release(self, viewer: Viewer) -> None:
        '''A page gives control back, or closes.'''
        with self.access.lock:
            held, viewer.control = viewer.control, 'none'
        if held == 'granted':
            self._onTouch(viewer.ident, Touch('cancel'))
        if held != 'none':
            self.notify(viewer, 'none')
            self._onViewers()

    def notify(self, viewer: Viewer, state: str) -> None:
        '''Tell the pages of *viewer* what became of their control.'''
        available, reason = self.state()
        self.hub.tellViewer(viewer, dict(type='control', state=state,
                                         available=available,
                                         reason=reason))

    # ------------------------------------------------------------------
    # The camera speaks
    # ------------------------------------------------------------------

    def cameraLost(self, reason: str) -> None:
        '''The camera is gone: take control from the browser that has it,
        tell every page, and keep the last frame on view.  The pages that
        come later hear it in their greeting.'''
        self.lost = reason
        self.revoke()
        with self.access.lock:
            viewers = list(self.access.sessions.values())
        for viewer in viewers:      # control is not available any more
            self.notify(viewer, viewer.control)
        self.hub.tellAll(dict(type='lost', reason=reason))

    def changed(self, values: dict) -> None:
        '''Tell the pages that properties changed (a page set one, or the
        camera did by itself).'''
        names = set(self.exposed())
        shown = {key: value for key, value in values.items() if key in names}
        if shown:
            self.hub.inLoop(lambda: self._queue(shown))

    def _queue(self, shown: dict) -> None:
        '''Hold changed values for a moment and send each page the newest
        of each in one message.  Every value is sent, even one that did not
        change: a page that asked for a value the camera did not accept
        needs to hear what the camera has.  Runs in the thread of the
        server.'''
        loop = self.hub.loop
        if loop is None:
            return
        self._held.update(shown)
        if self._timer is None:
            self._timer = loop.call_later(_VALUES_EVERY, self._send)

    def _send(self) -> None:
        self._timer = None
        held, self._held = self._held, {}
        if held:
            text = json.dumps(dict(type='values', values=held),
                              default=_controls.plain)
            for client in list(self.hub.clients):
                client.tell(text)

    # ------------------------------------------------------------------
    # The marks
    # ------------------------------------------------------------------

    def setMarks(self, marks: Sequence[dict]) -> None:
        '''Send every page the marks to draw, if they have changed.'''
        text = json.dumps(dict(type='marks', marks=list(marks)),
                          default=_controls.plain)
        if text != self._marks:
            self._marks = text
            self.hub.inLoop(lambda: [c.mark(text)
                                     for c in list(self.hub.clients)])

    # ------------------------------------------------------------------
    # A page speaks
    # ------------------------------------------------------------------

    async def hello(self, client: Client) -> None:
        '''Send a page what it needs to build its controls.'''
        camera = self.camera
        names = self.exposed()
        available, reason = self.state()
        entries: list[dict] = []
        if (camera is not None and names and self._pool is not None
                and self.lost is None):
            loop = asyncio.get_running_loop()
            values = await loop.run_in_executor(
                self._pool, camera.state, names)
            entries = _controls.describe(camera.properties, names, values)
        viewer = client.viewer
        client.tell(json.dumps(
            dict(type='hello', secure=self._secure(), available=available,
                 reason=reason, controls=entries, lost=self.lost,
                 touch=self.touch,
                 state=viewer.control if viewer else 'none'),
            default=_controls.plain))
        if self._marks is not None:
            client.mark(self._marks)

    async def handle(self, client: Client, text: str) -> None:
        '''Act on a message from a page.  A page is not trusted: anything
        that is not understood, or not allowed, is ignored.'''
        viewer = client.viewer
        try:
            message = json.loads(text)
        except ValueError:
            return
        if viewer is None or not isinstance(message, dict):
            return
        kind = message.get('type')
        if kind == 'request':
            self.request(viewer)
        elif kind == 'release':
            self.release(viewer)
        elif kind == 'set':
            await self._set(viewer, message.get('name'),
                            message.get('value'))
        elif (kind == 'touch' and self.touch
                and viewer.control == 'granted' and self.state()[0]):
            touch = _touch.read(message)
            if touch is not None:
                self._onTouch(viewer.ident, touch)

    async def _set(self, viewer: Viewer, name: object,
                   value: object) -> None:
        camera = self.camera
        if (camera is None or viewer.control != 'granted'
                or not self.state()[0]
                or not isinstance(name, str)
                or name not in self.exposed()):
            return
        try:
            value = _controls.coerce(camera.properties[name], value)
        except ValueError as error:
            logger.debug(f'QWebScreen: {name}: {error}')
            return
        if self._pool is not None:
            await asyncio.get_running_loop().run_in_executor(
                self._pool, self.apply, camera, name, value)

    def apply(self, camera, name: str, value: object) -> None:
        '''Set a property, in a thread that may wait for the camera, and
        say what the exposed properties are now.'''
        try:
            camera.set(name, value)
            # What the pages show, and what a tree that watches the camera
            # shows (a new resolution changes the width in the tree).
            names = self.exposed()
            names += [key for key in getattr(camera, '_watched', ())
                      if key not in names]
            camera.propertiesChanged.emit(camera.state(names))
        except Exception:
            logger.exception(f'QWebScreen: {name} could not be set')
