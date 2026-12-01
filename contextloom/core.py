"""Core graph memory for ContextLoom.

Data model (all stored in a Relate store, queried with Cypher):

* Every thing the agent knows about is one node:  (:Entity {name, kind, created})
  ``kind`` is a free-form label such as Person, Project, Tool, Decision,
  Deadline, Blocker or Topic. It is set the first time the entity is seen.
* Every fact is one typed relationship:
      (subject)-[:PREDICATE {note, source, confidence, learned}]->(object)
  The relationship type is the predicate, normalised to a Cypher-safe
  identifier (upper-case, spaces and dashes become underscores). Values are
  always passed as parameters; only the validated type identifier is ever
  interpolated into a statement.

Everything runs locally and offline: no server, no account, no API key.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from datetime import date

import relate

_TYPE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


def normalise_predicate(predicate: str) -> str:
    """Turn 'works on' / 'depends-on' into a safe Cypher type: WORKS_ON."""
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", predicate.strip()).strip("_").upper()
    if not cleaned or not _TYPE_RE.match(cleaned):
        raise ValueError(f"predicate {predicate!r} cannot be used as a relationship type")
    return cleaned


class Memory:
    """A connected memory backed by one Relate store."""

    def __init__(self, path: str):
        self.path = path
        self.conn = relate.connect(path)

    def close(self):
        self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------------ write
    def add_fact(self, subject, predicate, obj, *, subject_kind="Entity",
                 object_kind="Entity", note="", source="", confidence=None):
        """Add one fact. Entities and the fact itself are created if missing.

        Returns True when a new relationship was created, False when the
        exact fact already existed.
        """
        rel_type = normalise_predicate(predicate)
        today = date.today().isoformat()
        self.conn.execute(
            "MERGE (e:Entity {name: $name}) "
            "ON CREATE SET e.kind = $kind, e.created = $today",
            {"name": subject, "kind": subject_kind, "today": today},
        )
        self.conn.execute(
            "MERGE (e:Entity {name: $name}) "
            "ON CREATE SET e.kind = $kind, e.created = $today",
            {"name": obj, "kind": object_kind, "today": today},
        )
        cur = self.conn.execute(
            "MATCH (a:Entity {name: $s}), (b:Entity {name: $o}) "
            f"MERGE (a)-[r:{rel_type}]->(b) "
            "ON CREATE SET r.note = $note, r.source = $source, "
            "r.confidence = $conf, r.learned = $today "
            "RETURN count(r) AS n",
            {"s": subject, "o": obj, "note": note, "source": source,
             "conf": confidence, "today": today},
        )
        cur.single()
        stats = cur.stats or {}
        return stats.get("relationships_created", 0) > 0

    def import_facts(self, facts):
        """Bulk-load fact dicts in one transaction. Returns (added, skipped)."""
        added = skipped = 0
        self.conn.autocommit = False
        try:
            for f in facts:
                created = self.add_fact(
                    f["s"], f["p"], f["o"],
                    subject_kind=f.get("sk", "Entity"),
                    object_kind=f.get("ok", "Entity"),
                    note=f.get("note", ""), source=f.get("source", ""),
                    confidence=f.get("confidence"),
                )
                added, skipped = added + created, skipped + (not created)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        finally:
            self.conn.autocommit = True
        return added, skipped

    # ------------------------------------------------------------------- read
    def entities(self):
        rows = self.conn.execute(
            "MATCH (e:Entity) RETURN e.name AS name, e.kind AS kind "
            "ORDER BY name"
        )
        return [dict(r) for r in rows]

    def edges(self):
        rows = self.conn.execute(
            "MATCH (a:Entity)-[r]->(b:Entity) "
            "RETURN a.name AS s, type(r) AS rel, b.name AS o, "
            "r.note AS note, r.source AS source, r.confidence AS conf"
        )
        return [dict(r) for r in rows]

    def entity(self, name):
        cur = self.conn.execute(
            "MATCH (e:Entity {name: $name}) RETURN e.name AS name, e.kind AS kind",
            {"name": name},
        )
        rows = [dict(r) for r in cur]
        return rows[0] if rows else None

    def _adjacency(self):
        adj = defaultdict(list)
        for e in self.edges():
            adj[e["s"]].append((e["o"], e["rel"], True, e))
            adj[e["o"]].append((e["s"], e["rel"], False, e))
        return adj

    # ---------------------------------------------------------------- recall
    def recall_pack(self, name, depth=2):
        """Build a Markdown context pack: everything connected to ``name``
        within ``depth`` hops, grouped so an LLM (or a human) can read it
        as one briefing."""
        ent = self.entity(name)
        if ent is None:
            return None
        adj = self._adjacency()
        # BFS to assign each reached entity its distance from the centre.
        dist = {name: 0}
        queue = deque([name])
        while queue:
            cur = queue.popleft()
            if dist[cur] >= depth:
                continue
            for nxt, _rel, _fwd, _e in adj[cur]:
                if nxt not in dist:
                    dist[nxt] = dist[cur] + 1
                    queue.append(nxt)
        direct, among, further = [], [], []
        seen_edges = set()
        for node, d in dist.items():
            if d == 0:
                continue
            for nxt, rel, fwd, e in adj[node]:
                if nxt not in dist or dist[nxt] > d:
                    continue
                key = (e["s"], e["rel"], e["o"])
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                ends = (dist[e["s"]], dist[e["o"]])
                if 0 in ends:
                    direct.append(e)
                elif max(ends) == 1:
                    among.append(e)
                else:
                    further.append(e)
        by_rel = lambda e: (e["rel"], e["s"], e["o"])  # noqa: E731
        lines = [
            f"# Context pack: {name}",
            "",
            f"Kind: {ent['kind']} · {len(seen_edges)} facts within {depth} hop(s) "
            f"· {len(dist) - 1} connected entities · generated by ContextLoom",
            "",
            "## Directly connected",
            "",
        ]
        lines += [self._fact_line(e, name) for e in sorted(direct, key=by_rel)] or ["(none)"]
        if among:
            lines += ["", "## Between its neighbours", ""]
            lines += [self._fact_line(e, name) for e in sorted(among, key=by_rel)]
        if depth >= 2 and further:
            lines += ["", "## One step further", ""]
            lines += [self._fact_line(e, name) for e in sorted(further, key=by_rel)]
        lines.append("")
        return "\n".join(lines)

    @staticmethod
    def _fact_line(e, centre):
        if e["o"] == centre:
            line = f"- **{e['s']}** —{e['rel']}→ **{e['o']}**"
        elif e["s"] == centre:
            line = f"- **{e['s']}** —{e['rel']}→ **{e['o']}**"
        else:
            line = f"- {e['s']} —{e['rel']}→ {e['o']}"
        extras = []
        if e.get("note"):
            extras.append(e["note"])
        if e.get("source"):
            extras.append(f"source: {e['source']}")
        if e.get("conf") is not None:
            extras.append(f"confidence: {e['conf']}")
        if extras:
            line += "  (" + "; ".join(str(x) for x in extras) + ")"
        return line

    # --------------------------------------------------------------- connect
    def connect(self, a, b):
        """Shortest connection between two entities, as a list of steps.

        Each step is (from_name, rel_type, to_name, forward, edge) where
        ``forward`` says whether the step follows the stored direction.
        Returns None when either entity is unknown or no path exists.
        """
        if self.entity(a) is None or self.entity(b) is None:
            return None
        adj = self._adjacency()
        prev = {a: None}
        queue = deque([a])
        while queue:
            cur = queue.popleft()
            if cur == b:
                break
            for nxt, rel, fwd, e in adj[cur]:
                if nxt not in prev:
                    prev[nxt] = (cur, rel, fwd, e)
                    queue.append(nxt)
        if b not in prev:
            return None
        steps = []
        node = b
        while prev[node] is not None:
            frm, rel, fwd, e = prev[node]
            steps.append((frm, rel, node, fwd, e))
            node = frm
        return list(reversed(steps))

    # ------------------------------------------------------------------ gaps
    def gaps(self):
        """Find weak spots in the memory: barely-connected entities and
        pairs that share two or more neighbours but have no direct fact —
        the connections the agent probably still needs to learn."""
        adj = self._adjacency()
        names = [e["name"] for e in self.entities()]
        weak = []
        for n in names:
            degree = len(adj.get(n, []))
            if degree <= 1:
                only = adj[n][0][0] if degree == 1 else None
                weak.append({"name": n, "degree": degree, "only_link": only})
        neighbours = {n: {x for x, _r, _f, _e in adj.get(n, [])} for n in names}
        direct = set()
        for e in self.edges():
            direct.add((e["s"], e["o"]))
            direct.add((e["o"], e["s"]))
        missing = []
        for i, x in enumerate(names):
            for y in names[i + 1:]:
                if (x, y) in direct:
                    continue
                shared = neighbours[x] & neighbours[y]
                if len(shared) >= 2:
                    missing.append({"a": x, "b": y, "shared": sorted(shared),
                                    "score": len(shared)})
        missing.sort(key=lambda m: (-m["score"], m["a"], m["b"]))
        return {"weak": weak, "missing_links": missing}

    # ----------------------------------------------------------------- stats
    def stats(self):
        total_e = self.conn.execute(
            "MATCH (e:Entity) RETURN count(e) AS n").single()["n"]
        total_f = self.conn.execute(
            "MATCH ()-[r]->() RETURN count(r) AS n").single()["n"]
        by_kind = [dict(r) for r in self.conn.execute(
            "MATCH (e:Entity) RETURN e.kind AS kind, count(e) AS n "
            "ORDER BY n DESC")]
        by_type = [dict(r) for r in self.conn.execute(
            "MATCH ()-[r]->() RETURN type(r) AS rel, count(r) AS n "
            "ORDER BY n DESC")]
        adj = self._adjacency()
        hubs = sorted(((len(v), k) for k, v in adj.items()), reverse=True)[:5]
        return {"entities": total_e, "facts": total_f, "by_kind": by_kind,
                "by_type": by_type,
                "hubs": [{"name": k, "degree": d} for d, k in hubs]}

    # ---------------------------------------------------------------- export
    def export_facts(self):
        kinds = {e["name"]: e["kind"] for e in self.entities()}
        return [{"s": e["s"], "p": e["rel"], "o": e["o"],
                 "sk": kinds.get(e["s"], "Entity"),
                 "ok": kinds.get(e["o"], "Entity"),
                 "note": e.get("note") or "", "source": e.get("source") or "",
                 "confidence": e.get("conf")} for e in self.edges()]
