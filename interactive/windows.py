'''Window front end: live view and pictures for a script or an IDE.

The counterpart of :mod:`QVideo.interactive.widgets` where there is no
notebook.  A script has no event loop, so each function here runs one until
its window is closed, and then the script goes on.  The camera stays open and
keeps its settings, so the script can go on reading it.
'''
import contextlib
import logging
import signal
import sys
import threading
import time
from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING

from qtpy import QtCore, QtGui, QtWidgets
import numpy as np

from QVideo.cameras import chooser
from QVideo.interactive._display import Displayable, eightBits
from QVideo.lib._qapp import ensure_qapp
from QVideo.lib.imageops import AutoLevels
from QVideo.lib.qfilterpipeline import QFilterPipeline
from QVideo.screens import QVideoScreen

if TYPE_CHECKING:
    from QVideo.lib.qcamera import QCamera
    from QVideo.lib.qcameratree import QCameraTree
    from QVideo.lib.videotypes import Image


logger = logging.getLogger(__name__)

__all__ = ['LiveWindow', 'live_view', 'show']

#: How often Python gets to see an interrupt while a window is idle [ms].
_WAKE_MS = 200

#: How long macOS takes to animate the closing of a window, with a margin:
#: 0.1 s was too short and 0.3 s was enough [s].
_CLOSING = 0.5

#: Settings of a tree that stay, whatever the script had.  Without this one a
#: GenICam camera locks its frame rate, and the controls could not change it.
_TREE_DECIDES = ('AcquisitionFrameRateEnable',)


def _settle() -> None:
    '''Let the display take a closed window away.

    macOS animates the closing while events are handled, and a script
    handles none when its window is closed: the window would stay there,
    frozen.
    '''
    mac = QtGui.QGuiApplication.platformName() == 'cocoa'
    end = time.monotonic() + (_CLOSING if mac else 0.05)
    while time.monotonic() < end:
        QtCore.QCoreApplication.processEvents()
        time.sleep(0.005)


def _keepResponsive() -> None:
    '''Have IPython in a terminal handle events while it waits for input.

    Otherwise nothing does after the window is closed, and the system
    reports a program that does not respond.  This is what ``%gui qt`` does.
    A choice that the user has made is left alone.
    '''
    ipython = sys.modules.get('IPython')
    shell = ipython.get_ipython() if ipython else None
    if (shell is None or getattr(shell, 'kernel', None) is not None
            or getattr(shell, 'active_eventloop', None) is not None):
        return
    try:
        with contextlib.redirect_stdout(None):      # it says what it did
            shell.enable_gui('qt')
    except Exception as error:      # the window has done its work without it
        logger.debug(f'IPython does not handle the events of Qt: {error}')


class LiveWindow:
    '''Handle for a live view that ran in a window.

    The window has been closed by the time that a script gets the handle.  It
    has the ``stop()`` of the notebook's ``LiveView``, so that a script and a
    notebook can have the same lines.
    '''

    def stop(self) -> None:
        '''Do nothing: the window is closed.'''


