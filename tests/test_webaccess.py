'''Pairing, sessions and the rate limit of the web screen: no server.'''

import threading
import unittest
from unittest.mock import patch

from QVideo.screens.web import _access
from QVideo.screens.web._access import Access, Viewer, deviceName


class TestDeviceName(unittest.TestCase):

    def test_the_kind_of_device_is_named(self) -> None:
        for agent, name in (('Mozilla (iPad; CPU)', 'iPad'),
                            ('Mozilla (iPhone)', 'iPhone'),
                            ('Mozilla (Linux; Android 14)', 'Android'),
                            ('Mozilla (Macintosh)', 'Mac'),
                            ('Mozilla (Windows NT)', 'Windows'),
                            ('Mozilla (X11; Linux)', 'Linux'),
                            ('curl/8', 'browser'), ('', 'browser')):
            self.assertEqual(deviceName(agent), name, agent)


class TestViewer(unittest.TestCase):

    def test_a_new_viewer_has_no_control_and_no_pages(self) -> None:
        viewer = Viewer('a', '10.0.0.7', 'iPad')
        self.assertEqual((viewer.ident, viewer.address, viewer.name),
                         ('a', '10.0.0.7', 'iPad'))
        self.assertEqual(viewer.control, 'none')
        self.assertFalse(viewer.clients)
        self.assertEqual(viewer.deniedAt, 0.)


class TestPairing(unittest.TestCase):

    def setUp(self) -> None:
        self.access = Access()

    def pair(self, address: str = '10.0.0.7'):
        return self.access.join(self.access.secret, address, 'iPad')

    def test_pairing_starts_closed(self) -> None:
        self.assertFalse(self.access.pairing)
        self.assertIsNone(self.pair())

    def test_setPairing_says_whether_it_changed(self) -> None:
        self.assertTrue(self.access.setPairing(True))
        self.assertFalse(self.access.setPairing(True))
        self.assertTrue(self.access.pairing)
        self.assertTrue(self.access.setPairing(False))
        self.assertFalse(self.access.setPairing(False))

    def test_the_right_secret_pairs_a_browser(self) -> None:
        self.access.setPairing(True)
        viewer = self.pair()
        self.assertIsInstance(viewer, Viewer)
        self.assertEqual(viewer.address, '10.0.0.7')
        self.assertIs(self.access.viewerOf(viewer.ident), viewer)

    def test_a_wrong_secret_does_not(self) -> None:
        self.access.setPairing(True)
        self.assertIsNone(self.access.join('nope', '10.0.0.7', 'iPad'))
        self.assertEqual(self.access.viewers(), [])

    def test_one_secret_pairs_one_browser(self) -> None:
        self.access.setPairing(True)
        secret = self.access.secret
        self.assertIsNotNone(self.access.join(secret, 'a', 'iPad'))
        self.assertIsNone(self.access.join(secret, 'b', 'iPad'))
        self.assertNotEqual(self.access.secret, secret)

    def test_closing_changes_the_secret_and_keeps_the_viewers(self) -> None:
        self.access.setPairing(True)
        viewer = self.pair()
        secret = self.access.secret
        self.access.setPairing(False)
        self.assertNotEqual(self.access.secret, secret)
        self.assertIs(self.access.viewerOf(viewer.ident), viewer)

    def test_rotate_changes_the_secret_and_keeps_the_viewers(self) -> None:
        self.access.setPairing(True)
        viewer = self.pair()
        secret = self.access.secret
        self.access.rotate()
        self.assertNotEqual(self.access.secret, secret)
        self.assertIsNone(self.access.join(secret, 'b', 'iPad'))
        self.assertIs(self.access.viewerOf(viewer.ident), viewer)

    def test_a_closed_window_refuses_even_the_right_secret(self) -> None:
        self.assertIsNone(self.pair())


