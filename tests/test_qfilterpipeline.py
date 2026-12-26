'''Unit tests for QFilterPipeline.'''
import inspect
import subprocess
import sys
import gc
import threading
import time
import unittest
from unittest.mock import patch
import weakref
import numpy as np
import qtpy
from qtpy import QtCore, QtTest, QtWidgets
from QVideo.lib.qfilterpipeline import QFilterPipeline
from QVideo.lib.qfilterrack import QFilterRack
from QVideo.lib.videofilter import VideoFilter
from QVideo.lib.qvideofilter import QVideoFilter
from QVideo.lib.videotypes import FrameInfo
from QVideo.tests.signals import record


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class _Source(QtCore.QObject):
    '''Stands in for a QVideoSource.'''
    newFrame = QtCore.Signal(np.ndarray, object)
    shapeChanged = QtCore.Signal(QtCore.QSize)
    fps = 30.
    shape = QtCore.QSize(4, 4)

    def send(self, index: int) -> FrameInfo:
        info = FrameInfo(index, float(index))
        self.newFrame.emit(np.full((4, 4), index, dtype=np.uint8), info)
        return info


class _Receiver(QtCore.QObject):
    '''Keeps what a signal sends to its slot.'''

    def __init__(self):
        super().__init__()
        self.seen = []

    @QtCore.Slot(QtCore.QSize)
    def take(self, size):
        self.seen.append(size)


class _Add(VideoFilter):
    def __init__(self, n):
        super().__init__()
        self.n = n

    def __call__(self, image):
        return image + self.n


class _Gate(VideoFilter):
    '''Blocks inside the worker until released; records what it saw.'''

    def __init__(self):
        super().__init__()
        self.started = threading.Event()
        self.release = threading.Event()
        self.seen = []
        self.thread = None

    def __call__(self, image):
        self.thread = QtCore.QThread.currentThread()
        self.seen.append(int(image[0, 0]))
        self.started.set()
        self.release.wait(3.)
        return image


class _Boom(VideoFilter):
    def __call__(self, image):
        raise ValueError('boom')


class _Nothing(VideoFilter):
    def __call__(self, image):
        return None


def wait_until(condition, timeout=3.):
    deadline = time.monotonic() + timeout
    while not condition() and time.monotonic() < deadline:
        QtTest.QTest.qWait(5)
    return condition()


class PipelineTestCase(unittest.TestCase):

    def make(self, filters=(), **kwargs):
        self.source = _Source()
        self.pipeline = QFilterPipeline(self.source, filters, **kwargs)
        self.out = []
        self.pipeline.newFrame.connect(
            lambda frame, info: self.out.append((int(frame[0, 0]), info)))
        self.addCleanup(self.pipeline.stop)
        return self.pipeline

    def values(self):
        return [value for value, _ in self.out]


class TestAnotherSource(PipelineTestCase):

    def test_it_tells_the_shape_of_its_frames(self):
        pipeline = self.make()
        shapes = record(pipeline.upstreamChanged)
        other = _Source()
        other.shape = QtCore.QSize(8, 6)
        pipeline.upstream = other
        pipeline.upstream = None        # no frames, so no shape
        self.assertEqual(shapes, [(QtCore.QSize(8, 6),)])


class TestWithoutASource(unittest.TestCase):

    def setUp(self):
        self.pipeline = QFilterPipeline(None)
        self.addCleanup(self.pipeline.stop)

    def test_it_has_no_frame_rate(self):
        self.assertEqual(self.pipeline.fps, 0.)

    def test_it_has_an_empty_shape(self):
        self.assertTrue(self.pipeline.shape.isEmpty())

    def test_it_follows_a_rack_that_has_gone(self):
        self.pipeline.rack = None
        self.pipeline._syncRack()           # a queued signal can come late
        self.assertEqual(self.pipeline.filters, ())


class TestPassThrough(PipelineTestCase):

    def test_frames_pass_through_with_no_filters(self):
        self.make()
        self.source.send(5)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(self.values(), [5])

    def test_info_is_the_one_the_source_emitted(self):
        self.make()
        info = self.source.send(7)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertIs(self.out[0][1], info)

    def test_frames_keep_their_order(self):
        self.make()
        for i in range(3):
            self.source.send(i)
            self.assertTrue(wait_until(lambda i=i: len(self.out) == i + 1))
        self.assertEqual(self.values(), [0, 1, 2])


class _Deep(VideoFilter):
    '''Keeps the scale of a deep frame; records what it was given.'''
    deep = True

    def __init__(self):
        super().__init__()
        self.seen = []

    def __call__(self, image):
        self.seen.append(image.dtype)
        return image


