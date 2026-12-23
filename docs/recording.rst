Recording and playback
======================

A recorder writes the frames of a source to a file, and the extension of the
file name chooses the format.

In a window
-----------

:class:`~QVideo.dvr.qdvrwidget.QDVRWidget` is the panel with the buttons that
``python -m QVideo`` shows.  Give it a source, as you give one to a screen:

.. code-block:: python

   from QVideo.dvr import QDVRWidget

   dvr = QDVRWidget()
   dvr.source = source

Checking the exposure
---------------------

A pixel that is too bright for the camera to measure is saturated: it is
recorded as white, whatever its brightness was.  Check *Show saturated pixels*
in the window to mark such pixels in red and see how much of the frame they
are, then lower the exposure or the gain until few are left.  The marks are
not recorded, except by a program that records what the screen shows.

In your own program, set ``screen.showSaturated = True``.  In a script,
measure a frame:

.. code-block:: python

   from QVideo.lib.imageops import saturation

   print(f'{saturation(frame):.1%} of the pixels are saturated')

A camera of 10, 12 or 14 bits needs its white level as well:
``saturation(frame, levels=(0, 4095))`` for ``Mono12``.

Check a color camera in a Bayer or RGB format.  Its ``Mono`` formats mix the
colors, so a pixel that is saturated in only one of them looks fine.

In a script
-----------

:class:`~QVideo.dvr.qrecorder.QRecorder` does the recording for the panel,
and works without it.  It is a Qt object, so it needs an application and its
event loop, though no window:

.. code-block:: python

   from qtpy.QtCore import QCoreApplication
   from QVideo.cameras.Noise import QNoiseCamera
   from QVideo.dvr import QRecorder
   from QVideo.lib import QVideoSource

   app = QCoreApplication([])
   source = QVideoSource(QNoiseCamera())
   recorder = QRecorder(source)
   recorder.recording.connect(lambda on: on or app.quit())
   source.start()
   recorder.start('noise.avi', nframes=300)
   app.exec()                      # until the recording ends
   source.stop()

An existing file is an error, unless you pass ``overwrite=True``.  In a
notebook, ``camera.record('noise.avi', n=300)`` does all of this
(:doc:`jupyter`).

Reading a recording
-------------------

To analyze a recording, open it and use it like a list of arrays:

.. code-block:: python

   from QVideo.dvr import formats

   with formats.openVideo('noise.avi') as video:
       print(len(video), video[0].shape)
       mean = [frame.mean() for frame in video]
       middle = video[100:200]

There is no thread and no clock, so this is as fast as the file can be read.
To watch a recording, use :class:`~QVideo.dvr.qplayer.QPlayer`, which emits
the frames at the rate of the file and can be the source of a screen.

Which format
------------

.. list-table::
   :header-rows: 1
   :widths: 16 16 14 54

   * - Extension
     - Loss
     - 16 bit
     - Use it for
   * - ``.h5``
     - none
     - yes
     - Measurements.  Each frame has the time at which it was captured, and
       the file survives a crash.  Needs ``QVideo[dvr]``.
   * - ``.avi``, ``.mkv``
     - none
     - gray, with PyAV
     - Lossless video that other programs can open.
   * - ``.mp4``
     - small
     - no
     - Video to show.

Video files are written with PyAV if it is installed (``QVideo[av]``) and
with OpenCV if not.  PyAV is several times faster for lossless video; for 16
bit frames at a high rate, use ``.avi`` or ``.h5`` (:doc:`performance`).  On
macOS, a program that loads both prints a warning that each contains FFmpeg.
QVideo does not use the part that clashes.

What can be recorded
--------------------

A recorder takes the frames of anything that has a ``newFrame`` signal and an
``fps``.  So the source that you give it decides what the file contains:

.. list-table::
   :header-rows: 1
   :widths: 45 55

   * - Source
     - What is recorded
   * - :class:`~QVideo.lib.qvideosource.QVideoSource`
     - Every frame of the camera.
   * - :class:`~QVideo.lib.qfilterpipeline.QFilterPipeline`
     - The filtered frames.
   * - :class:`~QVideo.screens.qvideoscreen.QVideoScreen`
     - The frames that are displayed; with ``screen.composite = True``, the
       overlays drawn on them as well.

The last few seconds
~~~~~~~~~~~~~~~~~~~~

:class:`~QVideo.dvr.qcirculardvrwidget.QCircularDVRWidget` always holds the
last few seconds of video in memory and writes them to a file when you click
**Save**, so an event that has just happened can still be saved.
:class:`~QVideo.demos.circulardemo.CircularDemo` is the recipe.

If the disk is too slow, or full
--------------------------------

