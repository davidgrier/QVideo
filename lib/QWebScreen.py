'''The old home of :class:`~QVideo.screens.web.QWebScreen`.

``QWebScreen`` lives in :mod:`QVideo.screens.web` now.  This module keeps
the old import working until the next major release.
'''
import warnings

from QVideo.screens.web import QWebScreen


__all__ = ['QWebScreen']

warnings.warn(
    'QVideo.lib.QWebScreen is deprecated and will be removed in the next '
    'major release; use "from QVideo.screens.web import QWebScreen" '
    '(or "from QVideo.screens import QWebScreen") instead',
    DeprecationWarning, stacklevel=2)


if __name__ == '__main__':  # pragma: no cover
    QWebScreen.example()
