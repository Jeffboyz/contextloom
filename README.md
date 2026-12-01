# ContextLoom

**Connected memory for AI agents — teach an agent facts as a graph, then ask it for briefings, explanations, and blind spots.**

ContextLoom is a small, fully offline memory layer for AI agents, built on
[Relate by Neo4j](https://relatedb.ai), the embedded Cypher graph database.
An agent (or a person) records what it learns as typed facts —
`Maya —LEADS→ PantryPal`, `PantryPal —BLOCKED_BY→ Stripe Account Review` —
and ContextLoom stores them in a local Relate store and turns the graph
back into things that are actually useful at work:

- **`recall`** — a *context pack*: everything connected to an entity within
  two hops, rendered as Markdown that can be pasted straight into an LLM
  prompt or read as a briefing.
- **`connect`** — the shortest path between two entities, explained step by
  step ("How is the designer connected to the payment provider?").
- **`gaps`** — the memory's blind spots: barely-connected entities, and
  pairs that share two or more neighbours but have no direct fact — the
  connections the agent still needs to learn.
- **`ask`** — raw Cypher against the same store, guarded read-only.
- **`stats` / `export`** — what's in the memory, and a portable JSON dump.

No server, no account, no API key, no network. One Python package
(`relate-db`) embeds the whole database in the process.

![Context pack for PantryPal](docs/shot1-recall.png)

## Why a graph?

An agent's memory is not a bag of documents; it is a web of people,
projects, tools, decisions and blockers whose *relationships* carry the
meaning. "Checkout is blocked" is a note. "Checkout —DEPENDS_ON→ Stripe,
and the only person who can unblock Stripe is Tom" is something an agent
can act on. Relate makes those relationships queryable with Cypher in a
single local file — exactly the "Context, Connected" idea: the value is in
how the data connects.

## Setup

You need Python 3.9+ and pip. Nothing else.

```bash
git clone <this repo>
cd contextloom
python3 -m venv .venv && source .venv/bin/activate   # optional but tidy
pip install -r requirements.txt                       # installs relate-db 1.4.0
```

That is the whole install — the `relate-db` package carries the Relate
engine, so you do **not** need the Relate CLI or any server.

## Quick start (2 minutes)

```bash
# 1. Build the demo memory: an AI assistant ("Atlas") tracking a product launch
python examples/seed_demo.py
#    -> Seeded .../demo.rl: 35 facts added, 0 skipped; 21 entities, 35 facts total.

# 2. Get briefed on the project
python loom.py --db demo.rl recall "PantryPal"

# 3. Ask how two things connect
python loom.py --db demo.rl connect "Dana Kim" "Stripe"
#    Dana Kim —DESIGNS→ Checkout Revamp —DEPENDS_ON→ Stripe

# 4. Find the blind spots
python loom.py --db demo.rl gaps

# 5. Teach it a new fact, then query with Cypher
python loom.py --db demo.rl add "Tom Becker" "escalated" "Stripe Account Review" \
    --note "Escalated with the provider on Dec 1" --source "standup"
python loom.py --db demo.rl ask "MATCH (e:Entity {kind: 'Person'}) RETURN e.name AS person"
```

The full scripted tour is in [`demo/demo.sh`](demo/demo.sh), and its real
captured output is in [`demo/demo-output.md`](demo/demo-output.md).

## Commands

| Command | What it does |
|---|---|
| `add S P O [--kind-s K] [--kind-o K] [--note T] [--source T] [--confidence F]` | Teach the memory one fact (idempotent — re-adding changes nothing) |
| `import facts.json` | Bulk-load facts in one transaction |
| `recall NAME [--depth 1..3]` | Print the Markdown context pack around an entity |
| `connect A B` | Explain the shortest connection between two entities |
| `gaps` | List barely-connected entities and probably-missing links |
| `stats` | Counts by entity kind and fact type, plus the biggest hubs |
| `ask "CYPHER"` | Run a read-only Cypher query (write keywords are refused) |
| `export` | Dump every fact as JSON (same format `import` accepts) |

The store is chosen with `--db PATH` (or the `CONTEXTLOOM_DB` environment
variable) and defaults to `memory.rl`. A store is a single Relate file —
copy it, back it up, or delete it like any other file.

## Data model

Deliberately tiny, so any agent can write to it without a schema meeting:

- One node label: `(:Entity {name, kind, created})`. `kind` is free-form
  (`Person`, `Project`, `Tool`, `Decision`, `Deadline`, `Blocker`, …) and
  is fixed the first time the entity is seen.
- One relationship per fact, typed by its predicate: the predicate text is
  normalised to a Cypher-safe identifier (`"depends on"` → `DEPENDS_ON`).
  Only that validated identifier is ever interpolated into a statement;
  **all values are bound as parameters**.
- Every fact carries provenance: `note`, `source`, `confidence`, and
  `learned` (the date it entered the memory). A briefing can therefore say
  not just *what* the agent believes, but *why* and *how surely*.

Fact files for `import`/`export` are JSON lists of objects with keys
`s, p, o` and optional `sk, ok, note, source, confidence` — see
[`examples/launch_facts.json`](examples/launch_facts.json) for a complete
35-fact example (an AI assistant tracking a product launch: 21 entities —
people, projects, tools, decisions, a deadline and one blocker).

## Using it from an agent

ContextLoom is a library as much as a CLI:

```python
from contextloom.core import Memory

with Memory("memory.rl") as mem:
    mem.add_fact("Maya Chen", "leads", "PantryPal",
                 subject_kind="Person", object_kind="Project",
                 note="Product lead", source="org chart", confidence=1.0)
    pack = mem.recall_pack("PantryPal")     # Markdown, ready for a prompt
    steps = mem.connect("Dana Kim", "Stripe")
    blind = mem.gaps()
```

The same store can also be served to MCP-capable agents with Relate's own
built-in server, read-only:

```bash
relate serve --mcp stdio --database ./memory.rl --read-only
```

## Screenshots

| | |
|---|---|
| ![connect](docs/shot2-connect.png) | ![gaps](docs/shot3-gaps.png) |
| Connection explanations | Memory gaps |
| ![stats](docs/shot4-stats.png) | |

(All screenshots are renders of real CLI output against the seeded demo
store — reproduce them with `demo/demo.sh`.)

## Tests

```bash
python -m unittest discover -s tests -v
```

8 tests, all against in-memory stores: import idempotency, add/dedupe,
recall contents and depth, shortest-path connection, gap detection,
stats, and an export → import round trip.

## What Relate features this uses

- **Embedded Python client** (`relate-db`): `relate.connect()` on a
  single-file store, parameterised `execute()`, transactions with
  commit/rollback for bulk import, cursor stats for write verification.
- **Cypher** for the model and reads: `MERGE` for idempotent fact writes,
  label/property matching, `type(r)`, aggregations for stats.
- The graph algorithms on top (neighbourhood assembly for context packs,
  BFS shortest path for `connect`, common-neighbour analysis for `gaps`)
  are ContextLoom's own code, working on edges fetched from Relate.

## Tools & AI-use statement

- **Product:** Relate by Neo4j 1.4.0 via the official `relate-db` Python
  package (Apache-2.0). No other runtime dependencies; no LLM or paid
  service is used, so there are no API keys to supply — everything runs
  offline.
- **Third-party tools:** Python 3 standard library only, besides
  `relate-db`.
- **AI assistance:** this project was developed with the help of an AI
  coding assistant (architecture, code, tests and documentation), as
  permitted by the hackathon rules; all code was run and verified by the
  test suite and the demo script in this repository.

## License

MIT — see [LICENSE](LICENSE).
