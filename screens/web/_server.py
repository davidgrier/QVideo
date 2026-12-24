'''The web server: its thread, its routes and the connections it holds.

Plain Python, with no Qt.  :class:`Server` runs an ``aiohttp`` application
in a thread of its own and serves four things: the page, the question
"am I still paired?", the address that pairs a browser, and the WebSocket
that carries the frames and the talk about control.  It does not decide
anything: who may watch is :class:`~QVideo.screens.web._access.Access`,
who may control is :class:`~QVideo.screens.web._broker.Broker`, and what a
frame becomes is :class:`~QVideo.screens.web._frames.Encoder`.  It tells Qt
what happened through three callbacks.

:class:`Hub` is what the rest of the screen talks through: the event loop of
the server and the connections that are open on it.  The broker speaks to
the pages with it, and never touches a socket.  ``aiohttp`` is imported
only when the server starts.
'''
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import threading
import time
from collections import deque
from collections.abc import Callable
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from QVideo.lib.videotypes import FrameInfo, Image
from QVideo.screens.web._controls import plain
from QVideo.screens.web._page import DENIED, EXPIRED, PAGE

if TYPE_CHECKING:
    from QVideo.screens.web._access import Access, Viewer
    from QVideo.screens.web._broker import Broker
    from QVideo.screens.web._frames import Encoder, Newest
    from QVideo.screens.web._tls import Certificate

logger = logging.getLogger(__name__)

__all__ = ['Client', 'Hub', 'Server']

#: The cookie that identifies a paired browser.
_COOKIE = 'qvideo'

#: A paired browser is remembered by the browser for this many seconds.
_COOKIE_AGE = 7 * 24 * 3600

#: The close code that tells the page that the instrument disconnected it.
_REVOKED = 4401

#: The largest message that a page may send [bytes].
_MAX_MESSAGE = 4096


class Client:

    '''One connection: the newest message that it has not been sent yet.

    A message that arrives before the previous one is sent replaces it, so a
    slow tablet gets the newest frame and no one waits for it, and so it is
    with the marks that are drawn over the frame.  Notes (text
    for the page) are not replaced: each is sent, before the next frame.
    '''

    def __init__(self, ws: Any, viewer: Viewer | None = None,
                 address: str = '', agent: str = '') -> None:
        self.ws = ws
        self.viewer = viewer
        self.address = address      # where it connected from
        self.agent = agent          # what its browser says it is
        self.since = time.time()
        self.message: bytes | None = None
        self.marks: str | None = None
        self.notes: deque[str] = deque()
        self.ready = asyncio.Event()

    def put(self, message: bytes) -> None:
        self.message = message
        self.ready.set()

    def mark(self, marks: str) -> None:
        self.marks = marks
        self.ready.set()

    def tell(self, note: str) -> None:
        self.notes.append(note)
        self.ready.set()

    async def run(self) -> None:
        '''Send the newest message, as often as there is one, until the
        connection ends.'''
        try:
            while True:
                await self.ready.wait()
                self.ready.clear()
                while self.notes:
                    await self.ws.send_str(self.notes.popleft())
                marks, self.marks = self.marks, None
                if marks is not None:
                    await self.ws.send_str(marks)
                message, self.message = self.message, None
                if message is not None:
                    await self.ws.send_bytes(message)
        except (ConnectionError, RuntimeError):
            return              # the browser went away


class Hub:

    '''The event loop of the server and the connections that are open on it.

    ``loop`` is ``None`` while the server is down.  :attr:`clients` is
    changed only in the thread of the server.
    '''

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[Client] = set()

    def inLoop(self, call) -> None:
        '''Run *call* in the thread of the server, from any thread.'''
        loop = self.loop
        if loop is not None and not loop.is_closed():
            with contextlib.suppress(RuntimeError):     # the loop has closed
                loop.call_soon_threadsafe(call)

    def tellViewer(self, viewer: Viewer, note: dict) -> None:
        '''Send *note* to every page of *viewer*.'''
        text = json.dumps(note, default=plain)
        self.inLoop(lambda: [c.tell(text) for c in list(viewer.clients)])

    def tellAll(self, note: dict) -> None:
        '''Send *note* to every page that is open.'''
        text = json.dumps(note, default=plain)
        self.inLoop(lambda: [c.tell(text) for c in list(self.clients)])


class Server:

    '''An ``aiohttp`` server in a thread of its own.

    Parameters
    ----------
    access : Access
        Who is paired.
    broker : Broker
        What the pages may do to the camera.
    hub : Hub
        The loop and the connections, shared with the broker.
    encoder : Encoder
        Makes the message of a frame.
    newest : Newest
        Where the capture thread leaves the newest frame.
    secure : callable
        Returns whether the connection is encrypted (a ``Secure`` cookie).
    onClients : callable
        Called with the number of pages that are open, when it changes.
    onViewers : callable
        Called when a browser paired, connected or disconnected.
    onCode : callable
        Called when the secret changed (the code of the pairing window).

    Attributes
    ----------
    host : str
        The interface to listen on.
    port : int
        The port; the one that is in use once the server is up (``0`` asks
        for any free one).
    framerate : float
        The most frames a second that are sent.
    certificate : Certificate or None
        The TLS settings; ``None`` for plain http.  Set before :meth:`start`.
    '''

    def __init__(self, access: Access, broker: Broker, hub: Hub,
                 encoder: Encoder, newest: Newest,
                 secure: Callable[[], bool],
                 onClients: Callable[[int], object],
                 onViewers: Callable[[], object],
                 onCode: Callable[[], object]) -> None:
        self.access = access
        self.broker = broker
        self.hub = hub
        self.encoder = encoder
        self.newest = newest
        self._secure = secure
        self._onClients = onClients
        self._onViewers = onViewers
        self._onCode = onCode
        self.host = '0.0.0.0'
        self.port = 8080
        self.framerate = 30.
        self.certificate: Certificate | None = None
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None
        self._web: Any = None
        self._wake: asyncio.Event | None = None
        self._halt: asyncio.Event | None = None
        self._last: bytes | None = None     # the newest message

    # ------------------------------------------------------------------
    # Start and stop
    # ------------------------------------------------------------------

    def isRunning(self) -> bool:
        '''Return whether the server is up.'''
        return self._thread is not None

    def start(self, fallback: bool = False) -> None:
        '''Start the server, in a thread of its own.

        Parameters
        ----------
        fallback : bool
            If the port is taken, take any free port instead of raising.

        Raises
        ------
        ImportError
            If ``aiohttp`` is not installed.
        OSError
            If the port cannot be used.
        '''
        if self._thread is not None:
            return
        try:
            self._start()
        except OSError:
            if not fallback:
                raise
            logger.info(f'port {self.port} is taken: using another')
            self.port = 0
            self._start()

    def _start(self) -> None:
        try:
            from aiohttp import web
        except ImportError as error:
            raise ImportError('QWebScreen needs aiohttp: '
                              'pip install "QVideo[stream]"') from error
        ready = threading.Event()
        self._error = None
        self._thread = threading.Thread(
            target=self._serve, args=(web, ready), name='QWebScreen',
            daemon=True)
        self._thread.start()
        ready.wait(10.)
        if self._error is not None:
            error, self._error = self._error, None
            self._thread.join()
            self._thread = None
            raise error

    def stop(self) -> None:
        '''Stop the server and disconnect the browsers.  Safe to repeat.'''
        thread, loop, halt = self._thread, self.hub.loop, self._halt
        if thread is None:
            return
        if loop is not None and not loop.is_closed() and halt is not None:
            loop.call_soon_threadsafe(halt.set)
        thread.join(10.)
        self._thread = self.hub.loop = None

    def _serve(self, web, ready: threading.Event) -> None:
        '''The thread of the server: run the event loop until stopped.'''
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.hub.loop = loop
        try:
            loop.run_until_complete(self._run(web, ready))
        except BaseException as error:      # reported by start()
            self._error = error
            ready.set()
        finally:
            loop.close()

    async def _run(self, web, ready: threading.Event) -> None:
        wake = self._wake = asyncio.Event()
        halt = self._halt = asyncio.Event()
        self.broker.open()
        app = web.Application()
        app.router.add_get('/', self._index)
        app.router.add_get('/ws', self._socket)
        app.router.add_get('/session', self._check)
        app.router.add_get('/join/{code}', self._join)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            certificate = self.certificate
            context = certificate.context if certificate else None
            await web.TCPSite(runner, self.host, self.port,
                              ssl_context=context).start()
            self.port = runner.addresses[0][1]
            self._web = web
            encoder = asyncio.create_task(self._encode(wake))
            watcher = (asyncio.create_task(certificate.watch())
                       if certificate is not None else None)
            ready.set()
            await halt.wait()
            encoder.cancel()
            if watcher is not None:
                watcher.cancel()
            for client in list(self.hub.clients):
                await client.ws.close(code=1001)    # going away
        finally:
            await runner.cleanup()
            self.broker.close()

    def drop(self, viewers: list[Viewer]) -> None:
        '''Disconnect the pages of browsers that were unpaired.'''
        loop = self.hub.loop
        if loop is not None and not loop.is_closed():
            for viewer in viewers:
                asyncio.run_coroutine_threadsafe(self._drop(viewer), loop)

    @staticmethod
    async def _drop(viewer: Viewer) -> None:
        for client in list(viewer.clients):
            await client.ws.close(code=_REVOKED)

    def dropAddresses(self, addresses: set[str]) -> None:
        '''Disconnect every page that came from one of *addresses* (a screen
        that needs no pairing has no browsers to name, only addresses).'''
        loop = self.hub.loop
        if loop is not None and not loop.is_closed():
            asyncio.run_coroutine_threadsafe(
                self._dropAddresses(set(addresses)), loop)

    async def _dropAddresses(self, addresses: set[str]) -> None:
        for client in list(self.hub.clients):
            if client.address in addresses:
                await client.ws.close(code=_REVOKED)

    # ------------------------------------------------------------------
    # The routes
    # ------------------------------------------------------------------

    def _viewerOf(self, request) -> Viewer | None:
        return self.access.viewerOf(request.cookies.get(_COOKIE))

    def _allowed(self, request) -> bool:
        if self.access.required:
            return self._viewerOf(request) is not None
        return self.access.allows(request.remote)

    def _page(self, text: str, status: int = 200):
        return self._web.Response(text=text, status=status,
                                  content_type='text/html',
                                  headers={'Cache-Control': 'no-store'})

    async def _index(self, request):
        if not self._allowed(request):
            return self._page(DENIED, 401)
        return self._page(PAGE)

    async def _check(self, request):
        '''Tell the page whether it is still paired.'''
        status = 200 if self._allowed(request) else 401
        return self._web.Response(status=status,
                                  headers={'Cache-Control': 'no-store'})

    async def _join(self, request):
        '''Pair a browser: the address that the QR code holds.'''
        address = request.remote or ''
        if self.access.blocked(address):
            return self._page(EXPIRED, 429)
        viewer = self.access.join(
            request.match_info['code'], address,
            request.headers.get('User-Agent', ''))
        if viewer is None:
            return self._page(EXPIRED, 403)
        self._onViewers()
        self._onCode()
        reply = self._web.HTTPFound('/')
        # Lax, not Strict: the scan comes from another app, and a browser
        # does not send a Strict cookie in a redirect that another site began.
        reply.set_cookie(_COOKIE, viewer.ident, max_age=_COOKIE_AGE,
                         httponly=True, samesite='Lax',
                         secure=self._secure())
        raise reply

    async def _socket(self, request):
        viewer = self._viewerOf(request)
        if not self._allowed(request):
            raise self._web.HTTPUnauthorized()
        origin = request.headers.get('Origin')
        if origin is not None and urlsplit(origin).netloc != request.host:
            raise self._web.HTTPForbidden()     # another site's page
        ws = self._web.WebSocketResponse(heartbeat=20.,
                                         max_msg_size=_MAX_MESSAGE)
        await ws.prepare(request)
        client = Client(ws, viewer, request.remote or '',
                        request.headers.get('User-Agent', ''))
        self.hub.clients.add(client)
        if viewer is not None:
            viewer.clients.add(client)
        self._onClients(len(self.hub.clients))
        self._onViewers()
        if self._last is not None:      # a new browser sees the last frame
            client.put(self._last)
        sender = asyncio.create_task(client.run())
        try:
            # with neither a camera nor touch there is nothing to control
            if self.broker.camera is not None or self.broker.touch:
                await self.broker.hello(client)
            async for message in ws:
                if message.type == self._web.WSMsgType.TEXT:
                    await self.broker.handle(client, message.data)
        finally:
            sender.cancel()
            self.hub.clients.discard(client)
            if viewer is not None:
                viewer.clients.discard(client)
                if not viewer.clients:      # control ends with the page
                    self.broker.release(viewer)
            self._onClients(len(self.hub.clients))
            self._onViewers()
        return ws

    # ------------------------------------------------------------------
    # Frames
    # ------------------------------------------------------------------

    def offer(self, frame: Image, info: FrameInfo | None = None) -> None:
        '''Keep the newest frame; runs in the thread that captured it.'''
        loop, wake = self.hub.loop, self._wake
        if loop is None or wake is None or not self.hub.clients:
            return
        if self.newest.offer(frame, info):
            with contextlib.suppress(RuntimeError):     # the loop has closed
                loop.call_soon_threadsafe(wake.set)

    async def _encode(self, wake: asyncio.Event) -> None:
        '''Encode the newest frame, at most :attr:`framerate` times a
        second, for all browsers at once.'''
        loop = asyncio.get_running_loop()
        last = 0.
        while True:
            await wake.wait()
            wake.clear()
            if not self.hub.clients:
                self.newest.take()            # nobody to show it to
                continue
            wait = last + 1. / self.framerate - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            item = self.newest.take()
            if item is None:
                continue
            try:
                message = await loop.run_in_executor(
                    None, self.encoder.pack, *item)
            except Exception:
                logger.exception('QWebScreen: a frame could not be encoded')
                continue
            last = loop.time()
            self._last = message
            for client in list(self.hub.clients):
                client.put(message)
