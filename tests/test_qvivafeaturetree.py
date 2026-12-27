'''Unit tests for the tree of every feature of a GenICam camera.'''
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from qtpy import QtCore, QtWidgets

from QVideo.cameras.chooser import camera_parser, make_tree
from QVideo.lib import QRemoteCamera
from QVideo.tests.signals import record

try:
    from QVideo.cameras.Viva import QVivaFeatureTree, QVivaTree
    from QVideo.tests.test_qvivacamera import FakeCamera, Switched, vg
except ImportError:  # pragma: no cover
    vg = None

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def dispose(tree):
    '''Delete *tree*, as an application does.  PyQt5 crashes when the garbage
    collector finds one with its rows, some time later.'''
    tree.stop()
    tree.deleteLater()
    QtCore.QCoreApplication.sendPostedEvents(
        None, QtCore.QEvent.Type.DeferredDelete)


class Described:

    '''A device whose features have levels and descriptions, and whose
    categories have a loop, a repeated feature and one that is invisible.'''

    levels = {'Height': 'Expert', 'PixelFormat': 'Guru',
              'DeviceVendorName': 'Invisible'}

    def __init__(self, device):
        self._device = device

    def __getattr__(self, name):
        return getattr(self._device, name)

    def all_node_info(self):
        return [SimpleNamespace(
            name=info.name, kind=info.kind,
            visibility=self.levels.get(info.name, 'Beginner'),
            display_name={'ImageFormatControl': 'Image Format Control'}.get(
                info.name),
            description=None,
            tooltip=('The width\n   of the image.' if info.name == 'Width'
                     else None))
            for info in self._device.all_node_info()]

    def categories(self):
        found = dict(self._device.categories())
        found['DeviceControl'] = [*found['DeviceControl'], 'Width', 'Root']
        found['Root'] = ['ImageFormatControl', *found['Root']]
        found['Empty'] = ['TimestampLatch']
        found['Root'].append('Empty')
        return found


class DescribedCamera(FakeCamera if vg else object):

    def _connect(self):
        return Described(super()._connect())


@unittest.skipIf(vg is None, 'viva-genicam is not installed')
class FeatureTreeTest(unittest.TestCase):

    cameraClass = DescribedCamera

    def setUp(self):
        self.camera = self.cameraClass()
        self.addCleanup(self.camera.close)

    def tree(self, **kwargs):
        tree = QVivaFeatureTree(camera=self.camera, **kwargs)
        self.addCleanup(dispose, tree)
        return tree

    def open(self, tree, *path):
        '''Open a category as the user does, and wait for its values.'''
        param = tree._tree
        for name in path:
            param = param.child(name)
        next(iter(param.items)).setExpanded(True)
        self.assertTrue(tree.flush())
        return param

    @staticmethod
    def rows(parent):
        return [child.name() for child in parent.children()
                if child.opts['visible']]


class TestNodeTree(FeatureTreeTest):

    def children(self, node, *path):
        for name in path:
            node = next(c for c in node['children'] if c['name'] == name)
        return [child['name'] for child in node['children']]

    def test_the_categories_nest_as_in_the_camera(self):
        node = self.camera.nodeTree()
        self.assertEqual(node['name'], 'Root')
        self.assertIn('AcquisitionFrameRate',
                      self.children(node, 'AcquisitionControl'))
        self.assertIn('EventExposureEndFrameID',
                      self.children(node, 'EventControl',
                                    'EventExposureEndData'))

    def test_a_feature_is_in_its_first_category_only(self):
        node = self.camera.nodeTree()
        self.assertIn('Width', self.children(node, 'ImageFormatControl'))
        self.assertNotIn('Width', self.children(node, 'DeviceControl'))

    def test_commands_and_invisible_features_are_left_out(self):
        names = self.children(self.camera.nodeTree(), 'DeviceControl')
        self.assertIn('DeviceModelName', names)
        self.assertNotIn('TimestampLatch', names)
        self.assertNotIn('DeviceVendorName', names)

    def test_a_node_has_what_the_camera_says_about_it(self):
        node = self.camera.nodeTree()['children'][0]
        self.assertEqual(node['title'], 'Image Format Control')
        width, height, _ = node['children']
        self.assertEqual(width, dict(name='Width', title='Width',
                                     tip='The width of the image.',
                                     visibility=0))
        self.assertEqual(height['visibility'], 1)


