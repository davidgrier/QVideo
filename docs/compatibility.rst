Choosing a camera
=================

QVideo reaches cameras through *backends*.  Every backend gives the rest of
QVideo the same interface, so the choice depends only on the camera that you
have.

Which backend to use
--------------------

.. list-table::
   :header-rows: 1
   :widths: 30 10 60

   * - Camera
     - Flag
     - What to install
   * - Any GenICam camera (USB3 Vision or GigE Vision)
     - ``-g``
     - ``QVideo[genicam]``
   * - USB webcam
     - ``-c``
     - Nothing more
   * - Raspberry Pi camera module
     - ``-p``
     - ``QVideo[picamera]``; on Raspberry Pi OS ``picamera2`` is already
       there
   * - FLIR, through the driver of its vendor
     - ``-f``
     - ``QVideo[harvesters]`` and the Spinnaker SDK
   * - None: a simulated camera
     - none
     - Nothing

Try a camera with ``python -m QVideo`` and its flag.  If several webcams are
connected, a window asks which one to open.  To answer in advance, add its
index or a part of its name.  Other cameras are chosen by index::

    python -m QVideo -c C920      # the webcam with C920 in its name
    python -m QVideo -g 1         # the second GenICam camera

:doc:`api/cameras` describes each backend.

GenICam cameras
---------------

GenICam is the standard that most scientific and industrial cameras follow,
over USB (USB3 Vision) or Ethernet (GigE Vision).  **QVideo means to support
every camera that follows it, whatever its vendor, with** ``-g``.  This
backend, :class:`~QVideo.cameras.Viva.QVivaCamera`, speaks to the camera
itself, reads from it what can be adjusted, and needs no SDK.  Its package has
wheels for macOS on Apple silicon, Linux on x86-64 and 64-bit Windows.

We have only a few cameras to test with (`What has been tested`_).  If yours
follows the standard and does not work with ``-g``, that is a bug: please `open
an issue <https://github.com/davidgrier/QVideo/issues>`_ with its model.  A
camera with special requirements can have a backend of its own, if somebody who
has the camera can test it.  :doc:`backends` explains how to write one.

**Every feature of the camera.**  The panel of controls is a short list.  To
reach the rest, such as the triggers and the digital lines, add ``--features``:

.. code-block:: bash

    python -m QVideo -g --features

The panel is then a :class:`~QVideo.cameras.Viva.QVivaFeatureTree`, which has
the features in the categories of the camera.  *Show* selects how much to show,
from *Beginner* to *Guru*, and *Search* finds a feature by a part of its name.
Rest the pointer on a name to read what the camera says about it.  Commands are
not in the panel; run one from a script, as in
``camera.execute('TriggerSoftware')``.

**Through the driver of a vendor.**  Some cameras need it: those with another
connection, such as Camera Link or CoaXPress, and those on a computer for which
``-g`` has no wheel.  The driver comes with a GenTL *producer*, a file with the
extension ``.cti``.  FLIR has a backend (``-f``).  For another vendor, name the
producer in a subclass::

    from QVideo.cameras.Genicam import QGenicamCamera, QGenicamTree

    class MyCamera(QGenicamCamera):
        producer = '/path/to/producer.cti'

    tree = QGenicamTree(camera=MyCamera())

If a producer is not found, this says what is missing::

    python -m QVideo.cameras.gentl Spinnaker_GenTL.cti

``QVideo[harvesters]`` cannot be installed at the moment.  It needs a version
of the ``genicam`` package later than 1.6.0, which delays the rest of the
program (:ref:`interpreter-lock`), and PyPI does not have one yet.

What has been tested
--------------------

*Tested* means that the backend ran a physical camera correctly.  The unit
tests use simulated devices, so they do not count here.

.. list-table::
   :header-rows: 1
   :widths: 34 16 16 18 16

   * - Backend
     - macOS
     - Ubuntu
     - Raspberry Pi OS
     - Windows
   * - OpenCV (``-c``)
     - 14 to 26
     - 24.04
     - tested
     - not tested
   * - Viva (``-g``)
     - 26
     - 24.04
     -
     - not tested
   * - Flir (``-f``)
     - 14 to 26
     - 24.04
     -
     - not tested
   * - Raspberry Pi (``-p``)
     -
     -
     - tested (Pi 5)
     -

Viva was tested with FLIR Blackfly S cameras on USB 3.  On macOS 26.7.1, the
OpenCV backend was tested with OpenCV 5.0.0 and the Flir backend with
Spinnaker 4.4.0.

The live window of a script (:doc:`scripts`) was tested in VS Code on macOS:
run as a file, in the debugger, in the terminal's interpreter, and cell by cell
in the interactive window, where the video plays in the cell.  Spyder and
PyCharm are not tested.

The maintainer has no Windows system.  A report from Windows, or from a
backend that is not tested, is welcome: please `open an issue
<https://github.com/davidgrier/QVideo/issues>`_ with the versions of the
platform and the SDK.

QVideo is tested with Python 3.11 through 3.14.  The packages that it depends
on may take some time to support a new version of Python.

If a USB 3 camera is slow or freezes
------------------------------------

Look at the cable first.  A USB 3 camera on a cable or a port that is only
USB 2 still answers every command, but its video is slow or never starts.
QVideo logs a warning if a GenICam camera reports a slow connection.  Use a
USB 3 cable and a USB 3 port, without a hub, and check the speed of the
connection.  On macOS, ``system_profiler SPUSBHostDataType`` shows 5 Gb/s for
USB 3 and 480 Mb/s for USB 2.

If a color FLIR camera is slower than it should be
--------------------------------------------------

Formats such as ``Mono8`` and ``RGB8Packed`` turn on the image processor of a
color Blackfly S, which can lower its highest frame rate (from 170 to 90 frames
per second on a BFS-U3-13Y3C), and it stays on when you return to a Bayer
format.  Turn it off with ``camera.IspEnable = False``.

If a pixel format gives no picture with ``-f``
----------------------------------------------

Use ``-g``, which gives images in 20 of the 21 pixel formats of a color
Blackfly S, all but ``YCbCr411_8``.  The Flir backend gets its frames from
Harvesters, and gives none for ``YUV444Packed``, ``YCbCr8``, ``YUV411Packed``,
``YCbCr411_8``, ``Mono10Packed`` and ``BayerRG10Packed``.  With ``-f``, choose
``RGB8Packed`` or a Bayer format for color, and ``Mono10p`` or ``BayerRG10p``
for 10 bits.

.. _interpreter-lock:

If the window lags while a camera streams
-----------------------------------------

Python runs one thread at a time, and a camera library should let the others
run while it waits for a frame.  The Viva, OpenCV and Raspberry Pi backends do.
The ``genicam`` package, which the Flir backend uses, did not do that up to
version 1.6.0, so the whole program waited with it
(`genicam/harvesters #508
<https://github.com/genicam/harvesters/issues/508>`_).

If you have a FLIR camera and the window lags, use ``-g``.  A later ``genicam``
fixes this for the Flir backend.  A camera whose library has the same fault can
run in a process of its own (:doc:`remote`).
