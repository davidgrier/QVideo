'''Unit tests for QGenicamCamera.'''
import os
import subprocess
import sys
import threading
import logging
import unittest
import numpy as np
from types import SimpleNamespace
from unittest.mock import MagicMock, PropertyMock, patch
from qtpy import QtCore, QtWidgets


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


# ---------------------------------------------------------------------------
# Stub the optional genicam / harvesters packages before importing the module
# under test.  Real subclassable types let isinstance() checks work.
# ---------------------------------------------------------------------------

class _IValue:                pass
class _ICategory(_IValue):    pass
class _ICommand(_IValue):     pass
class _IEnumeration(_IValue): pass
class _IBoolean(_IValue):     pass
class _IInteger(_IValue):     pass
class _IFloat(_IValue):       pass
class _IString(_IValue):      pass
class _IRegister(_IValue):    pass


class _EAccessMode:
    RW = 'RW'
    RO = 'RO'
    WO = 'WO'
    NI = 'NI'
    NA = 'NA'


class _TimeoutException(Exception):
    pass


_mock_genapi = MagicMock()
_mock_genapi.IValue       = _IValue
_mock_genapi.ICategory    = _ICategory
_mock_genapi.ICommand     = _ICommand
_mock_genapi.IEnumeration = _IEnumeration
_mock_genapi.IBoolean     = _IBoolean
_mock_genapi.IInteger     = _IInteger
_mock_genapi.IFloat       = _IFloat
_mock_genapi.IString      = _IString
_mock_genapi.IRegister    = _IRegister
_mock_genapi.EAccessMode  = _EAccessMode


class _EVisibility(int):
    '''Minimal stand-in for genicam.genapi.EVisibility.

    Must be a real Python type so that @pyqtProperty(EVisibility) in
    QGenicamTree does not raise TypeError at class-definition time.
    '''


_EVisibility.Beginner  = _EVisibility(0)
_EVisibility.Expert    = _EVisibility(1)
_EVisibility.Guru      = _EVisibility(2)
_EVisibility.Invisible = _EVisibility(99)

_mock_genapi.EVisibility  = _EVisibility
# IProperty union — mirrors the camera module definition
_mock_genapi.IProperty = (
    _IEnumeration, _IBoolean, _IInteger, _IFloat, _IString)

_mock_gentl                  = MagicMock()
_mock_gentl.TimeoutException = _TimeoutException

_mock_harvesters_core = MagicMock()
_mock_harvesters      = MagicMock()
_mock_harvesters.core = _mock_harvesters_core

for _name, _mod in [('harvesters',      _mock_harvesters),
                    ('harvesters.core', _mock_harvesters_core),
                    ('genicam',         MagicMock()),
                    ('genicam.genapi',  _mock_genapi),
                    ('genicam.gentl',   _mock_gentl)]:
    sys.modules.setdefault(_name, _mod)


from QVideo.tests.signals import record
from QVideo.cameras.Genicam._camera import QGenicamCamera, _pixelLevels
from QVideo.lib.qcamera import QCamera
from QVideo.lib.errors import DeviceError, DriverError
# Retrieve the module object directly — the `import ... as` form resolves
# through attribute access and lands on the class (shadowed by __init__.py).
_cam_module = sys.modules['QVideo.cameras.Genicam._camera']
_nodes_module = sys.modules['QVideo.cameras.Genicam._nodes']

# Use the exact class objects that the loaded camera module references.
# If test_qgenicamtree.py ran first it may have placed different stubs in
# sys.modules; reading back from the module ensures isinstance() checks in
# the camera code and in our helpers agree on the same type objects.
_IValue       = _nodes_module.IValue
_ICategory    = _nodes_module.ICategory
_ICommand     = _nodes_module.ICommand
_IEnumeration = _nodes_module.IEnumeration
_IBoolean     = _nodes_module.IBoolean
_IInteger     = _nodes_module.IInteger
_IFloat       = _nodes_module.IFloat
_IString      = _nodes_module.IString
_IRegister    = _nodes_module.IRegister
_EAccessMode  = _nodes_module.EAccessMode


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

PRODUCER = '/fake/producer.cti'


class _ConcreteCamera(QGenicamCamera):
    '''Minimal concrete subclass with a fixed producer for testing.'''
    producer = PRODUCER


def _make_node_map(model_name='TestCamera'):
    nm = MagicMock()
    nm.DeviceModelName.value = model_name
    nm.has_node.return_value = True
    root = MagicMock(spec=_ICategory)
    root.features = []
    nm.get_node.return_value = root
    return nm


def _make_device(node_map=None, is_valid=True):
    if node_map is None:
        node_map = _make_node_map()
    device = MagicMock()
    device.is_valid.return_value = is_valid
    device.is_acquiring.return_value = True
    device.remote_device.node_map = node_map
    image = MagicMock()
    image.height = 480
    image.width = 640
    image.num_components_per_pixel = 1
    image.data = np.zeros(480 * 640, dtype=np.uint8)
    buf = MagicMock()
    buf.payload.components = [image]
    buf.timestamp_ns = 2_500_000_000
    cm = MagicMock()
    cm.__enter__ = MagicMock(return_value=buf)
    cm.__exit__ = MagicMock(return_value=False)
    device.fetch.return_value = cm
    return device


def make_camera(cameraID=0, device=None):
    '''Return (camera, harvester_instance, device) with mocked hardware.'''
    if device is None:
        device = _make_device()
    harvester = MagicMock()
    harvester.create.return_value = device
    with patch.object(_cam_module, 'Harvester', return_value=harvester):
        cam = _ConcreteCamera(cameraID=cameraID)
    return cam, harvester, device


def make_closed_camera():
    '''Return a camera whose open() was skipped (no node map).'''
    with patch.object(_ConcreteCamera, 'open'):
        return _ConcreteCamera()


def make_camera_with_node(feature, **kwargs):
    '''Return (camera, harvester, device) with feature pre-registered.

    The feature is placed in root.features so that _initialize registers
    it via registerProperty / registerMethod.
    '''
    device = _make_device()
    root = MagicMock(spec=_ICategory)
    root.features = [feature]
    device.remote_device.node_map.get_node.return_value = root
    cam, harvester, device = make_camera(device=device, **kwargs)
    return cam, harvester, device


def _make_feature(ftype, name='Prop', mode=_EAccessMode.RW, **kw):
    '''Return a MagicMock that passes isinstance(f, ftype) checks.

    Using spec= would restrict attribute access to members defined on the
    stub type, blocking .node, .value, etc.  Setting __class__ makes
    isinstance work without restricting the mock's attribute space.
    '''
    f = MagicMock()
    f.__class__ = ftype
    f.node = MagicMock()
    f.node.name = name
    f.node.get_access_mode.return_value = mode
    for k, v in kw.items():
        setattr(f, k, v)
    return f


# ---------------------------------------------------------------------------
# TestInit
# ---------------------------------------------------------------------------

