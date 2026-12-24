'''Unit tests for QWebSharePanel.'''
import unittest
from unittest.mock import patch

from qtpy import QtWidgets

from QVideo.cameras.Noise import QNoiseCamera

from QVideo.screens.web import _qrcode
from QVideo.screens.web import QWebScreen
from QVideo.screens.web._access import Viewer
from QVideo.widgets.qwebsharepanel import QWebSharePanel

try:
    import segno
except ImportError:                     # pragma: no cover
    segno = None


app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestPanel(unittest.TestCase):

    '''The panel needs no running server: the web screen is only a model.'''

    def setUp(self):
        self.web = QWebScreen(host='127.0.0.1', port=8099)
        self.panel = QWebSharePanel(self.web)
        self.addCleanup(self.panel.deleteLater)

    def test_showing_opens_pairing_and_closing_ends_it(self):
        self.assertFalse(self.web.pairing)
        self.panel.show()
        self.assertTrue(self.web.pairing)
        self.panel.close()
        self.assertFalse(self.web.pairing)

    def test_closing_changes_the_code(self):
        self.panel.show()
        shown = self.panel.address.text()
        self.assertEqual(shown, self.web.pairingUrl)
        self.panel.close()
        self.assertNotEqual(self.panel.address.text(), shown)

    def test_a_new_code_is_shown(self):
        self.panel.show()
        shown = self.panel.address.text()
        self.panel.newCodeButton.click()
        self.assertNotEqual(self.panel.address.text(), shown)
        self.assertEqual(self.panel.address.text(), self.web.pairingUrl)

    @unittest.skipIf(segno is None, 'segno not installed')
    def test_the_code_is_a_picture(self):
        self.panel.show()
        pixmap = self.panel.code.pixmap()
        self.assertFalse(pixmap.isNull())
        self.assertEqual(pixmap.width(), pixmap.height())

    def test_without_segno_the_address_is_still_shown(self):
        with patch.dict('sys.modules', {'segno': None}):
            self.panel.show()
        self.assertIn('segno', self.panel.code.text())
        self.assertEqual(self.panel.address.text(), self.web.pairingUrl)

    def test_the_viewers_are_listed_and_can_be_disconnected(self):
        viewer = Viewer('abc', '10.0.0.7', 'Mozilla (iPad)')
        self.web._access.add(viewer)
        self.web.viewersChanged.emit()
        self.assertEqual(self.panel.viewers.count(), 1)
        self.assertIn('iPad', self.panel.viewers.item(1 - 1).text())
        self.assertFalse(self.panel.disconnectButton.isEnabled())
        self.assertTrue(self.panel.disconnectAllButton.isEnabled())
        self.panel.viewers.setCurrentRow(0)
        self.assertTrue(self.panel.disconnectButton.isEnabled())
        self.panel.disconnectButton.click()
        self.assertEqual(self.web.viewers, [])
        self.assertEqual(self.panel.viewers.count(), 0)
        self.assertFalse(self.panel.disconnectAllButton.isEnabled())

    def test_disconnect_all_removes_every_viewer(self):
        for name in 'ab':
            self.web._access.add(Viewer(name, '10.0.0.7', 'iPad'))
        self.web.viewersChanged.emit()
        self.assertEqual(self.panel.viewers.count(), 2)
        self.panel.disconnectAllButton.click()
        self.assertEqual(self.web.viewers, [])
        self.assertEqual(self.panel.viewers.count(), 0)


