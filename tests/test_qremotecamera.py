'''Unit tests for QRemoteCamera: a camera in a process of its own.'''
import importlib.util
import os
import queue
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from unittest.mock import patch
import unittest.mock

from multiprocessing.connection import Connection

import numpy as np
from qtpy import QtWidgets

from QVideo.lib import CameraError, QCameraTree, QVideoSource
from QVideo.lib.remote.protocol import EVENT, REPLY
from QVideo.lib.remote import QRemoteCamera
from QVideo.tests.signals import record

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

LOGGER = 'QVideo.lib.remote.camera'
DEEP = 'QVideo.tests.remotecameras:DeepCamera'
FAILING = 'QVideo.tests.remotecameras:FailingCamera'
FLOATING = 'QVideo.tests.remotecameras:FloatCamera'
STATES = 'QVideo.tests.remotecameras:StatesCamera'
CHANGING = 'QVideo.tests.remotecameras:ChangingCamera'
LOSING = 'QVideo.tests.remotecameras:LosingCamera'
SHRINKING = 'QVideo.tests.remotecameras:ShrinkingCamera'
AUTOMATIC = 'QVideo.tests.remotecameras:AutomaticCamera'
SWITCHED = 'QVideo.tests.test_qvivacamera:SwitchedCamera'

# A camera in a process of its own needs file descriptors to pass to the
# worker, which Windows does not have.
not_on_windows = unittest.skipIf(sys.platform == 'win32',
                                 'not available on Windows yet')


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return subprocess.run(['ps', '-o', 'stat=', '-p', str(pid)],
                          capture_output=True, text=True
                          ).stdout.strip().startswith(('R', 'S', 'U', 'I'))


def wait_for(condition, seconds=10.) -> bool:
    end = time.perf_counter() + seconds
    while time.perf_counter() < end:
        if condition():
            return True
        app.processEvents()
        time.sleep(0.02)
    return False


@not_on_windows
class TestRemoteCamera(unittest.TestCase):

    def setUp(self):
        self.camera = QRemoteCamera('noise')
        self.addCleanup(self.camera.close)

    def test_mirrors_the_camera(self):
        self.assertTrue(self.camera.isOpen())
        self.assertEqual(self.camera.name, 'QNoiseCamera')
        self.assertEqual(set(self.camera.properties),
                         {'width', 'height', 'fps', 'color', 'blacklevel',
                          'whitelevel'})
        self.assertEqual(self.camera.width, 640)
        self.assertEqual(self.camera.shape.height(), 480)

    def test_read_only_stays_read_only(self):
        self.assertIsNone(self.camera.properties['color']['setter'])

    def test_settings_in_one_request(self):
        with patch.object(self.camera, '_call',
                          wraps=self.camera._call) as call:
            self.assertEqual(self.camera.settings['fps'], 30.)
            self.assertIn('color', self.camera.state())
        self.assertEqual(call.call_count, 2)
        self.assertNotIn('color', self.camera.settings)
        self.camera.settings = {'blacklevel': 10, 'whitelevel': 20}
        self.assertEqual(self.camera.blacklevel, 10)

    def test_one_name_must_be_in_a_list(self):
        with self.assertRaisesRegex(CameraError, 'nodeState'):
            self.camera.state('width')

    def test_reads_frames(self):
        self.camera.settings = {'blacklevel': 10, 'whitelevel': 20}
        ok, frame = False, None
        for _ in range(10):
            ok, frame = self.camera.saferead()
            if ok and frame.max() < 20:
                break
        self.assertTrue(ok)
        self.assertEqual(frame.shape, (480, 640))
        self.assertEqual(frame.dtype, np.uint8)
        self.assertLess(frame.max(), 20)

    def test_a_camera_without_levels_has_none(self):
        for _ in range(10):
            if self.camera.saferead()[0]:
                break
        self.assertIsNone(self.camera.levels)

    def test_the_levels_cross_with_the_frame(self):
        camera = QRemoteCamera(DEEP)
        self.addCleanup(camera.close)
        ok, frame = False, None
        for _ in range(10):
            ok, frame = camera.saferead()
            if ok:
                break
        self.assertTrue(ok)
        self.assertEqual((frame.dtype, int(frame.max())), (np.uint16, 4095))
        self.assertEqual(camera.levels, (0., 4095.))

    def test_frame_is_a_copy(self):
        ok, first = self.camera.saferead()
        self.assertTrue(ok)
        before = first.copy()
        for _ in range(10):
            self.camera.saferead()
        np.testing.assert_array_equal(first, before)

    def test_new_shape_is_announced_and_delivered(self):
        spy = record(self.camera.shapeChanged)
        self.camera.width = 320
        # The worker may announce the shape before it answers the request:
        # the listener thread then emits the signal, which the main thread
        # receives with its next events.  Either way it is emitted once.
        self.assertTrue(wait_for(lambda: len(spy) == 1))
        self.assertEqual((spy[0][0].width(), spy[0][0].height()),
                         (320, 480))
        shape = None
        for _ in range(20):
            ok, frame = self.camera.saferead()
            if ok and frame.shape[1] == 320:
                shape = frame.shape
                break
        self.assertEqual(shape, (480, 320))
        for _ in range(5):
            self.camera.saferead()
        self.assertEqual(len(spy), 1)       # frames do not announce shapes

    def test_a_shape_announced_by_the_listener_arrives_once(self):
        spy = record(self.camera.shapeChanged)
        thread = threading.Thread(target=self.camera._changed,
                                  args=((320, 480),))
        thread.start()
        thread.join()
        self.assertTrue(wait_for(lambda: len(spy) == 1))
        self.camera._changed((320, 480))        # the answer to the request
        app.processEvents()
        self.assertEqual(len(spy), 1)

    def test_larger_frames_get_a_new_ring(self):
        self.camera.width = 1000
        self.camera.height = 800
        shape = None
        for _ in range(30):
            ok, frame = self.camera.saferead()
            if ok and frame.shape == (800, 1000):
                shape = frame.shape
                break
        self.assertEqual(shape, (800, 1000))

    def test_a_ring_that_was_replaced_meanwhile_is_a_failed_read(self):
        module = sys.modules['QVideo.lib.remote.camera']
        with patch.object(module, '_attach', side_effect=FileNotFoundError):
            self.assertEqual(self.camera.saferead(), (False, None))
        self.assertTrue(wait_for(lambda: self.camera.saferead()[0]))

    def test_it_opens_again_with_a_new_worker(self):
        first = self.camera._process.pid
        self.assertTrue(self.camera.saferead()[0])  # it has a ring to forget
        self.camera.close()
        self.camera.open()
        self.assertTrue(self.camera.isOpen())
        self.assertNotEqual(self.camera._process.pid, first)
        ok = False
        for _ in range(10):
            ok, frame = self.camera.saferead()
            if ok:
                break
        self.assertTrue(ok)
        self.assertEqual(frame.shape, (480, 640))

    def test_a_notice_after_close_is_a_failed_read(self):
        self.camera.close()
        notice = (1, self.camera._generation, 0, 2, 2, 0, 0,
                  float('nan'), float('nan'), float('nan'))
        self.assertEqual(self.camera._copy(*notice), (False, None))

    def test_unknown_request_is_reported(self):
        with self.assertRaises(CameraError):
            self.camera._call('nothing')

    def test_close_ends_the_worker(self):
        pid = self.camera._process.pid
        self.camera.close()
        self.assertFalse(self.camera.isOpen())
        self.assertTrue(wait_for(lambda: not alive(pid)))

    def test_a_dead_worker_is_an_error_not_a_hang(self):
        lost = record(self.camera.lost)
        self.camera._process.kill()
        self.camera._process.wait()
        with self.assertRaises(CameraError):
            self.camera.get('fps')

        # The listener thread notes the death, and the next read makes it
        # the loss of the camera; which of the two is first does not matter.
        # (The read clears the reason, so the reason is not what to look at.)
        def read_fails_and_the_camera_is_lost() -> bool:
            ok, frame = self.camera.saferead()
            return not ok and bool(lost)
        self.assertTrue(wait_for(read_fails_and_the_camera_is_lost))
        self.assertEqual(len(lost), 1)

    def test_a_worker_that_goes_while_a_frame_arrives_is_a_failed_read(self):
        # The announcement of a frame of a new ring is read, and the worker
        # is gone before it can say where the ring is.
        self.camera._generation = -1
        ok, frame = self.camera.saferead()      # the ring is found at once
        self.assertTrue(ok)
        self.camera._generation = -1
        self.camera._process.kill()
        self.camera._process.wait()
        self.assertTrue(wait_for(lambda: self.camera._ended))
        nan = float('nan')
        notice = (1, 99, 0, 480, 640, 0, 0, nan, nan, nan)
        self.assertEqual(self.camera._copy(*notice), (False, None))


