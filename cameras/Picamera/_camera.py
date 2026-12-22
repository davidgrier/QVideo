'''Raspberry Pi camera and threaded video source (picamera2).'''
from contextlib import suppress
from typing import TYPE_CHECKING
from QVideo.lib import QCamera
from QVideo.lib.errors import DriverError
import logging

if TYPE_CHECKING:
    from picamera2 import Picamera2

try:
    from picamera2 import Picamera2
    from libcamera import Transform
except (ImportError, ModuleNotFoundError):
    Picamera2 = None
    Transform = None


logger = logging.getLogger(__name__)


__all__ = ['QPicamera']


# Mapping from picamera2 sensor names to human-readable model names.
# Unknown sensors fall back to the raw sensor name from global_camera_info().
_CAMERA_MODELS: dict[str, str] = {
    'ov5647': 'RPi Camera Module 1',
    'imx219': 'RPi Camera Module 2',
    'imx708': 'RPi Camera Module 3',
    'imx477': 'RPi HQ Camera',
    'imx296': 'RPi Global Shutter Camera',
    'imx500': 'RPi AI Camera',
}

# picamera2 control names and their Python types.
# Only controls listed here are probed and registered as properties.
_CONTROL_TYPES: dict[str, type] = {
    'AeEnable':     bool,
    'AwbEnable':    bool,
    'AwbMode':      int,
    'Brightness':   float,
    'Contrast':     float,
    'Saturation':   float,
    'Sharpness':    float,
    'ExposureTime': int,
    'AnalogueGain': float,
    'AfMode':       int,
    'AfRange':      int,
    'AfSpeed':      int,
    'LensPosition': float,
}


