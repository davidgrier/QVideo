'''Unit tests for QOpenCVWriter.'''
import tempfile
import unittest
from pathlib import Path
import numpy as np
from unittest.mock import patch, MagicMock
from qtpy import QtWidgets
import cv2
from QVideo.dvr.QOpenCVWriter import QOpenCVWriter
from QVideo.dvr.QOpenCVReader import QOpenCVReader
from QVideo.lib import QVideoWriter
from QVideo.lib.videotypes import FrameInfo


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FRAME_COLOR = np.zeros((480, 640, 3), dtype=np.uint8)
_FRAME_GRAY = np.zeros((480, 640), dtype=np.uint8)


def make_mock_vw(opened=True):
    vw = MagicMock()
    vw.isOpened.return_value = opened
    return vw


def make_writer(filename='test.avi', **kwargs):
    return QOpenCVWriter(filename, fps=30, **kwargs)


class TestQOpenCVWriterClass(unittest.TestCase):

    def test_is_subclass_of_qvideowriter(self):
        self.assertTrue(issubclass(QOpenCVWriter, QVideoWriter))

    def test_codec_map_has_avi(self):
        self.assertIn('.avi', QOpenCVWriter.CODEC_MAP)

    def test_codec_map_has_mkv(self):
        self.assertIn('.mkv', QOpenCVWriter.CODEC_MAP)

    def test_codec_map_has_mp4(self):
        self.assertIn('.mp4', QOpenCVWriter.CODEC_MAP)

    def test_avi_prefers_ffv1(self):
        self.assertEqual(QOpenCVWriter.CODEC_MAP['.avi'][0], 'FFV1')

    def test_gray_frames_never_use_hfyu(self):
        '''HuffYUV changes the values of gray frames.'''
        for codecs in QOpenCVWriter.CODEC_MAP.values():
            self.assertNotIn('HFYU', codecs)

    def test_color_avi_prefers_hfyu_then_ffv1(self):
        self.assertEqual(QOpenCVWriter.COLOR_CODEC_MAP['.avi'],
                         ('HFYU', 'FFV1'))

    def test_mkv_prefers_ffv1(self):
        self.assertEqual(QOpenCVWriter.CODEC_MAP['.mkv'][0], 'FFV1')

    def test_color_mkv_prefers_hfyu_then_ffv1(self):
        self.assertEqual(QOpenCVWriter.COLOR_CODEC_MAP['.mkv'],
                         ('HFYU', 'FFV1'))

    def test_mp4_prefers_avc1(self):
        self.assertEqual(QOpenCVWriter.CODEC_MAP['.mp4'][0], 'avc1')

    def test_mp4_fallback_is_mp4v(self):
        self.assertIn('mp4v', QOpenCVWriter.CODEC_MAP['.mp4'])


class TestQOpenCVWriterInit(unittest.TestCase):

    def test_not_open_before_first_frame(self):
        writer = make_writer()
        self.assertFalse(writer.isOpen())

    def test_writer_is_none_initially(self):
        writer = make_writer()
        self.assertIsNone(writer._writer)

    def test_codecs_from_avi_extension(self):
        writer = make_writer('test.avi')
        self.assertEqual(writer._codecs, QOpenCVWriter.CODEC_MAP['.avi'])

    def test_codecs_from_mkv_extension(self):
        writer = make_writer('test.mkv')
        self.assertEqual(writer._codecs, QOpenCVWriter.CODEC_MAP['.mkv'])

    def test_codecs_from_mp4_extension(self):
        writer = make_writer('test.mp4')
        self.assertEqual(writer._codecs, QOpenCVWriter.CODEC_MAP['.mp4'])

    def test_unknown_extension_gives_empty_codecs(self):
        writer = make_writer('test.xyz')
        self.assertEqual(writer._codecs, ())

    def test_custom_codec_overrides_map(self):
        writer = make_writer(codec='XVID')
        self.assertEqual(writer._codecs, ('XVID',))
        self.assertEqual(writer._colorCodecs, ('XVID',))

    def test_color_codecs_from_color_map(self):
        writer = make_writer('test.mkv')
        self.assertEqual(writer._colorCodecs,
                         QOpenCVWriter.COLOR_CODEC_MAP['.mkv'])

    def test_color_codecs_default_to_the_general_ones(self):
        writer = make_writer('test.mp4')
        self.assertEqual(writer._colorCodecs, writer._codecs)


