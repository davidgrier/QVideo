'''Unit tests for QPicamera.'''
import sys
import unittest
import numpy as np
from unittest.mock import MagicMock, PropertyMock, patch
from qtpy import QtWidgets

from QVideo.lib.errors import DriverError
from QVideo.tests.signals import record
from QVideo.cameras.Picamera._camera import QPicamera

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_MODULE = sys.modules['QVideo.cameras.Picamera._camera']

_FRAME_RGB = np.zeros((960, 1280, 3), dtype=np.uint8)


class MockTransform:
    '''Minimal stand-in for libcamera.Transform used in tests.'''

    def __init__(self, hflip=False, vflip=False):
        self.hflip = hflip
        self.vflip = vflip

_CAMERA_CONTROLS = {
    'AeEnable':          (False, True,      True),
    'AwbEnable':         (False, True,      True),
    'Brightness':        (-1.0,  1.0,       0.0),
    'Contrast':          (0.0,   32.0,      1.0),
    'Saturation':        (0.0,   32.0,      1.0),
    'Sharpness':         (0.0,   16.0,      1.0),
    'ExposureTime':      (100,   1000000,   10000),
    'AnalogueGain':      (1.0,   16.0,      1.0),
    'FrameDurationLimits': (33333, 120000000, (33333, 33333)),
}

_METADATA = {
    'AeEnable':      True,
    'AwbEnable':     True,
    'Brightness':    0.0,
    'Contrast':      1.0,
    'Saturation':    1.0,
    'Sharpness':     1.0,
    'ExposureTime':  10000,
    'AnalogueGain':  1.0,
    'FrameDuration': 33333,
}

_AWB_CONTROLS = {
    **_CAMERA_CONTROLS,
    'AwbMode':    (0, 7, 0),
}

_AWB_METADATA = {
    **_METADATA,
    'AwbMode': 0,
}

_COLOUR_GAINS_CONTROLS = {
    **_CAMERA_CONTROLS,
    'ColourGains': (0.0, 32.0, None),
}

_COLOUR_GAINS_METADATA = {
    **_METADATA,
    'ColourGains': (1.5, 1.8),
}

_AF_CONTROLS = {
    **_CAMERA_CONTROLS,
    'AfMode':       (0, 2, 0),
    'AfRange':      (0, 2, 0),
    'AfSpeed':      (0, 1, 0),
    'LensPosition': (0.0, 32.0, 1.0),
    'AfTrigger':    (0, 1, 0),
}

_AF_METADATA = {
    **_METADATA,
    'AfMode':       0,
    'AfRange':      0,
    'AfSpeed':      0,
    'LensPosition': 1.0,
    'AfState':      0,
}

# The sensor modes of an IMX219, twice (10 and 8 bit).
_MODES = [(640, 480), (1640, 1232), (1920, 1080), (3280, 2464)] * 2


def make_mock_device(width=1280, height=960, frame=None,
                     capture_ok=True, controls=None, metadata=None,
                     model='TestCamera'):
    '''Return a MagicMock standing in for a Picamera2 instance.'''
    if frame is None:
        frame = _FRAME_RGB.copy()
    if controls is None:
        controls = _CAMERA_CONTROLS.copy()
    if metadata is None:
        metadata = _METADATA.copy()
    device = MagicMock()
    device.camera_controls = controls
    device.camera_config = {'main': {'size': (width, height),
                                     'format': 'RGB888'}}
    device.global_camera_info.return_value = [{'Model': model}]
    device.sensor_modes = [{'size': size} for size in _MODES]
    if capture_ok:
        device.capture_array.return_value = frame.copy()
        request = MagicMock()
        request.make_array.return_value = frame.copy()
        request.get_metadata.return_value = metadata.copy()
        device.capture_request.return_value = request
    else:
        device.capture_array.side_effect = RuntimeError('no frame')
        device.capture_request.side_effect = RuntimeError('no frame')
    device.capture_metadata.return_value = metadata.copy()
    return device


