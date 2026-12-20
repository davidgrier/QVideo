'''The web server on its own: routes, pairing and lifecycle, without Qt.'''

import asyncio
import json
import struct
import unittest

import numpy as np

from QVideo.lib.videotypes import FrameInfo
from QVideo.screens.web._access import Access
from QVideo.screens.web._broker import Broker
from QVideo.screens.web._frames import Encoder, Newest
from QVideo.screens.web._server import Hub, Server

try:
    import aiohttp
except ImportError:                     # pragma: no cover
    aiohttp = None


@unittest.skipIf(aiohttp is None, 'aiohttp not installed')
class ServerCase(unittest.TestCase):

    required = True

    def setUp(self) -> None:
        self.access = Access(self.required)
        self.hub = Hub()
        self.events: list = []
        self.broker = Broker(self.access, self.hub, lambda: False,
                             lambda: None, lambda ident: None)
        self.newest = Newest()
        self.server = Server(
            self.access, self.broker, self.hub, Encoder(), self.newest,
            lambda: False,
            lambda n: self.events.append(('clients', n)),
            lambda: self.events.append(('viewers',)),
            lambda: self.events.append(('code',)))
        self.server.host = '127.0.0.1'
        self.server.port = 0
        self.server.start()
        self.addCleanup(self.server.stop)
        self.base = f'http://127.0.0.1:{self.server.port}'

    def get(self, path: str, **kwargs):
        '''Return (status, headers, text) of a GET, without redirects.'''
        async def run():
            async with aiohttp.ClientSession() as session:
                async with session.get(self.base + path,
                                       allow_redirects=False,
                                       **kwargs) as reply:
                    return reply.status, reply.headers, await reply.text()
        return asyncio.run(run())


class TestLifecycle(ServerCase):

    def test_it_runs_on_the_port_that_it_was_given(self) -> None:
        self.assertTrue(self.server.isRunning())
        self.assertGreater(self.server.port, 0)

    def test_starting_twice_changes_nothing(self) -> None:
        port = self.server.port
        self.server.start()
        self.assertEqual(self.server.port, port)

    def test_stop_is_safe_to_repeat(self) -> None:
        self.server.stop()
        self.server.stop()
        self.assertFalse(self.server.isRunning())
        self.assertIsNone(self.hub.loop)

    def test_a_taken_port_is_an_error_without_fallback(self) -> None:
        other = self.make()
        other.port = self.server.port
        with self.assertRaises(OSError):
            other.start()
        self.assertFalse(other.isRunning())

    def test_a_taken_port_gives_way_with_fallback(self) -> None:
        other = self.make()
        other.port = self.server.port
        other.start(fallback=True)
        self.addCleanup(other.stop)
        self.assertNotEqual(other.port, self.server.port)

    def make(self) -> Server:
        access = Access(True)
        hub = Hub()
        server = Server(access, Broker(access, hub, lambda: False,
                                       lambda: None, lambda i: None),
                        hub, Encoder(), Newest(), lambda: False,
                        lambda n: None, lambda: None, lambda: None)
        server.host = '127.0.0.1'
        return server


class TestPairedRoutes(ServerCase):

    def test_an_unpaired_browser_is_refused_the_page(self) -> None:
        status, _, _ = self.get('/')
        self.assertEqual(status, 401)
        self.assertEqual(self.get('/session')[0], 401)

    def test_the_right_code_pairs_and_sets_a_cookie(self) -> None:
        self.access.setPairing(True)
        status, headers, _ = self.get(f'/join/{self.access.secret}')
        self.assertEqual(status, 302)
        self.assertEqual(headers['Location'], '/')
        cookie = headers['Set-Cookie']
        self.assertIn('qvideo=', cookie)
        self.assertIn('HttpOnly', cookie)
        self.assertNotIn('Secure', cookie)          # plain http
        self.assertIn(('viewers',), self.events)
        self.assertIn(('code',), self.events)

    def test_the_cookie_opens_the_page(self) -> None:
        self.access.setPairing(True)
        _, headers, _ = self.get(f'/join/{self.access.secret}')
        token = headers['Set-Cookie'].split('qvideo=')[1].split(';')[0]
        status, _, text = self.get('/', cookies={'qvideo': token})
        self.assertEqual(status, 200)
        self.assertIn('<html', text.lower())
        self.assertEqual(
            self.get('/session', cookies={'qvideo': token})[0], 200)

    def test_a_wrong_code_is_refused_and_counted(self) -> None:
        self.access.setPairing(True)
        self.assertEqual(self.get('/join/wrong')[0], 403)
        self.assertIsNone(self.access.viewerOf('wrong'))

    def test_too_many_wrong_codes_are_blocked(self) -> None:
        self.access.setPairing(True)
        statuses = [self.get('/join/wrong')[0] for _ in range(7)]
        self.assertEqual(statuses[0], 403)
        self.assertEqual(statuses[-1], 429)

    def test_a_closed_window_refuses_the_right_code(self) -> None:
        self.assertEqual(
            self.get(f'/join/{self.access.secret}')[0], 403)

    def test_the_socket_needs_a_pairing(self) -> None:
        self.assertEqual(self.get('/ws')[0], 401)

    def test_pages_are_not_cached(self) -> None:
        _, headers, _ = self.get('/')
        self.assertEqual(headers['Cache-Control'], 'no-store')


class TestOpenServer(ServerCase):

    required = False

    def test_without_pairing_anybody_sees_the_page(self) -> None:
        self.assertEqual(self.get('/')[0], 200)
        self.assertEqual(self.get('/session')[0], 200)


class TestFrames(ServerCase):

    required = False

    def watch(self, frames: int):
        '''Connect a page, send frames, return the messages it gets.'''
        got: list = []

        async def run() -> None:
            async with aiohttp.ClientSession() as session:
                async with session.ws_connect(self.base + '/ws') as ws:
                    for _ in range(100):
                        if self.hub.clients:
                            break
                        await asyncio.sleep(0.01)
                    for n in range(frames):
                        self.server.offer(
                            np.full((8, 8), 50 + n, np.uint8),
                            FrameInfo(n, float(n)))
                        got.append(await asyncio.wait_for(
                            ws.receive_bytes(), 3))
        asyncio.run(run())
        return got

    def test_a_page_gets_the_frames_with_their_headers(self) -> None:
        got = self.watch(3)
        (length,) = struct.unpack('>I', got[0][:4])
        header = json.loads(got[0][4:4 + length])
        self.assertEqual((header['width'], header['height']), (8, 8))
        indices = [json.loads(m[4:4 + struct.unpack('>I', m[:4])[0]])['index']
                   for m in got]
        self.assertEqual(indices, sorted(indices))

    def test_clients_are_counted_as_they_come_and_go(self) -> None:
        self.watch(1)
        deadline = 100
        while ('clients', 0) not in self.events and deadline:
            asyncio.run(asyncio.sleep(0.02))
            deadline -= 1
        counts = [e[1] for e in self.events if e[0] == 'clients']
        self.assertEqual(counts[0], 1)
        self.assertEqual(counts[-1], 0)

    def test_nothing_is_kept_while_nobody_watches(self) -> None:
        self.server.offer(np.zeros((8, 8), np.uint8))
        self.assertIsNone(self.newest.take())


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
