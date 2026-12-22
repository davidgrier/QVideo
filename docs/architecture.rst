Architecture
============

QVideo moves frames from a camera to whatever uses them.  A **source** emits
frames, a **sink** takes the frames of a source, and a **pipeline** can stand
between them and filter.  Each part knows only the one before it, so an
application is a choice of what to connect.

.. code-block:: text

   QCamera ──► QVideoSource ──► QFilterPipeline ──┬─► QVideoScreen   window
   (hardware)  (a thread)       (a thread,        ├─► QRecorder      file
                                 optional)        ├─► overlays       markers
                                                  └─► QWebScreen     browsers

Sources and sinks
-----------------

A **source** emits ``newFrame(ndarray, FrameInfo)`` for each frame.
:class:`~QVideo.lib.qvideosource.QVideoSource` is the source for a camera.  A
:class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` is a source too, so
whatever takes the frames of a camera can take filtered ones.
:class:`~QVideo.lib.videotypes.FrameInfo` says when the frame was captured,
its number, and the values of black and white if the camera has more than 8
bits.

A **sink** has a ``source``.  Assign it, and the sink disconnects from the old
source and connects to the new one::

    screen.source = pipeline

Never connect a sink to a source by hand: it also has to stop what it was
doing for the old one.  The mixin :class:`~QVideo.lib.framesink.FrameSink`
does this for every sink.

Cameras
-------

A :class:`~QVideo.lib.qcamera.QCamera` opens the device, reads a frame, and
*registers* everything that can be adjusted.  Registration is what lets the
rest of QVideo work with a camera that it knows nothing about: the controls
(:class:`~QVideo.lib.qcameratree.QCameraTree`), the notebook and the web page
are all built from the list of properties.  A registered property is also an
attribute, so ``camera.exposure = 5`` works, and a misspelled name raises
``AttributeError`` instead of being lost.  For the same reason a camera takes
no new public attributes once it has been made: one that needs more is a
subclass.

A camera has two frame rates.  ``fps`` is the rate that was asked for, and
:attr:`~QVideo.lib.qcamera.QCamera.actualFps` is the rate that the camera says
it delivers, which is lower if, for example, the exposure is long.  The source
reports the second one, and the recorder writes it into its files.

:doc:`backends` explains how to write one.

Threads
-------

These parts have a thread of their own, so that none of them can freeze the
window:

* the source, which waits for the camera;
* the pipeline, which runs the filters;
* the recorder, which writes files;
* an overlay, which analyzes frames;
* the web screen, which serves browsers.

**One lock protects the camera.**  Every read of a frame, and every reading or
change of a property, holds it.  So a change that has to stop the camera and
start it again is never interrupted, and a backend needs no locks.

The lock has a consequence for an interface.  The source holds it while it
waits for a frame, so a property that is read from the interface thread waits
too.  Read several properties at once with
:meth:`~QVideo.lib.qcamera.QCamera.state`.  To follow what the camera
changes by itself, such as an automatic exposure, do not poll: name the
properties with :meth:`~QVideo.lib.qcamera.QCamera.watch` and listen to
:attr:`~QVideo.lib.qcamera.QCamera.propertiesChanged`.  The camera tree does
all this for you.

A camera library that holds Python's own lock while it waits needs more than a
thread: :doc:`remote`.

When a sink falls behind
------------------------

A source emits every frame, whether or not anyone keeps up.  Each sink has its
own answer to being too slow:

.. list-table::
   :header-rows: 1
   :widths: 26 74

   * - Sink
     - What it does
   * - Recorder
     - Keeps every frame.  They wait in memory, and the recorder stops before
       it runs out (:doc:`recording`).
   * - Pipeline
     - Takes the newest frame and counts the ones that it skips.  ``depth=8``
       lets eight frames wait.
   * - Screen, web screen
     - Shows the newest frame, at a limited rate.
   * - Overlay
     - Analyzes one frame at a time and skips those that arrive meanwhile.

A widget of your own that takes frames in the interface thread has no such
protection.  If the window is busy, frames pile up in the queue of Qt.  Put a
:class:`~QVideo.lib.qframerelay.QFrameRelay` in between, as the screen does; it
keeps the newest frame only.

Where things are
----------------

=================  ======================================================
Package            What it holds
=================  ======================================================
``lib``            The base classes that you subclass (cameras, filters,
                   readers, writers) and the machinery that runs them
``cameras``        One package for each backend, and the chooser that opens
                   a camera from the command line or in a notebook
``filters``        Image filters, each with its widget
``screens``        Where frames are shown: a window, or a web browser
``dvr``            Recording and playback
``overlays``       Graphics that are drawn on a screen from the frames
``widgets``        Finished widgets that nobody subclasses
``demos``          Recipes to start an application from
``interactive``    ``Camera()`` and ``Filter()``, for notebooks and scripts
=================  ======================================================

A leading ``Q`` marks a Qt object: a widget, a thread, a camera.  A class
without it is plain Python and works without a ``QApplication``.  That is why
a :class:`~QVideo.lib.videofilter.VideoFilter` runs in a script or in another
process, and why its controls are a second class,
:class:`~QVideo.lib.qvideofilter.QVideoFilter`.
