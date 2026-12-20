'''Show the frames of a source in web browsers.'''
from __future__ import annotations

import asyncio
import contextlib
import logging
import socket
import threading
from collections.abc import Callable, Sequence
from typing import Any
from urllib.parse import urlsplit

import numpy as np
from qtpy import QtCore

from QVideo.screens.web import _tailscale
from QVideo.lib._qapp import stopAtQuit
from QVideo.lib.framesink import FrameSink
from QVideo.screens.web._access import Access, Viewer
from QVideo.screens.web._broker import Broker
from QVideo.screens.web._frames import Encoder, Newest
from QVideo.screens.web._server import Client, Hub
from QVideo.screens.web._tls import Certificate
from QVideo.screens.web._page import DENIED, EXPIRED, PAGE
from QVideo.lib.videotypes import FrameInfo, Image


logger = logging.getLogger(__name__)

__all__ = ['QWebScreen']

#: The cookie that identifies a paired browser.
_COOKIE = 'qvideo'

#: A paired browser is remembered by the browser for this many seconds.
_COOKIE_AGE = 7 * 24 * 3600

#: The close code that tells the page that the instrument disconnected it.
_REVOKED = 4401

#: The largest message that a page may send [bytes].
_MAX_MESSAGE = 4096



def _lanAddress() -> str:
    '''Return the address of this machine on the local network.

    Connecting a UDP socket sends nothing; it only asks the system which
    interface would be used.
    '''
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('192.0.2.1', 9))     # a documentation address
            return probe.getsockname()[0]
    except OSError:
        return '127.0.0.1'


