Video in a web browser
======================

:class:`~QVideo.screens.web.QWebScreen` serves the video of a source to
web browsers: a tablet at the bench, a phone, another computer.  It is the
counterpart of :class:`~QVideo.screens.qvideoscreen.QVideoScreen` for a viewer
that is not a Qt window, and the two can run at the same time on the same
source.

It needs ``aiohttp`` and ``segno`` (which draws the QR code)::

    pip install "QVideo[stream]"

Try it
------

::

    python -m QVideo.demos.webdemo -c       # -c: a USB webcam

The window opens with a QR code.  Point the camera of a tablet or phone at
it and open the link: the video appears in the browser.  Tap *Controls*,
then *Ask to control*, and answer the prompt on the instrument (*Allow*) to
change exposure, gain, mirror, flip or resolution from the tablet.  The
tablet and the computer must be on the same network, and the demo is tier 1:
not encrypted (see :ref:`streaming-encryption`).

Using it
--------

::

    from QVideo.lib import QVideoSource
    from QVideo.screens.web import QWebScreen

    source = QVideoSource(camera).start()
    web = QWebScreen(source).start()

    from QVideo.widgets import QWebShareDialog
    share = QWebShareDialog(web)
    share.show()                # the QR code that pairs a tablet

Give the server the camera, and a paired tablet can ask to change its
properties (:ref:`streaming-control`)::

    web = QWebScreen(source, camera=camera).start()

To show what the filters make, connect it to the pipeline, as for a screen:
``web.source = rack.pipeline``.  ``python -m QVideo.demos.webdemo`` shows the
window and the web page together, and says where to find the page.
``python -m QVideo.screens.web -g`` serves a camera and nothing else.

The page is one small file that fits the video to the window.  Tapping it
hides the frame readout, and the *Full screen* button hides the bars of the
browser where it allows that.  The page asks the device not to sleep while it
is open, but a browser grants that only on a secure page (https); on http,
set the auto-lock of the tablet instead.  Several browsers can watch at
once, and a browser that is closed or loses the connection reconnects by
itself.

If the network is slow, lower ``maxWidth`` (1024), ``quality`` (70) or
``framerate`` (30).  A frame of 1280 by 1024 takes about 130 KB at quality 80
and 65 KB at quality 60, and several times that if the image is noisy.

.. note::

   By default the connection is **not encrypted**: tier 1, for a network that
   you trust.  For any other network, give the server a certificate or use a
   tunnel: tier 2 (:ref:`streaming-encryption`).  A page can change camera
   properties only with the operator's permission
   (:ref:`streaming-control`).

Pairing a tablet
----------------

A browser sees nothing until the instrument pairs it.  The program shows
:class:`~QVideo.widgets.qwebsharedialog.QWebShareDialog` (a button, a menu
item or a shortcut calls its ``toggle()``; the web demo has a Share button
and Ctrl+Shift+W).  While that window is open it shows a QR code, and the
camera of a tablet or phone opens the address in it.  The server answers
with a cookie, and from then on that browser sees the video.

The idea is that **only people who can see the screen of the instrument
can watch**, and that the window is a *pairing window*:

* the code works only while the window is open, and **pairs one browser**:
  the secret changes after each pairing and the window shows the new code,
  so an address that was read off the network is already spent.  Closing
  the window changes the secret too, so a photograph of the code, or a
  screen that was shared, pairs nothing afterward;
* a paired browser stays paired (for a week, if the browser keeps the
  cookie, and until the program ends) and reconnects without a new scan;
* the window lists the paired browsers.  **Disconnect** removes one, and
  **Disconnect all** every one; **New code** changes the secret while the
  window stays open;
* a few wrong codes a minute from one address block it for a minute, and
  the secret has 128 random bits, so it cannot be guessed;
* a page from another web site cannot open the video stream of a paired
  browser.

Without a window, ``web.openPairing()`` and ``web.closePairing()`` do the
same, ``web.pairingUrl`` is the address, ``web.viewers`` lists the paired
browsers and ``web.revoke(id)`` removes one.
``python -m QVideo.screens.web -g`` opens pairing and prints the QR code
in the terminal.

A tablet that adds the page to its home screen may keep its cookies apart
from the browser that scanned the code: scan from the home-screen page, or
scan again.

Showing the video to a group
----------------------------

A class or a group of visitors would have to pair one phone after another.
Turn pairing off instead::

    web = QWebScreen(source, access=False, maxWidth=800, framerate=10)

