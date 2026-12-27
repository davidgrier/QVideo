'''Unit tests for QCamera.'''
import threading
import time
import unittest
import numpy as np
from unittest.mock import MagicMock, PropertyMock, patch
from qtpy import QtCore, QtWidgets
from QVideo.tests.signals import record
from QVideo.lib._fairlock import FairRLock
from QVideo.lib.qcamera import QCamera, PropertySpec


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _FakeCamera(QCamera):
    '''Minimal concrete QCamera for testing.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._width = 640
        self._height = 480
        self._fps = 30.
        self._initialize_called = 0
        self._deinitialize_called = 0
        self._method_called = False

        # The setters store the value: set() announces the new shape.
        self.registerProperty('width', ptype=int)
        self.registerProperty('height', ptype=int)
        self.registerProperty('fps', ptype=float)
        self.registerProperty('color', getter=lambda: False, setter=None, ptype=bool)
        self.registerMethod('calibrate', self.calibrate)

    def _initialize(self, *args, **kwargs) -> bool:
        self._initialize_called += 1
        return True

    def _deinitialize(self) -> None:
        self._deinitialize_called += 1

    def read(self) -> QCamera.CameraData:
        frame = np.zeros((self._height, self._width), dtype=np.uint8)
        return True, frame

    def calibrate(self) -> None:
        self._method_called = True


def make_camera() -> _FakeCamera:
    return _FakeCamera()


def open_camera() -> _FakeCamera:
    '''A camera that is open, as it must be to answer get, set and read.'''
    return make_camera().open()


class TestChooserHooks(unittest.TestCase):
    '''What the chooser may ask of a camera class.'''

    def test_a_class_accepts_everything_by_default(self):
        self.assertIsNone(_FakeCamera.precheck())

    def test_a_class_lists_no_devices_by_default(self):
        self.assertEqual(_FakeCamera.deviceNames(), {})


class TestInit(unittest.TestCase):

    def test_name_is_class_name(self):
        cam = make_camera()
        self.assertEqual(cam.name, '_FakeCamera')

    def test_model_name_default_none(self):
        cam = make_camera()
        self.assertIsNone(cam.model_name)

    def test_model_name_reflects_model_name(self):
        cam = make_camera()
        cam._modelName = 'MyCamera'
        self.assertEqual(cam.model_name, 'MyCamera')

    def test_modelName_is_the_same_name_in_camel_case(self):
        cam = make_camera()
        self.assertIsNone(cam.modelName)
        cam._modelName = 'MyCamera'
        self.assertEqual(cam.modelName, 'MyCamera')
        self.assertEqual(cam.modelName, cam.model_name)

    def test_initially_closed(self):
        cam = make_camera()
        self.assertFalse(cam.isOpen())

    def test_has_mutex(self):
        cam = make_camera()
        self.assertIsInstance(cam._mutex, FairRLock)



class TestOpen(unittest.TestCase):

    def test_open_returns_self(self):
        cam = make_camera()
        self.assertIs(cam.open(), cam)

    def test_open_sets_isopen(self):
        cam = make_camera()
        cam.open()
        self.assertTrue(cam.isOpen())

    def test_open_calls_initialize(self):
        cam = make_camera()
        cam.open()
        self.assertEqual(cam._initialize_called, 1)

    def test_open_is_idempotent(self):
        cam = make_camera()
        cam.open()
        cam.open()
        self.assertEqual(cam._initialize_called, 1)

    def test_open_returns_self_on_failure(self):
        cam = make_camera()
        with patch.object(cam, '_initialize', return_value=False):
            with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
                result = cam.open()
        self.assertIs(result, cam)

    def test_open_logs_warning_on_failure(self):
        cam = make_camera()
        with patch.object(cam, '_initialize', return_value=False):
            with self.assertLogs('QVideo.lib.qcamera', level='WARNING') as cm:
                cam.open()
        self.assertTrue(any('initialization failed' in line for line in cm.output))

    def test_open_leaves_closed_on_failure(self):
        cam = make_camera()
        with patch.object(cam, '_initialize', return_value=False):
            with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
                cam.open()
        self.assertFalse(cam.isOpen())


class TestClose(unittest.TestCase):

    def test_close_clears_isopen(self):
        cam = make_camera()
        cam.open()
        cam.close()
        self.assertFalse(cam.isOpen())

    def test_close_calls_deinitialize(self):
        cam = make_camera()
        cam.open()
        cam.close()
        self.assertEqual(cam._deinitialize_called, 1)

    def test_close_is_idempotent(self):
        cam = make_camera()
        cam.open()
        cam.close()
        cam.close()
        self.assertEqual(cam._deinitialize_called, 1)

    def test_close_when_never_opened(self):
        cam = make_camera()
        try:
            cam.close()
        except Exception as e:
            self.fail(f'close() on unopened camera raised {e}')

    def test_a_close_that_raises_leaves_the_camera_open_to_try_again(self):
        cam = make_camera()
        cam.open()
        with patch.object(cam, '_deinitialize',
                          side_effect=RuntimeError('driver says no')):
            with self.assertRaises(RuntimeError):
                cam.close()
        self.assertTrue(cam.isOpen())
        cam.close()                     # the driver is willing this time
        self.assertFalse(cam.isOpen())
        self.assertEqual(cam._deinitialize_called, 1)


class TestContextManager(unittest.TestCase):

    def test_enter_opens_camera(self):
        cam = make_camera()
        with cam:
            self.assertTrue(cam.isOpen())

    def test_exit_closes_camera(self):
        cam = make_camera()
        with cam:
            pass
        self.assertFalse(cam.isOpen())

    def test_can_reopen_after_context(self):
        cam = make_camera()
        with cam:
            pass
        with cam:
            self.assertTrue(cam.isOpen())


class TestPropertySpec(unittest.TestCase):

    def spec(self, **meta):
        return PropertySpec(lambda: 1., lambda v: None, float, **meta)

    def test_the_fields_are_attributes(self):
        spec = self.spec(minimum=0., maximum=9., step=.5, choices=['a'],
                         unit='mm', hidden=True)
        self.assertEqual((spec.minimum, spec.maximum, spec.step),
                         (0., 9., .5))
        self.assertEqual(spec.choices, ['a'])
        self.assertEqual(spec.unit, 'mm')
        self.assertTrue(spec.hidden)
        self.assertIs(spec.ptype, float)

    def test_a_field_that_was_not_given_has_a_default(self):
        spec = self.spec()
        self.assertIsNone(spec.minimum)
        self.assertIsNone(spec.choices)
        self.assertFalse(spec.hidden)

    def test_other_metadata_is_kept(self):
        spec = self.spec(node='Gain')
        self.assertEqual(spec.extra, {'node': 'Gain'})
        self.assertEqual(spec['node'], 'Gain')

    def test_limits_is_the_old_name_of_choices(self):
        with self.assertWarns(DeprecationWarning):
            spec = self.spec(limits=['a'])
        self.assertEqual(spec.choices, ['a'])
        self.assertEqual(spec.meta, {'choices': ['a']})
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(spec.limits, ['a'])
        with self.assertWarns(DeprecationWarning):
            self.assertEqual(spec['limits'], ['a'])
        with self.assertWarns(DeprecationWarning):
            spec['limits'] = ['b']
        self.assertEqual(spec.choices, ['b'])

    def test_the_warning_names_the_line_that_registers(self):
        camera = _FakeCamera()
        with self.assertWarns(DeprecationWarning) as caught:
            camera.registerProperty('mode', getter=lambda: 'a', setter=None,
                                    ptype=str, limits=['a'])
        self.assertEqual(caught.filename, __file__)

    def test_meta_has_only_what_was_given(self):
        self.assertEqual(self.spec().meta, {})
        self.assertEqual(self.spec(minimum=0., hidden=True, unit='mm').meta,
                         {'minimum': 0., 'hidden': True, 'unit': 'mm'})

    def test_it_reads_like_the_dict_that_it_replaces(self):
        spec = self.spec(minimum=0.)
        self.assertEqual(spec['getter'](), 1.)
        self.assertIs(spec['ptype'], float)
        self.assertEqual(spec.get('minimum'), 0.)
        self.assertIsNone(spec.get('maximum'))
        self.assertIn('minimum', spec)
        self.assertNotIn('maximum', spec)
        self.assertEqual(set(spec), {'getter', 'setter', 'ptype', 'minimum'})
        with self.assertRaises(KeyError):
            spec['maximum']

    def test_it_can_be_written_like_the_dict_that_it_replaces(self):
        spec = self.spec()
        spec['hidden'] = True
        spec['maximum'] = 5.
        spec['getter'] = lambda: 2.
        self.assertTrue(spec.hidden)
        self.assertEqual(spec.maximum, 5.)
        self.assertEqual(spec.getter(), 2.)
        del spec['maximum']
        self.assertIsNone(spec.maximum)
        with self.assertRaises(KeyError):
            del spec['nonsense']

    def test_registerProperty_makes_one(self):
        camera = _FakeCamera()
        camera.registerProperty('gain', ptype=float, minimum=0.)
        self.assertIsInstance(camera.properties['gain'], PropertySpec)
        self.assertEqual(camera.properties['gain'].minimum, 0.)

    def test_the_description_is_readable(self):
        self.assertIn('ptype=float', repr(self.spec(minimum=0.)))


class TestRegistration(unittest.TestCase):

    def test_properties_returns_list(self):
        cam = open_camera()
        self.assertIsInstance(cam.properties, dict)

    def test_registered_properties_present(self):
        cam = open_camera()
        for name in ('width', 'height', 'fps', 'color'):
            self.assertIn(name, cam.properties)

    def test_methods_returns_list(self):
        cam = open_camera()
        self.assertIsInstance(cam.methods, list)

    def test_registered_method_present(self):
        cam = open_camera()
        self.assertIn('calibrate', cam.methods)

    def test_auto_getter_reads_backing_attribute(self):
        cam = open_camera()
        cam._fps = 60.
        self.assertEqual(cam.get('fps'), 60.)

    def test_auto_setter_writes_backing_attribute(self):
        cam = open_camera()
        cam.set('fps', 24.)
        self.assertAlmostEqual(cam._fps, 24.)

    def test_auto_setter_coerces_to_ptype(self):
        cam = open_camera()
        cam.set('width', 320.9)   # float passed, ptype=int
        self.assertIsInstance(cam._width, int)
        self.assertEqual(cam._width, 320)

    def test_explicit_setter_none_is_read_only(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
            cam.set('color', True)
        self.assertFalse(cam.color)

    def test_subclass_inherits_and_extends_registrations(self):
        class _ExtendedCamera(_FakeCamera):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self._gain = 0
                self.registerProperty('gain',
                                      getter=lambda: self._gain,
                                      setter=lambda v: setattr(self, '_gain', int(v)),
                                      ptype=int)
        cam = _ExtendedCamera().open()
        self.assertIn('gain', cam.properties)
        self.assertIn('width', cam.properties)


class TestGetattr(unittest.TestCase):

    def test_registered_property_accessible_as_attribute(self):
        cam = open_camera()
        self.assertEqual(cam.width, 640)

    def test_registered_property_attribute_updates_with_setter(self):
        cam = open_camera()
        cam.set('width', 320)
        self.assertEqual(cam.width, 320)

    def test_unregistered_attribute_raises(self):
        cam = open_camera()
        with self.assertRaises(AttributeError):
            _ = cam.nonexistent


class TestSetattr(unittest.TestCase):

    def test_attribute_assignment_calls_setter(self):
        cam = open_camera()
        cam.fps = 60.
        self.assertAlmostEqual(cam.fps, 60.)

    def test_attribute_assignment_routes_through_registered_setter(self):
        cam = open_camera()
        cam.width = 320
        self.assertEqual(cam.width, 320)

    def test_attribute_assignment_coerces_to_ptype(self):
        cam = open_camera()
        cam.width = '1280'
        self.assertEqual(cam.width, 1280)
        self.assertIsInstance(cam.width, int)

    def test_attribute_assignment_to_readonly_logs_warning(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
            cam.color = True

    def test_an_alias_is_a_known_name(self):
        cam = open_camera()
        cam.aliases['rate'] = 'fps'
        cam.rate = 12.
        self.assertEqual(cam.get('fps'), 12.)
        self.assertIn('rate', dir(cam))

    def test_internal_attribute_set_directly(self):
        cam = open_camera()
        cam._fps = 99.
        self.assertAlmostEqual(cam._fps, 99.)

    def test_custom_setter_called_on_attribute_assignment(self):
        setter_calls = []
        cam = open_camera()
        cam.registerProperty('gain', getter=lambda: 1.0,
                             setter=lambda v: setter_calls.append(v), ptype=float)
        cam.gain = 2.5
        self.assertEqual(setter_calls, [2.5])


class TestActualFps(unittest.TestCase):

    def test_the_rate_of_a_closed_camera_is_zero(self):
        cam = open_camera()
        cam.close()
        self.assertEqual(cam.actualFps, 0.)

    def test_it_is_the_requested_rate_by_default(self):
        self.assertEqual(open_camera().actualFps, 30.)

    def test_it_follows_the_requested_rate(self):
        camera = open_camera()
        camera.fps = 12.
        self.assertEqual(camera.actualFps, 12.)

    def test_it_is_read_only(self):
        with self.assertRaises(AttributeError):
            open_camera().actualFps = 10.

    def test_a_subclass_can_report_what_the_hardware_does(self):
        class Slow(_FakeCamera):
            @property
            def actualFps(self):
                return 0.5 * self.fps
        camera = Slow().open()
        camera.fps = 20.
        self.assertEqual((camera.fps, camera.actualFps), (20., 10.))


class TestShape(unittest.TestCase):

    def test_shape_returns_qsize(self):
        cam = open_camera()
        self.assertIsInstance(cam.shape, QtCore.QSize)

    def test_shape_matches_registered_width_height(self):
        cam = open_camera()
        self.assertEqual(cam.shape, QtCore.QSize(640, 480))

    def test_shape_updates_with_width(self):
        cam = open_camera()
        cam.set('width', 320)
        self.assertEqual(cam.shape.width(), 320)

    def test_shape_updates_with_height(self):
        cam = open_camera()
        cam.set('height', 240)
        self.assertEqual(cam.shape.height(), 240)

    def test_shape_changed_emitted_on_width_change(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.set('width', 320)
        self.assertEqual(len(spy), 1)

    def test_shape_changed_emitted_on_height_change(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.set('height', 240)
        self.assertEqual(len(spy), 1)

    def test_shape_returns_zero_size_when_not_registered(self):
        cam = open_camera()
        cam.properties.clear()
        self.assertEqual(cam.shape, QtCore.QSize(0, 0))

    def test_shape_returns_zero_size_when_a_value_cannot_be_read_now(self):
        # A GenICam getter answers None for a feature that the camera does
        # not allow to read at the moment.
        for name in ('width', 'height'):
            with self.subTest(name):
                cam = open_camera()
                cam.registerProperty(name, getter=lambda: None, ptype=int)
                self.assertEqual(cam.shape, QtCore.QSize(0, 0))


class _ResolutionCamera(_FakeCamera):
    '''A camera with a ``resolution`` that sets the width and the height.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.registerProperty('resolution', getter=lambda: '320x240',
                              setter=self._setResolution, ptype=str)

    def _setResolution(self, label: str) -> None:
        width, height = (int(n) for n in label.split('x'))
        self._width, self._height = width, height


