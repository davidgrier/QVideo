Widgets
=======

Finished widgets that an application places beside the video.

QHistogramWidget
----------------

:class:`~QVideo.widgets.qhistogramwidget.QHistogramWidget` shows the live
histogram of the pixel intensities on a screen.  Its draggable handles set
the range of intensities that the screen displays.  It watches the screen
and needs no connection to the camera; see
:class:`~QVideo.demos.histogramdemo.HistogramDemo`.

.. automodule:: QVideo.widgets.qhistogramwidget
   :members:

QUniformityWidget
-----------------

:class:`~QVideo.widgets.quniformitywidget.QUniformityWidget` plots the mean
intensity along x and along y for every frame that the screen displays.
A gray image has one trace per axis and a color image has three, red, green
and blue.  Flat traces mean that the illumination is uniform.  See
:class:`~QVideo.demos.uniformitydemo.UniformityDemo`.

.. automodule:: QVideo.widgets.quniformitywidget
   :members:

QScrollPanel
------------

:class:`~QVideo.widgets.qscrollpanel.QScrollPanel` shows a panel of controls at
its natural size and adds a vertical scroll bar when the window is too short
for it.  :class:`~QVideo.qcamcorder.QCamcorder` puts its controls in one, so
that applications built on it, such as the filter rack and combined demos,
work on a small screen.

.. automodule:: QVideo.widgets.qscrollpanel
   :members:

QSliderSpinBox
--------------

:class:`~QVideo.widgets.qsliderspinbox.QSliderSpinBox` is a slider and a spin
box for one number: drag the slider to find a value, and type in the spin box
to set it exactly.  The camera trees use it for every number that has a range.

.. automodule:: QVideo.widgets.qsliderspinbox
   :members:

QCameraChooser
--------------

:class:`~QVideo.widgets.qcamerachooser.QCameraChooser` is a combo box of the
cameras that can be opened, found by
:func:`~QVideo.cameras.chooser.available_cameras`.  Opening each device to
see that it works can take seconds, so the chooser looks on a thread of its
own: it says that it is looking, and the window does not freeze.  Choosing
an entry emits ``cameraSelected(model, cameraID)``, the arguments of
:func:`~QVideo.interactive.Camera`.  The names of the OpenCV cameras come from
the ``cv2-enumerate-cameras`` package (the ``opencv`` extra); without it the
entries read "OpenCV 0" and so on.

.. automodule:: QVideo.widgets.qcamerachooser
   :members:

QWebShareDialog
---------------

:class:`~QVideo.widgets.qwebsharedialog.QWebShareDialog` is the window that
pairs a tablet with a :class:`~QVideo.screens.web.QWebScreen` (see
:doc:`../streaming`).  It shows a QR code while it is open, lists the
browsers that have paired and disconnects them, and closing it changes the
code.  It needs the ``stream`` extra for ``segno``.

.. automodule:: QVideo.widgets.qwebsharedialog
   :members:

QWebSharePanel
--------------

What the window shows, for a program that has a place for it, such as a tab.

.. automodule:: QVideo.widgets.qwebsharepanel
   :members:
