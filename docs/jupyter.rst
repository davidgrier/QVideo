Using QVideo in Jupyter
=======================

The same code runs in a script or an IDE, where the video has a window
(:doc:`scripts`).

Installation
------------

In a notebook, install QVideo with the ``%pip`` magic.  Unlike ``pip`` in a
terminal, it installs into the environment that the notebook's kernel uses,
so ``import QVideo`` works afterwards:

.. code-block:: python

   %pip install "QVideo[pyqt6,jupyter]"

``pyqt6`` is the Qt binding that QVideo needs, even without a window, and
``jupyter`` installs :mod:`ipywidgets`, which draws the controls and the live
video in the notebook.  Then restart the kernel (**Kernel > Restart**) and
reload the browser tab.  If something does not work, see
:ref:`jupyter-widgets`.

Acquiring a frame
-----------------

.. code-block:: python

   from QVideo import Camera

   camera = await Camera()
   frame  = camera.read()

``await Camera()`` probes all installed backends and opens a camera that
works:

- With one real camera, it opens that camera.  The simulated Noise camera
  is only a fallback, and ``Camera('Noise')`` selects it.
- With no camera, it says that no hardware was found and uses Noise.
- With several real cameras, a chooser appears: select a camera from the
  drop-down and click **Open**.  The cell shows ``[*]`` until you do.

To see which cameras there are without opening one:

.. code-block:: python

   from QVideo import available_cameras

   available_cameras()
   # [('OpenCV', 0, 'FaceTime HD Camera'), ('Noise', 0, 'Noise')]

Each entry holds the arguments of ``Camera()`` and the name that the
device gives itself, so ``Camera('OpenCV', 0)`` opens the first.  The
function opens and closes each camera to see that it works, so the light
of a camera may blink.

To open the first available camera without any output:

.. code-block:: python

   camera = Camera()
   frame  = camera.read()

To request a specific backend by name:

.. code-block:: python

   camera = Camera('OpenCV')   # USB webcam
   camera = Camera('Viva')     # GenICam camera
   camera = Camera('Noise')    # synthetic noise — no hardware required

A camera stays open until ``camera.close()`` or the end of the session.  To
free it as soon as you are done, use it in a ``with`` block:

.. code-block:: python

   with Camera() as camera:
       frame = camera.read()

Displaying a frame
------------------

.. code-block:: python

   import matplotlib.pyplot as plt

   plt.imshow(frame, cmap='gray')   # grayscale
   plt.axis('off')
   plt.show()

Omit ``cmap='gray'`` for color frames.

Adjusting camera properties
----------------------------

Camera properties are accessible as attributes:

.. code-block:: python

   camera.fps      = 30.0
   camera.width    = 1280
   camera.exposure = 0.01   # seconds — camera-dependent

To list all properties the active camera exposes:

.. code-block:: python

   print(list(camera.properties))

``camera.settings`` has the values of those that you can change.  Save it and
assign it later to put the camera back as it was:

.. code-block:: python

   saved = camera.settings
   camera.fps = 10.
   camera.settings = saved

``camera.state()`` also has those that you can only read, such as a
temperature.

Interactive property panel
--------------------------

``camera.controls()`` shows the settings of the camera as sliders, check boxes
and lists.  Make it the last line of a cell:

.. code-block:: python

   camera.controls()

Read-only properties are shown but disabled.  Click **Refresh** to
re-read all values from the camera (useful after a resolution change or
other external adjustment).

Live video feed
---------------

``camera.live_view()`` shows live video in the cell, and you can run other
cells while it plays:

.. code-block:: python

   live = camera.live_view()

To stop the feed:

.. code-block:: python

   live.stop()

Pass ``fps`` to control the display update rate (default 30):

.. code-block:: python

   live = camera.live_view(fps=10.0)

A browser shows 8 bits.  For a camera of more than 8 bits, a **Levels**
drop-down appears under the picture and chooses how the counts are scaled:
the range of the camera (the default), auto contrast (the 1st and 99th
percentiles of the frames, smoothed so that the picture does not flicker),
or the full 16 bits.  It changes the display only, not the frames that
``camera.read()`` returns.

Looking at one frame
--------------------

.. code-block:: python

   camera.show()                    # a new frame, in the cell
   camera.show(stack.mean(axis=0))  # any image of your own
   camera.show(contrast='camera')   # 'auto' (default), 'camera', 'full'
   camera.show(contrast=(100, 900)) # or the black and white you choose

``camera.show()`` displays one frame as a PNG, without a live feed.  A
camera of more than 8 bits is scaled to the display by ``contrast`` (auto
contrast by default, so that a 12 bit frame is not nearly black); an 8 bit
frame is shown as it is.

Filtering frames
----------------

``camera.filters`` is a list of filters that ``camera.read()`` and
``camera.live_view()`` apply to every frame, in order.  Use any of the
filters in ``QVideo.filters``, or any function that takes a frame and
returns a frame:

.. code-block:: python

   from QVideo.filters import DarkFrameFilter, GammaFilter

   camera = await Camera()
   gamma = GammaFilter()
   camera.filters = [DarkFrameFilter(), gamma]
   camera.live_view()           # shows the filtered video
   frame = camera.read()        # a filtered frame

Change the list while the feed runs and the next frame uses it:

.. code-block:: python

   camera.filters.append(lambda frame: 255 - frame)
   camera.filters = []          # back to raw frames

Filters have settings, which you change on the filter itself, for example
``gamma.gamma = 0.5``; the documentation of each filter names them.

