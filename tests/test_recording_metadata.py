'''What a recording says about itself, from the camera to the reader.'''
import inspect
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import h5py
import numpy as np
from qtpy import QtCore, QtWidgets
import QVideo
import QVideo.filters
from QVideo.cameras.Noise import QNoiseCamera
from QVideo.dvr import QCircularDVRWidget, QRecorder, formats
from QVideo.dvr._metadata import describe, trace
from QVideo.dvr.qhdf5writer import QHDF5Writer
from QVideo.filters import GammaFilter, InvertFilter
from QVideo.interactive import Camera
from QVideo.lib import QFilterPipeline, QVideoSource, VideoFilter
from QVideo.lib.videotypes import FrameInfo
from QVideo.screens import QVideoScreen
from QVideo.tests.fakes import FakeSource, until
from QVideo.tests.signals import record


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

_FRAME = np.full((4, 4), 100, np.uint8)


class FailsAt(VideoFilter):
    '''Paints frames white, and fails at the *n*-th.'''

    def __init__(self, n: int) -> None:
        super().__init__()
        self.n = n
        self.calls = 0

    def process(self, data):
        self.calls += 1
        if self.calls == self.n:
            raise ValueError('out of paint')
        return np.full_like(data, 255)


class ShapedSource(FakeSource):
    '''A source that a pipeline can filter.'''
    shapeChanged = QtCore.Signal(QtCore.QSize)
    shape = QtCore.QSize(4, 4)


