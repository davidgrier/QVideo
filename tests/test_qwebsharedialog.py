'''Unit tests for QWebShareDialog: the panel in a window of its own.'''
import unittest

from qtpy import QtWidgets

from QVideo.screens.web import QWebScreen
from QVideo.widgets.qwebsharedialog import QWebShareDialog


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestDialog(unittest.TestCase):

    def make(self, **kwargs):
        self.web = QWebScreen(host='127.0.0.1', port=8099, **kwargs)
        self.dialog = QWebShareDialog(self.web)
        self.addCleanup(self.dialog.deleteLater)

    def test_toggle_opens_pairing_and_ends_it(self):
        self.make()
        self.dialog.toggle()
        self.assertTrue(self.dialog.isVisible())
        self.assertTrue(self.web.pairing)
        self.dialog.toggle()
        self.assertFalse(self.dialog.isVisible())
        self.assertFalse(self.web.pairing)

    def test_a_window_that_opens_again_lists_nobody_as_blocked(self):
        self.make(access=False)
        self.dialog.show()
        self.web._access.ban(['10.0.0.5'])
        self.web.viewersChanged.emit()
        self.assertEqual(self.dialog.panel.viewers.count(), 1)
        self.dialog.close()
        self.dialog.show()
        self.assertEqual(self.dialog.panel.viewers.count(), 0)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
