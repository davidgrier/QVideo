'''What takes the frames of a source: the sink side of QVideo.'''
from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from QVideo.lib.QVideoSource import QVideoSource


__all__ = ['FrameSink']


class FrameSink:

    '''Mixin for a consumer of frames: a screen, a recorder, an overlay.

    A source emits ``newFrame(ndarray, FrameInfo)``; a sink has a
    :attr:`source` that supplies them.  Assigning the property is the one
    way to change it, so that a sink never keeps a connection to a source
    that it has dropped.  The sink supplies two hooks:

    ``_attach(source)``
        Called with the new source, after :attr:`source` has changed:
        connect ``newFrame`` (and whatever else the sink listens to).
    ``_detach(source)``
        Called with the old source, before :attr:`source` changes:
        disconnect, and stop what depends on that source.

    Both hooks are called only for a source that is not ``None``.  Put
    this class before the Qt base class::

        class QMyScreen(FrameSink, QtWidgets.QWidget):

            def _attach(self, source):
                source.newFrame.connect(self._show)

            def _detach(self, source):
                source.newFrame.disconnect(self._show)

    A :class:`~QVideo.lib.QFilterPipeline.QFilterPipeline` is a sink too,
    but it is also a source, whose ``source`` is the camera that it wraps;
    its sink is called ``upstream``.
    '''

    _source: QVideoSource | None = None

    @property
    def source(self) -> QVideoSource | None:
        '''The source that supplies the frames, or ``None``.'''
        return self._source

    @source.setter
    def source(self, source: QVideoSource | None) -> None:
        if self._source is not None:
            self._detach(self._source)
        self._source = source
        if source is not None:
            self._attach(source)

    def _attach(self, source: QVideoSource) -> None:
        '''Connect to *source*; the sink overrides this.'''
        raise NotImplementedError

    def _detach(self, source: QVideoSource) -> None:
        '''Disconnect from *source*; the sink overrides this.'''
        raise NotImplementedError
