A camera in a process of its own
================================

Some cameras do not fit into the program that uses them.  Their library may
stop every other thread while it waits for a frame, so that the window
stutters (:ref:`interpreter-lock`), or it may need an older version of Python
or of another package than the program does.
:class:`~QVideo.lib.remote.camera.QRemoteCamera` runs such a camera in a second
process on the same computer.  To the rest of the program it looks like any
other camera.  It works on macOS and Linux.

When to use it
--------------

The backends of QVideo do not need it, except the Flir backend with ``genicam``
1.6.0 or older::

    QRemoteCamera('flir')

If the library of a camera needs another Python, make a virtual environment for
it.  Install QVideo with a Qt binding (``QVideo[pyqt6]``) and the library there,
and name its interpreter::

    QRemoteCamera('mycamera:MyCamera', python='/path/to/venv/bin/python')

QVideo needs Python 3.11 or later there too, and both environments should have
the same version of QVideo.

The second process inherits ``PYTHONPATH``, and what is on that path is found
before what the environment has installed.  Unset it if the two must be
separate.

The simulated camera makes an example that needs no hardware:

.. code-block:: python

   from QVideo.lib.remote import QRemoteCamera

   with QRemoteCamera('noise') as camera:
       ok, frame = camera.saferead()
       print(ok, camera.name, frame.shape, frame.dtype)

It prints ``True QNoiseCamera (480, 640) uint8``.  The names are the keys of
:data:`~QVideo.cameras.chooser.BACKENDS`.  A camera class that is not there is
named ``'module:Class'``.

What it costs
-------------

* **Frames can be lost.**  The program gets the newest frame.  If it is slower
  than the camera, it does not see the frames in between.  Before you trust a
  recording that needs every frame, try it and look at the ``index`` of the
  frames.
* **It takes longer to open.**  The second process has to load QVideo and the
  library of the camera, which took 3.7 s for OpenCV on one machine.
* **A setting takes up to one frame time**, because the camera answers between
  frames.
* **Only properties and methods that the camera registers are available.**
  Anything else that the class of the camera has stays in the other process.
* **It does not work on Windows**, where these cameras open in the program.

If the library of the camera crashes, only the second process ends.  The
camera is reported as lost, and the program goes on.

If the camera does not open
---------------------------

:exc:`~QVideo.lib.errors.CameraError` begins with ``Cannot open the KEY
camera`` and goes on with the reason:

* **The message of the camera**, such as that no camera was found or that the
  producer is missing.  For an unexpected error, the traceback is printed in
  the terminal.
* ``it did not answer``: nothing happened for 30 s.  The library may be
  waiting for a camera or a driver.
* ``the worker died``: the process ended at once, for example because its
  Python does not have QVideo or the library of the camera.

To see the error itself, open the camera in the program:
``QFlirCamera()``.

:mod:`QVideo.lib.remote.protocol` describes how the two processes talk.  Read
it before you write a backend that needs this.
