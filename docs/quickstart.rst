Quickstart
==========

Installation
------------

QVideo needs a Qt binding.  PyQt6 is recommended; PyQt5 is also supported:

.. code-block:: bash

   pip install QVideo[pyqt6]   # PyQt6 (recommended)
   pip install QVideo[pyqt5]   # PyQt5
   pip install QVideo          # use a binding that is already installed

PySide6 (``QVideo[pyside6]``) is experimental: interactions with core
pyqtgraph features appear to cause intermittent crashes, and a filter
pipeline that is dropped while its camera streams (a change of camera, or the
end of the program) can crash it, so it is not yet recommended.

To record video to HDF5 files, add the ``dvr`` extra.  The recorder then
compresses the frames without loss.  The ``av`` extra adds PyAV, which
compresses AVI and MKV video without loss several times faster than OpenCV
does, and also records 16-bit gray frames:

.. code-block:: bash

   pip install QVideo[pyqt6,dvr,av]

QVideo uses PyAV for ``.avi``, ``.mkv`` and ``.mp4`` files if it is
installed, and OpenCV if not.  On macOS, importing PyAV and OpenCV into the
same program prints a one-time warning that both packages contain
the FFmpeg library; QVideo does not use the part of it that clashes.

Run the full camcorder application
-----------------------------------

The quickest way to see QVideo in action is to launch the built-in
camcorder.  Use the flag for your camera type:

.. code-block:: bash

   python -m QVideo -c          # USB webcam via OpenCV
   python -m QVideo -g          # GenICam camera (preferred; no vendor SDK)
   python -m QVideo -b          # Basler camera
   python -m QVideo -f          # FLIR camera
   python -m QVideo -i          # IDS camera
   python -m QVideo -m          # MATRIX VISION / generic GenICam
   python -m QVideo -v          # Allied Vision VimbaX
   python -m QVideo -p          # Raspberry Pi camera

The camcorder window shows the live feed, a property tree for adjusting
camera settings, and a DVR panel for recording.

When more than one camera is connected, a flag alone opens a window that
lists the cameras by name and asks which to open.  To skip the question,
name the camera, with an index or with a part of its name (OpenCV cameras):

.. code-block:: bash

   python -m QVideo -c          # asks, if multiple cameras are connected
   python -m QVideo -c 1        # the second camera of OpenCV
   python -m QVideo -c C920     # the camera whose name contains C920

Display a live feed in your own application
-------------------------------------------

The minimal wiring is a source connected to a display widget:

.. code-block:: python

   from QVideo.cameras.Noise import QNoiseCamera
   from QVideo.lib import QVideoSource
   from QVideo.screens import QVideoScreen
   import pyqtgraph as pg   # after QVideo: QVideo selects the Qt binding

   app = pg.mkQApp()

   source = QVideoSource(QNoiseCamera())
   screen = QVideoScreen()
   screen.source = source

   screen.show()
   source.start()
   app.exec()

:class:`~QVideo.cameras.Noise.QNoiseCamera` generates synthetic noise
frames — no hardware required.  Replace it with the camera of any other
backend to use real hardware:

.. code-block:: python

   from QVideo.cameras.OpenCV import QOpenCVCamera   # USB webcam
   from QVideo.cameras.Genicam import QGenicamCamera # GenICam camera
   from QVideo.cameras.Basler import QBaslerCamera   # Basler camera

The rest of the code is identical — the source, screen, and filter
pipeline do not depend on the underlying hardware.

Add camera controls
-------------------