class _Window(QtWidgets.QWidget):

    '''A window that a script waits for.'''

    closed = QtCore.Signal()

    def __init__(self, title: str, screen: QVideoScreen,
                 *others: QtWidgets.QWidget) -> None:
        super().__init__()
        # Closing the last window of an application quits it, and Qt then
        # refuses to run the event loop of the next window.
        self.setAttribute(QtCore.Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowTitle(title)
        self.screen = screen
        self._shape: tuple[int, ...] = ()
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.addWidget(screen, 1)
        for widget in others:
            layout.addWidget(widget)
        for keys in ('Ctrl+W', 'Ctrl+Q'):
            QtWidgets.QShortcut(QtGui.QKeySequence(keys),
                                self).activated.connect(self.close)
        screen.newFrame.connect(self._fit)

    @QtCore.Slot(np.ndarray, object)
    def _fit(self, image: 'Image', _info: object) -> None:
        '''Follow a filter whose result has another shape than the frame.'''
        if image.shape[:2] != self._shape:
            self._shape = image.shape[:2]
            height, width = self._shape
            self.screen.updateShape(QtCore.QSize(width, height))

    @QtCore.Slot()
    def _wake(self) -> None:
        '''Run some Python, which is when it handles an interrupt.'''

    def closeEvent(self, event: QtGui.QCloseEvent) -> None:
        super().closeEvent(event)
        self.closed.emit()

    def wait(self) -> None:
        '''Show the window and return when it is closed.

        Raises
        ------
        KeyboardInterrupt
            If the user interrupted the program (Ctrl+C, or the stop button
            of an IDE).  The window is closed first.
        '''
        loop = QtCore.QEventLoop()
        self.closed.connect(loop.quit)
        timer = QtCore.QTimer(self)
        timer.timeout.connect(self._wake)
        timer.start(_WAKE_MS)
        interrupted = []

        def interrupt(*_) -> None:
            interrupted.append(True)
            self.close()

        main = threading.current_thread() is threading.main_thread()
        previous = signal.signal(signal.SIGINT, interrupt) if main else None
        try:
            self.show()
            self.raise_()       # a script starts behind its IDE on macOS
            if QtGui.QGuiApplication.platformName() != 'wayland':
                self.activateWindow()
            loop.exec()
        finally:
            if main:
                signal.signal(signal.SIGINT, previous or signal.SIG_DFL)
            timer.stop()
            _settle()
            _keepResponsive()
        if interrupted:
            raise KeyboardInterrupt


def _makeTree(key: str, camera: 'QCamera') -> 'QCameraTree':
    '''Return the controls of *camera*, with the settings that it has.

    Some trees start by applying settings of their own.  They suit a new
    application, but a script has perhaps chosen others.  Those of
    :data:`_TREE_DECIDES` stay, because the controls need them.
    '''
    names = getattr(chooser.tree_class(key), '_DEFAULT_SETTINGS', ())
    before = camera.state(names)
    tree = chooser.make_tree(key, camera)
    after = camera.state(before)
    # Backwards, to undo what the tree did: it sets the gamma and then turns
    # it off, and while it is off the camera refuses to change it.
    changed = {name: before[name] for name in reversed(before)
               if after.get(name) != before[name]
               and name not in _TREE_DECIDES}
    if changed:
        camera.settings = changed
        # The tree shows what the camera has, even if it refused a value.
        camera.propertiesChanged.emit(camera.state(changed))
    return tree


def live_view(key: str, camera: 'QCamera',
              filters: Iterable[Callable] = (),
              fps: float = 30.) -> list[Callable]:
    '''Show live video beside the controls of *camera*, until it is closed.

    Parameters
    ----------
    key : str
        Key of the backend of *camera* in the table of backends.
    camera : QCamera
        The open camera.  It is open afterwards too, unless it was lost.
    filters : iterable of callable
        What to apply to every frame, in order, in a thread of its own.
    fps : float
        The highest rate of the display in frames per second.

    Returns
    -------
    list of callable
        The filters that still work.  One that raises is reported, with the
        traceback, and removed.
    '''
    last = Displayable()
    tree = _makeTree(key, camera)
    tree.source.keepOpen = True
    pipeline = QFilterPipeline(tree.source, [*filters, last])
    screen = QVideoScreen(framerate=fps)
    screen.source = pipeline
    window = _Window(f'{camera.name}: close the window to go on',
                     screen, tree)
    try:
        tree.start()
        window.wait()
        if camera.isOpen():
            tree.flush()        # the last move of a slider
    finally:
        # The camera first: nothing may arrive at a pipeline that is gone.
        tree.stop()
        pipeline.stop()
        screen.source = None
        pipeline.upstream = None
        window.deleteLater()
    return [f for f in pipeline.filters if f is not last]


def show(image: 'Image', contrast: 'str | tuple[float, float]' = 'auto',
         levels: 'tuple[float, float] | None' = None) -> None:
    '''Show one image in a window, until it is closed.

    Parameters
    ----------
    image : Image
        Gray or RGB image.
    contrast : str or tuple
        How a ``uint16`` image is scaled to the display: ``'auto'``,
        ``'camera'``, ``'full'`` or ``(black, white)``, as in the notebook.
    levels : tuple[float, float], optional
        The black and white of the camera's pixels, for ``'camera'``.

    Raises
    ------
    ValueError
        If *contrast* is not one of these, or *image* is not an image.
    '''
    picture = eightBits(image, contrast, levels, AutoLevels((1., 99.)))
    ensure_qapp()
    screen = QVideoScreen()
    window = _Window('Image: close the window to go on', screen)
    screen.setImage(picture)
    try:
        window.wait()
    finally:
        window.deleteLater()