def make_camera(cameraID=0, width=1280, height=960,
                capture_ok=True, controls=None, metadata=None,
                hflip=False, vflip=False):
    '''Return a QPicamera with a mocked Picamera2 device.'''
    device = make_mock_device(width=width, height=height,
                              capture_ok=capture_ok,
                              controls=controls, metadata=metadata)
    with patch.object(_MODULE, 'Picamera2', return_value=device), \
            patch.object(_MODULE, 'Transform', MockTransform):
        cam = QPicamera(cameraID=cameraID, width=width, height=height,
                        hflip=hflip, vflip=vflip)
    return cam, device


class TestAll(unittest.TestCase):

    def test_all_defined(self):
        self.assertTrue(hasattr(_MODULE, '__all__'))

    def test_all_contains_qpicamera(self):
        self.assertIn('QPicamera', _MODULE.__all__)


class TestInit(unittest.TestCase):

    def test_opens_on_init(self):
        cam, _ = make_camera()
        self.assertTrue(cam.isOpen())
        cam.close()

    def test_default_camera_id(self):
        cam, _ = make_camera()
        self.assertEqual(cam._cameraID, 0)
        cam.close()

    def test_custom_camera_id(self):
        cam, _ = make_camera(cameraID=1)
        self.assertEqual(cam._cameraID, 1)
        cam.close()

    def test_picamera2_called_with_camera_num(self):
        device = make_mock_device()
        with patch.object(
                _MODULE, 'Picamera2', return_value=device) as mock_cls:
            cam = QPicamera(cameraID=2)
        mock_cls.assert_called_once_with(camera_num=2)
        cam.close()

    def test_default_width(self):
        cam, _ = make_camera()
        self.assertEqual(cam.width, 1280)
        cam.close()

    def test_default_height(self):
        cam, _ = make_camera()
        self.assertEqual(cam.height, 960)
        cam.close()

    def test_configure_called_with_bgr888(self):
        cam, device = make_camera()
        config_args = device.create_preview_configuration.call_args
        main = config_args.kwargs.get('main', config_args[1].get('main'))
        self.assertEqual(main['format'], 'BGR888')
        cam.close()

    def test_model_name_read_from_global_camera_info(self):
        cam, _ = make_camera()
        self.assertEqual(cam.model_name, 'TestCamera')
        cam.close()

    def test_model_name_unknown_sensor_uses_sensor_name(self):
        device = make_mock_device(model='imx999')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.assertEqual(cam.model_name, 'imx999')
        cam.close()

    def test_model_name_known_sensor_uses_friendly_name(self):
        device = make_mock_device(model='imx219')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.assertEqual(cam.model_name, 'RPi Camera Module 2')
        cam.close()

    def test_model_name_all_known_sensors(self):
        expected = {
            'ov5647': 'RPi Camera Module 1',
            'imx219': 'RPi Camera Module 2',
            'imx708': 'RPi Camera Module 3',
            'imx477': 'RPi HQ Camera',
            'imx296': 'RPi Global Shutter Camera',
            'imx500': 'RPi AI Camera',
        }
        for sensor, friendly in expected.items():
            with self.subTest(sensor=sensor):
                device = make_mock_device(model=sensor)
                with patch.object(_MODULE, 'Picamera2', return_value=device), \
                        patch.object(_MODULE, 'Transform', MockTransform):
                    cam = QPicamera()
                self.assertEqual(cam.model_name, friendly)
                cam.close()

    def test_model_name_none_when_global_camera_info_raises(self):
        device = make_mock_device()
        device.global_camera_info.side_effect = RuntimeError('no info')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.assertIsNone(cam.model_name)
        cam.close()

    def test_the_reason_is_logged_when_the_model_cannot_be_read(self):
        device = make_mock_device()
        device.global_camera_info.side_effect = RuntimeError('no info')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            with self.assertLogs(_MODULE.__name__, 'DEBUG') as logs:
                cam = QPicamera()
        self.assertTrue(any('no info' in line for line in logs.output))
        cam.close()


