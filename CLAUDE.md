# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with
code in this repository.

## Commands

```bash
# Run all tests
python -m pytest

# Run a single test file
python -m pytest tests/test_qgenicamcamera.py

# Run a single test
python -m pytest tests/test_qgenicamcamera.py::TestRead::test_frame_shape

# Run with coverage report (fails under 95%: add --cov-fail-under=0
# when running only some of the tests)
python -m pytest --cov --cov-report=term-missing

# Type-check lib/ (a CI job; configured in pyproject.toml)
pyright

# Build HTML documentation  (output: docs/_build/html/index.html)
sphinx-build -b html docs docs/_build/html
```

No build step is required. The package is used directly from the source tree.

## Media files

Media files (PNG, JPG, GIF, AVI, MP4, etc.) belong only under `docs/`.
Never commit media files to the repo root or any non-docs directory.
`.gitignore` enforces this for new files; already-tracked files outside
`docs/` should be removed with `git rm`.

## Scratchpad directories

Any directory named `devel/` (at any depth) is a local scratchpad and is
excluded from git via `.gitignore`.  These directories exist only on the
developer's machine and must never be committed.

## Open work and decisions

`TODO.md` holds open work only: delete an item when it is finished.  A choice
that is settled, above all a feature that was considered and not built, goes
into `DECISIONS.md` in a line or two, with its reason.  Read it before
proposing a feature.

## Releasing

`pyproject.toml` is the single source of truth for the version number.
`__init__.py` and `docs/conf.py` read it via `importlib.metadata` — do not
duplicate it there.  `CITATION.cff` is auto-updated by CI (`.github/workflows/
update-citation.yml`) on tag push — **never edit `CITATION.cff` manually**.

The package is imported from the source tree through an editable install
(`pip install -e . --no-deps`).  The code is always current, but the
metadata that `importlib.metadata` serves (version, dependencies) is a
snapshot of `pyproject.toml`.  Run the command again in each development
environment after changing the version, the dependencies or the package
list; `pip uninstall` cannot remove an old install while a stale
`QVideo.egg-info` is in the repository directory, so delete what the old
versions left in `site-packages` by hand: `qvideo-*.dist-info`,
`__editable__.qvideo-*.pth` and `__editable___qvideo_*_finder.py`.  Keep the
three of the current version.  The last two run whenever Python starts, and
can make a module that was moved or deleted seem to exist.

Release steps:

1. Bump `version` in `pyproject.toml` only, then refresh the editable
   install.
2. Commit and push.
3. Tag and push the tag:

```bash
git tag vX.Y.Z && git push origin vX.Y.Z
```

The tag push triggers two CI workflows automatically:
- `publish.yml` builds the package, publishes to PyPI, **and creates the
  GitHub Release** (do not run `gh release create` manually — it will
  conflict with CI and fail).
- `update-citation.yml` updates `CITATION.cff` and commits it back.

The GitHub Release event fires Zenodo's webhook and mints a DOI.

## Architecture

QVideo is a Qt framework — compatible with PyQt6 and PyQt5 (PySide6 is
experimental) — for integrating scientific cameras into research applications.
The design separates hardware communication, threading, property introspection,
and UI into distinct layers.

**Qt binding.**  A binding is essential but is an optional extra
(`QVideo[pyqt6]` recommended, `[pyqt5]`, `[pyside6]` experimental), never a
hard dependency: pip cannot say "use whichever is installed", and a forced
install would break Raspberry Pi systems that use the system `python3-pyqt*`
packages.  `import QVideo` with no binding raises an `ImportError` naming the
extras.  PySide6 is experimental: the suite has passed under it on macOS, and
it crashes at random, in CI above all.  `TODO.md` ("Flaky CI jobs") has the
crashes that are open, one of them ours (a pipeline that is dropped while its
source emits), and the differences of PySide6 to know when a test fails there
and not under PyQt.  Two matter when writing code: a lambda that is connected
to the signal of an object in another thread runs in that thread, and the
override of a slot is not called when the sender lives in another thread
(connect to a slot that is not overridden, as
`QCameraTree._onPropertiesChanged`).  CI
runs PySide6 weekly, with Python 3.15 and Windows, in `experimental.yml`,
not on each push.  Abstract
`QObject` classes use the shared `QABCMeta` (`lib/_qabc.py`) rather than
defining their own metaclass, and `__setattr__` overrides on `QObject`
subclasses must use `super().__setattr__` (`object.__setattr__` is rejected
by Python 3.12 and earlier under PySide6).

