"""Allow running bibplumb via ``python -m bibplumb``."""

from __future__ import annotations

import sys

from bibplumb.cli import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
