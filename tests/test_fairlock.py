'''Unit tests for the lock of a camera.'''
import threading
import time
import unittest

from QVideo.lib._fairlock import FairRLock


class TestFairRLock(unittest.TestCase):

    def test_the_owner_can_take_it_again(self):
        lock = FairRLock()
        with lock:
            with lock:
                self.assertTrue(lock._is_owned())
            self.assertTrue(lock._is_owned())
        self.assertFalse(lock._is_owned())

    def test_it_is_released_after_an_exception(self):
        lock = FairRLock()
        with self.assertRaises(ValueError), lock:
            raise ValueError
        self.assertFalse(lock._is_owned())

    def test_the_owner_can_take_it_again_while_another_waits(self):
        lock, done = FairRLock(), threading.Event()

        def wait():
            with lock:
                done.set()
        with lock:
            threading.Thread(target=wait, daemon=True).start()
            time.sleep(0.05)            # it has the turn now
            with lock:
                self.assertFalse(done.is_set())
        self.assertTrue(done.wait(5))

    def test_a_thread_that_takes_it_again_at_once_lets_others_in(self):
        '''As the thread that reads a camera whose frames are late.'''
        lock, stop, holds = FairRLock(), threading.Event(), []

        def capture():
            while not stop.is_set():
                with lock:
                    holds.append(None)
                    time.sleep(0.02)
        thread = threading.Thread(target=capture, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(stop.set)
        for _ in range(10):
            time.sleep(0.005)           # the other one has the lock
            before = len(holds)
            with lock:
                self.assertLessEqual(len(holds) - before, 2)


if __name__ == '__main__':
    unittest.main()
