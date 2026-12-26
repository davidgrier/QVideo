'''Cameras that fail the way a good camera does not, for the tests of
:class:`QVideo.lib.remote`.

A worker opens them by name: ``'QVideo.tests.remotecameras:FailingCamera'``.
This module creates no ``QApplication``, because the worker has none.
'''
import os

import numpy as np

from QVideo.cameras.Noise import QNoiseCamera
from QVideo.lib.errors import DriverError

__all__ = ('DeepCamera FailingCamera FloatCamera StatesCamera '
           'ShrinkingCamera RefusingCamera ChangingCamera LosingCamera '
           'AutomaticCamera').split()


class RefusingCamera(QNoiseCamera):

    '''A camera that cannot open, and says why, as one without a producer.'''

    def _initialize(self):
        raise DriverError('no producer here')


class DeepCamera(QNoiseCamera):

    '''A camera of 12 bit counts in 16 bit words.'''

    levels = (0, 4095)

    def read(self):
        return True, np.full((480, 640), 4095, np.uint16)


class FailingCamera(QNoiseCamera):

    '''A camera whose every read fails.'''

    def read(self):
        raise RuntimeError('no sensor')


class FloatCamera(QNoiseCamera):

    '''A camera that returns frames that the ring cannot hold.'''

    def read(self):
        return True, np.zeros((480, 640))


class StatesCamera(QNoiseCamera):

    '''A camera that answers for nodes the way a GenICam camera does.'''

    def nodeState(self, names):
        return {name: dict(writable=True, kind='int', value=os.getpid())
                for name in names}


class ShrinkingCamera(QNoiseCamera):

    '''A camera that makes its frames smaller on its own, after a while,
    without anyone asking.'''

    FRAMES = 30

    def read(self):
        self._frames = getattr(self, '_frames', 0) + 1
        ok, frame = super().read()
        if ok and self._frames > self.FRAMES:
            frame = np.ascontiguousarray(frame[::2, ::2])
        return ok, frame


class LosingCamera(QNoiseCamera):

    '''A camera whose device goes after a few frames.'''

    FRAMES = 5

    def read(self):
        self._reads = getattr(self, '_reads', 0) + 1
        if self._reads > self.FRAMES:
            self._deviceLost('the cable is out')
            return False, None
        return super().read()


class ChangingCamera(StatesCamera):

    '''A camera that changes a watched property by itself, once.'''

    def _changes(self):
        if getattr(self, '_told', False):
            return None
        self._told = True
        return {'fps': 7.}


class AutomaticCamera(QNoiseCamera):

    '''A camera that locks its gain while an automatic mode is on.

    The mode also sets the range of the gain, and ``finish`` ends it as the
    camera does on its own: the lock is seen when the state is read.
    '''

    def _initialize(self):
        self._auto, self._gain = False, 1.
        self.registerProperty('auto', setter=self._setAuto, ptype=bool)
        self._describeGain()
        self.registerMethod('finish', self._finish)
        return super()._initialize()

    def _setAuto(self, value):
        self._auto = bool(value)
        self._describeGain()

    def _finish(self):
        self._auto = False

    def _setGain(self, value):
        self._gain = float(value)

    def _describeGain(self):
        self.registerProperty('gain',
                              setter=None if self._auto else self._setGain,
                              ptype=float, minimum=0.,
                              maximum=5. if self._auto else 10.)

    def state(self, names=None):
        self._describeGain()
        return super().state(names)
