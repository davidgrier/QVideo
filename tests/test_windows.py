'''Unit tests for interactive/windows.py and interactive/_display.py.'''
import os
import signal
import threading
import types
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from qtpy import QtCore, QtWidgets

from QVideo.cameras import chooser
from QVideo.interactive import windows
from QVideo.interactive._display import (Displayable, displayable,
                                         eightBits)
from QVideo.interactive.camera import Camera
from QVideo.lib import QVideoSource
from QVideo.lib.imageops import AutoLevels
from QVideo.tests.docs import block, run
from QVideo.tests.fakes import until


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class User(QtCore.QObject):

    '''Watches for the window, as a person does, and closes it.

    *ready* says when to close it, and *act* is what to do before.
    '''

    def __init__(self, ready=lambda window: True, act=lambda window: None):
        super().__init__()
        self.ready, self.act = ready, act
        self.windows = []
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self.look)
        self.timer.start(20)
        self.ticks = 0

    @QtCore.Slot()
    def look(self):
        window = next((w for w in QtWidgets.QApplication.topLevelWidgets()
                       if isinstance(w, windows._Window) and w.isVisible()),
                      None)
        if window is None:
            return
        self.ticks += 1
        if self.ready(window) or self.ticks > 500:
            self.timer.stop()
            self.windows.append(window)
            self.act(window)
            window.close()


class TestDisplayable(unittest.TestCase):

    def test_frames_of_a_camera_are_not_copied(self):
        for dtype in (np.uint8, np.uint16):
            frame = np.zeros((4, 4), dtype)
            self.assertIs(displayable(frame), frame)

    def test_true_is_white(self):
        shown = displayable(np.array([[True, False]]))
        self.assertEqual(shown.tolist(), [[255, 0]])
        self.assertEqual(shown.dtype, np.uint8)

    def test_other_numbers_are_rounded_and_saturate(self):
        shown = displayable(np.array([[-5., 1.6, 300., np.nan, np.inf]]))
        self.assertEqual(shown.tolist(), [[0, 2, 255, 0, 255]])

    def test_what_is_no_image_raises(self):
        with self.assertRaises(TypeError):
            displayable(3)
        for shape in ((4,), (1, 4, 4), (4, 4, 2)):
            with self.assertRaises(ValueError):
                displayable(np.zeros(shape))

    def test_a_mask_is_shown_in_a_notebook_too(self):
        mask = np.array([[True, False]])
        shown = eightBits(mask, 'auto', None, AutoLevels())
        self.assertEqual(shown.tolist(), [[255, 0]])

    def test_the_last_step_keeps_deep_frames(self):
        frame = np.zeros((4, 4), np.uint16)
        self.assertIs(Displayable()(frame), frame)

    def test_the_last_step_shows_why_there_is_no_picture(self):
        shown = Displayable()(np.zeros((1, 4, 4)))
        self.assertEqual(shown.ndim, 2)
        self.assertGreater(shown.max(), 0)