- A filter that raises is reported with a warning and removed from the
  list; the feed continues with the others.
- A filter that needs several frames before it has a result, such as an
  average, makes ``read()`` take more frames until it has one.
- Filters run in the notebook's own process, one frame at a time, so a slow
  filter lowers the rate of the display but not what the camera captures.

Finding filters by name
~~~~~~~~~~~~~~~~~~~~~~~

``Filter()`` lists the filters that QVideo provides, and ``Filter('name')``
builds them, so that a notebook needs no imports:

.. code-block:: python

   from QVideo import Camera, Filter

   Filter()                         # ['Blob', 'Canny', 'Cartoon', ...]

   camera = await Camera()
   camera.filters = Filter('Smoothing', 'Canny')
   camera.filters = Filter(['Smoothing', 'Canny'])    # the same

Case and spaces do not matter (``'darkframe'`` finds ``'Dark Frame'``), and
a name that does not exist raises an error that suggests the nearest ones.
The filters come with their default settings; change them through the list:

.. code-block:: python

   camera.filters[1].threshold1 = 50

A filter that needs a calibration, such as ``'Dark Frame'`` or
``'Flat Field'``, passes frames through until it has one.  Keep the filter
and call ``capture()`` to take the calibration from the next frame:

.. code-block:: python

   camera.filters = Filter('Dark Frame')
   camera.filters[0].capture()

Acquiring a sequence of frames
-------------------------------

.. code-block:: python

   frames = camera.frames(50)   # a list of 50 frames
   stack  = camera.stack(50)    # one array, shape (50, height, width, ...)

Both apply ``camera.filters``, as ``camera.read()`` does.  A stack is held
in memory: 100 frames of 1920 x 1200 at 16 bits take about 460 MB.

Recording a video
-----------------

.. code-block:: python

   camera.record('run1.mkv', n=300)          # 300 frames
   camera.record('run2.mkv', seconds=10)     # ten seconds
   camera.record('run3.h5', n=1000, seconds=60)   # whichever comes first

``camera.record()`` returns the path when the recording is complete, so the
next line of the cell runs on a finished file.  The extension chooses the
format, as in the DVR panel: ``.mkv`` and ``.avi`` are lossless, ``.mp4``
is lossy and holds 8 bits (a deep camera is scaled between its levels), and
``.h5`` also keeps the time of every frame, and the camera's own timestamp
if it gives one.  ``camera.filters`` are applied,
the file declares the frame rate that the camera reports (``fps=`` sets it),
and an existing file is an error unless you pass ``overwrite=True``.  The
interrupt button of the notebook stops a recording and leaves a file that
can be read.  If the frames arrive at a rate more than 10% off the one the
file declares (a webcam slows down in dim light, a slow filter misses
frames), the log warns with the measured rate, and ``fps=`` sets it on the
next recording.  Read the video back with
``QVideo.dvr.formats.openVideo('run1.mkv')``.

Saving a frame
--------------

.. code-block:: python

   path = camera.save()                 # camera_20261107_101500.png
   camera.save('background.tiff')       # the format follows the extension
   camera.save('mean.png', stack.mean(axis=0).astype('uint8'))

``camera.save()`` writes a new frame, or the image that you give it, and
returns the path.  It does not replace a file with a generated name.  A
camera of more than 8 bits is saved to a 16 bit PNG or TIFF, stretched so
that its black and white levels run from 0 to 65535; a JPEG gets 8 bits.
It raises ``ValueError`` for an image that cannot be saved and ``OSError``
for a file that cannot be written.

Choosing between webcams
------------------------

``Camera('OpenCV', cameraID=1)`` opens the second webcam.  The number is
OpenCV's, and it can change when you plug in another camera.  To name the
camera instead, use its class, which takes a part of the name:

.. code-block:: python

   from QVideo.cameras.OpenCV import OpenCVDevices, QOpenCVCamera

   for device in OpenCVDevices.devices():
       print(device)       # CameraDevice(index=0, name='HD Pro ...', ...)

   camera = QOpenCVCamera(cameraID='C920')

.. _jupyter-widgets:

If something does not work
--------------------------

**A cell prints** ``HBox(children=(Dropdown(...)))`` **instead of a list.**
The notebook got the widget and cannot draw it, because the browser part of
:mod:`ipywidgets` is not loaded.  Try these in order:

1. Reload the browser tab, and run the cell again.
2. Restart the kernel.  If you installed :mod:`ipywidgets` while JupyterLab was
   running, restart JupyterLab as well.
3. Install the browser part into the environment that runs JupyterLab:
   ``pip install -U ipywidgets jupyterlab_widgets``, and restart it.

Meanwhile you do not need widgets: ``Camera('OpenCV')`` opens a camera by name,
``camera.read()`` returns a frame, and ``camera.show()`` displays one.

**No list appears, only a line of text** such as ``Using Flir``.
:mod:`ipywidgets` is not installed.  Install the ``jupyter`` extra as above.

**import QVideo fails after you installed it.**  The kernel probably runs in
another environment than the one that you installed into.  This shows which:

.. code-block:: python

   import sys
   print(sys.executable)

The ``%pip`` magic always installs into that one.  To use another environment,
register it as a kernel, and choose it in the kernel menu:

.. code-block:: bash

   pip install ipykernel
   python -m ipykernel install --user --name qvideo --display-name "QVideo"

**The computer has no display**, such as a server.  Say so before you import
QVideo:

.. code-block:: python

   import os
   os.environ['QT_QPA_PLATFORM'] = 'offscreen'
   from QVideo import Camera
