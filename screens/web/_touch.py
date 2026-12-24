'''What a finger does on the page of a web screen.

An application gives the page *marks* to draw over the video, and a page
that has control says what the fingers do to them.  :func:`read` is the gate:
a page is not trusted, and what it sends must be a touch and nothing else.
What a touch means, and where it may go, is for the application to decide.
'''
from __future__ import annotations

import math
from dataclasses import dataclass

__all__ = ['Touch', 'read']

_KINDS = ('start', 'move', 'end', 'double', 'hold')


@dataclass(frozen=True)
class Touch:

    '''What one finger did.

    Attributes
    ----------
    kind : str
        ``'start'`` when a finger begins to drag, ``'move'`` while it does and
        ``'end'`` when it lets go: a drag that begins on a mark moves it, and
        one that begins beside the marks draws a box.  Two fingers that drag
        marks of one group turn it: the page shows the group where it stays
        under both.  ``'double'`` is a
        double tap, on a mark or beside them, and ``'hold'`` a finger that
        rests on a mark of a group; it can go on to drag.  ``'cancel'`` is
        for all of the fingers: the page lost control, and whatever it was
        moving must stop.
    finger : int
        Which finger: several can drag at once.
    mark : int or None
        The ``id`` of the mark that the finger came down on, or ``None``
        beside the marks.
    x, y : float
        Where the finger is, in the pixels of the frame.  It can be outside
        the frame.
    '''

    kind: str
    finger: int = 0
    mark: int | None = None
    x: float = 0.
    y: float = 0.


def _integer(value: object) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _number(value: object) -> float | None:
    if (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value)):
        return float(value)
    return None


def read(message: dict) -> Touch | None:
    '''Return the touch that a message from a page describes, or ``None`` if
    it is not one.'''
    kind = message.get('kind')
    finger, mark = _integer(message.get('finger')), message.get('mark')
    x, y = _number(message.get('x')), _number(message.get('y'))
    if kind not in _KINDS or finger is None or x is None or y is None:
        return None
    if mark is not None and _integer(mark) is None:
        return None
    return Touch(kind, finger, mark, x, y)
