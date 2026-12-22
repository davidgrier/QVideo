Writing filters and overlays
============================

A **filter** changes the image: it takes a frame and returns a frame.  An
**overlay** finds something in the image and draws it over the video; the
frames stay as they are.  Each is one or two small classes, and nothing in
QVideo itself has to change.

.. contents:: On this page
   :local:
   :depth: 2

Filters
-------

A filter is two classes: a :class:`~QVideo.lib.videofilter.VideoFilter`, which
does the arithmetic, and a :class:`~QVideo.lib.qvideofilter.QVideoFilter`,
which is the box with its controls.  They are separate so that the first is
plain Python: you can use it in a script, ``output = my_filter(frame)``, with
no window.

A first filter
~~~~~~~~~~~~~~

Most filters treat each frame by itself.  Such a filter overrides
:meth:`~QVideo.lib.videofilter.VideoFilter.process`, which receives a frame and
returns the filtered one.  This one inverts the image:

.. code-block:: python

   import numpy as np
   from QVideo.lib.videofilter import VideoFilter
   from QVideo.lib.qvideofilter import QVideoFilter
   from QVideo.lib.videotypes import Image


   class InvertFilter(VideoFilter):
       '''Invert all pixel values.'''

       def process(self, data: Image) -> Image:
           return 255 - data


   class QInvertFilter(QVideoFilter):
       '''Widget for :class:`InvertFilter`.'''

       filterClass = InvertFilter       # the filter that the widget makes

       def __init__(self, parent=None) -> None:
           super().__init__(parent, 'Invert')

``filterClass`` names the filter that the widget controls, and the second
argument of ``__init__`` is the title of its box.  That is all.  You can now
use the filter by itself, or put its widget into a rack::

    rack.add(QInvertFilter())

Adding a control
~~~~~~~~~~~~~~~~

Override ``_setupUi`` to add spin boxes, sliders or any other widget:

.. code-block:: python

   import numpy as np
   from qtpy import QtCore, QtWidgets
   from pyqtgraph import SpinBox
   from QVideo.lib.videofilter import VideoFilter
   from QVideo.lib.qvideofilter import QVideoFilter
   from QVideo.lib.videotypes import Image


   class BrightnessFilter(VideoFilter):
       '''Multiply every pixel by a gain factor.

       Parameters
       ----------
       gain : float
           Multiplicative gain.  Default: ``1.0``.
       '''

       def __init__(self, gain: float = 1.0) -> None:
           super().__init__()
           self.gain = gain

       def process(self, data: Image) -> Image:
           return np.clip(data * self.gain, 0, 255).astype(data.dtype)


   class QBrightnessFilter(QVideoFilter):
       '''Widget for :class:`BrightnessFilter` with a gain spinbox.'''

       filterClass = BrightnessFilter       # the filter that the widget makes

       def __init__(self, parent=None) -> None:
           super().__init__(parent, 'Brightness')

       def _setupUi(self) -> None:
           super()._setupUi()                     # creates self._layout
           self._layout.addWidget(QtWidgets.QLabel('gain'))
           self._spinbox = SpinBox(self, value=self.videoFilter.gain, step=0.1)
           self._spinbox.valueChanged.connect(self._setGain)
           self._layout.addWidget(self._spinbox)

       @QtCore.Slot(object)
       def _setGain(self, value: float) -> None:
           self.videoFilter.gain = value

- Call ``super()._setupUi()`` first.  It makes the box and its layout,
  ``self._layout``.
- ``self.videoFilter`` is the filter, an instance of ``filterClass``.
- The slot has the ``@Slot`` decorator, as every method that a signal calls
  must have in QVideo.

A filter that remembers
~~~~~~~~~~~~~~~~~~~~~~~

A filter whose result depends on earlier frames overrides two methods in place
of ``process``: :meth:`~QVideo.lib.videofilter.VideoFilter.add` takes a frame,
and :meth:`~QVideo.lib.videofilter.VideoFilter.get` returns the result.  This
one shows what has changed since the frame before:

.. code-block:: python

   import numpy as np
   from QVideo.lib.videofilter import VideoFilter
   from QVideo.lib.qvideofilter import QVideoFilter
   from QVideo.lib.videotypes import Image


   class DifferenceFilter(VideoFilter):
       '''Absolute difference from the previous frame.'''

       def __init__(self) -> None:
           super().__init__()
           self._prev: Image | None = None

       def add(self, image: Image) -> None:
           self._prev = self.data   # shift current → previous
           self.data = image        # store new frame

       def get(self) -> Image | None:
           if self.data is None or self._prev is None:
               return self.data     # not enough frames yet — return as-is
           diff = self.data.astype(np.int16) - self._prev.astype(np.int16)
           return np.abs(diff).astype(np.uint8)


   class QDifferenceFilter(QVideoFilter):
       '''Widget for :class:`DifferenceFilter`.'''

       filterClass = DifferenceFilter       # the filter that the widget makes

       def __init__(self, parent=None) -> None:
           super().__init__(parent, 'Frame Difference')