**Import order.**  Import `qtpy` (or QVideo, which imports it first) before
`pyqtgraph` in every module, script and example.  `qtpy` honors `QT_API`;
`pyqtgraph` chooses a binding of its own when it is imported first, and `qtpy`
then follows it, so `QT_API` is ignored.  A script in a string runs in an
interpreter of its own and needs the same order.  `tests/test_import_order.py`
checks it.

### Layout

Each top-level directory has a short `README.md` that says what it is for.
`lib/` holds the base classes that applications, backends and filters
subclass, and the machinery that they run on (`launch()`, `QSnapshot`); a
finished widget that nobody subclasses belongs in `widgets/`.
`cameras/`, `screens/`, `filters/`, `dvr/` and `overlays/` hold families of
implementations (`cameras/` also has the table of backends, the code that
opens a camera from it, and the command-line chooser, all in `chooser.py`;
`screens/` has the window screen, `QVideoScreen`, and the web screen),
`demos/` the recipes, and `interactive/` the notebook and script front door
(`Camera()`, `Filter()`).  Update a directory's README when its role or
contents change.

### Core abstractions (`lib/`)

**`QCamera`** is the abstract base for all cameras. Subclasses implement three
methods:
- `_initialize() -> bool` — open the device, call `registerProperty` /
  `registerMethod` for every adjustable parameter, return success
- `_deinitialize()` — release the device
- `read() -> (bool, ndarray | None)` — capture one frame

