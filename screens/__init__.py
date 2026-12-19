'''Where the frames of a source are shown.

Like the cameras, the screens are a family of implementations of one idea:
a :class:`~QVideo.lib.FrameSink` with a ``source`` whose frames it shows.

Classes
-------
QVideoScreen
    A widget that shows the frames in a window, with overlays and mouse
    handling.  It lives in :mod:`QVideo.lib`.
QWebScreen
    Serves the frames to web browsers.  See :mod:`QVideo.screens.web`.
'''
from QVideo.lib import QVideoScreen
from QVideo.screens.web import QWebScreen


__all__ = ['QVideoScreen', 'QWebScreen']
