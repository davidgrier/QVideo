'''The certificate of the web server, without a server.'''

import asyncio
import os
import shutil
import ssl
import tempfile
import time
import unittest
from unittest.mock import patch

from QVideo.screens.web._tls import Certificate
from QVideo.tests.certificates import makeCertificate


class TestCertificate(unittest.TestCase):

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        made = makeCertificate(self.directory)
        if made is None:                # pragma: no cover
            self.skipTest('openssl not installed')
        self.cert, self.key = made

    def replace(self) -> None:
        '''Put another certificate and key where the files are.'''
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        cert, key = makeCertificate(other.name)
        shutil.copyfile(cert, self.cert)
        shutil.copyfile(key, self.key)

    def test_there_is_no_context_before_it_is_loaded(self) -> None:
        self.assertIsNone(Certificate(self.cert, self.key).context)

    def test_load_makes_a_server_context(self) -> None:
        certificate = Certificate(self.cert, self.key)
        context = certificate.load()
        self.assertIs(certificate.context, context)
        self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_2)

    def test_files_that_are_not_a_certificate_are_an_error(self) -> None:
        with open(self.cert, 'w') as file:
            file.write('not a certificate')
        with self.assertRaises(ssl.SSLError):
            Certificate(self.cert, self.key).load()

    def test_a_missing_file_is_an_error(self) -> None:
        with self.assertRaises(OSError):
            Certificate(os.path.join(self.directory, 'none.pem')).load()

    def test_reload_before_load_does_nothing(self) -> None:
        self.assertFalse(Certificate(self.cert, self.key).reload())

    def test_reload_takes_a_new_pair(self) -> None:
        certificate = Certificate(self.cert, self.key)
        certificate.load()
        self.replace()
        self.assertTrue(certificate.reload())

    def test_reload_refuses_files_that_are_not_a_pair(self) -> None:
        certificate = Certificate(self.cert, self.key)
        context = certificate.load()
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        cert, _ = makeCertificate(other.name)
        shutil.copyfile(cert, self.cert)            # the key is not its
        with self.assertLogs('QVideo.screens.web._tls', 'ERROR'):
            self.assertFalse(certificate.reload())
        self.assertIs(certificate.context, context)

    def watching(self, certificate: Certificate, seconds: float) -> None:
        '''Run the watcher for a while, with a short look interval.'''
        async def run() -> None:
            task = asyncio.create_task(certificate.watch())
            await asyncio.sleep(seconds)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        with patch('QVideo.screens.web._tls._CERT_EVERY', 0.02):
            asyncio.run(run())

    def test_the_watcher_asks_for_a_renewal(self) -> None:
        calls = []
        certificate = Certificate(self.cert, self.key,
                                  renew=lambda: calls.append(1))
        certificate.load()
        self.watching(certificate, 0.2)
        self.assertTrue(calls)

    def test_a_renewal_that_fails_does_not_stop_the_watcher(self) -> None:
        def fail() -> None:
            raise RuntimeError('no network')
        certificate = Certificate(self.cert, self.key, renew=fail)
        certificate.load()
        with self.assertLogs('QVideo.screens.web._tls', 'ERROR'):
            self.watching(certificate, 0.2)

    def test_the_watcher_reads_files_that_changed(self) -> None:
        certificate = Certificate(self.cert, self.key)
        certificate.load()
        with patch.object(certificate, 'reload') as reload:
            self.replace()
            os.utime(self.cert, (time.time() + 10, time.time() + 10))
            self.watching(certificate, 0.2)
        reload.assert_called()

    def test_the_watcher_leaves_files_that_did_not_change(self) -> None:
        certificate = Certificate(self.cert, self.key)
        certificate.load()
        with patch.object(certificate, 'reload') as reload:
            self.watching(certificate, 0.2)
        reload.assert_not_called()


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
