'''PyAV video file writer: lossless FFV1 and H.264 through FFmpeg.'''
from fractions import Fraction
from pathlib import Path
import numpy as np
from QVideo.lib import QVideoWriter
from QVideo.lib.videotypes import Image, FrameInfo
from QVideo.lib.imageops import to8bit
import logging
from typing import ClassVar


__all__ = ['QPyAVWriter']


logger = logging.getLogger(__name__)

#: The pixel format that PyAV is given, by number of dimensions and dtype.
_FORMATS = {(2, np.uint8): 'gray',
            (2, np.uint16): 'gray16le',
            (3, np.uint8): 'rgb24',
            (3, np.uint16): 'rgb48le'}


class QPyAVWriter(QVideoWriter):

    '''Video file writer that uses PyAV, the Python binding of FFmpeg.

    ``.avi`` and ``.mkv`` files are compressed without loss by FFV1, which
    returns every pixel of 8-bit and 16-bit gray and color frames
    as it was written, and is several times faster than the same codec in
    OpenCV.  FFV1 is slow on 16-bit gray frames, so an ``.avi`` file of
    them is compressed by FFVHuff instead, also without loss and about 3.5
    times faster; a 16-bit ``.mkv`` file stays on FFV1, and so does 16-bit
    color in either (FFVHuff cannot hold it).  ``.mp4`` files are
    compressed by H.264, with a small loss, and hold 8 bits: 16-bit frames
    are scaled between their levels first.
    The file is opened lazily on the first frame so that frame dimensions
    and color mode can be determined automatically.

    The ``av`` package is optional: it is imported when the first file is
    opened.

    Parameters
    ----------
    filename : str
        Path to the output video file.
    *args :
        Forwarded to :class:`~QVideo.lib.qvideowriter`.
    **kwargs :
        Forwarded to :class:`~QVideo.lib.qvideowriter`.

    Attributes
    ----------
    CODEC_MAP : dict[str, tuple[str, dict[str, str]]]
        Maps file extensions to the name of the FFmpeg encoder and its
        options.
    '''

    CODEC_MAP: ClassVar[dict[str, tuple[str, dict[str, str]]]] = {
        '.avi': ('ffv1', {}),
        '.mkv': ('ffv1', {}),
        '.mp4': ('libx264', {'crf': '18', 'preset': 'veryfast'}),
    }

    #: Encoders for 16-bit gray frames, where they differ.  FFV1 is slow on
    #: 16-bit pixels (about 55 frames of 1280 x 1024 a second, against 460
    #: of 8-bit pixels); FFVHuff is lossless too, about 3.5 times faster
    #: and 40% larger.  Matroska has no FFVHuff, so ``.mkv`` stays on FFV1.
    CODEC_MAP_GRAY16: ClassVar[dict[str, tuple[str, dict[str, str]]]] = {
        '.avi': ('ffvhuff', {}),
    }

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        # Import here, in the thread that makes the writer, not on the
        # first frame: the import takes a second or more when the files
        # are not cached, and the camera does not wait for it.
        import av
        self._av = av
        self._container = None
        self._stream = None
        self._format = None
        self._to8bit = False
        self._index = 0

    def remedy(self) -> str:
        '''Suggest what to try when the encoder cannot keep up.'''
        if (self._format in ('gray16le', 'rgb48le')
                and str(self.filename).endswith('.mkv')):
            return ('record 16-bit video to an .avi or .h5 file, '
                    'which is faster, or lower the frame size or rate')
        return super().remedy()

    def open(self, frame: Image) -> bool:
        '''Open the video file using the encoder of its extension.

        Called automatically by
        :meth:`~QVideo.lib.qvideowriter.QVideoWriter.write`
        on the first frame.

        Parameters
        ----------
        frame : Image
            The first video frame, used to determine dimensions and
            pixel format.

        Returns
        -------
        bool
            ``True`` if the file was opened; ``False`` if the frames or
            the extension are not supported or the encoder cannot start.
        '''
        av = self._av
        suffix = Path(self.filename).suffix
        self._format = _FORMATS.get((frame.ndim, frame.dtype.type))
        if self._format is None or suffix not in self.CODEC_MAP:
            logger.warning(f'Cannot write {frame.dtype} frames of shape '
                           f'{frame.shape} to {self.filename!r}')
            return False
        codec, options = self.CODEC_MAP[suffix]
        if self._format == 'gray16le':
            codec, options = self.CODEC_MAP_GRAY16.get(suffix,
                                                       (codec, options))
        self._to8bit = (self._format in ('gray16le', 'rgb48le')
                        and codec == 'libx264')
        if self._to8bit:
            logger.info(f'{suffix} files hold 8 bits: the frames of '
                        f'{self.filename!r} are scaled between their levels')
            self._format = 'gray' if self._format == 'gray16le' else 'rgb24'
        try:
            container = av.open(self.filename, 'w')
            stream = container.add_stream(
                codec, rate=Fraction(self.fps).limit_denominator(1001))
            stream.height, stream.width = frame.shape[:2]
            stream.pix_fmt = self._pixelFormat(codec)
            stream.options = options
            stream.codec_context.open()
            container.start_encoding()  # create the file now, not later
        except (av.error.FFmpegError, OSError, ValueError) as ex:
            logger.warning(f'Could not open {self.filename!r}: {ex}')
            return False
        self._container, self._stream = container, stream
        self._index = 0
        return True

    def _pixelFormat(self, codec: str) -> str:
        '''Return the pixel format in which *codec* stores the frames.'''
        if codec == 'libx264':
            return 'yuv420p'
        return 'bgr0' if self._format == 'rgb24' else self._format

    def isOpen(self) -> bool:
        '''Return ``True`` if the video file is currently open.'''
        return self._container is not None

    def _write(self, frame: Image, info: FrameInfo | None = None) -> None:
        '''Write *frame* to the video file.

        The capture metadata *info* is not stored: the frames are
        written at a constant frame rate.
        '''
        if self._to8bit:
            frame = to8bit(frame, info.levels if info else None)
        picture = self._av.VideoFrame.from_ndarray(
            np.ascontiguousarray(frame), format=self._format)
        picture.pts = self._index
        self._index += 1
        for packet in self._stream.encode(picture):
            self._container.mux(packet)

    def close(self) -> None:
        '''Write out the frames still in the encoder and close the file.'''
        if self.isOpen():
            for packet in self._stream.encode():
                self._container.mux(packet)
            self._container.close()
        self._container = None
        self._stream = None
