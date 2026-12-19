'''Unit tests for the old CamelCase module paths.'''
import importlib
import sys
import unittest
import warnings

import QVideo.lib
from QVideo import _oldnames


class TestOldNames(unittest.TestCase):

    def old(self, name):
        '''Import *name* afresh; return the module and the warnings.'''
        sys.modules.pop(name, None)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            module = importlib.import_module(name)
        return module, [str(w.message) for w in caught
                        if issubclass(w.category, DeprecationWarning)]

    def test_each_old_path_gives_the_new_module_and_warns(self):
        for old, new in _oldnames.MOVED.items():
            with self.subTest(old=old):
                module, messages = self.old(old)
                self.addCleanup(sys.modules.pop, old, None)
                self.assertIs(module, importlib.import_module(new))
                self.assertEqual(module.__name__, new)
                self.assertEqual(module.__spec__.name, new)
                self.assertTrue(any(new in m for m in messages), messages)

    def test_a_class_of_the_old_name_is_kept(self):
        before = QVideo.lib.QVideoFilter
        self.assertIsInstance(before, type)
        module, _ = self.old('QVideo.lib.QVideoFilter')
        self.addCleanup(sys.modules.pop, 'QVideo.lib.QVideoFilter', None)
        self.assertIs(QVideo.lib.QVideoFilter, before)
        self.assertIs(module.QVideoFilter, before)

    def test_the_screen_stays_a_class_in_lib_after_the_old_path(self):
        module, _ = self.old('QVideo.lib.QVideoScreen')
        self.addCleanup(sys.modules.pop, 'QVideo.lib.QVideoScreen', None)
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter('always')
            screen = QVideo.lib.QVideoScreen
        self.assertIsInstance(screen, type)
        self.assertIs(screen, module.QVideoScreen)
        self.assertTrue(any(issubclass(w.category, DeprecationWarning)
                            for w in caught))

    def test_from_an_old_path_imports_a_name(self):
        sys.modules.pop('QVideo.lib.QVideoFilter', None)
        self.addCleanup(sys.modules.pop, 'QVideo.lib.QVideoFilter', None)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore', DeprecationWarning)
            from QVideo.lib.QVideoFilter import VideoFilter
        self.assertIs(VideoFilter, QVideo.lib.VideoFilter)

    def test_installing_twice_adds_one_finder(self):
        _oldnames.install()
        finders = [f for f in sys.meta_path
                   if isinstance(f, _oldnames._Finder)]
        self.assertEqual(len(finders), 1)

    def test_other_names_are_not_answered(self):
        with self.assertRaises(ImportError):
            importlib.import_module('QVideo.lib.QNoSuchThing')


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
