QVideo
======

QVideo is a Qt framework for scientific cameras.  It shows live video,
builds the controls of a camera from what the camera can do, filters the
frames, records them without loss, and draws the results of an analysis over
them.  A program that is written for one camera runs with any other.

To see it, with a simulated camera and no hardware:

.. code-block:: bash

   pip install "QVideo[pyqt6]"
   python -m QVideo

:doc:`quickstart` builds a program like that in four steps.  In a notebook,
start with :doc:`jupyter`.

.. toctree::
   :maxdepth: 1
   :caption: Start

   quickstart
   compatibility
   jupyter

.. toctree::
   :maxdepth: 1
   :caption: Build an application

   applications
   recording
   streaming
   rpihat

.. toctree::
   :maxdepth: 1
   :caption: Extend QVideo

   architecture
   extending
   backends

.. toctree::
   :maxdepth: 2
   :caption: Reference

   api/index

.. toctree::
   :maxdepth: 1
   :caption: About QVideo

   performance
   remote
   stability

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
