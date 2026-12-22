Demos
=====

Runnable demo applications.  :doc:`../applications` explains how they are
written, and which one to start from.

The default application is :class:`~QVideo.qcamcorder.QCamcorder`::

    python -m QVideo [-b|-c|-f|-g|-i|-m|-p|-v] [cameraID]

Each demo can also be launched directly::

    python -m QVideo.demos.demo
    python -m QVideo.demos.histogramdemo
    python -m QVideo.demos.uniformitydemo
    python -m QVideo.demos.circulardemo
    python -m QVideo.demos.filterdemo
    python -m QVideo.demos.filterrackdemo
    python -m QVideo.demos.roidemo
    python -m QVideo.demos.trackpydemo
    python -m QVideo.demos.yolodemo
    python -m QVideo.demos.compositedemo
    python -m QVideo.demos.combineddemo
    python -m QVideo.demos.webdemo

All demos accept the same command-line flags to select a camera backend.
If no flag is given, a noise camera is used as a fallback.

.. code-block:: text

    -b [cameraID]   Basler camera (requires pylon SDK)
    -c [cameraID]   OpenCV camera
    -f [cameraID]   FLIR camera (requires Spinnaker SDK)
    -g [cameraID]   GenICam camera via viva-genicam (no vendor SDK)
    -i [cameraID]   IDS Imaging camera (requires IDS peak SDK)
    -m [cameraID]   MATRIX VISION mvGenTLProducer (universal GenICam, not FLIR)
    -p [cameraID]   Raspberry Pi camera module (requires picamera2)
    -v [cameraID]   Allied Vision VimbaX camera
    -h              Show help and exit

Demo
----

The base demo displays a live video screen alongside a camera control tree.
It is the starting point for the demos that follow and for applications of
your own.

.. automodule:: QVideo.demos.demo
   :members:

HistogramDemo
-------------

A live intensity histogram of the frames the screen displays.  The widget takes
the screen, so it needs no connection of its own.

.. literalinclude:: /../demos/histogramdemo.py
   :language: python
   :pyobject: HistogramDemo._setupUi

.. automodule:: QVideo.demos.histogramdemo
   :members:

UniformityDemo
--------------

Mean intensity across the frames the screen displays, as a function of x and of
y, for finding non-uniform illumination.

.. literalinclude:: /../demos/uniformitydemo.py
   :language: python
   :pyobject: UniformityDemo._setupUi

.. automodule:: QVideo.demos.uniformitydemo
   :members:

CircularDemo
------------

A recorder that always holds the last few seconds.  It listens to the camera,
not to the screen, so it keeps every frame.

.. literalinclude:: /../demos/circulardemo.py
   :language: python
   :pyobject: CircularDemo._setupUi

.. automodule:: QVideo.demos.circulardemo
   :members:

FilterDemo
----------

A fixed rack of filters that runs on a worker thread.  The screen displays the
rack's pipeline instead of the camera, so a slow filter leaves the interface
responsive.

.. literalinclude:: /../demos/filterdemo.py
   :language: python
   :pyobject: FilterDemo._setupUi

.. automodule:: QVideo.demos.filterdemo
   :members:

TrackpyDemo
-----------

Detected particle positions drawn on the live video, using the Crocker-Grier
algorithm of `trackpy <https://soft-matter.github.io/trackpy/>`_.  Detection
runs on its own thread.

.. literalinclude:: /../demos/trackpydemo.py
   :language: python
   :pyobject: TrackpyDemo._setupUi

.. automodule:: QVideo.demos.trackpydemo
   :members:

YoloDemo
--------

Detected objects drawn as labeled boxes on the live video, using a YOLO model
in ONNX format, run by OpenCV.

.. literalinclude:: /../demos/yolodemo.py
   :language: python
   :pyobject: YoloDemo._setupUi

.. automodule:: QVideo.demos.yolodemo
   :members:

FilterRackDemo
--------------

A camcorder whose frames pass through an editable
:class:`~QVideo.lib.qfilterrack.QFilterRack`, with three recording modes
selectable at runtime: **Raw** (unfiltered, at the camera's full rate),
**Filtered** (the rack's output, at the full rate) and **Display** (the rack's
output at the throttled display rate).

.. literalinclude:: /../demos/filterrackdemo.py
   :language: python
   :pyobject: FilterRackDemo._setupUi

.. automodule:: QVideo.demos.filterrackdemo
   :members:

CompositeDemo
-------------

A trackpy overlay and a *Composite* checkbox.  When it is checked the recorder
saves the rendered scene, video plus particle markers, instead of the raw
camera frames.

.. literalinclude:: /../demos/compositedemo.py
   :language: python
   :pyobject: CompositeDemo._setupUi

.. automodule:: QVideo.demos.compositedemo
   :members:

CombinedDemo
------------

Filters, an overlay and composite recording together.  The overlay locates
particles in the *filtered* video, and a fourth recording mode saves the
rendered scene.  The module docstring shows the data flow.

.. literalinclude:: /../demos/combineddemo.py
   :language: python
   :pyobject: CombinedDemo._setupUi

.. automodule:: QVideo.demos.combineddemo
   :members:

ROIDemo
-------

A draggable rectangular region of interest.  While recording, only the pixels
inside it are saved, which allows high-rate recording of a cropped region.

.. literalinclude:: /../demos/roidemo.py
   :language: python
   :pyobject: ROIDemo._setupUi

.. automodule:: QVideo.demos.roidemo
   :members:

WebDemo
-------

A camcorder whose video can also be watched in a browser.  A window with a QR
code pairs a tablet or phone.  It needs the ``stream`` extra.

.. literalinclude:: /../demos/webdemo.py
   :language: python
   :pyobject: WebDemo._setupUi

.. automodule:: QVideo.demos.webdemo
   :members:
