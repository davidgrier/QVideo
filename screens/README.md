# screens: where the frames of a source are shown

A screen is a `FrameSink` (`lib/framesink.py`): it has a `source`, and it
shows the frames that the source emits.  Assigning `screen.source` is the one
way to change it.  Like the cameras, the screens are a family of
implementations of one idea:

| Screen | Where | What it does |
|--------|-------|--------------|
| `QVideoScreen` | `qvideoscreen.py` | a widget in a window, with overlays, regions of interest and the mouse |
| `QWebScreen` | `web/` | serves the frames to web browsers, and lets a paired browser control the camera |

`lib` does not import this package when it loads (it is above `lib`);
`QVideo.lib.QVideoScreen` still works, with a `DeprecationWarning`, until the
next major release.

`web/` is the web screen.  `QWebScreen` (`_screen.py`) is the only Qt object:
its signals, its settings and the `FrameSink` hooks, delegating to plain
Python that runs and is tested without Qt:

| module | what it does |
|---|---|
| `_access.py` | `Access`, `Viewer`: the secret, pairing, the paired browsers, the rate limit |
| `_broker.py` | `Broker`: who controls the camera, and what is said between it and the pages |
| `_controls.py` | the gate: what a page may change, and the check of each value |
| `_frames.py` | `Newest`, `Encoder`: the newest frame, and its levels, size and JPEG |
| `_server.py` | `Server`, `Hub`, `Client`: the aiohttp application, its thread and its connections |
| `_tls.py` | `Certificate`: read, renew and watch the files |
| `_page.py` | the page that the browser gets |
| `_tailscale.py`, `_qrcode.py` | the certificate from Tailscale; the QR code of the pairing address |

`QWebShareDialog`, the window that pairs a tablet, is in `widgets/`.
`docs/streaming.rst` describes the protocol and the two tiers of encryption.

`QVideo.lib.QWebScreen` is the old home of the web screen.  It still
imports, with a `DeprecationWarning`, until the next major release.
