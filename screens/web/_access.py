'''Who may watch the web screen: pairing, sessions and the rate limit.

Plain Python, with no Qt and no ``aiohttp``.  :class:`Access` never emits
a signal: each method returns what changed, and the screen tells Qt.

**Locking.**  ``Access.lock`` guards the secret, the pairing flag, the
sessions and the ``control`` of every :class:`Viewer` (the screen's control
code takes it too).  The methods that change them hold it.  The rate limit
(:meth:`Access.blocked`, :meth:`Access.join`) belongs to the thread of the
server and takes no lock.
'''
from __future__ import annotations

import hmac
import secrets
import threading
import time
from collections import deque
from collections.abc import Iterable
from typing import Any

__all__ = ['Access', 'Viewer']

#: This many wrong codes from one address within ``_WINDOW`` seconds block it
#: for the rest of the window.
_ATTEMPTS = 5
_WINDOW = 60.


def deviceName(agent: str) -> str:
    '''Return a short name for the device that a browser runs on.'''
    for key, name in (('iPad', 'iPad'), ('iPhone', 'iPhone'),
                      ('Android', 'Android'), ('Macintosh', 'Mac'),
                      ('Windows', 'Windows'), ('Linux', 'Linux')):
        if key in agent:
            return name
    return 'browser'


class Viewer:

    '''A browser that was paired: one device, perhaps with several pages.'''

    def __init__(self, ident: str, address: str, agent: str) -> None:
        self.ident = ident
        self.address = address
        self.name = deviceName(agent)
        self.since = time.time()
        self.clients: set[Any] = set()      # its open connections
        self.control = 'none'           # 'none', 'requested' or 'granted'
        self.deniedAt = 0.


class Access:

    '''The secret that pairs a browser, and the browsers that are paired.

    A browser pairs with the secret while the pairing window is open, and
    only once: the secret changes after each pairing.
    '''

    def __init__(self, required: bool = True) -> None:
        #: Whether a browser must be paired to see anything.
        self.required = required
        self.lock = threading.Lock()
        self.sessions: dict[str, Viewer] = {}
        self._secret = secrets.token_urlsafe(16)
        self._pairing = False
        self._failures: dict[str, deque[float]] = {}
        self._banned: set[str] = set()

    @property
    def secret(self) -> str:
        '''The secret that pairs a browser now.'''
        with self.lock:
            return self._secret

    @property
    def pairing(self) -> bool:
        '''Whether the pairing window is open.'''
        return self._pairing

    def setPairing(self, state: bool) -> bool:
        '''Open or close the pairing window.  Closing changes the secret.

        Returns
        -------
        bool
            Whether the state changed.
        '''
        with self.lock:
            changed = state != self._pairing
            self._pairing = state
            if not state:
                self._secret = secrets.token_urlsafe(16)
                self._banned.clear()    # the operator is done with them
        return changed

    def rotate(self) -> None:
        '''Change the secret.  Browsers that are paired stay paired.'''
        with self.lock:
            self._secret = secrets.token_urlsafe(16)

    def add(self, viewer: Viewer) -> None:
        '''Pair *viewer*, without the secret (for a test).'''
        with self.lock:
            self.sessions[viewer.ident] = viewer

    def viewerOf(self, token: str | None) -> Viewer | None:
        '''The paired browser that holds the cookie *token*, or ``None``.'''
        with self.lock:
            return self.sessions.get(token) if token else None

    def viewers(self) -> list[dict[str, Any]]:
        '''The paired browsers, as dicts with ``id``, ``name`` (the kind of
        device), ``address``, ``since`` (a time), ``watching`` (whether
        a page is open) and ``control`` (``'none'``, ``'requested'`` or
        ``'granted'``).'''
        with self.lock:
            return [dict(id=v.ident, name=v.name, address=v.address,
                         since=v.since, watching=bool(v.clients),
                         control=v.control)
                    for v in self.sessions.values()]

    def revoke(self, ident: str | None = None) -> list[Viewer]:
        '''Unpair a browser, or all of them if *ident* is ``None``.

        Returns
        -------
        list of Viewer
            The browsers that were unpaired, for the caller to disconnect.
        '''
        with self.lock:
            if ident is None:
                gone = list(self.sessions.values())
                self.sessions.clear()
            else:
                gone = [v for v in (self.sessions.pop(ident, None),) if v]
        return gone

    def ban(self, addresses: Iterable[str]) -> None:
        '''Turn *addresses* away until :meth:`unban`, or until the pairing
        window closes.  This is for a screen that needs no pairing, where a
        browser that is only disconnected could come back at once.'''
        with self.lock:
            self._banned.update(addresses)

    def unban(self) -> bool:
        '''Let the addresses that were banned in again.

        Returns
        -------
        bool
            Whether there were any.
        '''
        with self.lock:
            changed = bool(self._banned)
            self._banned.clear()
        return changed

    @property
    def banned(self) -> list[str]:
        '''The addresses that are turned away, in order.'''
        with self.lock:
            return sorted(self._banned)

    def allows(self, address: str | None) -> bool:
        '''Return whether *address* is not banned.'''
        with self.lock:
            return address not in self._banned

    def blocked(self, address: str) -> bool:
        '''Return whether *address* has failed too often lately.'''
        failures = self._failures.get(address)
        if failures is None:
            return False
        now = time.monotonic()
        while failures and now - failures[0] > _WINDOW:
            failures.popleft()
        if not failures:
            del self._failures[address]
            return False
        return len(failures) >= _ATTEMPTS

    def join(self, code: str, address: str, agent: str) -> Viewer | None:
        '''Pair a browser that came with *code*.

        One code pairs one browser: the secret changes at once, so a link
        that was read off the network is spent.  A wrong code counts
        against *address* (see :meth:`blocked`).

        Returns
        -------
        Viewer or None
            The new browser, or ``None`` if the window is closed or the
            code is wrong.
        '''
        viewer = Viewer(secrets.token_urlsafe(16), address, agent)
        with self.lock:
            good = self._pairing and hmac.compare_digest(
                code.encode(), self._secret.encode())
            if good:
                self._secret = secrets.token_urlsafe(16)
                self.sessions[viewer.ident] = viewer
        if not good:
            self._failures.setdefault(address, deque()).append(
                time.monotonic())
            return None
        return viewer