class FolderCase(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = str(self.folder / 'run.h5')


class TestFilterSettings(unittest.TestCase):

    def test_they_follow_the_attributes(self):
        gamma = GammaFilter(2.)
        self.assertEqual(gamma.settings, {'gamma': 2.})
        gamma.gamma = 3.
        self.assertEqual(gamma.settings, {'gamma': 3.})

    def test_every_filter_reports_each_keyword_of_its_constructor(self):
        for name in QVideo.filters.__all__:
            cls = getattr(QVideo.filters, name)
            if not (isinstance(cls, type) and issubclass(cls, VideoFilter)):
                continue
            keywords = {p.name for p in inspect.signature(cls)
                        .parameters.values()
                        if p.kind is p.POSITIONAL_OR_KEYWORD
                        or p.kind is p.KEYWORD_ONLY} - {'data'}
            with self.subTest(name):
                self.assertEqual(set(cls().settings), keywords)

    def test_a_frame_is_not_a_setting(self):
        median = QVideo.filters.Median()
        median(_FRAME)
        self.assertEqual(median.settings, {'order': 1})


class TestDescribe(unittest.TestCase):

    def setUp(self):
        self.camera = QNoiseCamera()
        self.addCleanup(self.camera.close)

    def test_the_camera_the_filters_and_the_version(self):
        metadata = describe(self.camera, [GammaFilter(2.)])
        self.assertEqual(metadata['QVideo'], QVideo.__version__)
        self.assertEqual(metadata['camera']['name'], 'QNoiseCamera')
        self.assertEqual(metadata['camera']['settings'],
                         self.camera.state())
        self.assertIn('color', metadata['camera']['settings'])  # read-only
        self.assertEqual(metadata['filters'], [
            {'name': 'GammaFilter', 'settings': {'gamma': 2.}}])

    def test_a_filter_may_be_a_function(self):
        self.assertEqual(describe(None, [np.fliplr])['filters'],
                         [{'name': 'fliplr', 'settings': {}}])

    def test_without_a_camera_there_are_no_settings(self):
        self.assertNotIn('camera', describe(None))

    def test_a_camera_that_cannot_answer_does_not_stop_a_recording(self):
        with patch.object(QNoiseCamera, 'state',
                          side_effect=OSError('gone')), \
                self.assertLogs('QVideo.dvr._metadata', 'ERROR'):
            metadata = describe(self.camera)
        self.assertEqual(metadata['camera']['settings'], {})

    def test_a_screen_is_traced_to_the_camera_through_the_pipelines(self):
        source = QVideoSource(self.camera)
        first = QFilterPipeline(source)
        self.addCleanup(first.stop)
        second = QFilterPipeline(first)
        self.addCleanup(second.stop)
        screen = QVideoScreen()
        self.addCleanup(screen.deleteLater)
        screen.source = second
        self.assertEqual(trace(screen), ([first, second], self.camera))
        screen.source = None

    def test_another_source_has_neither(self):
        self.assertEqual(trace(FakeSource()), ([], None))


class TestFile(FolderCase):

    def write(self, notes=(), metadata=None, n=3, nskip=1):
        '''Write *n* frames, with notes given as {frame: text}.'''
        writer = QHDF5Writer(self.path, nskip=nskip)
        writer.metadata = metadata or {}
        for i in range(n):
            if i in notes:
                writer.note(notes[i])
            writer.write(_FRAME, FrameInfo(i, i / 30.))
        writer.close()

    def reopen(self):
        with formats.openVideo(self.path) as video:
            return video.metadata, video.notes, len(video)

    def test_metadata_come_back_as_they_were(self):
        metadata = {'a': [1, 2.5, None, True], 'b': {'c': 'µm'}}
        self.write(metadata=metadata)
        self.assertEqual(self.reopen(), (metadata, [], 3))

    def test_numbers_of_numpy_and_paths_can_be_stored(self):
        self.write(metadata={'x': np.float32(0.5), 'y': np.arange(2),
                             'z': Path('a')})
        self.assertEqual(self.reopen()[0], {'x': 0.5, 'y': [0, 1], 'z': 'a'})

    def test_metadata_can_be_large(self):
        metadata = {str(i): 'x' * 100 for i in range(2000)}
        self.write(metadata=metadata)
        self.assertEqual(self.reopen()[0], metadata)

    def test_notes_name_the_next_frame(self):
        self.write(notes={0: 'early', 2: 'late'})
        self.assertEqual(self.reopen()[1], [(0, 'early'), (2, 'late')])

    def test_notes_count_the_frames_of_the_file(self):
        self.write(notes={3: 'here'}, n=6, nskip=2)
        self.assertEqual(self.reopen()[1:], ([(2, 'here')], 3))

    def test_a_long_note_is_cut_between_characters(self):
        self.write(notes={1: 'µ' * 1000 + 'x'})
        (_, text), = self.reopen()[1]
        self.assertEqual(text, 'µ' * 256)

    def test_a_file_without_them_still_opens(self):
        self.write()
        with h5py.File(self.path, 'r+') as f:
            del f['notes'], f.attrs['metadata']
        self.assertEqual(self.reopen(), ({}, [], 3))

    def test_a_reader_sees_them_while_the_file_is_written(self):
        writer = QHDF5Writer(self.path)
        self.addCleanup(writer.close)
        writer.metadata = {'a': 1}
        writer.write(_FRAME, FrameInfo(0, 0.))
        writer.note('here')
        writer.write(_FRAME, FrameInfo(1, 1.))
        writer._flush()
        code = ('from QVideo.dvr import formats; import sys, json;'
                'v = formats.openVideo(sys.argv[1]);'
                'print(json.dumps([v.metadata, v.notes]))')
        out = subprocess.run([sys.executable, '-c', code, self.path],
                             capture_output=True, text=True, timeout=60)
        self.assertEqual(json.loads(out.stdout), [{'a': 1}, [[1, 'here']]],
                         out.stderr)

    def test_a_video_file_logs_the_note(self):
        path = str(self.folder / 'run.avi')
        writer = formats.openWriter(path, 30.)
        writer.write(np.zeros((48, 64), np.uint8))
        with self.assertLogs('QVideo.lib.qvideowriter', 'WARNING') as logs:
            writer.note('here')
        writer.close()
        self.assertIn('here', logs.output[0])
        with formats.openVideo(path) as video:
            self.assertEqual((video.metadata, video.notes), ({}, []))


class TestRecorder(FolderCase):

    def recordNoise(self, filters=(), n=5, **kwargs):
        '''Record the noise camera through a pipeline that drops nothing.'''
        source = QVideoSource(QNoiseCamera())
        pipeline = QFilterPipeline(source, filters, depth=100)
        recorder = QRecorder(pipeline)
        warnings = record(recorder.warning)
        try:
            recorder.start(self.path, nframes=n, **kwargs)
            source.start()
            self.assertTrue(until(lambda: not recorder.isRecording(), 10000))
        finally:
            recorder.stop()
            source.stop()
            pipeline.stop()
        return warnings

    def test_the_file_has_the_settings_and_the_notes_of_the_user(self):
        self.recordNoise([InvertFilter()], metadata={'sample': 'silica'})
        with formats.openVideo(self.path) as video:
            metadata = video.metadata
        self.assertEqual(metadata['sample'], 'silica')
        self.assertEqual(metadata['camera']['settings']['width'], 640)
        self.assertEqual([f['name'] for f in metadata['filters']],
                         ['InvertFilter'])

    def test_a_failure_is_noted_at_the_first_frame_without_the_filter(self):
        with self.assertLogs('QVideo', 'WARNING'):
            warnings = self.recordNoise([FailsAt(4)], n=8)
        with formats.openVideo(self.path) as video:
            white = [bool((frame == 255).all()) for frame in video]
            notes = video.notes
        self.assertEqual(white, [True] * 3 + [False] * 5)
        self.assertEqual(notes, [(3, 'FailsAt failed and was removed: '
                                     'ValueError: out of paint')])
        self.assertEqual(warnings,
                         [('FailsAt failed (ValueError: out of paint)',)])

    def test_a_failure_after_the_recording_is_not_its_concern(self):
        pipeline = QFilterPipeline(ShapedSource())
        self.addCleanup(pipeline.stop)
        recorder = QRecorder(pipeline)
        warnings = record(recorder.warning)
        recorder.start(self.path)
        recorder.stop()
        pipeline.filterFailed.emit(InvertFilter(), ValueError('late'))
        app.processEvents()
        self.assertEqual(warnings, [])


class TestChangedSettings(FolderCase):
    '''A setting that changes during a recording is noted in the file.'''

    class Source(QVideoSource):
        '''Emits the frames that the test asks for.'''

        def emit(self, first, n):
            for i in range(first, first + n):
                self.newFrame.emit(_FRAME, FrameInfo(i, i / 30.))

    def setUp(self):
        super().setUp()
        self.camera = QNoiseCamera()
        self.addCleanup(self.camera.close)
        self.source = self.Source(self.camera)
        self.recorder = QRecorder(self.source)
        self.addCleanup(self.recorder.stop)

    def notes(self):
        self.recorder.stop()
        with formats.openVideo(self.path) as video:
            return video.notes

    def test_the_frame_and_both_values(self):
        old = self.camera.fps
        self.recorder.start(self.path)
        self.source.emit(0, 3)
        self.camera.fps = old + 5
        self.source.emit(3, 2)
        self.assertEqual(self.notes(),
                         [(3, f'fps changed from {old} to {old + 5}')])

    def test_the_number_counts_the_frames_of_the_file(self):
        self.recorder.start(self.path, nskip=2)
        self.source.emit(0, 4)
        self.camera.fps = 12.
        self.source.emit(4, 4)
        (frame, _), = self.notes()
        self.assertEqual(frame, 2)

    def test_many_changes_in_a_row_are_one_note(self):
        old = self.camera.fps
        self.recorder.start(self.path)
        for i in range(10):
            self.source.emit(i, 1)
            self.camera.fps = 10. + i
        self.assertEqual(self.notes(), [(1, f'fps changed from {old} to 19.0')])

    def test_a_change_after_a_rest_is_another_note(self):
        self.recorder.start(self.path)
        self.source.emit(0, 1)
        with self.assertLogs('QVideo.dvr.qhdf5writer', 'INFO') as logs:
            self.camera.fps = 10.
            self.assertTrue(until(lambda: logs.output))
        self.source.emit(1, 1)
        self.camera.fps = 20.
        self.assertEqual([frame for frame, _ in self.notes()], [1, 2])

    def test_a_change_that_is_taken_back_is_not_noted(self):
        old = self.camera.fps
        self.recorder.start(self.path)
        self.source.emit(0, 1)
        self.camera.fps = old + 5
        self.camera.fps = old
        self.assertEqual(self.notes(), [])

    def test_changes_before_and_after_are_not_noted(self):
        self.camera.fps = 10.
        self.recorder.start(self.path)
        self.source.emit(0, 1)
        notes = self.notes()
        self.camera.fps = 20.
        self.assertEqual(notes, [])

    def test_a_camera_that_does_not_answer_does_not_end_the_recording(self):
        self.recorder.start(self.path)
        self.source.emit(0, 1)
        with (patch.object(QNoiseCamera, 'state', side_effect=OSError),
                self.assertLogs('QVideo.dvr._changenotes', 'ERROR')):
            self.camera.fps = 10.
            self.recorder.stop()
        self.assertEqual(self.notes(), [])


class TestOtherRecorders(FolderCase):

    def test_the_notebook_camera(self):
        camera = Camera('Noise')
        self.addCleanup(camera.close)
        camera.filters = [FailsAt(3)]
        with self.assertLogs('QVideo', 'WARNING'):
            camera.record(self.path, n=5)
        with formats.openVideo(self.path) as video:
            self.assertEqual(video.metadata['camera']['name'], 'QNoiseCamera')
            self.assertEqual(video.metadata['filters'], [
                {'name': 'FailsAt', 'settings': {'n': 3}}])
            self.assertEqual(video.notes,
                             [(2, 'FailsAt failed and was removed')])
            self.assertTrue((video[1] == 255).all())
            self.assertFalse((video[2] == 255).all())

    def test_the_last_few_seconds(self):
        source = QVideoSource(QNoiseCamera())
        widget = QCircularDVRWidget()
        self.addCleanup(widget.deleteLater)
        widget.source = source
        saved = record(widget.saved)
        source.start()
        try:
            self.assertTrue(until(lambda: len(widget._buffer.frames()) > 2))
        finally:
            source.stop()
        widget._fileEdit.setText(self.path)
        widget._save()
        self.assertTrue(until(lambda: saved))
        widget.source = None
        with formats.openVideo(self.path) as video:
            self.assertEqual(video.metadata['camera']['name'], 'QNoiseCamera')


if __name__ == '__main__':
    unittest.main()