class TestQOpenCVWriterOpen(unittest.TestCase):

    def test_open_returns_true_when_codec_works(self):
        writer = make_writer()
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)):
            result = writer.open(_FRAME_COLOR)
        self.assertTrue(result)

    def test_open_returns_false_when_all_codecs_fail(self):
        writer = make_writer()
        with patch('cv2.VideoWriter', return_value=make_mock_vw(False)):
            with self.assertLogs('QVideo.dvr.QOpenCVWriter', level='WARNING'):
                result = writer.open(_FRAME_COLOR)
        self.assertFalse(result)


    def test_open_tries_ffv1_first_for_gray_avi(self):
        writer = make_writer('test.avi')
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)) as mock_cls:
            writer.open(_FRAME_GRAY)
        first_fourcc = mock_cls.call_args_list[0][0][1]
        self.assertEqual(first_fourcc, cv2.VideoWriter_fourcc(*'FFV1'))

    def test_open_tries_hfyu_first_for_color_avi(self):
        writer = make_writer('test.avi')
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)) as mock_cls:
            writer.open(_FRAME_COLOR)
        first_fourcc = mock_cls.call_args_list[0][0][1]
        self.assertEqual(first_fourcc, cv2.VideoWriter_fourcc(*'HFYU'))

    def test_open_falls_back_to_ffv1_for_color_avi(self):
        writer = make_writer('test.avi')
        with patch('cv2.VideoWriter', side_effect=[
                make_mock_vw(False), make_mock_vw(True)]) as mock_cls:
            result = writer.open(_FRAME_COLOR)
        self.assertTrue(result)
        second = mock_cls.call_args_list[1][0][1]
        self.assertEqual(second, cv2.VideoWriter_fourcc(*'FFV1'))

    def test_gray_avi_does_not_fall_back_to_hfyu(self):
        writer = make_writer('test.avi')
        with patch('cv2.VideoWriter', return_value=make_mock_vw(False)) as cls:
            with self.assertLogs('QVideo.dvr.QOpenCVWriter', 'WARNING'):
                result = writer.open(_FRAME_GRAY)
        self.assertFalse(result)
        self.assertEqual(cls.call_count, 1)

    def test_open_tries_avc1_first_for_mp4(self):
        writer = make_writer('test.mp4')
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)) as mock_cls:
            writer.open(_FRAME_COLOR)
        first_fourcc = mock_cls.call_args_list[0][0][1]
        self.assertEqual(first_fourcc, cv2.VideoWriter_fourcc(*'avc1'))

    def test_open_releases_failed_writer_before_trying_next(self):
        writer = make_writer()
        failed_vw = make_mock_vw(False)
        with patch('cv2.VideoWriter',
                   side_effect=[failed_vw, make_mock_vw(True)]):
            writer.open(_FRAME_COLOR)
        failed_vw.release.assert_called_once()

    def test_open_color_flag_for_color_frame(self):
        writer = make_writer()
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_COLOR)
        self.assertTrue(mock_cls.call_args[0][4])

    def test_open_color_flag_for_gray_frame(self):
        writer = make_writer()
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_GRAY)
        self.assertFalse(mock_cls.call_args[0][4])

    def test_open_passes_correct_dimensions(self):
        writer = make_writer()
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_COLOR)
        w, h = mock_cls.call_args[0][3]
        self.assertEqual(w, 640)
        self.assertEqual(h, 480)

    def test_isopen_true_after_successful_open(self):
        writer = make_writer()
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)):
            writer.open(_FRAME_COLOR)
        self.assertTrue(writer.isOpen())

    def test_custom_codec_used_directly(self):
        writer = make_writer(codec='XVID')
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_COLOR)
        self.assertEqual(mock_cls.call_count, 1)
        used_fourcc = mock_cls.call_args[0][1]
        self.assertEqual(used_fourcc, cv2.VideoWriter_fourcc(*'XVID'))


