'''Unit tests for QCamcorder.'''
import unittest
from unittest.mock import patch
import numpy as np
from qtpy import QtCore, QtGui, QtWidgets
from QVideo.qcamcorder import QCamcorder
from QVideo.cameras.Noise._tree import QNoiseTree
from QVideo.widgets import QScrollPanel
from QVideo.lib.qsnapshot import QSnapshot
from QVideo.lib.videotypes import FrameInfo


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class MockSource(QtCore.QObject):
    '''Minimal QVideoSource stand-in with the signals QVideoScreen expects.'''
    newFrame = QtCore.Signal(np.ndarray)
    shapeChanged = QtCore.Signal(QtCore.QSize)

    def __init__(self):
        super().__init__()
        self.shape = QtCore.QSize(320, 240)


def make_camcorder():
    return QCamcorder(QNoiseTree())


class TestQCamcorderInit(unittest.TestCase):

    def test_creates_successfully(self):
        widget = make_camcorder()
        self.assertIsInstance(widget, QCamcorder)

    def test_screen_source_connected_to_camera_source(self):
        tree = QNoiseTree()
        widget = QCamcorder(tree)
        self.assertIs(widget.screen.source, tree.source)

    def test_dvr_source_connected_to_camera_source(self):
        tree = QNoiseTree()
        widget = QCamcorder(tree)
        self.assertIs(widget.dvr.source, tree.source)

    def test_camera_widget_added_to_controls(self):
        tree = QNoiseTree()
        widget = QCamcorder(tree)
        layout = widget.controls.layout()
        items = [layout.itemAt(i).widget() for i in range(layout.count())]
        self.assertIn(tree, items)

    def test_the_controls_scroll_when_the_window_is_short(self):
        widget = QCamcorder(QNoiseTree())
        scroll = widget.controls.parentWidget().parentWidget()
        self.assertIsInstance(scroll, QScrollPanel)
        self.assertIs(scroll.widget(), widget.controls)

    def test_source_property_returns_camera_widget_source(self):
        tree = QNoiseTree()
        widget = QCamcorder(tree)
        self.assertIs(widget.source, tree.source)

    def test_snapshot_is_qsnapshot(self):
        self.assertIsInstance(make_camcorder()._snapshot, QSnapshot)

    def test_screen_newframe_connected_to_snapshot(self):
        widget = make_camcorder()
        frame = np.zeros((4, 6, 3), dtype=np.uint8)
        widget.screen.newFrame.emit(frame, None)
        self.assertIs(widget._snapshot._frame, frame)


class TestQCamcorderCloseEvent(unittest.TestCase):

    def test_close_event_stops_camera_source(self):
        tree = QNoiseTree()
        widget = QCamcorder(tree)
        tree.start()
        event = QtGui.QCloseEvent()
        widget.closeEvent(event)
        self.assertFalse(tree.source.isRunning())

    def test_close_event_safe_when_not_running(self):
        widget = make_camcorder()
        event = QtGui.QCloseEvent()
        widget.closeEvent(event)  # should not raise


class TestQCamcorderDvrPlayback(unittest.TestCase):

    def setUp(self):
        self.widget = make_camcorder()
        self.mock_player = MockSource()
        self.widget.dvr.playback._source = self.mock_player

    def test_dvr_playback_true_disables_camera_widget(self):
        self.widget.dvrPlayback(True)
        self.assertFalse(self.widget.cameraWidget.isEnabled())

    def test_dvr_playback_true_sets_screen_source_to_player(self):
        self.widget.dvrPlayback(True)
        self.assertIs(self.widget.screen.source, self.mock_player)

    def test_dvr_playback_false_enables_camera_widget(self):
        self.widget.dvrPlayback(True)
        self.widget.dvrPlayback(False)
        self.assertTrue(self.widget.cameraWidget.isEnabled())

    def test_dvr_playback_false_restores_screen_source(self):
        self.widget.dvrPlayback(True)
        self.widget.dvrPlayback(False)
        self.assertIs(self.widget.screen.source, self.widget.source)

    def test_dvr_playback_false_without_prior_true_does_not_raise(self):
        self.widget.dvr.playback._source = None
        self.widget.dvrPlayback(False)  # should not raise


class TestQCamcorderSnapshotMessage(unittest.TestCase):

    def test_a_saved_snapshot_is_said_in_the_status_bar(self):
        widget = make_camcorder()
        self.addCleanup(widget.cameraWidget.stop)
        messages = []
        widget.message.connect(messages.append)
        widget._snapshot.saver.message.emit('Saved here.png')
        self.assertEqual(messages, ['Saved here.png'])


