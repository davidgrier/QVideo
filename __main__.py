'''Entry point for ``python -m QVideo``.

Launches :class:`~QVideo.qcamcorder.QCamcorder`, the full camcorder
application with video screen, camera controls, and DVR.

Usage::

    python -m QVideo [-b|-c|-f|-g|-i|-m|-p|-v] [cameraID]

See :mod:`QVideo.qcamcorder` for the full list of camera flags.
'''

from QVideo.qcamcorder import main

main()