class TestWithoutPairing(unittest.TestCase):

    '''One code for a group.'''

    def setUp(self):
        self.web = QWebScreen(port=0, access=False)
        self.panel = QWebSharePanel(self.web)
        self.panel.show()
        self.addCleanup(self.panel.close)

    def test_it_shows_the_address_and_nothing_about_pairing(self):
        self.assertEqual(self.panel.address.text(), self.web.url)
        self.assertNotIn('pair', self.panel.hint.text())
        self.assertFalse(self.panel.takeBackButton.isVisible())
        self.assertFalse(self.panel.newCodeButton.isVisible())

    @staticmethod
    def viewer(address, blocked=False):
        return dict(id=address, name='iPad', address=address, since=1.,
                    watching=not blocked, control='none', blocked=blocked)

    def test_it_lists_who_is_connected_and_disconnects_them(self):
        with patch.object(QWebScreen, 'viewers',
                          [self.viewer('10.0.0.5'), self.viewer('10.0.0.6')]):
            self.web.viewersChanged.emit()
            self.assertTrue(self.panel.paired.isVisible())
            self.assertEqual(self.panel.viewers.count(), 2)
            self.assertFalse(self.panel.disconnectButton.isEnabled())
            self.panel.viewers.setCurrentRow(1)
            self.assertTrue(self.panel.disconnectButton.isEnabled())
            self.assertTrue(self.panel.disconnectAllButton.isEnabled())
            with patch.object(self.web, 'revoke') as revoke:
                self.panel.disconnectButton.click()
                revoke.assert_called_once_with('10.0.0.6')
                revoke.reset_mock()
                self.panel.disconnectAllButton.click()
                revoke.assert_called_once_with()

    def test_a_blocked_address_is_shown_and_can_be_allowed_again(self):
        with patch.object(QWebScreen, 'viewers',
                          [self.viewer('10.0.0.5', blocked=True)]):
            self.web.viewersChanged.emit()
            self.assertIn('blocked', self.panel.viewers.item(0).text())
            self.panel.viewers.setCurrentRow(0)    # cannot be selected
            self.assertFalse(self.panel.disconnectButton.isEnabled())
            self.assertFalse(self.panel.disconnectAllButton.isEnabled())
            self.assertTrue(self.panel.allowButton.isEnabled())
            with patch.object(self.web, 'unblock') as unblock:
                self.panel.allowButton.click()
                unblock.assert_called_once_with()

    def test_the_blocked_stay_blocked_when_the_panel_is_hidden(self):
        self.web._access.ban(['10.0.0.5'])
        self.panel.hide()               # another tab
        self.panel.show()
        self.web.viewersChanged.emit()
        self.assertEqual(self.panel.viewers.count(), 1)

    def test_it_counts_who_watches(self):
        self.assertTrue(self.panel.count.isVisible())
        self.assertEqual(self.panel.count.text(), '0 watching')
        self.web.clientsChanged.emit(12)
        self.assertEqual(self.panel.count.text(), '12 watching')