class TestInitializationFailure(unittest.TestCase):

    def test_picamera2_none_returns_closed(self):
        with patch.object(_MODULE, 'Picamera2', None):
            cam = QPicamera()
        self.assertFalse(cam.isOpen())

    def test_picamera2_constructor_error_returns_closed(self):
        with patch.object(
                _MODULE, 'Picamera2', side_effect=RuntimeError('no cam')):
            cam = QPicamera()
        self.assertFalse(cam.isOpen())

    def test_no_frame_returns_closed(self):
        cam, _ = make_camera(capture_ok=False)
        self.assertFalse(cam.isOpen())

    def test_no_frame_releases_the_device(self):
        _, device = make_camera(capture_ok=False)
        device.stop.assert_called_once()
        device.close.assert_called_once()

    def test_a_configuration_failure_releases_the_device(self):
        device = make_mock_device()
        device.configure.side_effect = RuntimeError('bad configuration')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.assertFalse(cam.isOpen())
        device.close.assert_called_once()

    def test_a_failing_release_does_not_hide_the_failure(self):
        device = make_mock_device()
        device.configure.side_effect = RuntimeError('bad configuration')
        device.stop.side_effect = RuntimeError('not running')
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.assertFalse(cam.isOpen())


class TestProperties(unittest.TestCase):

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_width_registered(self):
        self.assertIn('width', self.cam.properties)

    def test_height_registered(self):
        self.assertIn('height', self.cam.properties)

    def test_color_registered(self):
        self.assertIn('color', self.cam.properties)

    def test_color_is_true(self):
        self.assertTrue(self.cam.color)

    def test_color_is_settable(self):
        self.assertIsNotNone(self.cam.properties['color']['setter'])

    def test_brightness_registered(self):
        self.assertIn('Brightness', self.cam.properties)

    def test_contrast_registered(self):
        self.assertIn('Contrast', self.cam.properties)

    def test_saturation_registered(self):
        self.assertIn('Saturation', self.cam.properties)

    def test_sharpness_registered(self):
        self.assertIn('Sharpness', self.cam.properties)

    def test_exposure_registered(self):
        self.assertIn('ExposureTime', self.cam.properties)

    def test_analogue_gain_registered(self):
        self.assertIn('AnalogueGain', self.cam.properties)

    def test_ae_enable_registered(self):
        self.assertIn('AeEnable', self.cam.properties)

    def test_awb_enable_registered(self):
        self.assertIn('AwbEnable', self.cam.properties)

    def test_brightness_initial_value(self):
        self.assertEqual(self.cam.Brightness, 0.0)

    def test_exposure_initial_value(self):
        self.assertEqual(self.cam.ExposureTime, 10000)

    def test_ae_enable_initial_value(self):
        self.assertIsInstance(self.cam.AeEnable, bool)
        self.assertTrue(self.cam.AeEnable)

    def test_float_control_has_minimum(self):
        spec = self.cam.properties['Brightness']
        self.assertIn('minimum', spec)

    def test_float_control_has_maximum(self):
        spec = self.cam.properties['Brightness']
        self.assertIn('maximum', spec)

    def test_float_control_minimum_value(self):
        self.assertEqual(self.cam.properties['Brightness']['minimum'], -1.0)

    def test_float_control_maximum_value(self):
        self.assertEqual(self.cam.properties['Brightness']['maximum'], 1.0)

    def test_bool_control_has_no_minimum(self):
        spec = self.cam.properties['AeEnable']
        self.assertNotIn('minimum', spec)

    def test_bool_control_has_no_maximum(self):
        spec = self.cam.properties['AeEnable']
        self.assertNotIn('maximum', spec)

    def test_unknown_control_not_registered(self):
        self.assertNotIn('NoSuchControl', self.cam.properties)

    def test_missing_control_skipped(self):
        controls = {k: v for k, v in _CAMERA_CONTROLS.items()
                    if k != 'Sharpness'}
        cam, _ = make_camera(controls=controls)
        self.assertNotIn('Sharpness', cam.properties)
        cam.close()


class TestSetControl(unittest.TestCase):

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_set_control_calls_set_controls(self):
        self.cam.set('Brightness', 0.5)
        self.device.set_controls.assert_called_with({'Brightness': 0.5})

    def test_set_control_updates_cache(self):
        self.cam.set('Brightness', 0.5)
        self.assertEqual(self.cam.Brightness, 0.5)

    def test_set_exposure_value(self):
        self.cam.set('ExposureTime', 20000)
        self.device.set_controls.assert_called_with({'ExposureTime': 20000})


