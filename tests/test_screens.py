'''Unit tests for the screens package and the old home of QWebScreen.'''
import importlib
import sys
import unittest
import warnings

from QVideo import screens
from QVideo.screens import QVideoScreen
from QVideo.screens import web


class TestScreens(unittest.TestCase):

    def test_the_two_screens_are_exported(self):
        self.assertIs(screens.QVideoScreen, QVideoScreen)
        self.assertIs(screens.QWebScreen, web.QWebScreen)
        self.assertEqual(sorted(screens.__all__),
                         ['QVideoScreen', 'QWebScreen'])


class TestScreenInLib(unittest.TestCase):

    '''QVideo.lib.QVideoScreen still works, and says that it has moved.'''

    def test_the_old_name_warns_and_gives_the_same_class(self):
        import QVideo.lib
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            old = QVideo.lib.QVideoScreen
        self.assertIs(old, QVideoScreen)
        self.assertTrue(any('QVideo.screens' in str(w.message)
                            for w in caught
                            if issubclass(w.category, DeprecationWarning)))

    def test_lib_does_not_import_screens_when_it_loads(self):
        import subprocess
        import sys
        code = ('import sys, QVideo.lib\n'
                'assert "QVideo.screens.qvideoscreen" not in sys.modules\n')
        result = subprocess.run([sys.executable, '-c', code],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr[-500:])


class TestOldHome(unittest.TestCase):

    '''QVideo.lib.QWebScreen still works, and says that it has moved.'''

    def setUp(self):
        self.addCleanup(sys.modules.pop, 'QVideo.lib.QWebScreen', None)
        sys.modules.pop('QVideo.lib.QWebScreen', None)

    def test_importing_it_warns_and_gives_the_same_class(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            old = importlib.import_module('QVideo.lib.QWebScreen')
        self.assertIs(old.QWebScreen, web.QWebScreen)
        messages = [str(w.message) for w in caught
                    if issubclass(w.category, DeprecationWarning)]
        self.assertTrue(any('QVideo.screens.web' in m for m in messages),
                        messages)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
