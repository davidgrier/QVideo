'''Old module paths that still import, with a ``DeprecationWarning``.

The modules of QVideo are named for their main class in lowercase
(``QVideo.lib.qvideofilter``); some had the name of the class
(``QVideo.lib.QVideoFilter``).  A file cannot stand beside its lowercase
twin on a case-insensitive file system, so a finder answers for the old
paths that the documentation or another project used, until the next
major release.  Importing an old path gives the new module itself.

A package that has a class of the old name (``QVideo.lib.QVideoFilter`` is
the class, and so is ``QVideo.lib.QVideoScreen``, which the package makes
on demand) keeps it: the import system would bind the module to that
name in the package, so the finder stops that.
'''
from __future__ import annotations

import importlib
import importlib.abc
import importlib.machinery
import sys
import types
import warnings


__all__ = ['install', 'MOVED']


#: The old path of each module and its new one.
MOVED = {
    'QVideo.QCamcorder': 'QVideo.qcamcorder',
    'QVideo.lib.QVideoFilter': 'QVideo.lib.qvideofilter',
    'QVideo.lib.QVideoScreen': 'QVideo.screens.qvideoscreen',
    'QVideo.lib.qvideoscreen': 'QVideo.screens.qvideoscreen',
}

#: The old paths whose last name is also a class that its package keeps.
_CLASSES = ('QVideo.lib.QVideoFilter', 'QVideo.lib.QVideoScreen')


class _KeepsClasses(types.ModuleType):
    '''A package that does not let an old module replace its class.'''

    def __setattr__(self, name: str, value: object) -> None:
        old = f'{self.__name__}.{name}'
        if old in _CLASSES and isinstance(value, types.ModuleType):
            return
        super().__setattr__(name, value)


class _Alias(importlib.abc.Loader):

    def __init__(self, old: str, new: str) -> None:
        self.old = old
        self.new = new
        self.spec = None

    def create_module(self, spec):
        warnings.warn(
            f'{self.old} is deprecated and will be removed in the next '
            f'major release; use {self.new} instead',
            DeprecationWarning, stacklevel=2)
        module = importlib.import_module(self.new)
        self.spec = module.__spec__     # the import system replaces it
        return module

    def exec_module(self, module) -> None:
        module.__spec__ = self.spec


class _Finder(importlib.abc.MetaPathFinder):

    def find_spec(self, fullname, path=None, target=None):
        new = MOVED.get(fullname)
        if new is None:
            return None
        parent = sys.modules.get(fullname.rpartition('.')[0])
        if (fullname in _CLASSES and parent is not None
                and type(parent) is types.ModuleType):
            parent.__class__ = _KeepsClasses
        return importlib.machinery.ModuleSpec(
            fullname, _Alias(fullname, new))


def install() -> None:
    '''Answer for the old paths in ``MOVED`` (once).'''
    if not any(isinstance(f, _Finder) for f in sys.meta_path):
        sys.meta_path.insert(0, _Finder())
