"""Tests for ContextLoom. Run:  python -m unittest discover -s tests -v

Every test uses a fresh in-memory Relate store, so the suite needs no
files, no server and no network.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from contextloom.core import Memory, normalise_predicate

FACTS = [
    {"s": "Maya", "p": "leads", "o": "PantryPal", "sk": "Person", "ok": "Project"},
    {"s": "Rizky", "p": "builds", "o": "PantryPal", "sk": "Person", "ok": "Project"},
    {"s": "Rizky", "p": "builds", "o": "Checkout", "sk": "Person", "ok": "Project"},
    {"s": "Checkout", "p": "part of", "o": "PantryPal", "sk": "Project", "ok": "Project"},
    {"s": "Checkout", "p": "depends on", "o": "Stripe", "sk": "Project", "ok": "Tool"},
    {"s": "Dana", "p": "designs", "o": "Checkout", "sk": "Person", "ok": "Project"},
    {"s": "Priya", "p": "received", "o": "Podcast Invite", "sk": "Person", "ok": "Note"},
    {"s": "Tom", "p": "works on", "o": "PantryPal", "sk": "Person", "ok": "Project"},
    {"s": "Tom", "p": "signs off", "o": "Beta", "sk": "Person", "ok": "Milestone"},
    {"s": "Maya", "p": "owns", "o": "Beta", "sk": "Person", "ok": "Milestone"},
]


class TestNormalise(unittest.TestCase):
    def test_predicates(self):
        self.assertEqual(normalise_predicate("works on"), "WORKS_ON")
        self.assertEqual(normalise_predicate("depends-on"), "DEPENDS_ON")
        self.assertEqual(normalise_predicate("PART_OF"), "PART_OF")
        with self.assertRaises(ValueError):
            normalise_predicate("123 !!!")


class TestMemory(unittest.TestCase):
    def setUp(self):
        self.mem = Memory(":memory:")
        self.added, self.skipped = self.mem.import_facts(FACTS)

    def tearDown(self):
        self.mem.close()

    def test_import_counts(self):
        self.assertEqual((self.added, self.skipped), (10, 0))
        again, skipped = self.mem.import_facts(FACTS)
        self.assertEqual((again, skipped), (0, 10))  # idempotent re-import

    def test_stats(self):
        s = self.mem.stats()
        self.assertEqual(s["entities"], 10)
        self.assertEqual(s["facts"], 10)
        hubs = {h["name"]: h["degree"] for h in s["hubs"]}
        self.assertEqual(hubs["PantryPal"], 4)

    def test_add_fact_dedupes(self):
        self.assertTrue(self.mem.add_fact("Maya", "uses", "Notion",
                                          subject_kind="Person", object_kind="Tool"))
        self.assertFalse(self.mem.add_fact("Maya", "uses", "Notion"))

    def test_recall_pack(self):
        pack = self.mem.recall_pack("PantryPal", depth=2)
        self.assertIn("# Context pack: PantryPal", pack)
        self.assertIn("Maya", pack)          # direct
        self.assertIn("Stripe", pack)        # two hops via Checkout
        self.assertNotIn("Podcast Invite", pack)  # outside the 2-hop neighbourhood
        self.assertIsNone(self.mem.recall_pack("Nobody"))

    def test_connect(self):
        steps = self.mem.connect("Dana", "Stripe")
        self.assertIsNotNone(steps)
        self.assertEqual(len(steps), 2)
        self.assertEqual(steps[0][0], "Dana")
        self.assertEqual(steps[-1][2], "Stripe")
        self.assertIsNone(self.mem.connect("Dana", "Nobody"))

    def test_gaps(self):
        gaps = self.mem.gaps()
        weak = {w["name"] for w in gaps["weak"]}
        self.assertIn("Podcast Invite", weak)  # degree 1
        pairs = {(m["a"], m["b"]) for m in gaps["missing_links"]}
        self.assertIn(("Maya", "Tom"), pairs)  # share PantryPal + Beta

    def test_export_roundtrip(self):
        facts = self.mem.export_facts()
        self.assertEqual(len(facts), 10)
        other = Memory(":memory:")
        try:
            added, _ = other.import_facts(facts)
            self.assertEqual(added, 10)
        finally:
            other.close()


if __name__ == "__main__":
    unittest.main()
