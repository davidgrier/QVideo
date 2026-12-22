DVR
===

Recording and playback; :doc:`../recording` is the guide.
:class:`~QVideo.dvr.qrecorder.QRecorder` and
:class:`~QVideo.dvr.qplayer.QPlayer` do the work, without a window, and
:class:`~QVideo.dvr.qdvrwidget.QDVRWidget` is their control panel.
:mod:`~QVideo.dvr.formats` maps the extension of a file name to the classes
that write and read it; change its tables to use a class of your own.

QDVRWidget
----------

.. automodule:: QVideo.dvr.qdvrwidget
   :members:

QRecorder
---------

.. automodule:: QVideo.dvr.qrecorder
   :members:

QPlayer
-------

.. automodule:: QVideo.dvr.qplayer
   :members:

formats
-------

.. automodule:: QVideo.dvr.formats
   :members:
   :undoc-members:

QSourceSelector
---------------

.. automodule:: QVideo.dvr.qsourceselector
   :members:

QBacklogMonitor
---------------

:class:`~QVideo.dvr.qbacklogmonitor.QBacklogMonitor` measures how far the
writer of a recording has fallen behind the camera, and reports it in the
signals ``backlog`` and ``behind``.  :class:`~QVideo.dvr.qrecorder.QRecorder`
uses one, and forwards the signals; deciding what to do about a recording
that falls behind is for the application, and the recorder stops by
default.

.. automodule:: QVideo.dvr.qbacklogmonitor
   :members:

QCircularDVRWidget
------------------

:class:`~QVideo.dvr.qcirculardvrwidget.QCircularDVRWidget` keeps the most
recent seconds of video in memory and writes them to a file when you click
**Save**.  There is no record cycle: the buffer is always filling, so an
event that has just happened can still be saved.  The widget listens to the
camera, not to the screen, so it holds every frame at the camera's full
rate.  The file is written on a thread of its own, so saving does not hold
up the interface.  :class:`~QVideo.demos.circulardemo.CircularDemo` is the
recipe.

.. automodule:: QVideo.dvr.qcirculardvrwidget
   :members:

QCircularBuffer
---------------

:class:`~QVideo.dvr.qcircularbuffer.QCircularBuffer` is the ring buffer
behind it.  It stores each frame with its capture information and discards
the oldest frame when it is full.  It does not write files: the widget does
that, with the writers of :mod:`~QVideo.dvr.formats`.

.. automodule:: QVideo.dvr.qcircularbuffer
   :members:

QOpenCVWriter
-------------

.. automodule:: QVideo.dvr.qopencvwriter
   :members:

QOpenCVReader
-------------

.. automodule:: QVideo.dvr.qopencvreader
   :members:

QPyAVWriter
-----------

.. automodule:: QVideo.dvr.qpyavwriter
   :members:

QPyAVReader
-----------

.. automodule:: QVideo.dvr.qpyavreader
   :members:

QHDF5Writer
-----------

.. automodule:: QVideo.dvr.qhdf5writer
   :members:

QHDF5Reader
-----------

Also reads the files of version 1, which had a dataset for each frame in a
group named ``images``.

.. automodule:: QVideo.dvr.qhdf5reader
   :members:
