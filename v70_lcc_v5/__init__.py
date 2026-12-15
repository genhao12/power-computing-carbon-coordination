# -*- coding: utf-8 -*-
"""v70 integrated electricity-computing-carbon (LCC) model package.

Public entry points
-------------------
``python -m v70_lcc.runner``          full study (benchmark + linked + ablations)
``python -m unittest discover -s v70_lcc/tests -v``  unit tests
"""
from .network14 import Network, BUS, GEN, BRANCH  # noqa: F401
from .config import default_config, load_config   # noqa: F401

__version__ = "1.0.0"
