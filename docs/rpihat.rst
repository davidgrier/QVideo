Raspberry Pi AI Camera
======================

The `Raspberry Pi AI Camera`_ pairs Sony's IMX500 image sensor with an
on-chip neural-network accelerator.  The sensor runs inference
concurrently with video capture — at no host-CPU cost — by loading a
compiled network file (``.rpk``) onto the sensor at startup.

.. _Raspberry Pi AI Camera:
   https://www.raspberrypi.com/documentation/accessories/ai-camera.html

QVideo supports the AI Camera through
:class:`~QVideo.cameras.Picamera.QIMXCamera`, a subclass of
:class:`~QVideo.cameras.Picamera.QPicamera` that adds one extra signal:

.. code-block:: text

   QPicamera                   QIMXCamera
   ──────────────────────────  ──────────────────────────────────────
   newFrame (ndarray, info)    newFrame (ndarray, info) ← inherited
   all picamera2 controls      all picamera2 controls   ← inherited
                               newOutput (list|None)    ← new

:attr:`~QVideo.cameras.Picamera.QIMXCamera.newOutput` is emitted once
per frame.  Its payload is either a :class:`list` of
:class:`numpy.ndarray` objects (the raw tensor outputs produced by the
sensor's AI accelerator) or ``None`` when the sensor has not yet
produced results (typically the first few frames after start-up).

Installation
------------

Install picamera2 with IMX500 support on Raspberry Pi OS::

    pip install "picamera2[imx500]"

Then obtain a pre-compiled network (see `Model format`_ below).

Basic usage
-----------

.. code-block:: python

    from QVideo.cameras.Picamera import QIMXCamera
    from QVideo.lib import QVideoSource

    MODEL = (
        '/usr/share/imx500-models/'
        'imx500_network_nanodet_plus_416x416.rpk'
    )

    source = QVideoSource(QIMXCamera(model=MODEL))
    source.source.newOutput.connect(my_widget.setOutputs)
    source.start()

Because :class:`~QVideo.cameras.Picamera.QIMXCamera` is a full
:class:`~QVideo.cameras.Picamera.QPicamera` subclass, all standard
controls (exposure, gain, white balance, etc.) remain accessible
through :class:`~QVideo.cameras.Picamera.QPicameraTree` as usual.

Showing the results in a camcorder
----------------------------------

A program for the AI camera is a recipe like those of :doc:`applications`: a
widget that uses the results, and a
:class:`~QVideo.qcamcorder.QCamcorder` that holds it.  This one shows the
shapes of the tensors that the network returns:

.. code-block:: python

    import pyqtgraph as pg
    from qtpy import QtCore, QtWidgets
    from QVideo.cameras.Picamera import QIMXCamera, QPicameraTree
    from QVideo.qcamcorder import QCamcorder

    MODEL = (
        '/usr/share/imx500-models/'
        'imx500_network_nanodet_plus_416x416.rpk'
    )


    class InferenceWidget(QtWidgets.QGroupBox):

        '''What the network of the camera returns.'''

        def __init__(self, camera, parent=None) -> None:
            super().__init__('Inference', parent)
            self.label = QtWidgets.QLabel('waiting for the network')
            QtWidgets.QVBoxLayout(self).addWidget(self.label)
            camera.newOutput.connect(self._setOutputs)

        @QtCore.Slot(object)
        def _setOutputs(self, outputs) -> None:
            if outputs is None:         # no results yet
                return
            self.label.setText(', '.join(str(o.shape) for o in outputs))


    class AIDemo(QCamcorder):

        '''A camcorder that shows the results of the AI camera.'''

        def _setupUi(self) -> None:
            super()._setupUi()
            camera = self.cameraWidget.camera
            self.inference = InferenceWidget(camera, self)
            self._controls.addWidget(self.inference)


    if __name__ == '__main__':
        app = pg.mkQApp('AI Demo')
        tree = QPicameraTree(camera=QIMXCamera(model=MODEL)).start()
        demo = AIDemo(tree)
        demo.show()
        pg.exec()

To use the results, replace the body of ``_setOutputs``.  Which tensor holds
the scores, the boxes and the classes depends on the network; its
documentation, or the ``picamera2`` example for it, says.  The slot runs in
the interface thread, so keep it short.  To draw the results on the video,
give the screen a graphics item with
:meth:`~QVideo.screens.qvideoscreen.QVideoScreen.addOverlay`
(:ref:`extending-overlays`).

Model format
------------

The IMX500 requires a packed-network file (``.rpk``) compiled for the
sensor's AI accelerator.  Sources:

* **Pre-built models** — installed to ``/usr/share/imx500-models/`` on
  Raspberry Pi OS via the ``imx500-all`` apt package.
* **Raspberry Pi model zoo** — available via the ``picamera2`` GitHub
  repository examples.
* **Custom models** — convert any supported ONNX or TFLite model with
  the IMX500 model-conversion tools provided by Sony.

.. note::

    :class:`~QVideo.cameras.Picamera.QIMXCamera` is intentionally
    excluded from the automatic camera-discovery backend registry
    because it requires a *model path* at construction time.  Create it
    directly rather than via :func:`~QVideo.interactive.Camera`.
