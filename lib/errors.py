'''Exceptions raised when a camera cannot be opened.

The retired names ``QCameraError``, ``QDriverError`` and ``QDeviceError``
(these are not Qt objects) still work, with a ``DeprecationWarning``.
'''
import warnings


__all__ = ['CameraError', 'DriverError', 'DeviceError']


class CameraError(RuntimeError):
    '''Base class for failures to open a camera.

    The message is intended for end users: it says what is wrong and,
    where possible, what to do about it.
    '''


class DriverError(CameraError):
    '''The software needed to talk to a camera is missing or unusable.

    Examples are an uninstalled Python package, an unset
    ``GENICAM_GENTL64_PATH`` or a GenTL producer that cannot be loaded.
    '''


class DeviceError(CameraError):
    '''The driver works, but the requested camera could not be opened.'''


_RETIRED = {'QCameraError': 'CameraError',
            'QDriverError': 'DriverError',
            'QDeviceError': 'DeviceError'}


def __getattr__(name: str):
    new = _RETIRED.get(name)
    if new is None:
        raise AttributeError(f'module {__name__!r} has no attribute {name!r}')
    warnings.warn(f'{name} is deprecated and will be removed in the next '
                  f'major release; use {new} instead',
                  DeprecationWarning, stacklevel=2)
    return globals()[new]
