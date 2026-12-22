'''The examples in the guides must work as they are printed.'''
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from qtpy import QtCore, QtWidgets
from QVideo.cameras.Noise import QNoiseCamera
from QVideo.dvr import QRecorder, formats
from QVideo.lib import QCameraTree, QVideoSource
from QVideo.screens import QVideoScreen
from QVideo.tests.docs import block, run
from QVideo.tests.fakes import until
from QVideo.lib.videotypes import FrameInfo
from QVideo.tests.signals import record


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

GRAY = np.arange(48 * 64, dtype=np.uint8).reshape(48, 64)


def names(page: str, text: str, **known) -> dict:
    '''Run a block of a page and return the names that it defines.'''
    known['__name__'] = 'example'       # not __main__: do not start it
    exec(block(page, text), known)
    return known


class TestExtending(unittest.TestCase):

    def filtered(self, text: str, name: str, *frames) -> np.ndarray:
        '''Make the widget of an example and filter *frames* with it.'''
        widget = names('extending.rst', text)[f'Q{name}']()
        self.addCleanup(widget.deleteLater)
        for frame in frames:
            result = widget.videoFilter(frame)
        return result

    def test_the_stateless_filter(self):
        result = self.filtered('class QInvertFilter', 'InvertFilter', GRAY)
        np.testing.assert_array_equal(result, 255 - GRAY)

    def test_the_filter_with_a_control(self):
        widget = names('extending.rst',
                       'class QBrightnessFilter')['QBrightnessFilter']()
        self.addCleanup(widget.deleteLater)
        widget._spinbox.setValue(2.)
        frame = np.full((4, 4), 50, np.uint8)
        self.assertEqual(widget.videoFilter(frame)[0, 0], 100)

    def test_the_stateful_filter(self):
        result = self.filtered('class QDifferenceFilter', 'DifferenceFilter',
                               np.full((4, 4), 200, np.uint8),
                               np.full((4, 4), 10, np.uint8))
        self.assertEqual(result[0, 0], 190)

    def test_the_reference_filter(self):
        widget = names('extending.rst', 'class QBiasFilter')['QBiasFilter']()
        self.addCleanup(widget.deleteLater)
        bias = widget.videoFilter
        bias.nFrames = 1
        bias.capture()
        bias(np.full((4, 4), 10, np.uint8))
        self.assertEqual(bias(np.full((4, 4), 60, np.uint8))[0, 0], 50)

    def test_the_overlay_marks_the_brightest_pixel(self):
        widget = names('extending.rst',
                       'class QBrightSpotWidget')['QBrightSpotWidget']()
        self.addCleanup(widget.deleteLater)
        self.addCleanup(widget.stop)
        for shape in ((48, 64), (48, 64, 3)):
            frame = np.zeros(shape, np.uint8)
            frame[7, 11] = 255
            results = record(widget._worker.newData)
            widget._worker.process(frame)
            self.assertEqual(results[0][0], (11, 7))

    def test_the_composite_recording(self):
        source = QVideoSource(QNoiseCamera())
        screen = QVideoScreen()
        screen.source = source
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder) / 'annotated.mkv')
            code = block('extending.rst', 'screen.composite = True')
            code = code.replace("'annotated.mkv'", repr(path))
            screen.show()
            source.start()
            known = {'screen': screen}
            exec(code.replace('nframes=300', 'nframes=5'), known)
            recorder = known['recorder']
            try:
                self.assertTrue(until(lambda: not recorder.isRecording(),
                                      10000))
            finally:
                recorder.stop()
                source.stop()
                screen.close()
            with formats.openVideo(path) as video:
                self.assertEqual(len(video), 5)
                self.assertEqual(video[0].shape, (480, 640, 3))


    def test_the_exported_code_does_what_the_filter_does(self):
        gain = names('extending.rst', 'def to_code')['BrightnessFilter'](2.)
        code = gain.to_code()
        known = {'image': GRAY}
        exec('\n'.join([*code.imports, *code.lines]), known)
        np.testing.assert_array_equal(known['image'], gain(GRAY))


class TestRecordingMetadata(unittest.TestCase):

    def test_the_metadata_of_a_recording(self):
        source = QVideoSource(QNoiseCamera())
        with tempfile.TemporaryDirectory() as folder:
            path = repr(str(Path(folder) / 'run.h5'))
            known = {'recorder': QRecorder(source), 'formats': formats}
            start = block('recording.rst', "'sample': 'silica'")
            exec(start.replace("'run.h5'", path)
                 .replace('nframes=300', 'nframes=3'), known)
            source.start()
            try:
                self.assertTrue(until(
                    lambda: not known['recorder'].isRecording(), 10000))
            finally:
                known['recorder'].stop()
                source.stop()
            shown = []
            known['print'] = shown.append
            exec(block('recording.rst', 'video.metadata[')
                 .replace("'run.h5'", path), known)
        self.assertEqual(shown[0], 'silica')
        self.assertIn('width', shown[1])
        self.assertEqual(shown[2:], [[], []])


