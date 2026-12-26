# tests

Run everything with `python -m pytest` (set `QT_QPA_PLATFORM=offscreen`
on a machine without a display).  No test uses real hardware unless you ask
for it.

- `conformance.py` is the contract that every camera backend must meet.
  A backend adopts it in `test_conformance_<name>.py` by defining
  `makeCamera()`, which returns a camera on a simulated device.
- `test_q<name>camera.py` tests what is specific to one camera.
- `test_hardware.py` checks a camera that is attached: the same contract, the
  pixel formats and the panel of controls, in the program and in a process of
  its own.  Run it by itself, for the backend of the camera (`viva`, `flir`,
  `opencv`, `picamera`), before a release that changes a camera:

      QVIDEO_TEST_HARDWARE=viva python -m pytest tests/test_hardware.py

  It takes one to three minutes and puts the settings back at the end, so let
  it finish.
- `signals.py` has `record(signal)`, which collects the arguments of Qt
  signals under every binding; `fakes.py` has stand-in sources and
  `until(condition)`.

Hardware SDKs are replaced by mocks put into `sys.modules` before the
module under test is imported.  `CONTRIBUTING.md` lists the conventions.