class TestSessions(unittest.TestCase):

    def setUp(self) -> None:
        self.access = Access()
        self.access.setPairing(True)
        self.first = self.access.join(self.access.secret, 'a', 'iPad')
        self.second = self.access.join(self.access.secret, 'b', 'Android')

    def test_no_cookie_is_no_viewer(self) -> None:
        self.assertIsNone(self.access.viewerOf(None))
        self.assertIsNone(self.access.viewerOf(''))
        self.assertIsNone(self.access.viewerOf('unknown'))

    def test_the_viewers_are_listed_as_plain_dicts(self) -> None:
        self.first.clients.add(object())
        listed = {v['id']: v for v in self.access.viewers()}
        self.assertEqual(set(listed), {self.first.ident, self.second.ident})
        entry = listed[self.first.ident]
        self.assertEqual((entry['name'], entry['address']), ('iPad', 'a'))
        self.assertEqual(entry['control'], 'none')
        self.assertTrue(entry['watching'])
        self.assertFalse(listed[self.second.ident]['watching'])

    def test_revoke_one_returns_it_and_keeps_the_other(self) -> None:
        gone = self.access.revoke(self.first.ident)
        self.assertEqual(gone, [self.first])
        self.assertIsNone(self.access.viewerOf(self.first.ident))
        self.assertIs(self.access.viewerOf(self.second.ident), self.second)

    def test_revoke_all_returns_everyone(self) -> None:
        gone = self.access.revoke()
        self.assertEqual(set(gone), {self.first, self.second})
        self.assertEqual(self.access.viewers(), [])

    def test_revoking_an_unknown_browser_returns_nothing(self) -> None:
        self.assertEqual(self.access.revoke('unknown'), [])

    def test_add_pairs_a_viewer_without_the_secret(self) -> None:
        viewer = Viewer('x', 'c', 'Mac')
        self.access.add(viewer)
        self.assertIs(self.access.viewerOf('x'), viewer)


class TestRateLimit(unittest.TestCase):

    def setUp(self) -> None:
        self.access = Access()
        self.access.setPairing(True)

    def wrong(self, address: str, times: int) -> None:
        for _ in range(times):
            self.access.join('nope', address, '')

    def test_a_few_wrong_codes_do_not_block(self) -> None:
        self.wrong('a', _access._ATTEMPTS - 1)
        self.assertFalse(self.access.blocked('a'))

    def test_too_many_wrong_codes_block_that_address_only(self) -> None:
        self.wrong('a', _access._ATTEMPTS)
        self.assertTrue(self.access.blocked('a'))
        self.assertFalse(self.access.blocked('b'))

    def test_the_block_ends_with_the_window(self) -> None:
        self.wrong('a', _access._ATTEMPTS)
        with patch.object(_access.time, 'monotonic',
                          return_value=_access.time.monotonic()
                          + _access._WINDOW + 1):
            self.assertFalse(self.access.blocked('a'))
        self.assertFalse(self.access.blocked('a'))      # forgotten

    def test_a_good_code_is_not_a_failure(self) -> None:
        for _ in range(_access._ATTEMPTS + 2):
            self.access.setPairing(True)
            self.assertIsNotNone(
                self.access.join(self.access.secret, 'a', ''))
        self.assertFalse(self.access.blocked('a'))

    def test_an_address_that_never_failed_is_not_blocked(self) -> None:
        self.assertFalse(self.access.blocked('never'))


class TestBan(unittest.TestCase):

    def setUp(self):
        self.access = Access(required=False)

    def test_a_banned_address_is_turned_away_and_others_are_not(self):
        self.access.ban(['10.0.0.5', '10.0.0.6'])
        self.assertFalse(self.access.allows('10.0.0.5'))
        self.assertTrue(self.access.allows('10.0.0.7'))
        self.assertEqual(self.access.banned, ['10.0.0.5', '10.0.0.6'])

    def test_unban_says_whether_there_was_anyone(self):
        self.assertFalse(self.access.unban())
        self.access.ban(['10.0.0.5'])
        self.assertTrue(self.access.unban())
        self.assertTrue(self.access.allows('10.0.0.5'))

    def test_closing_the_pairing_window_ends_it(self):
        self.access.setPairing(True)
        self.access.ban(['10.0.0.5'])
        self.access.rotate()                # a new secret does not
        self.assertFalse(self.access.allows('10.0.0.5'))
        self.access.setPairing(False)
        self.assertTrue(self.access.allows('10.0.0.5'))


class TestThreads(unittest.TestCase):

    def test_a_secret_pairs_exactly_one_of_many_threads(self) -> None:
        access = Access()
        access.setPairing(True)
        secret = access.secret
        winners = []
        barrier = threading.Barrier(8)

        def knock(n: int) -> None:
            barrier.wait()
            viewer = access.join(secret, str(n), '')
            if viewer is not None:
                winners.append(viewer)

        threads = [threading.Thread(target=knock, args=(n,))
                   for n in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(winners), 1)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
