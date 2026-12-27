'''pytest configuration: create a QApplication before any test module is imported.

On Ubuntu/xcb, importing pyqtgraph tree-widget classes before a QApplication
exists puts Qt into a state where the subsequent QApplication() call aborts
with SIGABRT.  Creating the application here (the first thing pytest runs)
guarantees every test module sees an existing instance via
QApplication.instance() and never calls the constructor a second time.

QtMultimedia is imported here too, before any test leaves a widget behind.
PyQt5 crashes when the garbage collector destroys a widget that has an event
filter, as the rows of a tree have, while a module of PyQt5 is being imported.
See ``TODO.md``, "Flaky CI jobs".
'''
import contextlib
import sys
import pytest
from qtpy import QtWidgets

with contextlib.suppress(ImportError):
    from qtpy import QtMultimedia

_app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv[:1])


@pytest.fixture(autouse=True)
def _deliverQueuedCalls():
    '''Deliver the queued calls that a test leaves, before the next test.

    A signal that is connected to a plain method or a lambda goes through a
    ``PyQtSlotProxy``, and destroying its sender queues a call to the proxy.
    Tests that never run an event loop leave hundreds of them, and they
    were delivered all at once, long after the Python objects behind them
    had been collected; the suite then crashed (an invalid frame under
    ``QCoreApplication.processEvents``, near ``test_launch.py``).  With the
    garbage collector made frantic the crash came in about one run of four,
    and with this fixture in none of 21.  See ``TODO.md``, "Flaky CI jobs".
    '''
    yield
    _app.processEvents()
