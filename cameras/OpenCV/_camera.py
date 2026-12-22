'''OpenCV camera and threaded video source (USB and built-in).'''
from pathlib import Path
from time import perf_counter

from QVideo.lib import QCamera
from QVideo.lib.errors import DeviceError
from QVideo.cameras.OpenCV._devices import (
    OpenCVDevices, capture_backend, configure, probe_formats)
import cv2
import logging


logger = logging.getLogger(__name__)


__all__ = ['QOpenCVCamera']

_FLIP: dict[tuple[bool, bool], int] = {
    (True,  False): 1,   # mirror only  → horizontal flip
    (False, True):  0,   # flip only    → vertical flip
    (True,  True): -1,  # both         → 180° rotation
}

# Curated set of device properties to probe at runtime.
# Maps display name → (CAP_PROP_* id, Python type).
# Width, height, and color are handled separately.
_PROBED_PROPS: dict[str, tuple[int, type]] = {
    'fps':        (cv2.CAP_PROP_FPS,         float),
    'brightness': (cv2.CAP_PROP_BRIGHTNESS,  float),
    'contrast':   (cv2.CAP_PROP_CONTRAST,    float),
    'saturation': (cv2.CAP_PROP_SATURATION,  float),
    'hue':        (cv2.CAP_PROP_HUE,         float),
    'gain':       (cv2.CAP_PROP_GAIN,        float),
    'exposure':   (cv2.CAP_PROP_EXPOSURE,    float),
    'sharpness':  (cv2.CAP_PROP_SHARPNESS,   float),
    'gamma':      (cv2.CAP_PROP_GAMMA,       float),
    'backlight':  (cv2.CAP_PROP_BACKLIGHT,   float),
    'focus':      (cv2.CAP_PROP_FOCUS,       float),
    'zoom':       (cv2.CAP_PROP_ZOOM,        float),
}


