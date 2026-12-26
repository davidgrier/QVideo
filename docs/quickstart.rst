Quickstart
==========

This page takes you from installation to a program that shows live video,
adjusts the camera, filters the frames and records them.  It uses a simulated
camera, so you need no hardware, and the last section changes it for a real
one.

Install QVideo
--------------

.. code-block:: bash

   pip install "QVideo[pyqt6]"

QVideo needs a Qt binding, and ``pyqt6`` in the brackets installs the
recommended one.  With ``pyqt5`` you get PyQt5, and with no brackets QVideo
uses the binding that you have.  PySide6 (``pyside6``) is experimental: it
crashes at random.

Other names in the brackets add features, for example
``"QVideo[pyqt6,dvr,av]"`` for lossless recording (:doc:`recording`).

Run the camcorder
-----------------

.. code-block:: bash

   python -m QVideo          # a simulated camera
   python -m QVideo -c       # a webcam

The window shows live video, the controls of the camera, and the buttons of
the recorder.  :doc:`compatibility` has the flags for other cameras.

The rest of this page builds a program like this one.

Step 1: show live video
-----------------------

.. code-block:: python

   from QVideo.cameras.Noise import QNoiseCamera
   from QVideo.lib import QVideoSource
   from QVideo.screens import QVideoScreen
   import pyqtgraph as pg   # after QVideo, which selects the Qt binding

   app = pg.mkQApp()

   source = QVideoSource(QNoiseCamera())
   screen = QVideoScreen()
   screen.source = source

   screen.show()
   source.start()
   app.exec()

A *source* reads the camera in a thread of its own and emits the frames.  The
*screen* shows the frames of whatever source you give it.  Everything in
QVideo that uses frames is connected in this way, by assigning its ``source``.

Step 2: add the controls of the camera
--------------------------------------

A camera knows what can be adjusted, and a camera tree makes the controls
from that.  The tree also has the source:

.. code-block:: python

   from QVideo.cameras.Noise import QNoiseTree
   from QVideo.screens import QVideoScreen
   from qtpy.QtWidgets import QHBoxLayout, QWidget
   import pyqtgraph as pg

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

Step 3: filter the frames
-------------------------

A filter rack holds filters that you can add, reorder and adjust while the
program runs.  It applies them on a thread of its own, so a slow filter does
not freeze the window.  Add this to the program, before ``window.show()``:

.. code-block:: python

   from QVideo.lib import QFilterRack

   rack = QFilterRack(source=source)
   rack.addByName('Smoothing')
   layout.addWidget(rack)
   screen.source = rack.pipeline

The *pipeline* of the rack takes frames from one source and is itself a
source, of filtered frames.  The last line shows those on the screen.

If you know which filters you want, you do not need the rack:

.. code-block:: python

   from QVideo.filters import EdgeFilter, SmoothingFilter
   from QVideo.lib import QFilterPipeline

   pipeline = QFilterPipeline(source, [SmoothingFilter(), EdgeFilter()])
   screen.source = pipeline

Step 4: record
--------------

The recorder has a ``source`` too.  Give it the pipeline to record the
filtered frames, or ``source`` to record what the camera sent.  Add this
before ``window.show()``:

.. code-block:: python

   from QVideo.dvr import QDVRWidget

   dvr = QDVRWidget()
   dvr.source = rack.pipeline
   layout.addWidget(dvr)

The extension of the file name chooses the format.  ``.avi`` and ``.mkv`` are
lossless.

Use a real camera
-----------------

Each kind of camera has a class for the camera and one for its tree.  Change
the import, and leave the rest of the program as it is:

.. code-block:: python

   from QVideo.cameras.OpenCV import QOpenCVTree   # a webcam
   from QVideo.cameras.Viva import QVivaTree       # a GenICam camera

   tree = QOpenCVTree()

Better, let the person who runs the program choose, with the flags that
``python -m QVideo`` has.  :doc:`applications` shows how.

If a camera will not open
-------------------------

The program ends and says why, and what to try.  It never shows you a simulated
camera in place of the one that you asked for.  To see where it failed, ask for
the details::

    python -m QVideo -f --log-level debug

Then see :doc:`compatibility` for what each kind of camera needs.

Where to go next
----------------

- :doc:`applications`: turn this into an application of your own, starting
  from the demo that is closest to it.
- :doc:`recording`: formats, scripts, and how to read a recording.
- :doc:`scripts`: a function of your own on live video, in a few lines.
- :doc:`jupyter`: the same camera in a notebook, with no window.
- :doc:`extending`: write a filter, or draw your own analysis on the video.
