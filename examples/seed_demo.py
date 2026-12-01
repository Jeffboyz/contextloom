#!/usr/bin/env python3
"""Build the demo memory used in the README, demo script and screenshots.

    python examples/seed_demo.py            # writes demo.rl next to this file's repo root
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from contextloom.core import Memory

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FACTS = os.path.join(HERE, "launch_facts.json")
STORE = os.path.join(ROOT, "demo.rl")


def main():
    if os.path.exists(STORE):
        os.remove(STORE)
    with open(FACTS, encoding="utf-8") as fh:
        facts = json.load(fh)
    with Memory(STORE) as mem:
        added, skipped = mem.import_facts(facts)
        stats = mem.stats()
    print(f"Seeded {STORE}: {added} facts added, {skipped} skipped; "
          f"{stats['entities']} entities, {stats['facts']} facts total.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
