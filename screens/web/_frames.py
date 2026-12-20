'''What the web screen does with a frame: keep the newest, and encode it.

Plain Python, with no Qt and no ``aiohttp``, so that it runs (and is
tested) without a server.  :class:`Newest` is the one-slot mailbox between
the thread that captures and the thread that encodes; :class:`Encoder`
turns a frame into the message that goes to the browsers.
'''
from __future__ import annotations

import json
import struct
import threading

import cv2
import numpy as np

from QVideo.lib.imageops import AutoLevels, to8bit
from QVideo.lib.videotypes import FrameInfo, Image

__all__ = ['Newest', 'Encoder']

#: Frames between estimates of the levels that ``autoLevels`` follows.
_AUTO_EVERY = 4

#: The version of the message that :meth:`Encoder.pack` makes.
VERSION = 1


class Newest:

    '''A mailbox for the newest frame: a frame that is not taken before the
    next arrives is replaced, so a slow encoder skips frames and never lags.

    Thread safe.  :meth:`offer` is called in the thread that captures, and
    :meth:`take` in the thread that encodes.
    '''

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._latest: tuple[Image, FrameInfo | None] | None = None
        self._scheduled = False

    def offer(self, frame: Image, info: FrameInfo | None = None) -> bool:
        '''Keep *frame* as the newest.

        Returns
        -------
        bool
            ``True`` if nobody has been told that there is a frame waiting,
            so the caller must wake the encoder; ``False`` if a wake-up is
            already on its way.
        '''
        with self._lock:
            self._latest = (frame, info)
            scheduled, self._scheduled = self._scheduled, True
        return not scheduled

    def take(self) -> tuple[Image, FrameInfo | None] | None:
        '''Return the newest frame and its info, once, or ``None``.'''
        with self._lock:
            item, self._latest, self._scheduled = self._latest, None, False
        return item


class Encoder:

    '''Make the message for a frame: 8 bits, scaled, JPEG, with a header.

    A frame of more than 8 bits is shown between the levels that apply: the
    explicit :attr:`levels`, then :attr:`autoLevels`, then the levels that
    the frame brings.

    Parameters
    ----------
    maxWidth : int
        Wider frames are scaled down to this width [pixels].
    quality : int
        JPEG quality, 1 to 100.
    '''

    def __init__(self, maxWidth: int = 1024, quality: int = 70) -> None:
        self.maxWidth = maxWidth
        self.quality = quality
        self._levels: tuple[float, float] | None = None
        self._auto: AutoLevels | None = None
        self._count = 0

    @property
    def levels(self) -> tuple[float, float] | None:
        '''The pixel values that are shown as black and white, or ``None``.

        With ``None`` (the default) each frame brings its own levels, and a
        frame that has none fills the range of its type.
        '''
        return self._levels

    @levels.setter
    def levels(self, levels: tuple[float, float] | None) -> None:
        if levels is not None and not levels[1] > levels[0]:
            raise ValueError(
                f'the white level must be above the black level: {levels}')
        self._levels = levels

    @property
    def autoLevels(self) -> tuple[float, float] | None:
        '''The percentiles that are shown as black and white, or ``None``.

        The same rule as ``QVideoScreen.autoLevels``: the levels are
        estimated from the frames and smoothed.  Explicit :attr:`levels`
        win.
        '''
        return self._auto.percentiles if self._auto else None

    @autoLevels.setter
    def autoLevels(self, percentiles: tuple[float, float] | None) -> None:
        self._auto = (None if percentiles is None
                      else AutoLevels(percentiles, every=_AUTO_EVERY))

    def eightBits(self, frame: Image, info: FrameInfo | None) -> Image:
        '''Return the frame as 8 bits, between the levels that apply.'''
        levels = self._levels
        if levels is None and self._auto is not None:
            levels = self._auto(frame)
        if levels is None and info is not None:
            levels = info.levels
        if frame.dtype == np.uint8:
            if levels is None or tuple(levels) == (0, 255):
                return frame
        elif frame.dtype != np.uint16:
            raise TypeError(f'frames of {frame.dtype} cannot be shown')
        return to8bit(frame, levels)

    def pack(self, frame: Image, info: FrameInfo | None) -> bytes:
        '''Return the message for a frame: the length of the header (4
        bytes, big endian), the header (JSON) and the picture (JPEG).'''
        height, width = frame.shape[:2]
        image = self.eightBits(frame, info)
        if width > self.maxWidth:
            size = (self.maxWidth, round(height * self.maxWidth / width))
            image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
        if image.ndim == 3:
            image = cv2.cvtColor(image[..., :3], cv2.COLOR_RGB2BGR)
        ok, jpeg = cv2.imencode(
            '.jpg', image, [cv2.IMWRITE_JPEG_QUALITY, int(self.quality)])
        if not ok:
            raise ValueError('the frame could not be encoded')
        self._count += 1
        header = dict(
            version=VERSION,
            index=info.index if info else self._count,
            time=info.timestamp if info else None,
            width=width,
            height=height,
            levels=(list(info.levels) if info and info.levels else None),
            overlays=[])
        text = json.dumps(header).encode()
        return struct.pack('>I', len(text)) + text + jpeg.tobytes()
