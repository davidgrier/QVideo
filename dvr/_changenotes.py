'''Notes in a recording of the camera settings that change meanwhile.'''
import logging
from qtpy import QtCore
from QVideo.lib import QCamera, QVideoWriter


__all__ = ['QChangeNotes']


logger = logging.getLogger(__name__)

#: How long a setting must rest before its change is noted [ms].
_REST = 500


class QChangeNotes(QtCore.QObject):

    '''Notes in the file of *writer* each setting of *camera* that changes.

    A setting that is changed many times in a row (a slider that is dragged)
    gives one note, for the frame at which it began.  The note has the value
    that the camera has at the end, so a change that the camera refused, or
    that was taken back, gives none.

    The object lives in the thread of the writer.  Its slots are therefore
    called in order with the frames, and a camera that is slow to answer
    does not hold up the interface.

    Parameters
    ----------
    writer : QVideoWriter
        The writer that takes the notes.
    camera : QCamera
        The camera that is recorded.
    settings : dict
        The settings when the recording started, by name.
    '''

    def __init__(self, writer: QVideoWriter, camera: QCamera,
                 settings: dict) -> None:
        super().__init__()
        self._writer = writer
        self._camera = camera
        self._settings = dict(settings)
        self._pending: dict[str, int] = {}      # first frame, by name
        self._timer = QtCore.QTimer(self)       # moves with this object
        self._timer.setSingleShot(True)
        self._timer.setInterval(_REST)
        self._timer.timeout.connect(self.flush)

    @QtCore.Slot(str)
    def changed(self, name: str) -> None:
        '''Remember that the setting *name* was written.'''
        self._pending.setdefault(name, self._writer.recorded)
        self._timer.start()

    @QtCore.Slot()
    def flush(self) -> None:
        '''Note the changes that have not been noted.'''
        self._timer.stop()
        pending, self._pending = self._pending, {}
        try:
            values = self._camera.snapshot(pending)
            for name, value in values.items():
                old = self._settings.get(name)
                if value != old:
                    self._settings[name] = value
                    self._writer.note(f'{name} changed from {old} to {value}',
                                      pending[name], logging.INFO)
        except Exception:       # the recording must go on
            logger.exception('Could not note a change of the settings')
