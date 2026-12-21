'''A signal connects to a ``@Slot`` method, not to a plain method.

A plain method of a ``QObject`` goes through a ``PyQtSlotProxy``, and
destroying the sender queues a call to the proxy (``TODO.md``, "Flaky CI
jobs"); a method that is decorated with ``Slot`` is a direct connection
and queues nothing.  This test reads the sources, so that a new
connection to an undecorated method is found when it is written.
'''

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ('lib', 'filters', 'screens', 'widgets', 'dvr', 'overlays',
           'cameras', 'demos')
# Plain Python objects, which have no slots at all.
PLAIN = {'lib/_launch.py', 'lib/remote/worker.py'}


def isSlot(function: ast.FunctionDef) -> bool:
    return any('Slot' in ast.unparse(d) for d in function.decorator_list)


def plainConnections(path: Path) -> list[str]:
    '''The ``x.connect(self.method)`` calls whose method has no ``Slot``.'''
    found = []
    tree = ast.parse(path.read_text(encoding='utf-8'))
    for cls in (n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)):
        methods = {f.name: f for f in cls.body
                   if isinstance(f, ast.FunctionDef)}
        for node in ast.walk(cls):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr == 'connect' and node.args):
                continue
            target = node.args[0]
            if not (isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == 'self'):
                continue
            method = methods.get(target.attr)
            if method is not None and not isSlot(method):
                found.append(f'{path.relative_to(ROOT)}:{node.lineno} '
                             f'{cls.name}.{target.attr}')
    return found


class TestSlots(unittest.TestCase):

    def test_connected_methods_are_slots(self) -> None:
        found = []
        for folder in FOLDERS:
            for path in sorted((ROOT / folder).rglob('*.py')):
                if path.relative_to(ROOT).as_posix() in PLAIN:
                    continue
                found += plainConnections(path)
        self.assertEqual(found, [], 'connect to a method with @Slot')


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
