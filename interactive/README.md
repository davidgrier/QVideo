# interactive: QVideo for notebooks and scripts

`Camera()` finds a camera and returns an object that reads frames:

```python
from QVideo import Camera, Filter

camera = Camera()                 # or await Camera(), to choose in a notebook
camera.filters = Filter('Smoothing', 'Canny')
camera.live_view()                # in the cell, or in a window
frame = camera.read()
```

| Module | Contents |
|--------|----------|
| `camera.py` | `Camera()`, `available_cameras()` and the proxy |
| `filter.py` | `Filter()`: list filters and build them by name |
| `widgets.py` | the `ipywidgets` front end: chooser, controls, live view |
| `windows.py` | the same live view, controls and pictures in a window |
| `_display.py` | what both do to an image before they show it |

Only `widgets.py` imports `ipywidgets`, and only when a notebook feature is
used, so `Camera()` works in a plain script.  See the chapter "Using QVideo
in Jupyter" in `docs/jupyter.rst`, and `docs/scripts.rst`.
