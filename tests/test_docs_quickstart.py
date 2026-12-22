'''The code in the quickstart must run.'''
import unittest

from QVideo.tests.docs import QUIT, block, run


class TestQuickstart(unittest.TestCase):

    def check(self, text: str) -> None:
        code = block('quickstart.rst', text)
        result = run(code.replace('app.exec()\n', QUIT))
        self.assertEqual(result.returncode, 0, result.stderr[-600:])

    def test_the_minimal_display_runs(self):
        self.check('QVideoSource(QNoiseCamera())')

    def test_the_camera_controls_run(self):
        self.check('QNoiseTree()')


if __name__ == '__main__':
    unittest.main()
