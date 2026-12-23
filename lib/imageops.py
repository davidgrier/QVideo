'''Image operations shared by filters and widgets.

Plain OpenCV and NumPy: no Qt.  Writing an image to a file, which needs
``QImage``, is in :mod:`QVideo.lib.imagefile`; the old names
``save_image`` and ``ImageFormat`` still work here, with a
``DeprecationWarning``, until the next major release.
'''
from typing import cast

import cv2
import numpy as np
from numpy.typing import NDArray
from QVideo.lib.videotypes import Image


__all__ = ['grayscale', 'to8bit', 'stretch16', 'saturated', 'saturation',
           'AutoLevels']

#: The white of a camera that fills ``uint16`` with 10 bits, the fewest of a
#: deep camera.  With 12 bits it is 65520, and a Blackfly S stops at 65532.
_WHITE16 = 0xffc0


def grayscale(image: Image) -> Image:
    '''Return the luminance of an RGB frame as a ``uint8`` image.

    Frames are RGB ordered.  The luminance is the standard
    ``0.299 R + 0.587 G + 0.114 B``, so a monochrome image replicated into
    three channels comes back unchanged.  A frame that is already gray is
    returned as is.

    Parameters
    ----------
    image : Image
        Gray frame of shape ``(H, W)`` or color frame of shape
        ``(H, W, 3)`` or ``(H, W, 4)``.

    Returns
    -------
    Image
        Gray frame of shape ``(H, W)``.
    '''
    return cast(Image, cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)) \
        if image.ndim == 3 else image


def to8bit(image: Image, levels: tuple[float, float] | None = None) -> Image:
    '''Return a ``uint16`` frame as ``uint8``, black to white.

    Parameters
    ----------
    image : Image
        Frame of type ``uint16``, gray or color.
    levels : tuple[float, float], optional
        The pixel values that become 0 and 255; values outside them
        saturate.  The default is the whole range of the type, 0 to 65535.

    Returns
    -------
    Image
        Frame of type ``uint8`` and the shape of *image*.
    '''
    black, white = levels or (0, 65535)
    if black:
        # saturates at zero
        image = cv2.subtract(image, black)  # pyright: ignore[reportCallIssue, reportArgumentType]
    return cast(Image, cv2.convertScaleAbs(
        image, alpha=255. / (white - black)))


def stretch16(image: Image, levels: tuple[float, float] | None = None
              ) -> Image:
    '''Return a ``uint16`` frame with *levels* stretched to the full range.

    A 12 bit camera sends counts from 0 to 4095, which a viewer of 16 bit
    images shows as nearly black.  The pixel value that is white becomes
    65535 and the one that is black becomes 0.

    Parameters
    ----------
    image : Image
        Frame of type ``uint16``, gray or color.
    levels : tuple[float, float], optional
        The pixel values that become 0 and 65535; values outside them
        saturate.  The default is the whole range of the type, which
        leaves the frame as it is.

    Returns
    -------
    Image
        Frame of type ``uint16`` and the shape of *image*.
    '''
    black, white = levels or (0, 65535)
    if (black, white) == (0, 65535):
        return image
    scaled = (image.astype(np.float32) - black) * (65535. / (white - black))
    return cast(Image, np.rint(np.clip(scaled, 0, 65535)).astype(np.uint16))


def saturated(image: Image, levels: tuple[float, float] | None = None
              ) -> NDArray[np.bool_]:
    '''Return which pixels of a frame are saturated.

    A saturated pixel is as bright as the camera can say, so its true
    brightness is not known.  A color pixel is saturated if any of its
    channels is.

    Parameters
    ----------
    image : Image
        Frame of type ``uint8`` or ``uint16``, gray or color.
    levels : tuple[float, float], optional
        The pixel values that are black and white
        (:attr:`FrameInfo.levels <QVideo.lib.videotypes.FrameInfo>`).  By
        default white is the top of the range of the type: 255, or 65472
        and above, because many cameras fill 16 bits with fewer and never
        reach 65535.

    Returns
    -------
    numpy.ndarray
        Array of ``bool`` and shape ``(H, W)``.
    '''
    if levels is not None:
        white = levels[1]
    else:
        white = _WHITE16 if image.dtype == np.uint16 else 255
    channels = [image] if image.ndim == 2 else cv2.split(image)[:3]
    mask = cv2.compare(channels[0], white, cv2.CMP_GE)  # pyright: ignore[reportCallIssue, reportArgumentType]
    for channel in channels[1:]:
        mask |= cv2.compare(channel, white, cv2.CMP_GE)  # pyright: ignore[reportCallIssue, reportArgumentType]
    return mask.astype(bool)


def saturation(image: Image, levels: tuple[float, float] | None = None
               ) -> float:
    '''Return the fraction of the pixels of a frame that are saturated.

    Parameters
    ----------
    image, levels :
        As for :func:`saturated`.

    Returns
    -------
    float
        From 0 (none) to 1 (all of them).
    '''
    return float(np.mean(saturated(image, levels)))


class AutoLevels:
    '''Black and white levels from the percentiles of the frames shown.

    The percentiles come from a subsample of every few frames, and the
    levels move a third of the way to each new estimate, so that a picture
    does not flicker.  The screen and the notebook display use the same
    rule.

    Parameters
    ----------
    percentiles : tuple[float, float]
        The percentiles that are black and white: ``0 <= low < high <= 100``.
    every : int
        Frames between estimates.
    sample : int
        About how many pixels of a frame make an estimate.

    Raises
    ------
    ValueError
        If the percentiles are not ``0 <= low < high <= 100``.
    '''

    def __init__(self, percentiles: tuple[float, float] = (1., 99.),
                 every: int = 5, sample: int = 20000) -> None:
        low, high = percentiles
        if not 0 <= low < high <= 100:
            raise ValueError(
                'the percentiles must satisfy 0 <= low < high <= 100: '
                f'{percentiles}')
        self.percentiles = (float(low), float(high))
        self.every = every
        self.sample = sample
        self._levels: tuple[float, float] | None = None
        self._count = 0

    def reset(self) -> None:
        '''Forget the levels, so that the next frame sets them.'''
        self._levels = None
        self._count = 0

    def __call__(self, image: Image) -> tuple[float, float]:
        '''Return the levels for *image*, smoothed over the frames.'''
        self._count += 1
        if self._levels is None or self._count % self.every == 0:
            step = max(1, int(np.sqrt(image.shape[0] * image.shape[1]
                                      / self.sample)))
            low, high = np.percentile(image[::step, ::step],
                                      self.percentiles)
            if high <= low:
                high = low + 1
            if self._levels is None:
                self._levels = (float(low), float(high))
            else:
                old = self._levels
                self._levels = (old[0] + (low - old[0]) / 3,
                                old[1] + (high - old[1]) / 3)
        return self._levels


def __getattr__(name: str):
    if name in ('save_image', 'ImageFormat'):
        import warnings
        from QVideo.lib import imagefile
        warnings.warn(f'QVideo.lib.imageops.{name} is deprecated and will be '
                      f'removed in the next major release; use '
                      f'QVideo.lib.imagefile.{name} instead',
                      DeprecationWarning, stacklevel=2)
        return getattr(imagefile, name)
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
