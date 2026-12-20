'''A certificate for the tests of the web server.'''

import os
import shutil
import subprocess


def makeCertificate(directory):
    '''Write a self-signed certificate for 127.0.0.1; return its paths, or
    ``None`` if openssl is not there.'''
    if shutil.which('openssl') is None:     # pragma: no cover
        return None
    cert = os.path.join(directory, 'cert.pem')
    key = os.path.join(directory, 'key.pem')
    subprocess.run(
        ['openssl', 'req', '-x509', '-newkey', 'rsa:2048', '-nodes',
         '-keyout', key, '-out', cert, '-days', '2', '-subj',
         '/CN=127.0.0.1', '-addext', 'subjectAltName=IP:127.0.0.1'],
        check=True, capture_output=True)
    return cert, key
