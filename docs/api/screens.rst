Screens
=======

Where the frames of a source are shown.  A screen is a
:class:`~QVideo.lib.framesink.FrameSink`: it has a ``source`` whose frames it
shows.

QVideoScreen
------------

The window: live video with overlays, regions of interest and the mouse.

.. automodule:: QVideo.screens.qvideoscreen
   :members:

QWebScreen
----------

Serves the video to web browsers (:doc:`../streaming`).

.. automodule:: QVideo.screens.web
   :members:

.. automodule:: QVideo.screens.web._screen
   :members:

.. autoclass:: QVideo.screens.web._touch.Touch

.. _web-protocol:

The protocol of the web screen
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

It is provisional (:doc:`../stability`).

A browser pairs with ``/join/<secret>``, which sets a cookie and redirects
to ``/``.  It then asks for ``/`` (the page) and opens a WebSocket at
``/ws``; ``/session`` answers 200 while the browser is paired and 401 if
not.  The server closes the WebSocket with code 4401 when the instrument
disconnects the browser.  The server sends **binary** messages, one for each
frame, and **text** messages (JSON, below) about the controls and the marks.  A binary
message holds one frame and everything that belongs to it:

======== ============= ====================================================
Bytes    Content       Meaning
======== ============= ====================================================
0 to 3   ``n``         length of the header, an unsigned 32 bit integer, big
                       endian
4 to n+3 header        UTF-8 JSON, below
n+4 on   picture       a JPEG
======== ============= ====================================================

The header has these keys:

``version``
    ``1``.  A reader ignores keys that it does not know.
``index``
    the index of the frame (:class:`~QVideo.lib.videotypes.FrameInfo`):
    a gap means that frames were dropped on the way.
``time``
    the capture time on the host [s] (``time.perf_counter``, an arbitrary
    zero).
``width``, ``height``
    the size of the frame before it was scaled; the picture can be smaller.
``levels``
    the black and white levels of the frame, or ``null``.
``overlays``
    reserved for what is drawn over the frame, in the coordinates of
    ``width`` by ``height``; empty for now.  It travels in the message of the
    frame, so an overlay is always drawn on the frame that it describes.

The page is also the specification of a client: another program can read the
same messages.

The text messages are JSON objects with a ``type``.  The server sends:

``hello``
    on connecting, when there is a camera or touch: ``touch`` (what the
    fingers can do, in words, or empty), ``controls`` (a list of
    ``name``, ``type`` (``bool``, ``int``, ``float`` or ``list``), ``value``,
    ``writable`` and, where the camera says, ``min``, ``max``, ``step`` and
    ``choices``), ``available``, ``reason`` (why it is not) and ``state``.
``control``
    ``state`` (``none``, ``requested``, ``granted``, ``denied`` or
    ``revoked``), ``available`` and ``reason``.
``values``
    ``values``: the exposed properties that changed.
``marks``
    ``marks``: all that is drawn over the video, whenever it changes (see
    :meth:`~QVideo.screens.web.QWebScreen.setMarks`).  A slow browser gets
    the newest only.

The page sends ``{"type": "request"}``, ``{"type": "release"}`` and
``{"type": "set", "name": ..., "value": ...}``, and, for touch,
``{"type": "touch", "kind": ..., "finger": ..., "mark": ..., "x": ...,
"y": ...}`` (:class:`~QVideo.screens.web._touch.Touch`); the last two are
ignored unless the operator has granted control.  A message of more than 4 KB closes the
connection.
