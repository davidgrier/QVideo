'''Unit tests for QRecorder.'''
import errno
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
import numpy as np
from qtpy import QtCore, QtTest, QtWidgets
from QVideo.dvr import QRecorder, formats
from QVideo.dvr.qhdf5writer import QHDF5Writer
from QVideo.lib.videotypes import FrameInfo
from QVideo.tests.fakes import FakeSource, FakeWriter, until
from QVideo.tests.signals import record


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FRAME = np.zeros((4, 4), dtype=np.uint8)


class RecorderCase(unittest.TestCase):

    def setUp(self):
        FakeWriter.made = []
        patcher = patch.dict(formats.Writer, {'.fake': FakeWriter})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.source = FakeSource()
        self.recorder = QRecorder(self.source)
        self.addCleanup(self.recorder.stop)

    @property
    def writer(self):
        return FakeWriter.made[-1]


class TestStart(RecorderCase):

    def test_it_is_not_recording_at_first(self):
        self.assertFalse(self.recorder.isRecording())

    def test_starting_begins_a_recording(self):
        on = record(self.recorder.recording)
        self.recorder.start('x.fake')
        self.assertTrue(self.recorder.isRecording())
        self.assertEqual(on, [(True,)])

    def test_the_writer_is_told_the_rate_and_the_number_of_frames(self):
        self.recorder.start('x.fake', nframes=7, nskip=3)
        self.assertEqual(self.writer.filename, 'x.fake')
        self.assertEqual(self.writer.fps, 30.)
        self.assertEqual((self.writer.target, self.writer.nskip), (7, 3))

    def test_the_length_and_the_rate_are_those_of_the_recording(self):
        self.recorder.start('x.fake', nframes=7, nskip=3)
        self.assertEqual(self.recorder.nframes, 7)
        self.assertAlmostEqual(self.recorder.rate, 10.)

    def test_without_a_source_it_is_an_error(self):
        with self.assertRaisesRegex(RuntimeError, 'no source'):
            QRecorder().start('x.fake')

    def test_a_second_recording_cannot_start_over_the_first(self):
        self.recorder.start('x.fake')
        with self.assertRaisesRegex(RuntimeError, 'already'):
            self.recorder.start('y.fake')

    def test_an_unsupported_extension_is_an_error_and_starts_nothing(self):
        with self.assertRaises(ValueError):
            self.recorder.start('x.xyz')
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(FakeWriter.made, [])

    def test_the_frame_rate_is_read_once(self):
        reads = []
        FakeSource.fps = property(lambda s: reads.append(1) or 30.)
        self.addCleanup(delattr, FakeSource, 'fps')
        self.recorder.start('x.fake')
        reads.clear()
        self.source.emit(20)
        self.recorder.stop()
        self.assertEqual(reads, [])


class TestRecording(RecorderCase):

    def test_the_frames_are_written_on_a_thread_of_their_own(self):
        self.recorder.start('x.fake')
        self.source.emit(3)
        self.recorder.stop()
        self.assertEqual(self.writer.written, 3)
        self.assertNotIn(threading.main_thread(), self.writer.threads)

    def test_the_number_of_frames_recorded_is_reported(self):
        numbers = record(self.recorder.frameNumber)
        self.recorder.start('x.fake')
        self.source.emit(3)
        for _ in range(500):  # the counts arrive through the event loop
            if len(numbers) == 3:
                break
            QtTest.QTest.qWait(10)
        self.recorder.stop()
        self.assertEqual(numbers, [(1,), (2,), (3,)])

    def test_the_last_frames_are_counted_before_the_recording_ends(self):
        said = []
        self.recorder.frameNumber.connect(said.append)
        self.recorder.recording.connect(said.append)
        self.recorder.start('x.fake')
        self.source.emit(5)
        self.recorder.stop()        # before the event loop has run
        QtTest.QTest.qWait(20)
        self.assertEqual(said, [True, 5, False])

    def test_the_recording_ends_by_itself_with_the_last_frame(self):
        off = record(self.recorder.recording)
        self.recorder.start('x.fake', nframes=4)
        self.source.emit(6)  # the fifth tells the writer that it is done
        self.assertTrue(until(lambda: not self.recorder.isRecording()))
        self.assertEqual(self.writer.written, 4)
        self.assertEqual(off, [(True,), (False,)])

    def test_stopping_writes_the_frames_that_were_captured(self):
        self.recorder.start('x.fake')
        self.source.emit(50)
        self.recorder.stop()
        self.assertEqual(self.writer.written, 50)
        self.assertTrue(self.writer.closed)

    def test_stopping_twice_is_safe(self):
        off = record(self.recorder.recording)
        self.recorder.start('x.fake')
        self.recorder.stop()
        self.recorder.stop()
        self.assertEqual(off, [(True,), (False,)])

    def test_stopping_without_a_recording_is_safe(self):
        self.recorder.stop()

    def test_stopping_is_safe_when_signals_are_already_disconnected(self):
        self.recorder.start('x.fake')
        self.source.newFrame.disconnect(self.writer.write)
        self.recorder.stop()
        self.assertFalse(self.recorder.isRecording())

    def test_a_stopped_recording_takes_no_more_frames(self):
        self.recorder.start('x.fake')
        self.recorder.stop()
        self.source.emit(5)
        self.assertEqual(self.writer.written, 0)

    def test_another_recording_can_follow(self):
        for _ in range(2):
            self.recorder.start('x.fake')
            self.source.emit(2)
            self.recorder.stop()
        self.assertEqual([w.written for w in FakeWriter.made], [2, 2])

    def test_changing_the_source_stops_the_recording(self):
        self.recorder.start('x.fake')
        self.recorder.source = FakeSource()
        self.assertFalse(self.recorder.isRecording())
        self.assertTrue(self.writer.closed)