class TestLimits(unittest.TestCase):

    def test_both_limits(self):
        self.assertEqual(QPicamera._limits(1, 9),
                         {'minimum': 1, 'maximum': 9})

    def test_a_missing_limit_is_left_out(self):
        self.assertEqual(QPicamera._limits(None, 9), {'maximum': 9})
        self.assertEqual(QPicamera._limits(1, None), {'minimum': 1})
        self.assertEqual(QPicamera._limits(None, None), {})


class TestResolution(unittest.TestCase):
    '''The sensor modes are offered as a ``resolution`` dropdown.'''

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_limits_are_the_unique_modes_and_the_requested_size(self):
        self.assertEqual(
            self.cam.properties['resolution'].choices,
            ['640×480', '1280×960', '1640×1232', '1920×1080',
             '3280×2464'])

    def test_getter_names_the_current_size(self):
        self.assertEqual(self.cam.get('resolution'), '1280×960')

    def test_getter_names_the_nearest_size(self):
        self.device.camera_config['main']['size'] = (1300, 1000)
        self.assertEqual(self.cam.get('resolution'), '1280×960')

    def test_width_and_height_are_hidden(self):
        self.assertTrue(self.cam.properties['width'].hidden)
        self.assertTrue(self.cam.properties['height'].hidden)

    def test_set_restarts_the_stream_at_the_size(self):
        self.device.reset_mock()
        self.cam.set('resolution', '640×480')
        self.device.stop.assert_called_once()
        kwargs = self.device.create_preview_configuration.call_args.kwargs
        self.assertEqual(kwargs['main']['size'], (640, 480))
        self.device.start.assert_called_once()
        self.assertEqual((self.cam._width, self.cam._height), (640, 480))

    def test_set_announces_the_shape(self):
        self.device.camera_config['main']['size'] = (1280, 960)

        def configure(config):
            self.device.camera_config['main']['size'] = (640, 480)

        self.device.configure.side_effect = configure
        shapes = record(self.cam.shapeChanged)
        self.cam.set('resolution', '640×480')
        self.assertEqual(len(shapes), 1)

    def test_no_modes_no_property(self):
        device = make_mock_device()
        device.sensor_modes = []
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.addCleanup(cam.close)
        self.assertNotIn('resolution', cam.properties)
        self.assertFalse(cam.properties['width'].hidden)

    def test_unreadable_modes_no_property(self):
        device = make_mock_device()
        type(device).sensor_modes = PropertyMock(
            side_effect=RuntimeError('running'))
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', MockTransform):
            cam = QPicamera()
        self.addCleanup(cam.close)
        self.assertNotIn('resolution', cam.properties)


class TestReconfigure(unittest.TestCase):
    '''_reconfigure() is still used by _setColor; width/height now only
    update stored config for the next _initialize().'''

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_set_width_stores_config(self):
        self.cam.set('width', 640)
        self.assertEqual(self.cam._width, 640)

    def test_set_width_does_not_call_stop(self):
        self.device.reset_mock()
        self.cam.set('width', 640)
        self.device.stop.assert_not_called()

    def test_set_height_stores_config(self):
        self.cam.set('height', 480)
        self.assertEqual(self.cam._height, 480)

    def test_set_height_does_not_call_stop(self):
        self.device.reset_mock()
        self.cam.set('height', 480)
        self.device.stop.assert_not_called()

    def test_reconfigure_reapplies_controls(self):
        '''_reconfigure() (called by _setColor) re-applies cached controls.'''
        self.cam.set('Brightness', 0.3)
        self.device.reset_mock()
        self.cam._reconfigure()
        self.device.set_controls.assert_called()

    def test_reconfigure_uses_bgr888_format(self):
        '''_reconfigure() preserves the current pixel format.'''
        self.device.reset_mock()
        self.cam._reconfigure()
        config_args = self.device.create_preview_configuration.call_args
        main = config_args.kwargs.get('main', config_args[1].get('main'))
        self.assertEqual(main['format'], 'BGR888')


