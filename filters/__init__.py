'''Image filters, each a plain-Python filter with a widget (``Q...``).'''

from .artistic import (PencilSketchFilter, QPencilSketchFilter,
                       CartoonFilter, QCartoonFilter)
from .darkframe import DarkFrameFilter, QDarkFrameFilter
from .flatfield import FlatFieldFilter, QFlatFieldFilter
from .median import Median
from .momedian import MoMedian, QMoMedian
from .momean import MoMean, QMoMean
from .dejitter import DejitterFilter, QDejitterFilter
from .normalize import Normalize, SmoothNormalize
from .bayer import BayerFilter, QBayerFilter
from .blob import BlobFilter, QBlobFilter
from .circletransform import CircleTransformFilter, QCircleTransformFilter
from .dog import DoGFilter, QDoGFilter
from .exposure import ExposureFilter, QExposureFilter
from .foreground import ForegroundEstimator, QForegroundEstimator
from .gamma import GammaFilter, QGammaFilter
from .invert import InvertFilter, QInvertFilter
from .smoothing import SmoothingFilter, QSmoothingFilter
from .edge import EdgeFilter, QEdgeFilter
from .sobel import SobelFilter, QSobelFilter
from .laplacian import LaplacianFilter, QLaplacianFilter
from .rgb import RGBFilter, QRGBFilter
from .roi import ROIFilter, QROIFilter
from .samplehold import SampleHold, QSampleHold
from .threshold import ThresholdFilter, QThresholdFilter
from .unsharp import UnsharpFilter, QUnsharpFilter

__all__ = '''
PencilSketchFilter QPencilSketchFilter
CartoonFilter QCartoonFilter
DarkFrameFilter QDarkFrameFilter
FlatFieldFilter QFlatFieldFilter
Median MoMedian QMoMedian
MoMean QMoMean
DejitterFilter QDejitterFilter
Normalize SmoothNormalize
BayerFilter QBayerFilter
BlobFilter QBlobFilter
CircleTransformFilter QCircleTransformFilter
DoGFilter QDoGFilter
ExposureFilter QExposureFilter
ForegroundEstimator QForegroundEstimator
GammaFilter QGammaFilter
InvertFilter QInvertFilter
SmoothingFilter QSmoothingFilter
EdgeFilter QEdgeFilter
SobelFilter QSobelFilter
LaplacianFilter QLaplacianFilter
RGBFilter QRGBFilter
ROIFilter QROIFilter
SampleHold QSampleHold
ThresholdFilter QThresholdFilter
UnsharpFilter QUnsharpFilter
'''.split()
