'''The base class of the filters that correct frames with a reference.

No Qt object: a :class:`ReferenceFilter` runs in a script or a worker
process.  Its widget is
:class:`~QVideo.lib.qreferencefilter.QReferenceFilter`.
'''
from __future__ import annotations

from collections.abc import Callable

import numpy as np
from QVideo.lib.videofilter import VideoFilter
from QVideo.lib.videotypes import Image


__all__ = ['ReferenceFilter', 'Notifier']


class Notifier:

    '''A signal without Qt: functions that are called when something happens.

    ``connect`` adds a function, ``disconnect`` removes it and ``emit``
    calls each one, in the thread that emits.  A function that must run in
    another thread (a widget) cannot be connected: it asks the object that
    owns the notifier instead, as :class:`QReferenceFilter` does.
    '''

    def __init__(self) -> None:
        self._functions: list[Callable[..., object]] = []

    def connect(self, function: Callable[..., object]) -> None:
        '''Call *function* at every emission.'''
        self._functions.append(function)

    def disconnect(self, function: Callable[..., object]) -> None:
        '''Stop calling *function*.'''
        self._functions.remove(function)

    def emit(self, *args: object) -> None:
        '''Call each connected function with *args*.'''
        for function in tuple(self._functions):
            function(*args)


class ReferenceFilter(VideoFilter):

    '''A filter that corrects every frame with a reference that it captured.

    Dark-frame subtraction and flat-field division are two examples: the
    user covers the lens, or lights the sensor evenly, the filter averages
    :attr:`nFrames` frames into a reference, and every later frame is
    corrected with it.  This class does the capturing.  A subclass says
    what the reference is and how it corrects a frame, by implementing two
    methods:

    :meth:`_makeReference`
        Turn the average of the captured frames into the reference, or
        return ``None`` if the average cannot serve as one.
    :meth:`_correct`
        Return a frame that is corrected with the reference.

    Call :meth:`capture` to start averaging and :meth:`reset` to forget
    the reference.  Frames pass through unchanged until a capture
    completes, and when their shape or type differs from the reference's.
    A reference is a ``deep`` filter's if the subclass sets
    :attr:`~QVideo.lib.qvideofilter.VideoFilter.deep`; then
    :attr:`_referenceType` is the type of the frames that made it.

    Parameters
    ----------
    nFrames : int
        Number of frames to average during capture.  Default: ``16``.

    Attributes
    ----------
    captured : Notifier
        Calls the functions that are connected to it when a capture
        completes, in the thread that supplied the last frame (the thread
        of the filter pipeline), not in the interface thread.

    Examples
    --------
    A bias frame, subtracted from every frame::

        class BiasFilter(ReferenceFilter):

            def _makeReference(self, mean):
                return mean

            def _correct(self, frame, reference):
                return np.clip(frame - reference, 0, 255).astype(np.uint8)
    '''

    def __init__(self, nFrames: int = 16) -> None:
        super().__init__()
        self.captured = Notifier()
        self._reference: np.ndarray | None = None
        self._referenceType: np.dtype | None = None
        self._accumulator: np.ndarray | None = None
        self._captureCount: int = 0
        self.nFrames = nFrames

    @property
    def nFrames(self) -> int:
        '''Number of frames averaged during capture (≥ 1).'''
        return self._nFrames

    @nFrames.setter
    def nFrames(self, value: int) -> None:
        self._nFrames = max(1, int(value))

    @property
    def isCapturing(self) -> bool:
        '''``True`` while a capture is in progress.'''
        return self._captureCount > 0

    @property
    def reference(self) -> np.ndarray | None:
        '''The stored reference, or ``None`` before the first capture.'''
        return self._reference

    def capture(self) -> None:
        '''Start averaging the next :attr:`nFrames` frames into a reference.

        The stored reference stays in force until the capture completes,
        and :attr:`captured` is emitted then.
        '''
        self._accumulator = None
        self._captureCount = self._nFrames

    def reset(self) -> None:
        '''Forget the reference and any capture in progress.

        Frames pass through unchanged until a new capture completes.
        '''
        self._reference = None
        self._accumulator = None
        self._captureCount = 0

    def add(self, data: Image) -> None:
        '''Take in a new frame, and average it into the reference if a
        capture is in progress.

        Parameters
        ----------
        data : Image
            Input frame.
        '''
        if self._captureCount > 0:
            if self._accumulator is None:
                self._accumulator = data.astype(np.float32)
            else:
                self._accumulator += data.astype(np.float32)
            self._captureCount -= 1
            if self._captureCount == 0:
                mean = self._accumulator / self._nFrames
                self._accumulator = None
                self._referenceType = data.dtype
                self._reference = self._makeReference(mean)
                self.captured.emit()
        self.data = data

    def get(self) -> Image | None:
        '''Return the corrected frame.

        Returns ``None`` before the first :meth:`add`, and the raw frame if
        there is no reference or if the frame does not have its shape and
        type.
        '''
        if self.data is None:
            return None
        if (self._reference is None
                or self.data.shape != self._reference.shape
                or self.data.dtype != self._referenceType):
            return self.data
        return self._correct(self.data, self._reference)

    def _makeReference(self, mean: np.ndarray) -> np.ndarray | None:
        '''Return the reference for the average *mean* of the frames, or
        ``None`` if there is none.  Subclasses implement this.'''
        raise NotImplementedError

    def _correct(self, frame: Image, reference: np.ndarray) -> Image:
        '''Return *frame* corrected with *reference*.  Subclasses
        implement this.'''
        raise NotImplementedError
