Core library
============

QCamera
-------

.. automodule:: QVideo.lib.qcamera
   :members:

QVideoSource
------------

.. automodule:: QVideo.lib.qvideosource
   :members:

QRemoteCamera
-------------

.. automodule:: QVideo.lib.remote.camera
   :members:

The protocol of the remote camera
---------------------------------

.. automodule:: QVideo.lib.remote.protocol
   :members:

QCameraOpener
-------------

.. automodule:: QVideo.lib.qcameraopener
   :members:

Image operations
----------------

.. automodule:: QVideo.lib.imageops
   :members:

.. automodule:: QVideo.lib.imagefile
   :members:

Neural networks
---------------

.. automodule:: QVideo.lib.dnn
   :members:

FrameInfo
---------

Every frame emitted by :attr:`~QVideo.lib.qvideosource.QVideoSource.newFrame`
is accompanied by a :class:`~QVideo.lib.videotypes.FrameInfo` stamped in the
capture thread.  Slots that need only the image may accept a single
argument; the extra argument is dropped.

.. automodule:: QVideo.lib.videotypes
   :members:

QCameraTree
-----------

.. automodule:: QVideo.lib.qcameratree
   :members:

FrameSink
---------

:class:`~QVideo.lib.framesink.FrameSink` is the sink side of a source: a
mixin with a ``source`` property whose setter connects the new source and
disconnects the old one.  A screen, a recorder and an overlay widget are
sinks.  The screens are in :doc:`screens`.

.. automodule:: QVideo.lib.framesink
   :members:

VideoFilter
-----------

:class:`~QVideo.lib.videofilter.VideoFilter` is the base class for all
image-processing filters.  It is plain Python, not a Qt object: a filter
runs in a script, a notebook or a worker process without a
``QApplication``, and it can be pickled.  Its widget,
:class:`~QVideo.lib.qvideofilter.QVideoFilter`, is the Qt layer.  Its
``add`` / ``get`` interface separates frame
ingestion from result production, supporting both stateless transforms
(override ``process`` only) and stateful accumulators (override both ``add``
and ``get``).

Stateless filters can also implement
:meth:`~QVideo.lib.videofilter.VideoFilter.to_code`, which returns a
:class:`~QVideo.lib.videofilter.FilterCode` fragment describing the OpenCV
and NumPy calls the filter makes.
:meth:`~QVideo.lib.qfilterrack.QFilterRack.exportPipeline` collects these
fragments to produce a standalone ``filter.py`` file.  See
:ref:`extending-export` for how to add export support to a custom filter.

.. automodule:: QVideo.lib.videofilter
   :members:

.. automodule:: QVideo.lib.qvideofilter
   :members:

ReferenceFilter
---------------

:class:`~QVideo.lib.referencefilter.ReferenceFilter` is the base of the
filters that correct every frame with a reference that the user captures:
:class:`~QVideo.filters.darkframe.DarkFrameFilter` and
:class:`~QVideo.filters.flatfield.FlatFieldFilter` are two.  It averages
frames into the reference; a subclass implements two short methods that
say what the reference is and how it corrects a frame.
:class:`~QVideo.lib.qreferencefilter.QReferenceFilter` is its widget, with
the *frames* spinbox and the *Capture* and *Reset* buttons.  See
:ref:`extending-reference` for an example.

.. automodule:: QVideo.lib.referencefilter
   :members:

.. automodule:: QVideo.lib.qreferencefilter
   :members:

QOverlayWidget
--------------

:class:`~QVideo.lib.qoverlaywidget.QOverlayWidget` is the base of the control
widgets of overlays: it runs the analysis of a worker on a thread of its own,
hands it one frame at a time, passes the results to the graphics item, and
stops cleanly.  A subclass supplies the worker, the graphics item and its
controls.  See :ref:`extending-overlays` for an example.

.. automodule:: QVideo.lib.qoverlaywidget
   :members:

QFilterPipeline
---------------

