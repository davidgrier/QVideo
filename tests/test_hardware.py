'''Checks on a camera that is attached, skipped unless they are asked for::

    QVIDEO_TEST_HARDWARE=viva python -m pytest tests/test_hardware.py

The value is a key of ``QVideo.cameras.chooser.BACKENDS`` (``viva``, ``flir``,
``opencv``, ``picamera``, or ``noise`` to try the checks with no camera), and
``QVIDEO_TEST_CAMERA`` is the index of the camera (default 0).  Run this file
by itself: other tests replace the libraries of the vendors with mocks.

The camera is opened in the program and in a process of its own.  It must
keep the contract of :mod:`QVideo.tests.conformance`, and the panel of
controls must follow it.  The checks change settings, never execute a command
of the camera, write only what the panel shows or sets, and put the settings
back at the end, also after a failure, but not if the run is killed.  Whether
the picture looks right is for a person to say.
'''
import logging
import math
import os
import sys
import time
import unittest

from QVideo.cameras.chooser import BACKENDS, camera_class, make_tree
from QVideo.lib import QRemoteCamera
from QVideo.tests.conformance import CameraConformance, readFrames
from QVideo.tests.fakes import until

KEY = os.environ.get('QVIDEO_TEST_HARDWARE', '')
CAMERA = int(os.environ.get('QVIDEO_TEST_CAMERA', '0'))

if KEY and KEY not in BACKENDS:
    raise ValueError(f'QVIDEO_TEST_HARDWARE={KEY} is not one of '
                     + ', '.join(BACKENDS))

#: The settings that the checks may write, as they were before the first one.
saved: dict[str, object] = {}


def differences(camera) -> dict[str, object]:
    '''Return the saved settings that *camera* does not have now.'''
    now = camera.state(saved)
    return {name: value for name, value in saved.items()
            if not (math.isclose(now.get(name, math.nan), value, rel_tol=0.01)
                    if isinstance(value, float) else now.get(name) == value)}


def restore(camera) -> None:
    '''Give *camera*, if it is open, the settings that it had.'''
    if camera.isOpen():
        camera.settings = differences(camera)


def setUpModule() -> None:
    if not KEY:
        raise unittest.SkipTest('set QVIDEO_TEST_HARDWARE to a backend')
    with camera_class(KEY)(cameraID=CAMERA) as camera:
        if not any(camera.saferead()[0] for _ in range(20)):
            pixels = camera.state(['PixelFormat'])
            raise RuntimeError(f'no images from the camera as it is: {pixels}')
        settings = camera.settings
        tree = make_tree(KEY, camera)
        names = {name for name, control in tree._parameters.items()
                 if control.opts.get('visible', True)}
        # What the panel sets, and what a pixel format turns on (Blackfly S).
        names |= {'IspEnable', *getattr(tree, '_DEFAULT_SETTINGS', ())}
        saved.update((name, value) for name, value in settings.items()
                     if name in names)
        tree.stop()


def tearDownModule() -> None:
    if not saved:
        return
    with camera_class(KEY)(cameraID=CAMERA) as camera:
        restore(camera)
        left = differences(camera)
    if left:
        raise AssertionError(f'these settings were not restored: {left}')


