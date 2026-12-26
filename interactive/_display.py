'''How an image becomes what a display shows, in a cell or in a window.

A student's own function may return anything that NumPy makes: a mask of
``bool``, the ``float`` of a gradient or an average.  The notebook and the
window convert it in the same way, so that an idea that works in one works in
the other.
'''
from typing import cast

import cv2
import numpy as np

from QVideo.lib.imageops import AutoLevels, to8bit
from QVideo.lib.videofilter import VideoFilter
from QVideo.lib.videotypes import Image


__all__ = ['Displayable', 'displayable', 'eightBits']


def displayable(image: Image) -> Image:
    '''Return *image* as a type that a display accepts.

    ``uint8`` and ``uint16`` images are returned as they are.  In a mask
    (``bool``), ``True`` is white.  Any other type is rounded to ``uint8``,
    and values outside 0 to 255 saturate.

    Raises
    ------
    TypeError
        If *image* is not an array.
    ValueError
        If its shape is not that of a gray or an RGB image.
    '''
    if not isinstance(image, np.ndarray):
        raise TypeError('an image is a NumPy array, not '
                        f'{type(image).__name__}')
    if image.ndim != 2 and not (image.ndim == 3 and image.shape[2] == 3):
        raise ValueError('an image has the shape (height, width) or '
                         f'(height, width, 3), not {image.shape}')
    if image.dtype in (np.uint8, np.uint16):
        return image
    if image.dtype == bool:
        return image.astype(np.uint8) * 255
    finite = np.nan_to_num(image.astype(float), posinf=255., neginf=0.)
    return cast(Image, np.rint(np.clip(finite, 0., 255.)).astype(np.uint8))


def eightBits(frame: Image, contrast: 'str | tuple[float, float]',
              levels: 'tuple[float, float] | None',
              auto: AutoLevels) -> Image:
    '''Return *frame* as the 8 bits that a display shows.

    A ``uint16`` frame is scaled between the levels that *contrast* names:
    ``'camera'`` (*levels*, the range of the camera), ``'auto'`` (the
    percentiles that *auto* finds), ``'full'`` (0 to 65535), or a tuple of
    black and white.  Any other frame is made :func:`displayable`.

    Raises
    ------
    ValueError
        If *contrast* is not one of these.
    '''
    frame = displayable(frame)
    if frame.dtype != np.uint16:
        return frame
    if isinstance(contrast, tuple):
        black_white = contrast
    elif contrast == 'auto':
        black_white = auto(frame)
    elif contrast == 'full':
        black_white = (0, 65535)
    elif contrast == 'camera':
        black_white = levels
    else:
        raise ValueError(
            f"contrast must be 'camera', 'auto', 'full' or (black, white), "
            f"not {contrast!r}")
    return to8bit(frame, black_white)


class Displayable(VideoFilter):

    '''The last step before the window: make a frame :func:`displayable`.

    It is ``deep``, so that a frame of more than 8 bits keeps its counts and
    the screen scales them by the levels of the camera.  An array that has
    not the shape of an image is shown as the text of the error.
    '''

    deep = True

    def process(self, data: Image) -> Image:
        try:
            return displayable(data)
        except ValueError as error:
            picture = np.zeros((120, 640), np.uint8)
            cv2.putText(picture, 'The result cannot be shown:',
                        (10, 45), cv2.FONT_HERSHEY_SIMPLEX, 0.5, 255)
            cv2.putText(picture, str(error), (10, 80),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.4, 255)
            return picture