class TestShapeChanged(unittest.TestCase):
    '''set() announces the new shape, once, if the shape is different.'''

    def test_a_new_width_announces_the_new_shape_once(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.set('width', 320)
        self.assertEqual(spy, [(QtCore.QSize(320, 480),)])

    def test_a_new_height_announces_the_new_shape_once(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.set('height', 240)
        self.assertEqual(spy, [(QtCore.QSize(640, 240),)])

    def test_the_same_value_announces_nothing(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.set('width', 640)
        cam.set('height', 480)
        self.assertEqual(spy, [])

    def test_assigning_the_attribute_announces_too(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        cam.width = 320
        self.assertEqual(spy, [(QtCore.QSize(320, 480),)])

    def test_an_alias_announces_like_its_property(self):
        cam = _StandardCamera().open()
        spy = record(cam.shapeChanged)
        cam.set('width', 320)
        cam.set('Height', 240)
        self.assertEqual(spy, [(QtCore.QSize(320, 480),),
                               (QtCore.QSize(320, 240),)])

    def test_another_property_does_not_even_read_the_shape(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)
        with patch.object(QCamera, 'shape',
                          new_callable=PropertyMock) as shape:
            cam.set('fps', 60.)
        shape.assert_not_called()
        self.assertEqual(spy, [])

    def test_the_signal_comes_after_the_setter_has_finished(self):
        cam = open_camera()
        seen = []
        cam.shapeChanged.connect(lambda shape: seen.append(
            (shape, cam._width, cam._height)))
        cam.set('width', 320)
        self.assertEqual(seen, [(QtCore.QSize(320, 480), 320, 480)])

    def test_a_setter_that_raises_announces_nothing(self):
        cam = open_camera()
        spy = record(cam.shapeChanged)

        def refuse(value):
            raise RuntimeError('the camera says no')
        cam.registerProperty('width', setter=refuse, ptype=int)
        with self.assertRaises(RuntimeError):
            cam.set('width', 320)
        self.assertEqual(spy, [])

    def test_a_property_that_sets_both_is_listed_to_be_announced(self):
        class Listed(_ResolutionCamera):
            shapeProperties = ('width', 'height', 'resolution')
        cam = Listed().open()
        spy = record(cam.shapeChanged)
        cam.set('resolution', '320x240')
        self.assertEqual(spy, [(QtCore.QSize(320, 240),)])

    def test_a_property_that_is_not_listed_announces_nothing(self):
        cam = _ResolutionCamera().open()
        spy = record(cam.shapeChanged)
        cam.set('resolution', '320x240')
        self.assertEqual(cam.shape, QtCore.QSize(320, 240))
        self.assertEqual(spy, [])

    def test_a_camera_that_announces_its_own_shape_lists_none(self):
        class Proxy(_FakeCamera):
            shapeProperties = ()
        cam = Proxy().open()
        spy = record(cam.shapeChanged)
        cam.set('width', 320)
        self.assertEqual(spy, [])


class _StandardCamera(_FakeCamera):
    '''A camera whose properties have the names of a standard.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.properties.clear()
        self._Width, self._Height, self._Rate = 640, 480, 30.
        self.registerProperty('Width', ptype=int)
        self.registerProperty('Height', ptype=int)
        self.registerProperty('Rate', ptype=float)
        self.aliases.update(width='Width', height='Height', fps='Rate')


class TestAliases(unittest.TestCase):
    '''Other names for properties, for the names that every camera shares.'''

    def setUp(self):
        self.cam = _StandardCamera().open().open()

    def test_there_are_none_by_default(self):
        self.assertEqual(open_camera().aliases, {})

    def test_an_alias_is_not_a_property(self):
        self.assertNotIn('width', self.cam.properties)
        self.assertIn('Width', self.cam.properties)

    def test_an_alias_is_not_a_setting(self):
        self.assertNotIn('width', self.cam.settings)
        self.assertIn('Width', self.cam.settings)

    def test_an_alias_reads_as_an_attribute(self):
        self.assertEqual(self.cam.width, 640)
        self.assertEqual(self.cam.fps, 30.)

    def test_an_alias_writes_as_an_attribute(self):
        self.cam.width = 320
        self.assertEqual(self.cam._Width, 320)
        self.assertNotIn('width', self.cam.__dict__)

    def test_get_takes_an_alias(self):
        self.assertEqual(self.cam.get('height'), 480)

    def test_get_emits_the_name_of_the_property(self):
        spy = record(self.cam.propertyValue)
        self.cam.get('height')
        self.assertEqual(spy, [('Height', 480)])

    def test_set_takes_an_alias(self):
        self.cam.set('fps', 15.)
        self.assertEqual(self.cam._Rate, 15.)

    def test_the_shape_is_found_by_alias(self):
        self.assertEqual(self.cam.shape, QtCore.QSize(640, 480))

    def test_an_unknown_name_is_still_an_error_that_names_it(self):
        with self.assertRaisesRegex(AttributeError, 'nonsense'):
            self.cam.nonsense


class TestPropertySet(unittest.TestCase):
    '''set() says which property was written, whoever wrote it.'''

    def setUp(self):
        self.cam = open_camera()
        self.names = record(self.cam.propertySet)

    def test_each_way_to_set_a_property(self):
        self.cam.set('fps', 10.)
        self.cam.width = 320
        self.cam.settings = {'height': 240}
        self.assertEqual(self.names, [('fps',), ('width',), ('height',)])

    def test_an_alias_is_reported_by_the_name_of_the_property(self):
        self.cam.aliases = {'rate': 'fps'}
        self.cam.set('rate', 10.)
        self.assertEqual(self.names, [('fps',)])

    def test_nothing_is_said_if_nothing_was_written(self):
        with self.assertLogs('QVideo.lib.qcamera', 'WARNING'):
            self.cam.set('color', True)         # read-only
            self.cam.set('nonsense', 1)
            self.cam.close()
            self.cam.set('fps', 10.)
        self.assertEqual(self.names, [])


class TestSettings(unittest.TestCase):

    def test_settings_returns_dict(self):
        cam = open_camera()
        self.assertIsInstance(cam.settings, dict)

    def test_settings_contains_registered_properties(self):
        cam = open_camera()
        s = cam.settings
        self.assertIn('width', s)
        self.assertIn('height', s)
        self.assertIn('fps', s)

    def test_settings_leaves_out_what_cannot_be_set(self):
        cam = open_camera()
        self.assertNotIn('color', cam.settings)
        self.assertIn('color', cam.state())

    def test_settings_can_be_restored_without_a_warning(self):
        cam = open_camera()
        saved = cam.settings
        cam.set('width', 320)
        with self.assertNoLogs('QVideo.lib.qcamera', level='WARNING'):
            cam.settings = saved
        self.assertEqual(cam.width, 640)

    def test_settings_does_not_emit_property_value_signal(self):
        cam = open_camera()
        spy = record(cam.propertyValue)
        cam.settings
        self.assertEqual(len(spy), 0)

    def test_set_valid_property(self):
        cam = open_camera()
        cam.set('width', 320)
        self.assertEqual(cam.width, 320)

    def test_set_invalid_property_logs_error(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='ERROR'):
            cam.set('nonexistent', 42)

    def test_set_read_only_property_logs_warning(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
            cam.set('color', True)

    def test_get_valid_property(self):
        cam = open_camera()
        self.assertEqual(cam.get('width'), 640)

    def test_get_invalid_property_returns_none(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='ERROR'):
            result = cam.get('nonexistent')
        self.assertIsNone(result)

    def test_get_emits_property_value_signal(self):
        cam = open_camera()
        spy = record(cam.propertyValue)
        cam.get('width')
        self.assertEqual(len(spy), 1)
        name, value = spy[0]
        self.assertEqual(name, 'width')
        self.assertEqual(value, 640)

    def test_set_settings_applies_all(self):
        cam = open_camera()
        cam.settings = {'width': 320, 'height': 240}
        self.assertEqual(cam.width, 320)
        self.assertEqual(cam.height, 240)


class TestRead(unittest.TestCase):

    def test_read_returns_tuple(self):
        cam = open_camera()
        result = cam.read()
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 2)

    def test_read_success_flag(self):
        cam = open_camera()
        success, _ = cam.read()
        self.assertTrue(success)

    def test_read_returns_ndarray(self):
        cam = open_camera()
        _, frame = cam.read()
        self.assertIsInstance(frame, np.ndarray)

    def test_read_frame_shape(self):
        cam = open_camera()
        _, frame = cam.read()
        self.assertEqual(frame.shape, (480, 640))

    def test_saferead_calls_read(self):
        cam = open_camera()
        with patch.object(cam, 'read', wraps=cam.read) as mock_read:
            cam.saferead()
            self.assertTrue(mock_read.called)


class TestExecute(unittest.TestCase):

    def test_execute_calls_method(self):
        cam = open_camera()
        cam.execute('calibrate')
        self.assertTrue(cam._method_called)

    def test_execute_invalid_method_logs_error(self):
        cam = open_camera()
        with self.assertLogs('QVideo.lib.qcamera', level='ERROR'):
            cam.execute('nonexistent')


class TestSerialization(unittest.TestCase):
    '''No device access overlaps a frame read, by any route.'''

    def setUp(self):
        self.cam = open_camera()
        self.reading = threading.Event()
        self.overlaps = []

        def slow_read():
            self.reading.set()
            time.sleep(0.15)
            self.reading.clear()
            return True, np.zeros((4, 4), dtype=np.uint8)

        def checked(value):
            def getter():
                self.overlaps.append(self.reading.is_set())
                return value
            return getter

        self.cam.read = slow_read
        self.cam.registerProperty('probe', getter=checked(1), ptype=int)
        self.cam.registerMethod('act', checked(None))

    def during_a_read(self, access):
        thread = threading.Thread(target=self.cam.saferead)
        thread.start()
        self.reading.wait(1)
        access()
        thread.join()
        self.assertEqual(self.overlaps, [False])

    def test_attribute_access(self):
        self.during_a_read(lambda: self.cam.probe)

    def test_get(self):
        self.during_a_read(lambda: self.cam.get('probe'))

    def test_settings(self):
        self.during_a_read(lambda: self.cam.settings)

    def test_execute(self):
        self.during_a_read(lambda: self.cam.execute('act'))

    def test_set(self):
        self.cam.registerProperty('probe', getter=lambda: 1, ptype=int,
                                  setter=lambda v: self.overlaps.append(
                                      self.reading.is_set()))
        self.during_a_read(lambda: self.cam.set('probe', 2))

    def test_a_setter_may_read_other_properties(self):
        self.cam.set('width', 320)
        self.assertEqual(self.cam.shape.width(), 320)



class TestLostCamera(unittest.TestCase):
    '''A camera whose device has gone is closed, and answers quietly.'''

    def setUp(self):
        self.cam = open_camera()
        self.lost = record(self.cam.lost)

    def lose(self, reason='unplugged'):
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR'):
            self.cam._deviceLost(reason)

    def test_a_lost_camera_is_closed(self):
        self.lose()
        self.assertFalse(self.cam.isOpen())
        self.assertEqual(self.cam._deinitialize_called, 1)

    def test_it_says_so_once_with_the_reason(self):
        self.lose('the cable was pulled')
        self.cam._deviceLost('again')
        self.assertEqual(self.lost, [('the cable was pulled',)])

    def test_the_log_has_the_reason(self):
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR') as logs:
            self.cam._deviceLost('the cable was pulled')
        self.assertIn('the cable was pulled', logs.output[0])

    def test_a_camera_that_is_not_open_has_nothing_to_lose(self):
        camera = make_camera()
        records = record(camera.lost)
        camera._deviceLost('x')
        self.assertEqual(records, [])

    def test_a_device_that_refuses_to_close_is_closed_anyway(self):
        self.cam._deinitialize = MagicMock(side_effect=OSError('gone'))
        self.lose()
        self.assertFalse(self.cam.isOpen())
        self.assertEqual(len(self.lost), 1)

    def test_a_read_is_a_failed_read(self):
        self.lose()
        self.assertEqual(self.cam.saferead(), (False, None))

    def test_a_property_reads_as_none(self):
        self.lose()
        self.assertIsNone(self.cam.get('width'))

    def test_a_write_is_refused_with_a_warning(self):
        self.lose()
        with self.assertLogs('QVideo.lib.qcamera', 'WARNING'):
            self.cam.set('width', 320)
        self.assertEqual(self.cam._width, 640)

    def test_a_method_is_refused_with_a_warning(self):
        self.lose()
        with self.assertLogs('QVideo.lib.qcamera', 'WARNING'):
            self.cam.execute('calibrate')
        self.assertFalse(self.cam._method_called)

    def test_a_camera_that_is_opened_again_answers_again(self):
        self.lose()
        self.cam.open()
        self.assertEqual(self.cam.get('width'), 640)
        self.assertTrue(self.cam.saferead()[0])
        self.assertEqual(len(self.lost), 1)

    def test_it_can_be_lost_again_after_it_is_opened_again(self):
        self.lose()
        self.cam.open()
        self.lose('again')
        self.assertEqual(len(self.lost), 2)


class TestOpening(unittest.TestCase):
    '''The camera answers while it is initialized, and only then.'''

    def test_a_backend_can_read_the_camera_in_initialize(self):
        seen = []

        class Reading(_FakeCamera):
            def _initialize(self):
                seen.append((self.isOpen(), self.get('width')))
                return super()._initialize()

        Reading().open()
        self.assertEqual(seen, [(True, 640)])

    def test_a_failed_initialization_leaves_the_camera_closed(self):
        camera = _FakeCamera()
        camera._initialize = lambda: False
        with self.assertLogs('QVideo.lib.qcamera', 'WARNING'):
            camera.open()
        self.assertFalse(camera.isOpen())

    def test_an_initialization_that_raises_leaves_the_camera_closed(self):
        camera = _FakeCamera()
        camera._initialize = MagicMock(side_effect=RuntimeError('no'))
        with self.assertRaises(RuntimeError):
            camera.open()
        self.assertFalse(camera.isOpen())


class TestState(unittest.TestCase):

    '''Several properties at once, read under one hold of the camera.'''

    def setUp(self):
        self.camera = open_camera()
        self.addCleanup(self.camera.close)

    def test_it_returns_the_values_by_name(self):
        values = self.camera.state(['width', 'height', 'fps'])
        self.assertEqual(values, {'width': 640, 'height': 480, 'fps': 30.})

    def test_without_names_it_returns_all_the_properties(self):
        self.assertEqual(set(self.camera.state()),
                         set(self.camera.properties))

    def test_one_name_must_be_in_a_list(self):
        with self.assertRaisesRegex(TypeError, 'nodeState'):
            self.camera.state('width')

    def test_the_old_name_works_with_a_warning(self):
        with self.assertWarnsRegex(DeprecationWarning, r'state\(\)'):
            values = self.camera.snapshot(['width'])
        self.assertEqual(values, {'width': 640})

    def test_a_name_that_is_unknown_is_left_out(self):
        self.assertEqual(self.camera.state(['width', 'nothing']),
                         {'width': 640})

    def test_a_property_that_cannot_be_read_now_is_left_out(self):
        self.camera.properties['height']['getter'] = lambda: None
        self.assertEqual(self.camera.state(['width', 'height']),
                         {'width': 640})

    def test_the_camera_is_held_once_for_all_the_properties(self):
        held = []
        for name in ('width', 'height'):
            getter = self.camera.properties[name]['getter']
            self.camera.properties[name]['getter'] = (
                lambda getter=getter: (
                    held.append(self.camera._mutex._is_owned()),
                    getter())[1])
        self.camera.state(['width', 'height'])
        self.assertEqual(held, [True, True])

    def test_a_closed_camera_has_no_values(self):
        self.camera.close()
        self.assertEqual(self.camera.state(['width']), {})

    def test_it_does_not_announce_the_values(self):
        seen = []
        self.camera.propertyValue.connect(
            lambda *args: seen.append(args))
        self.camera.state(['width'])
        self.assertEqual(seen, [])


class _ChangingCamera(_FakeCamera):

    '''A camera that reports a change of its own after a frame.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reports = []

    def _changes(self):
        return self.reports.pop(0) if self.reports else None


class TestWatch(unittest.TestCase):

    def setUp(self):
        self.camera = _ChangingCamera().open()
        self.addCleanup(self.camera.close)
        self.heard = record(self.camera.propertiesChanged)

    def test_nothing_is_watched_at_first(self):
        self.assertEqual(self.camera._watched, frozenset())

    def test_watch_takes_the_names_of_properties_and_aliases(self):
        self.camera.aliases['w'] = 'width'
        self.camera.watch(['w', 'height', 'nothing'])
        self.assertEqual(self.camera._watched,
                         frozenset({'width', 'height'}))

    def test_the_default_knows_of_no_change(self):
        self.assertIsNone(_FakeCamera()._changes())

    def test_a_change_after_a_frame_is_announced(self):
        self.camera.watch(['width'])
        self.camera.reports.append({'width': 320})
        self.camera.saferead()
        self.assertEqual(self.heard, [({'width': 320},)])

    def test_nothing_is_asked_when_nothing_is_watched(self):
        self.camera.reports.append({'width': 320})
        self.camera.saferead()
        self.assertEqual(self.heard, [])
        self.assertEqual(len(self.camera.reports), 1)

    def test_nothing_is_announced_when_there_is_no_change(self):
        self.camera.watch(['width'])
        self.camera.saferead()
        self.assertEqual(self.heard, [])

    def test_a_frame_that_failed_asks_for_no_change(self):
        self.camera.watch(['width'])
        self.camera.reports.append({'width': 320})
        with patch.object(self.camera, 'read', return_value=(False, None)):
            self.camera.saferead()
        self.assertEqual(self.heard, [])

    def test_the_change_is_announced_after_the_camera_is_released(self):
        held = []
        self.camera.propertiesChanged.connect(
            lambda values: held.append(self.camera._mutex._is_owned()))
        self.camera.watch(['width'])
        self.camera.reports.append({'width': 320})
        self.camera.saferead()
        self.assertEqual(held, [False])

    def test_the_frame_is_still_returned(self):
        self.camera.watch(['width'])
        self.camera.reports.append({'width': 320})
        ok, frame = self.camera.saferead()
        self.assertTrue(ok)
        self.assertIsNotNone(frame)


class TestSettingsThatDependOnOneAnother(unittest.TestCase):

    '''One setting may unlock another, whatever the order of the dict.'''

    def setUp(self):
        self.camera = open_camera()
        self.addCleanup(self.camera.close)
        self.values = {'auto': True, 'exposure': 1.}
        self.calls = []

    def register(self, setter):
        def setAuto(value):
            self.values['auto'] = value
            if setter is None:
                self.camera.properties['exposure'].setter = self.setExposure

        self.camera.registerProperty(
            'auto', getter=lambda: self.values['auto'], setter=setAuto,
            ptype=bool)
        self.camera.registerProperty(
            'exposure', getter=lambda: self.values['exposure'],
            setter=setter, ptype=float)

    def setExposure(self, value):
        self.calls.append(value)
        if not self.values['auto']:
            self.values['exposure'] = round(value, 1)

    def test_one_that_is_locked_waits(self):
        self.register(None)
        with self.assertNoLogs(level='WARNING'):
            self.camera.settings = {'exposure': 2., 'auto': False}
        self.assertEqual(self.values, {'auto': False, 'exposure': 2.})
        self.assertEqual(self.calls, [2.])

    def test_one_that_is_refused_has_a_second_turn(self):
        self.register(self.setExposure)
        self.camera.settings = {'exposure': 2., 'auto': False}
        self.assertEqual(self.values, {'auto': False, 'exposure': 2.})

    def test_one_that_the_camera_rounds_is_written_once(self):
        self.register(self.setExposure)
        self.camera.settings = {'auto': False, 'exposure': 2.04}
        self.assertEqual(self.calls, [2.04])

    def test_one_that_stays_locked_is_reported(self):
        self.register(None)
        with self.assertLogs(level='WARNING'):
            self.camera.settings = {'exposure': 2.}


if __name__ == '__main__':
    unittest.main()