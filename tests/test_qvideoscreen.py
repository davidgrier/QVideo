'''Unit tests for QVideoScreen.'''
import unittest
import numpy as np
from contextlib import contextmanager
from unittest.mock import MagicMock, patch
from qtpy import QtCore, QtGui, QtWidgets
from QVideo.tests.signals import record
from QVideo.screens.qvideoscreen import QVideoScreen, _AUTO_EVERY
from QVideo.lib.qfilterpipeline import QFilterPipeline
from QVideo.lib.videotypes import FrameInfo


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FRAME = np.zeros((480, 640, 3), dtype=np.uint8)


def make_mock_source(fps=30., width=640, height=480):
    '''Return a MagicMock standing in for a QVideoSource.'''
    source = MagicMock()
    source.shape = QtCore.QSize(width, height)
    source.fps = fps
    return source


class _Emitter(QtCore.QObject):
    '''A source with real Qt signals.'''
    newFrame = QtCore.Signal(np.ndarray, object)
    shapeChanged = QtCore.Signal(QtCore.QSize)
    fps = 30.
    shape = QtCore.QSize(640, 480)


def _spy(screen, signal_name='newFrame'):
    return record(getattr(screen, signal_name))


def make_screen(**kwargs) -> QVideoScreen:
    '''Return a QVideoScreen with default parameters.'''
    return QVideoScreen(**kwargs)


class TestInit(unittest.TestCase):

    def test_ready_on_init(self):
        screen = make_screen()
        self.assertTrue(screen._ready)

    def test_pending_none_on_init(self):
        screen = make_screen()
        self.assertIsNone(screen._pending)

    def test_source_none_on_init(self):
        screen = make_screen()
        self.assertIsNone(screen._source)

    def test_has_timer(self):
        screen = make_screen()
        self.assertIsInstance(screen._timer, QtCore.QTimer)

    def test_screen_applies_no_filters(self):
        '''Filtering is done by a QFilterPipeline in front of the screen.'''
        self.assertFalse(hasattr(make_screen(), 'filter'))


class TestFramerate(unittest.TestCase):

    def test_default_framerate_is_none(self):
        screen = make_screen()
        self.assertIsNone(screen.framerate)

    def test_default_interval_is_zero(self):
        screen = make_screen()
        self.assertEqual(screen._interval, 0)

    def test_framerate_setter_stores_value(self):
        screen = make_screen(framerate=60)
        self.assertEqual(screen.framerate, 60)

    def test_framerate_setter_computes_interval(self):
        screen = make_screen(framerate=25)
        self.assertEqual(screen._interval, int(1000 / 25))

    def test_framerate_none_sets_interval_zero(self):
        screen = make_screen(framerate=30)
        screen.framerate = None
        self.assertEqual(screen._interval, 0)

    def test_framerate_zero_raises(self):
        screen = make_screen()
        with self.assertRaises(ValueError):
            screen.framerate = 0

    def test_framerate_negative_raises(self):
        screen = make_screen()
        with self.assertRaises(ValueError):
            screen.framerate = -10


class TestSource(unittest.TestCase):

    def test_source_stored(self):
        screen = make_screen()
        source = make_mock_source()
        screen.source = source
        self.assertIs(screen.source, source)

    def test_source_calls_update_shape(self):
        screen = make_screen()
        source = make_mock_source(width=1280, height=720)
        with patch.object(screen, 'updateShape') as mock_update:
            screen.source = source
        mock_update.assert_called_once_with(QtCore.QSize(1280, 720))

    def test_source_connects_shape_changed(self):
        screen = make_screen()
        source = make_mock_source()
        screen.source = source
        source.shapeChanged.connect.assert_called_once_with(screen.updateShape)

    def test_frames_from_the_source_are_displayed(self):
        screen = make_screen()
        source = _Emitter()
        screen.source = source
        info = FrameInfo(3, 1.)
        with patch.object(screen.image, 'setImage') as show:
            source.newFrame.emit(_FRAME, info)
        show.assert_called_once()

    def test_the_info_of_a_frame_is_passed_on(self):
        screen = make_screen()
        source = _Emitter()
        screen.source = source
        seen = []
        screen.newFrame.connect(lambda frame, info: seen.append(info))
        info = FrameInfo(3, 1.)
        source.newFrame.emit(_FRAME, info)
        self.assertEqual(seen, [info])

    def test_source_disconnects_old_shape_changed(self):
        screen = make_screen()
        old_source = make_mock_source()
        screen.source = old_source
        screen.source = make_mock_source()
        old_source.shapeChanged.disconnect.assert_called_once_with(screen.updateShape)

    def test_frames_from_the_old_source_are_ignored(self):
        screen = make_screen()
        old = _Emitter()
        screen.source = old
        screen.source = _Emitter()
        with patch.object(screen.image, 'setImage') as show:
            old.newFrame.emit(_FRAME, FrameInfo(0, 0.))
        show.assert_not_called()

    def test_clearing_the_source_stops_the_frames(self):
        screen = make_screen()
        source = _Emitter()
        screen.source = source
        screen.source = None
        with patch.object(screen.image, 'setImage') as show:
            source.newFrame.emit(_FRAME, FrameInfo(0, 0.))
        show.assert_not_called()

    def test_source_no_disconnect_when_none(self):
        '''Setting source for the first time should not attempt to disconnect.'''
        screen = make_screen()
        source = make_mock_source()
        try:
            screen.source = source
        except AttributeError:
            self.fail('source setter called disconnect on None')

    def test_source_none_clears_source(self):
        screen = make_screen()
        screen.source = make_mock_source()
        screen.source = None
        self.assertIsNone(screen._source)

    def test_source_none_no_crash(self):
        '''Setting source to None after a source is connected should not raise.'''
        screen = make_screen()
        screen.source = make_mock_source()
        try:
            screen.source = None
        except Exception as e:
            self.fail(f'Setting source to None raised {e}')


