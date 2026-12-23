'''Unit tests for QVideoWriter.'''
import errno
import os
import time
import unittest
import numpy as np
from qtpy import QtCore, QtWidgets
from QVideo.tests.signals import record
from unittest.mock import Mock, patch
from QVideo.lib.qvideowriter import QVideoWriter
from QVideo.lib.videotypes import FrameInfo


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FRAME = np.zeros((480, 640), dtype=np.uint8)


class _ConcreteWriter(QVideoWriter):
    '''Minimal concrete subclass for testing the base-class write() slot.'''

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._open = False
        self._written = []
        self._infos = []

    def open(self, frame):
        self._open = True
        return True

    def isOpen(self):
        return self._open

    def _write(self, frame, info):
        self._written.append(frame.copy())
        self._infos.append(info)

    def close(self):
        self._open = False


class _FailingWriter(_ConcreteWriter):
    '''Writer whose open() always fails.'''

    def open(self, frame):
        return False


class _SuperCallingWriter(QVideoWriter):
    '''Concrete writer that delegates every abstract method to super(),
    exercising the abstract-method bodies in QVideoWriter.'''

    def open(self, frame):
        return super().open(frame)

    def isOpen(self):
        return super().isOpen()

    def _write(self, frame, info):
        return super()._write(frame, info)

    def close(self):
        return super().close()