class _Shallow(_Deep):
    deep = False


class TestDeepFrames(PipelineTestCase):

    def send(self):
        frame = np.full((4, 4), 4095, np.uint16)
        info = FrameInfo(0, 0., levels=(0, 4095))
        self.source.newFrame.emit(frame, info)
        self.assertTrue(wait_until(lambda: self.out))
        return self.out[0][1]

    def test_a_deep_filter_sees_the_counts_and_the_levels_stay(self):
        deep = _Deep()
        self.make([deep])
        info = self.send()
        self.assertEqual(deep.seen, [np.uint16])
        self.assertEqual(info.levels, (0, 4095))

    def test_other_filters_see_the_frame_scaled_to_8_bits(self):
        shallow = _Shallow()
        self.make([shallow])
        info = self.send()
        self.assertEqual(shallow.seen, [np.uint8])
        self.assertEqual(self.values(), [255])
        self.assertIsNone(info.levels)

    def test_the_rest_of_the_pipeline_sees_8_bits(self):
        deep, shallow, after = _Deep(), _Shallow(), _Deep()
        self.make([deep, shallow, after])
        self.send()
        self.assertEqual(after.seen, [np.uint8])

    def test_without_filters_the_frame_and_the_info_pass_unchanged(self):
        self.make()
        info = self.send()
        self.assertEqual(self.values(), [4095])
        self.assertEqual(info.levels, (0, 4095))

    def test_8_bit_frames_are_left_alone_by_every_filter(self):
        shallow = _Shallow()
        self.make([shallow])
        self.source.send(3)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(shallow.seen, [np.uint8])
        self.assertEqual(self.values(), [3])


class TestFilters(PipelineTestCase):

    def test_filters_apply_in_order(self):
        class Double(VideoFilter):
            def __call__(self, image):
                return image * 2
        self.make([_Add(1), Double()])
        self.source.send(3)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(self.values(), [8])          # (3 + 1) * 2

    def test_filters_run_off_the_calling_thread(self):
        gate = _Gate()
        gate.release.set()
        self.make([gate])
        self.source.send(1)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertIsNot(gate.thread, QtCore.QThread.currentThread())

    def test_replacing_the_filters_takes_effect_on_the_next_frame(self):
        self.make([_Add(1)])
        self.source.send(1)
        self.assertTrue(wait_until(lambda: len(self.out) == 1))
        self.pipeline.filters = [_Add(10)]
        self.source.send(1)
        self.assertTrue(wait_until(lambda: len(self.out) == 2))
        self.assertEqual(self.values(), [2, 11])

    def test_filters_property_returns_the_active_filters(self):
        add = _Add(1)
        self.make([add])
        self.assertEqual(self.pipeline.filters, (add,))

    def test_a_filter_returning_none_emits_nothing(self):
        self.make([_Nothing()])
        self.source.send(1)
        QtTest.QTest.qWait(100)
        self.assertEqual(self.out, [])


class TestBusyWorker(PipelineTestCase):
    '''What happens to frames that arrive while the worker is busy.'''

    def _busy(self, depth):
        gate = _Gate()
        self.make([gate], depth=depth)
        self.dropped = []
        self.pipeline.framesDropped.connect(self.dropped.append)
        self.source.send(0)
        self.assertTrue(gate.started.wait(2.))
        return gate

    def test_default_depth_keeps_only_the_latest_frame(self):
        gate = self._busy(depth=1)
        for i in range(1, 5):
            self.source.send(i)
        gate.release.set()
        self.assertTrue(wait_until(lambda: len(self.out) == 2))
        self.assertEqual(self.values(), [0, 4])

    def test_dropped_frames_are_counted_and_signalled(self):
        gate = self._busy(depth=1)
        for i in range(1, 5):
            self.source.send(i)
        gate.release.set()
        self.assertTrue(wait_until(lambda: sum(self.dropped) == 3))

    def test_deeper_queue_keeps_the_newest_frames_that_fit(self):
        gate = self._busy(depth=3)
        for i in range(1, 6):
            self.source.send(i)
        gate.release.set()
        self.assertTrue(wait_until(lambda: len(self.out) == 4))
        self.assertEqual(self.values(), [0, 3, 4, 5])
        self.assertEqual(sum(self.dropped), 2)

    def test_no_drops_when_the_worker_keeps_up(self):
        self.make()
        self.dropped = []
        self.pipeline.framesDropped.connect(self.dropped.append)
        for i in range(5):
            self.source.send(i)
            self.assertTrue(wait_until(lambda i=i: len(self.out) == i + 1))
        self.assertEqual(self.dropped, [])


