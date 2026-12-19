# screens: where the frames of a source are shown

A screen is a `FrameSink` (`lib/FrameSink.py`): it has a `source`, and it
shows the frames that the source emits.  Assigning `screen.source` is the one
way to change it.  Like the cameras, the screens are a family of
implementations of one idea:

| Screen | Where | What it does |
|--------|-------|--------------|
| `QVideoScreen` | `lib/` (re-exported here) | a widget in a window, with overlays, regions of interest and the mouse |
| `QWebScreen` | `web/` | serves the frames to web browsers, and lets a paired browser control the camera |

`QVideoScreen` stays in `lib/` for now: applications subclass and import it
from there, and `lib` must not import widgets from the packages above it when
it loads.

`web/` is the web screen: the server (`_screen.py`), the page that it sends
(`_page.py`), what a page may change (`_controls.py`, the gate between a page
and a camera), the certificate from Tailscale (`_tailscale.py`) and the QR
code of the pairing address (`_qrcode.py`).  `QWebShareDialog`, the window that
pairs a tablet, is in `widgets/`.  `docs/streaming.rst` describes the protocol
and the two tiers of encryption.

`QVideo.lib.QWebScreen` is the old home of the web screen.  It still
imports, with a `DeprecationWarning`, until the next major release.
