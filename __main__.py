'''Entry point for ``python -m QVideo``.

Launches :class:`~QVideo.qcamcorder.QCamcorder`, the full camcorder
application with video screen, camera controls, and DVR.

Usage::

    python -m QVideo [-g|-c|-p|-f] [cameraID]

``--help`` describes the flags, which select a camera.
'''

from QVideo.qcamcorder import main

main()
