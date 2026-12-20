'''The connections of the web server: the pages that are open.

Plain Python, with no Qt.  :class:`Hub` is what the rest of the screen
talks through: the event loop of the server and the connections that are
open on it.  The broker (:mod:`QVideo.screens.web._broker`) speaks to the
pages with it, and never touches a socket.
'''
from __future__ import annotations

import asyncio
import contextlib
import json
from collections import deque
from typing import TYPE_CHECKING, Any

from QVideo.screens.web._controls import plain

if TYPE_CHECKING:
    from QVideo.screens.web._access import Viewer

__all__ = ['Client', 'Hub']


class Client:

    '''One connection: the newest message that it has not been sent yet.

    A message that arrives before the previous one is sent replaces it, so a
    slow tablet gets the newest frame and no one waits for it.  Notes (text
    for the page) are not replaced: each is sent, before the next frame.
    '''

    def __init__(self, ws: Any, viewer: Viewer | None = None) -> None:
        self.ws = ws
        self.viewer = viewer
        self.message: bytes | None = None
        self.notes: deque[str] = deque()
        self.ready = asyncio.Event()

    def put(self, message: bytes) -> None:
        self.message = message
        self.ready.set()

    def tell(self, note: str) -> None:
        self.notes.append(note)
        self.ready.set()

    async def run(self) -> None:
        '''Send the newest message, as often as there is one, until the
        connection ends.'''
        try:
            while True:
                await self.ready.wait()
                self.ready.clear()
                while self.notes:
                    await self.ws.send_str(self.notes.popleft())
                message, self.message = self.message, None
                if message is not None:
                    await self.ws.send_bytes(message)
        except (ConnectionError, RuntimeError):
            return              # the browser went away


class Hub:

    '''The event loop of the server and the connections that are open on it.

    ``loop`` is ``None`` while the server is down.  :attr:`clients` is
    changed only in the thread of the server.
    '''

    def __init__(self) -> None:
        self.loop: asyncio.AbstractEventLoop | None = None
        self.clients: set[Client] = set()

    def inLoop(self, call) -> None:
        '''Run *call* in the thread of the server, from any thread.'''
        loop = self.loop
        if loop is not None and not loop.is_closed():
            with contextlib.suppress(RuntimeError):     # the loop has closed
                loop.call_soon_threadsafe(call)

    def tellViewer(self, viewer: Viewer, note: dict) -> None:
        '''Send *note* to every page of *viewer*.'''
        text = json.dumps(note, default=plain)
        self.inLoop(lambda: [c.tell(text) for c in list(viewer.clients)])

    def tellAll(self, note: dict) -> None:
        '''Send *note* to every page that is open.'''
        text = json.dumps(note, default=plain)
        self.inLoop(lambda: [c.tell(text) for c in list(self.clients)])
