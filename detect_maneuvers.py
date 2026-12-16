"""Thin wrapper: the code moved to orbital.detect_maneuvers (WI-005).

Kept so `python detect_maneuvers.py` keeps working until the single CLI
lands (WI-006).
"""

import sys

from orbital.detect_maneuvers import main

if __name__ == "__main__":
    sys.exit(main())