class QPicamera(QCamera):

    '''Camera backed by the Raspberry Pi camera module via picamera2.

    Supports all CSI-connected camera modules on a Raspberry Pi SBC,
    including the HQ Camera, Camera Module 3, and similar sensors.
    Frames are delivered as RGB arrays.

    The ``resolution`` property is a dropdown of the frame sizes that the
    sensor offers (its native modes, which differ in field of view and in
    the frame rate that they allow, and the size that the camera was
    created with, if it is not one of them).  Choosing one restarts the
    stream at that size.  ``width`` and ``height`` are then hidden; they
    remain visible on a device that cannot list its modes.

    Requires the ``picamera2`` package, which is pre-installed on
    Raspberry Pi OS.  Install manually with::

        pip install picamera2

    Parameters
    ----------
    cameraID : int
        Index of the camera to open when multiple modules are attached.
        Default: ``0``.
    width : int
        Initial frame width in pixels.  Default: ``1280``.
    height : int
        Initial frame height in pixels.  Default: ``960``.
    gray : bool
        ``True`` convert frames to grayscale.
        Default: ``False``.
    hflip : bool
        ``True`` to mirror frames horizontally.  Default: ``False``.
    vflip : bool
        ``True`` to flip frames vertically.  Default: ``False``.
    *args :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    **kwargs :
        Forwarded to :class:`~QVideo.lib.qcamera`.
    '''

    #: ``resolution`` sets the width and the height together.
    shapeProperties = ('width', 'height', 'resolution')

    def __init__(self, *args,
                 cameraID: int = 0,
                 width: int = 1280,
                 height: int = 960,
                 gray: bool = False,
                 hflip: bool = False,
                 vflip: bool = False,
                 **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._cameraID = cameraID
        self._width = int(width)
        self._height = int(height)
        self._gray = bool(gray)
        self._hflip = bool(hflip)
        self._vflip = bool(vflip)
        self._controlValues: dict[str, object] = {}
        # Tracks whether the picamera2 hardware is actively streaming.
        # Distinct from self._isOpen so that _setControl can cache values
        # between a stop/restart cycle (e.g. when fps changes while closed).
        self._deviceOpen: bool = False
        # Label of each size on offer in the ``resolution`` dropdown.
        self._sizeLabels: dict[str, tuple[int, int]] = {}
        self._device: Picamera2 | None = None
        self.open()

    @classmethod
    def precheck(cls) -> None:
        '''Raise ``DriverError`` if ``picamera2`` is not installed.'''
        if Picamera2 is None:
            raise DriverError(
                f'{cls.__name__}: picamera2 is not available.\n'
                'It runs on a Raspberry Pi; install it there with: '
                'pip install "QVideo[picamera]"')

    def _createDevice(self) -> 'Picamera2 | None':
        '''Return a new :class:`~picamera2.Picamera2` instance.

        Subclasses can override this to return a specialized device
        (e.g. :class:`~picamera2.devices.imx500.IMX500`) while inheriting
        the rest of :meth:`_initialize`.

        Returns ``None`` when the required library is unavailable.
        '''
        if Picamera2 is None:
            logger.warning(
                'picamera2 is not available. '
                'Install it on Raspberry Pi with: pip install picamera2')
            return None
        return Picamera2(camera_num=self._cameraID)

    def _onRequest(self, metadata: dict) -> None:
        '''Hook called with a frame's metadata before its request ends.

        Subclasses can override this to extract additional per-frame data
        (e.g. IMX500 inference outputs) while the request buffer is still
        valid.

        Parameters
        ----------
        metadata : dict
            Frame metadata from :meth:`~picamera2.Picamera2.capture_request`.
        '''

    def _initialize(self) -> bool:
        '''Open the Raspberry Pi camera and register available controls.

        Returns
        -------
        bool
            ``True`` if the camera was opened and delivering frames.
        '''
        try:
            self._device = self._createDevice()
        except Exception as ex:
            logger.warning(f'Could not open Raspberry Pi camera '
                           f'{self._cameraID}: {ex}')
            return False
        if self._device is None:
            return False
        self._readModelName()
        self._probeSizes()
        # Save controls set before this restart (e.g. fps changed while
        # the device was closed).  _probeControls will overwrite
        # _controlValues from fresh metadata, so we save them here and
        # re-apply them afterwards.
        prior_controls = dict(self._controlValues)
        try:
            self._configure((self._width, self._height))
            self._device.start()
            self._deviceOpen = True
            self._device.capture_array()
        except Exception as ex:
            logger.warning(f'Could not start Raspberry Pi camera '
                           f'{self._cameraID}: {ex}')
            with suppress(Exception):
                self._deinitialize()
            return False
        self._registerGeometry()
        metadata = self._device.capture_metadata()
        self._probeControls(metadata)
        self._registerFrameRate(metadata)
        self._probeFocus(metadata)
        self._probeColourGains(metadata)
        # Re-apply any controls the user set before this restart.
        # Filter to keys still valid under the new configuration.
        pending = {k: v for k, v in prior_controls.items()
                   if k in self._controlValues}
        if pending:
            self._device.set_controls(pending)
            self._controlValues.update(pending)
        return True

    def _readModelName(self) -> None:
        '''Name the camera after the sensor that the device reports.'''
        try:
            info = self._device.global_camera_info()
            if isinstance(info, list) and self._cameraID < len(info):
                sensor = info[self._cameraID].get('Model')
                if sensor is not None:
                    self._modelName = _CAMERA_MODELS.get(sensor, sensor)
        except Exception as ex:
            logger.debug(f'cannot read the camera model: {ex}')

    def _probeSizes(self) -> None:
        '''List the frame sizes to offer, as the sensor modes give them.

        The sensor delivers a few native sizes (its modes), which differ in
        field of view and in the frame rate that they allow.  The size that
        the camera was asked for is added if it is not one of them (the
        ISP scales it), so that the dropdown can show where the camera is.
        An empty list, when the device cannot name its modes, leaves the
        size to ``width`` and ``height``.  The modes can be read only
        before the stream starts.
        '''
        try:
            modes = self._device.sensor_modes
            sizes = {tuple(int(n) for n in mode['size']) for mode in modes}
        except Exception as ex:
            logger.debug(f'cannot read the sensor modes: {ex}')
            self._sizeLabels = {}
            return
        if sizes:
            sizes.add((self._width, self._height))
        self._sizeLabels = {f'{w}×{h}': (w, h)
                            for w, h in sorted(sizes)}

    def _registerGeometry(self) -> None:
        '''Register the size, color and orientation of the frames.

        With a ``resolution`` the tree hides ``width`` and ``height``,
        which it changes together.
        '''
        register = self.registerProperty
        if self._sizeLabels:
            register('resolution', getter=self._getResolution,
                     setter=self._setResolution, ptype=str,
                     choices=list(self._sizeLabels))
        register('width', getter=self._getWidth,
                 setter=self._setWidth, ptype=int)
        register('height', getter=self._getHeight,
                 setter=self._setHeight, ptype=int)
        register('color', getter=self._getColor,
                 setter=self._setColor, ptype=bool)
        register('hflip', getter=self._getHflip,
                 setter=self._setHflip, ptype=bool)
        register('vflip', getter=self._getVflip,
                 setter=self._setVflip, ptype=bool)
        if self._sizeLabels:
            for name in ('width', 'height'):
                self.properties[name].hidden = True

    @staticmethod
    def _limits(lo: float | None, hi: float | None) -> dict[str, float]:
        '''The ``minimum`` and ``maximum`` that a camera reports, if any.'''
        return {key: value
                for key, value in (('minimum', lo), ('maximum', hi))
                if value is not None}

    def _probeControls(self, metadata: dict[str, object]) -> None:
        '''Register picamera2 controls supported by this camera.

        For each name in :data:`_CONTROL_TYPES` that the camera reports in
        :attr:`~picamera2.Picamera2.camera_controls`, a read-write property
        is registered with the hardware-reported range.

        Parameters
        ----------
        metadata : dict
            Frame metadata from :meth:`~picamera2.Picamera2.capture_metadata`,
            used to initialize cached control values.
        '''
        for name, ptype in _CONTROL_TYPES.items():
            if name not in self._device.camera_controls:
                continue
            lo, hi, default = self._device.camera_controls[name]
            current = metadata.get(name, default)
            self._controlValues[name] = ptype(current)
            meta = {} if ptype is bool else self._limits(lo, hi)
            self.registerProperty(
                name,
                getter=lambda n=name, t=ptype: t(self._controlValues[n]),
                setter=lambda v, n=name, t=ptype: self._setControl(n, t(v)),
                ptype=ptype,
                unit='µs' if name == 'ExposureTime' else None,
                **meta)

    def _registerFrameRate(self, metadata: dict[str, object]) -> None:
        '''Register the ``fps`` property if the camera supports it.

        Frame rate is controlled via ``FrameDurationLimits``, a picamera2
        control that accepts a ``(min_µs, max_µs)`` tuple.  Setting both
        elements to the same value pins the frame rate.

        Parameters
        ----------
        metadata : dict
            Frame metadata from :meth:`~picamera2.Picamera2.capture_metadata`,
            used to read the current ``FrameDuration``.
        '''
        if 'FrameDurationLimits' not in self._device.camera_controls:
            return
        lo, hi, default = self._device.camera_controls['FrameDurationLimits']
        duration = metadata.get('FrameDuration')
        if duration is None:
            duration = default[0] if isinstance(default, tuple) else lo
        self._controlValues['FrameDurationLimits'] = (duration, duration)
        self.registerProperty(
            'fps',
            getter=self._getFps,
            setter=self._setFps,
            ptype=float,
            unit='Hz',
            minimum=1_000_000 / hi,
            maximum=1_000_000 / lo,
        )

    def _probeFocus(self, metadata: dict[str, object]) -> None:
        '''Register autofocus controls if the camera supports AF.

        AF support is detected by the presence of ``AfTrigger`` in
        ``camera_controls``.  When supported, ``AfState`` is registered
        as a read-only property (updated per frame in :meth:`read`) and
        ``autofocus`` is registered as a trigger method.

        Parameters
        ----------
        metadata : dict
            Frame metadata from :meth:`~picamera2.Picamera2.capture_metadata`,
            used to initialize the cached ``AfState`` value.
        '''
        if 'AfTrigger' not in self._device.camera_controls:
            return
        self._controlValues['AfState'] = int(metadata.get('AfState', 0))
        self.registerProperty(
            'AfState',
            getter=lambda: int(self._controlValues.get('AfState', 0)),
            setter=None,
            ptype=int,
        )
        self.registerMethod('autofocus', self._triggerAutofocus)

    def _probeColourGains(self, metadata: dict[str, object]) -> None:
        '''Register ``ColourGainR`` and ``ColourGainB`` if supported.

        ``ColourGains`` is a ``(R_gain, B_gain)`` tuple in picamera2 and
        cannot be expressed as a single scalar property.  It is split into
        two independent float properties that share the same underlying
        ``ColourGains`` control so they can be adjusted separately from
        the control tree.

        Parameters
        ----------
        metadata : dict
            Frame metadata from :meth:`~picamera2.Picamera2.capture_metadata`,
            used to initialize cached gain values.
        '''
        if 'ColourGains' not in self._device.camera_controls:
            return
        lo, hi, _ = self._device.camera_controls['ColourGains']
        current = metadata.get('ColourGains')
        if not isinstance(current, (tuple, list)) or len(current) < 2:
            current = (1.0, 1.0)
        self._controlValues['ColourGains'] = (
            float(current[0]), float(current[1]))
        meta = self._limits(lo, hi)
        self.registerProperty(
            'ColourGainR',
            getter=lambda: self._controlValues['ColourGains'][0],
            setter=self._setColourGainR,
            ptype=float,
            **meta)
        self.registerProperty(
            'ColourGainB',
            getter=lambda: self._controlValues['ColourGains'][1],
            setter=self._setColourGainB,
            ptype=float,
            **meta)

    def _setColourGainR(self, value: float) -> None:
        _, b = self._controlValues['ColourGains']
        self._setControl('ColourGains', (float(value), b))

    def _setColourGainB(self, value: float) -> None:
        r, _ = self._controlValues['ColourGains']
        self._setControl('ColourGains', (r, float(value)))

    def _triggerAutofocus(self) -> None:
        '''Send ``AfTrigger=Start`` to begin a single autofocus sweep.'''
        if self._deviceOpen:
            self._device.set_controls({'AfTrigger': 0})

    def _getFps(self) -> float:
        duration = self._controlValues['FrameDurationLimits'][0]
        return 1_000_000 / duration

    def _setFps(self, fps: float) -> None:
        duration = int(1_000_000 / fps)
        self._setControl('FrameDurationLimits', (duration, duration))

    def _setControl(self, name: str, value: object) -> None:
        '''Update the control cache and apply to the device if it is open.

        When called while the device is closed (e.g. fps changed between
        stop and restart), the value is stored so that :meth:`_initialize`
        can re-apply it once the device is reopened.
        '''
        self._controlValues[name] = value
        if self._deviceOpen:
            self._device.set_controls({name: value})

    def _getColor(self) -> bool:
        return not self._gray

    def _setColor(self, value: bool) -> None:
        self._gray = not bool(value)
        self._reconfigure()
        # The size is the same, the frames are not (one channel or three):
        # set() cannot see that, so announce it here.
        self.shapeChanged.emit(self.shape)

    def _getHflip(self) -> bool:
        return self._hflip

    def _setHflip(self, value: bool) -> None:
        self._hflip = bool(value)
        self._reconfigure()

    def _getVflip(self) -> bool:
        return self._vflip

    def _setVflip(self, value: bool) -> None:
        self._vflip = bool(value)
        self._reconfigure()

    def _makeTransform(self) -> 'Transform | None':
        if Transform is None:
            return None
        return Transform(hflip=self._hflip, vflip=self._vflip)

    def _getSize(self) -> tuple[int, int]:
        width, height = self._device.camera_config['main']['size']
        return int(width), int(height)

    def _getResolution(self) -> str:
        '''Return the label of the size that the stream has.'''
        size = self._getSize()
        for label, value in self._sizeLabels.items():
            if value == size:
                return label
        return min(self._sizeLabels,
                   key=lambda label: sum(
                       abs(a - b)
                       for a, b in zip(self._sizeLabels[label], size,
                                       strict=True)))

    def _setResolution(self, label: str) -> None:
        '''Restart the stream at the size that *label* names.'''
        self._width, self._height = self._sizeLabels[label]
        self._reconfigure(self._sizeLabels[label])

    def _getWidth(self) -> int:
        return self._device.camera_config['main']['size'][0]

    def _setWidth(self, value: int) -> None:
        '''Store the requested width so the next
        :meth:`_initialize` applies it.

        Resolution changes require stopping and restarting the picamera2
        stream, handled by
        :class:`~QVideo.lib.qvideosource.QVideoSource`.
        Storing the value here lets :meth:`_initialize` apply it on
        restart via
        :meth:`~picamera2.Picamera2.create_preview_configuration`.
        '''
        self._width = int(value)

    def _getHeight(self) -> int:
        return self._device.camera_config['main']['size'][1]

    def _setHeight(self, value: int) -> None:
        '''Store the requested height so the next
        :meth:`_initialize` applies it.

        See :meth:`_setWidth` for rationale.
        '''
        self._height = int(value)

    def _configure(self, size: tuple[int, int]) -> None:
        '''Configure the stream with *size*, the pixel format and the flips.'''
        fmt = 'YUV420' if self._gray else 'BGR888'
        kwargs = {'main': {'size': size, 'format': fmt}}
        transform = self._makeTransform()
        if transform is not None:
            kwargs['transform'] = transform
        self._device.configure(
            self._device.create_preview_configuration(**kwargs))

    def _reconfigure(self, size: tuple[int, int] | None = None) -> None:
        '''Restart the stream at *size* (by default its current size) with
        the current format and flips, and reapply the cached controls.

        The size that :meth:`_setWidth` and :meth:`_setHeight` store takes
        effect at the next :meth:`_initialize`, not here.
        '''
        self._device.stop()
        self._configure(size or self._getSize())
        self._device.start()
        # _reconfigure does not rebuild properties, so if the new
        # configuration changes the available controls or their ranges the
        # stale registrations persist silently.
        if self._controlValues:
            self._device.set_controls(self._controlValues)

    def _deinitialize(self) -> None:
        '''Stop acquisition and close the Raspberry Pi camera.'''
        self._deviceOpen = False
        self._device.stop()
        self._device.close()

    def read(self) -> QCamera.CameraData:
        '''Read one frame from the camera.

        Uses :meth:`~picamera2.Picamera2.capture_request` for direct buffer
        access, which avoids an extra copy compared to
        :meth:`~picamera2.Picamera2.capture_array`.

        Returns
        -------
        tuple[bool, ndarray or None]
            ``(True, frame)`` on success, ``(False, None)`` on failure.
        '''
        if not self.isOpen():
            return False, None
        try:
            request = self._device.capture_request()
            frame = request.make_array('main').copy()
            metadata = request.get_metadata()
            if 'AfState' in self._controlValues and 'AfState' in metadata:
                self._controlValues['AfState'] = int(metadata['AfState'])
            self._onRequest(metadata)
            request.release()
        except Exception as ex:
            logger.warning(f'Frame read failed: {ex}')
            return False, None
        if self._gray:
            # Extract Y plane from planar YUV420: strip U/V rows and
            # any hardware stride padding beyond self.width.
            frame = frame[:self.height, :self.width]
        return True, frame


if __name__ == '__main__':  # pragma: no cover
    QPicamera.example()
