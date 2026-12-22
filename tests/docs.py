'''The python examples of the documentation, for the tests that run them.'''
import os
import re
import subprocess
import sys
import textwrap
from pathlib import Path


DOCS = Path(__file__).parents[1] / 'docs'

#: Run a program for a moment and stop it, instead of forever.
QUIT = ('from qtpy import QtCore as _QtCore\n'
        '_QtCore.QTimer.singleShot(300, app.quit)\n'
        'app.exec()\n'
        'source.stop()\n')


def blocks(page: str) -> list[str]:
    '''Return the python code blocks of a page of ``docs/``.'''
    found = re.findall(r'^ *\.\. code-block:: python\n\n((?: +.*\n|\n)+)',
                       (DOCS / page).read_text('utf-8'), re.MULTILINE)
    return [textwrap.dedent(block) for block in found]


def block(page: str, text: str) -> str:
    '''Return the first python code block of *page* that contains *text*.'''
    return next(b for b in blocks(page) if text in b)


def run(code: str, cwd: str | None = None) -> subprocess.CompletedProcess:
    '''Run *code* in an interpreter of its own, without a display.'''
    env = {**os.environ, 'QT_QPA_PLATFORM': 'offscreen'}
    return subprocess.run([sys.executable, '-c', code], cwd=cwd, env=env,
                          capture_output=True, text=True, timeout=60)