The difference is taken in ``int16``, because ``uint8`` arithmetic wraps
around at zero.

.. _extending-reference:

A filter that needs a reference
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Some corrections need a *reference* that the user captures: a dark frame
to subtract, a flat field to divide by.  They all work the same way: the
user clicks *Capture*, the filter averages a number of frames into the
reference, and every later frame is corrected with it.
:class:`~QVideo.lib.referencefilter.ReferenceFilter` does the capturing,
so a new calibration filter is two short methods, and
:class:`~QVideo.lib.qreferencefilter.QReferenceFilter` supplies the
widget.

.. code-block:: python

   import numpy as np
   from QVideo.lib import ReferenceFilter, QReferenceFilter


   class BiasFilter(ReferenceFilter):
       '''Subtract the average of a few frames from every frame.'''

       def _makeReference(self, mean):
           return mean          # the average of the captured frames

       def _correct(self, frame, reference):
           corrected = frame.astype(np.float32) - reference
           return np.clip(corrected, 0, 255).astype(np.uint8)


   class QBiasFilter(QReferenceFilter):
       display_name = 'Bias'    # the title, and the name in the picker
       filterClass = BiasFilter

``_makeReference`` receives the average of the captured frames, in floating
point, and returns the reference, or ``None`` if the average cannot serve as
one.  ``_correct`` receives a frame and the reference.  Until the first capture
is complete, and for a frame of another shape, frames pass through unchanged.

Using a filter
~~~~~~~~~~~~~~