There is then one address, everyone scans the same code, and the window says
how many are watching.  Everyone who can reach the computer can watch, and
nobody can control the camera.  Each frame is encoded once for all of them,
but it is sent to each, so the network carries the traffic of one phone
times the number of phones: smaller and fewer frames, as here, take 2 to 7
Mb/s for each, depending on how detailed the image is.

The window lists who is connected, by address.  **Disconnect** turns an
address away, with every device that shares it, until you choose **Allow
blocked again** or close the window; the device then scans the code again.

A program that has a place for it, such as a tab, can show the contents of the
window there: :class:`~QVideo.widgets.qwebsharepanel.QWebSharePanel`.  Pairing
then stops when another tab is in front, and blocked addresses stay blocked
until the program calls ``web.unblock()``.

Pairing off also suits a machine that only you can reach.

.. _streaming-encryption:

Encryption
----------

There are two tiers.  Which one a viewer needs depends on the network that
the video crosses, not on the device.

**Tier 1: a network that you trust.**  Plain http, the default.  The tablet
or phone needs nothing but its browser, and the program needs no settings.
Pairing keeps strangers out: the code works for one browser, while the window
is open.  But anyone who can read the network traffic sees the video and the
cookie, so use it where you trust the users of the network (the Wi-Fi of the
laboratory).  The window says "Not encrypted".  A page is view only here,
and a program that trusts its network as it trusts the instrument can allow
control with ``controlOverHttp=True``.

**Tier 2: everything else.**  Use this when the video crosses a network that
you do not control (a colleague who watches from home), and when a page
controls the instrument: a cookie that was read off the network must not
move a laser.  The connection is encrypted, and the device needs something
more than its browser, because a browser trusts a connection only when it
holds a certificate that it can verify or when a tunnel carries it.  A
browser alone can do this only for a host name that has a certificate from a
public authority, which needs someone to provide the name (see the last
item below).  The ways to get it, in the order that I would try them:

* **Tailscale** (the app on both devices, and *HTTPS Certificates* turned on
  for the tailnet in its admin console).  The traffic runs in an encrypted
  tunnel, and a certificate that every browser trusts comes with the name
  that the tailnet gives the machine.  One call does it::

      web = QWebScreen.fromTailscale(source, camera=camera, port=443)

  It runs ``tailscale cert`` for that name, serves https at it, and asks
  Tailscale again every hour, which renews only when it is time.
* **A virtual private network**, such as that of the university, on the
  viewer's device.  The tunnel encrypts the traffic; QVideo can stay on
  http inside it (with ``controlOverHttp=True`` if the VPN is as trusted as
  the instrument).
* **A private certificate authority**, such as ``mkcert``.  Install its root
  certificate on each device (on an iPad: install the profile, then trust
  it under Settings, General, About, Certificate Trust Settings).
* **A reverse proxy** (Caddy or nginx) that ends TLS and can add logins, or
  an identity-aware gateway: QVideo listens on ``host='127.0.0.1'`` behind
  it, and ``access=False`` is reasonable if the proxy authenticates people.
* **A name of your own and a certificate from a public authority** (Let's
  Encrypt).  A browser needs nothing installed.  Someone who controls a
  domain gives the instrument a name (``scope1.example.edu``) that leads to
  its address, and the certificate comes from the DNS challenge, which works
  for a private address.  It is a one-time step for an administrator, and
  the certificate must be renewed.

Give QVideo the certificate and the name that it covers::

    web = QWebScreen(source, certfile='cert.pem', keyfile='key.pem',
                     hostname='scope1.example.edu', port=443)

