'''The broker of the web screen: control policy and the camera's traffic.

No server and no ``aiohttp``: the pages are a recording hub.
'''

import asyncio
import json
import unittest
from unittest.mock import patch

from QVideo.lib.qcamera import PropertySpec
from QVideo.screens.web import _broker
from QVideo.screens.web._access import Access, Viewer
from QVideo.screens.web._broker import Broker
from QVideo.screens.web._server import Hub


class _Signal:
    '''Records what a camera emits.'''

    def __init__(self) -> None:
        self.sent: list = []

    def emit(self, values) -> None:
        self.sent.append(values)


class _Camera:
    '''A camera with a gain and an exposure, and nothing else.'''

    def __init__(self) -> None:
        self.values = {'gain': 1., 'exposure': 10.}
        self.properties = {
            name: PropertySpec(
                lambda n=name: self.values[n],
                lambda v, n=name: self.values.__setitem__(n, v),
                float, minimum=0., maximum=100.)
            for name in self.values}
        self.propertiesChanged = _Signal()

    def set(self, name, value) -> None:
        self.values[name] = value

    def snapshot(self, names) -> dict:
        return {name: self.values[name] for name in names}


class _Hub(Hub):
    '''A hub that records the notes and runs a call at once.'''

    def __init__(self) -> None:
        super().__init__()
        self.notes: list[tuple[str, dict]] = []

    def inLoop(self, call) -> None:
        call()

    def tellViewer(self, viewer, note) -> None:
        self.notes.append((viewer.ident, note))

    def tellAll(self, note) -> None:
        self.notes.append(('*', note))

    def last(self, kind: str) -> dict:
        return next(n for _, n in reversed(self.notes) if n['type'] == kind)


class _Client:
    '''A page that keeps what it is told.'''

    def __init__(self, viewer) -> None:
        self.viewer = viewer
        self.told: list[dict] = []

    def tell(self, text: str) -> None:
        self.told.append(json.loads(text))


class BrokerCase(unittest.TestCase):

    def setUp(self) -> None:
        self.access = Access()
        self.hub = _Hub()
        self.changed = 0
        self.requests: list[str] = []
        self.secure = True
        self.broker = Broker(self.access, self.hub, lambda: self.secure,
                             self.onViewers, self.requests.append)
        self.camera = _Camera()
        self.broker.camera = self.camera
        self.viewer = Viewer('a', '10.0.0.7', 'iPad')
        self.other = Viewer('b', '10.0.0.8', 'Android')
        self.access.add(self.viewer)
        self.access.add(self.other)

    def onViewers(self) -> None:
        self.changed += 1


class TestState(BrokerCase):

    def test_control_is_available_with_a_camera_a_pairing_and_https(
            self) -> None:
        self.assertEqual(self.broker.state(), (True, ''))

    def test_each_reason_is_named(self) -> None:
        self.broker.camera = None
        self.assertIn('nothing to control', self.broker.state()[1])
        self.broker.camera = self.camera
        self.broker.properties = ()
        self.assertIn('nothing to control', self.broker.state()[1])
        self.broker.properties = None
        self.broker.lost = 'unplugged'
        self.assertIn('lost', self.broker.state()[1])
        self.broker.lost = None
        self.broker.required = False
        self.assertIn('pairing is off', self.broker.state()[1])
        self.broker.required = True
        self.secure = False
        self.assertIn('https', self.broker.state()[1])

    def test_a_program_that_trusts_its_network_may_use_http(self) -> None:
        self.secure = False
        self.broker.overHttp = True
        self.assertTrue(self.broker.state()[0])

    def test_only_the_named_properties_are_exposed(self) -> None:
        self.broker.properties = ['gain']
        self.assertEqual(self.broker.exposed(), ['gain'])
        self.broker.properties = ['gain', 'nothing']
        self.assertEqual(self.broker.exposed(), ['gain'])


class TestPolicy(BrokerCase):

    def test_a_request_is_passed_to_the_operator(self) -> None:
        self.broker.request(self.viewer)
        self.assertEqual(self.viewer.control, 'requested')
        self.assertEqual(self.requests, ['a'])
        self.assertEqual(self.hub.last('control')['state'], 'requested')

    def test_asking_twice_asks_the_operator_once(self) -> None:
        self.broker.request(self.viewer)
        self.broker.request(self.viewer)
        self.assertEqual(self.requests, ['a'])

    def test_a_request_is_not_taken_when_control_is_not_available(
            self) -> None:
        self.secure = False
        self.broker.request(self.viewer)
        self.assertEqual(self.viewer.control, 'none')
        self.assertEqual(self.requests, [])
        note = self.hub.last('control')
        self.assertFalse(note['available'])
        self.assertEqual(note['state'], 'none')

    def test_grant_gives_control_to_one_and_takes_it_from_another(
            self) -> None:
        self.assertTrue(self.broker.grant('a'))
        self.assertEqual(self.broker.controller(), 'a')
        self.assertTrue(self.broker.grant('b'))
        self.assertEqual(self.broker.controller(), 'b')
        self.assertEqual(self.viewer.control, 'none')
        states = [(i, n['state']) for i, n in self.hub.notes
                  if n['type'] == 'control']
        self.assertIn(('a', 'revoked'), states)
        self.assertIn(('b', 'granted'), states)

    def test_grant_refuses_an_unknown_browser(self) -> None:
        self.assertFalse(self.broker.grant('nobody'))
        self.assertIsNone(self.broker.controller())

    def test_grant_refuses_when_control_is_not_available(self) -> None:
        self.broker.lost = 'gone'
        self.assertFalse(self.broker.grant('a'))

    def test_deny_refuses_and_makes_the_browser_wait(self) -> None:
        self.broker.request(self.viewer)
        self.broker.deny('a')
        self.assertEqual(self.viewer.control, 'none')
        self.assertEqual(self.hub.last('control')['state'], 'denied')
        self.broker.request(self.viewer)                # too soon
        self.assertEqual(self.viewer.control, 'none')
        self.assertEqual(self.requests, ['a'])

    def test_a_denied_browser_may_ask_again_after_the_wait(self) -> None:
        self.broker.request(self.viewer)
        self.broker.deny('a')
        self.viewer.deniedAt -= _broker._RETRY + 1
        self.broker.request(self.viewer)
        self.assertEqual(self.viewer.control, 'requested')

    def test_deny_ignores_a_browser_that_did_not_ask(self) -> None:
        before = len(self.hub.notes)
        self.broker.deny('a')
        self.broker.deny('nobody')
        self.assertEqual(len(self.hub.notes), before)

    def test_revoke_takes_control_back(self) -> None:
        self.broker.grant('a')
        self.broker.revoke()
        self.assertIsNone(self.broker.controller())
        self.assertEqual(self.hub.last('control')['state'], 'revoked')

    def test_revoke_one_leaves_the_other(self) -> None:
        self.broker.grant('a')
        self.broker.revoke('b')
        self.assertEqual(self.broker.controller(), 'a')

    def test_release_gives_control_back(self) -> None:
        self.broker.grant('a')
        self.broker.release(self.viewer)
        self.assertEqual(self.viewer.control, 'none')

    def test_release_by_a_browser_without_control_says_nothing(self) -> None:
        before = (len(self.hub.notes), self.changed)
        self.broker.release(self.viewer)
        self.assertEqual((len(self.hub.notes), self.changed), before)

    def test_the_screen_hears_of_each_change(self) -> None:
        self.broker.request(self.viewer)
        self.broker.grant('a')
        self.broker.revoke()
        self.assertEqual(self.changed, 3)


class TestCameraLost(BrokerCase):

    def test_a_lost_camera_ends_control_and_is_told_to_everyone(
            self) -> None:
        self.broker.grant('a')
        self.broker.cameraLost('unplugged')
        self.assertEqual(self.broker.lost, 'unplugged')
        self.assertIsNone(self.broker.controller())
        self.assertEqual(self.hub.last('lost')['reason'], 'unplugged')
        self.assertFalse(self.hub.last('control')['available'])