class TestShown(FeatureTreeTest):

    def test_the_categories_are_closed_and_nothing_is_read(self):
        with patch.object(self.camera, 'watch') as watch:
            tree = self.tree()
        self.assertEqual(tree._followed(), [])
        self.assertTrue(all(list(call.args[0]) == []
                            for call in watch.call_args_list))

    def test_every_feature_in_a_category_has_a_control(self):
        tree = self.tree(visibility='Guru')
        self.assertIn('DeviceModelName', tree._parameters)
        self.assertNotIn('TimestampLatch', tree._parameters)
        self.assertNotIn('Empty', self.rows(tree._tree))

    def test_the_level_selects_the_features(self):
        tree = self.tree()
        group = tree._tree.child('ImageFormatControl')
        for level, names in (('Beginner', ['Width']),
                             ('Expert', ['Width', 'Height']),
                             ('Guru', ['Width', 'Height', 'PixelFormat'])):
            with self.subTest(level=level):
                tree.visibility = level
                self.assertEqual(tree.visibility, level)
                self.assertEqual(self.rows(group), names)

    def test_a_level_that_does_not_exist(self):
        with self.assertRaises(ValueError):
            self.tree(visibility='Novice')
        with self.assertRaises(ValueError):
            self.tree().visibility = 'Novice'

    def test_the_descriptions_are_tool_tips(self):
        width = self.tree()._parameters['Width']
        item = next(iter(width.items))
        self.assertEqual(item.toolTip(0), 'The width of the image.')
        self.assertEqual(item.widget.toolTip(), 'The width of the image.')

    def test_a_range_of_billions_has_no_slider(self):
        self.assertEqual(QVivaFeatureTree._plain(
            {'type': 'sliderspin', 'int': True, 'limits': (0, 2**40)}
        )['type'], 'int')
        self.assertEqual(self.tree()._parameters['Width'].opts['type'],
                         'sliderspin')


class TestSearch(FeatureTreeTest):

    def test_a_search_opens_the_categories_and_ends(self):
        tree = self.tree()
        device = self.open(tree, 'DeviceControl')
        tree.search = 'frame rate'
        self.assertTrue(tree.flush())
        self.assertEqual(tree._followed(), ['AcquisitionFrameRate'])
        self.assertFalse(device.opts['visible'])
        tree.search = ''
        self.assertTrue(device.opts['visible'])
        self.assertTrue(device.opts['expanded'])
        self.assertFalse(
            tree._tree.child('AcquisitionControl').opts['expanded'])

    def test_a_search_covers_every_level(self):
        tree = self.tree()
        tree.search = 'PIXEL'
        self.assertEqual(tree._followed(), ['PixelFormat'])

    def test_a_search_follows_the_typing(self):
        tree = self.tree()
        edit = next(iter(tree._search.items)).widget
        edit.setText('heig')
        self.assertEqual(tree.search, 'heig')
        self.assertEqual(tree._followed(), ['Height'])

    def test_the_rows_at_the_top_are_not_sent_to_the_camera(self):
        tree = self.tree()
        with patch.object(self.camera, 'set') as set_:
            tree.visibility = 'Guru'
            tree.search = 'width'
            self.assertTrue(tree.flush())
        set_.assert_not_called()


class TestCamera(FeatureTreeTest):

    def test_only_the_open_categories_are_read(self):
        tree = self.tree()
        self.open(tree, 'ImageFormatControl')
        self.assertEqual(set(self.camera._watched), {'Width'})
        state = self.camera.state
        with patch.object(self.camera, 'state', side_effect=state) as read:
            tree._parameters['Width'].setValue(320)
            self.assertTrue(tree.flush())
        self.assertEqual(self.camera.width, 320)
        read.assert_called_once_with(['Width'])

    def test_a_category_that_opens_is_read(self):
        tree = self.tree()
        self.camera.set('Width', 320)
        self.assertEqual(tree.get('Width'), 640)
        self.open(tree, 'ImageFormatControl')
        self.assertEqual(tree.get('Width'), 320)

    def test_a_category_in_a_category(self):
        tree = self.tree()
        self.open(tree, 'EventControl')
        self.assertNotIn('EventExposureEnd', tree._followed())
        self.open(tree, 'EventControl', 'EventExposureEndData')
        self.assertIn('EventExposureEnd', tree._followed())

    def test_a_tree_that_is_not_threaded(self):
        tree = self.tree(threaded=False)
        self.camera.set('Width', 320)
        self.open(tree, 'ImageFormatControl')
        self.assertEqual(tree.get('Width'), 320)
        self.assertEqual(self.camera._watched, {'Width'})

    def test_showing_a_value_writes_nothing(self):
        tree = self.tree(visibility='Guru')
        written = record(self.camera.propertySet)
        for group in tree._groups():
            group.setOpts(expanded=True)
        self.assertTrue(tree.flush())
        self.assertEqual(set(tree._followed()), set(tree._parameters))
        self.assertEqual(written, [])