class TestRead(unittest.TestCase):

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_read_returns_true_on_success(self):
        ok, _ = self.cam.read()
        self.assertTrue(ok)

    def test_read_returns_rgb_frame(self):
        _, frame = self.cam.read()
        self.assertIsNotNone(frame)
        self.assertEqual(frame.ndim, 3)
        self.assertEqual(frame.shape[2], 3)

    def test_read_uses_capture_request(self):
        self.cam.read()
        self.device.capture_request.assert_called()

    def test_read_calls_make_array_on_request(self):
        self.cam.read()
        request = self.device.capture_request.return_value
        request.make_array.assert_called_with('main')

    def test_read_releases_request(self):
        self.cam.read()
        request = self.device.capture_request.return_value
        request.release.assert_called()

    def test_read_returns_false_when_closed(self):
        self.cam.close()
        ok, frame = self.cam.read()
        self.assertFalse(ok)
        self.assertIsNone(frame)

    def test_read_returns_false_on_capture_error(self):
        self.device.capture_request.side_effect = RuntimeError('error')
        ok, frame = self.cam.read()
        self.assertFalse(ok)
        self.assertIsNone(frame)


class TestFrameRate(unittest.TestCase):

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_fps_registered(self):
        self.assertIn('fps', self.cam.properties)

    def test_fps_initial_value(self):
        self.assertAlmostEqual(self.cam.fps, 1_000_000 / 33333, places=1)

    def test_fps_maximum(self):
        spec = self.cam.properties['fps']
        self.assertAlmostEqual(spec['maximum'], 1_000_000 / 33333, places=1)

    def test_fps_minimum(self):
        spec = self.cam.properties['fps']
        self.assertAlmostEqual(
            spec['minimum'], 1_000_000 / 120000000, places=4)

    def test_set_fps_calls_set_controls(self):
        self.cam.set('fps', 15.0)
        duration = int(1_000_000 / 15.0)
        self.device.set_controls.assert_called_with(
            {'FrameDurationLimits': (duration, duration)})

    def test_set_fps_updates_cached_value(self):
        self.cam.set('fps', 15.0)
        self.assertAlmostEqual(self.cam.fps, 15.0, places=1)

    def test_fps_not_registered_without_control(self):
        controls = {k: v for k, v in _CAMERA_CONTROLS.items()
                    if k != 'FrameDurationLimits'}
        cam, _ = make_camera(controls=controls)
        self.assertNotIn('fps', cam.properties)
        cam.close()

    def test_fps_stored_when_device_closed(self):
        '''set('fps') while device is closed stores to _controlValues only.'''
        self.cam._deviceOpen = False
        self.device.reset_mock()
        self.cam.set('fps', 15.0)
        duration = int(1_000_000 / 15.0)
        self.assertEqual(self.cam._controlValues['FrameDurationLimits'],
                         (duration, duration))
        self.device.set_controls.assert_not_called()

    def test_fps_reapplied_on_reinitialize(self):
        '''Controls stored before restart are re-applied by _initialize().'''
        self.cam._deviceOpen = False
        self.cam.set('fps', 15.0)
        self.device.reset_mock()
        # Simulate restart: _initialize() is called by the context manager
        # when QVideoSource restarts.  Patch Picamera2 so it returns the
        # same mock device, then verify the pending fps is re-applied.
        with patch.object(_MODULE, 'Picamera2', return_value=self.device):
            self.cam._initialize()
        duration = int(1_000_000 / 15.0)
        applied = [c.args[0] for c in self.device.set_controls.call_args_list]
        self.assertTrue(
            any(c.get('FrameDurationLimits') == (duration, duration)
                for c in applied),
            msg='FrameDurationLimits not re-applied after reinitialize')


class TestDeinitialize(unittest.TestCase):

    def test_close_calls_stop(self):
        cam, device = make_camera()
        cam.close()
        device.stop.assert_called()

    def test_close_calls_device_close(self):
        cam, device = make_camera()
        cam.close()
        device.close.assert_called()

    def test_camera_not_open_after_close(self):
        cam, _ = make_camera()
        cam.close()
        self.assertFalse(cam.isOpen())