class TestSetImage(unittest.TestCase):

    def test_setimage_displays_the_frame_it_is_given(self):
        screen = make_screen()
        with patch.object(screen.image, 'setImage') as mock_set:
            screen.setImage(_FRAME)
        mock_set.assert_called_once_with(_FRAME, autoLevels=False)

    def test_setimage_when_ready_updates_display(self):
        screen = make_screen()
        with patch.object(screen.image, 'setImage') as mock_set:
            screen.setImage(_FRAME)
        mock_set.assert_called_once_with(_FRAME, autoLevels=False)

    def test_setimage_when_ready_sets_not_ready(self):
        screen = make_screen()
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME)
        self.assertFalse(screen._ready)

    def test_setimage_arms_timer(self):
        screen = make_screen()
        with patch.object(screen.image, 'setImage'):
            with patch.object(screen._timer, 'start') as mock_start:
                screen.setImage(_FRAME)
        mock_start.assert_called_once_with(screen._interval)

    def test_setimage_when_ready_clears_pending(self):
        screen = make_screen()
        screen._pending = (_FRAME.copy(), None)
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME)
        self.assertIsNone(screen._pending)

    def test_setimage_when_not_ready_buffers_frame(self):
        screen = make_screen()
        screen._ready = False
        screen.setImage(_FRAME)
        self.assertEqual(screen._pending, (_FRAME, None))

    def test_setimage_when_not_ready_skips_display(self):
        screen = make_screen()
        screen._ready = False
        with patch.object(screen.image, 'setImage') as mock_set:
            screen.setImage(_FRAME)
        mock_set.assert_not_called()

    def test_setimage_when_not_ready_leaves_not_ready(self):
        screen = make_screen()
        screen._ready = False
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME)
        self.assertFalse(screen._ready)



class TestSetready(unittest.TestCase):

    def test_setready_restores_ready(self):
        screen = make_screen()
        screen._ready = False
        screen._setready()
        self.assertTrue(screen._ready)

    def test_setready_displays_pending_frame(self):
        screen = make_screen()
        screen._ready = False
        screen._pending = (_FRAME.copy(), None)
        with patch.object(screen.image, 'setImage') as mock_set:
            screen._setready()
        mock_set.assert_called_once()

    def test_setready_clears_pending_after_display(self):
        screen = make_screen()
        screen._ready = False
        screen._pending = (_FRAME.copy(), None)
        with patch.object(screen.image, 'setImage'):
            screen._setready()
        # setImage owns clearing _pending when it runs in the _ready branch
        self.assertIsNone(screen._pending)

    def test_setready_no_pending_leaves_ready(self):
        screen = make_screen()
        screen._ready = False
        screen._pending = None
        screen._setready()
        self.assertTrue(screen._ready)


class TestSizeHints(unittest.TestCase):

    def setUp(self):
        self.screen = make_screen()
        self.shape = QtCore.QSize(640, 480)
        self.source = make_mock_source(width=640, height=480)
        with patch.object(self.screen, 'updateShape'):
            self.screen._source = self.source
        # Simulate updateShape having been called with the source shape.
        self.screen._videoShape = self.shape

    def test_size_hint_returns_video_shape(self):
        self.assertEqual(self.screen.sizeHint(), self.shape)

    def test_has_height_for_width_true_when_shape_known(self):
        self.assertTrue(self.screen.hasHeightForWidth())

    def test_has_height_for_width_false_before_any_source(self):
        screen = make_screen()
        self.assertFalse(screen.hasHeightForWidth())

    def test_has_height_for_width_true_after_update_shape(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(640, 480))
        self.assertTrue(screen.hasHeightForWidth())

    def test_height_for_width_preserves_aspect_ratio(self):
        # 640×480 → height for width=320 should be 240
        self.assertEqual(self.screen.heightForWidth(320), 240)

    def test_height_for_width_without_shape_delegates(self):
        screen = make_screen()
        try:
            screen.heightForWidth(320)
        except Exception as e:
            self.fail(f'heightForWidth raised {e} without shape')


    def test_size_hint_without_shape_delegates(self):
        screen = make_screen()
        result = screen.sizeHint()
        self.assertIsInstance(result, QtCore.QSize)