class TestOverwrite(RecorderCase):

    def setUp(self):
        super().setUp()
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, ignore_errors=True)
        self.path = self.dir / 'x.fake'

    def test_a_new_file_is_recorded(self):
        self.recorder.start(str(self.path))
        self.assertTrue(self.recorder.isRecording())

    def test_an_existing_file_is_not_replaced_by_default(self):
        self.path.write_text('precious')
        with self.assertRaisesRegex(FileExistsError, 'overwrite=True'):
            self.recorder.start(str(self.path))
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(FakeWriter.made, [])
        self.assertEqual(self.path.read_text(), 'precious')

    def test_an_existing_file_is_replaced_on_request(self):
        self.path.write_text('old')
        self.recorder.start(str(self.path), overwrite=True)
        self.assertTrue(self.recorder.isRecording())


class TestFallingBehind(RecorderCase):

    def watching(self, **kwargs):
        recorder = QRecorder(self.source, **kwargs)
        self.addCleanup(recorder.stop)
        recorder.start('x.fake')
        self.writer.received = FrameInfo(0, 10.)
        return recorder

    def capture(self, recorder, t):
        recorder._monitor.check(_FRAME, FrameInfo(1, t))

    def test_a_writer_keeping_up_is_left_alone(self):
        recorder = self.watching()
        self.capture(recorder, 10.5)
        self.assertTrue(recorder.isRecording())

    def test_falling_behind_stops_the_recording_by_default(self):
        recorder = self.watching()
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR'):
            self.capture(recorder, 12.)
        self.assertFalse(recorder.isRecording())

    def test_the_writer_says_what_to_try(self):
        recorder = self.watching()
        self.writer.remedy = lambda: 'try the other thing'
        reasons = record(recorder.stopped)
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR'):
            self.capture(recorder, 12.)
        self.assertIn('try the other thing', reasons[0][0])

    def test_the_reason_says_how_far_and_what_to_try(self):
        recorder = self.watching()
        reasons = record(recorder.stopped)
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR') as logs:
            self.capture(recorder, 12.)
        reason = reasons[0][0]
        self.assertIn('2.0 s behind', reason)
        self.assertIn('lower the frame size or rate', reason)
        self.assertIn(reason, logs.output[0])

    def test_behind_is_reported_before_the_recording_stops(self):
        recorder = self.watching()
        states = []
        recorder.behind.connect(lambda lag: states.append(
            recorder.isRecording()))
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR'):
            self.capture(recorder, 12.)
        self.assertEqual(states, [True])

    def test_recording_continues_when_stopping_is_disabled(self):
        recorder = self.watching(stopWhenBehind=False)
        stops = record(recorder.stopped)
        self.capture(recorder, 12.)
        self.assertTrue(recorder.isRecording())
        self.assertEqual(stops, [])

    def test_the_backlog_is_reported(self):
        recorder = self.watching(stopWhenBehind=False)
        fractions = record(recorder.backlog)
        self.capture(recorder, 10.5)
        self.assertEqual(fractions, [(0.5,)])

    def test_the_limits_reach_the_monitor(self):
        recorder = QRecorder(self.source, lagLimit=3., maxMemory=123)
        self.addCleanup(recorder.stop)
        with patch.object(recorder._monitor, 'start') as start:
            recorder.start('x.fake')
        start.assert_called_once_with(self.writer, 30., 3., 123)

    def test_a_larger_limit_allows_a_larger_lag(self):
        recorder = self.watching(lagLimit=5.)
        self.capture(recorder, 12.)
        self.assertTrue(recorder.isRecording())

    def test_a_frame_that_arrives_after_stopping_is_harmless(self):
        recorder = self.watching()
        recorder.stop()
        self.capture(recorder, 99.)


