# overlays: graphics drawn over live video

An overlay analyzes frames and draws its results on a `QVideoScreen`:
`QTrackpyOverlay` finds particles with trackpy and `QYoloOverlay` detects
objects with a YOLO network.  Each has a widget (`Q...Widget`) with its
controls.

`QTrackpyOverlay` needs a package that most users do not install, so the
modules are imported on first use.  Install it with
`pip install "QVideo[trackpy]"`.

`QYoloOverlay` needs nothing more than QVideo: OpenCV runs an ONNX model, with
no `torch` and no `ultralytics`.  The docs say how to prepare the file.

`docs/extending.rst` ("Overlays") explains how to write one.
