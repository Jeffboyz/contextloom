"""Command-line interface for ContextLoom.

    loom --db memory.rl add "Maya" "leads" "PantryPal" --kind-o Project
    loom --db memory.rl import examples/launch_facts.json
    loom --db memory.rl recall "PantryPal"
    loom --db memory.rl connect "Dana" "Stripe"
    loom --db memory.rl gaps
    loom --db memory.rl stats
    loom --db memory.rl ask "MATCH (p:Entity {kind: 'Person'}) RETURN p.name"
    loom --db memory.rl export
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

from .core import Memory

_WRITE_WORDS = re.compile(
    r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD)\b", re.IGNORECASE)


def _open(args) -> Memory:
    return Memory(args.db)


def cmd_add(args):
    with _open(args) as mem:
        created = mem.add_fact(
            args.subject, args.predicate, args.object,
            subject_kind=args.kind_s, object_kind=args.kind_o,
            note=args.note or "", source=args.source or "",
            confidence=args.confidence)
    print(("Added: " if created else "Already known: ")
          + f"{args.subject} —{args.predicate}→ {args.object}")
    return 0


def cmd_import(args):
    with open(args.file, encoding="utf-8") as fh:
        facts = json.load(fh)
    with _open(args) as mem:
        added, skipped = mem.import_facts(facts)
    print(f"Imported {len(facts)} facts: {added} new, {skipped} already known.")
    return 0


def cmd_recall(args):
    with _open(args) as mem:
        pack = mem.recall_pack(args.name, depth=args.depth)
    if pack is None:
        print(f"No entity named {args.name!r} in this memory.", file=sys.stderr)
        return 1
    print(pack)
    return 0


def cmd_connect(args):
    with _open(args) as mem:
        steps = mem.connect(args.a, args.b)
    if steps is None:
        print(f"No connection found between {args.a!r} and {args.b!r} "
              "(unknown entity or disconnected graph).", file=sys.stderr)
        return 1
    print(f"How {args.a} connects to {args.b} ({len(steps)} step(s)):\n")
    for frm, rel, to, fwd, e in steps:
        arrow = f"—{rel}→" if fwd else f"←{rel}—"
        print(f"  {frm} {arrow} {to}")
        if e.get("note"):
            print(f"      ({e['note']})")
    return 0


def cmd_gaps(args):
    with _open(args) as mem:
        gaps = mem.gaps()
    print("# Memory gaps\n")
    print("## Barely connected (degree ≤ 1) — ask about these\n")
    if gaps["weak"]:
        for w in gaps["weak"]:
            link = f" — only linked to {w['only_link']}" if w["only_link"] else " — no links at all"
            print(f"- **{w['name']}**{link}")
    else:
        print("(none)")
    print("\n## Probably missing links (shared neighbours, no direct fact)\n")
    if gaps["missing_links"]:
        for m in gaps["missing_links"][:10]:
            print(f"- **{m['a']}** ↔ **{m['b']}** — both connect to "
                  + ", ".join(m["shared"]))
        extra = len(gaps["missing_links"]) - 10
        if extra > 0:
            print(f"- …and {extra} more pair(s) with shared neighbours")
    else:
        print("(none)")
    return 0


def cmd_stats(args):
    with _open(args) as mem:
        s = mem.stats()
    print(f"Entities: {s['entities']} · Facts: {s['facts']}\n")
    print("By kind:")
    for r in s["by_kind"]:
        print(f"  {r['kind']:<12} {r['n']}")
    print("By fact type:")
    for r in s["by_type"]:
        print(f"  {r['rel']:<16} {r['n']}")
    print("Most connected:")
    for h in s["hubs"]:
        print(f"  {h['name']:<24} {h['degree']} links")
    return 0


def cmd_ask(args):
    if _WRITE_WORDS.search(args.cypher):
        print("ask is read-only: write statements (CREATE, MERGE, SET, "
              "DELETE, ...) are refused. Use `add`/`import` to teach the "
              "memory something new.", file=sys.stderr)
        return 2
    with _open(args) as mem:
        rows = [dict(r) for r in mem.conn.execute(args.cypher)]
    for row in rows:
        print(" · ".join(f"{k}={v}" for k, v in row.items()))
    print(f"({len(rows)} row(s))")
    return 0


def cmd_export(args):
    with _open(args) as mem:
        facts = mem.export_facts()
    print(json.dumps(facts, indent=2, ensure_ascii=False))
    return 0


def build_parser():
    p = argparse.ArgumentParser(
        prog="loom",
        description="ContextLoom — connected memory for AI agents (Relate).")
    p.add_argument("--db", default=os.environ.get("CONTEXTLOOM_DB", "memory.rl"),
                   help="Relate store path (default: %(default)s)")
    sub = p.add_subparsers(dest="command", required=True)

    a = sub.add_parser("add", help="teach the memory one fact")
    a.add_argument("subject")
    a.add_argument("predicate")
    a.add_argument("object")
    a.add_argument("--kind-s", default="Entity", help="kind of the subject")
    a.add_argument("--kind-o", default="Entity", help="kind of the object")
    a.add_argument("--note", default="")
    a.add_argument("--source", default="")
    a.add_argument("--confidence", type=float, default=None)
    a.set_defaults(fn=cmd_add)

    i = sub.add_parser("import", help="bulk-load a JSON fact file")
    i.add_argument("file")
    i.set_defaults(fn=cmd_import)

    r = sub.add_parser("recall", help="print a context pack for an entity")
    r.add_argument("name")
    r.add_argument("--depth", type=int, default=2, choices=(1, 2, 3))
    r.set_defaults(fn=cmd_recall)

    c = sub.add_parser("connect", help="explain how two entities connect")
    c.add_argument("a")
    c.add_argument("b")
    c.set_defaults(fn=cmd_connect)

    g = sub.add_parser("gaps", help="find weak spots in the memory")
    g.set_defaults(fn=cmd_gaps)

    s = sub.add_parser("stats", help="counts, kinds and hubs")
    s.set_defaults(fn=cmd_stats)

    q = sub.add_parser("ask", help="run a read-only Cypher query")
    q.add_argument("cypher")
    q.set_defaults(fn=cmd_ask)

    e = sub.add_parser("export", help="dump all facts as JSON")
    e.set_defaults(fn=cmd_export)
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