class SwitchedGroups(FakeCamera if vg else object):

    def _connect(self):
        class Device(Switched):
            def categories(self):
                found = super().categories()
                return found | {'Root': [*found['Root'], 'AnalogControl']}
        return Device(super()._connect())


class TestAccess(FeatureTreeTest):

    cameraClass = SwitchedGroups

    def test_a_feature_that_another_one_makes_available(self):
        tree = self.tree()
        gamma = tree._parameters['Gamma']
        self.open(tree, 'AnalogControl')
        self.assertFalse(gamma.opts['enabled'])
        tree._parameters['GammaEnable'].setValue(True)
        self.assertTrue(tree.flush())
        self.assertTrue(gamma.opts['enabled'])
        self.assertEqual(gamma.value(), 0.8)


@unittest.skipIf(vg is None, 'viva-genicam is not installed')
class TestChoices(unittest.TestCase):

    '''The choices of an enumeration follow the camera.'''

    def test_the_choices_that_another_setting_changes(self):
        with FakeCamera() as camera:
            tree = QVivaTree(camera=camera)
            self.addCleanup(dispose, tree)
            param = tree._parameters['PixelFormat']
            spec = camera.properties['PixelFormat']
            spec.choices = ['Mono16', 'Mono8']
            tree._showChanges({'PixelFormat': 'Mono16'})
            self.assertEqual(param.opts['limits'], ['Mono16', 'Mono8'])
            self.assertEqual(param.value(), 'Mono16')
            tree._showChanges({'PixelFormat': 'Odd'})   # not among them
            self.assertEqual(param.value(), 'Odd')

    def test_the_camera_looks_at_them_again(self):
        with FakeCamera() as camera:
            spec = camera.properties['PixelFormat']
            choices, spec.choices = spec.choices, ['Old']
            camera.updateAccess(['PixelFormat'])
            self.assertEqual(spec.choices, choices)


@unittest.skipIf(vg is None, 'viva-genicam is not installed')
class TestRemote(unittest.TestCase):

    def test_a_camera_in_a_process_of_its_own(self):
        camera = QRemoteCamera(f'{__name__}:DescribedCamera')
        self.addCleanup(camera.close)
        tree = QVivaFeatureTree(camera=camera)
        self.addCleanup(dispose, tree)
        tree.search = 'width'
        self.assertTrue(tree.flush())
        tree._parameters['Width'].setValue(320)
        self.assertTrue(tree.flush())
        self.assertEqual(camera.get('Width'), 320)


@unittest.skipIf(vg is None, 'viva-genicam is not installed')
class TestOption(unittest.TestCase):

    def test_the_option_of_the_command_line(self):
        self.assertFalse(camera_parser().parse_args([]).features)
        self.assertTrue(camera_parser().parse_args(['--features']).features)

    def test_it_makes_the_tree_of_every_feature(self):
        with FakeCamera() as camera:
            tree = make_tree('viva', camera, features=True)
            self.addCleanup(dispose, tree)
            self.assertIsInstance(tree, QVivaFeatureTree)

    def test_a_backend_that_has_none_says_so(self):
        from QVideo.cameras.Noise import QNoiseCamera, QNoiseTree
        with QNoiseCamera() as camera:
            with self.assertLogs('QVideo', 'WARNING'):
                tree = make_tree('noise', camera, features=True)
            self.addCleanup(dispose, tree)
            self.assertIsInstance(tree, QNoiseTree)


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
