'''Unit tests for the exceptions and their retired names.'''
import unittest
import warnings

from QVideo.lib import errors
import QVideo.lib as lib


class TestErrors(unittest.TestCase):

    def test_the_failures_are_runtime_errors_of_one_family(self):
        self.assertTrue(issubclass(errors.CameraError, RuntimeError))
        self.assertTrue(issubclass(errors.DriverError, errors.CameraError))
        self.assertTrue(issubclass(errors.DeviceError, errors.CameraError))

    def test_the_retired_names_warn_and_give_the_new_classes(self):
        for module in (errors, lib):
            for old, new in errors._RETIRED.items():
                with self.subTest(module=module.__name__, name=old):
                    with warnings.catch_warnings(record=True) as caught:
                        warnings.simplefilter('always')
                        cls = getattr(module, old)
                    self.assertIs(cls, getattr(errors, new))
                    self.assertTrue(any(
                        issubclass(w.category, DeprecationWarning)
                        for w in caught))

    def test_an_unknown_name_is_an_attribute_error(self):
        for module in (errors, lib):
            with self.assertRaises(AttributeError):
                module.NoSuchError


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