class TestFocus(unittest.TestCase):
    '''Focus-control tests for cameras that report AfTrigger.'''

    def setUp(self):
        self.cam, self.device = make_camera(
            controls=_AF_CONTROLS, metadata=_AF_METADATA)

    def tearDown(self):
        self.cam.close()

    def test_af_mode_registered(self):
        self.assertIn('AfMode', self.cam.properties)

    def test_af_range_registered(self):
        self.assertIn('AfRange', self.cam.properties)

    def test_af_speed_registered(self):
        self.assertIn('AfSpeed', self.cam.properties)

    def test_lens_position_registered(self):
        self.assertIn('LensPosition', self.cam.properties)

    def test_af_state_registered(self):
        self.assertIn('AfState', self.cam.properties)

    def test_autofocus_method_registered(self):
        self.assertIn('autofocus', self.cam.methods)

    def test_af_state_is_read_only(self):
        self.assertIsNone(self.cam.properties['AfState']['setter'])

    def test_af_state_initial_value(self):
        self.assertEqual(self.cam.AfState, 0)

    def test_lens_position_has_minimum(self):
        self.assertIn('minimum', self.cam.properties['LensPosition'])

    def test_lens_position_has_maximum(self):
        self.assertIn('maximum', self.cam.properties['LensPosition'])

    def test_lens_position_range(self):
        spec = self.cam.properties['LensPosition']
        self.assertEqual(spec['minimum'], 0.0)
        self.assertEqual(spec['maximum'], 32.0)

    def test_autofocus_sends_trigger(self):
        self.device.reset_mock()
        self.cam.execute('autofocus')
        self.device.set_controls.assert_called_with({'AfTrigger': 0})

    def test_autofocus_skipped_when_closed(self):
        self.cam._deviceOpen = False
        self.device.reset_mock()
        self.cam.execute('autofocus')
        self.device.set_controls.assert_not_called()

    def test_read_updates_af_state(self):
        request = self.device.capture_request.return_value
        request.get_metadata.return_value = {'AfState': 2}
        self.cam.read()
        self.assertEqual(self.cam.AfState, 2)

    def test_read_ignores_missing_af_state_in_metadata(self):
        request = self.device.capture_request.return_value
        request.get_metadata.return_value = {}
        self.cam.read()
        self.assertEqual(self.cam.AfState, 0)


class TestFocusAbsent(unittest.TestCase):
    '''Cameras without AfTrigger must not register focus properties.'''

    def setUp(self):
        self.cam, _ = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_af_state_not_registered(self):
        self.assertNotIn('AfState', self.cam.properties)

    def test_autofocus_not_registered(self):
        self.assertNotIn('autofocus', self.cam.methods)

    def test_af_mode_not_registered(self):
        self.assertNotIn('AfMode', self.cam.properties)

    def test_lens_position_not_registered(self):
        self.assertNotIn('LensPosition', self.cam.properties)


class TestAwbMode(unittest.TestCase):
    '''AwbMode is registered when the camera reports it in camera_controls.'''

    def setUp(self):
        self.cam, self.device = make_camera(
            controls=_AWB_CONTROLS, metadata=_AWB_METADATA)

    def tearDown(self):
        self.cam.close()

    def test_awb_mode_registered(self):
        self.assertIn('AwbMode', self.cam.properties)

    def test_awb_mode_initial_value(self):
        self.assertEqual(self.cam.AwbMode, 0)

    def test_awb_mode_has_minimum(self):
        self.assertIn('minimum', self.cam.properties['AwbMode'])

    def test_awb_mode_has_maximum(self):
        self.assertIn('maximum', self.cam.properties['AwbMode'])

    def test_awb_mode_minimum_value(self):
        self.assertEqual(self.cam.properties['AwbMode']['minimum'], 0)

    def test_awb_mode_maximum_value(self):
        self.assertEqual(self.cam.properties['AwbMode']['maximum'], 7)

    def test_awb_mode_is_settable(self):
        self.assertIsNotNone(self.cam.properties['AwbMode']['setter'])

    def test_set_awb_mode_calls_set_controls(self):
        self.cam.set('AwbMode', 5)
        self.device.set_controls.assert_called_with({'AwbMode': 5})

    def test_set_awb_mode_updates_cache(self):
        self.cam.set('AwbMode', 5)
        self.assertEqual(self.cam.AwbMode, 5)

    def test_awb_mode_not_registered_without_control(self):
        cam, _ = make_camera()
        self.assertNotIn('AwbMode', cam.properties)
        cam.close()


