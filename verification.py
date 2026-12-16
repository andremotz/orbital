"""Thin wrapper: the code moved to orbital.verification (WI-005).

Kept so `python verification.py <scenario>` from the README and CI keeps
working until the single CLI lands (WI-006).
"""

import sys

from orbital.verification import main

if __name__ == "__main__":
    sys.exit(main(sys.argv))
