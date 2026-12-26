Trying out an idea
==================

You have a camera, perhaps the one in your laptop, and an idea for something
to do with its pictures.  This page is the shortest way from one to the other.
The code is the same in a script, in an IDE and in a notebook.

.. code-block:: bash

   pip install "QVideo[pyqt6]"

Your function on live video
---------------------------

Write a function that takes a frame and returns a frame, and give it to the
camera:

.. code-block:: python

   from QVideo import Camera
   import cv2

   def edges(frame):
       return cv2.Canny(frame, 50, 150)

   camera = Camera()
   camera.filters = [edges]
   camera.live_view()

   frame = camera.read()

``Camera()`` opens the first camera that it finds, or a simulated one if there
is none.  ``live_view()`` shows what your function makes of the video, beside
the controls of the camera.  Close the window, and the program goes on to the
next line, with the camera as you left it.  In a notebook the video plays in
the cell instead (:doc:`jupyter`).

What a frame is
---------------

A frame is a NumPy array.  A gray one has the shape ``(height, width)``, and a
color one ``(height, width, 3)``, in the order **red, green, blue**.  OpenCV's
own functions often expect blue first, so convert with
``cv2.COLOR_RGB2GRAY``, not ``cv2.COLOR_BGR2GRAY``.

Your function may return any image: gray or color, of another size, a mask of
``True`` and ``False``, or numbers with a fraction, which are shown from 0
(black) to 255 (white).

To mark something in the picture, draw on a copy of the frame:

.. code-block:: python

   from QVideo import Camera
   import cv2

   def brightest(frame):
       gray = frame if frame.ndim == 2 else cv2.cvtColor(
           frame, cv2.COLOR_RGB2GRAY)
       smooth = cv2.GaussianBlur(gray, (0, 0), 5)
       _, _, _, position = cv2.minMaxLoc(smooth)
       marked = frame.copy()
       cv2.circle(marked, position, 20, 255, 2)
       return marked

   camera = Camera()
   camera.filters = [brightest]
   camera.live_view()

Combining and changing filters
------------------------------

``camera.filters`` is a list, applied in order.  Your functions can stand
beside the filters of QVideo, which ``Filter()`` lists and makes by name:

.. code-block:: python

   from QVideo import Camera, Filter

   threshold = 100

   def bright(frame):
       return frame > threshold

   camera = Camera()
   camera.filters = [*Filter('Smoothing'), bright]
   camera.live_view()

   threshold = 60          # try again with another value
   camera.live_view()

Frames to work with
-------------------

.. code-block:: python

   frame = camera.read()                   # one frame, filtered
   stack = camera.stack(50)                # 50 frames in one array
   camera.show(stack.mean(axis=0))         # look at any image
   camera.save('picture.png')
   camera.record('run1.mkv', seconds=10)
   camera.exposure = 0.01                  # a setting, if the camera has it
   print(list(camera.properties))          # the settings that it has

``camera.filters = []`` returns to the frames that the camera sends.
:doc:`jupyter` describes each of these, and they work the same in a script.

If something does not work
--------------------------

**The function fails.**  The error is printed, with the line where it
happened, and the video goes on without the function.  Correct it and run the
program again.

**The window stays black, or** ``read()`` **does not return.**  The function
probably has no ``return``.  ``None`` means that a filter has no result yet,
and QVideo waits for one.

**On a Mac, the camera does not open.**  macOS gives the permission to use the
camera to the program that runs Python, which is your IDE or the terminal.
Allow it in **System Settings > Privacy & Security > Camera**, then restart
that program.

**It shows noise.**  That is the simulated camera: no real one was found, and
the log says why.  ``Camera('OpenCV')`` asks for a webcam and nothing else.

**The console of the IDE prints** ``Image(...)`` **or** ``VBox(...)``
**and shows no video.**  It runs Python as a notebook does, but cannot draw as
one.  Run the file as a script instead.

When the idea works
-------------------

- To give it controls of its own, make it a filter with a widget:
  :doc:`extending`.
- To build a program around it, with a recorder and a window that you design:
  :doc:`quickstart`, then :doc:`applications`.
