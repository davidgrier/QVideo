'''The frame side of the web screen: the mailbox and the encoder.

Neither needs Qt, a server or ``aiohttp``.
'''

import json
import struct
import threading
import unittest

import cv2
import numpy as np

from QVideo.lib.videotypes import FrameInfo
from QVideo.screens.web._frames import VERSION, Encoder, Newest


def unpack(message: bytes) -> tuple[dict, np.ndarray]:
    '''Return the header and the decoded picture of a message.'''
    (length,) = struct.unpack('>I', message[:4])
    header = json.loads(message[4:4 + length])
    jpeg = np.frombuffer(message[4 + length:], np.uint8)
    return header, cv2.imdecode(jpeg, cv2.IMREAD_UNCHANGED)


def info(index: int = 0, levels=None) -> FrameInfo:
    return FrameInfo(index=index, timestamp=1.5, levels=levels)


class TestNewest(unittest.TestCase):

    def setUp(self) -> None:
        self.box = Newest()
        self.frame = np.zeros((4, 4), np.uint8)

    def test_it_starts_empty(self) -> None:
        self.assertIsNone(self.box.take())

    def test_the_first_offer_asks_for_a_wake_up_and_the_next_does_not(
            self) -> None:
        self.assertTrue(self.box.offer(self.frame))
        self.assertFalse(self.box.offer(self.frame))

    def test_a_frame_that_waits_is_replaced_by_the_newer_one(self) -> None:
        self.box.offer(self.frame, info(1))
        self.box.offer(self.frame, info(2))
        _, got = self.box.take()
        self.assertEqual(got.index, 2)

    def test_a_frame_is_taken_once(self) -> None:
        self.box.offer(self.frame)
        self.assertIsNotNone(self.box.take())
        self.assertIsNone(self.box.take())

    def test_taking_lets_the_next_offer_ask_again(self) -> None:
        self.box.offer(self.frame)
        self.box.take()
        self.assertTrue(self.box.offer(self.frame))

    def test_a_frame_without_info_is_kept_with_none(self) -> None:
        self.box.offer(self.frame)
        frame, got = self.box.take()
        self.assertIs(frame, self.frame)
        self.assertIsNone(got)

    def test_threads_never_lose_the_newest(self) -> None:
        last = []

        def produce() -> None:
            for n in range(500):
                self.box.offer(self.frame, info(n))
            last.append(499)

        threads = [threading.Thread(target=produce) for _ in range(4)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        _, got = self.box.take()
        self.assertEqual(got.index, 499)


class TestHeader(unittest.TestCase):

    def test_the_message_has_a_length_a_header_and_a_picture(self) -> None:
        frame = np.full((8, 16), 100, np.uint8)
        header, image = unpack(Encoder().pack(frame, info(7)))
        self.assertEqual(header['version'], VERSION)
        self.assertEqual((header['index'], header['time']), (7, 1.5))
        self.assertEqual((header['width'], header['height']), (16, 8))
        self.assertEqual(image.shape, (8, 16))
        self.assertEqual(header['overlays'], [])

    def test_without_info_the_frames_are_counted(self) -> None:
        encoder = Encoder()
        frame = np.zeros((4, 4), np.uint8)
        counts = [unpack(encoder.pack(frame, None))[0]['index']
                  for _ in range(3)]
        self.assertEqual(counts, [1, 2, 3])
        self.assertIsNone(unpack(encoder.pack(frame, None))[0]['time'])

    def test_the_levels_of_the_frame_go_in_the_header(self) -> None:
        frame = np.zeros((4, 4), np.uint16)
        header, _ = unpack(Encoder().pack(frame, info(levels=(0., 4095.))))
        self.assertEqual(header['levels'], [0., 4095.])
        header, _ = unpack(Encoder().pack(frame, info()))
        self.assertIsNone(header['levels'])


class TestPicture(unittest.TestCase):

    def test_a_wide_frame_is_scaled_to_the_maximum_width(self) -> None:
        frame = np.zeros((40, 200), np.uint8)
        header, image = unpack(Encoder(maxWidth=50).pack(frame, None))
        self.assertEqual(image.shape, (10, 50))
        self.assertEqual((header['width'], header['height']), (200, 40))

    def test_a_narrow_frame_is_not_scaled(self) -> None:
        frame = np.zeros((10, 20), np.uint8)
        self.assertEqual(
            unpack(Encoder(maxWidth=50).pack(frame, None))[1].shape,
            (10, 20))

    def test_a_color_frame_keeps_its_colors(self) -> None:
        frame = np.zeros((16, 16, 3), np.uint8)
        frame[..., 0] = 250                             # red, in RGB
        _, image = unpack(Encoder().pack(frame, None))
        blue, green, red = image[8, 8]
        self.assertGreater(int(red), 200)
        self.assertLess(int(blue), 50)

    def test_a_fourth_channel_is_dropped(self) -> None:
        frame = np.zeros((8, 8, 4), np.uint8)
        self.assertEqual(
            unpack(Encoder().pack(frame, None))[1].shape, (8, 8, 3))

    def test_quality_changes_the_size(self) -> None:
        rng = np.random.default_rng(1)
        frame = rng.integers(0, 255, (64, 64), dtype=np.uint8)
        low = len(Encoder(quality=10).pack(frame, None))
        high = len(Encoder(quality=95).pack(frame, None))
        self.assertGreater(high, low)


class TestLevels(unittest.TestCase):

    def setUp(self) -> None:
        self.encoder = Encoder()
        self.deep = np.full((8, 8), 2047, np.uint16)

    def test_levels_are_off_by_default(self) -> None:
        self.assertIsNone(self.encoder.levels)
        self.assertIsNone(self.encoder.autoLevels)

    def test_the_levels_of_the_frame_apply(self) -> None:
        shown = self.encoder.eightBits(self.deep, info(levels=(0., 4095.)))
        self.assertTrue((shown == 127).all() or (shown == 128).all())

    def test_a_deep_frame_without_levels_fills_the_range_of_its_type(
            self) -> None:
        shown = self.encoder.eightBits(self.deep, None)
        self.assertEqual(shown.dtype, np.uint8)
        self.assertLess(int(shown[0, 0]), 10)

    def test_explicit_levels_win_over_the_levels_of_the_frame(self) -> None:
        self.encoder.levels = (0., 2047.)
        shown = self.encoder.eightBits(self.deep, info(levels=(0., 4095.)))
        self.assertTrue((shown == 255).all())

    def test_the_white_level_must_be_above_the_black_level(self) -> None:
        with self.assertRaises(ValueError):
            self.encoder.levels = (5., 5.)
        self.assertIsNone(self.encoder.levels)

    def test_levels_can_be_cleared(self) -> None:
        self.encoder.levels = (0., 100.)
        self.encoder.levels = None
        self.assertIsNone(self.encoder.levels)

    def test_auto_levels_stretch_a_dim_frame(self) -> None:
        rng = np.random.default_rng(2)
        dim = rng.integers(1000, 1100, (32, 32)).astype(np.uint16)
        self.encoder.autoLevels = (1, 99)
        self.assertEqual(self.encoder.autoLevels, (1, 99))
        shown = self.encoder.eightBits(dim, None)
        self.assertGreater(int(shown.max()) - int(shown.min()), 150)
        self.encoder.autoLevels = None
        self.assertIsNone(self.encoder.autoLevels)

    def test_an_8_bit_frame_passes_unchanged_without_levels(self) -> None:
        frame = np.arange(16, dtype=np.uint8).reshape(4, 4)
        self.assertIs(self.encoder.eightBits(frame, None), frame)
        self.assertIs(
            self.encoder.eightBits(frame, info(levels=(0, 255))), frame)

    def test_a_frame_of_another_type_is_refused(self) -> None:
        with self.assertRaises(TypeError):
            self.encoder.eightBits(np.zeros((4, 4), np.float32), None)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