class TestCameraLost(RecorderCase):

    '''A camera that is gone sends no more frames: the recording stops, and
    the frames that were recorded stay.'''

    def setUp(self):
        super().setUp()
        self.source = _LostSource()
        self.recorder.source = self.source

    def test_the_recording_stops_and_says_why(self):
        stopped = record(self.recorder.stopped)
        off = record(self.recorder.recording)
        self.recorder.start('x.fake')
        self.source.emit(3)
        self.source.lost.emit('unplugged')
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(off, [(True,), (False,)])
        (reason,), = stopped
        self.assertIn('camera was lost', reason)
        self.assertIn('unplugged', reason)

    def test_the_frames_that_were_recorded_are_written(self):
        self.recorder.start('x.fake')
        self.source.emit(3)
        self.source.lost.emit('unplugged')
        self.assertEqual(self.writer.written, 3)
        self.assertTrue(self.writer.closed)

    def test_a_loss_when_nothing_is_recorded_does_nothing(self):
        stopped = record(self.recorder.stopped)
        self.recorder.start('x.fake')
        self.recorder.stop()
        self.source.lost.emit('unplugged')
        self.assertEqual(stopped, [])

    def test_a_recording_that_ended_does_not_hear_a_later_loss(self):
        stopped = record(self.recorder.stopped)
        self.recorder.start('x.fake')
        self.recorder.stop()
        self.source.lost.emit('unplugged')
        self.assertEqual(stopped, [])

    def test_a_source_that_cannot_be_lost_records_as_before(self):
        source = FakeSource()           # a file: it has no lost signal
        recorder = QRecorder(source)
        self.addCleanup(recorder.stop)
        recorder.start('x.fake')
        source.emit(2)
        recorder.stop()
        self.assertEqual(self.writer.written, 2)


class _LostSource(FakeSource):
    '''A source of a camera: it can be lost.'''
    lost = QtCore.Signal(str)


class TestFrameSize(RecorderCase):

    def test_a_writer_that_fails_stops_the_recording_with_the_reason(self):
        self.recorder.start('x.fake')
        reasons = record(self.recorder.stopped)
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR') as logs:
            self.writer.finished.emit('the frame size changed')
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(reasons, [('the frame size changed',)])
        self.assertIn('the frame size changed', logs.output[0])

    def test_the_reason_arrives_before_the_recording_ends(self):
        self.recorder.start('x.fake')
        states = []
        self.recorder.stopped.connect(
            lambda reason: states.append(self.recorder.isRecording()))
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR'):
            self.writer.finished.emit('why')
        self.assertEqual(states, [True])

    def test_a_normal_finish_stops_without_a_reason(self):
        self.recorder.start('x.fake')
        reasons = record(self.recorder.stopped)
        self.writer.finished.emit('')
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(reasons, [])

    def test_a_late_failure_is_ignored(self):
        self.recorder.start('x.fake')
        writer = self.writer
        self.recorder.stop()
        reasons = record(self.recorder.stopped)
        writer.finished.emit('late')
        self.assertEqual(reasons, [])


class TestFrameSizeEndToEnd(unittest.TestCase):
    '''A real writer in its thread, and a source whose frames change size.'''

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = FakeSource()
        self.recorder = QRecorder(self.source)
        self.addCleanup(self.recorder.stop)

    def test_the_recording_stops_when_the_size_changes(self):
        self.recorder.start(str(Path(self.folder) / 'x.h5'))
        reasons = record(self.recorder.stopped)
        self.source.newFrame.emit(_FRAME, FrameInfo(0, 10.))
        with self.assertLogs('QVideo.dvr.qrecorder', 'ERROR'):
            self.source.newFrame.emit(np.zeros((6, 8), np.uint8),
                                      FrameInfo(1, 10.1))
            self.assertTrue(
                until(lambda: not self.recorder.isRecording()))
        self.assertEqual(len(reasons), 1)
        self.assertIn('frame size changed', reasons[0][0])


class TestDiskFull(unittest.TestCase):

    '''The recording ends, and says why, if the file cannot be finished.'''

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.source = FakeSource()
        self.recorder = QRecorder(self.source)
        self.recorder.start(str(Path(folder) / 'x.h5'))
        self.reasons = record(self.recorder.stopped)
        self.running = record(self.recorder.recording)
        self.full = OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
        close = QHDF5Writer.close

        def fail(writer):
            close(writer)               # Windows cannot delete an open file
            raise self.full

        patcher = patch.object(QHDF5Writer, 'close', fail)
        patcher.start()
        self.addCleanup(patcher.stop)

    def check(self):
        self.assertFalse(self.recorder.isRecording())
        self.assertEqual(self.running, [(False,)])
        (reason,), = self.reasons       # said once
        self.assertIn('disk is full', reason)

    def test_when_the_user_stops(self):
        self.source.emit(3)
        with self.assertLogs('QVideo', 'ERROR'):
            self.recorder.stop()
        self.check()

    def test_when_a_frame_cannot_be_written(self):
        with (patch.object(QHDF5Writer, '_write', side_effect=self.full),
                self.assertLogs('QVideo', 'ERROR')):
            self.source.emit(1)
            self.assertTrue(until(lambda: self.running))
        self.check()


if __name__ == '__main__':
    unittest.main()