class QOpenCVCamera(QCamera):

    '''Camera backed by OpenCV's ``VideoCapture``.

    Supports USB webcams and any device accessible via OpenCV.
    On Linux the V4L2 backend is selected automatically; all other
    platforms use ``CAP_ANY``.

    Resolution and frame rate are configured once at device open time
    via :func:`~QVideo.cameras.OpenCV._devices.configure`.  Three modes are
    supported:

    - **Quality** (default): probes the device, selects the largest
      supported resolution, and sets *fps* (default 30 fps).
    - **Performance** (*fps* ``= None``): probes the device, selects the
      smallest supported resolution, and lets the driver maximize frame
      rate (slo-mo mode).
    - **Explicit** (*width* and *height* both given): applies the
      requested dimensions and *fps* directly.

    OpenCV reports one frame rate, ``fps``, and the camera has no other, so
    :attr:`~QVideo.lib.qcamera.QCamera.actualFps` is the rate that the
    driver reports.  QVideo does not second-guess it: a camera that reports
    a rate it does not deliver is not suitable for serious work.

    ``width`` and ``height`` are registered as writable properties.
    Changes are applied to the open device via OpenCV's V4L2 backend, which
    handles the required ``VIDIOC_STREAMOFF`` / ``VIDIOC_S_FMT`` /
    ``VIDIOC_STREAMON`` cycle internally.  The camera mutex serializes these
    writes against concurrent reads, so no source stop/restart is needed.
    :class:`~QVideo.cameras.OpenCV.QOpenCVTree` exposes them as
    read-only display fields; the ``resolution`` enum in that tree changes
    width, height, and fps together.
    Transform properties (``mirrored``, ``flipped``) are registered
    immediately on construction.  Device properties (``color``, and any
    properties in :data:`_PROBED_PROPS` that the device supports) are
    registered inside :meth:`_initialize` once the capture device is
    open.

    Parameters
    ----------
    cameraID : int or str
        Which camera to open.  An index, which OpenCV gives the cameras in
        its own order (macOS sorts them by their ids, which is not the
        order in which the system lists them).  Or what stays with a
        camera: the unique identifier that the system gives its device, or
        a part of its name (``'C920'``), which must belong to one camera.
        See
        :meth:`~QVideo.cameras.OpenCV.OpenCVDevices.devices`.  A path to a
        video file, or the address of a stream, is opened as it is.
        Default: ``0``.
    mirrored : bool
        Flip the image horizontally. Default: ``False``.
    flipped : bool
        Flip the image vertically. Default: ``False``.
    gray : bool
        Initial grayscale state.  Equivalent to opening with ``color=False``.
        Default: ``False`` (color output).
    width : int or None
        Desired frame width [pixels].  Must be paired with *height* for
        explicit mode.  ``None`` triggers auto-selection.  Default: ``None``.
    height : int or None
        Desired frame height [pixels].  Must be paired with *width* for
        explicit mode.  ``None`` triggers auto-selection.  Default: ``None``.
    fps : float or None
        Desired frame rate [fps].  ``None`` selects performance mode.
        Default: ``30.``.
    *args :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    **kwargs :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    '''

    WIDTH = cv2.CAP_PROP_FRAME_WIDTH
    HEIGHT = cv2.CAP_PROP_FRAME_HEIGHT
    FPS = cv2.CAP_PROP_FPS
    BGR2RGB = cv2.COLOR_BGR2RGB
    BGR2GRAY = cv2.COLOR_BGR2GRAY

    #: ``resolution`` sets the width and the height together.
    shapeProperties = ('width', 'height', 'resolution')

    #: Seconds without a frame after which a live camera (not a video file)
    #: is lost, or ``None`` to never say so.  OpenCV raises nothing when a
    #: webcam is unplugged: its reads just fail, as they do at the end of a
    #: file, so time is the only sign.  A webcam sends frames all the time,
    #: so a few seconds of none is a camera that is gone.
    lossTimeout: float | None = 2.

    def __init__(self, *args,
                 cameraID: int = 0,
                 mirrored: bool = False,
                 flipped: bool = False,
                 gray: bool = False,
                 width: int | None = None,
                 height: int | None = None,
                 fps: float | None = 30.,
                 **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._cameraID = self._resolve(cameraID)
        self._mirrored = bool(mirrored)
        self._flipped = bool(flipped)
        self._gray = bool(gray)
        self._configWidth = width
        self._configHeight = height
        self._configFps = fps
        self._live = True
        self._lastFrame = perf_counter()
        #: The identifier that the system gives the device (see
        #: :class:`~QVideo.cameras.OpenCV.CameraDevice`), or ``None``.
        self.deviceID: str | None = None
        self.registerProperty('mirrored', ptype=bool)
        self.registerProperty('flipped', ptype=bool)
        self.open()

    @staticmethod
    def _resolve(spec: int | str) -> int | str:
        '''Return the *cameraID* that OpenCV opens for *spec*.

        An index, a video file and the address of a stream stand for
        themselves.  Any other text names a camera by its identifier or by
        a part of its name.

        Raises
        ------
        DeviceError
            If no camera, or more than one, matches the text.
        '''
        if isinstance(spec, int):
            return spec
        text = str(spec).strip()
        if text.isdigit():
            return int(text)
        if '://' in text or Path(text).is_file():
            return spec
        index = OpenCVDevices.find(text)
        if index is None:
            known = ', '.join(f'{d.index}: {d.name}'
                              for d in OpenCVDevices.devices()) or 'none'
            raise DeviceError(
                f'No single camera matches {text!r}.  The cameras are: '
                f'{known}.  Give an index, the id of the device, or a part '
                'of its name that only one camera has.')
        return index

    def _identify(self) -> None:
        '''Remember the name and the identifier of the open camera.'''
        if not isinstance(self._cameraID, int):
            return
        # Never probe: that opens every camera, this one among them.
        for device in OpenCVDevices.devices(probe=False):
            if device.index == self._cameraID:
                self._modelName = device.name
                self.deviceID = device.id or None
                return

    @classmethod
    def deviceNames(cls) -> dict[int, str]:
        '''Return the names of the cameras that the system lists.'''
        return dict(OpenCVDevices.cameras())

    def _initialize(self) -> bool:
        '''Open the OpenCV VideoCapture device and register device properties.

        Configures resolution and frame rate via
        :func:`~QVideo.cameras.OpenCV._devices.configure` using the values
        supplied at construction time.  Registers ``width`` and ``height`` as
        writable properties, ``color`` as read-write, then probes the
        device for each property in :data:`_PROBED_PROPS` and registers
        those it supports.

        Returns
        -------
        bool
            ``True`` if the device was opened and returned at least one frame.
        '''
        self._device = cv2.VideoCapture(self._cameraID, capture_backend())
        # Probe supported resolutions and their actual maximum frame rates on
        # the live device before configuring.  QtMultimedia nominal fps values
        # are unreliable; reading back what the driver accepts is accurate.
        self._formats = probe_formats(self._device)
        self._formatLabels = {
            f'{w}×{h} @ {fps:.0f} Hz': (w, h, float(fps))
            for w, h, _min, fps in self._formats
        }
        resolutions = [(w, h) for w, h, *_ in self._formats] or None
        configure(self._device, self._configWidth, self._configHeight,
                  self._configFps, resolutions=resolutions)
        # A camera that has just started may fail its first frames.
        if not any(self._device.read()[0] for _ in range(5)):
            self._device.release()
            return False
        # A video file ends with failed reads: it is not a camera to lose.
        self._live = not (isinstance(self._cameraID, (str, Path))
                          and Path(self._cameraID).is_file())
        self._lastFrame = perf_counter()
        self._identify()
        self._registerProperties()
        self.shapeChanged.emit(self.shape)
        return True

    def _registerProperties(self) -> None:
        '''Register the properties of the open device.

        ``resolution`` (if the formats are known), ``width``, ``height``
        and ``color``, then the properties that the device supports.  With
        a ``resolution`` the tree hides ``width``, ``height`` and ``fps``,
        which it changes together.
        '''
        if self._formatLabels:
            self.registerProperty('resolution',
                                  getter=self._getResolution,
                                  setter=self._setResolution,
                                  ptype=str,
                                  choices=list(self._formatLabels))
        self.registerProperty('width', getter=self._getWidth,
                              setter=self._setWidth, ptype=int)
        self.registerProperty('height', getter=self._getHeight,
                              setter=self._setHeight, ptype=int)
        self.registerProperty('color', getter=self._getColor,
                              setter=self._setColor, ptype=bool)
        self._probeProperties()
        if 'resolution' in self.properties:
            for name in ('width', 'height', 'fps'):
                if name in self.properties:
                    self.properties[name].hidden = True

    def _probeProperties(self) -> None:
        '''Register device properties that the camera actually supports.

        For each entry in :data:`_PROBED_PROPS`, attempts to set the
        property to its current value.  If the device accepts the write,
        the property is registered as read-write; otherwise it is skipped.

        OpenCV reports an unsupported property as a negative ``get()``
        value, so those are skipped without attempting the write.
        ``exposure`` is exempted: V4L2 reports it on a log2 scale, so
        legitimate exposure values can themselves be negative.
        '''
        registered = []
        for name, (prop_id, ptype) in _PROBED_PROPS.items():
            value = self._device.get(prop_id)
            if value < 0 and name != 'exposure':
                logger.debug(f'Property {name!r} not supported by this device')
                continue
            if self._device.set(prop_id, value):
                setter = (self._setFps if name == 'fps'
                          else lambda v, p=prop_id: self._device.set(p, v))
                self.registerProperty(
                    name,
                    getter=lambda p=prop_id, t=ptype: t(self._device.get(p)),
                    setter=setter,
                    ptype=ptype,
                    unit='Hz' if name == 'fps' else None)
                registered.append(name)
            else:
                logger.debug(f'Property {name!r} not supported by this device')
        logger.debug(
            f'Registered {len(registered)} device properties: {registered}')

    def _deinitialize(self) -> None:
        '''Release the OpenCV VideoCapture device.'''
        self._device.release()

    def _getResolution(self) -> str:
        '''Return the label of the probed format nearest the device size.

        The nearest format is the exact match when there is one; otherwise
        it is the format whose width and height differ least from the
        device's, never merely the first (smallest) one.
        '''
        size = (self._getWidth(), self._getHeight())

        def distance(label: str) -> int:
            return sum(abs(a - b) for a, b in
                       zip(self._formatLabels[label][:2], size,
                           strict=True))

        return min(self._formatLabels, key=distance)

    def _setResolution(self, label: str) -> None:
        w, h, fps = self._formatLabels[label]
        self._setWidth(w)
        self._setHeight(h)
        self._setFps(fps)

    def _getWidth(self) -> int:
        return int(self._device.get(self.WIDTH))

    def _setWidth(self, value: int) -> None:
        '''Set the frame width on the open device.

        Stores the value for the next :meth:`_initialize` and writes it to
        the device immediately.  OpenCV's V4L2 backend handles the required
        ``VIDIOC_STREAMOFF`` / ``VIDIOC_S_FMT`` / ``VIDIOC_STREAMON`` cycle
        internally, so no device close/reopen is needed.
        '''
        self._configWidth = int(value)
        self._device.set(self.WIDTH, self._configWidth)

    def _getHeight(self) -> int:
        return int(self._device.get(self.HEIGHT))

    def _setHeight(self, value: int) -> None:
        '''Set the frame height on the open device.

        See :meth:`_setWidth` for rationale.
        '''
        self._configHeight = int(value)
        self._device.set(self.HEIGHT, self._configHeight)

    def _setFps(self, value: float) -> None:
        '''Store the requested frame rate and apply it to the open device.

        Unlike width/height, frame-rate changes in V4L2 do not require
        stopping the stream, so the value is written to the device
        immediately as well as stored for the next :meth:`_initialize`.
        '''
        self._configFps = float(value)
        self._device.set(self.FPS, self._configFps)

    def _getColor(self) -> bool:
        '''Return True if frames are delivered in color, False if in gray.'''
        return not self._gray

    def _setColor(self, value: bool) -> None:
        '''Convert frames to gray (False) or restore color (True).'''
        self._gray = not bool(value)

    def read(self) -> QCamera.CameraData:
        '''Read one frame from the camera.

        Applies color conversion and geometric transforms according to
        the current ``color``, ``mirrored``, and ``flipped`` settings.

        Returns
        -------
        tuple[bool, ndarray or None]
            ``(True, frame)`` on success, ``(False, None)`` when closed.
        '''
        if not self.isOpen():
            return False, None
        try:
            ready, image = self._device.read()
        except Exception as ex:
            logger.warning(f'Frame read failed: {ex}')
            self._checkLoss()
            return False, None
        if not ready:
            self._checkLoss()
        else:
            self._lastFrame = perf_counter()
            if image.ndim == 3:
                code = self.BGR2GRAY if self._gray else self.BGR2RGB
                image = cv2.cvtColor(image, code)
            if self._flipped or self._mirrored:
                operation = _FLIP[(self._mirrored, self._flipped)]
                image = cv2.flip(image, operation)
        return ready, image

    def set(self, key: str, value: QCamera.PropertyValue) -> None:
        '''Set a property; a change may stall the stream for a moment.'''
        super().set(key, value)
        self._lastFrame = perf_counter()

    def _checkLoss(self) -> None:
        '''Say that the camera is lost if it has sent no frame for long.

        Called after a read that failed.  A video file is never lost, and
        neither is a camera when :attr:`lossTimeout` is ``None``.
        '''
        if not self._live or self.lossTimeout is None:
            return
        if not self._device.isOpened():
            self._deviceLost('the system closed the camera')
            return
        silent = perf_counter() - self._lastFrame
        if silent > self.lossTimeout:
            self._deviceLost(f'the camera sent no frame for {silent:.0f} s')


if __name__ == '__main__':  # pragma: no cover
    QOpenCVCamera.example()