class TestLiveWindow(unittest.TestCase):

    def setUp(self):
        self.camera = Camera('Noise')
        self.addCleanup(self.camera.close)

    def view(self, ready=lambda window: True, act=lambda window: None,
             call=None):
        user = User(ready, act)
        result = (call or self.camera.live_view)()
        self.assertEqual(len(user.windows), 1)
        self.assertLess(user.ticks, 500, 'what was awaited did not come')
        return result

    @staticmethod
    def shown(window):
        return window.screen.image.image

    def test_a_function_runs_on_live_video(self):
        def white(frame):
            return np.full_like(frame, 255)

        self.camera.filters = [white]
        self.view(lambda w: self.shown(w) is not None
                  and self.shown(w).min() == 255)
        self.assertEqual(self.camera.filters, [white])

    def test_the_camera_can_be_read_afterwards(self):
        self.view()
        self.assertTrue(self.camera._camera.isOpen())
        self.assertIs(self.camera._camera.thread(), app.thread())
        self.assertEqual(self.camera.read().shape, (480, 640))

    def test_it_can_be_shown_again(self):
        for _ in range(3):
            self.view(lambda w: self.shown(w) is not None)

    def test_the_settings_are_kept(self):
        self.camera.blacklevel = 10
        self.view()
        self.assertEqual(self.camera.blacklevel, 10)

    def test_a_change_in_the_window_is_kept(self):
        def change(window):
            tree = window.findChild(windows.chooser.tree_class('noise'))
            tree._parameters['blacklevel'].setValue(17)

        self.view(act=change)
        self.assertEqual(self.camera.blacklevel, 17)

    def test_a_filter_that_fails_is_removed(self):
        def broken(frame):
            return frame.nonsense

        filters = self.camera.filters
        filters.append(broken)
        with self.assertLogs('QVideo.lib.qfilterpipeline', 'ERROR') as logs:
            self.view(lambda w: self.shown(w) is not None)
        self.assertIn('broken failed', logs.output[0])
        self.assertIs(self.camera.filters, filters)
        self.assertEqual(filters, [])

    def test_the_window_follows_the_shape_of_the_result(self):
        self.camera.filters = [lambda frame: frame[::2, ::4]]
        self.view(lambda w: w.screen._videoShape == QtCore.QSize(160, 240))

    def test_the_handle_has_the_stop_of_a_notebook(self):
        self.view().stop()
        self.camera.stop_live_view()

    def test_controls_are_beside_the_video(self):
        self.assertIsNone(self.view(call=self.camera.controls))

    def test_the_settings_of_a_tree_do_not_replace_those_of_the_script(self):
        cls = chooser.tree_class('noise')
        self.camera.blacklevel = 10
        camera = self.camera._camera

        class Eager(cls):
            _DEFAULT_SETTINGS = {'blacklevel': 50}

            def __init__(self, camera):
                camera.settings = self._DEFAULT_SETTINGS
                super().__init__(camera=camera)

        with patch.object(chooser, 'tree_class', return_value=Eager):
            tree = windows._makeTree('noise', camera)
        self.addCleanup(tree.stop)
        self.assertEqual(camera.blacklevel, 10)
        self.assertEqual(tree._parameters['blacklevel'].value(), 10)

    def test_a_setting_that_another_one_locks_is_kept_too(self):
        # As the gamma of a Blackfly, which GammaEnable locks.
        cls = chooser.tree_class('noise')
        camera = self.camera._camera
        values = {'gamma': 0.8, 'gammaenable': True}

        def setGamma(value):
            if values['gammaenable']:
                values['gamma'] = value

        camera.registerProperty('gamma', getter=lambda: values['gamma'],
                                setter=setGamma, ptype=float)
        camera.registerProperty(
            'gammaenable', getter=lambda: values['gammaenable'],
            setter=lambda value: values.update(gammaenable=value),
            ptype=bool)

        class Eager(cls):
            _DEFAULT_SETTINGS = {'gamma': 1., 'gammaenable': False}

            def __init__(self, camera):
                camera.settings = self._DEFAULT_SETTINGS
                super().__init__(camera=camera)

        with patch.object(chooser, 'tree_class', return_value=Eager):
            tree = windows._makeTree('noise', camera)
        self.addCleanup(tree.stop)
        self.assertEqual(values, {'gamma': 0.8, 'gammaenable': True})
        self.assertEqual(tree._parameters['gamma'].value(), 0.8)

    def test_the_frame_rate_can_be_controlled(self):
        cls = chooser.tree_class('noise')
        camera = self.camera._camera
        values = {'enable': False}
        camera.registerProperty(
            'AcquisitionFrameRateEnable', getter=lambda: values['enable'],
            setter=lambda value: values.update(enable=value), ptype=bool)

        class Eager(cls):
            _DEFAULT_SETTINGS = {'AcquisitionFrameRateEnable': True}

            def __init__(self, camera):
                camera.settings = self._DEFAULT_SETTINGS
                super().__init__(camera=camera)

        with patch.object(chooser, 'tree_class', return_value=Eager):
            tree = windows._makeTree('noise', camera)
        self.addCleanup(tree.stop)
        self.assertTrue(values['enable'])