_FRAME_DEEP = np.zeros((480, 640), dtype=np.uint16)


class TestQOpenCVWriterDeep(unittest.TestCase):
    '''Gray uint16 frames use FFV1 and the depth parameter.'''

    def test_deep_frame_asks_for_16_bit_depth(self):
        writer = make_writer('test.mkv')
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            self.assertTrue(writer.open(_FRAME_DEEP))
        args = mock_cls.call_args[0]
        self.assertEqual(args[1], cv2.CAP_FFMPEG)
        self.assertEqual(args[2], cv2.VideoWriter_fourcc(*'FFV1'))
        self.assertEqual(args[5], [cv2.VIDEOWRITER_PROP_IS_COLOR, 0,
                                   cv2.VIDEOWRITER_PROP_DEPTH, cv2.CV_16U])

    def test_deep_frame_tries_only_ffv1(self):
        writer = make_writer('test.avi')
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(False)
            with self.assertLogs('QVideo.dvr.QOpenCVWriter', 'WARNING'):
                self.assertFalse(writer.open(_FRAME_DEEP))
        for call in mock_cls.call_args_list:
            self.assertEqual(call[0][2], cv2.VideoWriter_fourcc(*'FFV1'))

    def test_mp4_holds_8_bits_so_deep_frames_are_scaled(self):
        writer = make_writer('test.mp4')
        with patch('cv2.VideoWriter') as mock_cls:
            video = make_mock_vw(True)
            mock_cls.return_value = video
            with self.assertLogs('QVideo.dvr.QOpenCVWriter', 'INFO'):
                self.assertTrue(writer.open(_FRAME_DEEP))
            frame = np.full((480, 640), 4095, dtype=np.uint16)
            writer._write(frame, FrameInfo(0, 0., levels=(0., 4095.)))
        args = mock_cls.call_args[0]
        self.assertNotIn(cv2.CAP_FFMPEG, args)
        written = video.write.call_args[0][0]
        self.assertEqual(written.dtype, np.uint8)
        self.assertEqual(int(written[0, 0]), 255)

    def test_deep_color_is_refused_not_cut_to_8_bits(self):
        frame = np.zeros((480, 640, 3), dtype=np.uint16)
        for name in ('test.avi', 'test.mkv', 'test.mp4'):
            with self.subTest(name=name):
                writer = make_writer(name)
                with patch('cv2.VideoWriter') as mock_cls:
                    with self.assertLogs('QVideo.dvr.QOpenCVWriter',
                                         'WARNING') as logged:
                        self.assertFalse(writer.open(frame))
                self.assertFalse(mock_cls.called)
                self.assertIn('8-bit color only', logged.output[0])

    def test_explicit_codec_is_honored_for_deep_frames(self):
        writer = make_writer('test.avi', codec='FFV1')
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_DEEP)
        self.assertEqual(mock_cls.call_count, 1)

    def test_8_bit_frames_do_not_use_the_depth_parameter(self):
        writer = make_writer('test.mkv')
        with patch('cv2.VideoWriter') as mock_cls:
            mock_cls.return_value = make_mock_vw(True)
            writer.open(_FRAME_GRAY)
        self.assertEqual(len(mock_cls.call_args[0]), 5)