class TestControlPrompt(unittest.TestCase):

    '''The operator answers a browser that asks to control the camera.'''

    def setUp(self):
        self.camera = QNoiseCamera()
        self.addCleanup(self.camera.close)
        self.web = QWebScreen(host='127.0.0.1', port=8099,
                              camera=self.camera, controlOverHttp=True)
        self.panel = QWebSharePanel(self.web)
        self.addCleanup(self.panel.deleteLater)
        self.viewer = Viewer('abc', '10.0.0.7', 'Mozilla (iPad)')
        self.web._access.add(self.viewer)

    def ask(self):
        self.viewer.control = 'requested'
        self.web.controlRequested.emit('abc')
        app.processEvents()
        return self.panel._prompts.get('abc')

    @staticmethod
    def press(box, text):
        (button,) = [b for b in box.buttons() if b.text() == text]
        button.click()

    def test_a_request_raises_a_prompt_that_names_the_browser(self):
        box = self.ask()
        self.assertTrue(box.isVisible())
        self.assertIn('iPad', box.text())
        self.assertIn('10.0.0.7', box.text())
        self.assertIn('blacklevel', box.informativeText())
        box.close()

    def test_allow_grants_control(self):
        box = self.ask()
        self.press(box, 'Allow')
        self.assertEqual(self.web.controller, 'abc')
        self.assertNotIn('abc', self.panel._prompts)

    def test_deny_refuses_control(self):
        box = self.ask()
        self.press(box, 'Deny')
        self.assertIsNone(self.web.controller)
        self.assertEqual(self.viewer.control, 'none')
        self.assertGreater(self.viewer.deniedAt, 0)

    def test_closing_the_prompt_is_a_refusal(self):
        box = self.ask()
        box.close()
        self.assertEqual(self.viewer.control, 'none')
        self.assertIsNone(self.web.controller)

    def test_a_request_that_is_withdrawn_closes_the_prompt(self):
        box = self.ask()
        self.viewer.control = 'none'            # the page gave up
        self.web.viewersChanged.emit()
        self.assertNotIn('abc', self.panel._prompts)
        self.assertFalse(box.isVisible())

    def test_the_prompt_does_not_need_the_panel_to_show(self):
        self.assertFalse(self.panel.isVisible())
        box = self.ask()
        self.assertTrue(box.isVisible())
        box.close()

    def test_a_second_request_does_not_stack_prompts(self):
        box = self.ask()
        self.web.controlRequested.emit('abc')
        self.assertIs(self.panel._prompts['abc'], box)
        box.close()

    def test_the_list_says_who_wants_and_who_has_control(self):
        self.viewer.control = 'requested'
        self.web.viewersChanged.emit()
        self.assertIn('wants control', self.panel.viewers.item(0).text())
        self.viewer.control = 'granted'
        self.web.viewersChanged.emit()
        self.assertIn('controls', self.panel.viewers.item(0).text())

    def test_the_operator_can_take_control_back(self):
        self.viewer.control = 'granted'
        self.web.viewersChanged.emit()
        self.assertTrue(self.panel.takeBackButton.isEnabled())
        self.panel.takeBackButton.click()
        self.assertEqual(self.viewer.control, 'none')

    def test_the_window_says_what_a_tablet_may_do(self):
        self.assertIn('blacklevel', self.panel.controlNote.text())
        self.web.controlOverHttp = False
        other = QWebSharePanel(self.web)
        self.addCleanup(other.deleteLater)
        self.assertIn('https', other.controlNote.text())
        self.assertIn('View only', other.controlNote.text())

    def test_the_button_is_for_a_browser_that_has_control(self):
        self.web.viewersChanged.emit()
        self.assertFalse(self.panel.takeBackButton.isEnabled())

    def test_the_operator_reads_what_the_fingers_can_do(self):
        web = QWebScreen(host='127.0.0.1', port=8099, touch='drag a trap',
                         controlOverHttp=True)
        web._access.add(Viewer('abc', '10.0.0.7', 'Mozilla (iPad)'))
        panel = QWebSharePanel(web)
        self.addCleanup(panel.deleteLater)
        self.assertIn('drag a trap', panel.controlNote.text())
        web.controlRequested.emit('abc')
        box = panel._prompts['abc']
        self.assertIn('able to drag a trap.', box.informativeText())
        box.close()

    def test_without_a_camera_the_window_says_nothing_about_control(self):
        panel = QWebSharePanel(QWebScreen(port=8099))
        self.addCleanup(panel.deleteLater)
        self.assertTrue(panel.controlNote.isHidden())


@unittest.skipIf(segno is None, 'segno not installed')
class TestQrcode(unittest.TestCase):

    def test_the_matrix_is_square(self):
        modules = _qrcode.matrix('http://10.0.0.1:8080/join/abc')
        self.assertTrue(all(len(row) == len(modules) for row in modules))
        self.assertTrue(any(any(row) for row in modules))

    def test_the_terminal_text_has_lines(self):
        self.assertGreater(len(_qrcode.terminal('x').splitlines()), 5)

    def test_without_segno_it_says_what_to_install(self):
        with patch.dict('sys.modules', {'segno': None}):
            with self.assertRaisesRegex(ImportError, r'QVideo\[stream\]'):
                _qrcode.matrix('x')


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