class QWebScreen(FrameSink, QtCore.QObject):

    '''Shows the video of a source in web browsers on the network.

    The counterpart of :class:`~QVideo.screens.qvideoscreen.QVideoScreen` for
    a viewer that is not a Qt window: a tablet, a phone or another computer.
    Several browsers can watch at once.  Tap the page to hide the frame
    readout.  With a ``camera`` the page also offers controls (see below).

    Every frame goes out with its metadata in one message, so whatever is
    drawn with a frame belongs to that frame.  A browser that cannot keep up
    gets the newest frame and skips the rest, and the encoding is done once
    for all browsers, and not at all while there are none.

    **Access.**  A browser must be paired before it sees anything, and it
    pairs by opening :attr:`pairingUrl`, which the instrument shows as a QR
    code (:class:`~QVideo.widgets.qwebsharedialog.QWebShareDialog`).  The
    address works only while the pairing window is open
    (:meth:`openPairing`), and for one browser: the secret changes after
    each pairing, so a link that was read off the network is spent.
    :meth:`closePairing` shuts the window and changes the secret, so a
    photograph of the code is no use afterward.  A paired
    browser keeps a cookie that the server remembers until the program ends
    or :meth:`revoke` removes it.  Wrong codes are limited to a few a minute
    from each address.

    **Encryption** has two tiers (:ref:`streaming-encryption`).  Tier 1, the
    default, is plain http for a network that you trust: anyone who can read
    the network sees the video and the cookie.  Tier 2 is for any other
    network, and for control from a page: give a certificate (``certfile``,
    ``keyfile``) and the name that it covers (``hostname``) and the server
    speaks https, with a ``Secure`` cookie, or run it inside a tunnel (a
    VPN, Tailscale) or behind a proxy.  A certificate that the browsers
    trust is the hard part.

    **Control.**  Pairing lets a browser *look*.  To *change* the camera it
    asks, and the operator answers a prompt on the screen of the instrument
    (:class:`~QVideo.widgets.qwebsharedialog.QWebShareDialog` shows it, or
    a program connects :attr:`controlRequested` to :meth:`grantControl` and
    :meth:`denyControl`).  One browser controls at a time, and control ends
    when its page closes or the operator takes it back
    (:meth:`revokeControl`).  A page can change only the properties named in
    ``properties`` (by default the usual ones: exposure, gain and so on),
    and every value is checked and clipped to the limits of the property.
    Control needs a secure connection (a certificate), because a cookie that
    was read off the network must not move an instrument; a program that
    trusts its network can set ``controlOverHttp``.

    Parameters
    ----------
    source : QVideoSource, optional
        The source of the frames: a camera's source, or a filter pipeline
        (``web.source = rack.pipeline`` shows what the filters make).
    host : str
        The interface to listen on.  Default ``'0.0.0.0'`` (all of them);
        ``'127.0.0.1'`` serves this machine only.
    port : int
        The port.  Default 8080; ``0`` takes any free one.
    maxWidth : int
        Wider frames are scaled down to this width [pixels].  Default 1024.
    quality : int
        JPEG quality, 1 to 100.  Default 70.
    framerate : float
        The most frames a second that are sent.  Default 30.
    certfile, keyfile : str, optional
        The certificate (and its chain) and the private key, in PEM files.
        With them the server speaks https and :attr:`url` begins with
        ``https://``; the certificate must name the host that the browsers
        use.  Without them the connection is not encrypted.
    hostname : str, optional
        The name that browsers use for this machine, such as
        ``'scope1.example.edu'``.  :attr:`url`, and so the QR code, use it
        instead of the address on the local network: a certificate names a
        host, not an address, so a browser accepts it only at that name.
        The name must lead to this machine.  Default ``None``: the address.
    access : bool
        Require pairing.  Default ``True``.  ``False`` serves anyone who
        can reach the port, with no cookie: for a machine that only you
        can reach.  It is view only: with nobody to pair, nobody can ask
        for control.
    camera : QCamera, optional
        The camera whose properties the page may change.  Without one the
        page has no controls.
    properties : sequence of str, optional
        The names of the properties that the page may change.  Default
        ``None``: the usual ones that the camera has and lets us write
        (:data:`~QVideo.screens.web._controls.COMMON`).  An empty sequence
        turns control off.
    controlOverHttp : bool
        Allow control without a certificate.  Default ``False``.  Anyone
        who can read the network can then take the cookie of the browser
        that controls and set the properties with it: only for a network
        that you trust as you trust the instrument.
    parent : QObject, optional
        Qt parent.

    Notes
    -----
    A frame of more than 8 bits is shown between the levels that it comes
    with, as :class:`~QVideo.screens.qvideoscreen.QVideoScreen` does: the
    explicit :attr:`levels`, then :attr:`autoLevels`, then the levels of the
    frame.  The server needs ``aiohttp``: ``pip install "QVideo[stream]"``.

    Signals
    -------
    clientsChanged(int)
        The number of connections that are watching.
    viewersChanged()
        A browser paired, connected, disconnected or was removed.
    pairingChanged(bool)
        The pairing window opened or closed.
    codeChanged()
        :attr:`pairingUrl` changed: show the new code.
    controlRequested(str)
        A paired browser asks to control the camera, with the ``id`` of the
        browser (see :attr:`viewers`): answer with :meth:`grantControl` or
        :meth:`denyControl`.
    '''

    #: Emitted with the number of browsers that watch, when it changes.
    clientsChanged = QtCore.Signal(int)

    #: Emitted when a browser pairs, connects, disconnects or is removed.
    viewersChanged = QtCore.Signal()

    #: Emitted with ``True`` when the pairing window opens, ``False`` when
    #: it closes.
    pairingChanged = QtCore.Signal(bool)

    #: Emitted when :attr:`pairingUrl` changes: show the new code.
    codeChanged = QtCore.Signal()

    #: Emitted with the ``id`` of a browser that asks to control the camera.
    controlRequested = QtCore.Signal(str)

    def __init__(self,
                 source=None,
                 host: str = '0.0.0.0',
                 port: int = 8080,
                 maxWidth: int = 1024,
                 quality: int = 70,
                 framerate: float = 30.,
                 access: bool = True,
                 certfile: str | None = None,
                 keyfile: str | None = None,
                 hostname: str | None = None,
                 camera=None,
                 properties: Sequence[str] | None = None,
                 controlOverHttp: bool = False,
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.host = host
        self.port = port
        self.framerate = framerate
        self.certfile = certfile
        self.keyfile = keyfile
        self.hostname = hostname
        self._certificate: Certificate | None = None
        self._renew: Callable[[], object] | None = None
        self._access = Access()
        self._hub = Hub()
        self._broker = Broker(self._access, self._hub, lambda: self.secure,
                              self.viewersChanged.emit,
                              self.controlRequested.emit)
        self._broker.required = access
        self._broker.properties = properties
        self._broker.overHttp = controlOverHttp
        self._encoder = Encoder(maxWidth, quality)
        self._newest = Newest()
        self._source = None
        self._thread: threading.Thread | None = None
        self._last: bytes | None = None
        self._error: BaseException | None = None
        self.source = source
        self.camera = camera
        stopAtQuit(self.stop)

    # ------------------------------------------------------------------
    # What to show
    # ------------------------------------------------------------------

    def _detach(self, source) -> None:
        source.newFrame.disconnect(self._offer)

    def _attach(self, source) -> None:
        # Direct: the frame is stored in the capture thread, and encoded
        # in the thread of the server.
        source.newFrame.connect(
            self._offer, QtCore.Qt.ConnectionType.DirectConnection)

    @property
    def levels(self) -> tuple[float, float] | None:
        '''The pixel values that are shown as black and white, or ``None``.

        With ``None`` (the default) each frame brings its own levels, and a
        frame that has none fills the range of its type.
        '''
        return self._encoder.levels

    @levels.setter
    def levels(self, levels: tuple[float, float] | None) -> None:
        self._encoder.levels = levels

    @property
    def autoLevels(self) -> tuple[float, float] | None:
        '''The percentiles that are shown as black and white, or ``None``.

        The same rule as ``QVideoScreen.autoLevels``: the levels are
        estimated from the frames and smoothed.  Explicit :attr:`levels`
        win.
        '''
        return self._encoder.autoLevels

    @autoLevels.setter
    def autoLevels(self, percentiles: tuple[float, float] | None) -> None:
        self._encoder.autoLevels = percentiles

    @property
    def maxWidth(self) -> int:
        '''Wider frames are scaled down to this width [pixels].'''
        return self._encoder.maxWidth

    @maxWidth.setter
    def maxWidth(self, width: int) -> None:
        self._encoder.maxWidth = width

    @property
    def quality(self) -> int:
        '''The JPEG quality, 1 to 100.'''
        return self._encoder.quality

    @quality.setter
    def quality(self, quality: int) -> None:
        self._encoder.quality = quality

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------

    @property
    def pairingUrl(self) -> str:
        '''The address that pairs a browser (the one that the QR code
        holds).  It works only while :attr:`pairing` is ``True``.  Without
        :attr:`access` it is :attr:`url`.'''
        if not self.access:
            return self.url
        return f'{self.url}join/{self._access.secret}'

    @property
    def pairing(self) -> bool:
        '''Whether the pairing window is open.'''
        return self._access.pairing

    def openPairing(self) -> None:
        '''Let browsers pair with :attr:`pairingUrl`.'''
        self._setPairing(True)

    def closePairing(self) -> None:
        '''Stop pairing, and change the secret.  Browsers that are paired
        stay paired.'''
        self._setPairing(False)

    def _setPairing(self, state: bool) -> None:
        if self._access.setPairing(state):
            self.pairingChanged.emit(state)
            if not state:
                self.codeChanged.emit()

    def rotate(self) -> None:
        '''Change the secret: the address and code that were shown no longer
        pair.  Browsers that are paired stay paired.'''
        self._access.rotate()
        self.codeChanged.emit()

    @property
    def viewers(self) -> list[dict[str, Any]]:
        '''The paired browsers, as dicts with ``id``, ``name`` (the kind of
        device), ``address``, ``since`` (a time), ``watching`` (whether
        a page is open) and ``control`` (``'none'``, ``'requested'`` or
        ``'granted'``).'''
        return self._access.viewers()

    def revoke(self, ident: str | None = None) -> None:
        '''Unpair a browser, or all of them if *ident* is ``None``.

        The browser is disconnected, and must pair again to see the video.
        '''
        gone = self._access.revoke(ident)
        loop = self._hub.loop
        if loop is not None and not loop.is_closed():
            for viewer in gone:
                asyncio.run_coroutine_threadsafe(self._drop(viewer), loop)
        if gone:
            self.viewersChanged.emit()

    @staticmethod
    async def _drop(viewer: Viewer) -> None:
        for client in list(viewer.clients):
            await client.ws.close(code=_REVOKED)

    def _viewerOf(self, request) -> Viewer | None:
        return self._access.viewerOf(request.cookies.get(_COOKIE))

    # ------------------------------------------------------------------
    # Control
    # ------------------------------------------------------------------

    @property
    def access(self) -> bool:
        '''Whether pairing is required (see the constructor).'''
        return self._broker.required

    @access.setter
    def access(self, required: bool) -> None:
        self._broker.required = required

    @property
    def properties(self) -> Sequence[str] | None:
        '''The names of the properties that a page may change, or
        ``None`` for the usual ones.'''
        return self._broker.properties

    @properties.setter
    def properties(self, names: Sequence[str] | None) -> None:
        self._broker.properties = names

    @property
    def controlOverHttp(self) -> bool:
        '''Whether control is allowed without a certificate.'''
        return self._broker.overHttp

    @controlOverHttp.setter
    def controlOverHttp(self, allowed: bool) -> None:
        self._broker.overHttp = allowed

    @property
    def camera(self):
        '''The camera whose properties a page may change, or ``None``.'''
        return self._broker.camera

    @camera.setter
    def camera(self, camera) -> None:
        old = self._broker.camera
        if old is not None:
            old.propertiesChanged.disconnect(self._changed)
            old.lost.disconnect(self._cameraLost)
        self._broker.camera = camera
        self._broker.lost = None
        if camera is not None:
            # Queued: the camera reports from its own threads.
            camera.propertiesChanged.connect(self._changed)
            camera.lost.connect(self._cameraLost)

    @QtCore.Slot(str)
    def _cameraLost(self, reason: str) -> None:
        self._broker.cameraLost(reason)

    @QtCore.Slot(object)
    def _changed(self, values: dict) -> None:
        self._broker.changed(values)

    @property
    def controlNames(self) -> list[str]:
        '''The names of the properties that a page may change.'''
        return self._broker.exposed()

    @property
    def controlAvailable(self) -> bool:
        '''Whether a paired browser can ask to control the camera.'''
        return self._broker.state()[0]

    @property
    def controlReason(self) -> str:
        '''Why :attr:`controlAvailable` is ``False`` (empty if it is not).'''
        return self._broker.state()[1]

    @property
    def controller(self) -> str | None:
        '''The ``id`` of the browser that controls the camera, or ``None``.'''
        return self._broker.controller()

    def grantControl(self, ident: str) -> bool:
        '''Let the browser *ident* control the camera, and nobody else.

        A browser that controlled it before is told that it does not.

        Returns
        -------
        bool
            ``False`` if there is no such browser or control is not
            available.
        '''
        return self._broker.grant(ident)

    def denyControl(self, ident: str) -> None:
        '''Refuse the request of the browser *ident* to control the camera.

        The browser can ask again after a few seconds.
        '''
        self._broker.deny(ident)

    def revokeControl(self, ident: str | None = None) -> None:
        '''Take control back from the browser *ident*, or from whichever
        browser has it if *ident* is ``None``.'''
        self._broker.revoke(ident)

    # ------------------------------------------------------------------
    # The server
    # ------------------------------------------------------------------

    @property
    def url(self) -> str:
        '''The address to open in a browser (valid once started): the
        ``hostname`` if there is one, otherwise the address of this machine
        on the local network.  The port is left out where it is the
        default of the scheme (443 for https).'''
        host = self.hostname
        if not host:
            host = (_lanAddress() if self.host in ('', '0.0.0.0')
                    else self.host)
        scheme = 'https' if self.secure else 'http'
        default = 443 if self.secure else 80
        port = '' if self.port == default else f':{self.port}'
        return f'{scheme}://{host}{port}/'

    @property
    def secure(self) -> bool:
        '''Whether the connection is encrypted (a certificate was given).'''
        return self.certfile is not None

    @property
    def clients(self) -> int:
        '''The number of browsers that are watching.'''
        return len(self._hub.clients)

    def isRunning(self) -> bool:
        '''Return whether the server is up.'''
        return self._thread is not None

    def start(self, fallback: bool = False) -> QWebScreen:
        '''Start the server, in a thread of its own.

        Parameters
        ----------
        fallback : bool
            If the port is taken, take any free port instead of raising.
            Default ``False``.

        Returns
        -------
        QWebScreen
            ``self``, to allow chaining.

        Raises
        ------
        ImportError
            If ``aiohttp`` is not installed.
        OSError
            If the port cannot be used.
        ssl.SSLError
            If the certificate and the key cannot be used.
        '''
        if self._thread is not None:
            return self
        # Read the certificate first: a bad file is not a busy port.
        self._certificate = self._readCertificate()
        try:
            return self._start()
        except OSError:
            if not fallback:
                raise
            logger.info(f'port {self.port} is taken: using another')
            self.port = 0
            return self._start()

    def _readCertificate(self) -> Certificate | None:
        '''Read the certificate, if there is one (``None``: plain http).'''
        if self.certfile is None:
            return None
        certificate = Certificate(self.certfile, self.keyfile, self._renew)
        certificate.load()
        return certificate

    def reloadCertificate(self) -> bool:
        '''Read the certificate and the key again.

        A certificate that is renewed (every few months) replaces the files;
        the server reads them again by itself within an hour, and a program
        that has just renewed them calls this to use them at once.  New
        connections get the new certificate; those that are open keep the
        old until they close.  Nothing changes if the new files are not a
        good pair.

        Returns
        -------
        bool
            Whether the server now uses the files as they are.
        '''
        if self._certificate is None:
            return False
        return self._certificate.reload()

    @classmethod
    def fromTailscale(cls, source=None, directory: str | None = None,
                      **kwargs) -> QWebScreen:
        '''Return a screen with a certificate from Tailscale.

        Runs ``tailscale cert`` for the name that the tailnet gives this
        machine, and serves https at that name: every browser trusts it, and
        a device that runs Tailscale reaches it from anywhere.  The server
        asks again every hour (Tailscale renews only when it is time) and
        uses a renewed certificate without a restart.

        Parameters
        ----------
        source : QVideoSource, optional
            As for the constructor.
        directory : str, optional
            Where the certificate and key go.  Default
            ``~/.cache/QVideo/tailscale``.
        **kwargs :
            The other arguments of the constructor, such as ``camera``.

        Raises
        ------
        QVideo.screens.web._tailscale.TailscaleError
            Tailscale is not installed or signed in, or HTTPS Certificates
            are off for the tailnet.
        '''
        certfile, keyfile, host = _tailscale.certificate(directory)
        web = cls(source, certfile=certfile, keyfile=keyfile, hostname=host,
                  **kwargs)
        web._renew = lambda: _tailscale.certificate(directory)
        return web

    def _start(self) -> QWebScreen:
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
        logger.info(f'QWebScreen: serving {self.url}')
        return self

    def stop(self) -> None:
        '''Stop the server and disconnect the browsers.  Safe to repeat.'''
        thread, loop = self._thread, self._hub.loop
        if thread is None:
            return
        if loop is not None and not loop.is_closed():
            loop.call_soon_threadsafe(self._halt.set)
        thread.join(10.)
        self._thread = self._hub.loop = None

    def _serve(self, web, ready: threading.Event) -> None:
        '''The thread of the server: run the event loop until stopped.'''
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._hub.loop = loop
        try:
            loop.run_until_complete(self._run(web, ready))
        except BaseException as error:      # reported by start()
            self._error = error
            ready.set()
        finally:
            loop.close()

    async def _run(self, web, ready: threading.Event) -> None:
        self._wake = asyncio.Event()
        self._halt = asyncio.Event()
        self._broker.open()
        app = web.Application()
        app.router.add_get('/', self._index)
        app.router.add_get('/ws', self._socket)
        app.router.add_get('/session', self._check)
        app.router.add_get('/join/{code}', self._join)
        runner = web.AppRunner(app, access_log=None)
        await runner.setup()
        try:
            certificate = self._certificate
            context = certificate.context if certificate else None
            await web.TCPSite(runner, self.host, self.port,
                              ssl_context=context).start()
            self.port = runner.addresses[0][1]
            self._web = web
            encoder = asyncio.create_task(self._encode())
            watcher = (asyncio.create_task(certificate.watch())
                       if certificate is not None else None)
            ready.set()
            await self._halt.wait()
            encoder.cancel()
            if watcher is not None:
                watcher.cancel()
            for client in list(self._hub.clients):
                await client.ws.close(code=1001)    # going away
        finally:
            await runner.cleanup()
            self._broker.close()

    def _allowed(self, request) -> bool:
        return not self.access or self._viewerOf(request) is not None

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
        if self._access.blocked(address):
            return self._page(EXPIRED, 429)
        viewer = self._access.join(
            request.match_info['code'], address,
            request.headers.get('User-Agent', ''))
        if viewer is None:
            return self._page(EXPIRED, 403)
        self.viewersChanged.emit()
        self.codeChanged.emit()
        reply = self._web.HTTPFound('/')
        # Lax, not Strict: the scan comes from another app, and a browser
        # does not send a Strict cookie in a redirect that another site began.
        reply.set_cookie(_COOKIE, viewer.ident, max_age=_COOKIE_AGE,
                         httponly=True, samesite='Lax', secure=self.secure)
        raise reply

    async def _socket(self, request):
        viewer = self._viewerOf(request)
        if self.access and viewer is None:
            raise self._web.HTTPUnauthorized()
        origin = request.headers.get('Origin')
        if origin is not None and urlsplit(origin).netloc != request.host:
            raise self._web.HTTPForbidden()     # another site's page
        ws = self._web.WebSocketResponse(heartbeat=20.,
                                         max_msg_size=_MAX_MESSAGE)
        await ws.prepare(request)
        client = Client(ws, viewer)
        self._hub.clients.add(client)
        if viewer is not None:
            viewer.clients.add(client)
        self.clientsChanged.emit(len(self._hub.clients))
        self.viewersChanged.emit()
        if self._last is not None:      # a new browser sees the last frame
            client.put(self._last)
        sender = asyncio.create_task(client.run())
        try:
            if self._broker.camera is not None:     # no camera, no controls
                await self._broker.hello(client)
            async for message in ws:
                if message.type == self._web.WSMsgType.TEXT:
                    await self._broker.handle(client, message.data)
        finally:
            sender.cancel()
            self._hub.clients.discard(client)
            if viewer is not None:
                viewer.clients.discard(client)
                if not viewer.clients:      # control ends with the page
                    self._broker.release(viewer)
            self.clientsChanged.emit(len(self._hub.clients))
            self.viewersChanged.emit()
        return ws

    # ------------------------------------------------------------------
    # Frames
    # ------------------------------------------------------------------

    @QtCore.Slot(np.ndarray, object)
    def _offer(self, frame: Image, info: FrameInfo | None = None) -> None:
        '''Keep the newest frame; runs in the thread that emitted it.'''
        loop = self._hub.loop
        if loop is None or not self._hub.clients:
            return
        if self._newest.offer(frame, info):
            with contextlib.suppress(RuntimeError):     # the loop has closed
                loop.call_soon_threadsafe(self._wake.set)

    async def _encode(self) -> None:
        '''Encode the newest frame, at most :attr:`framerate` times a
        second, for all browsers at once.'''
        loop = asyncio.get_running_loop()
        last = 0.
        while True:
            await self._wake.wait()
            self._wake.clear()
            if not self._hub.clients:
                self._newest.take()            # nobody to show it to
                continue
            wait = last + 1. / self.framerate - loop.time()
            if wait > 0:
                await asyncio.sleep(wait)
            item = self._newest.take()
            if item is None:
                continue
            try:
                message = await loop.run_in_executor(
                    None, self._encoder.pack, *item)
            except Exception:
                logger.exception('QWebScreen: a frame could not be encoded')
                continue
            last = loop.time()
            self._last = message
            for client in list(self._hub.clients):
                client.put(message)

    @classmethod
    def example(cls) -> None:  # pragma: no cover
        '''Serve the video of the camera that the command line chooses.'''
        import sys
        from qtpy import QtWidgets
        from QVideo.cameras import chooser
        from QVideo.lib import QVideoSource
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
            sys.argv)
        _key, camera = chooser.open_camera()
        source = QVideoSource(camera).start()
        web = cls(source)
        try:
            web.start()
        except OSError:
            web.port = 0                # 8080 is taken: any free port
            web.start()
        web.openPairing()
        print(f'Scan this code, or open {web.pairingUrl}  Ctrl-C stops.')
        try:
            from QVideo.screens.web._qrcode import terminal
            print(terminal(web.pairingUrl))
        except ImportError:
            pass
        app.exec()
        source.stop()
        web.stop()
        camera.close()


if __name__ == '__main__':  # pragma: no cover
    QWebScreen.example()