class TestQOpenCVWriterLossless(unittest.TestCase):
    '''Whatever codec is chosen, the frames must come back unchanged.'''

    def roundtrip(self, frames, suffix):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / f'test{suffix}')
            writer = QOpenCVWriter(path, fps=30)
            for frame in frames:
                writer.write(frame)
            opened = writer.isOpen()
            writer.close()
            if not opened:
                self.skipTest('no lossless codec in this OpenCV build')
            reader = QOpenCVReader(path)
            back = [reader.read()[1] for _ in frames]
            reader.close()  # Windows cannot delete a file that is open
            return back

    def frames(self, shape):
        rng = np.random.default_rng(0)
        return [rng.integers(0, 256, shape, dtype=np.uint8)
                for _ in range(4)]

    def test_color_frames_come_back_unchanged(self):
        for suffix in ('.avi', '.mkv'):
            frames = self.frames((48, 64, 3))
            for sent, back in zip(frames, self.roundtrip(frames, suffix)):
                np.testing.assert_array_equal(sent, back)

    def test_gray_frames_come_back_unchanged(self):
        for suffix in ('.avi', '.mkv'):
            frames = self.frames((48, 64))
            for sent, back in zip(frames, self.roundtrip(frames, suffix)):
                np.testing.assert_array_equal(sent, back[..., 0])

    def test_deep_frames_come_back_unchanged(self):
        rng = np.random.default_rng(1)
        frames = [rng.integers(0, 65536, (48, 64), dtype=np.uint16)
                  for _ in range(4)]
        for suffix in ('.avi', '.mkv'):
            back = self.roundtrip(frames, suffix)
            for sent, got in zip(frames, back):
                self.assertEqual(got.dtype, np.uint16)
                np.testing.assert_array_equal(sent, got)


class TestQOpenCVWriterInternalWrite(unittest.TestCase):

    def _open_writer(self, frame=None):
        writer = make_writer()
        mock_vw = make_mock_vw(True)
        if frame is None:
            frame = _FRAME_COLOR
        with patch('cv2.VideoWriter', return_value=mock_vw):
            writer.open(frame)
        return writer, mock_vw

    def test_write_color_frame_converts_rgb_to_bgr(self):
        writer, _ = self._open_writer()
        with patch('cv2.cvtColor', return_value=_FRAME_COLOR) as mock_cvt:
            writer._write(_FRAME_COLOR)
        mock_cvt.assert_called_once()
        _, code = mock_cvt.call_args[0]
        self.assertEqual(code, cv2.COLOR_RGB2BGR)

    def test_write_gray_frame_not_converted(self):
        writer, _ = self._open_writer(frame=_FRAME_GRAY)
        with patch('cv2.cvtColor') as mock_cvt:
            writer._write(_FRAME_GRAY)
        mock_cvt.assert_not_called()

class TestQOpenCVWriterClose(unittest.TestCase):

    def test_close_releases_video_writer(self):
        writer = make_writer()
        mock_vw = make_mock_vw(True)
        with patch('cv2.VideoWriter', return_value=mock_vw):
            writer.open(_FRAME_COLOR)
        writer.close()
        mock_vw.release.assert_called_once()

    def test_close_sets_writer_to_none(self):
        writer = make_writer()
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)):
            writer.open(_FRAME_COLOR)
        writer.close()
        self.assertIsNone(writer._writer)

    def test_isopen_false_after_close(self):
        writer = make_writer()
        with patch('cv2.VideoWriter', return_value=make_mock_vw(True)):
            writer.open(_FRAME_COLOR)
        writer.close()
        self.assertFalse(writer.isOpen())

    def test_close_when_not_open_is_safe(self):
        writer = make_writer()
        writer.close()
        self.assertIsNone(writer._writer)


if __name__ == '__main__':
    unittest.main()


class TestRemedy(unittest.TestCase):

    def test_without_pyav_installing_it_is_suggested(self):
        writer = QOpenCVWriter('x.avi')
        with patch('importlib.util.find_spec', return_value=None):
            self.assertIn('install QVideo[av]', writer.remedy())
        with patch('importlib.util.find_spec', return_value=object()):
            self.assertNotIn('QVideo[av]', writer.remedy())