class TestRemote(unittest.TestCase):

    @unittest.skipIf(sys.platform == 'win32', 'there is no worker')
    def test_the_example_prints_what_the_page_says(self):
        result = run(block('remote.rst', "QRemoteCamera('noise')"))
        self.assertEqual(result.stdout.strip(),
                         'True QNoiseCamera (480, 640) uint8', result.stderr)


class TestApplications(unittest.TestCase):

    def test_the_smallest_application(self):
        tree = QCameraTree(QNoiseCamera())
        self.addCleanup(tree.stop)
        widget = names('applications.rst',
                       'class MyApplication')['MyApplication'](tree)
        self.addCleanup(widget.deleteLater)
        self.assertGreaterEqual(
            widget._controls.indexOf(widget.histogram), 0)


class TestBackends(unittest.TestCase):

    def test_the_example_camera_has_controls_and_frames(self):
        known = names('backends.rst', 'class QGradientCamera')
        exec(block('backends.rst', 'class QGradientTree'), known)
        tree = known['QGradientTree']()
        self.addCleanup(tree.stop)
        frames = record(tree.source.newFrame)
        tree.start()
        self.assertTrue(until(lambda: frames))
        self.assertEqual(frames[0][0].shape, (480, 640))


class TestRecording(unittest.TestCase):

    def test_the_script_writes_a_file(self):
        script = block('recording.rst', 'QCoreApplication([])')
        analysis = block('recording.rst', 'formats.openVideo')
        code = (script.replace('nframes=300', 'nframes=5')
                + analysis.replace('100:200', '1:4'))
        with tempfile.TemporaryDirectory() as folder:
            result = run(code, folder)
            self.assertEqual(result.returncode, 0, result.stderr[-600:])
            self.assertEqual(result.stdout.strip(), '5 (480, 640)')

    def test_an_hdf5_file_is_as_described(self):
        path = 'run.h5'
        with tempfile.TemporaryDirectory() as folder:
            writer = formats.openWriter(str(Path(folder) / path), fps=30.,
                                        nframes=101)
            for _ in range(101):
                writer.write(GRAY)
            writer.close()
            code = block('recording.rst', 'import h5py')
            result = run(code + '\n    print(sorted(f))', folder)
            self.assertEqual(result.returncode, 0, result.stderr[-600:])
            self.assertEqual(
                result.stdout.strip(),
                "['frames', 'hardware_timestamp', 'index', 'notes', "
                "'timestamp']")

    def test_missing_frames_are_found(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = formats.openWriter(str(Path(folder) / 'run.h5'), 30.)
            for i, seconds in ((0, 0.), (1, 1.), (4, 4.), (5, 7.)):
                writer.write(GRAY, FrameInfo(i, seconds,
                                             hardware_timestamp=seconds))
            writer.close()
            result = run('from QVideo.dvr import formats\n'
                         + block('recording.rst', 'np.flatnonzero')
                         + '\nprint(gaps, intervals)', folder)
            self.assertEqual(result.stdout.strip(), '[1] [1. 3. 3.]',
                             result.stderr[-600:])

    def test_the_copy_to_share_needs_no_plugin(self):
        with tempfile.TemporaryDirectory() as folder:
            writer = formats.openWriter(str(Path(folder) / 'run.h5'),
                                        fps=30., nframes=3)
            writer.metadata = {'sample': 'silica'}
            for n in range(3):
                writer.write(GRAY.astype(np.uint16) * 16 + n)
            writer.close()
            result = run(block('recording.rst', "'shared.h5'"), folder)
            self.assertEqual(result.returncode, 0, result.stderr[-600:])
            path = str(Path(folder) / 'shared.h5')
            result = run("import h5py\n"
                         "with h5py.File('shared.h5') as f:\n"
                         "    print(f['frames'].compression, "
                         "f['frames'][2, 0, 1])", folder)
            self.assertEqual(result.stdout.strip(), 'gzip 18')
            with formats.openVideo(path) as video:
                self.assertEqual(len(video), 3)
                self.assertEqual(video.metadata['sample'], 'silica')


class AICamera(QNoiseCamera):

    '''A camera without hardware that has the signal of the AI camera.'''

    newOutput = QtCore.Signal(object)


class TestAICamera(unittest.TestCase):

    def test_the_recipe_shows_the_results(self):
        tree = QCameraTree(AICamera())
        self.addCleanup(tree.stop)
        demo = names('rpihat.rst', 'class AIDemo')['AIDemo'](tree)
        self.addCleanup(demo.deleteLater)
        self.addCleanup(demo.close)
        tree.camera.newOutput.emit(None)
        self.assertIn('waiting', demo.inference.label.text())
        tree.camera.newOutput.emit([np.zeros((1, 80))])
        self.assertEqual(demo.inference.label.text(), '(1, 80)')


if __name__ == '__main__':
    unittest.main()