class HardwareChecks(CameraConformance):

    '''The contract, and what a simulated camera does not show.'''

    #: Seconds that the panel may take to open, and to follow the camera.
    OPENING = 5.
    FOLLOWING = 3.

    def setUp(self):
        super().setUp()
        self.addCleanup(restore, self.camera)
        readFrames(self.camera, 1, tries=20)    # it takes a while to start

    def writable(self):
        return [name for name in super().writable() if name in saved]

    def assertUnchanged(self, name, before):
        '''A camera measures some of its read-only properties, such as its
        temperature, so they change by themselves.'''

    def assertDelivers(self, n=3):
        '''Check that the camera sends images of the shape that it reports.'''
        for frame in readFrames(self.camera, n, tries=20):
            shape = self.camera.shape
            self.assertEqual(frame.shape[:2], (shape.height(), shape.width()))

    def formats(self):
        '''Return the names of the pixel formats, or skip.'''
        spec = self.camera.properties.get('PixelFormat')
        if spec is None or not spec.choices:
            self.skipTest('the camera has no choice of pixel formats')
        return spec.choices

    def accepts(self, name) -> bool:
        '''Set the pixel format; return whether the camera took it.'''
        try:
            self.camera.set('PixelFormat', name)
        except Exception as ex:         # a backend may raise, or log
            logging.getLogger(__name__).info(f'{name} refused: {ex}')
        return self.camera.get('PixelFormat') == name

    def openTree(self):
        '''Return the panel of the camera, streaming, and its controls.'''
        begun = time.monotonic()
        tree = make_tree(KEY, self.camera)
        self.addCleanup(tree.stop)
        self.addCleanup(restore, self.camera)   # before the tree closes it
        self.assertLess(time.monotonic() - begun, self.OPENING)
        tree.start()
        return tree, tree._parameters

    def test_every_feature_has_the_value_of_the_camera(self):
        if not BACKENDS[KEY].features_cls:
            self.skipTest('the backend has no tree of every feature')
        begun = time.monotonic()
        tree = make_tree(KEY, self.camera, features=True)
        self.addCleanup(tree.stop)
        self.addCleanup(restore, self.camera)
        self.assertLess(time.monotonic() - begun, self.OPENING)
        tree.visibility = 'Guru'
        for group in tree._groups():
            group.setOpts(expanded=True)
        self.assertTrue(tree.flush())
        names = tree._followed()
        self.assertEqual(set(names), set(tree._parameters))
        steady = self.camera.state(names)       # not a clock, a temperature
        time.sleep(1.)
        steady = {name: value
                  for name, value in self.camera.state(names).items()
                  if steady.get(name) == value}
        for name, value in steady.items():
            with self.subTest(name=name):
                shown = tree.get(name)
                if isinstance(value, float):
                    self.assertTrue(math.isclose(shown, value, rel_tol=0.01,
                                                 abs_tol=1e-9), shown)
                else:
                    self.assertEqual(shown, value)

    def follows(self, control, enabled) -> bool:
        '''Wait until *control* is *enabled*, or is not.'''
        return until(lambda: control.opts.get('enabled', True) == enabled,
                     int(1000 * self.FOLLOWING))

    def test_frames_arrive_after_a_refused_setting(self):
        for name in self.formats():
            if not self.accepts(name):
                self.assertDelivers()
                return
        self.skipTest('the camera accepts every pixel format')

    def test_a_control_of_the_panel_sets_the_camera(self):
        tree, controls = self.openTree()
        for name in ('ExposureTime', 'exposure', 'Gain', 'brightness',
                     'whitelevel'):
            control = controls.get(name)
            if (control is None or not control.value()
                    or not control.opts.get('enabled', True)):
                continue
            before = self.camera.get(name)
            control.setValue(type(before)(0.8 * control.value()))
            self.assertTrue(tree.flush())
            after = self.camera.get(name)
            self.assertAlmostEqual(after / before, 0.8, delta=0.05)
            return
        self.skipTest('the panel has no number to try')

    def test_the_exposure_is_locked_while_it_is_automatic(self):
        _, controls = self.openTree()
        if not {'ExposureAuto', 'ExposureTime'} <= controls.keys():
            self.skipTest('the camera has no automatic exposure')
        for mode, enabled in (('Continuous', False), ('Off', True)):
            with self.subTest(mode):
                controls['ExposureAuto'].setValue(mode)
                self.assertTrue(self.follows(controls['ExposureTime'],
                                             enabled))

    def test_the_gamma_is_locked_while_it_is_not_available(self):
        tree, controls = self.openTree()
        if not {'GammaEnable', 'Gamma'} <= controls.keys():
            self.skipTest('the camera has no gamma to turn on')
        for on in (True, False, True, False):
            with self.subTest(on=on):
                controls['GammaEnable'].setValue(on)
                self.assertTrue(tree.flush())
                self.assertEqual(self.camera.get('GammaEnable'), on)
                available = self.camera.get('Gamma') is not None
                self.assertTrue(self.follows(controls['Gamma'], available))


class TestInTheProgram(HardwareChecks, unittest.TestCase):

    def makeCamera(self):
        return camera_class(KEY)(cameraID=CAMERA)

    def test_every_pixel_format_gives_images_or_is_named(self):
        # here only: a camera in another process logs there
        for name in self.formats():
            with self.subTest(name):
                if not self.accepts(name):
                    continue
                with self.assertLogs('QVideo', 'WARNING') as logs:
                    logging.getLogger('QVideo').warning('nothing yet')
                    ok, frame = self.camera.read()
                if ok:
                    shape = self.camera.shape
                    self.assertEqual(frame.shape[:2],
                                     (shape.height(), shape.width()))
                else:
                    self.assertIn(name, ' '.join(logs.output))


@unittest.skipIf(sys.platform == 'win32', 'not available on Windows yet')
class TestInAProcessOfItsOwn(HardwareChecks, unittest.TestCase):

    def makeCamera(self):
        return QRemoteCamera(KEY, cameraID=CAMERA)


# The base classes are not tests by themselves.
del CameraConformance


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