@unittest.skipUnless(os.environ.get('QVIDEO_TEST_HARDWARE') == 'opencv',
                     'set QVIDEO_TEST_HARDWARE=opencv to use the laptop camera')
@not_on_windows
class TestOpenCVHardware(unittest.TestCase):

    def test_color_frames_and_resolutions(self):
        camera = QRemoteCamera('opencv')
        original = camera.resolution
        try:
            ok, frame = False, None
            for _ in range(60):
                ok, frame = camera.saferead()
                if ok:
                    break
            self.assertTrue(ok)
            self.assertEqual(frame.ndim, 3)
            self.assertEqual(frame.shape[2], 3)
            small = camera.properties['resolution']['choices'][0]
            spy = record(camera.shapeChanged)
            camera.resolution = small
            self.assertTrue(wait_for(lambda: len(spy) == 1))
            w, h = camera.shape.width(), camera.shape.height()
            for _ in range(60):
                ok, frame = camera.saferead()
                if ok and frame.shape[:2] == (h, w):
                    break
            self.assertEqual(frame.shape, (h, w, 3))
            self.assertEqual(len(spy), 1)
        finally:
            camera.resolution = original
            camera.close()


@not_on_windows
class TestWithTheSourceAndTheTree(unittest.TestCase):

    def test_source_delivers_frames(self):
        camera = QRemoteCamera('noise')
        source = QVideoSource(camera)
        spy = record(source.newFrame)
        source.start()
        try:
            self.assertTrue(wait_for(lambda: len(spy) >= 3))
        finally:
            source.stop()
            source.wait()
            camera.close()
        frame, info = spy[0]
        self.assertEqual(frame.shape, (480, 640))
        self.assertEqual(info.index, 0)

    def test_the_tree_does_not_ask_for_each_property(self):
        camera = QRemoteCamera('noise')
        self.addCleanup(camera.close)
        with patch.object(camera, '_call', wraps=camera._call) as call:
            tree = QCameraTree(camera)
            self.addCleanup(tree.stop)
        self.assertNotIn('get', [c.args[0] for c in call.call_args_list])

    def test_the_tree_builds_from_the_proxy(self):
        camera = QRemoteCamera('noise')
        tree = QCameraTree(camera)
        try:
            self.assertIn('blacklevel', tree._parameters)
            tree._parameters['blacklevel'].setValue(60)
            self.assertTrue(wait_for(lambda: camera.blacklevel == 60))
        finally:
            tree.stop()
            camera.close()


@not_on_windows
class TestTheWorkerOpening(unittest.TestCase):

    '''A camera that cannot open is reported; only a bug is logged.

    The proxy reports the message of the worker.  A traceback on the
    terminal for a camera that says what is wrong would show for every
    backend that Camera() tries.
    '''

    REFUSING = 'QVideo.tests.remotecameras:RefusingCamera'

    def run_worker(self, key: str):
        '''Run the worker for *key* here; return its exit code and reply.'''
        from QVideo.lib.remote import worker as _remoteworker
        rpc, theirRpc = socket.socketpair()
        frames, theirFrames = socket.socketpair(socket.AF_UNIX,
                                                socket.SOCK_DGRAM)
        for end in (rpc, theirRpc, frames, theirFrames):
            self.addCleanup(end.close)
        code = _remoteworker.main([key, '0',
                                   str(os.dup(theirRpc.fileno())),
                                   str(os.dup(theirFrames.fileno()))])
        reply = Connection(os.dup(rpc.fileno())).recv()
        return code, reply

    def test_a_camera_that_says_why_is_reported_without_a_traceback(self):
        with self.assertNoLogs('QVideo.remote.worker', 'DEBUG'):
            code, reply = self.run_worker(self.REFUSING)
        self.assertEqual(code, 1)
        self.assertEqual(reply[:2], (REPLY, False))
        self.assertIn('DriverError: no producer here', reply[2])

    def test_any_other_failure_keeps_its_traceback(self):
        with self.assertLogs('QVideo.remote.worker', 'ERROR') as logs:
            code, reply = self.run_worker('nothing')
        self.assertEqual(code, 1)
        self.assertFalse(reply[1])
        self.assertIsNotNone(logs.records[0].exc_info)

    def test_the_proxy_reports_the_message(self):
        with self.assertRaisesRegex(CameraError, 'no producer here'):
            QRemoteCamera(self.REFUSING)


