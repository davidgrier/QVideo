'''Notebook and script front door: ``Camera()`` and ``Filter()``.

``Camera()`` finds a camera and returns something that reads frames, and
shows live video and controls in a notebook's cell or in a window.
``Filter()`` lists the filters and builds them by name.  See the chapter
"Trying out an idea" of the documentation.

Modules
-------
camera
    The ``Camera()`` factory, the proxy that it returns and
    ``available_cameras()``.
filter
    The ``Filter()`` factory.
widgets
    The :mod:`ipywidgets` front end (controls, live view, chooser), the
    only module that imports ``ipywidgets``.
windows
    The same in a window, for a script or an IDE.
'''
from .camera import Camera, available_cameras
from .filter import Filter


__all__ = 'Camera Filter available_cameras'.split()
