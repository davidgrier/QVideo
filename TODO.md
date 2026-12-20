# QVideo — Future Work

Ideas for upgrades and extensions, in no particular order.

---

## Review of 2026-12-19: a plan  **Steps 0 to 3 done; 4 to 6 open**

A review of the whole project (architecture, names, API, missing
capabilities).  It found a sound design, with a registration-based camera
abstraction and a source, filter, consumer flow that are the strengths, and
organization that has outgrown itself.  Evidence: `lib/` has 38 files and
more than 9000 lines (the camera base classes, but also the whole web
subsystem, `dnn.py`, `imageops.py` and the launcher); module names follow
three conventions; the `Q` prefix marks widgets, plain `QObject`s and
threads alike; `VideoFilter` (logic) and `QVideoFilter` (widget) are easy to
confuse; `VideoFilter` is a `QObject`, which drags Qt into pure NumPy and
OpenCV code.  Steps, in order:

- [x] **0. Decided 2026-12-19: sources and sinks, with the hardware nouns
      kept.**  `lib/FrameSink.py` is built: the `source` property and the
      hooks `_attach` and `_detach`, used by `QVideoScreen`, `QWebScreen`,
      `QOverlayWidget` and `QRecorder` (`QFilterPipeline` keeps `upstream`).
      The `screens/` family exists with `QVideoScreen` (re-exported from
      `lib/`) and `QWebScreen`.  Recommendation, as it was made: keep the hardware nouns for what a user
      touches (`QCamera`, `QVideoScreen`, the recorder), and make the
      producer and consumer structure explicit underneath.  The contract
      already is `newFrame(ndarray, FrameInfo)` and the `FrameSource`
      protocol; what is implicit and inconsistent is the sink side
      (`screen.source = x`, `QWebScreen(source)`, the recorder, `QSnapshot`
      on a signal, overlays, the pipeline's `upstream`).  So: a `FrameSink`
      protocol, a `source` property that connects and disconnects
      `newFrame` (the rule "never bypass the source setter" in one place,
      in a small mixin), and a family package `screens/` beside `cameras/`,
      `filters/`, `dvr/` and `overlays/`, with `QVideoScreen` (Qt) and
      `QWebScreen` (web) as its two members.  Do not name anything
      `QScreen` (Qt has one).  A third kind of screen is not needed to
      justify the base class: two implementations share `source`,
      `framerate` and the newest-frame rule.
- [x] **1. Split `lib/`.**  *Web subsystem done 2026-12-19:* it is in
      `screens/web/` (`_screen`, `_page`, `_controls`, `_tailscale`,
      `_qrcode`), `QVideo.lib.QWebScreen` is a shim that warns, the tests,
      docs (`docs/api/screens.rst`), `CLAUDE.md`, READMEs and `pyproject.toml`
      follow.  `QVideoScreen` moved to `screens/qvideoscreen.py`
      (2026-12-19; `QVideo.lib.QVideoScreen` is a lazy alias that warns,
      and `lib` no longer imports `screens`).  `imageops` is Qt-free.
      `dnn.py` stays in `lib/` (decided 2026-12-20): it is Qt-free,
      one overlay uses it, and a home for it can wait until a filter does
      too.
      Original text: move the web subsystem (`QWebScreen`,
      `_webpage`, `_webcontrols`, `_qrcode`, `_tailscale`; about 2500
      lines) out of `lib/`, keep `QVideo.lib.QWebScreen` working with a
      `DeprecationWarning` (it is documented in `docs/streaming.rst`, and
      the tests patch its module constants, so the tests move with it),
      then consider `dnn.py` and `imageops.py`.  Update `CLAUDE.md`, the
      READMEs, `docs/api/`, `pyproject.toml` (packages and package-dir) and
      the module-versus-class caveat.
- [x] **2. One naming convention for modules, and a meaning for `Q`.**
      *Decided 2026-12-19:* `Q` marks a `QObject`; pure Python has none;
      applications and recipes are exempt; a module is named for its main
      class in lowercase, with the `Q` if the class has one (written in
      `CLAUDE.md`).  The shims go at the next major release, so the final
      names are used now.  In order, each step green and committed:
      - [x] classes: `CameraError`, `DriverError`, `DeviceError`,
            `OpenCVDevices` (the old exception names warn).
      - [x] modules of `lib/`, `dvr/` and `widgets/` and `QCamcorder` are
            lowercase (36 files, `git mv` through a temporary name).  The
            old paths that `docs/` names or QHOT uses
            (`QVideo.lib.QVideoFilter`, `QVideo.lib.QVideoScreen`,
            `QVideo.QCamcorder`) are answered by `_oldnames.py` with a
            warning; `QVideo.lib.QWebScreen` is a file of its own.  QHOT's
            `tests/test_qhotscreen.py` still imports the old
            `QVideo.lib.QVideoScreen` path: it should use
            `from QVideo.lib import QVideoScreen`.  *Left:* `VideoFilter`
            takes the module `videofilter.py` in step 3.
      - [x] `VideoFilter`/`QVideoFilter` pair: two modules (step 3).
- [x] **3. A plain-Python `VideoFilter`** (2026-12-19).  `lib/videofilter.py`
      (`VideoFilter`, `FilterCode`, `prepare`, `renderPipeline`) and
      `lib/referencefilter.py` have no Qt object; the widgets stay in
      `qvideofilter.py` and `qreferencefilter.py`.  `ReferenceFilter` has no
      `captured` signal (its only use was to grey out *Capture*, which
      now stays enabled: pressing it again starts over).  A
      filter runs and pickles without a `QApplication`.  `Filter()` builds
      a filter from the `filterClass` of its widget, so it needs
      no `QApplication` either; `imageops` is Qt-free (`imagefile` writes
      files).
- [ ] **4. Missing capabilities, in this order** (the saturation indicator
      and spatial calibration are designed in "Saturation and spatial
      calibration: a design note" below): a documented recipe for
      hardware trigger and strobe (many GenICam cameras expose them as
      properties already); a saturation indicator on the screen; spatial
      calibration (pixel size, a scale bar, a measurement overlay; ideas #4
      and #6 of the feature list); frames paired across cameras by hardware
      timestamp (wait for a collaborator who needs it).
- [x] **5. `@Slot` methods instead of plain-method and lambda connections**
      (done 2026-12-20).  A plain method or a lambda makes a
      `PyQtSlotProxy`, and destroying the sender queues a call to it (see
      "Flaky CI jobs"); a `@Slot` method is a direct connection and queues
      nothing.  It turned out smaller than planned: the filters had them
      already.  Now every connection of a signal to a method of a `QObject`
      in `lib/`, `filters/`, `screens/`, `widgets/`, `dvr/`, `cameras/` and
      `demos/` is to a `@Slot` (20 methods decorated; the lambdas that call
      a method of their widget became slots, `sender()` finding the radio
      button in `RGBFilter` and `SampleHold`), and `tests/test_slots.py`
      reads the sources and fails on a new plain one.  Left alone, on
      purpose: closures that clean up (`destroyed.connect(lambda: ...)`),
      the per-prompt closure of `QWebShareDialog`, `list.append`, and the
      plain-Python `_Launcher` and remote `Worker`, which have no slots.
- [ ] **6. Decide what the web screen is:** a sub-package of `screens/`, or
      its own optional package.  It is about 2500 lines, provisional, and
      the area with the most open items that need real devices.  Decide it
      from "Streams across machines: a design note" below, not from its
      size; until then it stays in `screens/web/`.

---

## Streams across machines: a design note  **Draft 2026-12-20; nothing built**

*The idea.*  The sources, filters and sinks of a video stream may sit on
different machines, and an application assembles them as it does on one
(`screen.source = pipeline`), without knowing where each part runs.  Two
parts of QVideo already cross a boundary: `QRemoteCamera` (a source in
another process) and `QWebScreen` (a sink in a browser).  They are the two
ends of the idea, and neither is the general case.

*What exists, side by side.*

| | `QRemoteCamera` (`lib/remote/`) | `QWebScreen` (`screens/web/`) |
|---|---|---|
| role | source (a camera) | sink (a viewer) |
| boundary | process, one machine | network, to a browser |
| frames | raw pixels in shared memory, announced by datagram | JPEG, 8 bit, one WebSocket message each |
| fidelity | exact (`uint8`, `uint16`) | lossy; 16 bit is leveled to 8 |
| metadata | `FrameInfo` rebuilt in the proxy; shape events | JSON header with levels, size, index |
| control | the whole property protocol (`describe`, `get`, `set`, `watch`, ...) | an exposed subset, gated by `_controls` |
| trust | the parent starts the worker | pairing, cookie, https for control |
| far end | QVideo | not QVideo |

Both obey the `FrameSink` / `QVideoSource` vocabulary on the QVideo side, so
the rest of the framework does not know that they are special.  That is the
part that works.

*What is missing for the general case* (a source on A, a filter on B, a
recorder on C):

1. **A transport between QVideo nodes** that carries frames, `FrameInfo` and
   the camera events (`shape`, `changes`, `lost`, `error`) over a network
   instead of shared memory.  The events and the request protocol of
   `lib/remote/protocol.py` are already plain data and transport-independent;
   only the ring (shared memory) and the Unix sockets are local.
2. **A source that stands for a remote stream.**  `QRemoteCamera` is one, for
   a camera in a worker.  A stream that has already been filtered has no
   camera behind it: it needs a `QVideoSource` fed by the network, with
   no property protocol (or with the properties of the camera at the far end,
   when there is one).
3. **A sink that publishes a stream** to another QVideo node, beside the
   sink that publishes to a browser.  The two share what `QWebScreen`
   already does well: the newest frame only for a slow reader, no work while
   nobody watches, a session that can be refused.
4. **Pairing and encryption that are not specific to a browser.**  `QWebScreen`
   has them (secret, cookie, tier 1 and tier 2 of `docs/streaming.rst`); a
   node-to-node link needs the same questions answered and should not answer
   them a second time.

*Choices that the design has to make, with a first inclination.*

- **Lossless first.**  A QVideo-to-QVideo link carries the pixels as they are
  (optionally compressed without loss) and `FrameInfo` whole, including
  `hardware_timestamp` (which is the precondition of frames paired across
  cameras, step 4).  JPEG stays the business of the browser sink.
- **One wire, two framings.**  The WebSocket message of the web screen (a
  length, a JSON header, a payload) is already close to what a node link
  needs.  A node link would use the same header with a payload of raw
  or losslessly compressed pixels.  Check this against the page's needs before
  settling, because the page cannot read the raw payload.
- **The clock.**  `FrameInfo.timestamp` is `time.perf_counter()` of the host
  that read the frame: it means nothing on another machine.  A link needs a
  clock offset (a few round trips, as NTP does) or the wall clock
  (`wallclock`), and a statement of the error it leaves.
- **Loss.**  A network drops and delays frames where shared memory does not.
  The contract is the one of `QFilterPipeline` and the web screen: the newest
  frame wins, the index of `FrameInfo` shows the gap.  A recorder over a link
  must say so.
- **Direction of control.**  A browser asks and an operator answers.  A node
  that holds a camera must say who may change it; reuse `_controls` (the gate
  that coerces what a page sends) rather than a second one.
- **Discovery** (finding the nodes) is a different problem and not needed to
  start: an address and a secret are enough.

*What this says about the location of `screens/web/`.*  The web screen is one
transport (to a browser) of a family whose other members have no home yet.
The part that is specific to a browser is the page, the pairing dialog and
the JPEG; the server, the sessions, the secret, the TLS tiers and the
newest-frame policy are not.  So the likely shape is a package for the
streaming machinery (name open: `net/`, `streams/`), with the browser screen
and, later, the node link in it, `screens/` keeping what a person watches in
a window.  That is a move of 2500 lines for a design that does not exist yet;
do not move it before the first node link shows what is really shared.

*Status 2026-12-20: the module is split, the package is not moved.*
`screens/web/_screen.py` was 1,213 lines; it is 631 (130 of them its
docstring), and `QWebScreen` is only the `QObject` that delegates.  The
pieces are plain Python with their own tests: `_access.py` (secret, pairing,
sessions, rate limit), `_broker.py` (control policy and the traffic between
camera and pages), `_server.py` (the aiohttp application, `Hub`, `Client`),
`_tls.py`, `_frames.py`.  Of these, `_access`, `_tls` and most of `_server`
are what a node link would share; `_page.py`, the JPEG in `_frames.Encoder`
and `_qrcode.py` are the browser's.  The move that the paragraph above
describes is now a `git mv` of files, not a split.

*Order.*
1. Write the protocol of a node link as a module docstring, in the manner of
   `lib/remote/protocol.py`, before any code (frames, `FrameInfo`, clock,
   events, loss, who may control).
2. A sink and a source for one link on a loopback, in the tests, with the
   noise camera, through `tests/conformance.py` as `QRemoteCamera` is.
3. Only then, extract what the web screen and the link share, and decide the
   name and the place of the package.  Step 6 is decided there.

*Not decided:* whether a node link needs the property protocol at all (a
filtered stream has no camera); whether the worker of `QRemoteCamera` should
speak the same wire, so that a camera in another process and a camera on
another machine are one case; the cost of lossless frames on a wireless
network (a 2 megapixel `uint16` frame at 30 fps is 120 MB/s raw).

---

## Saturation and spatial calibration: a design note  **Draft 2026-12-20; nothing built**

Two capabilities that every measuring application needs, and that each would
otherwise invent for itself: *is the picture clipped?* and *how big is a
pixel?*  Neither needs hardware beyond a camera, both belong to the core
(sources, screens, recordings), and neither is specific to a field.  The
first is small and comes first.

### 1. A saturation indicator

*What it is.*  A display aid, in the manner of `colormap` and `levels`: it
marks the pixels that are at the white level and says what fraction of the
frame they are.  The data are not changed.

*Why it matters.*  A clipped pixel has lost its value, and a measurement
that uses it is wrong without saying so (a fit to a hologram, a threshold, a
flat field).  The camera hides this: auto exposure and a 12 bit sensor in a
`uint16` frame both make a frame that looks fine.

*The white level* is `FrameInfo.levels[1]` when the frame has levels (a 12
bit camera in `uint16` has `4095`), and the maximum of the dtype otherwise
(255 for `uint8`).  A color frame is clipped where any channel is.  The black
level gets no indicator: it is a property of the dark, not of the exposure.

*Design.*
- `imageops.saturated(frame, levels=None) -> ndarray[bool]` and
  `imageops.saturation(frame, levels=None) -> float` (the fraction).  Plain
  Python, with `cv2.compare` (not NumPy on a whole image: see the filters
  rule in `CLAUDE.md`), so a script or the `Camera()` proxy has them with no
  screen, and the "Help a user choose settings" note, which wants the
  saturation fraction of a few frames, gets the same function.
- `QVideoScreen.saturation: bool`, off by default.  When it is on, a second
  `ImageItem` above the picture shows the mask through a two-entry lookup
  table (transparent, red) with levels `(0, 1)`, so the colormap and the
  levels of the picture are not touched and no loop runs in Python.  The
  screen computes the mask from the frame it shows, only while the indicator
  is on, and only for frames that it draws (it already drops frames at its
  `framerate`).
- `QVideoScreen.saturated` (the fraction of the last frame, `None` while the
  indicator is off) and a signal `saturationChanged(float)`, declared on
  the screen, which is the one class that needs it (no signal on a base
  class for one consumer).  The status line of `QCamcorder` shows the number
  and turns it red above a threshold (default 0.1%, a property).
- A key and a menu entry in `QCamcorder`; nothing in the camera tree.

*Cost.*  One compare of the frame and one `ImageItem` update when it is on:
about a millisecond for 4 megapixels.  Nothing when it is off.

*Not decided.*
- The indicator looks at the frame that the screen shows.  Behind a filter
  that rescales to 8 bits or blurs, that is not the frame that the sensor
  saw.  Recommendation: say so in the docstring and keep it simple; an
  application that filters and still wants the sensor's saturation measures
  the source (`imageops.saturation` on `newFrame` of the camera's source).
- Whether composite mode (the recording of the annotated scene) includes the
  red marks.  It renders what the screen shows, so it would; that is
  probably right and must be written down.
- Whether the web screen shows it.  Later, through the JSON header, with the
  other overlays.

### 2. Spatial calibration

*What it is.*  A length per pixel, known to the source, carried with the
frames, drawn as a scale bar, used by a ruler, and written into recordings.
It is the one number that turns an image into a measurement.

*Where it lives*, the real question.  Three places were considered:
- *On the camera* (a registered property).  No: a camera does not know the
  optics, and `registerProperty` is for what the device does.
- *On the screen only.*  Easy, but a recording, a web page and a script
  would not have it.
- *On the frames* (`FrameInfo.scale`), set by the source.  Recommended: the
  pipeline passes `FrameInfo` through unchanged, a recorder can write it, a
  web header can carry it, a script that reads `Camera()` frames has it, and
  it follows the rule that already holds for `levels` (a property of the
  frame that the camera or the user supplies).

*Design.*
- `videotypes.Scale`: a frozen dataclass `(size: float, unit: str)`, the
  length of one pixel (`Scale(0.048, 'um')`).  `FrameInfo.scale: Scale |
  None = None`.  The unit is text, because the lab's units differ (um for a
  microscope, mm for a bench); the code never converts, except to choose the
  round number of the bar.
- `QVideoSource.scale`, settable (a `Scale` or `None`); the capture thread
  puts it into every `FrameInfo`.  A camera may offer a default (a backend
  that knows its pixel pitch), but none does today, so nothing is added to
  `QCamera`.  Remembered per camera with `lib/_settings`.
- `QVideoScreen.scaleBar: bool`, off by default: a bar in a corner of the
  view with a rounded length (1, 2 or 5 times a power of ten, about 15% of
  the width) and its label (`50 um`).  It is a graphics item of its own,
  not `pg.ScaleBar`, because that labels view units, and the view must stay
  in pixels: the overlays (`QTrackpyWidget`, `QYoloWidget`) draw in pixel
  coordinates.  The bar is part of the scene, so composite recordings carry
  it, which is what a figure wants.
- A **ruler**, `QVideoScreen.addRuler()`: a line with two handles
  (`pg.LineSegmentROI`) whose length is shown in the unit.  Dragging it over
  a feature of known size also *sets* the scale: "this is 10 um" (`set the
  calibration from the ruler`).  This is the practical way to calibrate, so
  it belongs with the first version.  Area, angle and a list of
  measurements are out of scope (they are application work).
- Recordings: HDF5 gets the attributes `pixel_size` and `pixel_unit` next to
  `levels`, in the format that already stores per-file attributes; a reader
  returns them.  OpenCV and PyAV containers store no frame metadata today
  and still do not; the scale is then lost in the file.  A JSON sidecar is
  the open item below.
- The `Camera()` proxy gets `camera.scale`, and the frames that it returns
  keep the `FrameInfo`.

*When a calibration stops being true.*  A pixel changes size when the camera
bins or decimates or when the optics change; a region of interest (a crop)
does not change it.  A filter that resamples (`CircleTransformFilter` works
at half size but scales back; none changes the frame size otherwise) must
carry the new scale; the rule goes into `VideoFilter`'s documentation.  For
the camera, a property that changes the sampling (a binning or decimation
property of GenICam; OpenCV's `resolution`, which can change the sensor
area read) clears the scale with a message, because guessing wrong would
print a wrong number on a figure.  The set of such properties is a class
attribute of the backend, like `shapeProperties`.

*Not decided.*
- Whether the pixel size is entered as a number, as a camera pitch and a
  magnification (the usual way in a lab, `pitch / magnification`), or both.
  Recommendation: the `Scale` takes the number; a helper does the division.
- Whether a recording in a video container writes a JSON sidecar.  Earlier
  work (the metadata of recordings) found a sidecar awkward to keep next to
  a file that is moved.
- Non-square pixels (a rare camera).  Not supported; a `Scale` is one
  number.

### Order and cost

1. `imageops.saturated`/`saturation` with tests; `QVideoScreen.saturation`
   and the status line; a section in the docs chapter on the screen.  One
   session.  A minor release (new API).
2. `Scale`, `FrameInfo.scale`, `QVideoSource.scale`, the HDF5 attributes and
   the reader, with the conformance and remote tests (a `FrameInfo` crosses
   the worker: `lib/remote/protocol.py` must carry the scale).  A minor
   release.
3. The scale bar and the ruler on the screen; the key in `QCamcorder`; the
   web header later.  Render the screen to a PNG and look (the lesson of
   4.6.0).
4. Update `CLAUDE.md`, `docs/`, the READMEs of `lib/` and `screens/`.

Each step is useful alone, and nothing here changes a camera backend.

---

## Flaky CI jobs  **Open: a hazard in the pipeline; the crash near `test_launch.py` is mitigated in the tests (2026-12-19)**

Crashes of the suite in CI have had three causes so far (one is fixed).

- **`QMutexLocker` in the pipeline (2026-11-08, fixed).**  Python 3.14 and
  3.13 / PyQt6 on Ubuntu each segfaulted once, about 27% into the suite.
  Reproduced with a stress script (pipelines made and stopped while a thread
  emits frames): the crash was inside `QMutexLocker`, and the pipeline,
  `QVideoSource` and `QFrameRelay` now use Python's locks (0 crashes in 160
  runs, from about one in three).
- **The receiver of a direct connection, destroyed while a thread emits
  (2026-11-23; found, fixed in 4.30.1, and reverted 2026-11-24; open).**
  The stage of a `QFilterPipeline` is the receiver of a direct connection to
  the `newFrame` of its source, so its slot runs in the thread of the source,
  and a Qt object that is destroyed while another thread is about to call it
  crashes the interpreter.  `TestWhileFramesArrive`, which made and stopped a
  pipeline every few milliseconds while a thread emitted flat out, crashed
  PySide6 in CI and in 25 of 25 runs on a Mac.  It is not PySide6's alone: a
  bare `QObject` slot in a stand-alone script (no QVideo) crashed PySide6 in
  10 of 10 runs and PyQt6 in 2 of 10.  A function or a bound method as the
  receiver does not help, because PyQt and PySide make a proxy object for it,
  and the proxy is destroyed just the same (a function survived 30 of 30 runs
  of a script that never ran an event loop, and crashed in the suite, which
  does; probably the proxy is deleted later, which was not checked).  A
  receiver that is never destroyed survived every test.  4.30.1 had a fix:
  `_Tap`, one long-lived receiver for each source, to which a stage adds a
  plain Python inbox and from which it takes it away (commits `e2c2c84` and
  `ff0c752`).  **It was reverted** because it added about 80 lines to a simple
  module to remove a hazard that needs a pipeline to be dropped while its
  source emits: a change of camera, or the end of the program.  Without it, at
  the pace of a person (five pipelines dropped and three changes of source
  while a thread emits 200 frames a second), PyQt6 failed in 0 of 40 runs, and
  PySide6 in 13 of 40 when the two tests ran together (0 of 30 and 1 of 30
  alone, which was not explained).  Those two tests are skipped under PySide6.
  So **under PyQt6 the hazard is real and rare; under PySide6 a pipeline that
  is dropped while its camera streams can crash the program.**  A way to
  protect the resources that are at risk, that is simpler than `_Tap`, is
  wanted.  What is known: a receiver that is not destroyed while the source
  can emit is safe; `disconnect` does not make a receiver safe to destroy; the
  connection of `shapeChanged` to the stage is direct too, for the same reason
  (the stage lives in a thread with no event loop, so it cannot be queued).
- **A crash with no stack, near `test_launch.py`, on PyQt6 (mitigated in the
  tests 2026-12-19; cause open).**  It struck on 2026-11-13 (Python 3.13 /
  PyQt6 on Ubuntu, about 26% into the suite, on the merge commit of 4.26.1;
  the rerun passed) and, on a Mac, on 2026-11-24 and 2026-12-19: `<invalid
  frame>` at 27 to 28%, in `tests/test_launch.py::TestLaunch::
  test_a_bad_argument_ends_the_program_with_its_message`, right after
  `tests/test_laplacian.py`.  It is **not new**: 1 of 5 full runs of v4.29.0
  crashed there.  What was found on 2026-12-19:
  - *A reproducer.*  `gc.set_threshold(5, 2, 2)` (a conftest plugin) and
    the 49 test files before `test_launch.py`, three runs at a time, crash in
    about one run of four (3 of 4 on the first try); `test_launch.py` alone
    never does, and a set of 16 earlier files (demos, conformance, filters,
    imports) was the smallest that still crashed.  No thread is alive when it
    happens.  Under `lldb` and under `sys.setprofile` it does not (4 of 4 and
    3 of 3 clean).
  - *The stack:* `QCoreApplication.processEvents` delivers a queued call to
    a `PyQtSlotProxy` (no parent), and the Python call that follows dies with
    an invalid frame.  The event is the first one that the test delivers.
  - *The queued calls:* 302 tests leave them after they finish (hundreds in
    the demo and filter tests, one in each `QLaplacianFilter` test).  A
    signal that is connected to a plain method or a lambda goes through a
    `PyQtSlotProxy`; destroying its sender (a pyqtgraph `SpinBox`) queues a
    call to the proxy, one for each connection.  A connection to a method
    that has `@QtCore.Slot` is direct and queues nothing.  A script that
    only builds and drops such widgets under the same GC setting did not
    crash in 9 runs, so there is no small example yet.
  - *Not the cause:* keeping every `_Launcher` alive (4 of 12 crashed, 2 of
    12 without) and the PyQt6 version: 6.10.0 to 6.12.1 crash in about 25%
    (15 of 60), 6.9.1 in 2 of 36 (6%), so pinning cannot remove it.
  - *The mitigation:* `tests/conftest.py` runs `processEvents()` after every
    test (an autouse fixture), so the queued calls are delivered while the
    objects behind them are alive.  0 crashes in 33 GC-stress runs with it
    (21 with a plugin, 12 with the fixture), against about 20 to 25% without.
  - *Open:* what exactly dies.  The tests are the trigger (they leave
    hundreds of queued calls and never run an event loop for long), but the
    invalid call is inside PyQt's slot proxy, and a program that destroys a
    widget with such connections shortly before it quits could in principle
    do the same; no such crash has been reported.  Next: a debugger that
    survives the timing (or logging in `PyQtSlotProxy`), and a smaller
    reproducer for a report to PyQt.  Replacing plain-method and lambda
    connections with `@Slot` methods in `filters/` and `lib/` would remove
    the proxies, at the price of a large change.

Differences of PySide6 that made tests fail there and not under PyQt6, found
on 2026-11-24 when the suite ran to its end under PySide6 for the first time
(it passes in full on a Mac, three runs; on Linux in CI it still crashes at
random: of the five runs after the fix of 4.30.1, three segfaulted, each in a
different place, 33% in `test_qcamcorder` (a rerun of that commit passed),
22% after `test_filterrackdemo` and 95% in `test_uniformitywidget`, and two
passed.  The crashes after the fix are in widgets that build pyqtgraph plots,
like the one that `CLAUDE.md` describes, and none is in the pipeline):

- A lambda that is connected to the signal of an object that lives in another
  thread runs in that thread; PyQt runs it in the thread that connected.  A
  pipeline's stage lives in the pipeline's thread, which has no event loop, so
  the lambda never runs.  Connect a slot of an object of the receiving thread.
- A subclass's override of a slot is never called when the sender lives in
  another thread (a camera lives in the thread of its source); the slot of the
  base class is.  `QCameraTree` connects to `_onPropertiesChanged`, which no
  subclass overrides, and that calls the overridable `_showChanges`.  Other
  connections in `lib/` to a slot that a subclass overrides may be
  affected; only the one that a test caught was changed.
- `QImage.constBits()` is already sized in PySide6 (`setsize` is PyQt's).

- **A test of ours that raced (2026-11-24, fixed).**
  `test_a_dead_worker_is_an_error_not_a_hang` failed in the `pyqt6,yolo` job
  (the one that counts) on a commit that changed only `TODO.md`.  After the
  worker was killed, the test read once and then waited for the private
  `_lostReason`; if the listener thread noted the death before that read, the
  read made it the loss of the camera (`_deviceLost`), which closes the camera
  and clears the reason, so the test waited 10 s for a value that was gone.
  It passed whenever the read came first, and the listener is usually the slower
  (0 failures in 30 runs on a Mac), which is why it showed once.  It now reads
  until the public `lost` signal has come, once.  Reproduced by making the
  listener first.  The same commit had the PySide6 job segfault at 22% of the
  run, after `tests/test_filterrackdemo.py`, and the next commit's at 95%, in
  `tests/test_uniformitywidget.py`, so PySide6 still crashes at random in
  places other than the ones found.  Since 2026-12-19 the PySide6 job runs
  weekly, not on each push (see "Other jobs").

Other jobs:

- **The matrix was trimmed 2026-12-19** (12 jobs to 6).  `test.yml` runs on
  each push: Lint, Types, Python 3.11 and 3.14 / PyQt6, 3.12 / PyQt6 with
  `yolo` (coverage), and 3.11 / PyQt5.  `experimental.yml` runs weekly (Monday
  06:00 UTC) and on request: Python 3.15, 3.12 and 3.13 / PyQt6, 3.14 /
  PyQt5, 3.12 / PySide6 and 3.12 / Windows.  Fewer jobs per push means fewer
  chances to meet the open crashes above; it does not fix them.  The first
  run of the trimmed workflow passed all 6 jobs.  The weekly workflow has not
  run yet; check its first result.
- Python 3.11 / PyQt5 has failed intermittently.
- Python 3.15 fails to install: `h5py` has no wheel there and needs HDF5.
  It runs weekly, and so does PySide6 (until it has been green for a few
  releases).
- Two flakes that were the tests' own are fixed: the page that waits 100 ms
  for changes to arrive (`test_changes_that_come_fast_reach_a_page_...`, a
  longer hold in the test), and the Windows job, which skipped the worker
  tests of `QRemoteCamera` except one class (now skipped too).
- `-X faulthandler` stays in the CI, and prints the test that was running if
  a segfault returns.

---

## Polish after the review of 2026-11-03

The review of 2026-11-03 kept to what the CI then checked (`ruff` with
pyflakes, bugbear and the line length).  A stricter pass (`ruff --isolated --select
E,W,F,B,SIM,C4,C901,PIE,RET,UP,PERF,PLR,RUF,PLW`) finds these; fix them
together.  CI now enforces `SIM` (but `SIM905`), `PERF`, `PIE`, `RUF012`,
`PLW2901` and `UP037` for the package, not for the tests:

- [x] Done 2026-11-04: `contextlib.suppress`, constants as tuples or
      `ClassVar`, overwritten loop variables, `.get(x, None)`, `None` last
      in a union, quoted annotations that did not need quotes, the
      docstrings that no base class supplies (what is left is `to_code`
      and `run` overrides, which inherit theirs).  The `lambda: saver.wait()`
      in `dvr/QCircularDVRWidget.py` stays: `destroyed` passes the object,
      which `wait` must not receive.
- [x] Decided 2026-11-06, no change: wide signatures (`QRemoteCamera`,
      `QOpenCVCamera`, `QPicamera`, the trackpy overlay).  Every argument is
      a keyword-only option that stands alone; a config object would add a
      layer and lengthen the call sites.
- [x] Decided 2026-11-06, no change: `QVideoWriter.framenumber` stays.  It
      is documented public API on the writer, the readers, `QPlayer` and
      `QDVRWidget`, and it is a count, where the signal `frameNumber` is an
      event.  A rename would be breaking for little gain.
- [x] Decided 2026-11-06, no change: the snake_case public parameters of
      filters (`sigma_s`, `block_size`, `low_sigma` and so on) are
      constructor keywords with the names of OpenCV and the literature.
      `CLAUDE.md` says so now; it had said that `VideoFilter` is not a Qt
      class, which it is.

Things noticed, not changed:

- [x] Done 2026-11-06: `interactive.live_view` reads and encodes each frame
      in a worker thread (`asyncio.to_thread`), so the kernel no longer waits
      for the camera.
- [x] The Genicam and Viva cameras repeat the alias tables, the USB speed
      check and the registration of aliases.  Decided 2026-11-04 to leave it:
      they are complementary backends, and one may be dropped.

---

## An image saver for `QSnapshot` and for applications  **Built 2026-11-07**

`QSnapshot._save` turns an array into a file, but only for frames that it
caches from a signal, only in the home directory, and it only logs a failure.
Other applications that import QVideo (QHOT saves the video and the pattern
on its SLM) pull an image on demand and want every outcome in the status bar.
The saver takes the image as an argument, so any array can be saved.

- [x] **`imageops.save_image(image, filename, levels=None)`**: the array to
  file step, with no widgets.  `(H, W)`, `(H, W, 3)` and `(H, W, 4)` arrays of
  `uint8` become a `QImage` (the format follows the extension), and `uint16`
  gray is saved as it is now by `QSnapshot` (16 bit PNG or TIFF, stretched by
  `levels`).  It raises and does not log: `ValueError` for a dtype or shape
  that cannot be saved, `OSError` if the file cannot be written.
- [x] **`QImageSaver`** (`lib/`, a `QObject`): `save(image, filename=None,
  ask=False) -> str | None` returns the path, or `None` if the user cancelled.
  - A filename is used as given.  Without one the name is
    `<prefix>_YYYYMMDD_HHMMSS.png` in `directory`, and an existing file is
    never overwritten (a suffix is added).
  - `ask=True` opens the save dialog, with that timestamped name as the
    default.
  - `message(str)` reports each outcome ("Saved ...", "Could not save ...:
    reason"), so that the status bar of a `QCamcorder` or `QMainWindow` shows
    it.
- [x] **`QSnapshot` uses it** and keeps what is its own: the cache and the
  shortcuts (`snap` calls `save`, `snapAs` calls `save(ask=True)`).
  `QCamcorder` connects `message` to its own.  This settles the `uint16`
  question in one place.
- Test: the pixels read back from the file equal the array, for gray, RGB and
  RGBA; an array that is not contiguous; a path that cannot be written; the
  default name, the suffix when it exists, the cancelled dialog, and the
  message of each outcome.

---

## The tree shows what the camera did on its own  **Done for Viva 2026-11-08**

`QCameraTree` read the camera back only after a change made in the tree, so
a camera that changes by itself was not followed: `ExposureAuto = Once`
resets to `Off` within a second but the tree kept showing `Once` (and
choosing `Once` again did nothing), and the exposure time and gain after an
automatic sweep were the old ones.

The first idea was a timer in the tree.  The better one (David's) is to ask
the camera: viva-genicam tracks the invalidator map (`changed_since` after a
write) and the `PollingTime` that the XML declares for features that change
by themselves (`poll()` names those that are due).  Measured on the
Blackfly S (`devel/vivaprobe.py`): `ExposureAuto`, `ExposureTime`,
`GainAuto` and `AcquisitionResultingFrameRate` declare 0.5 s, and a read
returns the camera's value only after that time.

- [x] `QCamera.watch(names)`, `_changes()` (called by `saferead` after each
  frame, holding the lock) and the signal `propertiesChanged(dict)`.
- [x] `QVivaCamera._changes`: asks only when something can change (a write
  that touches a watched feature, directly or through `changed_since`, or an
  `...Auto` mode that is not `Off`); then `poll()` twice a second, the
  watched features that are due, one hold of the camera, only values that
  differ; it looks again at what is writable; it stops after two polls
  without news and no automatic mode on.
- [x] `QCameraTree` watches what it shows, applies the signal without
  sending it back, and reads its properties with `QCamera.snapshot` (one
  hold) after an edit.
- [x] **On the camera** (`devel/vivafollow.py`, 2026-11-08): with the
  signal, the tree shows `Off` and 14998 µs, writable, half a second after
  `Once`; without it the tree stays at `Once` and 2001 µs.  The frame rate
  is the same (67.8 against 68.0 a second while settling, 66.2 against 66.0
  idle).  `devel/vivaidle.py` counts the polls: none idle, 2 or 3 after a
  write, 2 a second under `Continuous`, none again after `Off`.
- [x] Decided 2026-12-19, no change: use the invalidator map after the
  user's own writes (`changed_since`).  The tree reads back all that it
  shows, which one snapshot makes cheap; the map would name only the
  dependents and add a second path that must agree with the full read.
  Revisit only if the snapshot is measured to cost something.
- [x] **Genicam (Harvesters)** (2026-11-08): `QGenicamCamera._changes`
  with the same arm, poll, quiet rule as Viva, `NodeMap.poll(ms)` in place
  of `changed_since` (the binding reports neither `polling_time`, which is
  -1 for every node, nor which nodes are due, so it reads every watched
  node and ignores counters and temperatures when it decides whether
  anything is going on); a `changes` event from the worker, re-emitted by
  `QRemoteCamera`; the 200 ms GUI-thread poll and the worker's push are
  gone.  Checked on the Blackfly S through the worker
  (`devel/genicamfollow.py`).  Without `NodeMap.poll`, `ExposureAuto`
  stays `Once` for ever, so the Genicam tree did have the bug in a
  weaker form (it went stale until something else moved).
- [x] Genicam: read only what can change (2026-11-08).  `node.polling_time`
  is 500 or 1000 on the 24 private nodes that the camera polls (the
  earlier probe looked at public nodes only, and found -1), and their
  `pDependent` names the features that depend on them.  The camera scans
  the map once at open (35 ms) and `_changes` reads only the watched
  properties among them: 27 of 201 on the Blackfly S, 12.9 ms a poll
  against 25.3 ms, twice a second while armed.  The saving is a half, not
  more: the polled nodes are real reads from the device.  What is left
  is to leave the free-running ones (uptime, counters; 16 of the 27) out
  of the poll that keeps it armed, which would freeze their display while
  armed; not done.
- [x] Share the arm, quiet and automatic-mode policy of Viva and Genicam in
  a helper: **decided against** (2026-11-08).  The two backends stay
  independent, even where they are interoperable, because one of them may be
  dropped; each keeps its own `_changes`, and likewise `_pixelLevels`.

---

## Limit the work of the filter pipeline  **Newest-frame and queue built; a limit to the screen's rate decided not built (2026-12-19)**

**State of the pipeline (2026-11-24).**  There are three things that it could
filter, and the code does two:

- *Every frame:* `depth` greater than 1 keeps a bounded queue, drops the oldest
  waiting frame when it is full and counts the drops in `framesDropped`.  This
  is for a recording.
- *As many as it can filter without piling up:* the default, `depth=1`.  Only
  the newest frame waits, so a pipeline that is behind takes the latest frame
  and an interactive display never lags.  The frames that it skips are
  counted.  `QFrameRelay` does the same for the GUI thread.  This is what is
  built, and it is why the display was never jerky in the measurements below.
- *Only the frames that the screen will show:* **not built.**  The pipeline
  does not know the rate of the screen.  `QVideoScreen.framerate` limits what
  is displayed (a frame that comes too soon waits as the newest pending one),
  and the pipeline filters the frames that arrive meanwhile and the screen
  then does not show.  This is the CPU, heat and interpreter lock of the
  measurements below, and nothing else.

The third is **decided 2026-12-19: not built.**  The gain is CPU, heat and
the interpreter lock, never speed or smoothness, and a limiter that picks
frames by arrival time made the cadence worse.  The reasons are under the
table, with the two measurements of the cost of a tree on the Flir, which
moved to their own section below.


The pipeline runs its filters on every frame that the camera delivers, even
when the screen can show fewer.  Measured with the Noise camera (500 fps,
248 delivered), a trivial filter and an offscreen screen that shows 81 a
second: 67 % of the filter calls were never shown; at 116 delivered, 30 %.
With a blur in OpenCV the whole process used 291 % of a CPU and, with 30
frames a second let through, 109 %.  The display was not jerky without a
limit (the gaps between displayed frames had a standard deviation of 1 to
2 ms), and the heartbeat of the GUI did not improve with one.  A limiter
that picked frames by arrival time inside the worker made the cadence
worse (4 to 7 ms).  So the gain is CPU, heat and the GIL, not speed: with
`depth=1` a saturated pipeline already takes the newest frame, and its
output rate is one over the time per frame.

**Measured on a camera, 2026-11-04** (Flir Blackfly S, 1280x1024 Mono8, the
chain of `QCamcorder -f`; frames counted by a slot in the GUI thread, six
seconds a stage, two runs).  At 66 frames a second, a dark scene, nothing
could be told from the noise (the same configuration varied by 6).  At about
145 frames a second, a lit scene, the chain loses frames and the loss
repeats:

| Stage | Run 1 | Run 2 |
|-------|-------|-------|
| source only | 144.7 | 147.2 |
| source and display | 129.2 | 135.7 |
| tree, polling | 125.7 | 127.5 |
| tree, polling stopped | 135.7 | 136.3 |
| tree and display | 110.8 | 114.3 |

The display costs 8 to 10 %, the polling of the tree 7 %, and a tree with
the polling stopped another 7 % that nothing explains yet.  The program
receives fewer frames, so this is more than a lower displayed rate.
`QVideoScreen(framerate=30)` gave back the cost of the display (144 against
133 frames a second); `framerate=60` did not measurably (135), and with the
tree present neither helped (114).  The scatter between runs is about 5.
Watching 201 nodes instead of the 17 of the Flir tree cost 11 % at 66
frames a second, and 40 nodes 1.5 %, so the cost is not simply the number of
nodes.  The window of `QCamcorder` alone was too noisy to use (120 and 138).

- [x] Decided 2026-12-19, not built: the limit.  It would save CPU only; a
      recorder that takes the filtered stream needs every frame, so the
      limit would have to be off while one runs, and `fps` of the pipeline
      would have to follow it, or the file would declare the rate of the
      camera and play too fast.  If it is ever needed, pass every Nth frame
      by `FrameInfo.index`, as `nskip` does for the recorder: exact, and no
      clock.  The limit of the pipeline and `framerate` of the screen should
      then be equal, or only one of them set, so that they do not beat.
- Revisit only if QHOT shows an uneven display: filters about as slow as
      the camera period, where the pipeline picks frames unevenly in capture
      time, or a filter in pure Python in a busy application, where the
      pipeline thread competes with the GUI for the interpreter lock.  That
      is a measurement in QHOT, not here.

---

## A tree costs frames on the Flir  **Open; needs the Blackfly S**

From the measurements of 2026-11-04 in "Limit the work of the filter
pipeline" (about 145 frames a second, 1280x1024 Mono8): a tree whose
polling is stopped still costs about 7 % of the frame rate, and nothing
explains it yet.

- [ ] Find where the other 7 % goes when a tree exists and nothing polls:
      the settings that `QFlirTree` applies to the camera, the widget, or
      the capture thread's competition for the interpreter lock.
- [ ] Measure again with a steady scene and a fixed exposure, so that the
      camera's own rate does not move, and with more runs (the scatter
      between runs was about 5 frames a second).

---

## Capture that does not freeze the process (GenICam and the interpreter lock)  **Resolved 2026-11-06** for both the official GenICam stack (Harvesters)
and viva-genicam: capture no longer freezes the GUI.  The text below is the
record of the problem and of how it was approached.  Its unchecked items
were written before the resolution; review each one and delete it, or keep
it as a separate item, the next time this file is tidied.

The `genicam` binding that harvesters uses holds the Python
interpreter lock while it waits for a frame and while it reads nodes, so a
streaming Flir camera freezes every other thread of the process: in QHOT the
traps respond with a median wait of 28 ms and 3 holograms a second, against
5 ms and 10 a second with OpenCV.  The evidence, the upstream issue
(genicam/harvesters #508) and what was ruled out are in
`docs/compatibility.rst` (Known issues); the programs that measured it are in
`devel/genicam_gil/`.  PySpin releases the lock, and has no such problem.

The aim: wait for the next frame without holding anything that the rest of
the program needs, so that a program can calculate and project holograms,
and draw, while it waits.  Two ways, which do not exclude each other:

1. **Capture in a separate process** (`QRemoteCamera`).  The camera and its
   vendor library run in a child process with a lock of their own; the
   parent has a `QCamera` proxy whose `read()` waits on an operating-system
   semaphore, which releases the lock.  Frames travel in a ring of
   `multiprocessing.shared_memory` slots (1280 x 1024 at 67 fps is 88 MB/s,
   one copy in and one out); commands (`get`, `set`, `execute`, `settings`,
   `states`, a `describe()` of the node tree) go over a pipe.  The rest of
   QVideo (the source thread, `QFrameRelay`, the DVR, the filters, the
   trees) is unchanged, because it sees a `QCamera`.  It fixes every GenICam
   backend, not only Flir, and **the worker may run another Python than the
   program**: the Spinnaker SDK ships PySpin for CPython 3.8, 3.9, 3.10 and
   3.12 only, and pins `numpy<2`, which a program on 3.13 or 3.14 cannot
   use in-process.
2. **A Flir backend on PySpin** (`QSpinnakerCamera`).  PySpin was measured to
   release the lock (a counter in the main thread ran at 100 % while another
   thread waited in `GetNextImage`; an unrelated thread woke in 0.061 ms,
   idle 0.063 ms) and `GetNDArray()` costs 0.46 ms a frame.  The least code,
   but it needs Python 3.12 or older and NumPy 1.x in the program, it serves
   Flir cameras only, and the tree, which reads GenApi nodes, has to be ported
   to PySpin's nodes.  Whether the node reads (the tree's poll) also release
   the lock has not been measured.

Plan, with a gate before each large step:

- [x] **Spike, throwaway, about half a day** (done; **the gate passed on the
      Flir on 2026-11-02**, see the table below): a child process that runs harvesters and writes frames to shared
      memory, and a stand-in camera in the parent that reads them; measure
      in QHOT with the Flir (`QHOT/devel/flirdiag.py`, local).  **Gate**:
      with traps being added, event-loop median <= about 7 ms (OpenCV: 5.2),
      99th percentile <= about 25 ms (OpenCV: 12.7), holograms >= 9 a second
      (OpenCV: 9.8), frames >= 24 a second.  If it fails, stop: the lock is
      not the only cause, and the fallback is below.  *Result so far*: with
      a stand-in that holds the lock the way the binding does
      (`ctypes.PyDLL`, `QHOT/devel/gilcamera.py`) the 99th percentile stays
      at 6 ms with the camera in a worker, against 21 to 36 ms in the
      process, and frames and holograms do not change; the stand-in is milder
      than the Flir (median 5.7 ms against 28 ms).

      *Result with the Flir* (Blackfly S, 30 frames a second, `traps` mode of
      `QHOT/devel/flirdiag.py`, median of 3 trials; the remote run uses the
      real `QGenicamTree` through `make_tree`, as `qhot -f` does now):

      | | frames/s | loop med ms | loop p99 ms | loop max ms | holo/s | cpu % |
      |---|---|---|---|---|---|---|
      | local, no stopgap | 17.8 | 23.5 | 70.2 | 123.8 | 5.2 | 68 |
      | local, `swi0.5` (what QHOT ships) | 26.9 | 6.0 | 26.3 | 33.6 | 9.8 | 68 |
      | **remote (`QRemoteCamera`)** | **30.1** | **4.6** | **8.2** | **10.2** | **9.9** | **43** |

      The remote camera meets the gate without the switch-interval stopgap,
      and beats OpenCV's figures above.  Interactive use of `qhot -fr` (the
      `-r` is gone now) was
      smooth at 170 Hz and at 5 Hz.
- [x] Merged 2026-12-19 into the audit of the other trees (below).
- [x] `QRemoteCamera`, the worker, the protocol, the ring; lifecycle: start,
      clean shutdown, death of the parent (the child exits and unlinks the
      shared memory), crash of the child (`read()` fails, the source says so).
- [x] `describe()`: the node tree as plain data, for `QGenicamTree`, which now
      calls `camera.node('Root')` and `camera.node(name)`, objects that cannot
      cross a process.  Done in 4.12.0 under the name `nodeTree()`: the tree
      builds from numbers, strings, lists and dicts.
- [x] A change of shape (region of interest, binning) reallocates the ring,
      with a handshake (a generation number in every announcement).  How the
      change is announced is below.
- [x] Tests with the noise camera through the remote path, so that CI needs
      no hardware: `tests/test_qremotecamera.py` (shape change, shutdown,
      crash, orphan cleanup, reopening) and `tests/test_conformance_remote.py`
      (the whole contract of `tests/conformance.py`).
- [x] Verify with the Flir (done, above).  Released in 4.12.0 (2026-11-02);
      QHOT dropped `SWITCH_INTERVAL` for a camera that runs in a worker (QHOT
      2.2.0, 2026-11-03) and opens Harvesters cameras in a process of its own (`qhot -f`).

Before `QRemoteCamera` can be the default (see "Defaults" below); each of
these is a reason not to make it the default today:

- [~] **A tree that does not block the interface** (the polling is done:
      the worker pushes the states; settings still wait for the frame).  Original item:  A request is a round
      trip, and `QGenicamTree._pollCamera` asks for `states()` five times a
      second, which takes 17 to 18 ms in the worker: the GUI thread would wait
      for that, which is a stall of the event loop even though it is not a
      lock.  The worker should read the states between frames and push them,
      and the GUI should read the latest push.  Make every setting that the
      interface sends asynchronous, or at least off the GUI thread, and say
      what happens when the worker is in a long read (a setting waits for the
      read: up to a frame period, a second at one frame a second).
- [x] **What the trees need**, for `QGenicamTree`: `QRemoteCamera` forwards
      `nodeTree`, `hasNode` and `states` (4.12.0), and the worker pushes the
      states that the tree watches (`watch()`), so the tree does not wait for
      the worker.
- [ ] **The trees of the other backends** (merged 2026-12-19 with the
      audit of what touches a camera): the conformance tests send the whole
      contract through the worker, and Flir runs in the program since
      4.31.0, so what is left is the Basler, IDS, MV and VimbaX trees, which
      have never run through the worker on hardware.  Audit any call that
      those trees make beyond the registry of properties (the trees,
      `QCameraTree`, `QGenicamTree`: `settings`, `set`, `node`, `hasNode`,
      `states`, `properties`, `name`, `model_name`, `isOpen`; and
      `tests/test_vendor_trees.py`).  Only plain values cross the process.
- [x] **Announce a change of shape from the worker**: done.  The worker
      compares the shape of each frame with the last one that it announced
      and sends a `shape` event ahead of the first frame of a new shape.
      `tests/test_qremotecamera.py::TestTheCameraChangesTheShape`.
- [x] Decided 2026-12-19, not built: **Windows.**  The worker rewrite
      (`multiprocessing.connection`, named pipes) would serve only the four
      Harvesters backends that have never run on hardware, since Flir left
      the worker in 4.31.0.  Windows keeps them in the program.
- [ ] **macOS camera permission** for a worker that a packaged application
      starts: the permission belongs to the application that is responsible
      for the process.  Try it from an application bundle; if it fails, say
      what to do.  (From a terminal it works.)
- [x] **The worker has died, in the interface** (4.23.0): a worker that ends
      or loses its camera makes the next read close the proxy and emit
      `lost`, and `QCamcorder` and the tree say so.  A way to run the very
      same camera in the program for a debugger exists: create the class,
      `QFlirCamera()`.
- [x] **Errors and debugging** (checked 2026-12-19, no change): the worker
      inherits the standard error stream of the program, so its warnings and
      the traceback of an exception (`logger.exception` under
      `QVideo.remote.worker`) reach the terminal through Python's last-resort
      handler.  What does not cross is the level (`--log-level info` does not
      reach the worker) and the handlers of the program.  Forward the level
      only if someone needs the INFO messages of a worker.
- [x] Decided 2026-12-19, not built: **what it costs.**  The worker has
      no consumer that needs the figures now that Flir opens in the program.
      The measurement above (a median wait of 4.6 ms remote) stands.
- [x] **Defaults** (2026-11-03).  The `worker` field of each entry in
      `BACKENDS` says whether a backend opens in a worker: the Harvesters
      backends (Flir, Basler, IDS, MV, VimbaX) on macOS and Linux, the rest
      in the program.  There is no `-r` and no `--local`; creating the class
      (`QFlirCamera()`) keeps a camera in the program.  QHOT dropped its
      stopgap (`SWITCH_INTERVAL`, `readsGenicam`, `shareTheInterpreter`);
      it needs the QVideo release that has this.  Decided 2026-12-19, not
      built: saying in the interface which one a camera got, and Windows.
- [x] **Unknown options** (fixed 2026-12-19).  `launch` read the command
      line with `parse_known_args`, so a flag that it did not know (a stale
      `-r`, a typo) was ignored and a program ran a camera that the user did
      not ask for.  It now uses `parse_args` and ends with the usage and
      `unrecognized arguments`.  A program with options of its own passes
      its parser (`launch(..., parser=)`, as `demos/yolodemo.py` does).  Qt's
      own options (`-platform`, `-style`) are not accepted on the command
      line any more; use `QT_QPA_PLATFORM` and `QT_STYLE_OVERRIDE`.

- [x] **Decision, 2026-11-03: the worker is for Harvesters only.**  Viva is
      the preferred GenICam interface (documented), so the worker is
      automatic for the backends built on `QGenicamCamera` and `-r` is
      gone.  The class stays generic, because the tests send the noise
      camera through it.  Windows has no worker, so the Harvesters backends
      stay in the program there and keep the defect.
- [x] **Harvesters backends stay** (decided 2026-11-13).  Flir has run on
      hardware; Basler, IDS, MV and VimbaX have not (see
      `docs/compatibility.rst`).  Each is about 60 lines on top of
      `QGenicamCamera`.  The Harvesters path is the standard implementation
      (GenTL producers, the vendors' own), and Viva, however well it works
      on the Blackfly S, is the newer and in principle experimental one:
      keeping the four costs little, and removing them would strand anyone
      whose camera needs a producer.  The earlier plan (mark them
      unverified, warn, remove in a major version) is dropped.  Settled
      2026-12-19: the wording agrees.  Viva is "the preferred GenICam
      interface" because it works out of the box for any GenICam camera,
      with no drivers to install and no environment variables to set; the
      Harvesters backends stay for the cameras whose vendors require a
      producer.

Cheaper, and worth doing whatever else is decided:

- [x] `QGenicamTree._pollCamera`: removed (2026-11-08); see the change
      reporting above.
- [x] Done by others, 2026-12-19: genicam/harvesters #508.  `genicam`
      1.6.1b1 releases the lock, and a user confirmed it in the issue
      (still open); Flir opens in the program since 4.31.0.  There is
      nothing for us to add.

Fallback if the spike fails: `sys.setswitchinterval(0.0005)` in the program
took the Flir in QHOT to a median wait of 5.9 ms and 9.7 holograms a second
(measured, 3 trials), and with the camera poll stopped, a 99th percentile of
26 ms; it treats the symptom, and affects the whole process.

*Care with the camera*: its frame rate (`AcquisitionFrameRate`,
`AcquisitionFrameRateEnable`) is kept by the device after the program ends,
so a measurement that changes it must put it back.  The programs in
`devel/genicam_gil/` change nothing but the wait slice of harvesters, and
put it back.

## Review the documentation of the camera in a process of its own

Do this before the first release that has `QRemoteCamera`, and again when it
becomes a default.  **Overdue (2026-11-24):** the first release that has it was
4.12.0 (2026-11-02), and since 2026-11-03 the Harvesters backends open in a
worker by default on macOS and Linux (`BACKENDS`, the `worker` field), so
both conditions have passed.

**Done 2026-11-24, except the last box.**

- [x] **Docstrings.**  No public class, method or property of
      `lib/remote/camera.py`, `worker.py` or `protocol.py` lacks one.  The
      class docstring of `QRemoteCamera` now says what a caller needs: frames
      (the newest, the rest lost), settings (they wait for the worker), what
      happens when the worker goes, what a camera must offer (types of
      properties, `uint8` or `uint16` frames, no `QApplication`), the forms of
      the key, and what raises.  Built into the documentation, with no warning.
- [x] **The protocol, in one place.**  The docstring of
      `lib/remote/protocol.py` (published in the API reference): the channels,
      every request and event, the layout of the ring and of the
      announcement, how a frame is read, what is guaranteed and what is not,
      and the life of the worker (start, close, death of the program, death of
      the worker).  Every statement was read against `camera.py` and
      `worker.py`.  The guarantee about an overwritten frame is stated as far as
      the check goes: it has no memory barrier.
- [x] **Check every claim against what the code does.**  The platforms
      (macOS and Linux; Windows raises `QCameraError`), "any backend" (true for
      a camera with the types above, or `module:Class`; now said), and the
      newest-frame behavior (now said in four places).  The measurements are
      labelled with their camera (Blackfly S; three runs); the start of 3.7 s is
      for OpenCV and is the only cost that has a number.  Taken out of
      `docs/compatibility.rst`: a plan "in `TODO.md`" that has been carried out,
      and programs "in `devel/genicam_gil/`", which is not in the repository.
      Not checked: a crash of a vendor's library (a kill and a pulled cable
      have been tried).
- [x] **A page for the person who chooses**: `docs/remote.rst` (in the
      contents after the compatibility page): when it is used, what it fixes,
      what it costs and cannot do, an example that was run (the noise camera),
      and what each failure to start means.
- [x] **The older documentation**: `docs/architecture.rst` and
      `docs/compatibility.rst` now point to the new page and the protocol;
      `lib/remote/__init__.py` describes the protocol as it is; `CLAUDE.md`
      says what a backend and its tree must keep to for the worker.  No
      stale `-r` flag was found in the READMEs, `QCamcorder.py`,
      `demos/__init__.py` or the quickstart.
- [x] **The documentation builds without a warning** (checked 2026-11-24:
      `sphinx-build -E docs`), and the example on the new page runs.
- [ ] **Ask someone who does not know QVideo to follow the new page from the
      start**, and to try the example.  I cannot do this one.
      Still unmeasured, and said so on the page: the copy of a frame through the
      ring, the delay of a frame and of a setting.


## Smooth controls in the camera tree  **Done 2026-11-13**

The sliders of the web page felt better than the tree's.  The cause was not the
widget: every edit called `camera.set()` and `camera.snapshot()` in the
interface thread, which wait for the camera lock that the capture thread holds
while it waits for a frame (34 ms an edit at 30 fps, a frame time or an
exposure in general), so a drag froze the window and the tree handled a third of
the steps.  Spike (`devel/spike_tree_async.py`, not in the repository) and the
change: the camera is written in a worker thread that keeps the latest value of
each property (`lib/_writequeue.py`), and the answer is not shown over a
control that the user has changed since.

- [x] Writes in a worker, coalesced, in order; `flush()`, `threaded=False`;
      hooks for the backends (Genicam scale factors, Viva access).  Tested with
      a camera whose setter waits on a gate.
- [x] **Checked on the Blackfly S** (`-g` and `-f`, 2026-11-13): the sliders
      feel more responsive, changing the resolution while streaming works,
      and `QCamcorder` is fine with the sliders (the panel width included).
      The measurements in the spike were made with the Noise camera (a frame
      of 33 ms and of 200 ms).
- [x] **A slider next to the spin box** (2026-11-13): `widgets/QSliderSpinBox`
      and the parameter type `'sliderspin'` (`lib/_sliderspin.py`): a slider
      that maps position to value linearly, or logarithmically for a real range
      of more than two decades, a notch for each step of a whole number, and
      the spin box kept for exact entry; a drag writes live (the worker keeps
      the latest value).  Every number with a range gets one, whether or not it
      can be written now (a camera unlocks some as its settings change), and a
      locked one is greyed.  The three things that were open were settled the same
      day: the Blackfly check above covers Viva and `-f` and the width of the
      panel in `QCamcorder`, and the read-only numbers are a spin box only (the
      last item).
- [x] Genicam trees (`QGenicamTree`, the Harvesters path) read the camera in a
      worker (`_refresh`), after every item change and when the camera reports
      a change of its own (2026-11-13); Viva does not need it.
- [x] Numbers that cannot be written (read only or locked) show the spin box
      only, no slider (2026-11-13).

---

## Resolution and Region of Interest

Camera resolution changes are a common pain point, especially for
scientific cameras that support a large range of sensor modes.

- **ROI selection GUI** — interactive rectangle drawn on the live
  `QVideoScreen` that the user drags to the desired region; a
  "Set ROI" action crops the sensor (or the downstream frame) to
  match.  Cameras that support hardware ROI (width/height/offsetX/offsetY
  via GenICam `OffsetX`/`OffsetY`/`Width`/`Height`) would apply the crop
  in firmware; others would crop in software.
- **Resolution selector for scientific cameras** — `QOpenCVResolutionTree`
  already probes and lists supported resolutions for OpenCV cameras.
  Extend the concept to GenICam backends: enumerate valid
  `Width`×`Height` combinations at initialization and present them as a
  drop-down (or a grouped tree node) rather than exposing raw integer
  spinboxes.
- **Binning and decimation controls** — many scientific cameras expose
  `BinningHorizontal`/`BinningVertical` GenICam nodes.  Detect and
  register these automatically in `QGenicamCamera` so they appear in
  the tree and interact correctly with the ROI spinboxes.
- **Resolution presets** — common aspect-ratio presets (full sensor,
  half, quarter, 1:1 crop, user-defined) accessible from a single
  drop-down to streamline switching during an experiment.
- **Linked width/height spinboxes** — when the camera requires width and
  height to change together (e.g. square ROI for FFT), enforce the
  constraint in the tree widget rather than silently clamping values.

---

## Help a user choose settings for speed  **Idea; thinking**

Raising the frame rate of a GenICam camera is bewildering to a newcomer.
The controls interact (exposure limits the frame period, the interface
limits the throughput, binning and decimation change what ROI means, bit
depth changes the rate), and the ways to the same speed differ in what they
cost: field of view (ROI), resolution (binning, decimation), noise (gain,
short exposure) and contrast.  Most users want to record faster at the
quality they have now.  Some concessions can be predicted before anything
is changed; some can be mitigated, but only by the user (more light allows
less gain at a shorter exposure).  An optimum depends on the instrument.

**Prior art, searched 2026-11-05.**  Nothing found gives advice on the
trade-off; what exists is below.

- *Calculators.*  Basler has an online Frame Rate Calculator (the user
  gives a model and an ROI; it returns the maximum rate), documents that
  height governs the rate on most cameras and width on some, and says to set
  binning before the ROI on some models.  A camera reports its own answer
  in `ResultingFrameRate` (`ResultingFrameRateAbs` on GigE).  Teledyne FLIR
  publishes a table of rates per model, width, height, bit depth, and
  sensor or ISP binning (`softwareservices.flir.com/<model>/latest/Model/
  spec.html`), measured with `DeviceLinkThroughputLimit` at its maximum
  and `AcquisitionFrameRate` disabled.  Hamamatsu explains in prose that an
  sCMOS rate depends on the number of lines, not the width, that sCMOS
  binning is digital and does not raise the rate (it does on CCDs), and that
  the sub-array must be centered on the sensor.  I found no Hamamatsu
  calculator (I had assumed there was one).
- *Presets.*  Andor's OptAcquire (iXon) picks readout speed, vertical clock
  speed and preamp gain for a named purpose: Fastest Frame Rate, Time
  Lapse, Highest Dynamic Range, Photon Counting.  It is the closest thing
  to guidance, but the combinations are fixed by the vendor, do not include
  ROI or illumination, and do not adapt to a stated goal.
- *Viewers* (pylon Viewer, SpinView, Vimba Viewer, IDS peak Cockpit) show
  the rate and the bandwidth in use.  *Micro-Manager*, MATLAB's Image
  Acquisition Toolbox and OpenCV expose the properties and nothing more.
- *Language models on instruments.*  TEM Agent (arXiv 2511.08819) exposes
  the microscope to a model through MCP tools, limited to predefined
  actions, which protects the instrument; the authors found that words such
  as tilt and rotation were read inconsistently across parameters, and that
  a little domain knowledge in the prompt cured it.  A zero-shot
  microscope for 2D materials (arXiv 2504.10281) calls the Zeiss software
  through function schemas.  A patent describes a model that chooses
  settings from a wish and repeats with feedback.  None is about a camera's
  speed and noise.

**What QVideo could add that a vendor tool cannot:** it reads back what the
camera did and can measure the outcome from a few frames: the achieved rate,
the mean level and saturation, the noise (standard deviation of a still
region, or of the difference of two frames).  Each option can then carry
measured concessions, not guesses: "400 fps, field of view 25 %, noise
+30 %, mean level 60 % of full scale".

Two layers, the first needs no model:

1. **A deterministic explorer** for a stated goal ("at least 500 fps",
   "keep the full field of view", "keep the noise"): it knows which nodes
   exist (`Height`, `Width`, binning and decimation selectors, `PixelFormat`,
   `ExposureTime`, `Gain`, the throughput limit, `AcquisitionFrameRate*`),
   tries combinations in a safe order, reads `ResultingFrameRate` after each,
   measures the image, and returns a table of options and their concessions.
   Even this alone ("Fast" with an explanation) would help a newcomer.
2. **A language model that chooses and explains.**  It sees the table and
   the user's goal, asks what the user can change (light, field of view),
   proposes, and calls `set()` through a short list of tools after the user
   approves.  Never a change that the user has not seen; read back what the
   camera did and report the difference.  The SDK is an optional extra, the
   network and a key may be missing in the lab, and no frame leaves the
   machine (only property names, limits and measured numbers).

- [ ] Try layer 1 by hand on the Blackfly S: the rate against `Height`,
  `Width`, binning, bit depth and exposure, with `ResultingFrameRate`, to
  see how much of a table is the same for every camera.
- [ ] Decide where it lives: a recipe in `demos/`, not the framework.
- [ ] A measure of image quality that a few frames can give, and how far
  it can be trusted (noise from a frame difference; saturation fraction).
- [ ] Ask collaborators with other cameras which compromises they make.

---

## New Camera Backends

QVideo currently supports OpenCV, GenICam (Basler, FLIR, IDS, MATRIX VISION,
Allied Vision VimbaX), and Raspberry Pi cameras.  Requested and candidate
additions:

- **Hamamatsu** — at least one user has requested Hamamatsu support.
  Hamamatsu cameras are controlled via the `DCAM-API` SDK, wrapped in
  Python by the [`dcamapi4-py`](https://github.com/nstone8/dcamapi4-py)
  or [`pyDCAM`](https://github.com/HamamatsuPhotonics/pyDCAM) packages.
  Implement `QHamamatsuCamera` / `QHamamatsuSource` / `QHamamatsuTree`
  following the standard backend pattern.  DCAM-API exposes properties
  through an integer-keyed property map; `registerProperty` calls
  would enumerate the readable/writable subset at initialization.
- **Andor (SDK3)** — widely used sCMOS and EMCCD cameras in
  single-molecule and fluorescence microscopy labs.  Andor's SDK3
  Python bindings (`pyandor` / `atcore`) follow a similar property-map
  pattern to DCAM-API.
- **Thorlabs (Zelux / Kiralux)** — Thorlabs scientific CMOS cameras
  are controlled via the `thorlabs_tsi_sdk` Python package.
- **PCO** — PCO cameras use the `pco` Python package, which wraps
  the PCO SDK and exposes properties as a dict-like interface.
- **Azure Kinect / Intel RealSense** — depth + color cameras useful
  for 3-D tracking experiments; would add a `depth` frame type
  alongside the existing `Image` type alias.
- **Aravis** — [Aravis](https://github.com/AravisProject/aravis) (LGPL-2.1)
  is an open-source C library for GigE Vision and USB3 Vision cameras.
  Version 0.9.0 (May 2025) introduced an experimental GenTL producer
  `.cti`; the stable 0.8.x series does not yet include it.  Once the
  0.9.x GenTL producer stabilizes, add a `cameras/Aravis` backend (or
  extend `_findProducer` to locate the Aravis `.cti`) to give users a
  fully open-source, zero-cost path to GigE and USB3 cameras without
  a vendor SDK.  The Aravis simulated camera is also a candidate for
  use in CI tests as an alternative to the existing `cameras/Noise`
  reference implementation.
- **GenICam catch-all** — any camera shipping with a GenTL producer
  `.cti` file can already be used via `cameras/MV`.  Improve
  `_findProducer` to search additional standard paths
  (`GENICAM_GENTL32_PATH`, vendor-specific environment variables)
  and document the generic GenICam entry point more prominently.

---

## One place that knows the types of GenICam nodes  **Done for the camera; the tree stays separate (2026-12-19)**

Done 2026-11-04 in `cameras/Genicam/_camera.py`: `_nodeKind` classifies a
node once and `_limits` says what bounds it; the properties, the plain-data
description and the snapshots are built on them.  The disagreements listed
here are gone, except that a snapshot still calls a boolean or a string
`'other'`, because the tree depends on that.

- [x] Decided 2026-12-19, no change: `Genicam/_tree.py` and the `_KINDS`
  table of `cameras/Viva` hold the same knowledge, and they stay separate,
  with no shared code.  Viva is the preferred, hardware-verified backend;
  Genicam stays in place as it is.  A fix or a feature goes into Viva
  first, and into Genicam only when someone needs it there.  Keeping the
  two apart leaves Genicam free to be dropped.

---

## Video deeper than 8 bits (12 bit and up)

`python qhot.py -g` (viva-genicam) starts fast and runs well, and it is
not tied to Mono8 the way our other GenICam path is.  A scientific camera
usually has Mono10, Mono12 and Mono16 as well.  Everything was tested with
Mono8 only until 2026-11-04; the first item below was then measured, and the
rest has not been checked.

**Measured on a camera, 2026-11-04** (Flir Blackfly S, 12 bit ADC, a lit
scene; `viva` and `QGenicamCamera` through the worker agree):

| Format | dtype | max | meaning |
|--------|-------|-----|---------|
| Mono8 | uint8 | 255 | the top 8 bits of the 12 |
| Mono10p, Mono10Packed | uint16 | 1023 | 10 bit counts, right-justified |
| Mono12p, Mono12Packed | uint16 | 4095 | 12 bit counts, right-justified |
| Mono16 | uint16 | 65530 | the whole 16 bit range, all low bits used |

The means agree: Mono8 144.7, Mono10 579, Mono12 2317, Mono16 37066, which
are the 12 bit mean divided by 16 and by 4 and multiplied by 16.  The shape
of every frame is `(1024, 1280)`.  The rate does not depend on the format
(exposure limits it), except that Mono16 is about 7 % lower, as twice the
bytes over USB3 would make it.  Found on the way:

- `QGenicamCamera` cannot read `Mono10Packed`: Harvesters does not unpack it
  (1.25 bytes a pixel) and `read()` fails with "cannot reshape array of size
  1638400 into shape (546133,3)", then times out.  The one frame that
  arrives after the switch holds the previous format.  `viva` reads it
  correctly.  Not worth a fix while `viva` is the preferred path.
- A change to a format with another dtype announces nothing: `shapeChanged`
  carries only the width and height, so a consumer learns of the new dtype
  from the frame.
- The first frames after a change of format may be in the old format.
- The screen maps the whole range of the dtype: a 12 bit frame shows 16
  times too dark (a ramp to 4095 shows 2 to 14 of 255); Mono16 shows
  correctly.  `QVideoScreen.levels` sets the range, and now each frame
  brings its own; a range costs about 7 ms a frame at 1280 by 1024 against
  2 ms without.
- Of 16 filters on a `uint16` frame, 4 raise (Canny, Gamma, median
  smoothing, Log exposure: 8 bit lookup tables and OpenCV calls), 5 return
  `uint8` (Laplacian, Sobel, DoG, Pencil sketch, Cartoon, which gives zeros)
  and 7 keep the dtype, though the thresholds are still on a scale of 255.

**Decided 2026-11-04: counts as the camera sends them, and the range travels
with the frame** (`FrameInfo.levels`, cached by the camera and set when the
pixel format changes).  The screen follows the levels of each frame; the
filter pipeline scales a deep frame to 8 bits for every filter that is not
`deep` (`VideoFilter.deep`); an HDF5 recording keeps the levels.  Working on
a Blackfly S with viva on macOS and on Ubuntu 24.04, changing the bit depth
while streaming included.

- [x] **Find out what the camera and `to_numpy()` give.**  Done 2026-11-04
  (the table above), through `viva` and through `QGenicamCamera`.
- [x] **Choose the format in the tree.**  `PixelFormat` is a GenICam
  enumeration, so the tree shows it; changing it while streaming works on a
  Blackfly S with viva (macOS and Ubuntu 24.04, 2026-11-04).  The shape
  signal carries only width and height, so a consumer learns the new dtype
  from the frame (accepted).
- [x] **Make filters `deep`** (2026-11-07).  `VideoFilter.levels` and
  `bounds(frame)`; deep: dark frame, flat field (the reference remembers its
  type), invert, unsharp, DoG, MoMean, Median, MoMedian, Normalize,
  SampleHold, smoothing (not median), global threshold, ROI.  The rest
  (Canny, Gamma, Exposure, Laplacian, Sobel, artistic, blob, foreground, dejitter, RGB, Otsu and adaptive threshold) get the
  8 bit copy, which is right for those that use lookup tables or 8 bit
  OpenCV calls.  The circle transform became deep 2026-11-12 (it works
  in floating point and its map keeps the levels).  Later, if wanted: Gamma and Exposure as `uint16` lookup
  tables, Laplacian and Sobel with `CV_32F`.
- [x] **Say it for the other consumers of `levels`** (2026-11-07).
  `QSnapshot` saves 16 bit gray PNG/TIFF stretched by the levels; the `.mp4`
  writers scale to 8 bits and say so; `QFilterRack.__call__(frame, levels)`
  and the `Camera()` proxy scale like the pipeline (`prepare`); `QCamcorder`
  has the choice of levels.
- [x] **Walk the pipeline** (2026-11-07).  Screen (levels, `autoLevels`;
  the color map follows the levels), filters (above), snapshot and writers
  (above, HDF5 keeps any dtype and the levels, gray `.avi`/`.mkv` keep 16
  bit), ring of `QRemoteCamera` carries `uint16` and the levels.  The
  overlays work on what the screen shows.
- [x] **Tests** (2026-11-07): `tests/test_deepfilters.py` on counts for
  every deep filter, the pipeline, the rack and the notebook camera, the
  snapshot, both `.mp4` writers, the screen and the camcorder.  Not done: a
  camera of viva-genicam's fake that makes Mono12 (shelved 2026-11-24; the
  fake can make `Mono12p`, see below).
- [x] **A contrast filter for deep frames**: decided 2026-11-07 *not* to
  build a filter; `QVideoScreen.autoLevels` (percentiles, smoothed) shows a
  dim image without changing the counts, and a filter that changes them
  would have to sit after every quantitative stage.
- [x] **A color camera** (checked 2026-11-24 by the user on a FLIR color
  camera).  The formats that were tried and what was seen are not written
  down here.  The code reads `Bayer..` formats of more than 8 bits as it reads
  `Mono..` (`_DEEP_FORMAT` in `cameras/Genicam/_camera.py` and
  `cameras/Viva/_camera.py`).

**What is left.**  Nothing blocks the use of a deep camera.  Optional, all
"later, if wanted":

- Say here which color formats were tried (Bayer 10/12/16, `RGB`, `YUV`) and
  what the screen, the filters, a snapshot and a recording did with each: the
  measurements above are all of mono.
- Gamma and Exposure as `uint16` lookup tables, and Laplacian and Sobel with
  `CV_32F`, so that they need not take the 8 bit copy.
- **Shelved 2026-11-24:** tests of the deep path on viva-genicam's fake camera
  (`viva_genicam.testing.FakeU3vCamera`, 0.12.0, already used by
  `tests/test_qvivacamera.py` and `tests/test_conformance_viva.py`).  What it
  does: `FakeU3vCamera(width, height, pixel_format=...)` fixes the format when
  it is made.  Three formats are modelled end to end: `Mono8`, `Mono12p`
  (`uint16`, values to 4095, and `QVivaCamera.levels` is `(0, 4095)`) and
  `RGB8` (three channels).  Unpacked `Mono10`, `Mono12`, `Mono16` and the Bayer
  formats give `uint16` frames whose values run to 53455 whatever the depth,
  and the fake has no `PixelFormat` entry for them, so `levels` is `None`
  (decided 2026-12-19: this is the fake's behavior, not a defect; the
  Blackfly S delivers true counts in these formats, as the means above
  show, and `_pixelLevels` gives `(0, 2**bits - 1)` for 9 to 15 bits);
  `RGB16` is refused.  The format cannot be changed after connecting (its node
  offers `Mono8`, `RGB8Packed` and `Mono12Packed`, and a switch fails with
  "Mono12p payload is 3072 bytes; the image needs 4608"), so the check that
  matters most, a change of bit depth while streaming, stays a check on a
  camera.  The image is a gradient.  With that, a test could cover `Mono12p`
  and `RGB8` through camera, pipeline, screen, snapshot, recording and
  camcorder; it was judged not worth building until the fake does more.  An
  upstream report (bit depth of the unpacked formats; switching the format)
  has not been made.
- [x] `BayerRG8` frames from `QVivaCamera` arrive as raw 2-D mosaics, with
  no demosaicing.  Decided 2026-12-19: this is meant.  The mosaic is the
  best data for quantitative analysis; a camera that is wanted for color
  imaging offers YUV (or `RGB`) formats.
- `Mono10Packed` on the Harvesters path (`QGenicamCamera`), which Harvesters
  does not unpack: decided not to fix while `viva` is the preferred path.
- Known and accepted: the shape signal does not carry the dtype, and the first
  frames after a change of format may still be in the old one.

---

## Web screen: video on a tablet  **Built 2026-11-09 to 11-11; released in 4.25.0 (provisional)**

`QWebScreen` (`lib/QWebScreen.py`, `docs/streaming.rst`, `demos/webdemo.py`)
serves a source to web browsers over a WebSocket: JPEG frames, the newest
frame for a slow browser, no encoding while nobody watches.  Pairing by QR
code, controls that the operator allows, and two encryption tiers exist; it
works on a Mac, an iPad and with the Blackfly S.  It was released in 4.25.0 (provisional).  Works on an Android phone once Chrome is
allowed to use local servers.  Not yet tried with the home-screen page or
with a real certificate.

- [x] **Access by QR code**, built 2026-11-09 (`QWebShareDialog` in
  `widgets/`, `segno` in the `stream` extra).  The dialog is a pairing
  window: the code works only while it is open, closing it changes the
  secret, paired browsers keep a cookie (a week; the server forgets it at
  exit), `/join/<secret>` sets the cookie and redirects, wrong codes are
  limited to five a minute from an address, `/ws` checks the origin, and the
  window lists the browsers with Disconnect, Disconnect all and New code.
  The web demo has a Share button and Ctrl+Shift+W.  Still to do:
  - [x] Try it on an iPad: scan, view, disconnect, reconnect and control all
    work (2026-11-09).
  - [x] **An Android phone could not connect** (Chrome: `ERR_TOO_MANY_RETRIES`):
    solved by the user 2026-11-12.  Chrome on Android refuses pages from
    local servers by default; allowing local servers in the site settings
    makes it work.  Documented under "Troubleshooting" in
    `docs/streaming.rst`.  Not tried: whether https at a name needs the same
    setting, and which Chrome versions show which error.
  - Decided 2026-11-09: no Share action in `QCamcorder`; the camcorder
    stays lean and sharing is a recipe (`WebDemo` subclasses it).
  - [ ] Persist sessions across restarts (opt in) so that a restart does not
    need a new scan.
- [x] **Say what it does not do**: the window says "Not encrypted" in plain
  words until a certificate is set (built 2026-11-09).
- [x] **TLS, opt in**, built 2026-11-09 (now tier 2 of the two-tier
  plan of `docs/streaming.rst`): `certfile` and `keyfile`,
  https URL, `Secure` cookie, the window says "Encrypted".  Recipes are in
  `docs/streaming.rst`.  Not tried with a real certificate on a device.
- [ ] **A privilege model** for when the page can send events: scanning the QR
  code grants view; control needs the operator to answer a prompt in the
  window ("Allow this device to control?").  Someone is at the instrument,
  which suits a laser and an SLM.
- [ ] **The iPad.**  A page added to the home screen has storage of its own on
  iOS, apart from Safari, so a shortcut must pair again: give each paired
  device its own long-lived token, and use it in the shortcut's start URL.
  Check the canvas fit, reconnection when the screen sleeps, and fullscreen.
- [ ] **Show the name as well as the address** (`utopia.local` worked where an
  IP address would change with DHCP), and a frame rate on the Qt side to
  compare with the page's readout (27 frames a second from a webcam is
  probably the camera: it gave 24 an hour earlier).
- [x] **A privilege model and controls from the tablet**, built 2026-11-09
  (`lib/_webcontrols.py`, `QWebScreen(camera=...)`, the prompt in
  `QWebShareDialog`, the Controls panel in `lib/_webpage.py`).  Scanning
  grants view; control needs the operator's *Allow*, https (or
  `controlOverHttp`), one controller at a time.  Checked in Chrome with
  Playwright (sliders, log slider, switch, drop-down, a drag).  Still to do:
  - [x] Try it on the iPad (touch drags, the prompt): works (2026-11-09).
  - [ ] The home-screen page: iOS keeps the cookies of a home-screen app
    apart from Safari's, so an app added to the home screen may need to pair
    again (and it cannot scan a code); try it, and decide whether the page
    needs a way in (a typed code).
  - [x] Controls for properties of a Genicam camera: works on the Blackfly S
    with `-f` (Harvesters) and `-g` (Viva), checked by the user 2026-11-09.
  - [x] Labels and units (`label()`, `unit`), `values` sent at most every
    0.1 s, a Full screen button and a wake lock (2026-11-09).
- [x] **`hostname=`** (the name in the address and the QR code, port left out
  when it is the default of the scheme) and the encryption page rewritten as
  two tiers (2026-11-10).  Still to do for tier 2:
  - [x] `QWebScreen.fromTailscale()` (`lib/_tailscale.py`) and an hourly look
    at the certificate files, with `reloadCertificate()` (2026-11-11).
  - [x] The sharing window already says it ("Encrypted (https).", "Not
    encrypted: use this on a network that you trust.").
  - [ ] Try a real certificate on a device: `fromTailscale()` has been
    tested only against a stand-in for the `tailscale` commands.
- [ ] **Overlays and touch.**  The header's `overlays` list carries
  primitives (circle, cross, line, text, with an id, image coordinates and a
  "draggable" flag) in the message of the frame they belong to; the page sends
  pointer events back (id, image position, phase).  The client draws a
  dragged handle at once and the server confirms it.  The adapter that turns
  QHOT's trap overlay into primitives, and drags into its model, belongs in
  QHOT, not here.
- [ ] **Bandwidth.**  JPEG at 1280 by 1024 is about 130 KB a frame (31 Mb/s at
  30 frames a second) for a smooth scene and several times that for speckle:
  scale to the tablet, lower the quality, or use H.264 (WebRTC or WebCodecs,
  which needs https).  Not needed yet.
- [ ] **In a notebook:** the same page could embed in Jupyter (anywidget), for
  a live view of a remote instrument.

---

## Unified Camera Discovery and Selection

`available_cameras()` lists the cameras of every installed backend that
can be opened, and `QCameraChooser` (in `widgets/`) is a combo box over
that list.  What remains:

- **Switching cameras in `QCamcorder`** — an embedded `QCameraChooser`
  panel in place of the startup argument, so the user can switch cameras
  without restarting.  Switching needs the camera to be closed and opened
  again while the screen, the recorder and the filters keep their
  connections.  Hot-plug was dropped (2026-11-07), so this has no
  machinery to share; it stands on its own and nobody has asked for it.
- **Point-and-click start** (partly done 2026-11-07) — `launch()` shows a
  list of the cameras, by name, when a flag names a backend that lists
  several and `cameraID` leaves the choice open.  Still open: a chooser
  across backends, for a launch with no flag, from `available_cameras()`.
- **Refactor `cameras/chooser.py`** (cleaned and documented, 2026-11-02;
  it is readable now, but the design is unchanged).  It does five jobs:
  the table of backends, importing and probing, creating and opening
  cameras, the command line, and building trees.  If it grows again, split
  it along those lines.  Decide first: which functions are public API
  (`__all__` lists five names, other modules import more), whether a
  camera that does not open should fall back to the noise camera (it did
  so silently and misled two measurements), and one default for the command
  line and `Camera()` (today the command line opens noise and `Camera()`
  opens the first real camera).  `_names` hard-codes OpenCV, and `_probe`
  imports a whole backend to ask if it exists.

---

## Dropped frames  **Decided 2026-11-12: not built**

`QCamera.read()` returns no frame number, and `QVideoSource` counts
`FrameInfo.index` after the read, so a frame that the camera, its driver or a
`QRemoteCamera` discards leaves no gap in the index.  A detector was built and
tested (the interval between frames against the median of the last 32; a
hardware timestamp when the camera has one; `FrameInfo.dropped`, a count on the
source and the recorder; about 1 microsecond a frame), and then **removed**:
no lost frame has ever been seen with the hardware that QVideo runs on, the
cameras are reliable, and a feature for a failure that does not happen is code
to maintain for nothing.  Camera loss (an unplugged cable) has its own
mechanism, `_deviceLost`, and an interval cannot detect a camera that has gone
silent.  Revisit only if a recording is ever found to have a gap; the
`timestamp` and `hardware_timestamp` columns of an HDF5 file already show one.

---

## Camera loss  **Done for every backend (2026-11-13); OpenCV device identity untried on Windows and Linux**

Replaces the hot-plug plan of 2026-10-28.  Decided 2026-11-07: QVideo does
**not** reconnect (a solution in search of a problem); restarting the program
is the recovery.  What it must do is fail gracefully and say so: show the
last frame, let everything else carry on, and not flood or spin.

**Built (c1fc375).**  `QCamera._deviceLost(reason)` closes the camera, logs
one error and emits `lost(str)`, which `QVideoSource` passes on.  A closed
camera answers `saferead()` with `(False, None)`, `get()` with `None`, and
refuses `set()`/`execute()` with a warning; a camera counts as open while
`_initialize` runs.  The capture loop waits 50 ms between asks of a closed
camera.  `QCameraTree` disables itself; `QCamcorder` shows the reason in the
status bar and a dialog.  `QVivaCamera` reports the end of its stream as the
loss (a live stream raises when it has no frame, timeouts included, and only
returns `None` after the device has gone).  Documented in
`docs/backends.rst` ("When the device goes"); the conformance suite checks
that every backend answers quietly once lost.

**Measured 2026-11-06** on a Blackfly S, USB, under Viva: unplugging gives
`TransportError: read a frame: the device is disconnected` 40 ms after the
last frame, then `next_frame` returns `None` for ever; the old loop did
1,000,000 reads a second at 100% of a core with one line in the log.
`close()` of the dead device returns at once.

- [x] **Verify the whole path on the camera** (closed 2026-11-08 at the
  user's request).  Run `python -m QVideo -g`,
  unplug the cable, and look: the dialog, the status bar, the disabled
  tree, the last frame, an idle core.  (The parts were tested with a fake
  and with a script; not the window.)  Tried 2026-11-08 by the user: the
  screen stops updating, one error is logged and the warning dialog
  appears.  Not looked at when it was closed: the status bar, the disabled
  tree, the core (the Harvesters path was measured on 2026-11-08 with a
  script: the worker ended and nothing spun).
- [x] **OpenCV** (2026-11-07): a live camera (not a video file) that sends no
  frame for `lossTimeout` seconds (2) is lost; a closed `VideoCapture` is lost
  at once.  Tested with a mock, on the built-in camera (no false loss: 181
  frames in 6 s, longest gap 51 ms) and on a video file played past its end.
  **Tried 2026-11-07 by unplugging a Logitech C920 on macOS (AVFoundation):**
  the reads fail without an exception, each one blocking about 0.5 s;
  `isOpened()` stays `True`, so only the timeout catches it (the loss came
  2 s after the last frame).  Linux (V4L2) is not tried.
- [x] **OpenCV's device numbers did not match the names** (macOS, found
  2026-11-07, fixed the same day).  With the built-in camera and the C920
  attached, Qt listed `{0: FaceTime HD Camera, 1: HD Pro Webcam C920}` (the
  order of plugging in) and OpenCV's index 0 was the C920 (looked at the
  frames).  Now `QOpenCVDevices.devices()` works the index out per platform:
  macOS sorts by the Qt `id()` (= AVFoundation `uniqueID`; the rule agrees
  with two observations here and with the source of `cv2-enumerate-cameras`,
  but is OpenCV's own business and may change); Linux takes the `N` of
  `/dev/videoN`; elsewhere Qt's order.  `QOpenCVCamera(cameraID=...)` takes
  an index, an id or a part of a name.
- [ ] **Still open for OpenCV identity:** Windows (is Qt's WMF order OpenCV's
  MSMF or DirectShow order?) and Linux (V4L2 with several cameras, and the
  Pi's libcamera, are not tried); `Camera()` in a script takes only an
  index (the command line takes a name, and asks when several cameras
  fit); a USB webcam's macOS
  id has no serial number (it holds the port and the vendor and product ids),
  so two cameras of one model are told apart by the port.
- [x] **The other backends** (2026-11-08).  Harvesters: unplugging a Blackfly
  S gives `TimeoutException` for ever from `fetch()`, and reads of nodes that
  the camera keeps itself (`DeviceUptime`) raise `InvalidHandleException`
  while cached nodes answer; so `QGenicamCamera` probes one such node after
  a failed read.  `QRemoteCamera` passes the worker camera's `lost` on and
  turns the end of its worker into a loss at the next read.  Tried by
  pulling the cable through worker, proxy and source (`devel/genicamloss2.py`):
  one `lost` after 1.3 s, worker gone.  Picamera is cabled and never needs it.
- [x] **A running recording stops on loss** (2026-11-13): `QRecorder` stops it
  and keeps the frames (`stopped` with the reason).  **The web pages are told**
  (2026-11-13): a `lost` message, control taken back and not offered again.
  Tried on the Blackfly S (`webdemo -f`, cable pulled during a recording):
  the recording stopped and plays back, and the page announced the loss.
- Tried 2026-11-14 with a USB webcam (OpenCV, `python -m QVideo -c`, macOS):
  unplugging it during a recording stopped the recording, and the video
  recorded before the loss plays back.  One dialog appeared (after the 2 s of
  `lossTimeout`, which stays), saying that the camera was lost, that the
  recording had stopped and that the saved frames are fine.  The OpenCV path, the recorder stop
  and the dialog now have a hardware run each (Viva on the Blackfly S
  2026-11-13, OpenCV on the webcam 2026-11-14).
- Declined 2026-11-13: a placard on the screen (it could cover something
  important; an application may add one from `lost`); a `launch()` option to
  quit on loss (nobody has asked).
- Not planned: reconnection, device identity, replay of settings, starting
  without a camera.  The five decisions of 2026-11-06 that assumed
  reconnection (same device, retry, replay) no longer apply; stopping a
  recording on loss and a placard are still wanted, as optional above.

---

## Analysis Overlays

The new `overlays/` package provides `QTrackpyWidget` and `QYoloWidget`.
Potential additions:

- **`QLorentzMieWidget`** — feed live frames to `pylorenzmie` for
  in-situ holographic characterization (particle radius, refractive
  index); overlay fitted parameters on `QVideoScreen`.
- **`QBlobWidget`** — lightweight blob detector (OpenCV
  `SimpleBlobDetector`) as a zero-dependency alternative to trackpy
  for quick particle counting.
- **`QFaceWidget`** — face / landmark detection overlay using
  MediaPipe or dlib; useful for human-factors and gaze-tracking demos.

---

## Screen() API and Composable Vision Pipelines  **Filter() done; the rest deferred 2026-11-13**

Status, 2026-11-13 (the text below is the discussion of 2026-07-10):

- [x] **`Filter()`**: built.  `QFilterPipeline` is the filter stage, and
  `Filter()` (`interactive/filter.py`) lists the filters and builds them by
  name.  The one-line `Filter(source, *filters)` over a pipeline was not
  added: `QFilterPipeline(source, filters)` is already one line.
- [x] **Viewing a source anywhere**: `QWebScreen` serves any source (a
  filtered pipeline included) to a browser, which covers much of what
  `Screen()` was for.
- Deferred, not planned until someone has a use: **`Screen(source)`** and
  **`Screen(source, overlay=...)`** (overlays draw through `QPainter`, so a
  notebook screen needs a second drawing path), and the operator sugar
  (`cam | filter | Screen()`).
- Open, only if it bites: **overlays that detect on the raw frame** while a
  filter crops or transforms the displayed one (boxes misaligned).  Not seen
  yet (the user, 2026-11-13).  Moving detection into a filter stage
  conflicts with the earlier decision that analysis is not transformation
  (`QAnalysisWriter` notes); settle that first.

`Camera()` (`interactive/camera.py`) already proves the "minimal code" factory
pattern works well for QVideo: discover a backend, return something
usable immediately, and — in Jupyter — stay awaitable/interactive.
Two follow-on ideas from a 2026-07-10 discussion, in increasing order
of ambition.

### `Screen()` — a display counterpart to `Camera()`

`_CameraProxy.live_view()` already solves the hard part of this in
miniature: it streams JPEG-encoded frames into an `ipywidgets.Image`
via an `asyncio` background task, with no `QVideoScreen`/Qt widget and
no `QApplication` event loop involved. That capability is currently
trapped as a method on the camera proxy — you can only view what
`Camera()` opened.

- **Factor it into a standalone `Screen(source)`** accepting any
  `QCamera`, `QVideoSource`, or `_CameraProxy` — anything with the
  `newFrame`/`fps` duck type `QVideoScreen.source` already accepts.
  Lets you view a filtered
  pipeline, DVR playback, or a composited overlay feed, not just a
  raw camera.
- **Environment-dependent implementation**, mirroring the
  `IPython.get_ipython()` check `_CameraProxy._select()` already does:
  - **Jupyter notebook** — `ipywidgets.Image` + `asyncio` task, same
    mechanism as `live_view()`. This works because `ipykernel` runs a
    single persistent `asyncio` event loop that drives both cell
    execution and any background task scheduled on it — the
    frame-update loop keeps running between cells without blocking.
  - **IPython terminal** — a real `QVideoScreen` widget kept live via
    IPython's `%gui qt` input-hook (the same mechanism that makes
    interactive `matplotlib` work), if the user has that integration
    enabled.
  - **Plain script / `python` REPL** — no persistent event loop and
    no input-hook mechanism exists here, and Qt widgets must be
    created/touched on the main thread (strictly enforced on macOS),
    so there is no clean way to get a live-updating display *and* a
    responsive prompt at the same time. Falls back to the traditional
    blocking `screen.show(); app.exec()`.
  - **Takeaway:** "watch video while still typing commands" is a
    genuine capability, but it is a Jupyter-notebook-kernel property
    (or an IPython-terminal-with-`%gui qt` property), not something
    `Screen()` can generalize to every command line.

### Composable pipelines: `Camera() -> Filter() -> Screen(overlay=...)`

Prompted by `Screen()`: could a full vision system — camera, filter
chain, live display, detection overlay — be assembled in a few lines,
the way `Camera()` already assembles a camera in one? The pieces
mostly already exist; what's missing is a thin factory layer over
them:

- **`Filter()` factory, analogous to `Camera()`/`Screen()`** — this is
  now `QFilterPipeline` (`lib/QFilterPipeline.py`): it wraps a source (and
  optionally a `QFilterRack`), filters on a worker thread, and
  re-emits `newFrame(ndarray, FrameInfo)` with `.fps` and `.shape`, so
  it feeds a `Screen()` or a DVR in turn.  A public
  `Filter(source, *filters)` would be a one-line convenience over it.
- **`Screen(source, overlay=...)`** — construct the requested overlay
  widget (`QYoloWidget`, `QTrackpyWidget`, ...), wire
  `overlay.source = source`, and call
  `screen.addOverlay(overlay.overlay)` automatically instead of the
  multi-line manual wiring every demo currently repeats.
- **The real obstacle: overlay rendering is Qt-only today.**
  `QYoloOverlay`/`QTrackpyOverlay` draw via
  `pyqtgraph.GraphicsObject.paint()` (a `QPainter` call) — that only
  works inside a real `QVideoScreen` widget. The Jupyter/`live_view()`
  path JPEG-encodes a bare numpy frame with no `QPainter` involved, so
  `overlay=` can't work there without either (a) a second,
  numpy/`cv2`-based rendering path per overlay (e.g. `cv2.rectangle`
  for `QYoloOverlay`), or (b) reusing the existing
  `QWidget.grab()`-based compositing machinery of
  `QVideoScreen.screenshot` to
  rasterize the live Qt screen + overlay into an image before
  streaming it to `ipywidgets.Image` — which still requires a real
  (if invisible) `QVideoScreen`/`QApplication` to exist even in the
  Jupyter case, unlike the current pure-`ipywidgets` `live_view()`.
- **Optional sugar, secondary to the factory-call form above:**
  operator overloading (e.g. `cam | GaussianFilter() | Screen()`) for
  a more pipeline-like feel. Worth considering only once the plain
  `Screen(Filter(cam, ...), overlay=...)` factory composition is
  solid — avoid the overload sugar becoming the first thing that has
  to be designed.

### Filters emit results; overlays subscribe instead of detecting

Today `QYoloWidget`/`QTrackpyWidget` connect to `source.newFrame`
directly and run their own detection, independent of whatever
`QFilterPipeline` is doing. That's a latent
correctness gap: if a display filter crops or geometrically
transforms the frame, the overlay's boxes are computed in raw-source
coordinates but drawn on top of a transformed frame. It also
duplicates work — `overlays/yolo.py`'s `_YoloWorker` is a hand-rolled
`QThread` + drop-frame implementation of the latest-wins handoff that
`QFilterPipeline` now provides.

Proposed fix: move detection into a filter stage — e.g.
`YOLOFilter(VideoFilter)` sitting in the rack, pass-through on
the image, emitting a results signal — so detection runs on the frame
*as it exists at that point in the pipeline*, staying correctly
aligned with what's actually displayed, and one inference pass can
feed the overlay, the planned
`QAnalysisWriter`, and a live stats readout simultaneously instead
of each running its own detector.

- **No base-class change needed.** `QVideoFilter` widgets are
  `QObject` subclasses; a filter's widget can declare its own
  `Signal` directly (`YOLOFilter.detectionsReady = QtCore.Signal
  (object)`) with zero changes to the shared base. Baking a results
  signal into `VideoFilter` itself would be the
  wrong call — those classes back nearly every filter in the project,
  and only detector-style filters (YOLO, Trackpy, maybe a future
  blob/DNN filter) ever need one; the other dozen-plus filters
  (Gaussian, threshold, gamma, ...) would carry a signal they never
  use.
- **A small opt-in convention still helps the registration side.**
  The overlay needs to find "the YOLO filter" in the rack and connect
  to it without special-casing every filter class by name. That only
  needs a consistent signal name (`resultsReady`) or a tiny marker
  mixin (`class ResultsFilter: resultsReady = QtCore.Signal(object)`)
  that just `YOLOFilter`/`TrackpyFilter` additionally inherit from —
  additive and opt-in, not a change to `VideoFilter`.
- **Registration/enable API needed on `QFilterRack`** — the overlay
  needs to find-or-create the detector filter instance by name/type,
  connect to its results signal, and enable it if it isn't already
  active; if the user later disables or removes that filter from the
  rack, the overlay needs to notice and clear its drawn results rather
  than show stale boxes.
- **Migration cost:** a real refactor of two shipped widgets
  (`QYoloWidget`, `QTrackpyWidget`) plus their tests.  A slow detector
  would run on the pipeline's single worker thread and set the pace of
  every later filter, so a detector probably wants its own pipeline.
- **Natural pairing with the YOLO `cv2.dnn` test case** above — worth
  designing the filter/signal split and the torch-free backend
  together rather than migrating YOLO twice.

---

## Remote display and control: an iPad as the instrument panel

Idea (2026-10-26): watch and steer an experiment from an iPad over Wi-Fi.
A native iOS port is not practical: PySide6 runs on iOS only since Qt 6.12
and is early, and there are no iOS builds of OpenCV, `psutil` or `h5py`.
iOS also cannot load a GenTL `.cti` producer or reach USB3 Vision and GigE
cameras, so only UVC webcams would work.  Keep the camera and the
acquisition on the host and make the iPad a client in its browser.

- **Expected display rate**, estimated from JPEG sizes measured on a Mac
  (8-bit gray, OpenCV quality 95; not yet measured over Wi-Fi): 640x480 is
  88 KB per frame, 21 Mbit/s at 30 fps; 1280x720 is 217 KB, 51 Mbit/s;
  1920x1080 is 498 KB, 117 Mbit/s.  Quality 80 needs a half to a third of
  that.  A good Wi-Fi 5 or 6 link sustains 100-400 Mbit/s, so expect a
  steady 20-30 fps up to 1080p, and a delay of about 60-150 ms from sensor
  to screen.  That suits watching and steering, not a feedback loop, which
  stays on the host.  Faster than 30-60 fps needs a video codec (H.264 or
  HEVC over WebRTC), not JPEG.
- **`Camera.live_view` is not built for a network.**  It sets an
  `ipywidgets.Image` every 1/30 s and sends each frame through the Jupyter
  connection as base64, without asking whether the client kept up, so on a
  slow link the picture falls behind in time instead of dropping frames.
- **A streaming component**: the camera keeps its full hardware rate and
  only the display is limited; send the newest frame only (the idea of
  `QFrameRelay`) and wait for the client to acknowledge before sending the
  next; binary frames over a WebSocket, or MJPEG over HTTP, with the size
  and quality chosen to fit the link; overlays (particle markers, an ROI)
  sent as data and drawn by the client; controls through the existing
  property interface.
- **To do first**: prototype the stream and measure it on David's network
  with an iPad, comparing 720p and 1080p and qualities 80 and 95.

---

## DVR Enhancements

- **Metadata sidecar** — write a JSON file alongside each recording
  containing camera settings, frame rate, and timestamps so recordings
  are self-describing without opening the HDF5 file.
- **Playback speed control** — the DVR player currently plays at
  real time; add a rate spinbox for slow-motion and fast-forward review.
- **Delivered frame rate: settled on a FLIR camera (2026-10-27).**
  `QCamera.actualFps` (4.7.0) is the rate that a camera delivers, beside
  `fps`, the rate that was asked for, and `QVideoSource.fps` reports it.
  `QGenicamCamera` reads `AcquisitionResultingFrameRate` (then the older
  names) and falls back to `fps`.  On the FLIR camera the node is the
  delivered rate, not the maximum: 32.640 against 32.63 measured, and
  13.039 against 13.04 measured with a 2.5-frame exposure.  With
  `AcquisitionFrameRateEnable` off the camera free-runs and
  `AcquisitionFrameRate` is read-only and does not follow the exposure, so
  `fps` alone would mislead; no change to `actualFps` is needed.  Not
  tested: whether the node falls when the camera's buffers overrun, and
  whether a request above the maximum is clamped (it needs the frame-rate
  enable).  OpenCV cameras use the rate that the driver reports; QVideo
  does not measure it (decided 2026-10-26).  The file header ignores the
  interval setting (`nskip`) on purpose: recording every Nth frame plays N
  times faster, a time-lapse (decided 2026-10-27); transcode to change it.
---

## Core dependency: OpenCV

`opencv-python` stays a core dependency: it is too pervasive to make
optional (camera backend, DVR writer and reader, filters, resolution
probing).  Accepting `opencv-python-headless` as an alternative is not yet
possible via PEP 508; document it as a note for headless deployments if
requested.

---

## Testing and Quality

- **Hardware-in-the-loop tests** — optional test suite (skipped when
  hardware is absent) that exercises real cameras to catch
  driver-specific regressions.
- **Performance benchmarks** — track frame-drop rate and latency across
  commits for high-frame-rate cameras.

---

## Documentation Gaps  **Done 2026-11-06**

Some pages of the ReadTheDocs site are API listings with little prose.
Fill the gaps so that a page gives a user enough context to use the module
without reading the source.

- **Camera backends** (`docs/api/cameras.rst`) — an introductory paragraph
  per backend covering the target hardware, the SDK prerequisites, the
  install command, and a minimal usage snippet.
- **DVR** (`docs/api/dvr.rst`) — describe the recording formats (HDF5 with
  timestamps and lossless compression; video files written by PyAV or
  OpenCV, and the codec each one uses), the `.newFrame` / `.fps`
  duck-typing contract, and a short wiring example.
- **Overlays** (`docs/api/overlays.rst`) — add a paragraph covering
  `QVideoScreen.composite` and composite-frame recording.

---

## Broken PyPI Page Graphic  **Done 2026-04-25; checked 2026-11-06**

Fixed in 4672f6d: `README.md` uses the absolute raw.githubusercontent.com
URL of `docs/dvrdemo.png`, which answers 200.  Confirm on the PyPI page
after the next release.  The original report:

The image on the QVideo PyPI page fails to render.  PyPI serves
`README.md` as the project description but does not resolve relative
image paths or GitHub-hosted raw URLs that require authentication.

- Identify the broken `![…](…)` reference in `README.md`.
- Replace the path with an absolute `https://raw.githubusercontent.com/…`
  URL pointing to the `main` branch so PyPI can fetch it directly.
- Verify the fix locally with `twine check dist/*` (renders the long
  description and flags broken markup) before the next release.

---

## Distribution

- Add references to relevant literature in `README.md` (holographic
  video microscopy, particle tracking, YOLO object detection).
- Conda-forge recipe for users who prefer conda environments.

---

## OpenCV 5 Feature Adoption  **Compatible and adopted (4.17.0); tidied 2026-11-13**

OpenCV 5 improves property setting (see the platform-specific capture
backend selection in `cameras/OpenCV/_camera.py`).  A full-codebase review
(2026-07-10) found nothing that breaks, and the dev environment has run on
`cv2==5.0.0` since:

- [x] **No legacy C API** (`CvMat`, `IplImage`, `cv2.cv`) anywhere in the
  codebase (grep), so the biggest breaking change of OpenCV 5 does not touch
  QVideo.
- [x] **`numpy` and `opencv-python` are unpinned** in `pyproject.toml`, so
  NumPy 2.x needs no action.
- [x] **The new DNN engine** (ONNX operator coverage from about 22% to 80%,
  `cv2.dnn.readNet`, `ENGINE_AUTO`/`ENGINE_NEW`/`ENGINE_ORT`, `NMSBoxes`)
  is used: `lib/dnn.py` and the `cv2.dnn` backend of `_YoloWorker`, released
  in 4.17.0 (see "OpenCV DNN Framework" below).
- Cosmetic, no action: Python calls accept keyword arguments broadly
  (`threshold.py`, `exposure.py` and `artistic.py` could use them), and the
  interpolation of `warpAffine` and `remap` was revised in 5.x, so the output
  of `dejitter.py` shifts slightly (not a bug; it matters only for
  bit-exact reproducibility across OpenCV versions).

---

## OpenCV DNN Framework — New Capabilities

OpenCV 5.0 (released 2026-06-04) rewrote the `cv2.dnn` engine and
raised ONNX operator coverage from ~22% to ~80% (see "OpenCV 5
Feature Adoption" above). The dev environment is confirmed on
`cv2==5.0.0`. Survey of what this opens up for QVideo, roughly
ordered by value vs. effort:

- **Torch-free YOLO backend (test case — start here)** — see below.
- **Face/landmark detection with zero extra dependencies** —
  `cv2.FaceDetectorYN` (the YuNet model, `cv2.dnn` under the hood,
  Apache-2.0) as the implementation for the planned `QFaceWidget`
  (see "Analysis Overlays") instead of MediaPipe or dlib.
- **Learned segmentation as a `QForegroundEstimator` option** — an
  ONNX segmentation model (U-Net/DeepLabV3-style) alongside the
  existing classical MOG2 method, selectable per use case.
- **Super-resolution filter** — `cv2.dnn_superres`
  (EDSR/FSRCNN/ESPCN/LapSRN) as a new `VideoFilter` for upscaling
  feeds from low-res USB cameras.
- **Text/OCR overlay** — `cv2.dnn_TextDetectionModel` /
  `TextRecognitionModel` (EAST + CRNN) to read burned-in timestamps,
  instrument displays, or labels in the field of view.
- **Monocular depth estimation** — a lightweight MiDaS-style ONNX
  model as a software fallback pseudo-depth overlay where dedicated
  depth hardware (Kinect/RealSense, see "New Camera Backends") isn't
  available.
- **VLM/natural-language frame captioning** — OpenCV 5 bundles VLM
  support (Qwen 2.5, PaliGemma, etc.); a "describe this frame" widget
  could auto-annotate recordings or flag notable events during
  long unattended acquisitions.
- **Anomaly/novelty detection** — a small autoencoder-style ONNX
  model flagging frames that deviate from a learned baseline; pairs
  with the hot-plug / long-duration-recording themes above.
- **Foundational: a shared helper, `lib/dnn.py`** (design, 2026-11-06;
  replaces the `DNNFilter`/`QDNNOverlay` base-class pair proposed
  earlier).  See "Design: filter, overlay or both" below.  Build this
  first, with the YOLO test case as its first user.

### Design: filter, overlay or both  **Decided 2026-11-06**

Where a model goes depends on what it outputs.  A filter transforms
frames; an analysis produces data (the same ground on which a trackpy
filter and a YOLO filter were rejected).

- **Image in, image out: a `VideoFilter`**, in the pipeline between the
  source and its consumers.  Super-resolution, learned segmentation (an
  option next to `QForegroundEstimator`), depth maps, learned denoising.
  These models are slow, so they subclass `AsyncVideoFilter`, which
  already drops frames.
- **Image in, structured data out: an overlay** (`QOverlayWidget`), drawn
  by the screen and emitted as a signal for `QAnalysisWriter`.  YOLO
  detection, faces and landmarks (`FaceDetectorYN`), OCR, captions,
  anomaly scores.
- **The YOLO test case is neither.**  It stays `QYoloOverlay`; the change
  is inside `_YoloWorker`, which accepts either detector (`ultralytics` or
  an ONNX model through `cv2.dnn`), with a backend choice in the widget.
- **No base-class pair.**  What the two kinds share is not a filter or an
  overlay: a plain, non-Qt helper in `lib/dnn.py` (like `imageops`) that
  loads the model, calls `blobFromImage`, picks the engine, runs the
  forward pass and offers a postprocessing hook.  A filter and an overlay
  worker each use it.  No parallel hierarchies, no Qt in the model code,
  and it is testable without a GUI with a tiny ONNX model.  It takes the
  engine or backend as a parameter, `ENGINE_AUTO` by default.
- A model can produce both (a segmentation network gives a mask and
  regions).  Start with the output that is needed; the overlay worker may
  call the same helper later.

First step: `lib/dnn.py` and the `cv2.dnn` backend of `_YoloWorker`, which
exercises the helper on a real model.

**Done 2026-11-06 (uncommitted until reviewed):** `lib/dnn.py` (`DNN`,
`letterbox`, `prepare`), the OpenCV backend of `_YoloWorker`
(`backend='auto'|'ultralytics'|'opencv'`, `imgsz`, `names`; `decode()` for
the YOLOv8-and-later layout `(1, 4 + nc, N)`), tests with a tiny ONNX
file written by hand (`tests/onnxfile.py`), docs, and `YoloDemo`
(`--model x.onnx --imgsz N --names a,b --backend ...`). **Tested 2026-11-06 on
a real export** (`yolo11n.pt` to ONNX with Ultralytics 8.4, opset 18): the
OpenCV backend finds the same five objects as `ultralytics` on `bus.jpg`, with
the same labels; boxes differ by up to 9 pixels (square padded input against
Ultralytics' minimal padding) and the weakest score is 0.4 against 0.6. Speed
on the dev machine's CPU (10 cores): 27 ms a frame with OpenCV, 34 ms with
`ultralytics`. Importing `ultralytics` sets `cv2.setNumThreads(0)`, which made
OpenCV four times slower (98 ms); the import is lazy now and restores the
threads. `yolo26n.pt` exports with the same `(1, 84, 8400)` layout (Ultralytics
8.4, default options) and reads the same way: same five objects, 27 ms, so no
change to `decode()` was needed; an export made with other options may differ.
**Not yet done:** the filters (super-resolution, learned segmentation, depth),
which use `DNN` the same way.

**Speed on CUDA machines.**  The standard `opencv-python` wheels are
CPU-only: `DNN_BACKEND_CUDA` needs OpenCV built from source with CUDA, so
an NVIDIA GPU gives no speedup with the pip wheel.  `torch` wheels bundle
CUDA (and Apple MPS), so `ultralytics` stays as the opt-in accelerated
backend.  For YOLO-class models a GPU is typically several times faster
than the CPU (not measured here); for small models such as `yolo11n` at a
camera's frame rate, the copy of each frame to the GPU can cancel it.
`cv2.dnn` has no Metal path on a Mac and no GPU option on a Raspberry Pi;
the CPU is enough for small models there.

- [ ] **Test ONNX Runtime through OpenCV 5** (`cv2.dnn.ENGINE_ORT`) on a
      CUDA machine: `onnxruntime-gpu` wheels ship with CUDA, and the CoreML
      provider covers Apple hardware.  If it works with the pip wheel, it
      gives GPU inference with neither `torch` nor a source build.  Not
      yet checked whether the engine is usable that way.

### Test case: torch-free YOLO via `cv2.dnn`  **Built and released (4.17.0)**

`overlays/yolo.py`'s `_YoloWorker` had hard-required `ultralytics`, which
pulls in `torch`, the heaviest optional dependency in the project.  It now has
a `cv2.dnn` backend **alongside** the `ultralytics` path
(`backend='auto'|'ultralytics'|'opencv'`; see the results above), and the
documentation explains how to prepare an ONNX export.  The findings that
shaped it, kept for the reasons they give:

- **Keep `torch`/`ultralytics` as an opt-in accelerated backend.**
  OpenCV 5's new DNN engine is CPU-only at launch (its hardware
  acceleration is CPU-side: Intel IPP/AVX, Arm KleidiCV, Qualcomm
  FastCV, RISC-V RVV). Real GPU acceleration for `cv2.dnn`
  (`DNN_BACKEND_CUDA`) requires building OpenCV from source with CUDA
  — the standard `opencv-python`/`opencv-python-headless` pip wheels
  don't include it. `torch`'s pip wheels bundle CUDA (and Apple MPS)
  out of the box. So `cv2.dnn` should be the lightweight default;
  `ultralytics`/`torch` remains the answer for users who have an
  NVIDIA GPU and want maximum throughput.
- **Reimplementation work needed:** `ultralytics`'s Python API does
  box decoding, confidence filtering, and NMS internally.  A
  `cv2.dnn` path needs to redo that manually with
  `cv2.dnn.NMSBoxes` plus manual decoding of the YOLO output tensor
  layout — which differs between YOLO versions/export conventions,
  so the decoding logic must be pinned to a specific export
  convention and documented as such.
- **Do not bundle a `yolov11n.onnx` file in the QVideo repo or
  package as a default fallback.** Ultralytics licenses all
  pretrained YOLO checkpoints (including exports derived from them)
  under AGPL-3.0 by default; their own license page states that using
  the models obligates releasing the complete corresponding source of
  "the larger application" under AGPL-3.0 unless the user holds an
  Ultralytics Enterprise license. That is a materially stronger
  copyleft obligation than QVideo's own GPL-3.0-or-later, and
  redistributing the weights as a bundled default could pull
  downstream users — especially commercial ones — into those terms
  without them realizing it. Also a plain repo-hygiene concern:
  bundling a binary model blob conflicts with the "media files belong
  only under `docs/`" / no-build-step / small-footprint conventions
  already in place (see "Reduce Core Dependencies").
  Alternatives to write into the user instructions instead:
  - Auto-download-on-first-use from a canonical source (mirroring
    what `ultralytics.YOLO(model_name)` already does), caching
    locally, with a clear notice of the AGPL-3.0 terms and a pointer
    to Ultralytics' Enterprise licensing page for commercial users
    who need to avoid them.
  - Document how a user exports their own `.onnx` from a YOLO
    checkpoint they already have rights to use (`torch` is required
    for the one-time export step even though it's not needed at
    inference time — "torch-free" applies to runtime, not model
    preparation).
  - Investigate whether the [OpenCV Zoo](https://github.com/opencv/
    opencv_zoo) has a permissively-licensed (Apache-2.0) general
    object-detection model suitable as a truly redistributable
    default, separate from anything YOLO/Ultralytics-derived.
