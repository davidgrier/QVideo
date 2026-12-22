'''What a recording says about itself: the camera, the filters, QVideo.'''
from collections.abc import Iterable
from datetime import datetime
import logging
import QVideo
from QVideo.lib import QCamera, QFilterPipeline, QVideoSource
from QVideo.lib.framesink import FrameSink
from QVideo.lib.videofilter import VideoFilter


logger = logging.getLogger(__name__)


def trace(source: object) -> tuple[list[QFilterPipeline], QCamera | None]:
    '''Follow *source* back to its camera.

    Returns the pipelines on the way, in the order that a frame passes them,
    and the camera, or ``None`` if the frames come from something else.
    '''
    pipelines: list[QFilterPipeline] = []
    while isinstance(source, (QVideoSource, FrameSink)):
        if isinstance(source, QFilterPipeline):
            pipelines.insert(0, source)
            source = source.upstream
        else:                       # a source of a camera, or a screen
            source = source.source
    return pipelines, source if isinstance(source, QCamera) else None


def describe(camera: QCamera | None, filters: Iterable = ()) -> dict:
    '''Return the metadata of a recording that starts now.

    Parameters
    ----------
    camera : QCamera or None
        The camera whose settings are read, waiting for at most one frame.
    filters : iterable
        The filters that are applied, in order.
    '''
    metadata = {
        'QVideo': QVideo.__version__,
        'started': datetime.now().astimezone().isoformat(),
        'filters': [_filter(video_filter) for video_filter in filters]}
    if camera is not None:
        metadata['camera'] = {'name': camera.name,
                              'model': camera.modelName,
                              'settings': _settings(camera)}
    return metadata


def _filter(video_filter: object) -> dict:
    '''Describe a filter, which may be any callable.'''
    if isinstance(video_filter, VideoFilter):
        return {'name': type(video_filter).__name__,
                'settings': video_filter.settings}
    name = getattr(video_filter, '__name__', type(video_filter).__name__)
    return {'name': name, 'settings': {}}


def _settings(camera: QCamera) -> dict:
    '''Return the settings that can be read.

    A camera that cannot answer must not prevent the recording.
    '''
    try:
        return {name: value for name, value in camera.settings.items()
                if value is not None}
    except Exception:
        logger.exception('Recording without the settings of the camera')
        return {}
