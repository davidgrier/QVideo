'''The code in the quickstart must run.'''
import unittest

from QVideo.tests.docs import QUIT, block, run


#: Fail if the screen has shown no frame.
CHECK = '\nassert frames, "the screen showed nothing"\n'


class TestQuickstart(unittest.TestCase):

    def check(self, step: str, *additions: str) -> None:
        '''Run a step, with *additions* where the page says to put them.'''
        code = block('quickstart.rst', step)
        shown = 'window.show()\n' if additions else 'app.exec()\n'
        for text in additions:
            code = code.replace(
                shown, block('quickstart.rst', text) + shown)
        code = code.replace(
            'app.exec()\n',
            'frames = []\n'
            'screen.newFrame.connect(lambda f, *_: frames.append(f))\n'
            + QUIT + CHECK)
        result = run(code)
        self.assertEqual(result.returncode, 0, result.stderr[-600:])

    def test_step_1_live_video(self):
        self.check('QVideoSource(QNoiseCamera())')

    def test_step_2_controls(self):
        self.check('QNoiseTree()')

    def test_step_3_a_rack(self):
        self.check('QNoiseTree()', 'QFilterRack(')

    def test_step_3_a_pipeline(self):
        self.check('QNoiseTree()', 'QFilterPipeline(')

    def test_step_4_a_recorder(self):
        self.check('QNoiseTree()', 'QFilterRack(', 'QDVRWidget()')


if __name__ == '__main__':
    unittest.main()
