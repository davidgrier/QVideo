DVR
===

Recording and playback are done by two objects without a window,
:class:`~QVideo.dvr.qrecorder.QRecorder` and
:class:`~QVideo.dvr.qplayer.QPlayer`, which choose the file reader or writer
from the extension of the file name with the tables in
:mod:`~QVideo.dvr.formats`.  :class:`~QVideo.dvr.qdvrwidget.QDVRWidget` is
their control panel.  Scripts and notebooks use the recorder and the player
directly, or open a file with :func:`~QVideo.dvr.formats.openVideo` to get
its frames as arrays.

Formats
-------

The extension of a file name chooses the format.

``.h5``
    HDF5, written by :class:`~QVideo.dvr.qhdf5writer.QHDF5Writer` and read
    by :class:`~QVideo.dvr.qhdf5reader.QHDF5Reader`; it needs ``h5py``
    (``pip install QVideo[dvr]``).  The file is lossless, holds the frames
    and, for each frame, the time at which it was captured, its index and
    the camera's own timestamp, and carries the settings of the camera as
    metadata.  It can be read while it is written and survives a crash.
    The ``hdf5plugin`` package, installed with the same extra, adds the
    ``zstd``, ``lz4`` and ``blosc2`` compression filters; without it the
    writer uses what ``h5py`` has.
``.avi``, ``.mkv``
    Lossless video.  With PyAV installed (``pip install QVideo[av]``) the
    codec is FFV1, which returns every pixel of 8-bit gray, 16-bit gray and
    8-bit color frames.  Without PyAV, OpenCV writes the file with the first
    lossless codec that it accepts (FFV1, or HuffYUV for color frames).
``.mp4``
    H.264 video, with a small loss, for files that are meant to be shown.
    It cannot hold 16-bit frames.

PyAV is used when it is installed, and OpenCV otherwise.  The tables in
:mod:`~QVideo.dvr.formats` can be changed to use another class for an
extension.

What a source must provide
--------------------------

A recorder does not need a camera.  It takes anything that has a
``newFrame`` signal, which carries the frame and its
:class:`~QVideo.lib.videotypes.FrameInfo`, and an ``fps`` attribute, the
frame rate in frames per second.  A
:class:`~QVideo.lib.qvideosource.QVideoSource` does, as do
:class:`~QVideo.lib.qfilterpipeline.QFilterPipeline` and
:class:`~QVideo.screens.qvideoscreen.QVideoScreen`, which is how a recording
can hold the filtered frames or the composite scene.

A script records 300 frames of a camera like this.  A recorder is a Qt
object, so it needs an application and its event loop, though no window:

.. code-block:: python

    from qtpy.QtCore import QCoreApplication
    from QVideo.cameras.Noise import QNoiseCamera
    from QVideo.lib import QVideoSource
    from QVideo.dvr import QRecorder

    app = QCoreApplication([])
    source = QVideoSource(QNoiseCamera())
    recorder = QRecorder(source)
    recorder.recording.connect(lambda on: on or app.quit())
    source.start()
    recorder.start('noise.h5', nframes=300)
    app.exec()                      # until the recording ends
    source.stop()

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

HDF5 files
----------

A recording to HDF5 is one dataset of frames and one array of metadata for
each frame, written in the single-writer, multiple-reader mode of HDF5 and
flushed about once a second.  If the program stops without closing the
file, the frames up to the last flush are in it, and another program can
read the file while it is written.  Any HDF5 tool reads it; with ``h5py``::

   import h5py

   with h5py.File('run.h5', 'r', swmr=True) as f:
       frames = f['frames']            # (N, height, width) or (N, h, w, 3)
       seconds = f['timestamp'][()]    # capture time of each frame [s]
       image = frames[100]

The file also holds ``index``, the number that the source gave each frame,
and ``hardware_timestamp``, the camera's own time for each frame, which is
``nan`` if the camera has none.  The attributes are ``format_version``,
``Timestamp`` (the UNIX time of the first frame) and ``fps``, and
``levels`` if the camera has more than 8 bits (the values of black and white,
which the reader hands on to the display).
:class:`~QVideo.dvr.qhdf5reader.QHDF5Reader` also reads the files of
version 1, which had a dataset for each frame in a group named ``images``.

QHDF5Writer
-----------

.. automodule:: QVideo.dvr.qhdf5writer
   :members:

QHDF5Reader
-----------

.. automodule:: QVideo.dvr.qhdf5reader
   :members:
