'''A reentrant lock that threads take in turn.'''
import threading


__all__ = ['FairRLock']


class FairRLock:

    '''A reentrant lock that a waiting thread gets when it is released.

    The thread that reads a camera holds its lock while it waits for a frame,
    and takes it again at once.  Before Python 3.14, ``threading.RLock`` lets
    that thread win over and over, so that a request for a setting may wait
    for ever when frames are late, as from a camera that waits for a trigger.

    A thread that waits for the lock holds the turn, so the thread that
    releases the lock cannot take it again before the one that waits.

    Python 3.14 hands an ``RLock`` over by itself: replace this class with
    ``threading.RLock`` when QVideo requires that version.  The locks of Qt
    (``QMutex``, ``QRecursiveMutex``) do not take turns either.
    '''

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._turn = threading.Lock()

    def acquire(self) -> bool:
        '''Take the lock, after the threads that wait for it already.'''
        if self._is_owned():    # it must not wait for a turn: it has the lock
            return self._lock.acquire()
        with self._turn:
            return self._lock.acquire()

    def release(self) -> None:
        '''Give the lock back.'''
        self._lock.release()

    def _is_owned(self) -> bool:
        '''Return whether this thread has the lock, as an ``RLock`` does.'''
        return self._lock._is_owned()   # pyright: ignore[reportAttributeAccessIssue]

    def __enter__(self) -> bool:
        return self.acquire()

    def __exit__(self, *args: object) -> None:
        self.release()
