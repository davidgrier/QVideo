'''The certificate of the web server: read it, renew it, notice a new one.

Plain Python: no Qt and no ``aiohttp``.  The server hands :attr:`context` to
its socket and runs :meth:`watch` beside the event loop.
'''
from __future__ import annotations

import asyncio
import logging
import os
import ssl
from collections.abc import Callable

logger = logging.getLogger(__name__)

__all__ = ['Certificate']

#: Seconds between looks at the certificate files, for a renewal.
_CERT_EVERY = 3600.


class Certificate:

    '''A certificate and its key, as the server uses them.

    A certificate is renewed every few months, and the files are replaced:
    :meth:`watch` reads them again when they change, and calls *renew*
    (if there is one) each time it looks, so that a program that can renew
    the certificate does.

    Parameters
    ----------
    certfile, keyfile : str
        The certificate (and its chain) and the private key, in PEM files.
        ``keyfile`` may be ``None`` if the key is in *certfile*.
    renew : callable, optional
        Called without arguments, in a thread, each time that the files are
        looked at.  It may replace them.
    '''

    def __init__(self, certfile: str, keyfile: str | None = None,
                 renew: Callable[[], object] | None = None) -> None:
        self.certfile = certfile
        self.keyfile = keyfile
        self.renew = renew
        self._context: ssl.SSLContext | None = None
        self._time: float | None = None

    @property
    def context(self) -> ssl.SSLContext | None:
        '''The TLS settings of the server, or ``None`` before :meth:`load`.'''
        return self._context

    def load(self) -> ssl.SSLContext:
        '''Read the files and make the TLS settings of the server.

        Raises
        ------
        ssl.SSLError, OSError
            If the files are not a certificate and its key.
        '''
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.certfile, self.keyfile)
        self._context = context
        self._time = self._modified()
        return context

    def _modified(self) -> float | None:
        '''When the certificate file last changed, if there is one.'''
        try:
            return os.stat(self.certfile).st_mtime
        except OSError:
            return None

    def reload(self) -> bool:
        '''Read the files again.

        New connections get the new certificate; those that are open keep
        the old until they close.  Nothing changes if the new files are not
        a good pair.

        Returns
        -------
        bool
            Whether the server now uses the files as they are.
        '''
        if self._context is None:
            return False
        try:
            probe = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            probe.load_cert_chain(self.certfile, self.keyfile)  # a pair?
            self._context.load_cert_chain(self.certfile, self.keyfile)
        except (ssl.SSLError, OSError):
            logger.exception('the certificate could not be read again')
            return False
        self._time = self._modified()
        logger.info('certificate read again')
        return True

    async def watch(self) -> None:
        '''Renew the certificate if the program can, and use the files
        when they change.  Runs until it is cancelled.'''
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(_CERT_EVERY)
            if self.renew is not None:
                try:
                    await loop.run_in_executor(None, self.renew)
                except Exception:
                    logger.exception('the certificate was not renewed')
            if self._modified() != self._time:
                self.reload()
