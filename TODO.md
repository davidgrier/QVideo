# QVideo: open work

What is left to do, by topic.  A choice that has been made, with its reason,
is in [DECISIONS.md](DECISIONS.md); what was done is in
[CHANGELOG.md](CHANGELOG.md) and the history of the repository.  When an item
is finished, delete it.  A feature is listed here only if somebody needs it
(DECISIONS.md, "Scope").

- [Next](#next)
- [Flaky CI jobs](#flaky-ci-jobs)
- [Checks that need hardware or a person](#checks-that-need-hardware-or-a-person)
- [Web screen](#web-screen)
- [Asked for](#asked-for)

---

## Next

**Field trips to the laboratory.**  Groups of students follow the holographic
trapping instrument on their own phones and tablets, through the web screen.
`QWebScreen(source, access=False)` serves a view-only page to a group with
one address, and encodes each frame once for all of them.

QHOT has it (the **Share** tab, with `maxWidth=800` and `framerate=10`),
and it shows the traps, because QHOT serves pictures of its screen.

- [ ] Rehearse with several phones.  Expect 2 to 7 Mb/s for each, more for
      speckle and finer detail.  Check that phones on the Wi-Fi can reach
      the computer: guest networks often prevent it, and a router in the
      laboratory avoids that.

**The controls of a camera.**

- [ ] A typed number that is out of range (200 Hz where the limit is 170) is
      ignored, and the old value comes back with no message.  Say why.

---

## Flaky CI jobs

Two crashes are open.  Both concern a Qt object that is destroyed while a
call to it is on its way.

**A pipeline that is dropped while its source emits.**  The stage of a
`QFilterPipeline` receives `newFrame` through a direct connection, so its
slot runs in the thread of the source.  A Qt object that is destroyed while
another thread is about to call it crashes the interpreter.  It takes a
change of camera, or the end of the program, while frames arrive.  At the
pace of a person, PyQt6 failed in 0 of 40 runs and PySide6 in 13 of 40; a
bare `QObject` slot in a script without QVideo crashed PyQt6 in 2 of 10 and
PySide6 in 10 of 10.  `TestWhileFramesArrive` is skipped under PySide6.

- [ ] Find a protection that is simpler than `_Tap`, which was released in
      4.30.1 and reverted because it added 80 lines to a simple module
      (`e2c2c84`, `ff0c752`).  What is known:
  - A receiver that is not destroyed while the source can emit is safe.
  - `disconnect` does not make a receiver safe to destroy.
  - A function or a bound method does not help: PyQt and PySide make a proxy
    object for it, which is destroyed just the same.
  - The connection of `shapeChanged` to the stage is direct too.  The stage
    lives in a thread with no event loop, so it cannot be queued.

**A crash with no stack near `tests/test_launch.py`, under PyQt6.**
`processEvents` delivers a queued call to a `PyQtSlotProxy`, and the Python
call that follows dies with an invalid frame.  A signal that is connected to
a plain method or a lambda goes through such a proxy, and destroying the
sender queues a call to it.  Two things keep it away: `tests/conftest.py`
delivers the queued calls after every test (0 crashes in 33 runs under GC
stress, against 20 to 25% without), and every connection in the library is
to a `@Slot` method, which has no proxy (`tests/test_slots.py`).

- [ ] Find what exactly dies, and make a small reproducer to report to PyQt.
      To reproduce it: `gc.set_threshold(5, 2, 2)` in a conftest plugin, and
      the test files up to `test_launch.py`, three runs at a time.  It does
      not happen under `lldb` or `sys.setprofile`, nor with `test_launch.py`
      alone.  The version of PyQt6 does not matter (6.9.1 to 6.12.1).

**PySide6** crashes in the weekly `Experimental` workflow on Ubuntu, in the
fixture of `tests/conftest.py` that delivers the queued calls.  The job does
not fail the run.  The cause is not known.

Differences of PySide6 to know when a test fails there and not under PyQt6:

- A lambda that is connected to the signal of an object in another thread
  runs in that thread.  PyQt runs it in the thread that connected.
- A subclass's override of a slot is not called when the sender lives in
  another thread; the slot of the base class is.  `QCameraTree` connects to
  `_onPropertiesChanged`, which nothing overrides, for this reason.  Other
  connections in `lib/` may be affected.
- `QImage.constBits()` already has its size (`setsize` is PyQt's).

Python 3.11 with PyQt5 has also failed intermittently.

---

## Checks that need hardware or a person

- [ ] **The live window in Spyder and PyCharm** (`docs/scripts.rst`).  It
      works in VS Code.  Spyder's console has a kernel but cannot draw the
      notebook's widgets, so `Camera()` must open a window there.  In
      PyCharm, try the Python console too.
- [ ] **What a tree costs on the Flir.**  At 145 frames a second a tree cost
      about 7% of the frames with its polling stopped, and nothing explains
      it (2026-11-04).  Measure again with a steady scene and a fixed
      exposure, and more runs: the scatter was about 5 frames a second.
      Candidates are the settings that `QFlirTree` applies, the widget, and
      competition for the interpreter lock.
- [ ] **OpenCV cameras by name on Linux and Windows.**  On Windows, is Qt's
      order of the cameras OpenCV's?  On Linux, V4L2 with several cameras
      and the libcamera of the Pi are not tried.  Two webcams of one model
      are told apart only by their port.  `Camera()` in a script takes only
      an index.
- [ ] **Camera permission on macOS** for a worker that a packaged
      application starts.  It works from a terminal.  Try it from an
      application bundle, and if it fails, say what to do.
- [ ] **ONNX Runtime through OpenCV 5** (`cv2.dnn.ENGINE_ORT`) on a machine
      with CUDA.  If it works with the pip wheel, it gives GPU inference
      without `torch`.
- [ ] **The guide to the remote camera**: ask someone who does not know
      QVideo to follow `docs/remote.rst`.  The time to copy a frame through
      shared memory, and the delay of a frame and of a setting, are not
      measured.
- [ ] **A set of tests for real cameras**, skipped when there is none
      (`QVIDEO_TEST_HARDWARE` in `tests/test_qremotecamera.py` is a start).
- [ ] **Reports of cameras that work**, from the people who use them.  Start
      with an issue form on GitHub ("Camera report": backend, model, system,
      versions, and whether the picture looks right), with a link from
      `docs/compatibility.rst`.  If people use it, add
      `python -m QVideo --report`, which fills in the form in the browser for
      the user to read and submit.  QVideo sends nothing by itself, and the
      report leaves out serial numbers, names, paths and addresses.

---

## Web screen

It is provisional (`docs/stability.rst`).  Open:

- [ ] **The home-screen page.**  iOS keeps the storage of a page on the home
      screen apart from Safari's, so it has to pair again and cannot scan a
      code.  Try it, and decide between a typed code and a long-lived token
      for each device in the address of the shortcut.
- [ ] **A real certificate on a device.**  `fromTailscale()` has run only
      against a stand-in for the `tailscale` commands.
- [ ] **Sessions that survive a restart** (opt in), so that a restart does
      not need a new scan.
- [ ] **Marks in the message of their frame.**  The marks that the page draws
      (`setMarks`) are sent apart from the frames, so they are ahead of a
      slow video.  The `overlays` list in the header is reserved for marks
      that must agree with the frame, such as detected particles; nobody has
      asked for it.
- [ ] **Bandwidth.**  JPEG at 1280 by 1024 takes about 31 Mb/s at 30 frames
      a second, and several times that for speckle, for each viewer.  Try
      smaller and fewer frames first.  H.264 would need less, and https.
- [ ] **In a notebook**, the same page could show a remote instrument
      (anywidget).

---

## Asked for

**Hamamatsu cameras.**  A user has asked for them (the `DCAM-API`, through the
Python code of Hamamatsu's SDK, `dcamapi4-py` or `pyDCAM`; Windows and Linux).
Before starting, ask that user:

- [ ] Which model is it, and on which operating system?
- [ ] Can they run tests for us, and how soon after a change?
- [ ] What do they need first: frame rate, 16 bit frames, a trigger?