class TestShow(unittest.TestCase):

    def show(self, *args):
        seen = []
        user = User(act=lambda w: seen.append(w.screen.image.image))
        with Camera('Noise') as camera:
            camera.show(*args)
        self.assertEqual(len(user.windows), 1)
        return seen[0]

    def test_a_new_frame(self):
        self.assertEqual(self.show().shape, (480, 640))

    def test_an_image_of_ones_own(self):
        image = np.full((20, 30), 7.4)
        self.assertTrue((self.show(image) == 7).all())

    def test_a_deep_image_is_scaled(self):
        image = np.full((20, 30), 1000, np.uint16)
        self.assertAlmostEqual(int(self.show(image, (0, 2000))[0, 0]), 127,
                               delta=1)

    def test_an_unknown_contrast_opens_no_window(self):
        with self.assertRaises(ValueError):
            windows.show(np.zeros((4, 4), np.uint16), 'bright')

    @unittest.skipIf(os.name == 'nt', 'no SIGINT to oneself on Windows')
    def test_an_interrupt_closes_the_window_and_ends_the_script(self):
        before = signal.getsignal(signal.SIGINT)
        timer = threading.Timer(
            0.3, lambda: os.kill(os.getpid(), signal.SIGINT))
        timer.start()
        with self.assertRaises(KeyboardInterrupt):
            windows.show(np.zeros((4, 4), np.uint8))
        self.assertIs(signal.getsignal(signal.SIGINT), before)


class TestAtThePrompt(unittest.TestCase):

    def shell(self, **attributes):
        shell = types.SimpleNamespace(
            **{'active_eventloop': None, 'enable_gui': MagicMock(),
               **attributes})
        with patch('IPython.get_ipython', return_value=shell):
            windows._keepResponsive()
        return shell.enable_gui

    def test_ipython_in_a_terminal_handles_the_events_of_qt(self):
        self.shell().assert_called_once_with('qt')

    def test_a_choice_of_the_user_is_left_alone(self):
        self.shell(active_eventloop='tk').assert_not_called()

    def test_a_kernel_is_left_alone(self):
        self.shell(kernel=object()).assert_not_called()

    def test_a_shell_that_cannot_is_no_error(self):
        self.shell(enable_gui=MagicMock(side_effect=NotImplementedError))

    def test_events_are_handled_after_the_window_is_closed(self):
        handled = []

        class Late(QtCore.QObject):
            @QtCore.Slot()
            def note(self):
                handled.append(1)

        late = Late()
        user = User(act=lambda w: QtCore.QTimer.singleShot(20, late.note))
        windows.show(np.zeros((4, 4), np.uint8))
        self.assertEqual(len(user.windows), 1)
        self.assertEqual(handled, [1])


class TestKeepOpen(unittest.TestCase):

    def source(self, keep):
        camera = chooser.create_camera('noise')
        self.addCleanup(camera.close)
        source = QVideoSource(camera)
        source.keepOpen = keep
        frames = []
        source.newFrame.connect(lambda *_: frames.append(1))
        source.start()
        self.assertTrue(until(lambda: frames))
        source.stop()
        return camera

    def test_a_source_closes_its_camera(self):
        self.assertFalse(self.source(False).isOpen())

    def test_unless_it_is_asked_not_to(self):
        camera = self.source(True)
        self.assertTrue(camera.isOpen())
        self.assertIs(camera.thread(), app.thread())


class TestGuide(unittest.TestCase):

    #: Close each window a moment after it opens, and use no real camera.
    CLOSE = '''
import QVideo
from qtpy import QtCore, QtWidgets
_Camera = QVideo.Camera
QVideo.Camera = lambda *_: _Camera('Noise')
app = QtWidgets.QApplication([])
def _close():
    for w in app.topLevelWidgets():
        if w.isVisible():
            w.close()
_timer = QtCore.QTimer()
_timer.timeout.connect(_close)
_timer.start(400)
'''

    def check(self, text, more=''):
        result = run(self.CLOSE + block('scripts.rst', text) + more)
        self.assertEqual(result.returncode, 0, result.stderr[-800:])
        self.assertNotIn('failed', result.stderr)

    def test_the_first_program(self):
        self.check('def edges', '\nassert frame.ndim == 2\n')

    def test_drawing_on_the_frame(self):
        self.check('def brightest')

    def test_a_filter_with_a_setting(self):
        self.check('threshold = ')


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
