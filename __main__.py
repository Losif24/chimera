"""Permite `python -m chimera`, además del `python chimera.py` de siempre."""
from __future__ import annotations

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
