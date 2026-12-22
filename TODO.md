# QVideo: open work

What is left to do, by topic.  A choice that has been made, with its reason,
is in [DECISIONS.md](DECISIONS.md); what was done is in
[CHANGELOG.md](CHANGELOG.md) and the history of the repository.  When an item
is finished, delete it.

- [Next](#next)
- [Flaky CI jobs](#flaky-ci-jobs)
- [Checks that need hardware or a person](#checks-that-need-hardware-or-a-person)
- [Web screen](#web-screen)
- [Ideas](#ideas)
- [Design note: streams across machines](#design-note-streams-across-machines)
- [Design note: saturation and spatial calibration](#design-note-saturation-and-spatial-calibration)

---

## Next

In this order:

- [ ] A saturation indicator on the screen, then spatial calibration (pixel
      size, scale bar, ruler).  Both are designed
      [below](#design-note-saturation-and-spatial-calibration).
- [ ] A documented recipe for hardware trigger and strobe.  Many GenICam
      cameras already expose them as properties.
- [ ] Decide what the web screen is: part of `screens/`, or a package for
      streaming.  Decide it from the
      [design note](#design-note-streams-across-machines), not from its size.

Waiting for a collaborator who needs it: frames paired across cameras by
their hardware timestamps.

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

**The settings in a recording.**  Starting a recording reads every property of
the camera, holding it.  Time this with the Blackfly (`-g` and `-f`), which has
hundreds: the picture must not stop for long, and the settings must be there.

- [ ] **The Basler, IDS, MV and VimbaX trees** have never run on hardware,
      in the program or in a worker.  Look for a call that a tree makes
      beyond the registered properties: only plain values cross the process.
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
- [ ] **Overlays and touch.**  The `overlays` list in the header can carry
      primitives (circle, cross, line, text) with an id, image coordinates
      and a flag for "draggable", in the message of the frame that they
      belong to; the page sends pointer events back.  The adapter that turns
      QHOT's traps into primitives belongs in QHOT.
- [ ] **Bandwidth.**  JPEG at 1280 by 1024 takes about 31 Mb/s at 30 frames
      a second, and several times that for speckle.  H.264 would need less,
      and https.  Not needed yet.
- [ ] **In a notebook**, the same page could show a remote instrument
      (anywidget).

---

## Ideas

Nobody is waiting for these.  Ask who needs one before building it.

**Cameras.**  A user has asked for Hamamatsu (the `DCAM-API`, through the
Python code of Hamamatsu's SDK, `dcamapi4-py` or `pyDCAM`; Windows and Linux).
Before starting, ask that user:

- [ ] Which model is it, and on which operating system?
- [ ] Can they run tests for us, and how soon after a change?
- [ ] What do they need first: frame rate, 16 bit frames, a trigger?

Other candidates: Andor (SDK3), Thorlabs (`thorlabs_tsi_sdk`), PCO (the `pco`
package), and Aravis, whose GenTL producer was experimental in 0.9.0.  Check
first whether the camera offers GenICam, which QVideo has.  Depth cameras
(Azure Kinect, RealSense) need an extension of the frame type.

**Region of interest and resolution.**  Draw a rectangle on the screen and
crop the sensor to it (`OffsetX`, `OffsetY`, `Width` and `Height` of a
GenICam camera), or the frame where the sensor cannot.  Offer the sizes of a
GenICam camera, with presets, in a drop-down, as the OpenCV backend does.

**Help a user choose settings for speed.**  Exposure, region of interest,
binning, bit depth and the throughput limit interact, and each costs
something else: field of view, resolution, noise or contrast.  Vendors offer
calculators and fixed presets (Basler's Frame Rate Calculator, Andor's
OptAcquire), and none measures the outcome.  QVideo can: a recipe in
`demos/` could try combinations in a safe order, read
`ResultingFrameRate`, measure the noise from the difference of two frames
and the saturated fraction, and show a table: "400 fps, field of view 25%,
noise +30%".  A language model could choose from that table and explain, with
the user's approval of each change and no frame leaving the machine.

- [ ] Try the first step by hand on the Blackfly S, and see how much of the
      table is the same for every camera.
- [ ] Ask collaborators with other cameras which compromises they make.

**Choosing a camera.**  Switch cameras in a running `QCamcorder` with a
`QCameraChooser`, which means closing one and opening another while the
screen, the recorder and the filters keep their connections.  Offer the
cameras of every backend when a program starts with no flag.
`cameras/chooser.py` does five jobs; if it grows, split it.

**Analysis.**  An overlay that fits holograms with `pylorenzmie`; a blob
counter that needs no trackpy; faces with OpenCV's `FaceDetectorYN`; a
`QAnalysisWriter` that saves the results of an overlay.  An overlay detects
on the frames of its source, so a filter that crops what the screen shows
would misplace the markers.  It has not been seen; if it is, give the
overlay the pipeline as its source.

**Neural networks as filters.**  `lib/dnn.py` runs an ONNX model for the YOLO
overlay.  A model that returns an image (super-resolution, segmentation,
depth) would be a `VideoFilter` that uses the same helper.

**Deep images.**  `uint16` versions of the filters that still get an 8 bit
copy (gamma and exposure with larger lookup tables, Laplacian and Sobel in
floating point).  Tests on viva-genicam's fake camera, once it can change
its pixel format.

**Recordings.**  Play faster or slower than real time.

**Distribution.**  A conda-forge recipe.  References to the literature in the
documentation.

---

## Design note: streams across machines

Draft of 2026-12-20; nothing is built.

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
  cameras).  JPEG stays the business of the browser sink.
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

The web screen is already split into plain-Python modules.  `_access`, `_tls`
and most of `_server` are what a node link would share; `_page`, the JPEG in
`_frames.Encoder` and `_qrcode` are the browser's.

*Order.*
1. Write the protocol of a node link as a module docstring, in the manner of
   `lib/remote/protocol.py`, before any code (frames, `FrameInfo`, clock,
   events, loss, who may control).
2. A sink and a source for one link on a loopback, in the tests, with the
   noise camera, through `tests/conformance.py` as `QRemoteCamera` is.
3. Only then, extract what the web screen and the link share, and decide the
   name and the place of the package.

*Not decided:* whether a node link needs the property protocol at all (a
filtered stream has no camera); whether the worker of `QRemoteCamera` should
speak the same wire, so that a camera in another process and a camera on
another machine are one case; the cost of lossless frames on a wireless
network (a 2 megapixel `uint16` frame at 30 fps is 120 MB/s raw).

---

## Design note: saturation and spatial calibration

Draft of 2026-12-20; nothing is built.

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
  screen, and the idea of helping a user choose settings, which wants the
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
  and still do not; the scale is then lost in the file.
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
