'''Run a camera application: the startup that every demo shares.

:func:`launch` is the whole of it; an application's ``__main__`` block is
one call to it.  What happens, in order:

1. **The command line is read on the main thread**, before anything is
   shown, so that ``-h`` and a bad value end the program here.
2. **A main window and a splash screen appear** at once.  The splash says
   what the program is doing.
3. **The camera opens on a thread of its own**
   (:class:`~QVideo.lib.qcameraopener.QCameraOpener`), because opening one
   can take seconds (a GenICam camera starts acquiring and reads its whole
   node map) and the splash screen must not freeze.  The thread hands the
   open camera back to the main thread, which owns it from then on.
4. **The interface is built on the main thread.**  The application's widget
   becomes the central widget of the window, the splash screen goes away
   and the window shows.
5. **On quitting**, the opener thread is stopped, and a camera that no
   window ever took is closed.

If the camera cannot open, or the widget needs a package that is not
installed, the splash screen closes and the program ends with the message.
'''
import inspect
import logging
import sys
import textwrap
from argparse import ArgumentParser, RawDescriptionHelpFormatter
from collections.abc import Sequence
from typing import TYPE_CHECKING, cast

# qtpy comes first: it selects the Qt binding (QT_API), and pyqtgraph then
# uses whichever binding is loaded.  Imported first, pyqtgraph would choose
# its own and ignore QT_API.
from qtpy import QtGui, QtWidgets
import pyqtgraph as pg

from QVideo.lib._splash import say, splash
from QVideo.lib.qcameraopener import QCameraOpener
from QVideo.cameras import chooser


logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from QVideo.lib.qcamera import QCamera


__all__ = ['launch']


class _Launcher:

    '''The window, the splash screen and the opener of one application.

    It holds what the steps of the startup share, so that each step is a
    method: :meth:`run` shows the splash screen and starts the opener,
    :meth:`build` makes the interface when the camera is open,
    :meth:`fail` ends the program, and :meth:`finish` cleans up when the
    application quits.

    Parameters
    ----------
    app : QApplication
        The application, which ends when the window closes or on Ctrl+Q.
    widget : type
        Class of the central widget.
    title : str or None
        Name of the application and title of the window.
    kwargs : dict
        Keyword arguments for *widget*.
    parser : ArgumentParser, optional
        The parser of the command line of the program; the default is
        ``argumentParser`` of *widget*.

    Attributes
    ----------
    problems : list of str
        Messages that end the program; the first is its exit message.
    '''

    def __init__(self, app: QtWidgets.QApplication,
                 widget: type[QtWidgets.QWidget],
                 title: str | None, kwargs: dict,
                 parser: ArgumentParser | None = None) -> None:
        self.app = app
        self.widget = widget
        self.kwargs = kwargs
        self.parser = parser or argumentParser(widget)
        self.problems: list[str] = []
        self.window = QtWidgets.QMainWindow()
        self.window.setWindowTitle(title or '')
        QtWidgets.QShortcut(QtGui.QKeySequence('Ctrl+Q'),
                            self.window).activated.connect(app.quit)
        self.screen = splash(title)
        self.opener = QCameraOpener()
        self.opener.opened.connect(self.build)
        self.opener.failed.connect(lambda why: self.fail(f'Error: {why}'))
        app.aboutToQuit.connect(self.finish)

    def run(self) -> None:
        '''Show the splash screen, start the opener and run the application.

        Returns when the application quits.
        '''
        if not self.choose():
            return
        self.screen.show()
        # macOS shows a splash screen only if it is also raised and
        # activated.  Wayland lets only the compositor activate a window,
        # and Qt warns when an application asks.
        self.screen.raise_()
        if QtGui.QGuiApplication.platformName() != 'wayland':
            self.screen.activateWindow()
        say(self.screen, 'Opening the camera...')
        self.opener.start()
        pg.exec()

    def choose(self) -> bool:
        '''Ask which camera to open, if the command line leaves it open.

        A backend that lists several cameras, and a ``cameraID`` that fits
        more than one of them (or none is given), makes a list to choose
        from.

        Returns
        -------
        bool
            ``False`` if the user cancelled, which ends the program.
        '''
        args, _ = self.parser.parse_known_args()
        found = chooser.choices(chooser._model(args), args.cameraID)
        if not found:
            return True
        names = list(found.values())
        labels = [name if names.count(name) == 1 else f'{name} ({index})'
                  for index, name in found.items()]
        label, ok = QtWidgets.QInputDialog.getItem(
            None, 'Choose a camera', 'Multiple cameras are connected:',
            labels, 0, False)
        if not ok:
            self.fail('No camera was chosen.')
            return False
        self.opener.cameraID = list(found)[labels.index(label)]
        return True

    def build(self, key: str, camera: 'QCamera') -> None:
        '''Make the interface for the open *camera* and show the window.

        Called on the main thread when the opener has the camera.  A widget
        that raises ``ImportError`` (it needs a package that is not
        installed), ``OSError`` (a file that it needs is missing) or
        ``ValueError`` (an argument that it cannot use) ends the program
        with that message.  Any other exception ends it too, with the
        traceback in the log, because an exception in a slot would leave the
        splash screen up and the program hanging.
        '''
        say(self.screen, 'Building the interface...')
        args, _ = self.parser.parse_known_args()
        tree = chooser.make_tree(key, camera, features=args.features).start()
        try:
            central = self.widget(tree, **self.kwargs)
        except (ImportError, OSError, ValueError) as error:
            tree.stop()
            self.fail(f'Error: {error}')
            return
        except Exception as error:
            logger.exception('The interface could not be built')
            tree.stop()
            self.fail(f'Error: {error!r}')
            return
        self.opener.camera = None       # the interface has it now
        self.window.setCentralWidget(central)
        message = getattr(central, 'message', None)
        if message is not None:
            bar = cast(QtWidgets.QStatusBar, self.window.statusBar())
            message.connect(bar.showMessage)
        self.window.show()
        self.screen.finish(self.window)

    def fail(self, message: str) -> None:
        '''End the program with *message*: close the splash screen, quit.'''
        self.problems.append(message)
        self.screen.close()
        self.app.quit()

    def finish(self) -> None:
        '''Clean up as the application quits.

        Stops the opener, which closes a camera that was opened but never
        given to a window (the application quit while the camera was still
        opening), and closes the splash screen.
        '''
        self.opener.stop()
        self.screen.close()