class TestFailure(PipelineTestCase):

    def test_failed_filter_is_reported(self):
        boom = _Boom()
        self.make([boom])
        failures = []
        self.pipeline.filterFailed.connect(
            lambda f, error: failures.append((f, error)))
        self.source.send(1)
        self.assertTrue(wait_until(lambda: failures))
        self.assertIs(failures[0][0], boom)
        self.assertIsInstance(failures[0][1], ValueError)

    def test_frame_passes_through_the_failed_filter(self):
        self.make([_Add(1), _Boom(), _Add(10)])
        self.pipeline.filterFailed.connect(lambda f, e: None)
        self.source.send(1)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(self.values(), [12])        # 1 + 1 (skip) + 10

    def test_failed_filter_is_removed_and_reported_once(self):
        boom = _Boom()
        self.make([boom])
        failures = []
        self.pipeline.filterFailed.connect(lambda f, e: failures.append(f))
        for i in range(3):
            self.source.send(i)
            self.assertTrue(wait_until(lambda i=i: len(self.out) == i + 1))
        self.assertEqual(len(failures), 1)
        self.assertNotIn(boom, self.pipeline.filters)

    def test_failure_is_logged_with_the_filter_name(self):
        self.make([_Boom()])
        with self.assertLogs('QVideo.lib.qfilterpipeline',
                             level='ERROR') as cm:
            self.source.send(1)
            self.assertTrue(wait_until(lambda: self.out))
        self.assertIn('_Boom', cm.output[0])


class TestNoImage(PipelineTestCase):

    def test_a_filter_that_returns_no_image_is_removed(self):
        stage = QFilterPipeline(None, [lambda frame: 3])
        self.addCleanup(stage.stop)
        frame = np.zeros((4, 4), np.uint8)
        with self.assertLogs('QVideo.lib.qfilterpipeline', 'ERROR') as logs:
            result, _ = stage._stage._apply(frame, None)
        self.assertIs(result, frame)
        self.assertIn('<lambda> failed', logs.output[0])
        self.assertIn('not int', logs.output[0])
        self.assertEqual(stage.filters, ())


@unittest.skipIf(qtpy.PYSIDE6, 'PySide6 crashes when a pipeline is dropped '
                 'while its source emits (TODO.md, "Flaky CI jobs")')
class TestWhileFramesArrive(PipelineTestCase):
    '''Pipelines that are made, switched and stopped while a source emits.

    This is as often as a person does it: a pipeline is made when a camera is
    opened, its source is changed when the camera is, and it is stopped when
    the window closes, while the camera goes on emitting.  (A test that did it
    every few milliseconds found a real hazard, which is in ``TODO.md``: the
    receiver of a direct connection that is destroyed while another thread
    emits.  With ``QMutexLocker`` and ``QWaitCondition`` in the pipeline it
    crashed the interpreter about one run in three on a macOS development
    machine, and once in CI.)
    '''

    def emitting(self, source):
        '''Emit frames from a thread, about 200 a second, until the end.'''
        done = threading.Event()

        def emit():
            index = 0
            while not done.is_set():
                source.send(index % 200)
                index += 1
                time.sleep(0.005)
        thread = threading.Thread(target=emit)
        thread.start()

        def stop():
            done.set()
            thread.join()
        self.addCleanup(stop)

    def test_pipelines_come_and_go_while_frames_arrive(self):
        source = _Source()
        self.emitting(source)
        for _ in range(5):
            pipeline = QFilterPipeline(source, [])
            pipeline.newFrame.connect(lambda frame, info: None)
            QtTest.QTest.qWait(50)
            pipeline.stop()
            del pipeline

    def test_the_source_is_changed_while_frames_arrive(self):
        first, second = _Source(), _Source()
        self.emitting(first)
        self.emitting(second)
        pipeline = QFilterPipeline(first, [])
        self.addCleanup(pipeline.stop)
        seen = []
        pipeline.newFrame.connect(lambda frame, info: seen.append(1))
        QtTest.QTest.qWait(50)
        for source in (second, first, second):
            pipeline.upstream = source
            QtTest.QTest.qWait(50)
        self.assertTrue(seen)


