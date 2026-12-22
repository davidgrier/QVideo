'''The sliders avoid the native style where Qt 5 draws it wrongly.'''
import unittest
from unittest.mock import patch

from qtpy import QtCore, QtWidgets
from QVideo.dvr import QDVRWidget
from QVideo.lib import _slider
from QVideo.widgets import QSliderSpinBox

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


class TestHorizontalSlider(unittest.TestCase):

    def test_the_slider_is_horizontal(self):
        self.assertEqual(_slider.horizontalSlider().orientation(),
                         QtCore.Qt.Orientation.Horizontal)

    def test_a_broken_native_style_is_replaced(self):
        with patch.object(_slider, '_BROKEN', True):
            slider, spin, dvr = (_slider.horizontalSlider(),
                                 QSliderSpinBox(), QDVRWidget())
        for each in (slider, spin.slider, dvr.slider):
            self.assertIs(each.style(), _slider._fusion())

    def test_a_native_style_that_works_is_kept(self):
        with patch.object(_slider, '_BROKEN', False):
            slider = _slider.horizontalSlider()
        self.assertIsNot(slider.style(), _slider._fusion())


if __name__ == '__main__':  # pragma: no cover
    unittest.main()