Put filters into a :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline`, which
runs them on a thread of its own, and make that the source of the screen:

.. code-block:: python

   from QVideo.lib import QFilterPipeline

   pipeline = QFilterPipeline(source, [BrightnessFilter(2.), InvertFilter()])
   screen.source = pipeline

A filter that raises an exception is logged and removed from the pipeline, and
the others go on.  For filters that the user adds and adjusts, use a
:class:`~QVideo.lib.qfilterrack.QFilterRack` (:doc:`quickstart`, step 3).

To contribute a filter to QVideo, add its module to ``filters/``, its names to
``filters/__init__.py`` and its tests to ``tests/``.  It then appears in the
*Add filter…* dialog and in ``Filter()``.

.. _extending-deep:

Supporting frames of more than 8 bits
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

A camera of 10, 12 or 14 bits delivers its counts in ``uint16`` and says
what black and white are in the ``levels`` of the frame's
:class:`~QVideo.lib.videotypes.FrameInfo`.  A filter is written for 8 bit
frames, so the pipeline scales such a frame to ``uint8`` between its levels
before it reaches a filter, and the frames after that have no levels.

A filter that keeps the scale of the pixels, so that its output has the
levels of its input, says so with a class attribute and then receives the
counts:

.. code-block:: python

   class CropFilter(VideoFilter):
       deep = True      # a crop does not change the pixels

A filter that is ``deep`` must work for ``uint8`` and ``uint16`` frames
alike and keep the scale.  The pipeline sets its ``levels`` before every
call (``None`` for ``uint8``), and ``self.bounds(frame)`` returns the black
and white values of a frame, so that an inversion is
``black + white - pixel`` and a threshold is a fraction of the range, not
128.  A filter whose ``deep`` depends on its settings may define it as a
property (``SmoothingFilter`` is ``deep`` except for its median method, which
OpenCV does not run on ``uint16`` frames with a large kernel).

.. code-block:: python

   class ClipFilter(VideoFilter):
       deep = True

       def process(self, frame):
           black, white = self.bounds(frame)
           return np.clip(frame, black + 10, white - 10)

Do this only for a filter that you have tried on a ``uint16`` frame.  A lookup
table of 256 entries, a threshold of 128 and an inversion that subtracts from
255 are all wrong for counts.

If you apply filters yourself, outside a pipeline, pass each frame through
:func:`~QVideo.lib.videofilter.prepare` first: it gives a filter the frame that
the filter can use.

.. _extending-export:

Supporting export
~~~~~~~~~~~~~~~~~

The *Export…* button of a rack writes its filters to a Python file that does
not need QVideo.  A filter takes part if it has a method
:meth:`~QVideo.lib.videofilter.VideoFilter.to_code`, which returns the code
that does what the filter does.

``to_code`` returns a :class:`~QVideo.lib.videofilter.FilterCode` instance
with three fields:

``imports``
  The complete import lines required by the generated code, e.g.
  ``{'import cv2', 'import numpy as np'}`` (any collection; ``()`` for
  none).  Import only what the lines use.

``lines``
  A :class:`list` of source lines (no leading indentation).  The variable
  ``image`` holds the current frame on entry and must hold the result on exit.
  Temporary variables should use a leading underscore to avoid collisions
  with the surrounding function scope.  A filter that works on a gray
  image starts with :data:`~QVideo.lib.videofilter.GRAY_LINES`.

``comment``
  An optional one-line description included as a ``# comment`` above the
  generated block.

The brightness filter from above, with the present value of its parameter
written into the code:

.. code-block:: python

   import numpy as np
   from QVideo.lib.videofilter import FilterCode, VideoFilter
   from QVideo.lib.videotypes import Image


   class BrightnessFilter(VideoFilter):
       '''Multiply every pixel by a gain factor.'''

       def __init__(self, gain: float = 1.0) -> None:
           super().__init__()
           self.gain = gain

       def process(self, data: Image) -> Image:
           return np.clip(data * self.gain, 0, 255).astype(data.dtype)

       def to_code(self) -> FilterCode:
           return FilterCode(
               imports={'import numpy as np'},
               lines=[f'image = np.clip(image * {self.gain}, 0, 255)',
                      'image = image.astype(np.uint8)'],
               comment=f'brightness gain={self.gain}',
           )

A filter that remembers earlier frames cannot be written as a function of one
frame.  Leave ``to_code`` out, and the exported file names the filter in a
comment.

.. _extending-overlays:

Overlays
--------

An overlay has three parts:

* a **worker**, which analyzes a frame on a thread of its own;
* a **graphics item**, which draws the result on the screen, in the
  coordinates of the frame: x to the right and y down from the top left
  corner, in pixels;
* a **widget**, a :class:`~QVideo.lib.qoverlaywidget.QOverlayWidget`, which
  connects the two and holds the controls.

A first overlay
~~~~~~~~~~~~~~~

This one marks the brightest pixel of each frame with a cross:

.. code-block:: python

   import numpy as np
   from qtpy import QtCore
   import pyqtgraph as pg
   from QVideo.lib import QOverlayWidget
   from QVideo.lib.imageops import grayscale
   from QVideo.lib.videotypes import Image


   class _BrightSpotWorker(QtCore.QObject):

       newData = QtCore.Signal(object)   # emits (x, y) tuple or None

       @QtCore.Slot(np.ndarray)
       def process(self, image: Image) -> None:
           gray = grayscale(image)
           row, col = np.unravel_index(np.argmax(gray), gray.shape)
           self.newData.emit((col, row))   # (x, y) in pixel coords


   class _BrightSpotOverlay(pg.ScatterPlotItem):

       def __init__(self) -> None:
           super().__init__(pen=pg.mkPen('r'), brush=pg.mkBrush(None),
                            symbol='+', size=20, pxMode=True)

       @QtCore.Slot(object)
       def setFeatures(self, pos) -> None:
           if pos is None:
               self.setData([], [])
           else:
               self.setData(x=[pos[0]], y=[pos[1]])


   class QBrightSpotWidget(QOverlayWidget):
       '''Overlay that marks the brightest pixel in each frame.'''

       def __init__(self, parent=None) -> None:
           super().__init__('Bright Spot', _BrightSpotOverlay(),
                            _BrightSpotWorker(), parent)

The base class does the rest:

- It calls the slot ``process`` of the worker with a frame, and the method
  ``setFeatures`` of the graphics item with what the worker emits in
  ``newData``.
- It gives the worker a frame only if the overlay is switched on and the last
  frame is finished, so frames never pile up behind a slow analysis.
- If ``process`` raises, it logs the failure, clears the drawing and goes on
  with the next frame.  A worker needs no ``try`` of its own.
- It stops the thread when the application quits or the widget is closed
  (:ref:`shutting-down`).

For controls, override ``_setupUi``, call ``super()._setupUi()`` first, and add
rows to the form layout ``self._layout``.
:class:`~QVideo.overlays.trackpy.QTrackpyWidget` is an example.

Using an overlay
~~~~~~~~~~~~~~~~

Give the widget a source to analyze, and the screen the graphics item to draw:

.. code-block:: python

   widget = QBrightSpotWidget()
   widget.source = source
   screen.addOverlay(widget.overlay)
   layout.addWidget(widget)

If the screen shows filtered frames, choose which frames the overlay should
analyze: give it the camera or the pipeline.

Recording the overlays
~~~~~~~~~~~~~~~~~~~~~~

A recorder that is connected to the camera does not see the overlays, because
the screen draws them.  Set ``screen.composite``, and the frames that the
screen emits are what it shows, markers included, as ``(H, W, 3)`` RGB arrays.
Then record the screen:

.. code-block:: python

   from QVideo.dvr import QRecorder

   screen.composite = True
   recorder = QRecorder(screen)
   recorder.start('annotated.mkv', nframes=300)

Set ``screen.composite = False`` to get the frames without the markers.