class TestSourceInterface(PipelineTestCase):
    '''The pipeline can stand in for a QVideoSource.'''

    def test_the_pipeline_is_a_video_source(self):
        from QVideo.lib.qvideosource import QVideoSource
        self.make()
        self.assertIsInstance(self.pipeline, QVideoSource)
        self.assertIs(self.pipeline.upstream, self.source)

    def test_pause_holds_back_the_frames_until_resume(self):
        self.make()
        self.pipeline.pause()
        for index in (1, 2, 3):
            self.source.send(index)
        QtTest.QTest.qWait(100)
        # pausing takes effect after the read in progress: at most one
        # frame gets through
        self.assertLessEqual(len(self.values()), 1)
        self.pipeline.resume()
        self.source.send(4)
        self.assertTrue(wait_until(lambda: 4 in self.values()))

    def test_a_pipeline_can_filter_a_pipeline(self):
        self.make([_Add(1)])
        second = QFilterPipeline(self.pipeline, [_Add(10)])
        self.addCleanup(second.stop)
        out = []
        second.newFrame.connect(
            lambda frame, info: out.append((int(frame[0, 0]), info)))
        info = self.source.send(5)
        self.assertTrue(wait_until(lambda: len(out) == 1))
        self.assertEqual(out[0][0], 16)
        self.assertEqual(out[0][1], info)
        self.assertEqual(second.fps, 30.)

    def test_a_stopped_pipeline_runs_again_when_started(self):
        self.make()
        self.source.send(1)
        self.assertTrue(wait_until(lambda: self.values() == [1]))
        self.pipeline.stop()
        self.assertFalse(self.pipeline.isRunning())
        self.source.send(2)
        QtTest.QTest.qWait(50)
        self.assertEqual(self.values(), [1])
        self.pipeline.start()
        self.source.send(3)
        self.assertTrue(wait_until(lambda: self.values() == [1, 3]))

    def test_depth_is_what_the_pipeline_was_given(self):
        self.assertEqual(self.make(depth=4).depth, 4)

    def test_fps_comes_from_the_source(self):
        self.make()
        self.assertEqual(self.pipeline.fps, 30.)

    def test_shape_comes_from_the_source(self):
        self.make()
        self.assertEqual(self.pipeline.shape, QtCore.QSize(4, 4))

    def test_shape_changes_are_forwarded(self):
        self.make()
        # A lambda would not do: PySide6 runs it in the thread of the sender,
        # which is the pipeline's, and that has no event loop.  A slot of an
        # object of this thread is what a screen has.
        receiver = _Receiver()
        self.pipeline.shapeChanged.connect(receiver.take)
        self.source.shapeChanged.emit(QtCore.QSize(8, 6))
        self.assertEqual(receiver.seen, [QtCore.QSize(8, 6)])

    def test_changing_the_source_reroutes_frames(self):
        self.make()
        other = _Source()
        self.pipeline.upstream = other
        self.source.send(1)
        other.send(2)
        self.assertTrue(wait_until(lambda: self.out))
        QtTest.QTest.qWait(50)
        self.assertEqual(self.values(), [2])


class TestRack(PipelineTestCase):
    '''A pipeline follows the enabled filters of a QFilterRack.'''

    def setUp(self):
        self.rack = QFilterRack()
        self.addCleanup(self.rack.pipeline.stop)
        self.widgets = []
        for n in (1, 10):
            widget = QVideoFilter(None, f'+{n}', _Add(n))
            widget.setChecked(True)
            self.rack.add(widget)
            self.widgets.append(widget)

    def pipeline_with_rack(self, **kwargs):
        pipeline = self.make(rack=self.rack, **kwargs)
        return pipeline

    def test_starts_with_the_checked_filters(self):
        pipeline = self.pipeline_with_rack()
        self.assertEqual(pipeline.filters,
                         tuple(w.videoFilter for w in self.widgets))

    def test_toggling_a_filter_updates_the_pipeline(self):
        pipeline = self.pipeline_with_rack()
        self.widgets[0].setChecked(False)
        self.assertEqual(pipeline.filters, (self.widgets[1].videoFilter,))

    def test_adding_a_filter_updates_the_pipeline(self):
        pipeline = self.pipeline_with_rack()
        extra = QVideoFilter(None, 'extra', _Add(100))
        extra.setChecked(True)
        self.rack.add(extra)
        self.assertEqual(pipeline.filters[-1], extra.videoFilter)

    def test_frames_are_filtered_by_the_rack_filters(self):
        self.pipeline_with_rack()
        self.source.send(1)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(self.values(), [12])             # 1 + 1 + 10

    def test_failed_filter_switches_its_widget_off(self):
        boom = QVideoFilter(None, 'boom', _Boom())
        boom.setChecked(True)
        self.rack.add(boom)
        pipeline = self.pipeline_with_rack()
        self.source.send(1)
        self.assertTrue(wait_until(lambda: not boom.isChecked()))
        self.assertIn('boom', boom.toolTip())
        self.assertNotIn(boom.videoFilter, pipeline.filters)

    def test_rechecking_a_failed_filter_puts_it_back(self):
        boom = QVideoFilter(None, 'boom', _Boom())
        boom.setChecked(True)
        self.rack.add(boom)
        pipeline = self.pipeline_with_rack()
        self.source.send(1)
        self.assertTrue(wait_until(lambda: not boom.isChecked()))
        boom.setChecked(True)
        self.assertIn(boom.videoFilter, pipeline.filters)

    def test_detaching_the_rack_stops_following_it(self):
        pipeline = self.pipeline_with_rack()
        pipeline.rack = None
        before = pipeline.filters
        self.widgets[0].setChecked(False)
        self.assertEqual(pipeline.filters, before)


