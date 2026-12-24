'''A window that shows the QR code that lets a tablet watch the video.'''
from __future__ import annotations

from qtpy import QtCore, QtGui, QtWidgets

from QVideo.screens.web import QWebScreen
from QVideo.widgets.qwebsharepanel import QWebSharePanel


__all__ = ['QWebShareDialog']


class QWebShareDialog(QtWidgets.QDialog):

    '''A :class:`~QVideo.widgets.qwebsharepanel.QWebSharePanel` in a window of
    its own.

    A tablet can pair while the window is open.  Closing it changes the code,
    and lets the addresses that were blocked come back.

    The window is not modal: the instrument stays usable while it is open.
    A program shows it from a button, a menu item or a shortcut with
    :meth:`toggle`.

    Parameters
    ----------
    web : QWebScreen
        The web screen to watch.  It must be started before the window
        is shown.
    parent : QWidget, optional
        The window that this one belongs to.

    Attributes
    ----------
    panel : QWebSharePanel
        What the window shows.
    '''

    def __init__(self, web: QWebScreen,
                 parent: QtWidgets.QWidget | None = None) -> None:
        super().__init__(parent)
        self.web = web
        self.setWindowTitle('Watch on a tablet')
        self.panel = QWebSharePanel(web)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        # The window is as tall as its contents need: with wrapped text the
        # layout otherwise lets it shrink until widgets overlap.
        layout.setSizeConstraint(
            QtWidgets.QLayout.SizeConstraint.SetFixedSize)
        layout.addWidget(self.panel)

    @QtCore.Slot()
    def toggle(self) -> None:
        '''Show the window, or close it if it is showing.'''
        if self.isVisible():
            self.close()
        else:
            self.show()
            self.raise_()

    def hideEvent(self, event: QtGui.QHideEvent) -> None:
        '''Let the blocked addresses come back, unless minimized.'''
        if not event.spontaneous():
            self.web.unblock()
        super().hideEvent(event)


if __name__ == '__main__':  # pragma: no cover
    import sys
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(
        sys.argv)
    web = QWebScreen(port=0).start()
    dialog = QWebShareDialog(web)
    dialog.show()
    app.exec()
    web.stop()
