# QVideo: Qt framework for video cameras

[![PyPI version](https://img.shields.io/pypi/v/QVideo)](https://pypi.org/project/QVideo/)
[![Python](https://img.shields.io/pypi/pyversions/QVideo)](https://pypi.org/project/QVideo/)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](LICENSE.md)
[![Tests](https://github.com/davidgrier/QVideo/actions/workflows/test.yml/badge.svg)](https://github.com/davidgrier/QVideo/actions/workflows/test.yml)
[![Documentation](https://app.readthedocs.org/projects/qvideo/badge/?version=latest)](https://qvideo.readthedocs.io/en/latest/)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.19239402.svg)](https://doi.org/10.5281/zenodo.19239402)

**QVideo** connects scientific cameras to Qt programs (PyQt6 or PyQt5; PySide6
is experimental).  It shows live video, builds the controls of a camera from
what the camera can do, filters the frames, records them without loss at high
frame rates and bit depths, and draws the results of an analysis over them.  A
program that is written for one camera runs with any other.  QVideo also works
in a Jupyter notebook, and can show the video and the controls in a web
browser.

<img src="https://raw.githubusercontent.com/davidgrier/QVideo/main/docs/dvrdemo.png" width="75%" alt="QVideo interface demo">

QVideo serves two kinds of work: building vision applications for research and
engineering, and teaching and learning machine vision by trying out ideas with
a few lines of Python.  Both use the same cameras and filters, so an idea that
works can grow into an application.

## Features

- **One interface for every camera.**  GenICam cameras of any vendor, webcams
  and Raspberry Pi cameras are used in the same way, and their controls are
  built automatically.
- **Live video that does not freeze.**  The camera, the filters, the recorder
  and the analysis each have a thread of their own.
- **Filters.**  Combine 24 filters while the program runs, and export the
  result as a Python function.
- **Recording without loss.**  HDF5 with a timestamp for every frame, or AVI
  and MKV video, up to 16 bits.
- **Overlays.**  Locate particles with trackpy or detect objects with YOLO, and
  record the video with the markers drawn on it.
- **Notebooks.**  `await Camera()` finds a camera, and `camera.live_view()`
  shows it in the cell.
- **Tablets and phones.**  Scan a QR code to watch in a browser.  With the
  operator's permission, adjust the camera from there.

## Installation

```bash
pip install "QVideo[pyqt6]"
python -m QVideo              # try it, with a simulated camera
python -m QVideo -c           # or with a webcam
```

QVideo needs a Qt binding: PyQt6 (recommended) or PyQt5 (`QVideo[pyqt5]`).
`pip install QVideo` installs none and uses the one that you have.  PySide6
(`QVideo[pyside6]`) is experimental and crashes at random.

### Raspberry Pi

PyPI has no prebuilt ARM wheels for PyQt5 or PyQt6, so the system-provided
packages must be used instead.  Create the virtual environment with
`--system-site-packages` so pip can see them:

```bash
sudo apt install python3-pyqt6 python3-pyqt6.qtsvg
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install QVideo
```

Replace `python3-pyqt6` with `python3-pyqt5` if you prefer PyQt5.

### Extras

| Extra | What it adds |
|-------|--------------|
| `genicam` | GenICam cameras (USB3 Vision and GigE Vision), with no vendor SDK |
| `harvesters` | GenICam cameras through the driver of their vendor ([not available yet](https://qvideo.readthedocs.io/en/latest/compatibility.html)) |
| `picamera` | Raspberry Pi cameras |
| `dvr` | HDF5 recording |
| `av` | Faster lossless AVI and MKV recording, with 16 bit gray |
| `trackpy` | The particle-tracking overlay |
| `jupyter` | Controls and live video in a notebook |
| `stream` | Video in a web browser or on a tablet |

Combine them: `pip install "QVideo[pyqt6,genicam,dvr]"`.

## Quick start

```python
from QVideo.cameras.Noise import QNoiseCamera
from QVideo.lib import QVideoSource
from QVideo.screens import QVideoScreen
import pyqtgraph as pg   # after QVideo: QVideo selects the Qt binding

pg.mkQApp()

source = QVideoSource(QNoiseCamera())   # synthetic noise: no hardware
screen = QVideoScreen()
screen.source = source                 # the screen shows what the source emits

screen.show()
source.start()
pg.exec()
```

Replace `QNoiseCamera` with `QOpenCVCamera` (from `QVideo.cameras.OpenCV`),
`QVivaCamera` (from `QVideo.cameras.Viva`) or another camera, and the rest
stays as it is.  The [quickstart](https://qvideo.readthedocs.io/en/latest/quickstart.html)
adds controls, filters and a recorder to this program.

## Try an idea

Run a function of your own on live video, in a script or an IDE:

```python
from QVideo import Camera
import cv2

def edges(frame):
    return cv2.Canny(frame, 50, 150)

camera = Camera()           # the first camera that it finds
camera.filters = [edges]
camera.live_view()          # a window, with the controls of the camera
frame = camera.read()       # after you close it: a (filtered) NumPy array
```

See [Trying out an idea](https://qvideo.readthedocs.io/en/latest/scripts.html).

## In a Jupyter notebook

QVideo needs no window in a notebook.  Install it into the notebook's own
environment with the `%pip` magic, restart the kernel, and ask for a camera:

```python
%pip install "QVideo[pyqt6,jupyter]"
```

```python
from QVideo import Camera, Filter

camera = await Camera()                        # opens the camera it finds
camera.filters = Filter('Smoothing', 'Canny')  # optional; Filter() lists them
camera.live_view()                             # live video in the cell
frame = camera.read()                          # a (filtered) NumPy array
```

`camera.controls()` shows the camera's settings as widgets.  See the
[Jupyter chapter](https://qvideo.readthedocs.io/en/latest/jupyter.html) for
details, including what to do if widgets show up as text.

## Cameras

| Camera | Flag | Tested on |
|--------|------|-----------|
| Any GenICam camera (USB3 Vision or GigE Vision) | `-g` | macOS, Ubuntu, with FLIR cameras |
| USB webcam (OpenCV) | `-c` | macOS, Ubuntu, Raspberry Pi OS |
| FLIR, with Spinnaker | `-f` | macOS, Ubuntu |
| Raspberry Pi camera module | `-p` | Raspberry Pi OS |

We intend `-g` to work with every camera that follows the GenICam standard.  If
yours does not, please [tell us](https://github.com/davidgrier/QVideo/issues).
A camera with special requirements can have a backend of its own, if somebody
can test it.  Nothing has been tested on Windows.
[Choosing a camera](https://qvideo.readthedocs.io/en/latest/compatibility.html)
has the versions, and what each camera needs.

QVideo is tested with Python 3.11 to 3.14.

## Writing a new camera backend

Subclass `QCamera` and implement three methods:

```python
from QVideo.lib import QCamera

class MyCamera(QCamera):

    def __init__(self) -> None:
        super().__init__()
        self.open()

    def _initialize(self) -> bool:
        self.device = open_my_hardware()
        if not self.device:
            return False
        self.registerProperty('width', ptype=int, setter=None,
                              getter=lambda: self.device.width)
        self.registerProperty('height', ptype=int, setter=None,
                              getter=lambda: self.device.height)
        self.registerProperty('fps', ptype=float,
                              getter=lambda: self.device.get_fps(),
                              setter=lambda v: self.device.set_fps(v))
        self.registerProperty('exposure', ptype=float,
                              getter=lambda: self.device.get_exposure(),
                              setter=lambda v: self.device.set_exposure(v))
        return True

    def _deinitialize(self) -> None:
        self.device.close()

    def read(self):
        ok, frame = self.device.read_frame()
        return ok, frame
```

Every camera registers `width`, `height` and `fps`, which the screen and the
recorder use; add whatever else your camera can adjust.  That is all:
`QCameraTree(MyCamera())` shows the controls of the camera, and its `source`
supplies the frames.
[Writing a camera backend](https://qvideo.readthedocs.io/en/latest/backends.html)
explains the rest.

## Filters

Each filter is a `VideoFilter` with a widget (`Q...`) that holds its
controls.  A `QFilterRack` offers them through its *Add filter…* button,
`QFilterRack.addByName('Sobel')` adds one in code, and `Filter('Sobel')`
builds one without a window.

| Category | Filters |
|----------|---------|
| Preprocessing | Bayer to RGB, Color Channel, Dejitter, Difference of Gaussians, Exposure, Gamma Correction, Invert, Region of Interest, Smoothing, Unsharp Mask |
| Edge detection | Canny, Laplacian, Sobel |
| Segmentation | Threshold, Blob |
| Background | Foreground, Running Mean, Running Median, Sample and Hold |
| Calibration | Dark Frame, Flat Field |
| Feature detection | Circle Transform |
| Artistic | Cartoon, Pencil Sketch |

## Overlays

Overlays render analysis results directly on the live `QVideoScreen`.
Particle tracking needs the `trackpy` extra.  Object detection needs no extra,
only an ONNX model, which OpenCV runs with no PyTorch.

| Overlay | Class | Description |
|---------|-------|-------------|
| Particle tracking | `QTrackpyWidget` | Live particle detection using `trackpy` |
| Object detection | `QYoloWidget` | Real-time bounding-box detection using YOLO (ONNX, run by OpenCV) |

## Acknowledgements

Work on this project at New York University is supported by the National
Science Foundation of the United States under award number DMR-2428983 and
by an award from the TAC Program of New York University.
