'''Marks on the page of the web screen, and what the fingers do to them.'''

import asyncio
import json
import math
import unittest

from qtpy import QtCore, QtTest

from QVideo.screens.web import QWebScreen
from QVideo.screens.web._access import Access, Viewer
from QVideo.screens.web._broker import Broker
from QVideo.screens.web._server import Hub
from QVideo.screens.web._touch import Touch, read

import pyqtgraph as pg

try:
    import aiohttp
except ImportError:                     # pragma: no cover
    aiohttp = None

app = pg.mkQApp()

DRAG = dict(type='touch', kind='move', finger=1, mark=7, x=10, y=20.5)


class TestTheGate(unittest.TestCase):

    '''A page can send anything.'''

    def test_a_touch_is_read(self):
        self.assertEqual(read(DRAG), Touch('move', 1, 7, 10., 20.5))

    def test_a_tap_beside_the_marks_has_none(self):
        touch = read({**DRAG, 'kind': 'double', 'mark': None})
        self.assertIsNone(touch.mark)

    def test_every_gesture_is_read(self):
        for kind in ('start', 'move', 'end', 'double', 'hold'):
            self.assertEqual(read({**DRAG, 'kind': kind}).kind, kind)

    def test_anything_else_is_not_a_touch(self):
        for wrong in (dict(kind='cancel'), dict(kind=['move']),
                      dict(finger='1'), dict(finger=True), dict(mark='7'),
                      dict(mark=1.5), dict(x=None), dict(x='10'),
                      dict(y=math.nan), dict(y=math.inf), dict(x=True)):
            with self.subTest(wrong):
                self.assertIsNone(read({**DRAG, **wrong}))
        self.assertIsNone(read({}))


class TestThePolicy(unittest.TestCase):

    '''Only the page that has control can touch.'''

    def setUp(self):
        self.touches = []
        self.access = Access(True)
        self.broker = Broker(self.access, Hub(), lambda: False,
                             lambda: None, lambda ident: None,
                             lambda ident, touch:
                             self.touches.append((ident, touch.kind)))
        self.broker.overHttp = True
        self.broker.touch = 'drag'
        self.viewer = Viewer('abc', '10.0.0.7', 'iPad')
        self.access.add(self.viewer)

    def send(self, viewer=None):
        class Client:
            pass
        client = Client()
        client.viewer = viewer or self.viewer
        asyncio.run(self.broker.handle(client, json.dumps(DRAG)))

    def test_it_needs_no_camera(self):
        self.assertTrue(self.broker.state()[0])

    def test_a_page_without_control_is_ignored(self):
        self.send()
        self.viewer.control = 'requested'
        self.send()
        self.assertEqual(self.touches, [])

    def test_a_page_with_control_is_heard(self):
        self.broker.grant('abc')
        self.send()
        self.assertEqual(self.touches, [('abc', 'move')])

    def test_it_needs_https_unless_the_program_allows_http(self):
        self.broker.grant('abc')
        self.broker.overHttp = False
        self.send()
        self.assertEqual(self.touches, [])

    def test_everything_stops_when_control_ends(self):
        for end in (self.broker.revoke,
                    lambda: self.broker.release(self.viewer)):
            self.touches.clear()
            self.broker.grant('abc')
            end()
            self.assertEqual(self.touches, [('abc', 'cancel')])

    def test_everything_stops_when_another_page_gets_control(self):
        self.broker.grant('abc')
        self.access.add(Viewer('def', '10.0.0.8', 'iPad'))
        self.broker.grant('def')
        self.assertEqual(self.touches, [('abc', 'cancel')])


@unittest.skipIf(aiohttp is None, 'aiohttp not installed')
class TestAPage(unittest.TestCase):

    '''A browser, the server and the program together.'''

    def setUp(self):
        self.web = QWebScreen(host='127.0.0.1', port=0, touch='drag',
                              controlOverHttp=True)
        self.touches = []
        self.web.touched.connect(self.touches.append)
        self.web.start()
        self.addCleanup(self.web.stop)
        self.viewer = Viewer('abc', '127.0.0.1', 'iPad')
        self.web._access.add(self.viewer)

    def browse(self, talk):
        '''Run *talk* with a socket, while the program runs its loop.'''
        async def run():
            async with aiohttp.ClientSession(
                    cookies={'qvideo': 'abc'}) as session:
                async with session.ws_connect(f'{self.web.url}ws') as ws:
                    return await talk(ws)

        class Thread(QtCore.QThread):
            def run(self):
                self.result = asyncio.run(run())
        thread = Thread()
        thread.start()
        while not thread.isFinished():
            QtTest.QTest.qWait(10)
        QtTest.QTest.qWait(50)
        return thread.result

    def test_a_new_page_is_told_the_marks(self):
        marks = [dict(id=1, x=2., y=3., r=16., color='#0f0', group=1)]
        self.web.setMarks(marks)

        async def talk(ws):
            return [await ws.receive_json(timeout=5) for _ in range(2)]
        hello, note = self.browse(talk)
        self.assertEqual(hello['touch'], 'drag')
        self.assertEqual(note, dict(type='marks', marks=marks))

    def test_the_program_hears_the_fingers(self):
        async def talk(ws):
            await ws.receive_json(timeout=5)
            self.web.grantControl('abc')
            await ws.send_json(DRAG)
            await asyncio.sleep(0.2)
        self.browse(talk)
        self.assertEqual([t.kind for t in self.touches], ['move', 'cancel'])

    def test_a_touch_that_waited_while_control_ended_is_dropped(self):
        self.web.grantControl('abc')
        self.web.revokeControl()
        self.touches.clear()
        self.web._touchCame.emit('abc', Touch('move', 0, 1))
        self.assertEqual(self.touches, [])


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
