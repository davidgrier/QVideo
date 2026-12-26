# QVideo: decisions

Choices that have been made, so that nobody has to make them again, with the
reason for each and, where there is one, what would reopen it.  Open work is
in [TODO.md](TODO.md).  The history of the repository has the discussions:
`git log -p TODO.md` before 2026-12-21.

## Scope

- **One framework, two ways in** (2026-12-25).  QVideo is for building vision
  applications for research and engineering, and for learning machine vision
  by trying out ideas.  Both use the same cameras, filters and threads.  These
  principles keep them together:
  - **The simple way in is thin.**  `Camera()` and `Filter()` give access to
    what the framework does.  What a beginner needs and the framework lacks
    goes into the framework, if it belongs there.
  - **Nothing has to be unlearned.**  A function that works on live video
    works in a filter, and the filter works in an application.
  - **The simple way is not a lesser one.**  It gives the same frames, and it
    reports a failure as plainly.
  - **QVideo can be used to teach machine vision.**  What makes it good for
    research makes it good for teaching: real cameras, live results and
    filters that can be combined.
  - **Science comes first.**  No feature is added for teaching at the expense
    of scientific functionality: not its accuracy, its speed, or the clarity
    of the interface that applications are built on.
- **Imaging only.**  Instruments that are not cameras belong in QInstrument.
- **Video first.**  A still image is an addition (hotkeys and an API), so the
  camcorder window has no button for it, and none for sharing with a tablet:
  `WebDemo` shows how to add that.
- **Combining extensions is application code**, not a feature of the
  framework, because only the application knows which stream each one needs.
- **No new feature without a person who needs it now** (2026-12-23), and only
  if a few lines in an application would not do.  The package grew by 74% in
  the two months after 4.0.0, partly with features that nobody had asked for.
  Fixes go on as before.  Spatial calibration, streams between machines and
  other ideas were taken out of `TODO.md` for this reason; their designs are
  in `git show 7ba0378:TODO.md`, for the day that somebody needs one.
- **The web screen stays in the package, in `screens/`.**  It is large (about
  3000 lines), but it has a use: students on field trips follow the trapping
  instrument on their own devices, and it is a possible base for a touch
  interface to the traps.
- **Analysis is not a filter.**  A filter turns a frame into a frame.
  Results are data, which an overlay draws and emits.  So there is no trackpy
  filter and no YOLO filter.

## Cameras

- **No GenICam feature has a rule of its own** (2026-12-26).  A feature that
  the camera has but does not offer now (`NA` in the standard) is a property
  with no value and a locked row, and settings that are refused have a second
  turn.  The camera's own description says what depends on what, so a list of
  such pairs in QVideo (`GammaEnable` and `Gamma`) would repeat it, for one
  vendor.  The values behind a selector are not saved for each of its choices:
  nobody has needed that.
- **No reconnection.**  A camera that goes is reported once, and restarting
  the program is the recovery.  Reconnection would be a solution in search of
  a problem.
- **No detector of dropped frames.**  One was built and removed: no lost
  frame has been seen on the hardware that QVideo runs on.  The timestamps in
  an HDF5 file show a gap.  Reopen if a recording is found to have one.
  Frames can be lost while the controls are changed during a recording, or
  near the limit of the connection (16 bit at the full rate over USB 3);
  neither calls for a detector.
- **A camera tree needs an open camera**, and raises if it is closed.  A tree
  that tried to open its camera would try each time that one is made.
- **The limits of a control are those that the camera reports now.**  They
  change with other settings (the highest frame rate with the pixel format).
  A control has no limit of our own, so the exposure goes as far as the camera
  allows.
- **Viva is the preferred GenICam backend.**  It needs no driver and no
  environment variable.  The Harvesters backend stays, because a vendor's
  producer reaches cameras that Viva cannot, with Flir as its one finished
  example.  `QVideo[genicam]` installs Viva, and `Camera()` tries it first.
  Harvesters is an extra of its own (`harvesters`), which needs a `genicam`
  later than 1.6.0: QVideo has no code for the versions that hold the
  interpreter lock.  Reopen when PyPI has 1.6.1.
- **Genicam and Viva share no code**, though they overlap, so that either can
  be dropped.  A fix goes into Viva first.
- **No PySpin backend.**  It pins the version of Python and `numpy<2`, and
  serves FLIR cameras only.
- **No Micro-Manager backend.**  It would reach many microscope cameras, but
  Micro-Manager is a framework of its own, with its own properties, frame
  buffer and instrument control, and its device adapters must be installed as
  well.  A camera that GenICam does not reach gets a backend for its vendor's
  library, when someone needs it and can test it.
- **No backends for Basler, IDS, MATRIX VISION or Allied Vision** (removed
  2026-12-23).  Each only named a producer, and none had run on hardware.
  Viva (`-g`) is meant to open every camera that follows the standard, a camera
  with special requirements can have a backend, and a subclass of
  `QGenicamCamera` with a `producer` does the rest.  Bring one back
  (`git show 7ba0378:cameras/Basler/_camera.py`) when somebody has the camera
  and needs it.