class TestValues(BrokerCase):

    def test_only_exposed_values_are_passed_on(self) -> None:
        self.broker.properties = ['gain']
        with patch.object(self.broker, '_queue') as queue:
            self.broker.changed({'exposure': 5., 'other': 1})
            queue.assert_not_called()
            self.broker.changed({'gain': 2., 'exposure': 5.})
            queue.assert_called_once_with({'gain': 2.})

    def test_values_are_held_and_sent_once(self) -> None:
        async def run() -> None:
            self.hub.loop = asyncio.get_running_loop()
            client = _Client(None)
            self.hub.clients.add(client)
            with patch.object(_broker, '_VALUES_EVERY', 0.01):
                self.broker._queue({'gain': 1.})
                self.broker._queue({'gain': 2., 'exposure': 3.})
                await asyncio.sleep(0.1)
        asyncio.run(run())
        client = next(iter(self.hub.clients))
        self.assertEqual(len(client.told), 1)
        self.assertEqual(client.told[0]['values'],
                         {'gain': 2., 'exposure': 3.})

    def test_close_forgets_what_was_waiting(self) -> None:
        self.broker._held = {'gain': 1.}
        self.broker.close()
        self.assertEqual(self.broker._held, {})


class TestPages(BrokerCase):

    def setUp(self) -> None:
        super().setUp()
        self.broker.open()
        self.addCleanup(self.broker.close)
        self.client = _Client(self.viewer)

    def run_(self, coroutine) -> None:
        asyncio.run(coroutine)

    def test_hello_describes_the_controls(self) -> None:
        self.run_(self.broker.hello(self.client))
        note = self.client.told[0]
        self.assertEqual(note['type'], 'hello')
        self.assertTrue(note['available'])
        self.assertTrue(note['secure'])
        self.assertEqual({c['name'] for c in note['controls']},
                         {'gain', 'exposure'})
        self.assertEqual(note['state'], 'none')

    def test_hello_to_a_lost_camera_says_so_and_lists_nothing(self) -> None:
        self.broker.lost = 'gone'
        self.run_(self.broker.hello(self.client))
        note = self.client.told[0]
        self.assertEqual(note['lost'], 'gone')
        self.assertEqual(note['controls'], [])

    def test_a_page_asks_and_releases(self) -> None:
        self.run_(self.broker.handle(self.client, '{"type": "request"}'))
        self.assertEqual(self.viewer.control, 'requested')
        self.broker.grant('a')
        self.run_(self.broker.handle(self.client, '{"type": "release"}'))
        self.assertEqual(self.viewer.control, 'none')

    def test_a_page_with_control_sets_a_value(self) -> None:
        self.broker.grant('a')
        self.run_(self.broker.handle(
            self.client, '{"type": "set", "name": "gain", "value": 7}'))
        self.assertEqual(self.camera.values['gain'], 7.)
        self.assertEqual(self.camera.propertiesChanged.sent[-1]['gain'], 7.)

    def test_a_value_is_clipped_to_the_limits(self) -> None:
        self.broker.grant('a')
        self.run_(self.broker.handle(
            self.client, '{"type": "set", "name": "gain", "value": 1e9}'))
        self.assertEqual(self.camera.values['gain'], 100.)

    def test_a_page_without_control_sets_nothing(self) -> None:
        self.run_(self.broker.handle(
            self.client, '{"type": "set", "name": "gain", "value": 7}'))
        self.assertEqual(self.camera.values['gain'], 1.)

    def test_what_is_not_exposed_or_not_valid_is_ignored(self) -> None:
        self.broker.properties = ['gain']
        self.broker.grant('a')
        for text in ('{"type": "set", "name": "exposure", "value": 7}',
                     '{"type": "set", "name": "gain", "value": "high"}',
                     '{"type": "set", "name": 5, "value": 1}',
                     '{"type": "bogus"}', '[1, 2]', 'not json', '{}'):
            with self.subTest(text=text):
                self.run_(self.broker.handle(self.client, text))
        self.assertEqual(self.camera.values, {'gain': 1., 'exposure': 10.})

    def test_a_page_that_is_not_paired_is_ignored(self) -> None:
        stranger = _Client(None)
        self.run_(self.broker.handle(stranger, '{"type": "request"}'))
        self.assertEqual(self.requests, [])

    def test_a_camera_that_fails_is_logged_and_the_broker_goes_on(
            self) -> None:
        self.broker.grant('a')
        with patch.object(self.camera, 'set', side_effect=RuntimeError):
            with self.assertLogs('QVideo.screens.web._broker', 'ERROR'):
                self.run_(self.broker.handle(
                    self.client,
                    '{"type": "set", "name": "gain", "value": 7}'))


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
