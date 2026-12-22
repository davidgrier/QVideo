'''The code in the README must run.'''
import re
import subprocess
import sys
import unittest
from pathlib import Path

import numpy as np
from qtpy import QtCore, QtWidgets
from QVideo.lib import QCameraTree
from QVideo.tests.fakes import until
from QVideo.tests.signals import record


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])

README = Path(__file__).parents[1] / 'README.md'

# Run for a moment, then quit and stop the source, instead of forever.
QUIT = ('from qtpy import QtCore\n'
        'QtCore.QTimer.singleShot(300, pg.mkQApp().quit)\n'
        'pg.exec()\n'
        'source.stop()\n')


def block(text: str) -> str:
    '''Return the python code block of the README that contains *text*.'''
    blocks = re.findall(r'```python\n(.*?)```', README.read_text('utf-8'),
                        re.DOTALL)
    return next(b for b in blocks if text in b)


class Hardware:

    '''The device that the README opens with ``open_my_hardware()``.'''

    width, height = 64, 48

    def __init__(self) -> None:
        self.fps, self.exposure = 100., 5.

    def get_fps(self):
        return self.fps

    def set_fps(self, value):
        self.fps = value

    def get_exposure(self):
        return self.exposure

    def set_exposure(self, value):
        self.exposure = value

    def read_frame(self):
        QtCore.QThread.msleep(5)
        return True, np.zeros((self.height, self.width), np.uint8)

    def close(self):
        pass


class TestReadme(unittest.TestCase):

    def test_the_quick_start_runs(self):
        code = ("import os\nos.environ['QT_QPA_PLATFORM'] = 'offscreen'\n"
                + block('QNoiseCamera()').replace('pg.exec()\n', QUIT))
        result = subprocess.run([sys.executable, '-c', code],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr[-600:])

    def test_the_new_backend_has_controls_and_frames(self):
        names = {'open_my_hardware': Hardware}
        exec(block('open_my_hardware'), names)
        tree = QCameraTree(names['MyCamera']())
        self.addCleanup(tree.stop)
        source = tree.source
        self.assertEqual(source.shape, QtCore.QSize(64, 48))
        self.assertEqual(source.fps, 100.)
        frames = record(source.newFrame)
        tree.start()
        until(lambda: frames or app.processEvents(), 5000)
        self.assertEqual(frames[0][0].shape, (48, 64))
        tree.set('exposure', 7.)
        self.assertTrue(tree.flush())
        self.assertEqual(tree.camera.exposure, 7.)


if __name__ == '__main__':
    unittest.main()
