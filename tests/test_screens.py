'''Unit tests for the screens package and the old home of QWebScreen.'''
import importlib
import sys
import unittest
import warnings

from QVideo import screens
from QVideo.lib import QVideoScreen
from QVideo.screens import web


class TestScreens(unittest.TestCase):

    def test_the_two_screens_are_exported(self):
        self.assertIs(screens.QVideoScreen, QVideoScreen)
        self.assertIs(screens.QWebScreen, web.QWebScreen)
        self.assertEqual(sorted(screens.__all__),
                         ['QVideoScreen', 'QWebScreen'])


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