class TestQCamcorderSaturation(unittest.TestCase):

    '''A box marks the saturated pixels and says how many there are.'''

    def setUp(self):
        self.widget = make_camcorder()
        self.addCleanup(self.widget.cameraWidget.stop)
        self.box = self.widget.saturationBox

    def test_the_box_turns_the_marks_on_and_off(self):
        text = self.box.text()
        self.box.click()
        self.assertTrue(self.widget.screen.showSaturated)
        self.widget.screen.saturationChanged.emit(.25)
        self.assertEqual(self.box.text(), 'Saturated pixels: 25.00%')
        self.box.click()
        self.assertFalse(self.widget.screen.showSaturated)
        self.assertEqual(self.box.text(), text)
        self.assertEqual(self.box.styleSheet(), '')

    def test_it_is_red_when_it_matters(self):
        self.widget.screen.saturationChanged.emit(.0005)
        self.assertNotIn('red', self.box.styleSheet())
        self.widget.screen.saturationChanged.emit(.01)
        self.assertIn('red', self.box.styleSheet())


class TestQCamcorderLevels(unittest.TestCase):

    '''The choice of levels appears with a camera of more than 8 bits.'''

    def setUp(self):
        self.widget = make_camcorder()
        self.addCleanup(self.widget.cameraWidget.stop)
        self.frame = np.zeros((4, 4), np.uint16)

    def test_it_is_hidden_for_8_bit_frames(self):
        self.widget.screen.newFrame.emit(self.frame, FrameInfo(0, 0.))
        self.assertTrue(self.widget.levelsBox.isHidden())

    def test_it_appears_when_a_frame_brings_levels(self):
        info = FrameInfo(0, 0., levels=(0., 4095.))
        self.widget.screen.newFrame.emit(self.frame, info)
        self.assertFalse(self.widget.levelsBox.isHidden())

    def test_a_frame_without_info_does_not_show_it(self):
        self.widget.screen.newFrame.emit(self.frame, None)
        self.assertTrue(self.widget.levelsBox.isHidden())

    def test_the_choices_set_the_screen(self):
        screen = self.widget.screen
        self.widget.levelsBox.setCurrentIndex(1)
        self.assertEqual(screen.autoLevels, (1., 99.))
        self.assertIsNone(screen._levels)
        self.widget.levelsBox.setCurrentIndex(2)
        self.assertIsNone(screen.autoLevels)
        self.assertEqual(screen._levels, (0, 65535))
        self.widget.levelsBox.setCurrentIndex(0)
        self.assertIsNone(screen.autoLevels)
        self.assertIsNone(screen._levels)


class TestQCamcorderMessage(unittest.TestCase):

    def setUp(self):
        patcher = patch.object(QtWidgets.QMessageBox, 'open')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.widget = make_camcorder()
        self.addCleanup(self.widget.cameraWidget.stop)
        self.messages = []
        self.widget.message.connect(self.messages.append)

    def last(self):
        app.processEvents()
        return self.messages[-1] if self.messages else ''

    def test_nothing_is_said_at_first(self):
        app.processEvents()
        self.assertEqual(self.messages, [])

    def test_a_large_backlog_is_reported(self):
        self.widget.dvr.backlog.emit(0.6)
        self.assertEqual(self.last(), 'Writer backlog: 60% of the limit')

    def test_a_small_backlog_is_not_reported(self):
        self.widget.dvr.backlog.emit(0.6)
        self.widget.dvr.backlog.emit(0.1)
        self.assertEqual(self.last(), '')

    def test_the_end_of_a_recording_clears_the_message(self):
        self.widget.dvr.backlog.emit(0.6)
        self.widget.dvr.recording.emit(False)
        self.assertEqual(self.last(), '')

    def test_the_reason_for_a_stop_is_reported(self):
        self.widget.dvr.stopped.emit('recording fell 2.0 s behind')
        self.assertEqual(self.last(), 'recording fell 2.0 s behind')

    def test_the_reason_follows_the_end_of_the_recording(self):
        self.widget.dvr.backlog.emit(0.9)
        self.widget.dvr.stopped.emit('recording fell 2.0 s behind')
        self.widget.dvr.recording.emit(False)
        self.assertEqual(self.last(), 'recording fell 2.0 s behind')

    def test_a_new_recording_clears_the_reason(self):
        self.widget.dvr.stopped.emit('recording fell 2.0 s behind')
        app.processEvents()
        self.widget.dvr.recording.emit(True)
        self.assertEqual(self.last(), '')


