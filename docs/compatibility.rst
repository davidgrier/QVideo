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
   * - USB webcam
     - ``-c``
     - Nothing more.  ``QVideo[opencv]`` adds the names of the cameras.
   * - GenICam camera (USB3 Vision or GigE Vision), of any vendor
     - ``-g``
     - ``QVideo[genicam]``
   * - Raspberry Pi camera module
     - ``-p``
     - ``QVideo[picamera]``; on Raspberry Pi OS ``picamera2`` is already
       there
   * - FLIR, through its own driver
     - ``-f``
     - ``QVideo[harvesters]`` and the Spinnaker SDK
   * - Basler, through its own driver
     - ``-b``
     - ``QVideo[harvesters]`` and the pylon SDK
   * - IDS Imaging, through its own driver
     - ``-i``
     - ``QVideo[harvesters]`` and the IDS peak SDK
   * - Allied Vision, through its own driver
     - ``-v``
     - ``QVideo[harvesters]`` and the VimbaX SDK
   * - Any GenICam camera but FLIR, through mvGenTLProducer
     - ``-m``
     - ``QVideo[harvesters]`` and mvGenTLProducer from MATRIX VISION
   * - None: a simulated camera
     - none
     - Nothing

Try a camera with ``python -m QVideo`` and its flag.  If several webcams are
connected, a window asks which one to open.  To answer in advance, add its
index or a part of its name.  Other cameras are chosen by index::

    python -m QVideo -c C920      # the webcam with C920 in its name
    python -m QVideo -g 1         # the second GenICam camera

**For a GenICam camera, start with** ``-g``.  This backend,
:class:`~QVideo.cameras.Viva.QVivaCamera`, speaks to the camera itself and
needs no SDK.  Its package has wheels for macOS on Apple silicon, Linux on
x86-64 and 64-bit Windows.

The backends that go through a vendor's driver need a GenTL *producer*, a file
with the extension ``.cti`` that comes with the SDK.  Use one where ``-g`` has
no wheel, or for a camera or a connection that it does not support.  If the
producer is not found, this says what is missing::

    python -m QVideo.cameras.gentl Spinnaker_GenTL.cti

``QVideo[harvesters]`` cannot be installed at the moment.  It needs a version
of the ``genicam`` package later than 1.6.0, which delays the rest of the
program (:ref:`interpreter-lock`), and PyPI does not have one yet.

:doc:`api/cameras` describes each backend.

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
   * - Basler, IDS, MV, VimbaX
     - not tested
     - not tested
     -
     - not tested

Viva was tested with FLIR Blackfly S cameras on USB 3.  On macOS 26.7.1, the
OpenCV backend was tested with OpenCV 5.0.0 and the Flir backend with
Spinnaker 4.4.0.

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

.. _interpreter-lock:

If the window lags while a camera streams
-----------------------------------------

Python runs one thread at a time, and a camera library should let the others
run while it waits for a frame.  The Viva, OpenCV and Raspberry Pi backends do.
The ``genicam`` package, which the backends of the vendors' drivers use, did
not do that up to version 1.6.0, so the whole program waited with it
(`genicam/harvesters #508
<https://github.com/genicam/harvesters/issues/508>`_).

If you have a FLIR camera and the window lags, use ``-g``.  A later ``genicam``
fixes this for the Flir backend; the others have not been tried with it, so
QVideo runs the Basler, IDS, MV and VimbaX cameras in a separate process, on
macOS and Linux (:doc:`remote`).  On Windows they run in the program and may
make it lag.