class TestQVideoWriterFrameInfo(unittest.TestCase):

    def test_info_is_passed_to_internal_write(self):
        w = _ConcreteWriter('out.avi')
        info = FrameInfo(7, 12.5)
        w.write(_FRAME, info)
        self.assertIs(w._infos[0], info)

    def test_missing_info_is_replaced_by_current_stamp(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertIsInstance(w._infos[0], FrameInfo)

    def test_slot_accepts_signal_with_info(self):
        from qtpy import QtCore
        w = _ConcreteWriter('out.avi')

        class Emitter(QtCore.QObject):
            newFrame = QtCore.Signal(np.ndarray, object)
        e = Emitter()
        e.newFrame.connect(w.write)
        info = FrameInfo(1, 2.)
        e.newFrame.emit(_FRAME, info)
        self.assertIs(w._infos[0], info)


class TestQVideoWriterSignals(unittest.TestCase):

    def test_slot_accepts_a_one_argument_signal(self):
        from qtpy import QtCore

        class Emitter(QtCore.QObject):
            newFrame = QtCore.Signal(np.ndarray)
        w = _ConcreteWriter('out.avi')
        e = Emitter()
        e.newFrame.connect(w.write)
        e.newFrame.emit(_FRAME)
        self.assertEqual(len(w._written), 1)


class TestQVideoWriterReceived(unittest.TestCase):

    def test_nothing_received_at_first(self):
        self.assertIsNone(_ConcreteWriter('out.avi').received)

    def test_the_newest_frame_info_is_kept(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME, FrameInfo(0, 1.))
        newest = FrameInfo(1, 2.)
        w.write(_FRAME, newest)
        self.assertIs(w.received, newest)

    def test_skipped_frames_count_as_received(self):
        w = _ConcreteWriter('out.avi', nskip=3)
        w.write(_FRAME, FrameInfo(0, 1.))
        skipped = FrameInfo(1, 2.)
        w.write(_FRAME, skipped)
        self.assertIs(w.received, skipped)
        self.assertEqual(len(w._written), 1)

    def test_a_missing_info_is_replaced_by_a_stamp(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertIsInstance(w.received, FrameInfo)


class TestQVideoWriterShutdown(unittest.TestCase):
    '''shutdown() runs in the writer's thread, after the waiting frames.'''

    class Driver(QtCore.QObject):
        frame = QtCore.Signal(np.ndarray, object)
        stop = QtCore.Signal()

    def run_in_thread(self, nframes):
        w = _ConcreteWriter('out.avi')
        order = []
        write, close = w._write, w.close
        w._write = lambda frame, info: (time.sleep(0.002), write(frame, info))
        w.close = lambda: (order.append(len(w._written)), close())
        thread = QtCore.QThread()
        w.moveToThread(thread)
        driver = self.Driver()
        driver.frame.connect(w.write)
        driver.stop.connect(w.shutdown)
        thread.start()
        for n in range(nframes):
            driver.frame.emit(_FRAME, FrameInfo(n, float(n)))
        driver.stop.emit()
        finished = thread.wait(5000)
        return w, order, finished

    def test_every_waiting_frame_is_written_before_closing(self):
        w, order, _ = self.run_in_thread(50)
        self.assertEqual(order, [50])

    def test_the_thread_ends(self):
        _, _, finished = self.run_in_thread(5)
        self.assertTrue(finished)

    def test_the_thread_ends_if_the_file_cannot_be_finished(self):
        with patch.object(_ConcreteWriter, 'close',
                          side_effect=OSError(errno.ENOSPC,
                                              os.strerror(errno.ENOSPC))):
            w, _, finished = self.run_in_thread(5)
        self.assertTrue(finished)
        self.assertIn('disk is full', w.failure)

    def test_the_writer_stops_before_the_disk_is_full(self):
        w = _ConcreteWriter('out.avi')
        reasons = record(w.finished)
        space = [Mock(free=2**40), Mock(free=2**20)]
        with (patch('shutil.disk_usage', side_effect=space),
                patch('QVideo.lib.qvideowriter._CHECK_INTERVAL',
                      3 * _FRAME.nbytes)):
            for _ in range(10):
                w.write(_FRAME)
        self.assertEqual(len(w._written), 3)
        (reason,), = reasons
        self.assertIn('nearly full', reason)

    def test_the_file_is_closed(self):
        w, _, _ = self.run_in_thread(5)
        self.assertFalse(w.isOpen())


class TestQVideoWriterInit(unittest.TestCase):

    def test_filename_stored(self):
        w = _ConcreteWriter('out.avi')
        self.assertEqual(w.filename, 'out.avi')

    def test_default_fps(self):
        w = _ConcreteWriter('out.avi')
        self.assertEqual(w.fps, 24)

    def test_custom_fps(self):
        w = _ConcreteWriter('out.avi', fps=60)
        self.assertEqual(w.fps, 60)

    def test_framenumber_starts_at_zero(self):
        w = _ConcreteWriter('out.avi')
        self.assertEqual(w.framenumber, 0)

    def test_default_nskip(self):
        w = _ConcreteWriter('out.avi')
        self.assertEqual(w.nskip, 1)

    def test_custom_nskip(self):
        w = _ConcreteWriter('out.avi', nskip=2)
        self.assertEqual(w.nskip, 2)

    def test_default_nframes(self):
        w = _ConcreteWriter('out.avi')
        self.assertEqual(w.target, 10_000)

    def test_custom_nframes(self):
        w = _ConcreteWriter('out.avi', nframes=50)
        self.assertEqual(w.target, 50)


class TestQVideoWriterWriteOpen(unittest.TestCase):
    '''Tests for the open-on-first-write path.'''

    def test_write_calls_open_when_closed(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertTrue(w.isOpen())

    def test_write_records_the_frame_that_opens_the_file(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertEqual(len(w._written), 1)

    def test_write_open_failure_emits_finished(self):
        w = _FailingWriter('out.avi')
        spy = record(w.finished)
        with self.assertLogs('QVideo.lib.qvideowriter', level='WARNING'):
            w.write(_FRAME)
        self.assertEqual(len(spy), 1)

    def test_write_open_failure_logs_filename(self):
        w = _FailingWriter('out.avi')
        with self.assertLogs('QVideo.lib.qvideowriter', level='WARNING') as cm:
            w.write(_FRAME)
        self.assertTrue(any('out.avi' in msg for msg in cm.output))

    def test_write_open_failure_does_not_leave_open(self):
        w = _FailingWriter('out.avi')
        with self.assertLogs('QVideo.lib.qvideowriter', level='WARNING'):
            w.write(_FRAME)
        self.assertFalse(w.isOpen())


class TestQVideoWriterWriteFrame(unittest.TestCase):
    '''Tests for recording frames.'''

    def _feed(self, w, n):
        '''Send *n* frames numbered from 0; return the numbers written.'''
        for i in range(n):
            w.write(np.full_like(_FRAME, i))
        return [int(f[0, 0]) for f in w._written]

    def test_write_calls_internal_write(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertEqual(len(w._written), 1)

    def test_write_increments_framenumber(self):
        w = _ConcreteWriter('out.avi')
        w.write(_FRAME)
        self.assertEqual(w.framenumber, 1)

    def test_write_emits_frame_number(self):
        w = _ConcreteWriter('out.avi')
        spy = record(w.frameNumber)
        w.write(_FRAME)
        self.assertEqual(len(spy), 1)
        self.assertEqual(spy[0][0], 1)

    def test_multiple_writes_accumulate_framenumber(self):
        w = _ConcreteWriter('out.avi')
        self._feed(w, 5)
        self.assertEqual(w.framenumber, 5)

    def test_write_at_target_emits_finished(self):
        w = _ConcreteWriter('out.avi', nframes=2)
        spy = record(w.finished)
        self._feed(w, 1)
        self.assertEqual(spy, [])
        w.write(_FRAME)   # the last one: it does not wait for another
        self.assertEqual(spy, [('',)])

    def test_write_at_target_does_not_write_frame(self):
        w = _ConcreteWriter('out.avi', nframes=1)
        self._feed(w, 1)
        w.write(_FRAME)   # finished: no write
        self.assertEqual(len(w._written), 1)

    def test_nskip_one_writes_every_frame(self):
        w = _ConcreteWriter('out.avi', nskip=1)
        self.assertEqual(self._feed(w, 5), [0, 1, 2, 3, 4])

    def test_nskip_two_writes_every_second_frame(self):
        w = _ConcreteWriter('out.avi', nskip=2)
        self.assertEqual(self._feed(w, 7), [0, 2, 4, 6])

    def test_nskip_three_writes_every_third_frame(self):
        w = _ConcreteWriter('out.avi', nskip=3)
        self.assertEqual(self._feed(w, 10), [0, 3, 6, 9])

    def test_framenumber_counts_frames_seen(self):
        w = _ConcreteWriter('out.avi', nskip=3)
        self._feed(w, 10)
        self.assertEqual(w.framenumber, 10)

    def test_frame_number_signal_counts_frames_written(self):
        w = _ConcreteWriter('out.avi', nskip=2)
        spy = record(w.frameNumber)
        self._feed(w, 6)
        self.assertEqual([args[0] for args in spy], [1, 2, 3])

    def test_nframes_counts_frames_written_with_nskip(self):
        w = _ConcreteWriter('out.avi', nframes=2, nskip=3)
        spy = record(w.finished)
        self.assertEqual(self._feed(w, 3), [0])
        self.assertEqual(spy, [])
        w.write(_FRAME + 3)   # the fourth frame is the second written
        self.assertEqual(spy, [('',)])
        self.assertEqual(self._feed(w, 20), [0, 3])

    def test_the_frame_is_written_as_it_is(self):
        w = _ConcreteWriter('out.avi')
        frame = np.ones((480, 640), dtype=np.uint8) * 128
        w.write(frame)
        np.testing.assert_array_equal(w._written[0], frame)


class TestQVideoWriterStopping(unittest.TestCase):
    '''A writer says once why it stopped, and then writes nothing.'''

    def setUp(self):
        self.writer = _ConcreteWriter('out.avi')
        self.stops = record(self.writer.finished)
        self.writer.write(_FRAME)

    def test_frames_of_the_same_size_are_written(self):
        self.writer.write(_FRAME)
        self.assertEqual(len(self.writer._written), 2)
        self.assertEqual(self.stops, [])

    def test_a_frame_of_another_size_is_not_written(self):
        self.writer.write(np.zeros((6, 8), dtype=np.uint8))
        self.assertEqual(len(self.writer._written), 1)

    def test_a_change_of_size_says_so_with_both_sizes(self):
        self.writer.write(np.zeros((6, 8), dtype=np.uint8))
        (reason,), = self.stops
        self.assertIn(f'{_FRAME.shape[1]}x{_FRAME.shape[0]} uint8', reason)
        self.assertIn('8x6 uint8', reason)

    def test_a_change_of_color_mode_is_a_change_of_size(self):
        self.writer.write(np.zeros(_FRAME.shape + (3,), dtype=np.uint8))
        self.assertIn('size changed', self.stops[0][0])

    def test_a_change_of_type_is_an_error_too(self):
        self.writer.write(_FRAME.astype(np.uint16))
        self.assertIn('uint16', self.stops[0][0])

    def test_a_writer_that_allows_any_size_accepts_a_change(self):
        class Flexible(_ConcreteWriter):
            fixedSize = False
        writer = Flexible('out.avi')
        stops = record(writer.finished)
        writer.write(_FRAME)
        writer.write(np.zeros((6, 8), dtype=np.uint8))
        self.assertEqual(len(writer._written), 2)
        self.assertEqual(stops, [])

    def test_nothing_is_written_after_stopping(self):
        self.writer.write(np.zeros((6, 8), dtype=np.uint8))
        self.writer.write(_FRAME)
        self.assertEqual(len(self.writer._written), 1)
        self.assertEqual(len(self.stops), 1)

    def test_skipped_frames_are_checked_too(self):
        writer = _ConcreteWriter('out.avi', nskip=3)
        stops = record(writer.finished)
        writer.write(_FRAME)
        writer.write(np.zeros((6, 8), dtype=np.uint8))
        self.assertEqual(len(stops), 1)

    def test_the_target_is_a_normal_stop_with_no_message(self):
        writer = _ConcreteWriter('out.avi', nframes=1)
        stops = record(writer.finished)
        writer.write(_FRAME)
        writer.write(_FRAME)
        self.assertEqual(stops, [('',)])

    def test_an_exception_stops_the_writer_and_is_explained(self):
        writer = _ConcreteWriter('out.avi')
        stops = record(writer.finished)
        with patch.object(writer, '_write', side_effect=ValueError('bad')), \
                self.assertLogs('QVideo.lib.qvideowriter', 'ERROR'):
            writer.write(_FRAME)
        writer.write(_FRAME)
        self.assertEqual(stops, [('ValueError: bad',)])

    def test_a_file_that_cannot_be_opened_says_so(self):
        writer = _FailingWriter('out.avi')
        stops = record(writer.finished)
        with self.assertLogs('QVideo.lib.qvideowriter', 'WARNING'):
            writer.write(_FRAME)
        self.assertIn('out.avi', stops[0][0])


class TestQVideoWriterAbstractBodies(unittest.TestCase):
    '''Exercise the abstract-method bodies reachable via super().'''

    def test_super_open_returns_none(self):
        w = _SuperCallingWriter('out.avi')
        result = w.open(_FRAME)
        self.assertIsNone(result)

    def test_super_isopen_returns_false(self):
        w = _SuperCallingWriter('out.avi')
        self.assertFalse(w.isOpen())

    def test_super_write_returns_none(self):
        w = _SuperCallingWriter('out.avi')
        result = w._write(_FRAME, FrameInfo(0, 0.))
        self.assertIsNone(result)

    def test_super_close_returns_none(self):
        w = _SuperCallingWriter('out.avi')
        result = w.close()
        self.assertIsNone(result)


if __name__ == '__main__':
    unittest.main()


class TestRemedy(unittest.TestCase):

    def test_the_default_advice_is_to_lower_the_load(self):
        self.assertEqual(_ConcreteWriter('x.avi').remedy(),
                         'lower the frame size or rate')