@not_on_windows
class TestTheChooser(unittest.TestCase):

    '''The chooser opens a backend that needs the worker in one, unasked.'''

    def open(self, worker: bool):
        from argparse import ArgumentParser
        from QVideo.cameras import chooser
        from QVideo.cameras.chooser import BACKENDS, camera_parser
        entry = BACKENDS['noise']._replace(worker=worker)
        parser = camera_parser(ArgumentParser())
        with unittest.mock.patch.object(sys, 'argv', ['x']), \
                unittest.mock.patch.dict(BACKENDS, {'noise': entry}):
            return chooser.open_camera(parser)

    def test_a_backend_that_needs_the_worker_opens_in_it(self):
        key, camera = self.open(worker=True)
        try:
            self.assertEqual(key, 'noise')
            self.assertIsInstance(camera, QRemoteCamera)
            self.assertTrue(camera.isOpen())
        finally:
            camera.close()

    def test_any_other_backend_is_in_this_process(self):
        key, camera = self.open(worker=False)
        self.assertNotIsInstance(camera, QRemoteCamera)
        camera.close()


@not_on_windows
class TestStates(unittest.TestCase):

    '''A tree asks the worker for the states of nodes.'''

    def setUp(self):
        self.camera = QRemoteCamera(STATES)
        self.addCleanup(self.camera.close)

    def test_a_request_reads_the_nodes_in_the_worker(self):
        states = self.camera.nodeState(['a', 'b'])
        self.assertEqual(set(states), {'a', 'b'})
        self.assertNotEqual(states['a']['value'], os.getpid())


@not_on_windows
class TestChanges(unittest.TestCase):

    '''What the camera in the worker changes by itself reaches the proxy.'''

    def setUp(self):
        self.camera = QRemoteCamera(CHANGING)
        self.addCleanup(self.camera.close)
        self.heard = record(self.camera.propertiesChanged)

    def test_nothing_is_reported_until_something_is_watched(self):
        time.sleep(0.5)
        self.assertEqual(self.heard, [])

    def test_a_watched_property_that_changed_is_reported(self):
        self.camera.watch(['fps'])
        self.assertTrue(wait_for(lambda: self.heard))
        self.assertEqual(self.heard[0], ({'fps': 7.},))


@not_on_windows
class TestTheDescriptionFollows(unittest.TestCase):

    '''A setting that locks another one does so in the proxy too.'''

    def setUp(self):
        self.camera = QRemoteCamera(AUTOMATIC)
        self.addCleanup(self.camera.close)

    def gain(self):
        spec = self.camera.properties['gain']
        return spec.setter is not None, spec.maximum

    def test_a_lock_and_a_range_are_known_when_set_returns(self):
        self.assertEqual(self.gain(), (True, 10.))
        self.camera.auto = True
        self.assertEqual(self.gain(), (False, 5.))
        self.assertNotIn('gain', self.camera.settings)
        self.camera.auto = False
        self.assertEqual(self.gain(), (True, 10.))

    def test_one_that_the_camera_unlocked_itself_can_be_set(self):
        self.camera.auto = True
        self.camera.execute('finish')
        self.assertEqual(self.gain(), (False, 5.))
        self.camera.gain = 3.
        self.assertEqual(self.camera.gain, 3.)

    def test_one_that_is_locked_is_refused(self):
        self.camera.auto = True
        with self.assertLogs('QVideo.lib.qcamera', 'WARNING'):
            self.camera.gain = 3.
        self.assertEqual(self.camera.gain, 1.)

    def test_only_what_changed_is_sent(self):
        with patch.object(self.camera, 'registerProperty',
                          wraps=self.camera.registerProperty) as register:
            self.camera.auto = True
            self.camera.auto = True
        self.assertEqual([call.args[0] for call in register.call_args_list],
                         ['gain'])

    def test_a_property_that_was_not_asked_for_stays_out(self):
        camera = QRemoteCamera(AUTOMATIC, only=['auto'])
        self.addCleanup(camera.close)
        camera.auto = True
        self.assertEqual(list(camera.properties), ['auto'])


@not_on_windows
@unittest.skipUnless(importlib.util.find_spec('viva_genicam'),
                     'viva-genicam is not installed')
class TestTheVivaTree(unittest.TestCase):

    '''The panel of a GenICam camera works on one in another process.'''

    def test_a_feature_that_becomes_available_has_a_control(self):
        from QVideo.cameras.Viva import QVivaTree
        camera = QRemoteCamera(SWITCHED)
        self.addCleanup(camera.close)
        tree = QVivaTree(camera=camera)
        self.addCleanup(tree.stop)
        gamma = tree._parameters['Gamma']
        self.assertFalse(gamma.opts['enabled'])
        tree._parameters['GammaEnable'].setValue(True)
        self.assertTrue(wait_for(lambda: gamma.opts['enabled']))
        gamma.setValue(0.5)
        self.assertTrue(tree.flush())
        self.assertEqual(camera.get('Gamma'), 0.5)


@not_on_windows
class TestTheCameraChangesTheShape(unittest.TestCase):

    '''A shape that the camera changes by itself reaches the proxy.'''

    def test_a_change_that_nobody_asked_for_is_announced(self):
        camera = QRemoteCamera(SHRINKING)
        self.addCleanup(camera.close)
        announced = record(camera.shapeChanged)
        self.assertTrue(wait_for(lambda: announced))
        self.assertEqual((announced[0][0].width(), announced[0][0].height()),
                         (320, 240))

    def test_it_is_announced_once(self):
        camera = QRemoteCamera(SHRINKING)
        self.addCleanup(camera.close)
        announced = record(camera.shapeChanged)
        self.assertTrue(wait_for(lambda: announced))
        time.sleep(0.5)
        app.processEvents()
        self.assertEqual(len(announced), 1)

    def test_a_shape_that_the_proxy_has_is_not_announced_again(self):
        camera = QRemoteCamera('noise')
        self.addCleanup(camera.close)
        announced = record(camera.shapeChanged)
        camera._changed((640, 480))
        self.assertEqual(announced, [])


@not_on_windows
class TestTheWorkerRing(unittest.TestCase):

    def worker(self):
        from QVideo.lib.remote.worker import Worker
        return Worker(unittest.mock.Mock(), unittest.mock.Mock(),
                      unittest.mock.Mock())

    def test_the_ring_is_unknown_before_the_first_frame(self):
        with self.assertRaises(RuntimeError):
            self.worker().ringInfo()

    def test_a_new_ring_is_the_one_that_is_announced(self):
        worker = self.worker()
        ring = worker.allocate(1000)
        self.addCleanup(ring.unlink)
        self.addCleanup(ring.close)
        self.assertIs(ring, worker.ring)
        self.assertEqual(worker.ringInfo()[0], ring.name)


@not_on_windows
class TestTheWorkerSpeaks(unittest.TestCase):

    def test_the_listener_sorts_answers_from_events(self):
        camera = QRemoteCamera('noise')
        self.addCleanup(camera.close)
        ours, theirs = socket.socketpair()
        replies, handled = queue.Queue(), []
        listener = threading.Thread(
            target=camera._listen,
            args=(Connection(ours.detach()), replies))
        sender = Connection(theirs.detach())
        with unittest.mock.patch.object(
                camera, '_handle', lambda *event: handled.append(event)), \
                unittest.mock.patch.object(camera, '_gone'):
            listener.start()
            sender.send((EVENT, 'a', 1))
            sender.send((REPLY, True, 7))
            sender.send((EVENT, 'b', 2))
            sender.close()
            listener.join(5.)
        camera._ended = False               # it is the listener of a test
        self.assertEqual(handled, [('a', 1), ('b', 2)])
        self.assertEqual(replies.get_nowait(), [True, 7])
        self.assertIsNone(replies.get_nowait())     # the worker has gone

    def test_a_failed_read_reaches_the_log(self):
        camera = QRemoteCamera(FAILING)
        self.addCleanup(camera.close)
        with self.assertLogs(LOGGER, 'ERROR') as logs:
            self.assertTrue(wait_for(lambda: logs.records))
        self.assertIn('no sensor', logs.output[0])

    def test_a_frame_that_cannot_be_published_reaches_the_log(self):
        camera = QRemoteCamera(FLOATING)
        self.addCleanup(camera.close)
        with self.assertLogs(LOGGER, 'ERROR') as logs:
            self.assertTrue(wait_for(lambda: logs.records))
        self.assertIn('float64', logs.output[0])

    def test_a_camera_that_fails_over_and_over_is_reported_once_a_second(
            self):
        camera = QRemoteCamera(FAILING)
        self.addCleanup(camera.close)
        with self.assertLogs(LOGGER, 'ERROR') as logs:
            time.sleep(2.2)
        self.assertGreaterEqual(len(logs.records), 1)
        self.assertLessEqual(len(logs.records), 4)

    def test_answers_arrive_while_events_do(self):
        camera = QRemoteCamera(FAILING)
        self.addCleanup(camera.close)
        end = time.perf_counter() + 1.5
        while time.perf_counter() < end:
            self.assertEqual(camera.get('fps'), 30.)

    def test_a_worker_that_ends_is_noticed_without_a_read(self):
        camera = QRemoteCamera('noise')
        self.addCleanup(camera.close)
        with self.assertLogs(LOGGER, 'ERROR') as logs:
            camera._process.kill()
            self.assertTrue(wait_for(lambda: camera._lostReason))
        self.assertIn('ended', logs.output[0])

    def test_a_camera_that_the_worker_loses_is_lost_here(self):
        camera = QRemoteCamera(LOSING)
        self.addCleanup(camera.close)
        lost = record(camera.lost)
        for _ in range(100):
            camera.saferead()
            if lost:
                break
        self.assertEqual([reason for (reason,) in lost],
                         ['the cable is out'])
        self.assertFalse(camera.isOpen())
        self.assertEqual(camera.saferead(), (False, None))
        self.assertEqual(len(lost), 1)

    def test_a_worker_that_ends_makes_the_camera_lost_at_the_next_read(self):
        camera = QRemoteCamera('noise')
        self.addCleanup(camera.close)
        lost = record(camera.lost)
        camera._process.kill()
        self.assertTrue(wait_for(lambda: camera._lostReason))
        camera.saferead()
        self.assertEqual(len(lost), 1)
        self.assertIn('ended', lost[0][0])
        self.assertFalse(camera.isOpen())

    def test_closing_is_not_a_loss(self):
        camera = QRemoteCamera('noise')
        with self.assertNoLogs(LOGGER, 'ERROR'):
            camera.close()
        self.assertIsNone(camera._lostReason)

    def test_a_camera_that_does_not_open_leaves_nothing_behind(self):
        # Compare the threads, not their number: a thread of an earlier test
        # may end meanwhile.
        before = set(threading.enumerate())
        with self.assertNoLogs(LOGGER, 'ERROR'):
            with self.assertRaises(CameraError):
                QRemoteCamera('nothing')
        self.assertEqual(set(threading.enumerate()) - before, set())


@not_on_windows
class TestTheWorkerLeavesWithTheParent(unittest.TestCase):

    def test_worker_exits_when_the_parent_is_killed(self):
        script = ('import time\n'
                  'from QVideo.lib.remote import QRemoteCamera\n'
                  'c = QRemoteCamera("noise")\n'
                  'print(c._process.pid, flush=True)\n'
                  'time.sleep(60)\n')
        parent = subprocess.Popen([sys.executable, '-c', script],
                                  stdout=subprocess.PIPE, text=True)
        pid = int(parent.stdout.readline())
        self.assertTrue(alive(pid))
        parent.send_signal(signal.SIGKILL)
        parent.wait()
        self.assertTrue(wait_for(lambda: not alive(pid)))


if __name__ == '__main__':
    unittest.main()