class TestQCamcorderStopDialog(unittest.TestCase):

    def setUp(self):
        patcher = patch.object(QtWidgets.QMessageBox, 'open')
        self.open = patcher.start()
        self.addCleanup(patcher.stop)
        self.widget = make_camcorder()
        self.addCleanup(self.widget.cameraWidget.stop)

    def test_no_dialog_at_first(self):
        app.processEvents()
        self.open.assert_not_called()

    def test_a_stop_opens_a_warning_dialog(self):
        self.widget.dvr.stopped.emit('recording fell 2.0 s behind')
        app.processEvents()
        self.open.assert_called_once()
        box = self.widget._stopBox
        self.assertEqual(box.icon(), QtWidgets.QMessageBox.Icon.Warning)

    def test_the_headline_is_short_and_the_reason_explains(self):
        self.widget.dvr.stopped.emit('recording fell 2.0 s behind')
        app.processEvents()
        box = self.widget._stopBox
        self.assertEqual(box.text(), 'The recording stopped.')
        self.assertEqual(box.informativeText(),
                         'Recording fell 2.0 s behind.')
        self.assertEqual(box.detailedText(), '')


class TestQCamcorderCameraLost(unittest.TestCase):

    def setUp(self):
        patcher = patch.object(QtWidgets.QMessageBox, 'open')
        self.open = patcher.start()
        self.addCleanup(patcher.stop)
        self.widget = make_camcorder()
        self.addCleanup(self.widget.cameraWidget.stop)
        self.messages = []
        self.widget.message.connect(self.messages.append)

    def lose(self, reason='the cable was pulled'):
        with self.assertLogs('QVideo.lib.qcamera', 'ERROR'):
            self.widget.source.source._deviceLost(reason)
        app.processEvents()

    def test_the_status_bar_says_what_to_do(self):
        self.lose()
        self.assertEqual(
            self.messages[-1],
            'Camera lost.  Restart the program to use it again.')

    def test_a_dialog_opens_without_blocking(self):
        self.lose()
        self.open.assert_called_once()
        box = self.widget._stopBox
        self.assertEqual(box.icon(), QtWidgets.QMessageBox.Icon.Warning)
        self.assertEqual(box.text(), 'Lost contact with the camera.')

    def test_the_dialog_says_what_to_do(self):
        self.lose()
        text = self.widget._stopBox.informativeText()
        self.assertIn('Restart the program', text)

    def test_the_technical_reason_is_behind_the_details_button(self):
        self.lose('the cable was pulled')
        box = self.widget._stopBox
        self.assertEqual(box.detailedText(), 'The cable was pulled.')
        self.assertNotIn('cable', box.text() + box.informativeText())

    def test_the_controls_are_disabled(self):
        self.lose()
        self.assertFalse(self.widget.cameraWidget.isEnabled())

    def test_a_loss_during_a_recording_opens_one_dialog_that_says_so(self):
        with patch.object(self.widget.dvr, 'isRecording',
                          return_value=True):
            self.lose('the cable was pulled')
        self.open.assert_not_called()       # the recorder reports next
        self.widget._showStopped('the camera was lost; frames are saved')
        self.open.assert_called_once()
        box = self.widget._stopBox
        self.assertEqual(box.text(),
                         'The camera was lost, and the recording stopped.')
        self.assertIn('recorded so far are saved', box.informativeText())
        self.assertEqual(box.detailedText(), 'The cable was pulled.')
        self.assertEqual(
            self.messages[-1],
            'Camera lost.  Restart the program to use it again.')

    def test_a_real_loss_during_a_recording_opens_one_dialog(self):
        from QVideo.dvr import formats
        from QVideo.tests.fakes import FakeWriter
        FakeWriter.made = []
        with patch.dict(formats.Writer, {'.fake': FakeWriter}):
            self.widget.dvr.recorder.start('x.fake')
            self.addCleanup(self.widget.dvr.recorder.stop)
            self.lose()
            for _ in range(5):
                app.processEvents()
        self.assertFalse(self.widget.dvr.isRecording())
        self.open.assert_called_once()
        self.assertEqual(self.widget._stopBox.text(),
                         'The camera was lost, and the recording stopped.')

    def test_a_filter_that_fails_during_a_recording_opens_a_dialog(self):
        self.widget.dvr.recorder.warning.emit('Gamma failed (ValueError: x)')
        self.open.assert_called_once()
        self.assertIn('continues without it', self.widget._stopBox.text())
        self.assertIn('Gamma', self.widget._stopBox.detailedText())

    def test_the_next_recording_that_stops_is_not_blamed_on_the_camera(self):
        with patch.object(self.widget.dvr, 'isRecording',
                          return_value=True):
            self.lose()
        self.widget._showStopped('x')
        self.widget._showStopped('the disk is full')
        self.assertEqual(self.widget._stopBox.text(),
                         'The recording stopped.')


if __name__ == '__main__':
    unittest.main()
