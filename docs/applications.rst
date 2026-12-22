Building an application
=======================

An application in QVideo is a widget that is given the controls of a camera.
It decides what to do with the frames.  This page shows the pattern that the
demos follow, so that you can start from the one that is closest to what you
want.

The smallest application
------------------------

:class:`~QVideo.demos.demo.Demo` shows live video beside the controls of the
camera.  This program adds a histogram to it:

.. code-block:: python

   from QVideo.demos.demo import Demo
   from QVideo.lib import launch
   from QVideo.widgets import QHistogramWidget


   class MyApplication(Demo):

       '''Live video with a histogram.'''

       def _setupUi(self) -> None:
           super()._setupUi()
           self.histogram = QHistogramWidget(self.screen)
           self._controls.addWidget(self.histogram)


   if __name__ == '__main__':
       launch(MyApplication, 'My Application')

Save it as ``myapp.py`` and run it with a simulated camera, or with a flag
that names a real one::

    python myapp.py
    python myapp.py -c

:func:`~QVideo.lib.launch` reads the command line, opens the camera, makes
your widget the center of a window and runs the application.  The flags are
those of ``python -m QVideo``, and ``--help`` lists them.

How a recipe is written
-----------------------

The demos are recipes.  Each adds one idea to a base class, and all of them
are written the same way:

1. The widget takes the camera tree as its first argument.  The base class
   makes the screen and the panel of controls, and connects the camera to the
   screen.
2. The recipe overrides ``_setupUi()`` and calls ``super()._setupUi()``
   first.  Then it builds its widgets, connects them, and adds them to the
   panel, ``self._controls``.
3. Signals between widgets go in ``_connectSignals()``, which the base class
   calls after ``_setupUi()``.  Call ``super()._connectSignals()`` first.  A
   recipe with one or two connections may make them in ``_setupUi()``.

There are two base classes:

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Base class
     - What it gives you
   * - :class:`~QVideo.demos.demo.Demo`
     - ``screen``, ``cameraTree`` and the panel ``_controls``
   * - :class:`~QVideo.qcamcorder.QCamcorder`
     - ``screen``, ``cameraWidget`` (the camera tree), ``source``, the
       recorder ``dvr``, the panel ``_controls``, and hotkeys that save a
       still image

Both can change in a minor release (:doc:`stability`).  If your program has
to last, copy the few lines of ``Demo`` into it.

Choosing a recipe to start from
-------------------------------

Read the recipes in this order.  Each is a short file in ``demos/``, and
``python -m QVideo.demos.histogramdemo`` runs one.  Its docstring has a sketch
of where the frames go.

.. list-table::
   :header-rows: 1
   :widths: 24 20 56

   * - Recipe
     - Extends
     - The idea that it adds
   * - :class:`~QVideo.demos.demo.Demo`
     - ``QWidget``
     - Live video beside the controls of the camera.
   * - :class:`~QVideo.demos.histogramdemo.HistogramDemo`
     - ``Demo``
     - A widget that watches the screen, and sets its display range.
   * - :class:`~QVideo.demos.uniformitydemo.UniformityDemo`
     - ``Demo``
     - Another widget that watches the screen.
   * - :class:`~QVideo.demos.circulardemo.CircularDemo`
     - ``Demo``
     - A recorder that listens to the camera, not to the screen.
   * - :class:`~QVideo.demos.filterdemo.FilterDemo`
     - ``Demo``
     - Filters on a worker thread: the screen displays a pipeline.
   * - :class:`~QVideo.demos.trackpydemo.TrackpyDemo`
     - ``Demo``
     - A detector on a worker thread, and an overlay that the screen draws.
   * - :class:`~QVideo.demos.yolodemo.YoloDemo`
     - ``Demo``
     - The same recipe with another detector.
   * - :class:`~QVideo.qcamcorder.QCamcorder`
     - ``QWidget``
     - The camera, the screen and a recorder.
   * - :class:`~QVideo.demos.filterrackdemo.FilterRackDemo`
     - ``QCamcorder``
     - Choose which stream is recorded: raw, filtered or displayed.
   * - :class:`~QVideo.demos.compositedemo.CompositeDemo`
     - ``QCamcorder``
     - Record what the screen shows, markers included.
   * - :class:`~QVideo.demos.combineddemo.CombinedDemo`
     - ``FilterRackDemo``
     - Filters, an overlay and composite recording together.
   * - :class:`~QVideo.demos.roidemo.ROIDemo`
     - ``QCamcorder``
     - Record only the region inside a rectangle that the user drags.
   * - :class:`~QVideo.demos.webdemo.WebDemo`
     - ``QCamcorder``
     - Share the video with a tablet or phone (:doc:`streaming`).

To combine ideas, decide which stream each part needs.  An overlay can look
for particles in the frames of the camera or in the filtered ones, and only
your application knows which is right.
:class:`~QVideo.demos.combineddemo.CombinedDemo` shows one answer.

.. _shutting-down:

Shutting down
-------------

**Quitting the application needs nothing from you.**  The camera, the filter
pipeline, the recorder and the overlays each run a thread, and each stops
when the application emits ``aboutToQuit``.

An application that removes part of its interface while it keeps running has
to stop that part first.  Closing a window does not do it, because Qt sends
the close event to the window and not to the widgets inside it.  In order:

1. Stop what supplies the frames: ``tree.stop()`` for the camera,
   ``pipeline.stop()`` for a pipeline of your own.  A
   :class:`~QVideo.lib.qfilterrack.QFilterRack` stops its pipeline when it is
   deleted.
2. Stop what uses them: ``stop()`` of a recorder, a player, the DVR panel or
   an overlay widget.
3. Delete the window with ``deleteLater()``.

Every ``stop()`` waits for its thread to finish, and is safe to call twice.
A component of your own that starts a thread should have one too, connected
to ``aboutToQuit``.  Never delete a widget from a worker thread.
