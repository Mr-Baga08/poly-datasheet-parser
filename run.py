#!/usr/bin/env python3
"""Convenience wrapper. Same behaviour as `python -m tds_extractor.cli`."""
import sys
from tds_extractor.cli import main

if __name__ == "__main__":
    sys.exit(main())