class TestInit(unittest.TestCase):

    def test_producer_class_attribute(self):
        cam, _, _ = make_camera()
        self.assertEqual(cam.producer, PRODUCER)

    def test_raises_when_no_producer_configured(self):
        class _NullProducer(QGenicamCamera):
            producer = None
        with self.assertRaisesRegex(DriverError, 'no GenTL producer'):
            _NullProducer()

    def test_producerFilenames_resolved_lazily(self):
        '''producer=None + _producerFilenames resolves at _initialize time.'''
        class _LazyProducer(QGenicamCamera):
            producer = None
            _producerFilenames = ('fake.cti',)
        with patch.dict(os.environ, {'GENICAM_GENTL64_PATH': '/gentl'}):
            with patch.object(QGenicamCamera, '_findProducer',
                              return_value=PRODUCER) as mock_find:
                with patch.object(_cam_module, 'Harvester',
                                   return_value=make_camera()[1]):
                    _LazyProducer()
        mock_find.assert_called_once_with('fake.cti')

    def test_raises_when_env_var_unset(self):
        class _LazyProducer(QGenicamCamera):
            producer = None
            _producerFilenames = ('missing.cti',)
            _producerHint = 'Install the SDK.'
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(DriverError) as ctx:
                _LazyProducer()
        message = str(ctx.exception)
        self.assertIn('GENICAM_GENTL64_PATH is not set', message)
        self.assertIn('missing.cti', message)
        self.assertIn('Install the SDK.', message)

    def test_raises_when_env_var_empty(self):
        class _LazyProducer(QGenicamCamera):
            producer = None
            _producerFilenames = ('missing.cti',)
        with patch.dict(os.environ, {'GENICAM_GENTL64_PATH': ''}):
            with self.assertRaisesRegex(DriverError, 'is not set'):
                _LazyProducer()

    def test_raises_when_filenames_not_found(self):
        class _LazyProducer(QGenicamCamera):
            producer = None
            _producerFilenames = ('missing.cti',)
        with patch.dict(os.environ, {'GENICAM_GENTL64_PATH': '/no/dir'}):
            with self.assertRaises(DriverError) as ctx:
                _LazyProducer()
        self.assertIn('missing.cti not found', str(ctx.exception))
        self.assertIn('/no/dir', str(ctx.exception))

    def test_precheck_passes_when_the_producer_is_known(self):
        class _Known(QGenicamCamera):
            producer = PRODUCER
        self.assertIsNone(_Known.precheck())

    def test_precheck_raises_what_opening_would_raise(self):
        class _Lazy(QGenicamCamera):
            producer = None
            _producerFilenames = ('missing.cti',)
        for env, message in (({}, 'is not set'),
                             ({'GENICAM_GENTL64_PATH': '/no/dir'},
                              'missing.cti not found')):
            with self.subTest(message), \
                    patch.dict(os.environ, env, clear=True):
                with self.assertRaisesRegex(DriverError, message):
                    _Lazy.precheck()

    def test_precheck_does_not_open_anything(self):
        class _Known(QGenicamCamera):
            producer = PRODUCER
        with patch.object(_Known, '__init__') as init:
            _Known.precheck()
        init.assert_not_called()

    def test_camera_id_default_zero(self):
        cam, _, _ = make_camera()
        self.assertEqual(cam._cameraID, 0)

    def test_custom_camera_id(self):
        cam, _, _ = make_camera(cameraID=2)
        self.assertEqual(cam._cameraID, 2)

    def test_opens_on_init(self):
        cam, _, _ = make_camera()
        self.assertTrue(cam.isOpen())

    def test_model_name_read_from_device_model_name(self):
        cam, _, _ = make_camera()
        self.assertEqual(cam.model_name, 'TestCamera')

    def test_model_name_custom_value(self):
        nm = _make_node_map(model_name='Basler ace acA1300')
        device = _make_device(node_map=nm)
        cam, _, _ = make_camera(device=device)
        self.assertEqual(cam.model_name, 'Basler ace acA1300')

    def test_model_name_none_before_open(self):
        cam = QGenicamCamera.__new__(QGenicamCamera)
        QCamera.__init__(cam)
        self.assertIsNone(cam.model_name)


# ---------------------------------------------------------------------------
# TestInitialize
# ---------------------------------------------------------------------------

class TestInitialize(unittest.TestCase):

    def test_harvester_add_file_called_with_producer(self):
        _, h, _ = make_camera()
        h.add_file.assert_called_once_with(PRODUCER)

    def test_harvester_update_called(self):
        _, h, _ = make_camera()
        h.update.assert_called_once()

    def test_harvester_create_called_with_camera_id(self):
        _, h, _ = make_camera(cameraID=1)
        h.create.assert_called_once_with(1)

    def test_device_start_called(self):
        _, _, device = make_camera()
        device.start.assert_called()

    def test_module_raises_import_error_without_dependencies(self):
        '''Module import raises ImportError with an install hint when
        harvesters/genicam are absent.
        '''
        script = (
            "import builtins, sys\n"
            "_real_import = builtins.__import__\n"
            "def _blocking_import(name, *args, **kwargs):\n"
            "    if name in ('harvesters', 'harvesters.core',\n"
            "                'genicam', 'genicam.genapi', 'genicam.gentl'):\n"
            "        raise ImportError(f'blocked: {name}')\n"
            "    return _real_import(name, *args, **kwargs)\n"
            "builtins.__import__ = _blocking_import\n"
            "try:\n"
            "    from QVideo.cameras.Genicam._camera import QGenicamCamera\n"
            "    raise AssertionError('ImportError not raised')\n"
            "except ImportError as e:\n"
            "    assert 'pip install' in str(e), "
            "f'missing install hint: {e}'\n"
        )
        result = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, msg=result.stderr)

    def test_raises_when_no_camera_found(self):
        harvester = MagicMock()
        harvester.create.side_effect = ValueError('no camera')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaisesRegex(DeviceError, 'cannot open camera 0'):
                _ConcreteCamera()

    def test_harvester_reset_called_when_no_camera_found(self):
        harvester = MagicMock()
        harvester.create.side_effect = ValueError('no camera')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaises(DeviceError):
                _ConcreteCamera()
        harvester.reset.assert_called_once()

    def test_raises_when_producer_fails_to_load(self):
        harvester = MagicMock()
        harvester.add_file.side_effect = OSError('file not found')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaisesRegex(DriverError, 'cannot load GenTL producer'):
                _ConcreteCamera()

    def test_harvester_reset_called_when_producer_fails_to_load(self):
        harvester = MagicMock()
        harvester.add_file.side_effect = OSError('file not found')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaises(DriverError):
                _ConcreteCamera()
        harvester.reset.assert_called_once()

    def test_raises_when_update_fails(self):
        harvester = MagicMock()
        harvester.update.side_effect = RuntimeError('bad cti')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaisesRegex(DriverError, 'bad cti'):
                _ConcreteCamera()

    def test_raises_when_create_raises_non_value_error(self):
        harvester = MagicMock()
        harvester.create.side_effect = RuntimeError('driver error')
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaisesRegex(DeviceError, 'driver error'):
                _ConcreteCamera()


    def test_exception_propagates_when_device_start_raises(self):
        device = _make_device()
        device.start.side_effect = RuntimeError('driver error')
        harvester = MagicMock()
        harvester.create.return_value = device
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with self.assertRaises(RuntimeError):
                _ConcreteCamera()

    def test_exception_propagates_when_registerFeatures_raises(self):
        device = _make_device()
        harvester = MagicMock()
        harvester.create.return_value = device
        with patch.object(_cam_module, 'Harvester', return_value=harvester):
            with patch.object(QGenicamCamera, '_registerFeatures',
                              side_effect=RuntimeError('node error')):
                with self.assertRaises(RuntimeError):
                    _ConcreteCamera()

    def test_name_returns_class_name(self):
        cam, _, _ = make_camera()
        self.assertEqual(cam.name, '_ConcreteCamera')

    def test_properties_list_populated(self):
        feature = _make_feature(_IInteger, name='Width',
                                min=64, max=1920, inc=4)
        cam, _, _ = make_camera_with_node(feature)
        self.assertIn('Width', cam.properties)

    def test_protected_set_populated(self):
        feature = _make_feature(_IInteger, name='Width')
        feature.node.get_access_mode.side_effect = [
            _EAccessMode.RW,  # _scanModes before device.start()
            _EAccessMode.RO,  # _scanModes after  device.start() → protected
            _EAccessMode.RO,  # _registerFeatures (current mode after start)
        ]
        cam, _, _ = make_camera_with_node(feature)
        self.assertIn('Width', cam._protected)


# ---------------------------------------------------------------------------
# TestDeinitialize
# ---------------------------------------------------------------------------

class TestDeinitialize(unittest.TestCase):

    def test_device_stop_called(self):
        cam, _, device = make_camera()
        cam.close()
        device.stop.assert_called()

    def test_device_destroy_called(self):
        cam, _, device = make_camera()
        cam.close()
        device.destroy.assert_called_once()

    def test_harvester_reset_called(self):
        cam, h, _ = make_camera()
        cam.close()
        h.reset.assert_called_once()

    def test_isopen_false_after_close(self):
        cam, _, _ = make_camera()
        cam.close()
        self.assertFalse(cam.isOpen())


# ---------------------------------------------------------------------------
# TestNode
# ---------------------------------------------------------------------------

class TestNode(unittest.TestCase):

    def test_returns_node_when_found(self):
        cam, _, device = make_camera()
        nm = device.remote_device.node_map
        node = cam.node('Width')
        nm.has_node.assert_called_with('Width')
        nm.get_node.assert_called_with('Width')
        self.assertIsNotNone(node)

    def test_returns_none_when_node_map_unset(self):
        cam = make_closed_camera()
        self.assertIsNone(cam.node('Width'))

    def test_returns_none_when_not_found(self):
        cam, _, device = make_camera()
        device.remote_device.node_map.has_node.return_value = False
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            result = cam.node('Nonexistent')
        self.assertIsNone(result)

    def test_default_name_is_root(self):
        cam, _, device = make_camera()
        nm = device.remote_device.node_map
        cam.node()
        nm.has_node.assert_called_with('Root')


# ---------------------------------------------------------------------------
# TestUnconnectedNodeMap
# ---------------------------------------------------------------------------

class TestUnconnectedNodeMap(unittest.TestCase):
    '''harvesters can hand over a node map that is not connected.

    Older versions of genicam answer ``has_node('Root')`` with ``False`` for
    such a map; version 1.6 raises an ``AccessException``.  Both must lead
    to loading the map by hand.
    '''

    def open_with(self, **has_node):
        node_map = _make_node_map()
        node_map.has_node.configure_mock(**has_node)
        connected = _make_node_map()
        with patch.object(_ConcreteCamera, '_loadNodeMap',
                          return_value=connected) as load:
            with self.assertLogs('QVideo.cameras.Genicam._camera',
                                 level='DEBUG') as logs:
                cam, _, _ = make_camera(device=_make_device(node_map))
        self.assertFalse([record for record in logs.records
                          if record.levelno >= logging.WARNING])
        return cam, load, connected

    def test_an_answer_of_false_loads_the_map_by_hand(self):
        cam, load, connected = self.open_with(return_value=False)
        load.assert_called_once()
        self.assertIs(cam._nodeMap, connected)
        self.assertTrue(cam.isOpen())

    def test_an_access_exception_loads_the_map_by_hand(self):
        cam, load, connected = self.open_with(
            side_effect=RuntimeError('Feature not present'))
        load.assert_called_once()
        self.assertIs(cam._nodeMap, connected)
        self.assertTrue(cam.isOpen())

    def test_a_connected_map_is_used_as_it_is(self):
        with patch.object(_ConcreteCamera, '_loadNodeMap') as load:
            cam, _, device = make_camera()
        load.assert_not_called()
        self.assertIs(cam._nodeMap, device.remote_device.node_map)

    def test_a_device_that_does_not_answer_is_opened_again(self):
        dead = _make_node_map()
        dead.has_node.side_effect = RuntimeError('Feature not present')
        device = _make_device()
        good = device.remote_device.node_map
        type(device.remote_device).node_map = PropertyMock(
            side_effect=[dead, good])
        with (patch.object(_ConcreteCamera, '_loadNodeMap',
                           return_value=dead),
              self.assertLogs('QVideo.cameras.Genicam._camera',
                              level='DEBUG')):
            cam, harvester, _ = make_camera(device=device)
        self.assertIs(cam._nodeMap, good)
        self.assertTrue(cam.isOpen())
        device.destroy.assert_called_once()         # the first is released
        self.assertEqual(harvester.create.call_count, 2)

    def test_a_map_that_cannot_be_loaded_is_reported(self):
        node_map = _make_node_map()
        node_map.has_node.side_effect = RuntimeError('Feature not present')
        with patch.object(_ConcreteCamera, '_loadNodeMap',
                          return_value=None):
            with self.assertLogs('QVideo.cameras.Genicam._camera',
                                 level='DEBUG'):
                with self.assertRaises(DeviceError):
                    make_camera(device=_make_device(node_map))


class TestUsbLink(unittest.TestCase):
    '''A USB3 Vision camera on a slow link says so when it opens.'''

    def open_at(self, speed):
        feature = _make_feature(_IEnumeration, name='U3VCurrentSpeed')
        feature.to_string.return_value = speed
        return make_camera_with_node(feature)

    def test_a_slow_link_is_reported(self):
        for speed in ('HighSpeed', 'FullSpeed', 'LowSpeed'):
            with self.subTest(speed=speed):
                with self.assertLogs('QVideo.cameras.Genicam._camera',
                                     level='WARNING') as logs:
                    self.open_at(speed)
                self.assertIn(speed, logs.output[0])
                self.assertIn('USB 3', logs.output[0])

    def test_superspeed_is_not_reported(self):
        for speed in ('SuperSpeed', 'SuperSpeedPlus'):
            with self.subTest(speed=speed):
                with self.assertNoLogs('QVideo.cameras.Genicam._camera',
                                       level='WARNING'):
                    self.open_at(speed)

    def test_a_camera_without_a_usb_link_is_not_reported(self):
        with self.assertNoLogs('QVideo.cameras.Genicam._camera',
                               level='WARNING'):
            make_camera()


class TestFailedOpen(unittest.TestCase):
    '''A camera that fails to open does not stay claimed.

    A device that is half open keeps the camera from every later open in
    the process.
    '''

    def test_a_failure_after_the_device_opened_releases_it(self):
        device = _make_device()
        device.start.side_effect = RuntimeError('Feature not present')
        harvester = MagicMock()
        harvester.create.return_value = device
        with patch.object(_cam_module, 'Harvester',
                          return_value=harvester):
            with self.assertRaises(RuntimeError):
                _ConcreteCamera()
        device.destroy.assert_called_once()
        harvester.reset.assert_called_once()

    def test_a_camera_that_cannot_be_found_is_released(self):
        harvester = MagicMock()
        harvester.create.side_effect = IndexError('list index out of range')
        with patch.object(_cam_module, 'Harvester',
                          return_value=harvester):
            with self.assertRaises(DeviceError):
                _ConcreteCamera()
        harvester.reset.assert_called_once()


class TestLoadNodeMap(unittest.TestCase):
    '''The node map that harvesters did not connect is built from the port.'''

    def test_the_map_is_built_from_the_remote_port(self):
        device = MagicMock()
        node_map = _make_node_map()
        device.remote_device._create_node_map.return_value = node_map
        result = _ConcreteCamera._loadNodeMap(device)
        self.assertIs(result, node_map)
        device.remote_device._create_node_map.assert_called_once_with(
            port=device.remote_device.module.remote_port)

    def test_the_map_is_patched_back_onto_the_device(self):
        device = MagicMock()
        node_map = _make_node_map()
        device.remote_device._create_node_map.return_value = node_map
        _ConcreteCamera._loadNodeMap(device)
        self.assertIs(device.remote_device._node_map, node_map)

    def test_a_failure_returns_none_and_is_logged(self):
        device = MagicMock()
        device.remote_device._create_node_map.side_effect = RuntimeError(
            'port not ready')
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            self.assertIsNone(_ConcreteCamera._loadNodeMap(device))


# ---------------------------------------------------------------------------
# TestHasNode
# ---------------------------------------------------------------------------

class TestHasNode(unittest.TestCase):

    def test_returns_true_when_node_exists(self):
        cam, _, device = make_camera()
        device.remote_device.node_map.has_node.return_value = True
        self.assertTrue(cam.hasNode('Width'))

    def test_returns_false_when_node_not_found(self):
        cam, _, device = make_camera()
        device.remote_device.node_map.has_node.return_value = False
        self.assertFalse(cam.hasNode('Nonexistent'))

    def test_returns_false_when_node_map_is_none(self):
        cam = make_closed_camera()
        self.assertFalse(cam.hasNode('Width'))

    def test_does_not_log_warning_for_unknown_node(self):
        cam, _, device = make_camera()
        device.remote_device.node_map.has_node.return_value = False
        import logging
        with self.assertNoLogs('QVideo.cameras.Genicam._camera',
                               level=logging.WARNING):
            cam.hasNode('Nonexistent')


class TestNodeMapUnderTheLock(unittest.TestCase):

    '''The binding keeps the interpreter lock while it waits for the lock of
    the node map, so a thread that reads the map while another writes it
    deadlocks with it unless the camera lock covers every access.'''

    def setUp(self):
        self.cam, _, device = make_camera()
        self.nodeMap = device.remote_device.node_map
        self.held = []

        def has_node(name):
            self.held.append(self.cam._mutex._is_owned())
            return True

        def get_node(name):
            self.held.append(self.cam._mutex._is_owned())
            return None

        self.nodeMap.has_node.side_effect = has_node
        self.nodeMap.get_node.side_effect = get_node

    def test_hasNode_holds_the_lock(self):
        self.cam.hasNode('Width')
        self.assertEqual(self.held, [True])

    def test_node_holds_the_lock(self):
        self.cam.node('Width')
        self.assertTrue(self.held)
        self.assertTrue(all(self.held))

    def test_states_looks_up_its_nodes_under_the_lock(self):
        with patch.object(_nodes_module, 'state', return_value={}):
            self.cam.nodeState(['Width', 'Height'])
        self.assertTrue(self.held)
        self.assertTrue(all(self.held))


# ---------------------------------------------------------------------------
# TestRead
# ---------------------------------------------------------------------------

class TestRead(unittest.TestCase):

    def test_returns_true_and_array_on_success(self):
        cam, _, _ = make_camera()
        ok, frame = cam.read()
        self.assertTrue(ok)
        self.assertIsInstance(frame, np.ndarray)

    def test_frame_shape(self):
        cam, _, _ = make_camera()
        _, frame = cam.read()
        self.assertEqual(frame.shape, (480, 640))

    def test_the_hardware_timestamp_is_in_seconds(self):
        cam, _, _ = make_camera()
        cam.read()
        self.assertAlmostEqual(cam.hardwareTimestamp, 2.5)

    def test_a_camera_without_a_clock_has_no_hardware_timestamp(self):
        device = _make_device()
        device.fetch.return_value.__enter__.return_value.timestamp_ns = 0
        cam, _, _ = make_camera(device=device)
        cam.read()
        self.assertIsNone(cam.hardwareTimestamp)

    def test_a_failed_read_clears_the_hardware_timestamp(self):
        cam, _, device = make_camera()
        cam.read()
        device.fetch.return_value.__enter__.side_effect = _TimeoutException
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            cam.read()
        self.assertIsNone(cam.hardwareTimestamp)

    def test_returns_false_none_on_timeout(self):
        device = _make_device()
        device.fetch.return_value.__enter__.side_effect = _TimeoutException
        cam, _, _ = make_camera(device=device)
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            ok, frame = cam.read()
        self.assertFalse(ok)
        self.assertIsNone(frame)

    def test_returns_false_none_on_general_exception(self):
        device = _make_device()
        device.fetch.return_value.__enter__.side_effect = RuntimeError(
            'driver crash')
        cam, _, _ = make_camera(device=device)
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            ok, frame = cam.read()
        self.assertFalse(ok)
        self.assertIsNone(frame)

    def test_a_format_that_harvesters_cannot_decode_is_named(self):
        cam, _, device = make_camera()
        buf = device.fetch.return_value.__enter__.return_value
        buf.payload.components = [None]
        with (patch.object(cam, 'get', return_value='YUV444Packed'),
              self.assertLogs('QVideo.cameras.Genicam._camera',
                              level='WARNING') as logs):
            self.assertEqual(cam.read(), (False, None))
        self.assertIn('YUV444Packed', logs.output[0])

    def test_data_that_are_not_an_image_are_no_frame(self):
        # 4:1:1 has 1.5 bytes for each pixel
        cam, _, device = make_camera()
        buf = device.fetch.return_value.__enter__.return_value
        buf.payload.components[0].data = np.zeros(480 * 960, np.uint8)
        with (patch.object(cam, 'get', return_value='YCbCr411_8'),
              self.assertLogs('QVideo.cameras.Genicam._camera',
                              level='WARNING') as logs):
            self.assertEqual(cam.read(), (False, None))
        self.assertIn('YCbCr411_8', logs.output[0])

    def test_returns_false_none_on_empty_payload(self):
        device = _make_device()
        buf = MagicMock()
        buf.payload.components = []
        cm = MagicMock()
        cm.__enter__ = MagicMock(return_value=buf)
        cm.__exit__ = MagicMock(return_value=False)
        device.fetch.return_value = cm
        cam, _, _ = make_camera(device=device)
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            ok, frame = cam.read()
        self.assertFalse(ok)
        self.assertIsNone(frame)


# ---------------------------------------------------------------------------
# TestLoss
# ---------------------------------------------------------------------------

class TestLoss(unittest.TestCase):
    '''A camera that is unplugged times out for ever and stops answering
    the reads of the nodes that it keeps itself.'''

    def setUp(self):
        device = _make_device()
        device.fetch.return_value.__enter__.side_effect = _TimeoutException
        self.cam, _, _ = make_camera(device=device)
        self.uptime = MagicMock(return_value=25.)
        self.cam.registerProperty('DeviceUptime', self.uptime, None, int)
        self.cam._changing = frozenset({'DeviceUptime', 'Gain'})
        self.cam._probe = self.cam._findProbe()
        self.lost = record(self.cam.lost)
        patcher = patch.object(_cam_module.logger, 'warning')
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_node_that_the_camera_keeps_is_the_probe(self):
        self.assertEqual(self.cam._probe, 'DeviceUptime')

    def test_a_timeout_from_a_camera_that_answers_is_not_a_loss(self):
        self.cam.read()
        self.assertEqual(self.lost, [])
        self.assertTrue(self.cam.isOpen())

    def test_a_timeout_from_a_camera_that_does_not_answer_is_a_loss(self):
        self.uptime.side_effect = RuntimeError('Given handle does not '
                                               'support the operation')
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR'):
            ok, frame = self.cam.read()
        self.assertFalse(ok)
        self.assertEqual(len(self.lost), 1)
        self.assertIn('does not answer', self.lost[0][0])
        self.assertIn('Given handle', self.lost[0][0])
        self.assertFalse(self.cam.isOpen())

    def test_a_failed_read_is_checked_too(self):
        self.cam._device.fetch.return_value.__enter__.side_effect = (
            RuntimeError('driver crash'))
        self.uptime.side_effect = RuntimeError('gone')
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR'):
            self.cam.read()
        self.assertEqual(len(self.lost), 1)

    def test_a_camera_without_such_a_node_is_never_lost(self):
        self.cam._probe = None
        self.uptime.side_effect = RuntimeError('gone')
        self.cam.read()
        self.assertEqual(self.lost, [])
        self.assertTrue(self.cam.isOpen())

    def test_no_probe_is_found_when_the_camera_does_not_say_what_changes(self):
        self.cam._changing = None
        self.assertIsNone(self.cam._findProbe())

    def test_a_lost_camera_answers_quietly(self):
        self.uptime.side_effect = RuntimeError('gone')
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR'):
            self.cam.read()
        self.assertEqual(self.cam.saferead(), (False, None))
        self.assertEqual(len(self.lost), 1)


# ---------------------------------------------------------------------------
# TestSet
# ---------------------------------------------------------------------------

class TestSet(unittest.TestCase):

    def test_set_boolean_feature(self):
        feature = _make_feature(_IBoolean, name='ReverseX')
        cam, _, _ = make_camera_with_node(feature)
        cam.set('ReverseX', True)
        self.assertEqual(feature.value, True)

    def test_set_integer_feature(self):
        feature = _make_feature(_IInteger, name='Width',
                                min=64, max=1920, inc=4)
        cam, _, _ = make_camera_with_node(feature)
        cam.set('Width', 640)
        self.assertEqual(feature.value, 640)

    def test_set_float_feature(self):
        feature = _make_feature(_IFloat, name='Gamma', min=0.1, max=4.0)
        feature.has_inc.return_value = False
        cam, _, _ = make_camera_with_node(feature)
        cam.set('Gamma', 1.5)
        self.assertAlmostEqual(feature.value, 1.5)

    def test_set_string_feature(self):
        feature = _make_feature(_IString, name='DeviceUserID')
        cam, _, _ = make_camera_with_node(feature)
        cam.set('DeviceUserID', 'mycam')
        self.assertEqual(feature.value, 'mycam')

    def test_set_enumeration_valid_value(self):
        feature = _make_feature(_IEnumeration, name='PixelFormat')
        entry = MagicMock()
        entry.symbolic = 'Mono8'
        feature.entries = [entry]
        cam, _, _ = make_camera_with_node(feature)
        cam.set('PixelFormat', 'Mono8')
        feature.from_string.assert_called_once_with('Mono8')

    def test_set_enumeration_invalid_value_logs_warning(self):
        feature = _make_feature(_IEnumeration, name='PixelFormat')
        entry = MagicMock()
        entry.symbolic = 'Mono8'
        feature.entries = [entry]
        cam, _, _ = make_camera_with_node(feature)
        with self.assertLogs('QVideo.cameras.Genicam._nodes',
                             level='WARNING'):
            cam.set('PixelFormat', 'BadValue')

    def test_set_readonly_feature_does_not_write(self):
        feature = _make_feature(_IInteger, name='Width', mode=_EAccessMode.RO,
                                min=64, max=1920, inc=4)
        cam, _, _ = make_camera_with_node(feature)
        cam.set('Width', 640)
        self.assertNotEqual(feature.value, 640)

    def test_set_stops_and_restarts_protected_feature(self):
        feature = _make_feature(_IInteger, name='Width',
                                min=64, max=1920, inc=4)
        # Mode changes: RW before start → RO after start (protected),
        # then RO during registration.  QCamera.set reads the shape before
        # the setter (4th call) and after it (6th call), because Width is a
        # shape property; the setter also checks access mode at runtime (5th
        # call) but proceeds because Width is protected.
        feature.node.get_access_mode.side_effect = [
            _EAccessMode.RW,  # _scanModes pre-start
            _EAccessMode.RO,  # _scanModes post-start → protected
            _EAccessMode.RO,  # _registerFeatures
            _EAccessMode.RO,  # the width getter, for the shape before
            _EAccessMode.RO,  # setter runtime check
            _EAccessMode.RO,  # the width getter, for the shape after
        ]
        device = _make_device()
        root = MagicMock(spec=_ICategory)
        root.features = [feature]
        device.remote_device.node_map.get_node.return_value = root
        cam, _, device = make_camera(device=device)
        device.stop.reset_mock()
        device.start.reset_mock()
        cam.set('Width', 640)
        device.stop.assert_called_once()
        device.start.assert_called_once()

    def test_a_refused_protected_feature_restarts_the_camera(self):
        cam, _, device = make_camera()
        cam._protected = {'PixelFormat'}
        feature = _make_feature(_IInteger, name='PixelFormat')
        device.start.reset_mock()
        nodes = sys.modules['QVideo.cameras.Genicam._nodes']
        with (patch.object(nodes, 'write', side_effect=RuntimeError),
              self.assertRaises(RuntimeError)):
            cam._makeSetter(feature, 'PixelFormat')('BayerGR8')
        device.start.assert_called_once()

    def test_set_warns_when_feature_becomes_readonly_at_runtime(self):
        feature = _make_feature(_IInteger, name='Gamma', min=0, max=4, inc=1)
        # RW at registration, then RO at runtime (e.g. auto-mode enabled).
        feature.node.get_access_mode.side_effect = [
            _EAccessMode.RW,  # _scanModes pre-start
            _EAccessMode.RW,  # _scanModes post-start (not protected)
            _EAccessMode.RW,  # _registerFeatures
            _EAccessMode.RO,  # setter runtime check → should warn and skip
        ]
        cam, _, _ = make_camera_with_node(feature)
        with self.assertLogs('QVideo.cameras.Genicam._camera',
                             level='WARNING'):
            cam.set('Gamma', 2)
        self.assertNotEqual(feature.value, 2)

    def test_set_unknown_key_does_nothing(self):
        cam, _, _ = make_camera()
        with self.assertLogs('QVideo', level='ERROR'):
            cam.set('Nonexistent', 42)


# ---------------------------------------------------------------------------
# TestGet
# ---------------------------------------------------------------------------

class TestLevels(unittest.TestCase):

    '''The range of the pixels, which follows the pixel format.'''

    def levels_after(self, pixel_format):
        feature = _make_feature(_IEnumeration, name='PixelFormat')
        feature.to_string.return_value = pixel_format
        cam, _, _ = make_camera_with_node(feature)
        return cam, feature

    def test_the_levels_of_each_format(self):
        levels = {'Mono8': None, 'Mono10': (0, 1023), 'Mono12p': (0, 4095),
                  'Mono14': (0, 16383), 'Mono16': None, 'BayerRG12': (0, 4095),
                  'RGB8Packed': None, None: None}
        for name, want in levels.items():
            with self.subTest(name=name):
                self.assertEqual(_pixelLevels(name), want)

    def test_a_12_bit_format_has_levels_at_open(self):
        cam, _ = self.levels_after('Mono12')
        self.assertEqual(cam.levels, (0, 4095))

    def test_an_8_bit_format_has_no_levels(self):
        cam, _ = self.levels_after('Mono8')
        self.assertIsNone(cam.levels)

    def test_a_new_pixel_format_changes_the_levels(self):
        cam, feature = self.levels_after('Mono8')
        feature.to_string.return_value = 'Mono10p'
        cam.set('PixelFormat', 'Mono10p')
        self.assertEqual(cam.levels, (0, 1023))

    def test_the_levels_are_not_read_from_the_camera_for_each_frame(self):
        cam, feature = self.levels_after('Mono12')
        feature.to_string.reset_mock()
        for _ in range(3):
            cam.read()
        feature.to_string.assert_not_called()


class TestGet(unittest.TestCase):

    def test_get_integer_returns_value(self):
        feature = _make_feature(_IInteger, name='Width', value=640)
        cam, _, _ = make_camera_with_node(feature)
        self.assertEqual(cam.get('Width'), 640)

    def test_get_emits_property_value_signal(self):
        feature = _make_feature(_IInteger, name='Width', value=640)
        cam, _, _ = make_camera_with_node(feature)
        spy = record(cam.propertyValue)
        cam.get('Width')
        self.assertEqual(len(spy), 1)
        self.assertEqual(spy[0][0], 'Width')

    def test_get_enumeration_returns_string(self):
        feature = _make_feature(_IEnumeration, name='PixelFormat')
        feature.to_string.return_value = 'Mono8'
        cam, _, _ = make_camera_with_node(feature)
        self.assertEqual(cam.get('PixelFormat'), 'Mono8')

    def test_get_ni_feature_not_registered(self):
        feature = _make_feature(_IInteger, name='Width', mode=_EAccessMode.NI)
        cam, _, _ = make_camera_with_node(feature)
        self.assertNotIn('Width', cam.properties)

    def test_get_unknown_key_returns_none(self):
        cam, _, _ = make_camera()
        with self.assertLogs('QVideo', level='ERROR'):
            result = cam.get('Nonexistent')
        self.assertIsNone(result)


# ---------------------------------------------------------------------------
# TestExecute
# ---------------------------------------------------------------------------

class TestExecute(unittest.TestCase):

    def test_executes_command_node(self):
        feature = _make_feature(_ICommand, name='AcquisitionStop')
        cam, _, _ = make_camera_with_node(feature)
        cam.execute('AcquisitionStop')
        feature.execute.assert_called_once()

    def test_non_command_node_not_executed(self):
        feature = _make_feature(_IInteger, name='Width',
                                min=64, max=1920, inc=4)
        cam, _, _ = make_camera_with_node(feature)
        with self.assertLogs('QVideo', level='ERROR'):
            cam.execute('Width')
        feature.execute.assert_not_called()


# ---------------------------------------------------------------------------
# TestIsReadwrite
# ---------------------------------------------------------------------------

class TestRegisters(unittest.TestCase):
    '''Register nodes are raw bytes of camera memory, read-only here.'''

    def register(self, data=b'\x0a\x1b\xff', length=None, **kw):
        feature = _make_feature(_IRegister, name='UserData', length=(
            len(data) if length is None else length), address=0x400, **kw)
        feature.get.return_value = data
        return feature

    def test_a_register_reads_as_hexadecimal_text(self):
        cam, _, _ = make_camera_with_node(self.register())
        self.assertEqual(cam.get('UserData'), '0a 1b ff')

    def test_a_register_cannot_be_written(self):
        feature = self.register()
        cam, _, _ = make_camera_with_node(feature)
        with self.assertLogs('QVideo.lib.qcamera', level='WARNING'):
            cam.set('UserData', '00')
        feature.set.assert_not_called()

    def test_a_long_register_is_reported_by_size_and_not_read(self):
        feature = self.register(length=4096)
        cam, _, _ = make_camera_with_node(feature)
        self.assertEqual(cam.get('UserData'), '<4096 bytes>')
        feature.get.assert_not_called()

    def test_a_register_that_cannot_be_read_is_not_registered(self):
        feature = self.register(mode=_EAccessMode.WO)
        cam, _, _ = make_camera_with_node(feature)
        self.assertNotIn('UserData', cam.properties)

    def test_the_state_of_a_register(self):
        feature = self.register()
        device = _make_device()
        cam, _, device = make_camera(device=device)
        device.remote_device.node_map.get_node.return_value = feature
        self.assertEqual(cam.nodeState(['UserData'])['UserData'], dict(
            access=_EAccessMode.RW, writable=True, kind='register',
            length=3, address=0x400, value='0a 1b ff'))


class TestState(unittest.TestCase):
    '''The state of a node, read under the device lock.'''

    def state_of(self, feature):
        cam, _, device = make_camera()
        device.remote_device.node_map.get_node.return_value = feature
        name = feature.node.name
        return cam, cam.nodeState([name])[name]

    def test_integer(self):
        feature = _make_feature(_IInteger, name='Width', value=640,
                                min=64, max=1920, inc=4)
        _, state = self.state_of(feature)
        self.assertEqual(state, dict(access=_EAccessMode.RW, writable=True,
                                     kind='int', min=64, max=1920, inc=4,
                                     value=640))

    def test_float_with_increment(self):
        feature = _make_feature(_IFloat, name='Gamma', value=1.,
                                min=.1, max=4., inc=.1)
        feature.has_inc.return_value = True
        _, state = self.state_of(feature)
        self.assertEqual((state['kind'], state['inc']), ('float', .1))

    def test_float_without_increment(self):
        feature = _make_feature(_IFloat, name='Gamma', value=1.,
                                min=.1, max=4.)
        feature.has_inc.return_value = False
        _, state = self.state_of(feature)
        self.assertIsNone(state['inc'])

    def test_enumeration(self):
        feature = _make_feature(_IEnumeration, name='PixelFormat')
        feature.to_string.return_value = 'Mono8'
        entry = MagicMock()
        entry.symbolic = 'Mono8'
        feature.entries = [entry]
        _, state = self.state_of(feature)
        self.assertEqual(state['kind'], 'enum')
        self.assertEqual(state['entries'], ['Mono8'])
        self.assertEqual(state['value'], 'Mono8')

    def test_command_has_neither_value_nor_limits(self):
        feature = _make_feature(_ICommand, name='AcquisitionStop')
        _, state = self.state_of(feature)
        self.assertEqual(state, dict(access=_EAccessMode.RW, writable=True,
                                     kind='other'))

    def test_unreadable_node_reports_no_value(self):
        feature = _make_feature(_IInteger, name='Width', mode='WO',
                                min=0, max=1, inc=1)
        feature.value = None
        _, state = self.state_of(feature)
        self.assertNotIn('value', state)

    def test_state_waits_for_a_read_in_progress(self):
        feature = _make_feature(_IInteger, name='Width', value=1,
                                min=0, max=1, inc=1)
        cam, _, device = make_camera()
        device.remote_device.node_map.get_node.return_value = feature
        done = threading.Event()
        thread = threading.Thread(
            target=lambda: (cam.nodeState(['Width']), done.set()))
        with cam._mutex:
            thread.start()
            self.assertFalse(done.wait(0.1))
        self.assertTrue(done.wait(1))
        thread.join()


# ---------------------------------------------------------------------------
# TestNodeKind
# ---------------------------------------------------------------------------

class TestNodeKind(unittest.TestCase):
    '''One place decides what kind of node a feature is.'''

    def kind(self, ftype):
        return _nodes_module.nodeKind(_make_feature(ftype))

    def test_each_type_of_node_has_its_kind(self):
        kinds = {_ICategory: 'group', _ICommand: 'action',
                 _IEnumeration: 'enum', _IBoolean: 'bool',
                 _IInteger: 'int', _IFloat: 'float', _IString: 'str',
                 _IRegister: 'register', _IValue: 'other'}
        for ftype, kind in kinds.items():
            with self.subTest(ftype=ftype.__name__):
                self.assertEqual(self.kind(ftype), kind)

    def test_an_enumeration_that_is_also_an_integer_is_an_enumeration(self):
        # In Spinnaker's binding IEnumeration inherits from IInteger.
        class SpinnakerEnumeration(_IEnumeration, _IInteger):
            pass

        self.assertEqual(self.kind(SpinnakerEnumeration), 'enum')

    def test_every_value_kind_has_a_python_type(self):
        self.assertEqual(_nodes_module.PTYPES,
                         {'enum': str, 'bool': bool, 'int': int,
                          'float': float, 'str': str, 'register': str})


# ---------------------------------------------------------------------------
# TestWidthHeight
# ---------------------------------------------------------------------------

class TestWidthHeight(unittest.TestCase):

    def _make_dim_feature(self, name, value):
        return _make_feature(_IInteger, name=name,
                             value=value, min=64, max=4096, inc=4)

    def test_width_getter(self):
        feature = self._make_dim_feature('Width', 640)
        cam, _, _ = make_camera_with_node(feature)
        self.assertEqual(cam.width, 640)

    def test_height_getter(self):
        feature = self._make_dim_feature('Height', 480)
        cam, _, _ = make_camera_with_node(feature)
        self.assertEqual(cam.height, 480)

    def _camera_with_both(self):
        '''A camera with a Width of 640 and a Height of 480.'''
        features = [self._make_dim_feature('Width', 640),
                    self._make_dim_feature('Height', 480)]
        device = _make_device()
        root = MagicMock(spec=_ICategory)
        root.features = features
        device.remote_device.node_map.get_node.return_value = root
        cam, _, _ = make_camera(device=device)
        return cam

    def test_a_new_width_announces_the_new_shape(self):
        cam = self._camera_with_both()
        spy = record(cam.shapeChanged)
        cam.set('Width', 800)
        self.assertEqual(spy, [(QtCore.QSize(800, 480),)])

    def test_a_new_height_announces_the_new_shape(self):
        cam = self._camera_with_both()
        spy = record(cam.shapeChanged)
        cam.set('Height', 600)
        self.assertEqual(spy, [(QtCore.QSize(640, 600),)])

    def test_the_same_size_announces_nothing(self):
        cam = self._camera_with_both()
        spy = record(cam.shapeChanged)
        cam.set('Width', 640)
        cam.set('Height', 480)
        self.assertEqual(spy, [])


class TestAliases(unittest.TestCase):
    '''The lowercase names that every camera shares, for the SFNC nodes.'''

    def camera(self, *names):
        features = [_make_feature(_IInteger, name=name, value=7, min=1,
                                  max=9, inc=1) for name in names]
        device = _make_device()
        root = MagicMock(spec=_ICategory)
        root.features = features
        device.remote_device.node_map.get_node.return_value = root
        cam, _, _ = make_camera(device=device)
        return cam

    def test_the_standard_names_stand_for_the_nodes_that_exist(self):
        cam = self.camera('Width', 'Height', 'AcquisitionFrameRate')
        self.assertEqual(cam.aliases, {'width': 'Width', 'height': 'Height',
                                       'fps': 'AcquisitionFrameRate'})

    def test_an_alias_is_not_a_property_and_is_not_a_setting(self):
        cam = self.camera('Width', 'Height')
        self.assertNotIn('width', cam.properties)
        self.assertNotIn('width', cam.settings)
        self.assertIn('Width', cam.settings)

    def test_a_node_that_the_camera_lacks_has_no_alias(self):
        cam = self.camera('Width')
        self.assertEqual(cam.aliases, {'width': 'Width'})

    def test_the_first_choice_of_frame_rate_node_wins(self):
        cam = self.camera('AcquisitionFrameRateAbs', 'AcquisitionFrameRate')
        self.assertEqual(cam.aliases['fps'], 'AcquisitionFrameRate')

    def test_the_older_frame_rate_node_serves_when_it_is_alone(self):
        cam = self.camera('AcquisitionFrameRateAbs')
        self.assertEqual(cam.aliases['fps'], 'AcquisitionFrameRateAbs')

    def test_the_shape_is_found_through_the_aliases(self):
        cam = self.camera('Width', 'Height')
        self.assertEqual(cam.shape, QtCore.QSize(7, 7))

    def test_setting_an_alias_signals_the_shape_like_its_node(self):
        cam = self.camera('Width', 'Height')
        spy = record(cam.shapeChanged)
        cam.set('width', 8)
        cam.set('height', 9)
        self.assertEqual(spy, [(QtCore.QSize(8, 7),), (QtCore.QSize(8, 9),)])

    def test_another_property_does_not_signal_the_shape(self):
        cam = self.camera('Width', 'Gain')
        spy = record(cam.shapeChanged)
        cam.set('Gain', 7)
        self.assertEqual(len(spy), 0)





class TestActualFps(unittest.TestCase):
    '''The rate that the camera reports it delivers.'''

    def make(self, **nodes):
        '''A camera with the requested rate and the given nodes.'''
        cam, _, _ = make_camera()
        cam.registerProperty('fps', getter=lambda: 30., setter=None)
        for name, value in nodes.items():
            if isinstance(value, Exception):
                def getter(error=value):
                    raise error
            else:
                def getter(number=value):
                    return number
            cam.registerProperty(name, getter=getter, setter=None)
        return cam

    def test_the_resulting_rate_is_reported(self):
        cam = self.make(AcquisitionResultingFrameRate=24.5)
        self.assertEqual(cam.actualFps, 24.5)

    def test_the_standard_name_comes_first(self):
        cam = self.make(AcquisitionResultingFrameRate=24.,
                        ResultingFrameRateAbs=10.)
        self.assertEqual(cam.actualFps, 24.)

    def test_older_firmware_names_are_used(self):
        cam = self.make(ResultingFrameRateAbs=18.)
        self.assertEqual(cam.actualFps, 18.)

    def test_the_requested_rate_is_the_fallback(self):
        self.assertEqual(self.make().actualFps, 30.)

    def test_a_node_that_cannot_be_read_is_skipped(self):
        cam = self.make(AcquisitionResultingFrameRate=RuntimeError('busy'),
                        ResultingFrameRateAbs=18.)
        self.assertEqual(cam.actualFps, 18.)

    def test_a_node_that_is_not_positive_is_skipped(self):
        cam = self.make(AcquisitionResultingFrameRate=0.)
        self.assertEqual(cam.actualFps, 30.)

    def test_the_requested_rate_is_unchanged(self):
        cam = self.make(AcquisitionResultingFrameRate=24.)
        self.assertEqual(cam.fps, 30.)


if __name__ == '__main__':
    unittest.main()


class TestStates(unittest.TestCase):
    '''Several nodes are read together, under one hold of the lock.'''

    def camera(self):
        features = {name: _make_feature(_IInteger, name=name, value=1,
                                        min=0, max=2, inc=1)
                    for name in ('Width', 'Height')}
        cam, _, device = make_camera()
        device.remote_device.node_map.get_node.side_effect = features.get
        return cam

    def test_the_old_name_works_with_a_warning(self):
        with self.assertWarnsRegex(DeprecationWarning, 'nodeState'):
            states = self.camera().states(['Width'])
        self.assertEqual(set(states), {'Width'})

    def test_one_name_must_be_in_a_list(self):
        with self.assertRaises(TypeError):
            self.camera().nodeState('Width')

    def test_one_state_per_name(self):
        states = self.camera().nodeState(['Width', 'Height'])
        self.assertEqual(set(states), {'Width', 'Height'})
        self.assertEqual(states['Height']['value'], 1)

    def test_the_lock_is_taken_once(self):
        '''A reader that queues for the lock once for every node is slow;
        the nested entries of the thread that holds it do not queue.'''
        cam = self.camera()
        real, depth, outermost = cam._mutex, [0], [0]

        class Counting:
            def __enter__(self):
                if depth[0] == 0:
                    outermost[0] += 1
                depth[0] += 1
                return real.__enter__()

            def __exit__(self, *exc):
                depth[0] -= 1
                return real.__exit__(*exc)

            _is_owned = staticmethod(real._is_owned)

        cam._mutex = Counting()
        cam.nodeState(['Width', 'Height'])
        self.assertEqual(outermost[0], 1)

    def test_a_node_is_writable_when_it_is_read_write(self):
        cam = self.camera()
        self.assertTrue(cam.nodeState(['Width'])['Width']['writable'])

    def test_a_protected_node_is_writable(self):
        cam = self.camera()
        cam._protected = {'Width'}
        node = cam.node('Width')
        node.node.get_access_mode.return_value = _EAccessMode.RO
        self.assertTrue(cam.nodeState(['Width'])['Width']['writable'])


class TestChanges(unittest.TestCase):
    '''The camera asks what changed only when something can have.'''

    def setUp(self):
        self.cam, _, _ = make_camera()
        self.now = [100.]
        self.values = {'ExposureAuto': 'Once', 'Gain': 1.,
                       'DeviceUptime': 5}
        clock = SimpleNamespace(monotonic=lambda: self.now[0],
                                sleep=lambda s: None)
        patcher = patch.object(_cam_module, 'time', clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        for name, value in self.values.items():
            self.cam.registerProperty(
                name, lambda name=name: self.values[name], None,
                type(value))
        self.poll = self.cam._nodeMap.poll

    def tick(self, seconds=0.5):
        self.now[0] += seconds
        return self.cam._changes()

    def test_nothing_is_asked_until_something_is_watched(self):
        self.assertIsNone(self.tick())
        self.poll.assert_not_called()

    def test_watching_arms_the_camera_and_reports_nothing_new(self):
        self.cam.watch(['Gain'])
        self.assertIsNone(self.tick())
        self.poll.assert_called_once()

    def test_only_what_can_change_by_itself_is_read(self):
        reads = []
        for name in ('Gain', 'DeviceUptime'):
            self.cam.properties[name].getter = (
                lambda name=name: reads.append(name) or self.values[name])
        self.cam._changing = frozenset({'Gain'})
        self.cam.watch(['Gain', 'DeviceUptime'])
        reads.clear()
        self.tick()
        self.assertEqual(reads, ['Gain'])

    def test_everything_watched_is_read_when_the_camera_does_not_say(self):
        reads = []
        for name in ('Gain', 'DeviceUptime'):
            self.cam.properties[name].getter = (
                lambda name=name: reads.append(name) or self.values[name])
        self.cam._changing = None
        self.cam.watch(['Gain', 'DeviceUptime'])
        reads.clear()
        self.tick()
        self.assertCountEqual(reads, ['Gain', 'DeviceUptime'])

    def test_a_value_the_camera_changed_is_reported(self):
        self.cam.watch(['Gain'])
        self.tick()
        self.values['Gain'] = 2.
        self.assertEqual(self.tick(), {'Gain': 2.})

    def test_only_watched_properties_are_reported(self):
        self.cam.watch(['Gain'])
        self.tick()
        self.values['ExposureAuto'] = 'Off'
        self.assertIsNone(self.tick())

    def test_the_node_map_is_told_how_long_it_has_been(self):
        self.cam.watch(['Gain'])
        self.tick()
        self.tick(0.5)
        self.assertEqual(self.poll.call_args[0][0], 500)

    def test_it_is_not_asked_more_often_than_the_period(self):
        self.cam.watch(['Gain'])
        self.tick()
        self.tick(0.1)
        self.assertEqual(self.poll.call_count, 1)

    def test_it_stops_asking_after_quiet_polls(self):
        self.cam.watch(['Gain'])
        for _ in range(self.cam.QUIET):
            self.tick()
        self.poll.reset_mock()
        self.tick()
        self.poll.assert_not_called()

    def test_an_automatic_mode_keeps_it_asking(self):
        self.cam.watch(['ExposureAuto', 'Gain'])
        for _ in range(self.cam.QUIET + 3):
            self.tick()
        self.poll.reset_mock()
        self.tick()
        self.poll.assert_called_once()

    def test_it_stops_when_the_automatic_mode_ends(self):
        self.cam.watch(['ExposureAuto', 'Gain'])
        self.tick()
        self.values['ExposureAuto'] = 'Off'
        self.assertEqual(self.tick(), {'ExposureAuto': 'Off'})
        for _ in range(self.cam.QUIET):
            self.tick()
        self.poll.reset_mock()
        self.tick()
        self.poll.assert_not_called()

    def test_a_write_to_the_camera_arms_it_again(self):
        self.cam.watch(['Gain'])
        for _ in range(self.cam.QUIET):
            self.tick()
        self.cam.registerProperty('Other', lambda: 1, lambda v: None, int)
        self.cam.set('Other', 2)
        self.poll.reset_mock()
        self.tick()
        self.poll.assert_called_once()

    def test_a_write_arms_nothing_when_nothing_is_watched(self):
        self.cam.registerProperty('Other', lambda: 1, lambda v: None, int)
        self.cam.set('Other', 2)
        self.tick()
        self.poll.assert_not_called()

    def test_a_counter_that_runs_all_the_time_is_no_reason_to_ask(self):
        self.cam.watch(['Gain', 'DeviceUptime'])
        self.tick()
        for _ in range(self.cam.QUIET):
            self.values['DeviceUptime'] += 1
            self.tick()
        self.poll.reset_mock()
        self.tick()
        self.poll.assert_not_called()

    def test_a_poll_that_fails_changes_nothing(self):
        self.cam.watch(['Gain'])
        self.poll.side_effect = RuntimeError('lost')
        self.values['Gain'] = 3.
        self.assertIsNone(self.tick())

    def test_the_frame_read_reports_the_change(self):
        self.cam.watch(['Gain'])
        self.tick()
        self.values['Gain'] = 4.
        self.now[0] += 0.5
        heard = record(self.cam.propertiesChanged)
        with patch.object(self.cam, 'read',
                          return_value=(True, np.zeros((2, 2)))):
            self.cam.saferead()
        self.assertEqual(heard, [({'Gain': 4.},)])


class TestNewestFrames(unittest.TestCase):
    '''A live view gets the newest frame, not a queue of old ones.'''

    def test_the_stream_delivers_the_newest_frame(self):
        cam, _, device = make_camera()
        stream = device.data_streams[0].node_map
        self.assertEqual(stream.StreamBufferHandlingMode.value, 'NewestOnly')

    def test_a_producer_without_the_setting_still_opens(self):
        cam, _, device = make_camera()
        device.data_streams = []
        cam._keepNewestFrames()


# ---------------------------------------------------------------------------
# TestSelfChanging
# ---------------------------------------------------------------------------

class _FakeNode:
    def __init__(self, polling, dependent=None):
        self.polling_time = polling
        self._properties = ({'pDependent': [dependent, '']}
                            if dependent is not None else {})

    @property
    def property_names(self):
        return tuple(self._properties)

    def get_property(self, name):
        return self._properties[name]


class TestSelfChanging(unittest.TestCase):

    def nodeMap(self, *nodes):
        return SimpleNamespace(
            nodes=[SimpleNamespace(node=node) for node in nodes])

    def test_what_depends_on_a_polled_node_can_change(self):
        nodeMap = self.nodeMap(
            _FakeNode(500, 'ExposureTime\tGain'),
            _FakeNode(1000, 'DeviceUptime'),
            _FakeNode(-1, 'Width'))
        self.assertEqual(_nodes_module.selfChanging(nodeMap),
                         {'ExposureTime', 'Gain', 'DeviceUptime'})

    def test_a_polled_node_nothing_depends_on_adds_nothing(self):
        nodeMap = self.nodeMap(_FakeNode(500), _FakeNode(500, 'Gain'))
        self.assertEqual(_nodes_module.selfChanging(nodeMap), {'Gain'})

    def test_no_polled_node_means_that_nothing_is_known(self):
        nodeMap = self.nodeMap(_FakeNode(-1, 'Width'))
        self.assertIsNone(_nodes_module.selfChanging(nodeMap))

    def test_a_node_map_that_cannot_be_read_means_that_nothing_is_known(self):
        self.assertIsNone(_nodes_module.selfChanging(object()))