class TestColourGains(unittest.TestCase):
    '''ColourGainR and ColourGainB are registered when ColourGains is
    reported in camera_controls.'''

    def setUp(self):
        self.cam, self.device = make_camera(
            controls=_COLOUR_GAINS_CONTROLS,
            metadata=_COLOUR_GAINS_METADATA)

    def tearDown(self):
        self.cam.close()

    def test_colour_gain_r_registered(self):
        self.assertIn('ColourGainR', self.cam.properties)

    def test_colour_gain_b_registered(self):
        self.assertIn('ColourGainB', self.cam.properties)

    def test_colour_gain_r_initial_value(self):
        self.assertAlmostEqual(self.cam.ColourGainR, 1.5)

    def test_colour_gain_b_initial_value(self):
        self.assertAlmostEqual(self.cam.ColourGainB, 1.8)

    def test_colour_gain_r_has_minimum(self):
        self.assertIn('minimum', self.cam.properties['ColourGainR'])

    def test_colour_gain_r_has_maximum(self):
        self.assertIn('maximum', self.cam.properties['ColourGainR'])

    def test_colour_gain_r_minimum_value(self):
        self.assertEqual(self.cam.properties['ColourGainR']['minimum'], 0.0)

    def test_colour_gain_r_maximum_value(self):
        self.assertEqual(self.cam.properties['ColourGainR']['maximum'], 32.0)

    def test_colour_gain_b_minimum_value(self):
        self.assertEqual(self.cam.properties['ColourGainB']['minimum'], 0.0)

    def test_colour_gain_b_maximum_value(self):
        self.assertEqual(self.cam.properties['ColourGainB']['maximum'], 32.0)

    def test_colour_gain_r_is_settable(self):
        self.assertIsNotNone(self.cam.properties['ColourGainR']['setter'])

    def test_colour_gain_b_is_settable(self):
        self.assertIsNotNone(self.cam.properties['ColourGainB']['setter'])

    def test_set_colour_gain_r_sends_both_gains(self):
        self.cam.set('ColourGainR', 2.0)
        self.device.set_controls.assert_called_with(
            {'ColourGains': (2.0, 1.8)})

    def test_set_colour_gain_b_sends_both_gains(self):
        self.cam.set('ColourGainB', 2.2)
        self.device.set_controls.assert_called_with(
            {'ColourGains': (1.5, 2.2)})

    def test_set_colour_gain_r_preserves_b(self):
        self.cam.set('ColourGainR', 2.0)
        self.assertAlmostEqual(self.cam.ColourGainB, 1.8)

    def test_set_colour_gain_b_preserves_r(self):
        self.cam.set('ColourGainB', 2.2)
        self.assertAlmostEqual(self.cam.ColourGainR, 1.5)

    def test_colour_gains_absent_without_control(self):
        cam, _ = make_camera()
        self.assertNotIn('ColourGainR', cam.properties)
        self.assertNotIn('ColourGainB', cam.properties)
        cam.close()

    def test_colour_gains_fallback_when_not_in_metadata(self):
        controls = _COLOUR_GAINS_CONTROLS.copy()
        metadata = {k: v for k, v in _METADATA.items()}
        cam, _ = make_camera(controls=controls, metadata=metadata)
        self.assertAlmostEqual(cam.ColourGainR, 1.0)
        self.assertAlmostEqual(cam.ColourGainB, 1.0)
        cam.close()


