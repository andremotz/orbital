"""Thin wrapper: the code moved to orbital.targeting (WI-005).

Kept so `python targeting.py <scenario>` keeps working until the single
CLI lands (WI-006).
"""

import sys

from orbital.targeting import main

if __name__ == "__main__":
    sys.exit(main())
