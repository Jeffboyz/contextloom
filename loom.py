#!/usr/bin/env python3
"""ContextLoom entry point:  python loom.py --db memory.rl recall "PantryPal" """
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from contextloom.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
