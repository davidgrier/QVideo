'''The names of the modules follow ``CLAUDE.md`` ("Naming conventions").

A module is lowercase.  The one exception is the directory of a backend in
``cameras/``, which carries the name of the product that it wraps
(``Genicam``, ``OpenCV``); the modules inside it are lowercase too.  The old
``lib/QWebScreen.py`` is a shim that stays until the next major release.
'''

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = {'tests', 'docs', 'benchmarks', 'build', 'QVideo.egg-info'}
SHIMS = {'lib/QWebScreen.py'}


def skipped(relative: Path) -> bool:
    '''Scratch (``devel/`` at any depth), hidden and generated paths.'''
    return (relative.parts[0] in SKIP or 'devel' in relative.parts
            or any(part.startswith('.') for part in relative.parts))


class TestNaming(unittest.TestCase):

    def test_modules_are_lowercase(self) -> None:
        found = []
        for path in sorted(ROOT.rglob('*.py')):
            relative = path.relative_to(ROOT)
            if skipped(relative):
                continue
            if relative.as_posix() in SHIMS:
                continue
            if path.name != path.name.lower():
                found.append(relative.as_posix())
        self.assertEqual(found, [])

    def test_only_backends_have_capitalized_directories(self) -> None:
        found = []
        for path in sorted(ROOT.rglob('__init__.py')):
            relative = path.relative_to(ROOT)
            if skipped(relative):
                continue
            for part in relative.parts[:-1]:
                if part != part.lower() and relative.parts[0] != 'cameras':
                    found.append(relative.as_posix())
        self.assertEqual(found, [])


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
