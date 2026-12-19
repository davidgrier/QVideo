'''Show the frames of a source in web browsers (a tablet, a phone).

Classes
-------
QWebScreen
    Serves the frames of a source to the browsers that are paired with it,
    and, with a camera, lets a paired browser control it.

Modules
-------
_screen
    :class:`QWebScreen`: the server, the pairing and the sessions.
_page
    The web page that the server sends.
_controls
    The gate between a page and a camera: what a page may change.
_tailscale
    A certificate and a name from Tailscale, for https on a network that
    is not trusted.
_qrcode
    The QR code of the pairing address.

``python -m QVideo.screens.web -g`` serves a camera and nothing else.
'''
from QVideo.screens.web._screen import QWebScreen


__all__ = ['QWebScreen']