def summary(widget: type) -> str | None:
    '''Return the first paragraph of the docstring of *widget*, on one line.

    Every demo and application starts its class docstring with a summary,
    which ``--help`` shows.  ``None`` if the class has no docstring.
    '''
    doc = inspect.getdoc(widget)
    return ' '.join(doc.split('\n\n')[0].split()) if doc else None


#: The documentation, which the epilog of ``--help`` names.
DOCUMENTATION = 'https://qvideo.readthedocs.io'


def argumentParser(widget: type,
                   examples: Sequence[tuple[str, str]] = ()
                   ) -> ArgumentParser:
    '''Return the parser for the command line of the program of *widget*.

    It describes the program with the summary of the class, has the camera
    options of :func:`~QVideo.cameras.chooser.camera_parser` in groups of
    their own, and ends with examples and the address of the documentation.

    Parameters
    ----------
    widget : type
        Class of the central widget; its docstring describes the program.
    examples : sequence of (str, str)
        Arguments of the program and what they do, for the examples at the
        end.  The camera flags are always shown.
    '''
    examples = (('', 'a simulated camera, with no hardware'),
                ('-c', 'the first OpenCV camera'),
                ('-g 1', 'the second GenICam camera (viva-genicam)'),
                *examples)
    lines = [f'  {what}:\n    %(prog)s {arguments}'.rstrip()
             for arguments, what in examples]
    description = summary(widget)
    parser = ArgumentParser(
        description=textwrap.fill(description, 78) if description else None,
        epilog='examples:\n' + '\n'.join(lines)
        + f'\n\ndocumentation: {DOCUMENTATION}',
        formatter_class=RawDescriptionHelpFormatter)
    return chooser.camera_parser(parser)


def configureLogging(level: str | None) -> None:
    '''Show the log messages of QVideo at *level* and above.

    The ``QVideo`` logger gets the level and, if it has none, a handler that
    writes to the standard error stream, so that ``INFO`` and ``DEBUG``
    messages appear (Python shows only warnings and errors by default).
    ``None`` leaves logging as it is.

    Parameters
    ----------
    level : str or None
        A level name such as ``'DEBUG'``.
    '''
    if level is None:
        return
    logger = logging.getLogger('QVideo')
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(
            '%(levelname)s %(name)s: %(message)s'))
        logger.addHandler(handler)


def launch(widget: type[QtWidgets.QWidget],
           title: str | None = None,
           *, parser: ArgumentParser | None = None,
           **kwargs) -> None:
    '''Show *widget* for a camera chosen on the command line, and run it.

    The camera backend comes from the command-line flags added by
    :func:`~QVideo.cameras.chooser.camera_parser` (a noise camera if there are
    none), which also reads ``--version`` and ``--log-level``.  A splash
    screen appears at once and says what is happening; the camera opens on a
    thread of its own, so that a slow camera never freezes it.  The widget
    then becomes the central widget of the
    :class:`~qtpy.QtWidgets.QMainWindow`, which is how applications embed
    QVideo components, so that sizing and shutdown are exercised in that
    setting.  The window has a status bar that shows the messages of a widget
    with a ``message(str)`` signal, and it closes on Ctrl+Q.  A widget that
    needs an optional package that is not installed ends the program with the
    error message, and so does a camera that cannot be opened: nothing takes
    its place.  Quitting stops every thread that the components own (see
    :ref:`shutting-down`).

    Parameters
    ----------
    widget : type
        Class of the central widget.  It is called with the camera tree as
        its first argument, as :class:`~QVideo.demos.demo.Demo` and
        :class:`~QVideo.qcamcorder.QCamcorder` expect.
    title : str, optional
        Name of the application and title of the window.  The name is also
        where the application keeps what it remembers from one session to
        the next (the directory of its snapshots and the file of its
        recordings); without one, it remembers nothing.
    parser : ArgumentParser, optional
        The parser of the command line of a program that has options of its
        own, made with ``argumentParser`` and extended (see
        :mod:`QVideo.demos.yolodemo`).  Without one, the command line has
        the camera options only.  An option that the parser does not know
        ends the program with a message and the usage, so that a typo or an
        option that has been retired does not run a camera that the user did
        not ask for.
    **kwargs :
        Further keyword arguments for *widget*.

    Examples
    --------
    ::

        from QVideo.lib import launch
        from QVideo.demos import HistogramDemo

        launch(HistogramDemo, 'Histogram Demo')
    '''
    # -h and a bad value end the program here, on the main thread: argparse
    # exits by raising SystemExit, which would only end the opener's thread
    # and leave the splash screen waiting for a camera.
    parser = parser or argumentParser(widget)
    args = parser.parse_args()
    configureLogging(getattr(args, 'log_level', None))
    launcher = _Launcher(pg.mkQApp(title), widget, title, kwargs, parser)
    launcher.run()
    if launcher.problems:
        sys.exit(launcher.problems[0])
