'''Show the frames of a source in web browsers.'''
from __future__ import annotations

import logging
import socket
from collections.abc import Callable, Sequence
from typing import Any

import numpy as np
from qtpy import QtCore

from QVideo.screens.web import _tailscale
from QVideo.lib._qapp import stopAtQuit
from QVideo.lib.framesink import FrameSink
from QVideo.screens.web._access import Access, deviceName
from QVideo.screens.web._broker import Broker
from QVideo.screens.web._frames import Encoder, Newest
from QVideo.screens.web._server import Hub, Server
from QVideo.screens.web._tls import Certificate
from QVideo.screens.web._touch import Touch
from QVideo.lib.videotypes import FrameInfo, Image


logger = logging.getLogger(__name__)

__all__ = ['QWebScreen']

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

    **Touch.**  An application can have the page draw *marks* over the video
    (:meth:`setMarks`), and with ``touch`` a browser that has control can drag
    them, with several fingers, and double tap.  The page only says what the
    fingers did (:attr:`touched`); the application moves what the marks stand
    for, within limits of its own, and sends the marks again.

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
        can reach the port, with no cookie: for a group that watches
        together, or a machine that only you can reach.  It is view
        only: with nobody to pair, nobody can ask for control.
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
    touch : str
        What the fingers can do, in words that the operator and the page are
        shown, such as ``'drag a trap to move it'``.  Default ``''``: a page
        does not send touches.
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
    touched(Touch)
        A finger did something on the page that has control: see
        :class:`~QVideo.screens.web._touch.Touch`.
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

    #: Emitted with a ``Touch`` when a finger did something on the page.
    touched = QtCore.Signal(object)

    # From the thread of the server, with the ``id`` of the browser.
    _touchCame = QtCore.Signal(str, object)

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
                 touch: str = '',
                 parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.certfile = certfile
        self.keyfile = keyfile
        self.hostname = hostname
        self._certificate: Certificate | None = None
        self._renew: Callable[[], object] | None = None
        self._access = Access(access)
        self._hub = Hub()
        self._broker = Broker(self._access, self._hub, lambda: self.secure,
                              self.viewersChanged.emit,
                              self.controlRequested.emit,
                              self._touchCame.emit)
        self._touchCame.connect(self._onTouch)
        self._broker.touch = touch
        self._broker.properties = properties
        self._broker.overHttp = controlOverHttp
        self._encoder = Encoder(maxWidth, quality)
        self._newest = Newest()
        self._server = Server(
            self._access, self._broker, self._hub, self._encoder,
            self._newest, lambda: self.secure, self.clientsChanged.emit,
            self.viewersChanged.emit, self.codeChanged.emit)
        self._server.host = host
        self._server.port = port
        self._server.framerate = framerate
        self._source = None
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
        stay paired, and addresses that were turned away may come back.'''
        self.unblock()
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
        if self._access.required:
            return self._access.viewers()
        return self._connections()

    def _connections(self) -> list[dict[str, Any]]:
        '''Without pairing the browsers are known by their address: one
        entry for each address that is connected, then the addresses that
        were turned away (``blocked`` is true).'''
        found: dict[str, dict[str, Any]] = {}
        for client in list(self._hub.clients):
            entry = found.setdefault(client.address, dict(
                id=client.address, name=deviceName(client.agent),
                address=client.address, since=client.since, watching=True,
                control='none', blocked=False))
            entry['since'] = min(entry['since'], client.since)
        for address in self._access.banned:
            found[address] = dict(
                id=address, name='browser', address=address, since=0.,
                watching=False, control='none', blocked=True)
        return sorted(found.values(), key=lambda v: (v['blocked'], v['since']))

    def unblock(self) -> None:
        '''Let the addresses that :meth:`revoke` turned away come back (a
        screen that needs no pairing only).  Closing the pairing window does
        the same.'''
        if self._access.unban():
            self.viewersChanged.emit()

    def revoke(self, ident: str | None = None) -> None:
        '''Unpair a browser, or all of them if *ident* is ``None``.

        The browser is disconnected, and must pair again to see the video.

        Without pairing (``access=False``) a browser is known by its address,
        which is its *ident* in :attr:`viewers`.  Its pages are disconnected
        and the address is turned away until :meth:`unblock` or until the
        pairing window closes, since it could otherwise reconnect at once.
        Browsers that share an address (behind one router) go together.
        '''
        if not self._access.required:
            current = {v['id'] for v in self._connections()
                       if not v['blocked']}
            addresses = current if ident is None else current & {ident}
            if addresses:
                self._access.ban(addresses)
                self._server.dropAddresses(addresses)
                self.viewersChanged.emit()
            return
        gone = self._access.revoke(ident)
        self._server.drop(gone)
        if gone:
            self.viewersChanged.emit()

    # ------------------------------------------------------------------
    # Control
    # ------------------------------------------------------------------

    @property
    def access(self) -> bool:
        '''Whether pairing is required (see the constructor).'''
        return self._access.required

    @access.setter
    def access(self, required: bool) -> None:
        self._access.required = required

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
    def touch(self) -> str:
        '''What the fingers can do on the page, in words; empty if they
        can do nothing.'''
        return self._broker.touch

    def setMarks(self, marks: Sequence[dict]) -> None:
        '''Have the pages draw these marks over the video.

        Call it as often as they may have changed: nothing is sent if they
        have not, and a slow page skips to the newest.

        Parameters
        ----------
        marks : sequence of dict
            For each mark: ``id``, an integer that stays the same while the
            mark exists; ``x`` and ``y``, its center in the pixels of the
            frame; ``r``, its radius on the page; ``color``, as in CSS;
            ``group``, an integer that is the same for marks that move
            together; and ``fixed``, ``True`` if it cannot be dragged.
        '''
        self._broker.setMarks(marks)

    @QtCore.Slot(str, object)
    def _onTouch(self, ident: str, touch: Touch) -> None:
        '''Pass a touch on, unless control was taken back while it waited
        for this thread.'''
        if touch.kind == 'cancel' or ident == self.controller:
            self.touched.emit(touch)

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

    @property
    def host(self) -> str:
        '''The interface that the server listens on.'''
        return self._server.host

    @host.setter
    def host(self, host: str) -> None:
        self._server.host = host

    @property
    def port(self) -> int:
        '''The port (the one in use, once the server is up).'''
        return self._server.port

    @port.setter
    def port(self, port: int) -> None:
        self._server.port = port

    @property
    def framerate(self) -> float:
        '''The most frames a second that are sent.'''
        return self._server.framerate

    @framerate.setter
    def framerate(self, framerate: float) -> None:
        self._server.framerate = framerate

    def isRunning(self) -> bool:
        '''Return whether the server is up.'''
        return self._server.isRunning()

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
        if self._server.isRunning():
            return self
        # Read the certificate first: a bad file is not a busy port.
        self._certificate = self._readCertificate()
        self._server.certificate = self._certificate
        self._server.start(fallback)
        logger.info(f'QWebScreen: serving {self.url}')
        return self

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

    def stop(self) -> None:
        '''Stop the server and disconnect the browsers.  Safe to repeat.'''
        self._server.stop()

    # ------------------------------------------------------------------
    # Frames
    # ------------------------------------------------------------------

    @QtCore.Slot(np.ndarray, object)
    def _offer(self, frame: Image, info: FrameInfo | None = None) -> None:
        self._server.offer(frame, info)

    @classmethod
    def example(cls) -> None:  # pragma: no cover
        '''Serve the video of the camera that the command line chooses.'''
        import sys
        from qtpy import QtWidgets
        from QVideo.cameras import chooser
        from QVideo.lib import QVideoSource
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
            sys.argv)
        try:
            _key, camera = chooser.open_camera()
        except RuntimeError as error:
            sys.exit(f'Error: {error}')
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
