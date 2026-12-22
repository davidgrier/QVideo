'''The contract that QVideo and QInstrument share, for a camera.'''
import threading
import time
import unittest
from functools import partial

from qtpy import QtWidgets
from QVideo.lib import QCamera

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class Camera(QCamera):

    def _initialize(self):
        return True

    def _deinitialize(self):
        pass

    def read(self):
        return False, None


def makeDevice():
    '''Return an open device that has no properties.'''
    return Camera().open()


def lose(device):
    '''Do what happens when the cable of *device* is pulled.'''
    device._deviceLost('unplugged')


# ---------------------------------------------------------------------------
# From here on this file is the same in QVideo and QInstrument: change both.
# ---------------------------------------------------------------------------

class TestPropertyContract(unittest.TestCase):

    '''What a camera of QVideo and an instrument of QInstrument both do.

    The contract is in ``STANDARDS.md``, "Properties of cameras and
    instruments".
    '''

    def setUp(self):
        self.device = device = makeDevice()
        self.addCleanup(device.close)
        self.values = {'power': 5., 'mode': 'slow', 'heat': 40.,
                       'mute': None}
        self.calls = []             # what reached the device
        for name in self.values:
            device.registerProperty(
                name, getter=partial(self.read, name),
                setter=None if name == 'heat' else partial(self.write, name),
                ptype=str if name == 'mode' else float, **META.get(name, {}))
        device.registerMethod('reset', partial(self.calls.append, 'reset'))

    def read(self, name):
        self.calls.append(f'read {name}')
        return self.values[name]

    def write(self, name, value):
        self.calls.append(f'write {name}')
        self.values[name] = value

    def announced(self):
        '''Return a list that collects what ``propertyValue`` says.'''
        values = []
        self.device.propertyValue.connect(
            lambda name, value: values.append((name, value)))
        return values

    def assertLogsOnce(self, level):
        '''Check that the block logs one message, at *level*.'''
        test = self

        class Once:
            def __enter__(self):
                self.logs = test.assertLogs(level='WARNING')
                self.watcher = self.logs.__enter__()

            def __exit__(self, *raised):
                self.logs.__exit__(*raised)
                if raised[0] is None:
                    test.assertEqual(
                        [r.levelname for r in self.watcher.records], [level])

        return Once()

    # -- what a property is ------------------------------------------

    def test_properties_gives_the_spec_of_each_name_in_order(self):
        properties = self.device.properties
        self.assertIsInstance(properties, dict)
        self.assertEqual(list(properties), ['power', 'mode', 'heat', 'mute'])

    def test_a_spec_has_what_was_registered(self):
        spec = self.device.properties['power']
        self.assertEqual((spec.minimum, spec.maximum, spec.step, spec.unit),
                         (0., 9., .5, 'mW'))
        self.assertIs(spec.ptype, float)
        self.assertEqual(spec.extra, {'note': 'x'})
        self.assertEqual(self.device.properties['mode'].choices,
                         ['slow', 'fast'])

    def test_a_field_that_was_not_given_is_none(self):
        spec = self.device.properties['heat']
        self.assertEqual((spec.minimum, spec.maximum, spec.step, spec.unit,
                          spec.choices, spec.setter), (None,) * 6)
        self.assertEqual(spec.extra, {})

    def test_the_range_and_the_choices_do_not_check_a_value(self):
        self.device.set('power', 99.)
        self.device.set('mode', 'other')
        self.assertEqual(self.values['power'], 99.)
        self.assertEqual(self.values['mode'], 'other')

    # -- what a device does ------------------------------------------

    def test_get_returns_the_value_and_announces_it(self):
        announced = self.announced()
        self.assertEqual(self.device.get('power'), 5.)
        self.assertEqual(announced, [('power', 5.)])

    def test_set_sets_the_value(self):
        self.device.set('power', 7.)
        self.assertEqual(self.device.get('power'), 7.)

    def test_state_has_every_value_that_can_be_read(self):
        announced = self.announced()
        self.assertEqual(self.device.state(),
                         {'power': 5., 'mode': 'slow', 'heat': 40.})
        self.assertEqual(announced, [])

    def test_state_reads_only_the_names_that_it_is_given(self):
        self.assertEqual(self.device.state(['heat', 'mute', 'bogus']),
                         {'heat': 40.})
        self.assertEqual(self.device.state(name for name in ['heat']),
                         {'heat': 40.})
        self.assertNotIn('read power', self.calls)
        with self.assertRaises(TypeError):
            self.device.state('heat')

    def test_settings_has_what_can_be_set(self):
        self.assertEqual(self.device.settings, {'power': 5., 'mode': 'slow'})

    def test_assigning_settings_sets_each_value_in_order(self):
        self.device.settings = {'mode': 'fast', 'power': 1.}
        self.assertEqual([call for call in self.calls if 'write' in call],
                         ['write mode', 'write power'])
        self.assertEqual(self.device.settings, {'power': 1., 'mode': 'fast'})
        with self.assertLogsOnce('ERROR'):
            self.device.settings = {'bogus': 1., 'power': 2.}
        self.assertEqual(self.values['power'], 2.)

    def test_execute_runs_a_method(self):
        self.assertEqual(list(self.device.methods), ['reset'])
        self.device.execute('reset')
        self.assertEqual(self.calls, ['reset'])

    # -- properties as attributes ------------------------------------

    def test_a_property_is_an_attribute(self):
        self.device.power = 7.
        self.assertEqual(self.device.power, 7.)
        self.assertEqual(self.values['power'], 7.)
        self.assertNotIn('power', self.device.__dict__)
        self.assertIn('power', dir(self.device))

    def test_a_misspelled_attribute_is_an_error(self):
        with self.assertRaisesRegex(AttributeError, 'powre') as caught:
            self.device.powre = 7.
        self.assertEqual(caught.exception.name, 'powre')
        self.assertIs(caught.exception.obj, self.device)
        with self.assertRaisesRegex(AttributeError, 'powre'):
            self.device.powre
        self.assertEqual(self.calls, [])

    def test_a_private_attribute_may_be_new(self):
        self.device._note = 'x'
        self.assertEqual(self.device._note, 'x')

    def test_a_constructor_may_add_an_attribute(self):

        class Special(type(self.device)):
            def __init__(self):
                super().__init__()
                self.note = 'x'

        device = Special()
        self.addCleanup(device.close)
        device.note = 'y'
        self.assertEqual(device.note, 'y')
        with self.assertRaises(AttributeError):
            device.other = 'x'

    def test_an_attribute_of_a_closed_device_is_none(self):
        self.device.close()
        self.assertIsNone(self.device.power)
        with self.assertLogsOnce('WARNING'):
            self.device.power = 1.
        self.assertEqual(self.calls, [])

    def test_a_read_only_attribute_is_not_set(self):
        with self.assertLogsOnce('WARNING'):
            self.device.heat = 1.
        self.assertEqual(self.device.heat, 40.)

    # -- what it does not do -----------------------------------------

    def test_an_unknown_name_is_an_error_in_the_log(self):
        with self.assertLogsOnce('ERROR'):
            self.assertIsNone(self.device.get('bogus'))
        with self.assertLogsOnce('ERROR'):
            self.device.set('bogus', 1.)
        with self.assertLogsOnce('ERROR'):
            self.device.execute('bogus')

    def test_a_read_only_property_is_not_set(self):
        with self.assertLogsOnce('WARNING'):
            self.device.set('heat', 1.)
        self.assertEqual(self.values['heat'], 40.)

    def test_a_closed_device_is_left_alone(self):
        announced = self.announced()
        self.device.close()
        self.assertEqual(self.device.state(), {})
        self.assertEqual(self.device.settings, {})
        self.assertIsNone(self.device.get('power'))
        with self.assertLogsOnce('WARNING'):
            self.device.set('power', 1.)
        with self.assertLogsOnce('WARNING'):
            self.device.execute('reset')
        self.assertEqual(self.calls, [])
        self.assertEqual(announced, [])

    def test_a_lost_device_is_closed_and_says_so_once(self):
        reasons = []
        self.device.lost.connect(reasons.append)
        with self.assertLogsOnce('ERROR'):
            lose(self.device)
            lose(self.device)
        self.assertEqual(len(reasons), 1)
        self.assertFalse(self.device.isOpen())

    def test_another_thread_may_ask(self):
        answers = []

        def ask():
            self.device.set('power', 3.)
            answers.append(self.device.get('power'))
            answers.append(self.device.state(['power']))

        thread = threading.Thread(target=ask, daemon=True)
        thread.start()
        deadline = time.monotonic() + 5.
        while thread.is_alive() and time.monotonic() < deadline:
            app.processEvents()
        self.assertEqual(answers, [3., {'power': 3.}])


META = {'power': dict(minimum=0., maximum=9., step=.5, unit='mW', note='x'),
        'mode': dict(choices=['slow', 'fast'])}


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