class TestNoSource(PipelineTestCase):

    def test_source_can_be_cleared(self):
        self.make()
        self.pipeline.upstream = None
        self.source.send(1)
        QtTest.QTest.qWait(50)
        self.assertEqual(self.out, [])
        self.assertIsNone(self.pipeline.upstream)

    def test_source_can_be_set_again_after_clearing(self):
        self.make()
        self.pipeline.upstream = None
        self.pipeline.upstream = self.source
        self.source.send(3)
        self.assertTrue(wait_until(lambda: self.out))
        self.assertEqual(self.values(), [3])


class TestDroppingAStack(unittest.TestCase):
    '''Dropping the last reference to a running pipeline must not abort Qt
    ("QThread: Destroyed while thread is still running").'''

    CODE = '''
import os, gc
os.environ['QT_QPA_PLATFORM'] = 'offscreen'
import numpy as np
from qtpy import QtCore, QtWidgets
app = QtWidgets.QApplication([])
from QVideo.lib import QFilterPipeline


class Source(QtCore.QObject):
    newFrame = QtCore.Signal(np.ndarray, object)
    shapeChanged = QtCore.Signal(QtCore.QSize)
    shape = QtCore.QSize(4, 4)


def build():
    pipeline = QFilterPipeline(Source())
    assert pipeline.isRunning()


build()
gc.collect()
print('survived')
'''

    def test_dropping_a_running_pipeline_is_safe(self):
        result = subprocess.run([sys.executable, '-c', self.CODE],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-400:])
        self.assertIn('survived', result.stdout)
        self.assertNotIn('Destroyed while thread', result.stderr)

    def test_a_pipeline_takes_no_parent(self):
        '''A parent would let Qt delete the running thread.'''
        parameters = inspect.signature(QFilterPipeline).parameters
        self.assertNotIn('parent', parameters)

    def test_a_failed_construction_is_quiet(self):
        code = ("import os\n"
                "os.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
                "from qtpy import QtWidgets\n"
                "app = QtWidgets.QApplication([])\n"
                "from QVideo.lib import QFilterPipeline\n"
                "try:\n    QFilterPipeline()\n"
                "except TypeError:\n    pass\n"
                "import gc; gc.collect(); print('done')\n")
        result = subprocess.run([sys.executable, '-c', code],
                                capture_output=True, text=True)
        self.assertIn('done', result.stdout)
        self.assertNotIn('Exception ignored', result.stderr)


class TestLifecycle(PipelineTestCase):

    def test_finalizer_ignores_a_deleted_thread(self):
        pipeline = self.make()
        with patch.object(QFilterPipeline, 'isRunning',
                          side_effect=RuntimeError):
            pipeline.__del__()
        self.assertTrue(pipeline.isRunning())

    def test_thread_is_running_after_creation(self):
        self.make()
        self.assertTrue(self.pipeline.isRunning())

    def test_stop_ends_the_thread(self):
        self.make()
        self.pipeline.stop()
        self.assertFalse(self.pipeline.isRunning())

    def test_stop_is_idempotent(self):
        self.make()
        self.pipeline.stop()
        self.pipeline.stop()
        self.assertFalse(self.pipeline.isRunning())

    def test_frames_after_stop_are_ignored(self):
        self.make()
        self.pipeline.stop()
        self.source.send(1)
        QtTest.QTest.qWait(50)
        self.assertEqual(self.out, [])

    def test_stop_while_a_filter_is_busy_does_not_hang(self):
        gate = _Gate()
        self.make([gate])
        self.source.send(1)
        self.assertTrue(gate.started.wait(2.))
        gate.release.set()
        self.pipeline.stop()
        self.assertFalse(self.pipeline.isRunning())


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