- **`QRemoteCamera` stays, though no backend needs it now.**  It runs a camera
  whose library needs another version of Python or of a package, or holds the
  interpreter lock, and it may be a base for instruments that span several
  computers.  With `genicam` 1.6.0 a Flir camera in the program left the event
  loop of QHOT waiting a median of 23.5 ms (4.6 ms in a worker)
  ([genicam/harvesters #508](https://github.com/genicam/harvesters/issues/508));
  1.6.1b1 releases the lock.
- **No worker on Windows**, until somebody needs it there.
- **QVideo does not measure the frame rate of a camera.**  `actualFps` is
  what the camera reports.  A camera that reports a rate that it does not
  deliver is not suitable for serious work.
- **A Bayer frame stays a mosaic.**  It is the best data for quantitative
  work.  For color, choose an `RGB` or `YUV` format, or the Bayer filter.
- **`Mono10Packed` through Harvesters is not supported**, because Harvesters
  does not unpack it.  Viva does.
- **A camera that is asked for is never replaced by the simulated one**: noise
  must not pass for a measurement.  Only `Camera()`, which asks for any
  camera, ends with it.

## Frames and filters

- **Counts stay as the camera sends them**, and `FrameInfo.levels` says what
  black and white are.  A filter that is not `deep` gets an 8 bit copy.
- **White is 65472 for a frame that fills 16 bits**, where saturation is
  judged.  Cameras fill 16 bits with 10 or 12, or stop short: a Blackfly S that
  is overexposed gives 65532 in every pixel, never 65535.
- **No contrast filter for deep frames.**  `QVideoScreen.autoLevels` shows a
  dim image without changing the counts.
- **The pipeline does not slow down to the rate of the screen.**  It would
  save processor time and no more, and picking frames by their arrival made
  the display less even.  Reopen on a measurement in an application; then pass
  every Nth frame by `FrameInfo.index`.
- **A filter that fails does not stop a recording**: the frames without it are
  still data, perhaps of an experiment that cannot be repeated.  An HDF5 file
  notes the frame, and the user is told.
- **Only HDF5 stores metadata.**  A video file would need a second file beside
  it, which is lost when the video is moved.
- **HDF5 is compressed with Zstandard, level 1**, and 16-bit frames are
  shuffled first.  On holograms of 1280 x 1024, 8 bit, it wrote 780 frames a
  second and saved 17%.  LZ4 is faster and saved nothing; HTJ2K saved 34% at
  69 frames a second, and `gzip` 19% at 44, too slow for a camera
  (2026-12-21).
- **HDF5 files use the newest format of the library**, so a program with an
  older HDF5 (1.14 for a file of 2.0) may not read them.  Few people need it.
  If that changes, `libver=('v110', 'v110')` in `QHDF5Writer` is enough.
- **A recorder ignores the skipped frames in the rate of the file**: recording
  every Nth frame plays N times faster, as a time-lapse should.
- **The circle transform lives in `dgimage`**, which pylorenzmie shares.

## Interface

- **No placard on the screen when a camera is lost**: it could cover
  something important.  An application can draw one from the signal `lost`.
- **`launch()` does not quit when a camera is lost.**  Nobody has asked.
- **`Camera()` is the same in a script as in a notebook** (2026-12-25), for a
  student who tries an idea on the camera of a laptop.  The program finds out
  where it runs, and there is no option to choose.  A window has the video and
  the controls of the camera and no more: a recorder or a rack is
  `python -m QVideo`, and a program with a design of its own uses `launch()`.
- **No `Screen()` beside `Camera()` and `Filter()`**, and no operators to join
  them.  `QWebScreen` shows any source in a browser, and
  `QFilterPipeline(source, filters)` is already one line.

## Dependencies

- **OpenCV is a core dependency**: the cameras, the recorder and the filters
  use it.  A headless variant cannot be offered as an alternative in the
  metadata of a package.
- **The Qt binding is an extra**, never a requirement, so that a Raspberry Pi
  can use the packages of its system.
- **YOLO runs in OpenCV from an ONNX file**, without `torch` or
  `ultralytics`.  The cost is that there is no GPU.
- **No YOLO weights in the package.**  Ultralytics licenses them, and what is
  exported from them, under the AGPL-3.0, which could bind the programs of
  our users.

## Code

- **`Q` marks a `QObject`**, and a module is named for its main class in
  lowercase.  `CLAUDE.md` has the rule and its exceptions.
- **`QVideoWriter.framenumber` keeps its name.**  It is documented, and it is
  a count, where the signal `frameNumber` is an event.
- **Filters keep the names of OpenCV and the literature** for their
  parameters (`sigma_s`, `block_size`).
- **Many keyword arguments are better than a configuration object** for a
  camera: each stands alone.
- **Properties are our own code, and QVideo and QInstrument share a contract,
  not a package** (2026-12-22).  Describing a property takes few lines; the
  work is in the threads, the locks and the devices that do not answer, where
  a camera and an instrument differ.  pyqtgraph's `Parameter` describes a
  control and holds its own value, `LoggedQuantity` of ScopeFoundry is the
  closest but is tied to its widgets, and QCoDeS, PyMeasure and ophyd-async
  bring frameworks with them.  Look again when an application needs code that
  works with any device, or when the same bug is fixed in both projects
  repeatedly.
- **No `pyqtgraph.configfile`** (2026-12-25).  It passes each value in the
  file to `eval()`, so reading a file can run code, it writes NumPy scalars,
  `inf` and `nan` that it cannot read back, and it overwrites a file in place.
  What an application remembers goes into `QSettings` (`lib/_settings.py`).
- **`dnn.py` stays in `lib/`** until a second user suggests a better home.