A recorder never drops a frame.  Frames that the writer has not reached yet
wait in memory.  If the writer falls more than ``lagLimit`` seconds behind the
camera (one by default), or the waiting frames would fill ``maxMemory``, the
recorder stops, keeps what it has, and says why in the signal ``stopped``.
Before that, ``backlog`` reports how far behind it is, so that a program can
warn.

To avoid it, use a faster format or disk, or lower the size or the rate of
the frames.  To record through it, set ``stopWhenBehind=False`` or raise
``lagLimit``.

A recording also stops, and says why, when less than 256 MB is left on the
disk, so that there is room to finish the file.

What an HDF5 file remembers
---------------------------

An HDF5 file also stores how it was made: the settings of the camera (with
read-only values such as a temperature) and of the filters when the recording
started, the date, and the version of QVideo.
Add what QVideo cannot know:

.. code-block:: python

   recorder.start('run.h5', nframes=300, metadata={'sample': 'silica'})

The reader gives all of it back as a dictionary:

.. code-block:: python

   with formats.openVideo('run.h5') as video:
       print(video.metadata['sample'])
       print(video.metadata['camera']['settings'])
       print(video.metadata['filters'])
       print(video.notes)              # [] if all went well

If a filter fails, the recording goes on without it.  ``notes`` then has the
number of the first frame that lacks the filter, and the reason.

``notes`` also has a setting of the camera that you change during the
recording, such as ``(120, 'ExposureTime changed from 5000.0 to 8000.0')``.
The number is approximate, because a camera may take a frame or two to follow.
A slider that you drag gives one note, for the frame at which you began.  What
the camera changes by itself (an automatic exposure) is not noted, and neither
is a filter that you change.

Are any frames missing?
~~~~~~~~~~~~~~~~~~~~~~~

The reader has three arrays with a value for each frame: ``timestamps``, the
time at which it reached the computer; ``index``, its number in the source;
and ``hardware_timestamps``, the camera's own time, or ``nan`` if the camera
gives none:

.. code-block:: python

   import numpy as np

   with formats.openVideo('run.h5') as video:
       gaps = np.flatnonzero(np.diff(video.index) > 1)
       intervals = np.diff(video.hardware_timestamps)

``gaps`` lists the frames after which some are missing because a filter was too
slow for them.  A frame that never reached the computer has no number, but
leaves an interval that is longer than the others.

Video files (``.avi``, ``.mkv``, ``.mp4``) store none of this.

Inside an HDF5 file
-------------------

Other programs can read a recording, even while it is written.  The frames
are compressed with Zstandard, because it is fast enough for a camera, so a
program needs that filter; in Python, importing ``hdf5plugin`` supplies it:

.. code-block:: python

   import h5py
   import hdf5plugin                   # to decompress the frames

   with h5py.File('run.h5', 'r', swmr=True) as f:
       frames = f['frames']            # (N, height, width) or (N, h, w, 3)
       seconds = f['timestamp'][()]    # capture time of each frame [s]
       image = frames[100]

========================  ==================================================
Dataset                   What it holds, for each frame
========================  ==================================================
``frames``                the image
``timestamp``             when it was captured [s]
``index``                 the number that the source gave it; a gap means
                          that frames were dropped before the recorder
``hardware_timestamp``    the camera's own time, or ``nan``
========================  ==================================================

One more dataset, ``notes``, has a row (``frame``, ``text``) for each filter
that failed and each setting that changed.  The attributes are ``format_version``, ``metadata`` (JSON),
``Timestamp`` (the UNIX time of the first frame), ``fps`` and, for a camera of more than 8 bits, ``levels`` (the
values of black and white).  The file is flushed about once a second, so a
program that stops without closing it loses about the last second.

Sharing an HDF5 file
--------------------

HDF5 reads ``gzip`` without a plugin.  It is too slow to record with, so
record as usual, and make a copy for someone who does not have
``hdf5plugin``.  A program with an HDF5 library older than yours may not open
either file: HDF5 1.14 does not read what HDF5 2.0 wrote.

.. code-block:: python

   import h5py
   import hdf5plugin                   # to decompress the original

   with h5py.File('run.h5', 'r') as run, h5py.File('shared.h5', 'w') as copy:
       copy.attrs.update(run.attrs)
       for name in run:
           if name != 'frames':
               run.copy(name, copy)
       frames = run['frames']
       shared = copy.create_dataset(
           'frames', frames.shape, frames.dtype, chunks=frames.chunks,
           compression='gzip', compression_opts=1, shuffle=True)
       for n, frame in enumerate(frames):
           shared[n] = frame

The copy loses nothing, and :func:`~QVideo.dvr.formats.openVideo` opens it
too.