:class:`~QVideo.lib.qcameratree` reads the camera's registered
properties and builds a control panel automatically.  Each backend has
a tree class (here the noise camera's ``QNoiseTree``) that opens its
camera and provides the source to display:

.. code-block:: python

   from QVideo.cameras.Noise import QNoiseTree
   from QVideo.screens import QVideoScreen
   from qtpy.QtWidgets import QHBoxLayout, QWidget
   import pyqtgraph as pg   # after QVideo and qtpy: they select the binding

   app = pg.mkQApp()

   tree = QNoiseTree()
   source = tree.source
   screen = QVideoScreen()
   screen.source = source

   window = QWidget()
   layout = QHBoxLayout(window)
   layout.addWidget(screen)
   layout.addWidget(tree)
   window.show()

   source.start()
   app.exec()

Apply image filters
-------------------

Put a :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` between the source
and the screen.  It runs the filters, in order, on a worker thread of its
own, so even a slow filter never makes the interface unresponsive:

.. code-block:: python

   from QVideo.lib import QFilterPipeline
   from QVideo.filters import SmoothingFilter, EdgeFilter

   pipeline = QFilterPipeline(source, [SmoothingFilter(), EdgeFilter()])
   screen.source = pipeline

The pipeline looks like a source, so a recorder can use it too
(``dvr.source = pipeline``) and record exactly what the screen shows.  If
the filters cannot keep up with the camera, the pipeline processes the
newest frame and counts the frames it skipped (``framesDropped``).  Pass
``depth=8`` to queue up to eight frames instead.  A filter that raises
an exception is logged and removed from the pipeline; the rest keep
working.

For filters you can add, remove, reorder and switch on or off while the
program runs, use a :class:`~QVideo.lib.qfilterrack.QFilterRack`.  It is a
widget that owns the pipeline:

.. code-block:: python

   from QVideo.lib import QFilterRack

   rack = QFilterRack(source=source)
   screen.source = rack.pipeline
   layout.addWidget(rack)

To apply the same filters to recorded frames, call the rack:
``rack(frame)`` filters the frame in your thread.

Record and play without a window
--------------------------------

The DVR panel is a control panel for two objects that work without a window.
A :class:`~QVideo.dvr.qrecorder.QRecorder` writes the frames of a source to a
file, on a thread of its own, and a
:class:`~QVideo.dvr.qplayer.QPlayer` plays a file at its own frame rate.  The
extension of the file name chooses the format.  Like other Qt objects they
need the event loop of the application, which in a script you run yourself:

.. code-block:: python

   from qtpy.QtCore import QCoreApplication
   from QVideo.cameras.Noise import QNoiseCamera
   from QVideo.lib import QVideoSource
   from QVideo.dvr import QRecorder, QPlayer, formats

   app = QCoreApplication([])
   source = QVideoSource(QNoiseCamera())
   source.start()

   recorder = QRecorder(source)
   recorder.recording.connect(lambda on: on or app.quit())
   recorder.start('run.mkv', nframes=300, overwrite=True)
   app.exec()

   player = QPlayer()
   player.ended.connect(app.quit)
   player.start('run.mkv')
   app.exec()
   player.stop()

To analyze a recording, open it and use it like a list of arrays.  No thread
or clock is involved, so it is as fast as the file can be read:

.. code-block:: python

   with formats.openVideo('run.mkv') as video:
       print(len(video), video[0].shape)
       mean = [frame.mean() for frame in video]
       middle = video[100:200]

If a camera will not open
-------------------------

The camera factory reports why a camera could not be opened in one line,
for example ``Flir: Feature not present``, and falls back to the simulated
camera.  To see where in QVideo or in the camera library it failed, turn on
debug logging, which also prints the traceback::

    python -c "import logging
    logging.basicConfig(level=logging.DEBUG)
    from QVideo.qcamcorder import main
    main()" -f

Replace ``-f`` by the flag of your camera (see :doc:`api/demos`).

Next steps
----------

- :doc:`architecture` — how the camera, threading, UI, and filter layers
  fit together.
- :doc:`api/lib` — full API reference for the core abstractions.
- :doc:`api/cameras` — available camera backends and their options.
- :doc:`api/filters` — available image filters.
- :doc:`api/dvr` — recording and playback.
- :doc:`api/demos` — runnable recipes, from a minimal camera and screen to
  filters, detection overlays and recording, to read and combine.