`registerProperty(name, getter, setter, ptype, **meta)` stores a
`PropertySpec` (`spec.getter`, `.setter`, `.ptype`, `.minimum`, `.maximum`,
`.step`, `.unit`, `.choices`, `.hidden`; it also reads like the dict it replaced) in
`self.properties` (a dict by name). The base-class `get` / `set` / `execute`
all route through this dict. One reentrant lock (`camera._mutex`, a
`FairRLock` of `lib/_fairlock.py`, which a waiting thread gets before the one
that released it) serializes all device access: `registerProperty` and
`registerMethod` wrap every getter, setter and method in it and `saferead`
holds it per frame, so nothing is read or written during a frame read and
backends need no locking of their own.  The lock is private: code above a
camera never takes it.  A GUI that must read several properties asks the
camera for `state(names)` (or `QGenicamCamera.nodeState`), read under one
hold of the lock: the capture thread holds it while it waits for a frame, so
a GUI that asks for the lock once per property stalls.  A GUI does not poll
for what a camera changes by itself: it calls `camera.watch(names)`, and a
backend that can tell overrides `_changes()`, which `saferead` calls after
each frame (holding the lock, in the capture thread), and the camera emits
`propertiesChanged(dict)`; `QVivaCamera` asks viva-genicam's `poll()`, which
names the features whose `PollingTime` has passed, and `QGenicamCamera`
tells the node map how long it has been (`NodeMap.poll(ms)`) and reads the
watched nodes, both only after a write to a watched feature and while an
`...Auto` mode is on; a camera in a worker reports through a `changes`
event that `QRemoteCamera` re-emits. `__getattr__`
delegates attribute access (`camera.fps`) to registered getters, so subclasses
do not need explicit Python properties for every camera parameter; a new
public attribute can be added by a constructor only, so that a misspelled name
raises (`_CameraMeta` marks a finished camera).  A
backend whose properties have the names of a standard (GenICam's `Width`)
lists the shared lowercase names (`width`, `height`, `fps`) in
`camera.aliases`; an alias works as an attribute and in `get`, `set` and
`shape`, but it is not a property, so it is not in `properties`, `settings` or
`state()`.  `settings` has the values of the properties that can be set, to be
saved and restored; `state()` has those of all of them, or of the names that it
is given (a snapshot is a picture: `QSnapshot`).  `set()` announces a changed
shape: for a property in `shapeProperties` (by default `width` and `height`)
it reads `shape` before and after the setter and emits `shapeChanged` if it differs,
so a setter does not emit the signal.  Two class methods answer the
chooser before a camera exists: `precheck()` raises if the camera cannot
open on this machine (the default accepts everything) and `deviceNames()`
returns `{cameraID: name}` for the devices that the system can list (the
default is `{}`).

**`Camera()`** (`interactive/camera.py`) is the headless front door: it
discovers a backend, creates a `QApplication` if there is none (and keeps
it alive), and returns a proxy that reads frames.  The
proxy's `filters` list is applied by `read()` and `live_view()`, and
**`Filter()`** (`interactive/filter.py`) lists the filters and builds them
by name.  The notebook features (the chooser that `await Camera()` shows,
`live_view` and `controls`) are in `interactive/widgets.py`, the only module
that imports `ipywidgets`; `camera.py` reaches it through `_notebook()`,
which imports it on first use, so `Camera()` needs no `ipywidgets`.  Outside a
notebook (`_in_notebook()`), `live_view`, `controls` and `show` open a window
instead (`interactive/windows.py`), run an event loop until it is closed, and
leave the camera open (`QVideoSource.keepOpen`); a user must not have to know
which front end runs.  The
table of backends that `Camera()` and the command-line chooser share is
in `cameras/chooser.py`.

**`QVideoSource`** wraps a camera in a `QThread`, calling `camera.saferead()`
in a loop and emitting `newFrame(ndarray)`. It is the standard way to drive a
camera from the GUI thread.

**`FrameSink`** (`lib/framesink.py`) is the consumer side of a source: a mixin
with a `source` property whose setter disconnects the old source and connects
the new one, through two hooks, `_attach(source)` and `_detach(source)`, that
a consumer overrides.  `QVideoScreen`, `QWebScreen`, `QOverlayWidget` and
`QRecorder` are sinks; assign `x.source = source` and never connect a sink to
a source by hand.  `QFilterPipeline` is a sink and a source at once, so its
sink side is `upstream`: its `source` is the camera that it wraps.

**`QCameraTree`** is a `pyqtgraph.parametertree` widget. It reads
`camera.properties` to auto-build a control tree — no manual UI code needed
per camera. It requires `properties` to be a proper dict (populated via
`registerProperty`).  A number that has a range (`minimum` and `maximum`, or the
limits of a GenICam node) is a `'sliderspin'` control: `widgets/qsliderspinbox`
is the plain widget, and `lib/_sliderspin.py` makes it a pyqtgraph parameter
type (the module imports the widget only when a control is made, because
`QVideo.widgets` imports `QVideo.lib`, and `lib` must not import `widgets` at
import time; pyqtgraph hides the editor of a number until its row is clicked,
so the item sets `hideWidget = False`).  It writes the camera in a worker thread
(`lib/_writequeue.py`: the latest value of each property wins, in the order of
the last touch), because a call in the interface thread waits for the camera
lock that the capture thread holds while it waits for a frame, and a slider
that is dragged would freeze the window; a change therefore reaches the camera
a moment later (`tree.flush()` waits for it, `threaded=False` writes inside
the change).  The camera's answer is not shown over a control that the user has
changed since (a per-property edit count).  A number that cannot be written now shows its
spin box only (the item hides the slider while the parameter is disabled).  A
backend's tree does not override `_sync`: it overrides `_toCamera`,
`_fromCamera`, `_readback` or `_announce`; `QGenicamTree` also reads the nodes
that it shows (limits, access, values that the camera changed) in a second
worker, `_refresh`, never in the interface thread.

**`VideoFilter`** objects run in a **`QFilterPipeline`** (a worker thread),
optionally driven by a **`QFilterRack`** of filter widgets, between a
source and its consumers.

### Camera backends (`cameras/`)

Each backend lives in its own subdirectory and follows the same pattern:
- `Q<Name>Camera` — subclasses `QCamera`
- `Q<Name>Tree` — subclasses `QCameraTree` if extra UI logic is needed
- `__init__.py` exports both

`QVideoSource(camera)` runs any camera in a thread; a backend has no source
class of its own.  The retired `Q<Name>Source` names still work, with a
`DeprecationWarning`, through `cameras/_deprecated.py`.

Hardware-specific packages (`harvesters`/`genicam` for GenICam, `PySpin` for
Spinnaker) are soft dependencies: the import is wrapped in
`try/except (ImportError, ModuleNotFoundError)`. Any module-level names derived
from those imports must also be inside the `try` block (not after it).

A backend whose library holds the interpreter lock gets `worker=True` in its
`BACKENDS` entry: `chooser.create_camera` then opens it in a `QRemoteCamera`
on macOS and Linux, with no command-line flag for that.  No backend needs it
now: `genicam` later than 1.6.0 releases the lock while it waits for a frame
(`DECISIONS.md`, "Cameras").  `QRemoteCamera` is also for a camera whose
library needs another Python (`python=`).  There are no backends for single
vendors but Flir: `-g` (Viva) is meant for every camera that follows the
standard, one with special requirements can have a backend when somebody can
test it, and a subclass of `QGenicamCamera` with a `producer` does the rest.

Any backend can run in a worker (`QRemoteCamera(key)`), so a backend and its
tree must keep to what crosses the process, which is plain data: the types of
the registered properties are `bool`, `int`, `float` or `str` and their
metadata can be pickled; the frames are `uint8` or `uint16`; the camera can be
made without a `QApplication`; and its tree asks the camera for registered
properties and methods, or for `nodeTree`, `hasNode` and `nodeState`, and
never for a native object or a callback.  `tests/test_conformance_remote.py` runs the
whole contract through the worker with the noise camera.  The protocol,
including what it does not guarantee (every frame), is in the docstring of
`lib/remote/protocol.py`: change it there when the code changes.

When adding a new backend, do both of the following:

1. `cameras/chooser.py` — add an entry to `BACKENDS` (module path, camera
   class name, tree class name, display label, command-line flag and its
   help string, and `worker=True` if its library holds the interpreter
   lock), at the position of its priority: `Camera()` tries the backends
   in the order of the table, with the noise camera last.
2. `tests/test_conformance_<name>.py` — mix `CameraConformance`
   (`tests/conformance.py`) into a `TestCase` that defines `makeCamera()`,
   returning a camera on a simulated device, so that the backend must pass
   the contract that the rest of QVideo relies on.  Fix the backend, not
   the check, unless the contract itself is wrong for every backend.

**`cameras/Noise`** is the reference implementation — no hardware required,
used as a model for tests and for verifying the framework.

**`cameras/Genicam`** uses the
[Harvesters](https://github.com/genicam/harvesters) library and a GenTL
producer `.cti` file to communicate with GenICam-compliant cameras. Producer
files live in `cameras/Genicam/producer/`; `_nodes.py` is the one module
that knows the types of nodes. The `protected` list tracks features
whose access mode changes after `device.start()` (i.e. features that require
stopping acquisition to reconfigure).

### Applications and demos

A demo or application is a widget class that takes the camera tree
(`QCameraTree`) as its first argument.  Its `__main__` block is one call,
`launch(Class, 'Title')` (`lib/_launch.py`), which chooses the camera from
the command line, makes the widget the center of a `QMainWindow` (as real
applications embed it; a `message(str)` signal goes to the status bar), and
runs it.  Demos are recipes: a recipe overrides `_setupUi()`, calls
`super()._setupUi()` first, then builds its widgets, connects them and adds
them to the panel `self._controls` (a layout in both `Demo` and
`QCamcorder`).  Its class docstring starts with a one-line summary and a
`Data flow::` sketch.  Wiring that must follow the base class, such as
`self.screen.source = rack.pipeline`, also goes in `_setupUi()`, because
both bases connect the camera before it runs; signal connections go in
`_connectSignals()`.  Combining extensions is application code (see
`demos/combineddemo.py`), not a framework feature.

### Web screen (`screens/web/`)

`QWebScreen` serves a source's frames to web browsers (a tablet): an aiohttp
server in a thread of its own, one WebSocket message per frame (a 4 byte
header length, a JSON header, a JPEG), the newest frame only for a slow
browser, no encoding while nobody watches.  It needs the `stream` extra
(`aiohttp`, `segno`) and imports `aiohttp` only in `start()`.  The page is
`screens/web/_page.py`.  It is a `FrameSink` like
`QVideoScreen` (see `FrameSink` above), so both run on one source.  The old
import path `QVideo.lib.QWebScreen` still works, with a `DeprecationWarning`.

`QWebScreen` (`_screen.py`) is the one `QObject`: it keeps the signals and the
public settings and delegates.  The work is in plain Python, with no Qt, that
`tests/test_web*.py` run without a server: `Access` (`_access.py`: the secret,
pairing, sessions, the rate limit; it never emits, its methods return what
changed), `Broker` (`_broker.py`: who controls the camera and what is said
between it and the pages), `Encoder` and `Newest` (`_frames.py`), `Certificate`
(`_tls.py`) and `Server` with its `Hub` (`_server.py`: the aiohttp
application, the thread, the open connections).  A plain object cannot be the
receiver of a camera's signal, so the screen has the `@Slot`s and forwards.

A browser must pair: `widgets/qwebsharedialog` is a pairing window (a
`QWebSharePanel`, which a program can also put in a tab) that
shows a QR code of `web.pairingUrl` while it is open (`openPairing()`),
and closing it changes the secret (`closePairing()`); `/join/<secret>`
sets a session cookie.  Sessions and the secret are guarded by
`Access.lock`, signals cross from the server thread to the GUI thread
queued.  Encryption has two tiers (`docs/streaming.rst`): tier 1, the
default, is plain http for a trusted network; tier 2 (`certfile`, `keyfile`
and `hostname`, or a tunnel or proxy) is for any other network and for
control from a page.
Do not log the secret.

Control from a page (`camera=`): a paired browser asks, the operator
answers (`controlRequested`, `grantControl`, `denyControl`; the prompt is in
`QWebShareDialog`), one browser holds control, and it needs https unless
`controlOverHttp`.  `screens/web/_controls.py` is the gate: it chooses the
exposed properties from `PropertySpec`, describes them for the page and
`coerce`s every value that a page sends; the page is never trusted.  The
`Broker` runs the policy.  Camera calls run in a worker thread of the broker
(`Broker._pool`), never in the loop or
the GUI thread, and a change re-emits `camera.propertiesChanged` so that the
tree and the pages follow.

Touch (`touch=`): the application gives the page marks to draw
(`setMarks`), and the page that has control says what the fingers do
(`touched`, a `Touch`; `_touch.read` is the gate).  The web screen does not
know what a mark stands for: where it may go and how fast belong to the
application (QHOT's `QTouchControl`), and `'cancel'` tells it that control has
ended.

### DVR (`dvr/`)

Self-contained recording subsystem. `dvr/formats.py` maps file extensions
to writer and reader classes (HDF5 lossless with timestamps, PyAV, OpenCV);
`QRecorder` and `QPlayer` are the headless objects that record a source and
play a file, each on a thread of its own, and `QDVRWidget` is their control
panel (`dvr.recorder` and `dvr.playback`; it holds the user dialogs and
nothing else).  `formats.openWriter` is the one place that opens a writer
(extension, overwrite rule), and `formats.openVideo`
returns a reader that is indexed and iterated like a list of frames.

### Filters (`filters/`)

Stateless or stateful image transforms (`QBlurFilter`, `QEdgeFilter`,
`QRGBFilter`, `QSampleHold`, etc.). Each subclasses `VideoFilter` and
implements `__call__(frame) -> frame`.

`CircleTransformFilter` is a thin wrapper of `dgimage.circletransform` (the
image transformations that QVideo shares with pylorenzmie, `~/python/
imagetransforms`; the `circletransform` extra installs it): it runs it in
single precision with a binning of 2 and scales the map back to the size of the
frame, so a change to the algorithm belongs in dgimage.

Filters share `QVideo.lib.imageops.grayscale` for color-to-gray conversion
(luminance, RGB ordered, one `cv2.cvtColor`); do not write
`image.mean(axis=2)`, which is about 100 times slower.  Prefer OpenCV calls
and lookup tables (`cv2.LUT`, as in `GammaFilter` and `ExposureFilter`) to
NumPy expressions on whole float images; QVideo does not import numba
(the `trackpy` extra installs it for trackpy, which finds features about
five times faster with it).

Filters are applied by `QFilterPipeline` (`lib/qfilterpipeline.py`), a
`QVideoSource` whose source is a private stage that filters the frames of
its `upstream` source, between that source and its consumers (screen, DVR,
overlays).
It takes `VideoFilter` objects or a rack widget (`rack=`), passes the
`FrameInfo` of each frame through unchanged, keeps up to `depth` waiting
frames (the default `depth=1` always processes the newest), removes and
reports a filter that raises, and never touches a widget from the worker
thread: the rack hands it plain `VideoFilter` objects.

A filter that corrects frames with a reference that the user captures (dark
frame, flat field) subclasses `ReferenceFilter` (`lib/referencefilter.py`),
which does the capturing; the subclass implements `_makeReference` and
`_correct`, and its widget subclasses `QReferenceFilter`
(`lib/qreferencefilter.py`).  There is no signal when a capture ends: a
plain filter cannot queue a call to the GUI thread, and `capture()` may
be called again at any time (it starts over), so *Capture* is never
disabled; a script reads `isCapturing`.

A `VideoFilter` is plain Python (no `QObject`): it runs without a
`QApplication`, in a script or a worker process, and pickles.  A filter's widget
names it with the class attribute `filterClass` (the widget needs no filter
in its constructor), which is how `Filter()` builds filters by name with no
widget and no `QApplication`.  Keep Qt out
of it; whatever must touch a widget belongs in its `QVideoFilter`.

An overlay's control widget subclasses `QOverlayWidget`
(`lib/qoverlaywidget.py`), which runs the worker thread; the subclass supplies
the worker, the graphics item and its controls.

`QFilterRack` is a widget that owns a `QFilterPipeline`
(`rack.pipeline`) that follows the rack, so a live source is filtered off
the GUI thread.  Calling the rack applies the filters in the caller's
thread (recorded frames).  Connect consumers to
the pipeline (`screen.source = rack.pipeline`), not to the raw source, so
they share one filtered stream.  The screen applies no filters.  A filter
overrides `process(frame)` if it is stateless, or `add`/`get` if it keeps
state; none of them owns a thread.

## Connections

Connect a signal to a method of a `QObject` only if the method has
`@QtCore.Slot` (with the types of the signal, or `object`): a plain method
or a lambda goes through a `PyQtSlotProxy`, and destroying the sender queues
a call to the proxy (the crash in `TODO.md`, "Flaky CI jobs").  A lambda that
needs a value, such as the index of a button, becomes a slot that asks
`self.sender()`.  `tests/test_slots.py` checks the sources.

## Threads

The threads of QVideo wait on Python's `threading.Condition` and
`threading.Lock`, never on `QMutex`, `QMutexLocker` or `QWaitCondition`: the
wrappers of those, taken by several threads at a rate, crashed the
interpreter (the filter pipeline, 2026-11-08).  A `QThread` is for running
Qt code; the locks around its state are Python's.

## Test conventions

- Tests use `unittest` with `unittest.mock`; each file has a module-level `app`
  singleton.
- Qt signals are tested with `record(signal)` from `tests/signals.py`,
  which returns a list of argument tuples and works under every binding
  (`QtTest.QSignalSpy` is not a sequence under PySide6).  Buttons are
  clicked with `button.click()`, which honors a disabled button; enable it
  first when the test needs the click.
- Hardware is always mocked — never rely on physical devices in tests.  The
  exception is `tests/test_hardware.py`, which is skipped unless
  `QVIDEO_TEST_HARDWARE` names a backend; run it, by itself, with a camera
  attached before a release that changes a camera (`tests/README.md`).
- `tests/test_property_contract.py` checks what a camera has in common with
  an instrument of QInstrument (`~/python/STANDARDS.md`, "Properties of
  cameras and instruments").  From the marked line on the file is the same in
  both projects: change both.
- `tests/test_imports.py` imports every public module in an interpreter of
  its own.  It is slow and fails rarely, so it runs only with
  `QVIDEO_TEST_IMPORTS=1`; run it after moving or renaming modules.
- For cameras with optional dependencies, inject mock modules into
  `sys.modules` **before** importing the module under test:
  ```python
  sys.modules.setdefault('harvesters.core', mock_harvesters_core)
  sys.modules.setdefault('genicam.genapi', mock_genapi)
  # ...
  from QVideo.cameras.Genicam.QGenicamCamera import QGenicamCamera
  ```
- **Module vs class name collision**: When a `__init__.py` re-exports a class
  with the same name as its submodule (e.g. `cameras/Genicam/__init__.py`
  re-exports `QGenicamCamera`, `cameras/Picamera/__init__.py` re-exports
  `QPicamera`), both `import QVideo.cameras.X.Y as m` and
  `patch('QVideo.cameras.X.Y.attr', ...)` resolve to the class, not the module.
  Use `sys.modules['QVideo.cameras.X.Y']` to get the actual module object, then
  `patch.object(module, 'attr', ...)`.
- Patch hardware classes with
  `patch.object(module, 'Harvester', return_value=mock_harvester)`.
- `# pragma: no cover` on all `if __name__ == '__main__':` guards.
- Docstrings use NumPy style.

## Documentation

Each page has one reader and one purpose; keep a new text where its reader
looks, and link instead of repeating.  `README.md` persuades and starts;
`docs/quickstart.rst` teaches by building one program; `compatibility.rst`
("Choosing a camera") says which backend and what was tested;
`applications.rst` and `recording.rst` are for people who build with QVideo;
`architecture.rst`, `extending.rst` and `backends.rst` for people who extend
it; `docs/api/` is reference only.  Measurements, dates and the history of a
decision do not belong in a guide: put a decision in `DECISIONS.md`.  An
example must run as it is printed: `tests/test_docs_*.py` run them.

Sphinx documentation uses the **PyData Sphinx Theme** (`pydata-sphinx-theme`)
with NYU brand colors applied via `docs/_static/nyu.css`:

- Links and accents: NYU violet `#8900e1`
- Hover and inline code: NYU purple `#57068c`
- Dark mode: tints of violet, `#c78cff` and `#deb8ff`, because the brand
  colors are too dark to read there

`docs/conf.py` key settings:
- `html_theme = 'pydata_sphinx_theme'`
- `html_static_path = ['_static']` + `html_css_files = ['nyu.css']`
- `html_theme_options`: GitHub URL, `show_toc_level: 2`, theme switcher in
  navbar
- `os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')` at the top, before
  any imports, for headless autodoc builds
- `copyright = '2026, David G. Grier'`
- Version read via `importlib.metadata.version('PackageName')`
- Docstrings: NumPy style

ReadTheDocs config (`.readthedocs.yaml`):
- `os: ubuntu-22.04`, `python: '3.12'`
- apt packages: `libgl1 libegl1 libglib2.0-0 libxkbcommon0`
- Install: `pip install -e ".[docs]"`

`[project.optional-dependencies]` docs group: `pydata-sphinx-theme`, `sphinx`,
`sphinx-autodoc-typehints`.

Add `html_sidebars = {'**': []}` to suppress the empty left sidebar on leaf
pages — the top navbar handles navigation for small sites.

## OpenCV camera configuration

Resolution and format utilities live in `cameras/OpenCV/_devices.py` alongside
`OpenCVDevices`.  The key functions are `probe_formats`, `probe_resolutions`,
and `configure`.

`QOpenCVCamera` configures resolution and frame rate once at device-open time
via `cameras/OpenCV/_devices.configure()`. Three modes:

- **Quality** (default): `QOpenCVCamera()` — probes supported resolutions,
  selects the largest that achieves ≥ 90 % of the target fps (default 30 fps).
- **Performance**: `QOpenCVCamera(fps=None)` — probes resolutions, selects the
  smallest (maximizes frame rate; slo-mo mode).
- **Explicit**: `QOpenCVCamera(width=W, height=H, fps=F)` — applies values
  directly without probing.

`QOpenCVCamera._initialize()` calls `probe_formats(self.device)` on the
already-open device to discover the actual maximum fps per resolution (by
requesting 120 fps and reading back what the V4L2 driver accepts).  The
resulting `_formats` list is stored on the camera, which registers a
`resolution` property (a `str` with `choices`) that `QCameraTree` renders as a
dropdown.

`width` and `height` are registered as writable properties.  Runtime resolution
changes are applied directly via OpenCV's V4L2 backend, which handles the
required `VIDIOC_STREAMOFF`/`VIDIOC_S_FMT`/`VIDIOC_STREAMON` cycle internally —
no device close or source stop is needed.  They are registered `hidden` when a
`resolution` property exists, so the tree shows only the `resolution` dropdown,
which updates width, height, and fps atomically.

The `-c` CLI flag opens `QOpenCVTree` in quality mode.

## Style

- Prefer single quotes over double quotes for strings, including docstrings.
- Maximum line length is 79 characters (PEP 8). This applies to all source
  files: Python, RST, and CLAUDE.md prose lines.
- Use American English spelling in all code, docstrings, comments,
  documentation, and UI strings: *color* (not colour), *normalize* (not
  normalise), *center* (not centre), *gray* (not grey), *behavior* (not
  behaviour), etc.

CI also runs `pyright` on `lib/` and `screens/` (the `Types` job; the report is empty and a
type error fails the workflow, with the version of pyright pinned in
`.github/workflows/test.yml`) and one test job with a coverage floor of 95%
(`fail_under` in `pyproject.toml`; the suite measures 97%).  Keep the floor
below the measured value: it makes a regression visible and is no target.

Run `pyright` in an environment with PyQt6 and no other Qt binding, as CI does
(`pip install -e ".[dev-pyqt6]" PyQt6==6.12.2 pyright==1.1.414` in a new
virtual environment; CI pins PyQt6 because a release can have wrong stubs, as
6.12.1 did): with PyQt5 installed beside it, pyright reads the PyQt5
stubs and reports errors that CI does not. The Qt stubs, `pyqtgraph` and OpenCV
are loosely typed, so a line that is right at run time sometimes carries a `#
pyright: ignore[rule]`; use the narrowest rule that names the problem, and
prefer a `cast` or an annotation where it says something true.

`ruff check .` (configured in `pyproject.toml`: pyflakes, bugbear, the
79-character limit, and for the package, not the tests, `SIM` without
`SIM905`, `PERF`, `PIE`, `RUF012`, `PLW2901` and `UP037`) runs in CI as the
`Lint` job; fix what it reports rather than silencing it, and keep the
per-file ignores to re-exports in `__init__.py` and the stubs and mocks of
the tests.  A class-level list or dict is a tuple or a `ClassVar`.

## Naming conventions

**`Q` means a Qt object.**  A library class that is a `QObject` (a widget,
a thread, a camera) has a leading `Q`; a class of pure Python does not
(`VideoFilter`, `FrameSink`, `CameraError`).  Applications and recipes
(`QCamcorder`, the classes of `demos/`) are named for what they are and are
exempt.  A module is named for its main class, in lowercase, with the `Q`
if the class has one (`qvideosource.py` holds `QVideoSource`;
`videofilter.py` holds `VideoFilter`), so that the file of a class is found
by lowercasing its name.  A module of helpers has a short lowercase name.
A backend package of `cameras/` is named for the product, vendor or
standard that it wraps, with its own capitalization (`Genicam`, `IDS`,
`OpenCV`, `Noise`), as `PIL` and `PyQt6` are; it is the one exception
to lowercase names, and it is a directory, not a module (the modules
inside it, `_camera.py` and `_tree.py`, are lowercase).
A filter and its widget are two classes in two modules: `VideoFilter`
(`lib/videofilter.py`) and `ReferenceFilter` (`lib/referencefilter.py`) are
plain Python, `QVideoFilter` and `QReferenceFilter` are the widgets.
The old CamelCase paths that the documentation or another project used
(`QVideo._oldnames.MOVED`) import with a `DeprecationWarning` until the
next major release; do not add to them.

Follow the PyQt camelCase convention for all instance attributes on Qt classes:
- Use `camelCase` for private attributes (e.g. `self._ignoreSync`,
  `self._isOpen`, `self._colorCapable`).
- Use `snake_case` only for pure-Python, non-Qt classes, and for the public
  parameters of filters (`sigma_s`, `block_size`, `low_sigma`): those are
  constructor keywords that keep the names of OpenCV and the literature.
  A filter is plain Python now, but keeps the `camelCase` private
  attributes that it had as a `QObject`: renaming them would touch every
  filter and its tests for no gain.
- A public attribute that is a plain compound word of long standing
  (`QVideoWriter.framenumber`) keeps its name; it is documented API, and the
  signal `frameNumber` (an event, not a count) is a different thing.
- When renaming, update both the source file and all corresponding test files.