class TestResizeEvent(unittest.TestCase):

    def test_resize_event_does_not_call_fit_to_video(self):
        '''resizeEvent must not queue _fitToVideo; doing so creates a
        resize→fitToVideo→resize feedback loop that causes visible jitter
        when the user drags the window border.'''
        screen = make_screen()
        with patch.object(screen, '_fitToVideo') as mock_fit:
            screen.resizeEvent(MagicMock())
        mock_fit.assert_not_called()

    def test_resize_event_sets_range_when_shape_known(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(640, 480)
        with patch.object(screen.view, 'setRange') as mock_range:
            screen.resizeEvent(MagicMock())
        mock_range.assert_called_once_with(
            xRange=(0, 640), yRange=(0, 480), padding=0, update=True)

    def test_resize_event_does_not_set_range_without_shape(self):
        screen = make_screen()
        with patch.object(screen.view, 'setRange') as mock_range:
            screen.resizeEvent(MagicMock())
        mock_range.assert_not_called()


class TestShowEvent(unittest.TestCase):
    '''A window that nobody has sized is fitted to the video when shown.'''

    def show(self, resized):
        screen = make_screen()
        screen.setAttribute(QtCore.Qt.WidgetAttribute.WA_Resized, resized)
        with patch.object(screen, '_fitToVideo') as fit:
            screen.showEvent(QtGui.QShowEvent())
        return fit

    def test_an_unsized_window_is_fitted(self):
        self.show(False).assert_called_once_with()

    def test_a_sized_window_is_left_alone(self):
        self.show(True).assert_not_called()


class TestParentsFollowTheShape(unittest.TestCase):

    def test_every_parent_is_asked_for_its_geometry(self):
        outer = QtWidgets.QWidget()
        inner = QtWidgets.QWidget(outer)
        screen = make_screen()
        screen.setParent(inner)
        with patch.object(outer, 'updateGeometry') as o, \
             patch.object(inner, 'updateGeometry') as i, \
             patch.object(screen, '_fitToVideo'):
            screen.updateShape(QtCore.QSize(64, 48))
        o.assert_called_once_with()
        i.assert_called_once_with()


class TestShapeChangesAreSettled(unittest.TestCase):
    '''A shape that keeps changing (a dragged slider) does not resize the
    window at every step: the window is fitted when it has rested.'''

    def test_the_first_shape_fits_at_once(self):
        screen = make_screen()
        with patch.object(screen, '_fitToVideo') as fit:
            screen.updateShape(QtCore.QSize(64, 48))
        fit.assert_called_once_with()

    def test_a_later_shape_waits_and_scales_the_video_meanwhile(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(64, 48))
        with patch.object(screen, '_fitToVideo') as fit, \
             patch.object(screen, '_showAll') as show:
            screen.updateShape(QtCore.QSize(64, 40))
            screen.updateShape(QtCore.QSize(64, 32))
        fit.assert_not_called()
        show.assert_called_with(64, 32)
        self.assertTrue(screen._fitTimer.isActive())

    def test_the_window_is_fitted_once_when_the_changes_stop(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(64, 48))
        with patch.object(screen, '_fitToVideo') as fit:
            screen._fitTimer.timeout.disconnect()
            screen._fitTimer.timeout.connect(screen._fitToVideo)
            for height in (40, 32, 24):
                screen.updateShape(QtCore.QSize(64, height))
            screen._fitTimer.setInterval(1)
            screen._fitTimer.start()
            deadline = QtCore.QDeadlineTimer(500)
            while screen._fitTimer.isActive() and not deadline.hasExpired():
                app.processEvents()
        fit.assert_called_once_with()

    def test_a_new_source_fits_at_once_and_drops_a_waiting_fit(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(64, 48))
        screen.updateShape(QtCore.QSize(64, 40))
        source = MagicMock()
        source.shape = QtCore.QSize(32, 24)
        with patch.object(screen, '_fitToVideo') as fit:
            screen.source = source
        fit.assert_called_once_with()
        self.assertFalse(screen._fitTimer.isActive())


class TestRenderComposite(unittest.TestCase):
    '''The composite frame is a grab of the widget as an RGB array.'''

    def test_the_grab_becomes_an_rgb_array_of_its_size(self):
        screen = make_screen()
        screen.resize(64, 48)
        picture = screen.screenshot()
        self.assertEqual(picture.dtype, np.uint8)
        self.assertEqual(picture.ndim, 3)
        self.assertEqual(picture.shape[2], 3)
        grabbed = screen.grab()
        self.assertEqual(picture.shape[:2],
                         (grabbed.height() // 2 * 2, grabbed.width() // 2 * 2))

    def test_the_size_is_even_so_that_video_encoders_accept_it(self):
        screen = make_screen()
        screen.resize(61, 47)
        height, width = screen.screenshot().shape[:2]
        self.assertEqual((height % 2, width % 2), (0, 0))

    def test_the_array_does_not_share_the_memory_of_the_image(self):
        screen = make_screen()
        screen.resize(32, 32)
        first = screen.screenshot()
        first[...] = 7
        self.assertFalse(np.all(screen.screenshot() == 7))

    def test_a_widget_without_size_gives_an_empty_array(self):
        screen = make_screen()
        with patch.object(screen, 'grab', return_value=QtGui.QPixmap()):
            picture = screen.screenshot()
        self.assertEqual(picture.shape, (0, 0, 3))


class TestFitToVideo(unittest.TestCase):

    def _make_mock_window(self, win_w, win_h, sh_w=None, sh_h=None,
                          title_bar=0):
        mock_win = MagicMock()
        mock_win.width.return_value = win_w
        mock_win.height.return_value = win_h
        mock_win.frameGeometry.return_value = QtCore.QRect(
            0, 0, win_w, win_h + title_bar)
        mock_win.pos.return_value = QtCore.QPoint(0, 0)
        mock_win.sizeHint.return_value = QtCore.QSize(
            sh_w if sh_w is not None else win_w,
            sh_h if sh_h is not None else win_h)
        return mock_win

    @contextmanager
    def _mock_screen(self, screen_w=2560, screen_h=1600):
        mock_qscreen = MagicMock()
        mock_qscreen.availableGeometry.return_value = QtCore.QRect(
            0, 0, screen_w, screen_h)
        with patch.object(QtWidgets.QApplication, 'primaryScreen',
                          return_value=mock_qscreen), \
             patch.object(QtWidgets.QApplication, 'screenAt',
                          return_value=mock_qscreen):
            yield

    def test_no_shape_skips_resize(self):
        screen = make_screen()
        with patch.object(screen, 'window') as mock_win_fn:
            screen._fitToVideo()
        mock_win_fn.assert_not_called()

    def test_resizes_window_to_native_video_size(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(640, 480, sh_w=1280, sh_h=1024)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen():
            screen._fitToVideo()
        mock_win.resize.assert_called_once_with(1280, 1024)

    def test_a_short_screen_limits_the_height_and_keeps_the_aspect(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1000, 800)
        mock_win = self._make_mock_window(100, 100, sh_w=1000, sh_h=800)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen(screen_w=2000, screen_h=400):
            screen._fitToVideo()
        mock_win.resize.assert_called_once_with(500, 400)

    def test_resizes_width_not_just_height(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(320, 256, sh_w=1280, sh_h=1024)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen():
            screen._fitToVideo()
        new_w = mock_win.resize.call_args[0][0]
        self.assertGreater(new_w, 320)

    def test_no_resize_if_already_correct(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(640, 480)
        mock_win = self._make_mock_window(640, 480, sh_w=640, sh_h=480)
        with patch.object(screen, 'window', return_value=mock_win), \
             patch.object(screen.view, 'setRange'), \
             self._mock_screen():
            screen._fitToVideo()
        mock_win.resize.assert_not_called()

    def test_caps_at_screen_size(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(3840, 2160)
        mock_win = self._make_mock_window(640, 480, sh_w=3840, sh_h=2160)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen(screen_w=2560, screen_h=1600):
            screen._fitToVideo()
        new_w, new_h = mock_win.resize.call_args[0]
        self.assertLessEqual(new_w, 2560)
        self.assertLessEqual(new_h, 1600)

    def test_caps_at_full_screen_regardless_of_window_position(self):
        # Cap uses the full available screen width, not just room to the right
        # of the current window position — gives consistent results before and
        # after the window has been shown.
        screen = make_screen()
        screen._videoShape = QtCore.QSize(3840, 2160)
        mock_win = self._make_mock_window(640, 480, sh_w=3840, sh_h=2160)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen(screen_w=2560, screen_h=1600):
            screen._fitToVideo()
        new_w, new_h = mock_win.resize.call_args[0]
        self.assertLessEqual(new_w, 2560)
        self.assertLessEqual(new_h, 1600)

    def test_maintains_aspect_ratio_when_capping(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(3840, 2160)
        mock_win = self._make_mock_window(640, 480, sh_w=3840, sh_h=2160)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen(screen_w=2560, screen_h=1600):
            screen._fitToVideo()
        new_w, new_h = mock_win.resize.call_args[0]
        self.assertAlmostEqual(new_w / new_h, 3840 / 2160, places=1)

    def test_accounts_for_window_overhead(self):
        # window sizeHint is 60 px wider/taller than the video (controls overhead)
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(700, 540, sh_w=1340, sh_h=1084)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen():
            screen._fitToVideo()
        mock_win.resize.assert_called_once_with(1340, 1084)

    def test_fit_to_video_calls_window_resize(self):
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(640, 480, sh_w=1280, sh_h=1024)
        with patch.object(screen, 'window', return_value=mock_win), \
             self._mock_screen():
            screen._fitToVideo()
        mock_win.resize.assert_called_once()

    def test_the_title_bar_counts_against_the_screen(self):
        # A window whose frame is taller than the screen is shrunk by the
        # window manager, and the video then has bars.
        sizes = {}
        for title_bar in (0, 23):
            screen = make_screen()
            screen._videoShape = QtCore.QSize(1280, 1024)
            mock_win = self._make_mock_window(640, 480, sh_w=1280, sh_h=1024,
                                              title_bar=title_bar)
            with patch.object(screen, 'window', return_value=mock_win), \
                 self._mock_screen(screen_w=1600, screen_h=1000):
                screen._fitToVideo()
            sizes[title_bar] = mock_win.resize.call_args.args
        self.assertEqual(sizes[0], (1250, 1000))
        self.assertEqual(sizes[23], (1221, 977))   # the aspect ratio holds

    def test_fit_to_video_sets_range_when_no_resize_needed(self):
        # When window is already the right size, setRange is called directly
        screen = make_screen()
        screen._videoShape = QtCore.QSize(640, 480)
        mock_win = self._make_mock_window(640, 480, sh_w=640, sh_h=480)
        with patch.object(screen, 'window', return_value=mock_win), \
             patch.object(screen.view, 'setRange') as mock_range, \
             self._mock_screen():
            screen._fitToVideo()
        mock_range.assert_called_once_with(
            xRange=(0, 640), yRange=(0, 480), padding=0, update=True)
        mock_win.resize.assert_not_called()

    def test_fit_to_video_sets_range_even_when_it_resizes(self):
        # A window that cannot take the new size does not resize, so the
        # range must not wait for resizeEvent.
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(640, 480, sh_w=1280, sh_h=1024)
        with patch.object(screen, 'window', return_value=mock_win), \
             patch.object(screen.view, 'setRange') as mock_range, \
             self._mock_screen():
            screen._fitToVideo()
        mock_range.assert_called_once()
        mock_win.resize.assert_called_once()

    def test_fit_to_video_sets_minimum_size_within_cap(self):
        # minimum size must not exceed the screen-capped video size
        screen = make_screen()
        screen._videoShape = QtCore.QSize(1280, 1024)
        mock_win = self._make_mock_window(640, 480, sh_w=1280, sh_h=1024)
        with patch.object(screen, 'window', return_value=mock_win), \
             patch.object(screen, 'setMinimumSize') as mock_min, \
             self._mock_screen():
            screen._fitToVideo()
        mock_min.assert_called_once()
        min_w, min_h = mock_min.call_args[0]
        self.assertLessEqual(min_w, 640)
        self.assertLessEqual(min_h, 512)


class _Source(QtCore.QObject):
    '''Stands in for a QVideoSource.'''
    newFrame = QtCore.Signal(np.ndarray, object)
    shapeChanged = QtCore.Signal(QtCore.QSize)
    fps = 30.


class TestAPipelineThatTurnsToAnotherSource(unittest.TestCase):
    '''The screen shows all of a recording that is larger or smaller than
    the frames of the camera, and leaves the window alone.'''

    def setUp(self):
        self.camera = self.makeSource(64, 48)
        self.pipeline = QFilterPipeline(self.camera)
        self.addCleanup(self.pipeline.stop)
        self.screen = make_screen()
        self.addCleanup(self.screen.hide)
        self.screen.source = self.pipeline
        self.screen.resize(320, 240)
        self.screen.show()

    def makeSource(self, width, height):
        source = _Source()
        source.shape = QtCore.QSize(width, height)
        return source

    def assertShows(self, width, height):
        x, y = self.screen.view.viewRange()
        self.assertLessEqual(max(x[0], y[0]), 0.01)
        self.assertGreaterEqual(x[1], width - 0.01)
        self.assertGreaterEqual(y[1], height - 0.01)
        self.assertTrue(abs(x[1] - x[0] - width) < 0.01
                        or abs(y[1] - y[0] - height) < 0.01)

    def test_the_whole_recording_is_shown_and_then_the_camera(self):
        size = self.screen.size()
        for source, shape in ((self.makeSource(200, 100), (200, 100)),
                              (self.makeSource(20, 30), (20, 30)),
                              (self.camera, (64, 48))):
            self.pipeline.upstream = source
            with self.subTest(shape=shape):
                self.assertShows(*shape)
                self.assertFalse(self.screen._fitTimer.isActive())
                self.assertEqual(self.screen.size(), size)

    def test_a_source_without_a_shape_changes_nothing(self):
        self.pipeline.upstream = self.makeSource(0, 0)
        self.assertShows(64, 48)

    def test_the_first_shape_still_fits_the_window(self):
        pipeline = QFilterPipeline(None)
        self.addCleanup(pipeline.stop)
        self.screen.source = pipeline
        with patch.object(self.screen, '_fitToVideo') as fit:
            pipeline.upstream = self.camera
        fit.assert_called_once_with()

    def test_a_screen_that_has_left_the_pipeline_is_not_told(self):
        self.screen.source = self.camera
        self.pipeline.upstream = self.makeSource(200, 100)
        self.assertShows(64, 48)


class TestUpdateShape(unittest.TestCase):

    def test_updateshape_calls_update_geometry(self):
        screen = make_screen()
        shape = QtCore.QSize(640, 480)
        with patch.object(screen, 'updateGeometry') as mock_geom:
            screen.updateShape(shape)
        mock_geom.assert_called_once()

    def test_zero_width_shape_is_ignored(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(0, 480))
        self.assertIsNone(screen._videoShape)

    def test_zero_height_shape_is_ignored(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(640, 0))
        self.assertIsNone(screen._videoShape)

    def test_zero_zero_shape_is_ignored(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(0, 0))
        self.assertIsNone(screen._videoShape)

    def test_negative_shape_is_ignored(self):
        '''A driver can report -1 for the size before the stream runs.'''
        screen = make_screen()
        screen.updateShape(QtCore.QSize(-1, -1))
        self.assertIsNone(screen._videoShape)

    def test_negative_shape_leaves_a_known_shape_alone(self):
        screen = make_screen()
        screen.updateShape(QtCore.QSize(640, 480))
        screen.updateShape(QtCore.QSize(-1, -1))
        self.assertEqual(screen._videoShape, QtCore.QSize(640, 480))


class TestOverlays(unittest.TestCase):

    def _make_mock_item(self, visible=True):
        item = MagicMock()
        item.isVisible.return_value = visible
        return item

    def test_overlays_empty_on_init(self):
        screen = make_screen()
        self.assertEqual(screen._overlays, [])

    def test_add_overlay_appends_to_list(self):
        screen = make_screen()
        item = self._make_mock_item()
        with patch.object(screen.view, 'addItem'):
            screen.addOverlay(item)
        self.assertIn(item, screen._overlays)

    def test_add_overlay_calls_view_add_item(self):
        screen = make_screen()
        item = self._make_mock_item()
        with patch.object(screen.view, 'addItem') as mock_add:
            screen.addOverlay(item)
        mock_add.assert_called_once_with(item)

    def test_overlays_visible_false_when_none_registered(self):
        screen = make_screen()
        self.assertFalse(screen.overlaysVisible)

    def test_overlays_visible_true_when_any_visible(self):
        screen = make_screen()
        with patch.object(screen.view, 'addItem'):
            screen.addOverlay(self._make_mock_item(visible=False))
            screen.addOverlay(self._make_mock_item(visible=True))
        self.assertTrue(screen.overlaysVisible)

    def test_overlays_visible_false_when_all_hidden(self):
        screen = make_screen()
        with patch.object(screen.view, 'addItem'):
            screen.addOverlay(self._make_mock_item(visible=False))
            screen.addOverlay(self._make_mock_item(visible=False))
        self.assertFalse(screen.overlaysVisible)

    def test_set_overlays_visible_true(self):
        screen = make_screen()
        items = [self._make_mock_item(visible=False) for _ in range(3)]
        with patch.object(screen.view, 'addItem'):
            for item in items:
                screen.addOverlay(item)
        screen.overlaysVisible = True
        for item in items:
            item.setVisible.assert_called_once_with(True)

    def test_set_overlays_visible_false(self):
        screen = make_screen()
        items = [self._make_mock_item(visible=True) for _ in range(3)]
        with patch.object(screen.view, 'addItem'):
            for item in items:
                screen.addOverlay(item)
        screen.overlaysVisible = False
        for item in items:
            item.setVisible.assert_called_once_with(False)

    def test_remove_overlay_removes_from_list(self):
        screen = make_screen()
        item = self._make_mock_item()
        with patch.object(screen.view, 'addItem'):
            screen.addOverlay(item)
        with patch.object(screen.view, 'removeItem'):
            screen.removeOverlay(item)
        self.assertNotIn(item, screen._overlays)

    def test_remove_overlay_calls_view_remove_item(self):
        screen = make_screen()
        item = self._make_mock_item()
        with patch.object(screen.view, 'addItem'):
            screen.addOverlay(item)
        with patch.object(screen.view, 'removeItem') as mock_remove:
            screen.removeOverlay(item)
        mock_remove.assert_called_once_with(item)


class TestFps(unittest.TestCase):

    def test_fps_none_without_source(self):
        screen = make_screen()
        self.assertIsNone(screen.fps)

    def test_fps_returns_source_fps_when_no_throttle(self):
        screen = make_screen()
        source = make_mock_source(fps=60.)
        with patch.object(screen, 'updateShape'):
            screen._source = source
        self.assertEqual(screen.fps, 60.)

    def test_fps_returns_framerate_when_throttled(self):
        screen = make_screen(framerate=30)
        source = make_mock_source(fps=120.)
        with patch.object(screen, 'updateShape'):
            screen._source = source
        self.assertEqual(screen.fps, 30.)

    def test_fps_returns_framerate_without_source_when_throttled(self):
        screen = make_screen(framerate=25)
        self.assertEqual(screen.fps, 25.)


class TestFrameInfo(unittest.TestCase):
    """The screen passes each frame's FrameInfo on with newFrame."""

    INFO = FrameInfo(7, 12.5)

    def test_new_frame_carries_the_info(self):
        screen = make_screen()
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME, self.INFO)
        self.assertIs(spy[0][1], self.INFO)

    def test_info_defaults_to_none(self):
        screen = make_screen()
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME)
        self.assertIsNone(spy[0][1])

    def test_pending_frame_keeps_its_info(self):
        screen = make_screen()
        screen._ready = False
        screen.setImage(_FRAME, self.INFO)          # buffered
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            screen._setready()
        self.assertIs(spy[0][1], self.INFO)

    def test_newest_pending_frame_wins(self):
        screen = make_screen()
        screen._ready = False
        screen.setImage(_FRAME, FrameInfo(1, 1.))
        screen.setImage(_FRAME, self.INFO)
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            screen._setready()
        self.assertIs(spy[0][1], self.INFO)

    def test_composite_frame_carries_the_info(self):
        screen = make_screen()
        screen._composite = True
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'), \
             patch.object(screen, 'screenshot', return_value=_FRAME):
            screen.setImage(_FRAME, self.INFO)
        self.assertIs(spy[0][1], self.INFO)

    def test_slot_accepts_a_two_argument_signal(self):
        class Emitter(QtCore.QObject):
            newFrame = QtCore.Signal(np.ndarray, object)
        screen = make_screen()
        emitter = Emitter()
        emitter.newFrame.connect(screen.setImage)
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            emitter.newFrame.emit(_FRAME, self.INFO)
        self.assertIs(spy[0][1], self.INFO)

    def test_slot_accepts_a_one_argument_signal(self):
        class Emitter(QtCore.QObject):
            newFrame = QtCore.Signal(np.ndarray)
        screen = make_screen()
        emitter = Emitter()
        emitter.newFrame.connect(screen.setImage)
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            emitter.newFrame.emit(_FRAME)
        self.assertEqual(len(spy), 1)


class TestNewFrame(unittest.TestCase):

    def test_setimage_emits_newFrame_when_ready(self):
        screen = make_screen()
        spy = _spy(screen)
        with patch.object(screen.image, 'setImage'):
            screen.setImage(_FRAME)
        self.assertEqual(len(spy), 1)

    def test_setimage_does_not_call_render_composite_when_not_composite(self):
        screen = make_screen()
        with patch.object(screen.image, 'setImage'):
            with patch.object(screen, 'screenshot') as mock_render:
                screen.setImage(_FRAME)
        mock_render.assert_not_called()

    def test_setimage_calls_render_composite_when_composite_true(self):
        screen = make_screen()
        screen._composite = True
        with patch.object(screen.image, 'setImage'):
            with patch.object(screen, 'screenshot', return_value=_FRAME) as mock_render:
                screen.setImage(_FRAME)
        mock_render.assert_called_once()

    def test_setimage_does_not_emit_newFrame_when_not_ready(self):
        screen = make_screen()
        screen._ready = False
        spy = _spy(screen)
        screen.setImage(_FRAME)
        self.assertEqual(len(spy), 0)


class TestColormap(unittest.TestCase):

    def test_colormap_none_on_init(self):
        screen = make_screen()
        self.assertIsNone(screen._colormap)

    def test_colormap_getter_returns_stored(self):
        screen = make_screen()
        screen._colormap = 'inferno'
        self.assertEqual(screen.colormap, 'inferno')

    def test_colormap_setter_none_stores_none(self):
        screen = make_screen()
        screen._colormap = 'inferno'
        with patch.object(screen.image, 'setLookupTable'):
            screen.colormap = None
        self.assertIsNone(screen._colormap)

    def test_colormap_setter_none_calls_set_lookup_table(self):
        screen = make_screen()
        with patch.object(screen.image, 'setLookupTable') as mock_lut:
            screen.colormap = None
        mock_lut.assert_called_once_with(None)

    def test_colormap_setter_stores_name(self):
        screen = make_screen()
        mock_cm = MagicMock()
        with patch('pyqtgraph.colormap.get',
                   return_value=mock_cm), \
             patch.object(screen.image, 'setColorMap'):
            screen.colormap = 'viridis'
        self.assertEqual(screen._colormap, 'viridis')

    def test_colormap_setter_calls_set_color_map(self):
        screen = make_screen()
        mock_cm = MagicMock()
        with patch('pyqtgraph.colormap.get',
                   return_value=mock_cm), \
             patch.object(screen.image, 'setColorMap') as mock_set:
            screen.colormap = 'inferno'
        mock_set.assert_called_once_with(mock_cm)

    def test_colormap_setter_falls_back_to_builtin(self):
        screen = make_screen()
        mock_cm = MagicMock()

        def _get(name, source=None):
            if source == 'matplotlib':
                raise ImportError('no matplotlib')
            return mock_cm

        with patch('pyqtgraph.colormap.get',
                   side_effect=_get), \
             patch.object(screen.image, 'setColorMap') as mock_set:
            screen.colormap = 'thermal'
        mock_set.assert_called_once_with(mock_cm)

    def test_colormap_setter_invalid_raises(self):
        screen = make_screen()
        with patch('pyqtgraph.colormap.get',
                   side_effect=KeyError('no such colormap')):
            with self.assertRaises(KeyError):
                screen.colormap = 'nonexistent_map'

    def test_a_colormap_that_cannot_be_made_leaves_the_old_one(self):
        screen = make_screen()
        screen.colormap = 'viridis'
        with patch('pyqtgraph.colormap.get',
                   side_effect=KeyError('no such colormap')):
            with self.assertRaises(KeyError):
                screen.colormap = 'nonexistent_map'
        self.assertEqual(screen.colormap, 'viridis')


class TestComposite(unittest.TestCase):

    def test_composite_false_on_init(self):
        screen = make_screen()
        self.assertFalse(screen._composite)

    def test_composite_getter(self):
        screen = make_screen()
        screen._composite = True
        self.assertTrue(screen.composite)

    def test_composite_setter(self):
        screen = make_screen()
        screen.composite = True
        self.assertTrue(screen._composite)

    def test_composite_setter_false(self):
        screen = make_screen()
        screen.composite = True
        screen.composite = False
        self.assertFalse(screen._composite)



class TestLevels(unittest.TestCase):
    '''What the display shows as black and as white.'''

    def shown(self, screen, frame):
        '''Gray at 10, 30, 50, 70 and 90 % of a left-to-right ramp.'''
        screen.resize(300, 100)
        screen.show()
        screen.updateShape(QtCore.QSize(frame.shape[1], frame.shape[0]))
        screen._ready = True
        screen.setImage(frame)
        app.processEvents()
        image = screen.grab().toImage()
        width, height = image.width(), image.height()
        return [image.pixelColor(int(width * x), height // 2).red()
                for x in (.1, .3, .5, .7, .9)]

    @staticmethod
    def ramp(top):
        return np.tile(np.linspace(0, top, 256).astype(np.uint16), (64, 1))

    def test_the_levels_are_none_by_default(self):
        self.assertIsNone(make_screen().levels)

    def test_levels_are_read_back_as_floats(self):
        screen = make_screen()
        screen.levels = (0, 4095)
        self.assertEqual(screen.levels, (0., 4095.))

    def test_none_gives_back_the_range_of_the_type(self):
        screen = make_screen()
        screen.levels = (0, 4095)
        screen.levels = None
        self.assertIsNone(screen.levels)

    def test_a_white_level_that_is_not_above_black_is_refused(self):
        screen = make_screen()
        for levels in ((5, 5), (10, 2)):
            with self.subTest(levels=levels):
                with self.assertRaises(ValueError):
                    screen.levels = levels
        self.assertIsNone(screen.levels)

    def test_levels_set_elsewhere_are_reported(self):
        # A histogram widget sets the levels of the image item itself.
        screen = make_screen()
        screen.image.setLevels((0, 255))
        self.assertEqual(screen.levels, (0., 255.))

    def test_a_12_bit_frame_is_dark_without_levels(self):
        gray = self.shown(make_screen(), self.ramp(4095))
        self.assertLess(max(gray), 20)

    def test_a_12_bit_frame_shows_its_whole_range_with_levels(self):
        screen = make_screen()
        screen.levels = (0, 4095)
        gray = self.shown(screen, self.ramp(4095))
        for got, want in zip(gray, (25, 76, 128, 179, 230)):
            self.assertAlmostEqual(got, want, delta=4)

    def test_levels_apply_to_the_frames_that_follow(self):
        screen = make_screen()
        screen.levels = (0, 4095)
        self.shown(screen, self.ramp(4095))
        screen._ready = True
        screen.setImage(self.ramp(4095))
        self.assertEqual(screen.levels, (0., 4095.))


class TestSaturation(unittest.TestCase):

    '''The saturated pixels are red, and the screen says how many.'''

    def setUp(self):
        self.screen = make_screen()
        self.frame = np.full((100, 100), 100, np.uint8)
        self.frame[:, 50:] = 255

    def show(self, frame, info=None):
        self.screen._ready = True
        self.screen.setImage(frame, info)

    def colors(self):
        '''Colors of the left and of the right half of the screen.'''
        self.screen.resize(200, 200)
        self.screen.updateShape(QtCore.QSize(100, 100))
        self.screen.show()
        app.processEvents()
        picture = self.screen.screenshot()
        height, width = picture.shape[:2]
        return [picture[height // 2, int(width * x)].tolist()
                for x in (.25, .75)]

    def test_it_is_off_by_default(self):
        self.show(self.frame)
        self.assertFalse(self.screen.showSaturated)
        self.assertIsNone(self.screen.saturation)
        self.assertEqual(self.colors(), [[100] * 3, [255] * 3])

    def test_the_saturated_pixels_are_red(self):
        self.screen.showSaturated = True
        self.show(self.frame)
        self.assertEqual(self.colors(), [[100] * 3, [255, 0, 0]])
        self.assertEqual(self.screen.saturation, .5)

    def test_it_marks_the_frame_that_is_already_there(self):
        frame = self.frame.astype(np.uint16)
        self.show(frame, FrameInfo(0, 0., levels=(0., 255.)))
        self.screen.showSaturated = True
        self.assertEqual(self.screen.saturation, .5)

    def test_turning_it_off_removes_the_marks(self):
        self.screen.showSaturated = True
        self.show(self.frame)
        self.screen.showSaturated = False
        self.assertEqual(self.colors(), [[100] * 3, [255] * 3])
        self.assertIsNone(self.screen.saturation)

    def test_the_levels_of_the_display_do_not_matter(self):
        self.screen.levels = (0, 50)
        self.screen.showSaturated = True
        self.show(self.frame)
        self.assertEqual(self.screen.saturation, .5)

    def test_a_change_of_the_fraction_is_announced(self):
        changes = record(self.screen.saturationChanged)
        self.screen.showSaturated = True        # there is no frame yet
        self.show(self.frame)
        self.show(self.frame)
        self.show(self.frame // 2)
        self.assertEqual(changes, [(.5,), (0.,)])


class TestAutoLevels(unittest.TestCase):
    '''The display follows percentiles of the frames.'''

    def show(self, screen, frame, times=1):
        for _ in range(times):
            screen._ready = True
            screen.setImage(frame)

    @staticmethod
    def dim(low=1000, high=1400):
        frame = np.full((64, 64), low, np.uint16)
        frame[:, 32:] = high
        return frame

    def test_it_is_off_by_default(self):
        self.assertIsNone(make_screen().autoLevels)

    def test_the_levels_follow_the_percentiles(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        self.show(screen, self.dim())
        self.assertEqual(screen.levels, (1000., 1400.))

    def test_the_estimate_moves_gradually_to_a_new_scene(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        self.show(screen, self.dim())
        self.show(screen, self.dim(2000, 3000), times=_AUTO_EVERY)
        low, high = screen.levels
        self.assertTrue(1000 < low < 2000 and 1400 < high < 3000)

    def test_it_settles_on_a_steady_scene(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        self.show(screen, self.dim())
        self.show(screen, self.dim(2000, 3000), times=_AUTO_EVERY * 30)
        low, high = screen.levels
        self.assertAlmostEqual(low, 2000, delta=5)
        self.assertAlmostEqual(high, 3000, delta=5)

    def test_a_flat_frame_gets_a_range_above_black(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        self.show(screen, np.full((8, 8), 500, np.uint16))
        low, high = screen.levels
        self.assertGreater(high, low)

    def test_explicit_levels_win(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        screen.levels = (0, 4095)
        self.show(screen, self.dim())
        self.assertEqual(screen.levels, (0., 4095.))

    def test_turning_it_off_restores_the_range_of_the_type(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        self.show(screen, self.dim())
        screen.autoLevels = None
        self.show(screen, self.dim())
        self.assertIsNone(screen.levels)

    def test_bad_percentiles_are_refused(self):
        screen = make_screen()
        for percentiles in ((50, 50), (-1, 99), (1, 101), (99, 1)):
            with self.subTest(percentiles=percentiles):
                with self.assertRaises(ValueError):
                    screen.autoLevels = percentiles
        self.assertIsNone(screen.autoLevels)

    def test_it_works_for_a_color_frame(self):
        screen = make_screen()
        screen.autoLevels = (1, 99)
        frame = np.zeros((16, 16, 3), np.uint8)
        frame[:, 8:] = 100
        self.show(screen, frame)
        self.assertEqual(screen.levels, (0., 100.))


class TestFrameLevels(unittest.TestCase):
    '''The levels that come with a frame.'''

    def show(self, screen, levels=None):
        screen._ready = True
        screen.setImage(np.zeros((4, 4), np.uint16),
                        FrameInfo(0, 0., levels=levels))

    def test_a_frame_brings_its_levels(self):
        screen = make_screen()
        self.show(screen, (0, 4095))
        self.assertEqual(screen.levels, (0., 4095.))

    def test_the_next_frame_without_levels_restores_the_type_range(self):
        screen = make_screen()
        self.show(screen, (0, 4095))
        self.show(screen, None)
        self.assertIsNone(screen.levels)

    def test_levels_that_were_set_win(self):
        screen = make_screen()
        screen.levels = (0, 255)
        self.show(screen, (0, 4095))
        self.assertEqual(screen.levels, (0., 255.))

    def test_none_gives_the_decision_back_to_the_frames(self):
        screen = make_screen()
        screen.levels = (0, 255)
        screen.levels = None
        self.show(screen, (0, 4095))
        self.assertEqual(screen.levels, (0., 4095.))

    def test_the_display_is_told_only_when_the_levels_change(self):
        screen = make_screen()
        with patch.object(screen.image, 'setLevels') as setLevels:
            for _ in range(3):
                self.show(screen, (0, 4095))
            self.assertEqual(setLevels.call_count, 1)

    def test_a_frame_without_info_leaves_8_bit_display_alone(self):
        screen = make_screen()
        screen._ready = True
        screen.setImage(np.zeros((4, 4), np.uint8))
        self.assertIsNone(screen.levels)


if __name__ == '__main__':
    unittest.main()