class TestFlip(unittest.TestCase):
    '''Mirror and flip properties with Transform available.'''

    def setUp(self):
        self.cam, self.device = make_camera()

    def tearDown(self):
        self.cam.close()

    def test_hflip_default_false(self):
        self.assertFalse(self.cam.hflip)

    def test_vflip_default_false(self):
        self.assertFalse(self.cam.vflip)

    def test_hflip_registered(self):
        self.assertIn('hflip', self.cam.properties)

    def test_vflip_registered(self):
        self.assertIn('vflip', self.cam.properties)

    def test_hflip_is_settable(self):
        self.assertIsNotNone(self.cam.properties['hflip']['setter'])

    def test_vflip_is_settable(self):
        self.assertIsNotNone(self.cam.properties['vflip']['setter'])

    def test_hflip_constructor_kwarg(self):
        cam, _ = make_camera(hflip=True)
        self.assertTrue(cam.hflip)
        cam.close()

    def test_vflip_constructor_kwarg(self):
        cam, _ = make_camera(vflip=True)
        self.assertTrue(cam.vflip)
        cam.close()

    def test_set_hflip_updates_value(self):
        self.cam.set('hflip', True)
        self.assertTrue(self.cam.hflip)

    def test_set_vflip_updates_value(self):
        self.cam.set('vflip', True)
        self.assertTrue(self.cam.vflip)

    def test_set_hflip_calls_reconfigure(self):
        self.device.reset_mock()
        self.cam.set('hflip', True)
        self.device.stop.assert_called()

    def test_set_vflip_calls_reconfigure(self):
        self.device.reset_mock()
        self.cam.set('vflip', True)
        self.device.stop.assert_called()

    def test_hflip_transform_passed_to_configure(self):
        with patch.object(_MODULE, 'Transform', MockTransform):
            self.cam.set('hflip', True)
        call_kwargs = self.device.create_preview_configuration.call_args.kwargs
        t = call_kwargs.get('transform')
        self.assertIsNotNone(t)
        self.assertTrue(t.hflip)
        self.assertFalse(t.vflip)

    def test_vflip_transform_passed_to_configure(self):
        with patch.object(_MODULE, 'Transform', MockTransform):
            self.cam.set('vflip', True)
        call_kwargs = self.device.create_preview_configuration.call_args.kwargs
        t = call_kwargs.get('transform')
        self.assertIsNotNone(t)
        self.assertFalse(t.hflip)
        self.assertTrue(t.vflip)

    def test_hflip_does_not_emit_shape_changed(self):
        from qtpy import QtTest
        spy = record(self.cam.shapeChanged)
        self.cam.set('hflip', True)
        self.assertEqual(len(spy), 0)

    def test_vflip_does_not_emit_shape_changed(self):
        from qtpy import QtTest
        spy = record(self.cam.shapeChanged)
        self.cam.set('vflip', True)
        self.assertEqual(len(spy), 0)


class TestFlipTransformAbsent(unittest.TestCase):
    '''hflip/vflip properties must still register when Transform is None.'''

    def setUp(self):
        device = make_mock_device()
        with patch.object(_MODULE, 'Picamera2', return_value=device), \
                patch.object(_MODULE, 'Transform', None):
            self.cam = QPicamera()
        self.device = device

    def tearDown(self):
        self.cam.close()

    def test_hflip_registered_without_transform(self):
        self.assertIn('hflip', self.cam.properties)

    def test_vflip_registered_without_transform(self):
        self.assertIn('vflip', self.cam.properties)

    def test_configure_called_without_transform_kwarg(self):
        call_kwargs = self.device.create_preview_configuration.call_args.kwargs
        self.assertNotIn('transform', call_kwargs)

    def test_set_hflip_does_not_crash(self):
        with patch.object(_MODULE, 'Transform', None):
            self.cam.set('hflip', True)
        self.assertTrue(self.cam.hflip)

    def test_set_vflip_does_not_crash(self):
        with patch.object(_MODULE, 'Transform', None):
            self.cam.set('vflip', True)
        self.assertTrue(self.cam.vflip)


class TestPrecheck(unittest.TestCase):

    def test_a_missing_library_is_named_before_the_camera_is_made(self):
        with patch.object(_MODULE, 'Picamera2', None), \
                self.assertRaisesRegex(DriverError, 'picamera2'):
            QPicamera.precheck()

    def test_with_the_library_there_is_nothing_to_say(self):
        with patch.object(_MODULE, 'Picamera2', MagicMock()):
            QPicamera.precheck()


if __name__ == '__main__':
    unittest.main()
