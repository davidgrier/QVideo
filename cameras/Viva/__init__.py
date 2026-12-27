'''GenICam cameras through viva-genicam, with no GenTL producer.

`viva-genicam <https://github.com/VitalyVorobyev/viva-genicam>`_ is a
GenICam stack written in Rust that speaks USB3 Vision and GigE Vision
itself.  It needs no vendor SDK and no ``.cti`` file, and it releases the
interpreter lock while it waits for a frame.  It is the preferred interface
to GenICam cameras (see "Choosing a camera" in the documentation).

Requires the ``viva-genicam`` package::

    pip install "QVideo[genicam]"

Classes
-------
QVivaCamera
    GenICam camera on USB3 Vision or GigE Vision.
QVivaTree
    Parameter tree widget for :class:`QVivaCamera` controls.
QVivaFeatureTree
    The same for every feature of the camera, arranged by category.
'''
from ._camera import QVivaCamera
from ._tree import QVivaTree
from ._features import QVivaFeatureTree
from QVideo.cameras._deprecated import deprecated_sources

# Tell Sphinx that these classes belong to the public package namespace,
# not the private _camera / _tree submodules.
QVivaCamera.__module__ = __name__
QVivaTree.__module__ = __name__
QVivaFeatureTree.__module__ = __name__

#: The retired ``Q<Name>Source`` classes, until the next major release.
__getattr__ = deprecated_sources(__name__, QVivaSource=QVivaCamera)

__all__ = 'QVivaCamera QVivaTree QVivaFeatureTree'.split()