The server then speaks https (TLS 1.2 or later), the cookie is ``Secure``,
the window says "Encrypted", and the address (and so the QR code) is
``https://scope1.example.edu/``.  A certificate names a host, not an address,
so without ``hostname`` the QR code holds the address of the machine on the
network (``https://192.168.4.29:8080/``) and a browser refuses it.  The port
is left out of the address where it is the default of the scheme (443 for
https).

A certificate is renewed every few months.  The server looks at the file
every hour and uses a new one without a restart (new connections get it; open
ones keep the old until they close), and ``web.reloadCertificate()`` does it
at once, for a program that has just renewed the files.  Files that are not a
good pair are ignored, with a message in the log.

A self-signed certificate is for testing: a browser warns, and some do not
allow a WebSocket to it.

Troubleshooting
---------------

**An Android phone cannot open the link** (Chrome says "This site can't be
reached" with ``ERR_TOO_MANY_RETRIES``, although the phone is on the same
network and a computer opens the same address).  Chrome on Android, by
default, refuses pages from servers on the local network.  Allow it for the
instrument: in Chrome, open the site settings of the page (or Settings, Site
settings) and allow *local network* access, or the local servers permission
that your version of Chrome names, then reload.  A plain ``python -m
http.server`` fails the same way, so the cause is the phone and not QVideo.
Chrome has been adding this permission under the name `Local Network Access
<https://developer.chrome.com/blog/local-network-access>`_; the error that it
shows differs between versions, so look for the setting even if the message
is another one.

Other things that look the same: a router that isolates the devices on the
Wi-Fi from each other ("client isolation", often on by default for a guest
network) and a phone on mobile data instead of Wi-Fi.

.. _streaming-control:

Controls from the page
----------------------

Pairing lets a browser *look*.  Given the camera, the page can also *change*
it::

    web = QWebScreen(source, camera=camera, certfile=..., keyfile=...)

The page then has a Controls button.  Its panel builds a control for each
property from the :class:`~QVideo.lib.qcamera.PropertySpec` of the camera: a
slider for a number with a range (logarithmic when the range spans three
decades, as an exposure does), a switch for a ``bool``, a drop-down for a
choice, and a number box for a number without a range.  The values follow the
camera, including a gain or exposure that it changes by itself, and a change
made in the window of the instrument (the Qt tree) shows on the page.

**The operator decides.**  The panel starts view only.  *Ask to control*
raises a prompt on the screen of the instrument (from
:class:`~QVideo.widgets.qwebsharedialog.QWebShareDialog`, whether or not it
is showing): *Allow* or *Deny*.  A browser that was refused waits a few
seconds before it can ask again.  One browser controls at a time; granting
another takes control from the first, and so does *Take back control* in the
window.  Control ends by itself when the page closes.  A program that has no
dialog connects ``web.controlRequested`` to ``web.grantControl`` or
``web.denyControl``.

**What a page shows.**  Each control has a name for a person (``ExposureTime``
is *Exposure time*, ``fps`` is *Frame rate*) and, when the camera says what
its values are measured in (``unit``, which the Genicam backends give), the
unit.  A backend gives one with ``registerProperty(..., unit='us')``.  The
page hears about values that change at most ten times a second, even from a
camera that reports every frame.

**What a page can change.**  ``properties=['exposure', 'gain']`` names them.
By default they are the usual ones that the camera has and lets us write
(exposure, gain, gamma, brightness, contrast, saturation, black and white
level, frame rate, color, mirrored, flipped, resolution) and does not hide
(an OpenCV camera hides its frame rate, which it changes only with the
resolution), and ``properties=[]`` turns
control off.  A camera may accept a value and not apply it; the page then
shows the value that the camera reports.  The server
checks every value again and does not trust the page: an unlisted property
or a read-only one cannot be set, a number is clipped to the limits of the
property, a choice must be one of its choices, and anything else (a string
for a number, ``NaN``) is ignored.

**Where it is available.**  Control needs a certificate (https), or
``controlOverHttp=True``, and pairing (``access=True``).  Otherwise the panel
says "View only" and why, and so does the window of the instrument.

Touching what is on the video
-----------------------------

An application can have the page draw *marks* over the video, and let the
browser that has control touch them: drag them, with several fingers at once,
draw a box around them, turn a group with two fingers, hold one, and double
tap::

    web = QWebScreen(source, touch='drag a circle')
    web.setMarks([dict(id=1, x=320, y=240, r=16, color='#64ff64', group=1)])
    web.touched.connect(onTouch)

``touch`` says what the fingers can do, in words that the operator reads
before allowing it.  The page changes nothing by itself: it reports each
:class:`~QVideo.screens.web._touch.Touch`, the application decides where the
thing may go and how fast, and :meth:`~QVideo.screens.web.QWebScreen.setMarks`
tells the pages where it is now.  A dashed ring shows meanwhile where the
finger wants it.  Stop everything that is moving when a touch of the kind
``'cancel'`` arrives: control has ended.

Touch follows the rules of the controls: pairing, the permission of the
operator, one browser at a time, and https unless ``controlOverHttp=True``.
QHOT uses it to move optical traps from a tablet.

How it works
------------

The server runs in a thread of its own.  The newest frame of the source is
kept (a frame that has not been encoded when the next arrives is dropped),
scaled, converted to 8 bits and encoded as JPEG, once for all browsers and
not at all while there are none.  Each browser has a mailbox of one message:
a slow browser gets the newest frame and skips the rest, and never slows the
camera or another browser.  A browser that connects sees the last frame at
once.

A program of your own can read the same messages as the page:
:ref:`web-protocol`.
