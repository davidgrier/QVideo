'''Unit tests for FrameSink: the source of a consumer of frames.'''
import unittest
from unittest.mock import MagicMock

from QVideo.lib import FrameSink, QOverlayWidget

from QVideo.screens import QVideoScreen
from QVideo.dvr.qrecorder import QRecorder
from QVideo.screens.web import QWebScreen


class Sink(FrameSink):
    '''A sink that records what the hooks are called with.'''

    def __init__(self):
        self.calls = []

    def _attach(self, source):
        self.calls.append(('attach', source, self.source))

    def _detach(self, source):
        self.calls.append(('detach', source, self.source))


class TestFrameSink(unittest.TestCase):

    def test_there_is_no_source_at_first(self):
        self.assertIsNone(Sink().source)

    def test_a_source_is_attached(self):
        sink, source = Sink(), MagicMock()
        sink.source = source
        self.assertIs(sink.source, source)
        # attached after the property changed
        self.assertEqual(sink.calls, [('attach', source, source)])

    def test_the_old_source_is_detached_before_the_new_one_is_attached(self):
        sink, old, new = Sink(), MagicMock(), MagicMock()
        sink.source = old
        sink.calls.clear()
        sink.source = new
        # detached while the property still names it
        self.assertEqual(sink.calls, [('detach', old, old),
                                      ('attach', new, new)])

    def test_none_detaches_and_attaches_nothing(self):
        sink, source = Sink(), MagicMock()
        sink.source = source
        sink.calls.clear()
        sink.source = None
        self.assertEqual(sink.calls, [('detach', source, source)])
        self.assertIsNone(sink.source)

    def test_none_for_none_calls_no_hook(self):
        sink = Sink()
        sink.source = None
        self.assertEqual(sink.calls, [])

    def test_a_sink_must_say_how_it_connects(self):
        sink = FrameSink()
        with self.assertRaises(NotImplementedError):
            sink.source = MagicMock()


class TestConsumersAreSinks(unittest.TestCase):

    def test_the_consumers_of_frames_are_frame_sinks(self):
        for cls in (QVideoScreen, QWebScreen, QOverlayWidget, QRecorder):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(issubclass(cls, FrameSink))
                self.assertIsInstance(cls.source, property)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