:class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` runs filters on a worker
thread between a source and its consumers.  It receives ``newFrame`` from
the source, applies the filters in order, and emits ``newFrame`` with the
result and the
:class:`~QVideo.lib.videotypes.FrameInfo`, so processed frames keep the
capture time and index of the frames they came from.  A frame of more
than 8 bits is scaled to 8 bits, between its levels, before the first filter
that is not ``deep``.  It has the same
``newFrame``, ``shapeChanged``, ``fps`` and ``shape`` as a
:class:`~QVideo.lib.qvideosource.QVideoSource`, so a screen or recorder
can use it as its source.

While the worker is busy it keeps up to ``depth`` waiting frames and drops
the oldest when more arrive.  The default ``depth=1`` always processes the
newest frame; a larger depth gives a bounded queue for recording.  Drops
are counted and reported through ``framesDropped``.

A filter that raises is logged, removed from the pipeline, and reported
through ``filterFailed``.  Given a
:class:`~QVideo.lib.qfilterrack.QFilterRack`, the pipeline
follows the rack's switched-on filters and switches off the widget of a
filter that fails.  :class:`~QVideo.lib.qfilterrack.QFilterRack` builds
this pairing for you.

.. automodule:: QVideo.lib.qfilterpipeline
   :members:

QFilterRack
-----------

:class:`~QVideo.lib.qfilterrack.QFilterRack` is a dynamic,
user-editable list of filters with controls.  It wraps each filter in a
slot that carries a ⋮ drag handle for reordering and a × button for
removal.  Set
:attr:`~QVideo.lib.qfilterrack.QFilterRack.editable` to
``False`` to hide all editing controls while keeping the rack callable.

The rack owns a :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` that
follows its switched-on filters.  With a live source the filters run on a
worker thread, a slow filter cannot stall the interface or the camera,
and the pipeline keeps the newest frame when it falls behind.  Connect
consumers to its ``pipeline`` attribute::

   rack = QFilterRack(source=camera)
   screen.source = rack.pipeline

Calling the rack applies the filters to a frame in the caller's thread,
which suits recorded frames.

The toolbar provides two buttons:

**Add filter…**
  Opens a tree dialog listing all
  :class:`~QVideo.lib.qvideofilter.QVideoFilter` subclasses exported by
  ``QVideo.filters``, grouped by their
  :attr:`~QVideo.lib.qvideofilter.QVideoFilter.display_category` class
  attribute.  Category headers are not selectable; clicking a leaf item and
  pressing **OK** (or double-clicking it) adds the filter to the rack.
  Filters without a ``display_category`` appear under *Other*.

**Export…**
  Saves the current pipeline as a standalone Python source file.  Only
  *enabled* (checked) filters are included.  Each filter's
  :meth:`~QVideo.lib.videofilter.VideoFilter.to_code` method provides the
  code fragment and import set; the rack assembles them into a module with a
  ``filter(image: np.ndarray) -> np.ndarray`` function.  Filters that return
  ``None`` from ``to_code`` — typically stateful accumulators such as
  :class:`~QVideo.filters.foreground.ForegroundEstimator` — are skipped and
  noted in a comment.  The generated file is valid, immediately importable
  Python.

A typical exported file looks like this:

.. code-block:: python

   '''Image-processing pipeline generated by QVideo.'''

   import cv2
   import numpy as np


   def filter(image: np.ndarray) -> np.ndarray:
       # Gaussian smoothing, k=5
       image = cv2.GaussianBlur(image, (5, 5), 0)

       # Otsu threshold
       if image.ndim == 3:
           image = image.mean(axis=2).astype(np.uint8)
       image = cv2.threshold(image, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]

       return image

.. automodule:: QVideo.lib.qfilterrack
   :members:

.. autofunction:: QVideo.lib.launch

QFrameRelay
-----------

.. automodule:: QVideo.lib.qframerelay
   :members:

QVideoReader
------------

.. automodule:: QVideo.lib.qvideoreader
   :members:

QVideoWriter
------------

.. automodule:: QVideo.lib.qvideowriter
   :members:

QSnapshot
---------

:class:`~QVideo.lib.qsnapshot.QSnapshot` captures the most recent frame
from any ``newFrame`` signal and saves it to disk on demand.  It has no
visual presence — drop it into any application as a :class:`~qtpy.QtCore.QObject`
and two keyboard shortcuts become available:

- ``Ctrl+Shift+S`` — save a timestamped PNG to the user's home directory
- ``Ctrl+Shift+Alt+S`` — open a file dialog pre-filled with the same name

The source connected to :meth:`~QVideo.lib.qsnapshot.QSnapshot.newFrame`
determines what is captured: raw frames (``QVideoSource.newFrame``),
filtered frames (``QVideoScreen.newFrame``), or the fully rendered scene
with overlays (``QVideoScreen.newFrame`` with ``composite=True``).

.. automodule:: QVideo.lib.qsnapshot
   :members:

QImageSaver
-----------

:class:`~QVideo.lib.qimagesaver.QImageSaver` saves an image that the
application gives it, under a generated name or one that the user chooses in
a dialog, and reports what happened.  ``QSnapshot`` uses one.

.. automodule:: QVideo.lib.qimagesaver
   :members:

clickable
---------

:func:`~QVideo.lib.clickable.clickable` adds a ``clicked()`` signal to any
widget, such as the read-only file name of the DVR panel, which opens a file
dialog when it is clicked.

.. automodule:: QVideo.lib.clickable
   :members:

Camera errors
-------------

Camera backends raise these exceptions when a camera cannot be opened.
The messages say what is missing and what to do about it.

.. automodule:: QVideo.lib.errors
   :members:

QCamcorder
----------

.. automodule:: QVideo.qcamcorder
   :members:
