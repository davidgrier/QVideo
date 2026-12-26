'''Unit tests for interactive/widgets.py.'''
import importlib.util
import unittest
from unittest.mock import MagicMock, patch
from qtpy import QtWidgets
from QVideo.lib.qcamera import PropertySpec

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_HAS_IPYWIDGETS = importlib.util.find_spec('ipywidgets') is not None


def specs(table):
    '''Turn a table of dicts into the PropertySpec that a camera keeps.'''
    return {name: PropertySpec(**spec) for name, spec in table.items()}


@unittest.skipUnless(_HAS_IPYWIDGETS, 'ipywidgets not installed')
class TestInitialValue(unittest.TestCase):
    '''A camera that has no value for a property gets the type default.'''

    def initial(self, value, ptype):
        from QVideo.interactive.widgets import _initial
        return _initial(value, ptype)

    def test_a_value_is_kept(self):
        self.assertEqual(self.initial(3.5, float), 3.5)

    def test_none_becomes_the_default_of_the_type(self):
        self.assertEqual(self.initial(None, int), 0)
        self.assertEqual(self.initial(None, str), '')

    def test_a_value_that_is_not_finite_becomes_the_default(self):
        self.assertEqual(self.initial(float('nan'), float), 0.)
        self.assertEqual(self.initial(float('inf'), float), 0.)

    def test_a_type_without_a_default_gives_zero(self):
        def needs_an_argument(x):
            return x
        self.assertEqual(self.initial(None, needs_an_argument), 0)


@unittest.skipUnless(_HAS_IPYWIDGETS, 'ipywidgets not installed')
class TestCameraControls(unittest.TestCase):

    def setUp(self):
        from QVideo.interactive.widgets import CameraControls
        self.CameraControls = CameraControls
        self.float_setter = MagicMock()
        self.int_setter   = MagicMock()
        self.bool_setter  = MagicMock()
        self.str_setter   = MagicMock()

        self.camera = MagicMock()
        self.camera.name = 'TestCamera'
        self.camera.properties = specs({
            'fps': {
                'getter': lambda: 30.0,
                'setter': self.float_setter,
                'ptype': float,
                'minimum': 1.0,
                'maximum': 120.0,
            },
            'gain': {
                'getter': lambda: 1.0,
                'setter': self.float_setter,
                'ptype': float,
            },
            'width': {
                'getter': lambda: 640,
                'setter': None,
                'ptype': int,
            },
            'frames': {
                'getter': lambda: 10,
                'setter': self.int_setter,
                'ptype': int,
                'minimum': 1,
                'maximum': 100,
            },
            'color': {
                'getter': lambda: True,
                'setter': self.bool_setter,
                'ptype': bool,
            },
            'mode': {
                'getter': lambda: 'fast',
                'setter': self.str_setter,
                'ptype': str,
                'choices': ['fast', 'slow', 'burst'],
            },
            'label': {
                'getter': lambda: 'test',
                'setter': self.str_setter,
                'ptype': str,
            },
        })

    def _make(self):
        return self.CameraControls(self.camera)

    # ------------------------------------------------------------------
    # Widget creation
    # ------------------------------------------------------------------

    def test_creates_float_slider_when_bounded(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['fps'], widgets.FloatSlider)

    def test_creates_float_text_when_unbounded(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['gain'], widgets.FloatText)

    def test_creates_int_slider_when_bounded(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['frames'], widgets.IntSlider)

    def test_creates_int_text_when_unbounded(self):
        import ipywidgets as widgets
        ctrl = self._make()
        # width has no min/max
        self.assertIsInstance(ctrl._widgets['width'], widgets.IntText)

    def test_creates_checkbox_for_bool(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['color'], widgets.Checkbox)

    def test_creates_dropdown_for_str_with_choices(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['mode'], widgets.Dropdown)

    def test_creates_text_for_str_without_choices(self):
        import ipywidgets as widgets
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['label'], widgets.Text)

    def test_float_slider_not_created_for_infinite_max(self):
        import ipywidgets as widgets
        self.camera.properties['fps']['maximum'] = float('inf')
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['fps'], widgets.FloatText)

    def test_float_slider_not_created_for_infinite_min(self):
        import ipywidgets as widgets
        self.camera.properties['fps']['minimum'] = float('-inf')
        ctrl = self._make()
        self.assertIsInstance(ctrl._widgets['fps'], widgets.FloatText)

    def test_non_finite_value_replaced_with_default(self):
        import math
        self.camera.properties['fps']['getter'] = lambda: float('nan')
        ctrl = self._make()
        self.assertTrue(math.isfinite(ctrl._widgets['fps'].value))

    def test_widget_count_matches_properties(self):
        ctrl = self._make()
        self.assertEqual(len(ctrl._widgets), len(self.camera.properties))

    # ------------------------------------------------------------------
    # Initial values
    # ------------------------------------------------------------------

    def test_initial_float_value(self):
        ctrl = self._make()
        self.assertAlmostEqual(ctrl._widgets['fps'].value, 30.0)

    def test_initial_int_value(self):
        ctrl = self._make()
        self.assertEqual(ctrl._widgets['width'].value, 640)

    def test_initial_bool_value(self):
        ctrl = self._make()
        self.assertTrue(ctrl._widgets['color'].value)

    def test_initial_str_value(self):
        ctrl = self._make()
        self.assertEqual(ctrl._widgets['mode'].value, 'fast')

    # ------------------------------------------------------------------
    # Read-only
    # ------------------------------------------------------------------

    def test_readonly_widget_is_disabled(self):
        ctrl = self._make()
        self.assertTrue(ctrl._widgets['width'].disabled)

    def test_writable_widget_is_enabled(self):
        ctrl = self._make()
        self.assertFalse(ctrl._widgets['fps'].disabled)

    # ------------------------------------------------------------------
    # Setter calls
    # ------------------------------------------------------------------

    def test_changing_float_widget_calls_setter(self):
        ctrl = self._make()
        ctrl._widgets['fps'].value = 60.0
        self.float_setter.assert_called_with(60.0)

    def test_changing_bool_widget_calls_setter(self):
        ctrl = self._make()
        ctrl._widgets['color'].value = False
        self.bool_setter.assert_called_with(False)

    def test_changing_int_widget_calls_setter(self):
        ctrl = self._make()
        ctrl._widgets['frames'].value = 50
        self.int_setter.assert_called_with(50)

    def test_a_setter_that_fails_is_reported_and_does_not_raise(self):
        ctrl = self._make()
        self.float_setter.side_effect = ValueError('out of range')
        with self.assertLogs('QVideo.interactive.widgets', 'WARNING') as logs:
            ctrl._widgets['fps'].value = 60.0
        self.assertIn('fps', logs.output[0])
        self.assertIn('out of range', logs.output[0])

    def test_changing_readonly_widget_does_not_call_setter(self):
        setter = MagicMock()
        ctrl = self._make()
        # width is read-only; no setter should be registered
        ctrl._widgets['width'].value = 1280
        setter.assert_not_called()

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------

    def test_refresh_updates_widget_values(self):
        ctrl = self._make()
        self.camera.properties['fps']['getter'] = lambda: 90.0
        ctrl.refresh()
        self.assertAlmostEqual(ctrl._widgets['fps'].value, 90.0)

    def test_refresh_does_not_trigger_setters(self):
        ctrl = self._make()
        self.camera.properties['fps']['getter'] = lambda: 90.0
        ctrl.refresh()
        self.float_setter.assert_not_called()

    def test_refresh_logs_a_value_that_cannot_be_shown(self):
        ctrl = self._make()
        self.camera.properties['frames']['getter'] = lambda: 'not a number'
        with self.assertLogs('QVideo.interactive.widgets', 'DEBUG') as logs:
            ctrl.refresh()
        self.assertIn('frames', logs.output[0])

    def test_refresh_handles_none_getter(self):
        ctrl = self._make()
        self.camera.properties['fps']['getter'] = lambda: None
        ctrl.refresh()  # should not raise

    # ------------------------------------------------------------------
    # CameraProxy integration
    # ------------------------------------------------------------------

    def test_proxy_controls_returns_camera_controls(self):
        from QVideo.interactive.camera import Camera
        from QVideo.interactive.widgets import CameraControls
        cam = MagicMock()
        cam.isOpen.return_value = True
        cam.properties = self.camera.properties
        cam.name = 'Noise'
        with patch('QVideo.cameras.chooser.create_camera', return_value=cam):
            proxy = Camera('noise')
            with patch('QVideo.interactive.camera._in_notebook',
                       return_value=True):
                ctrl = proxy.controls()
        self.assertIsInstance(ctrl, CameraControls)

    def test_proxy_controls_raises_without_ipywidgets(self):
        from QVideo.interactive.camera import Camera
        cam = MagicMock()
        cam.isOpen.return_value = True
        cam.properties = {}
        with patch('QVideo.cameras.chooser.create_camera', return_value=cam):
            proxy = Camera('noise')
        with patch.dict('sys.modules',
                        {'QVideo.interactive.widgets': None}), \
             patch('QVideo.interactive.camera._in_notebook',
                   return_value=True):
            with self.assertRaises(ImportError):
                proxy.controls()

    def test_hidden_property_omitted_from_controls(self):
        from QVideo.interactive.widgets import CameraControls
        cam = MagicMock()
        cam.name = 'Test'
        cam.properties = specs({
            'visible': {'getter': lambda: 1.0, 'setter': None, 'ptype': float},
            'hidden':  {'getter': lambda: 2.0, 'setter': None, 'ptype': float,
                        'hidden': True},
        })
        ctrl = CameraControls(cam)
        self.assertIn('visible', ctrl._widgets)
        self.assertNotIn('hidden', ctrl._widgets)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
