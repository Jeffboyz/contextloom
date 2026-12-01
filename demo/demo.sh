#!/usr/bin/env bash
# ContextLoom demo — the 90-second tour used for the demo recording.
# Prereqs:  pip install relate-db   (see README "Setup")
# Run:      bash demo/demo.sh
set -e
cd "$(dirname "$0")/.."
PY="${PYTHON:-python3}"

echo "== 0. Build the demo memory (an AI assistant tracking a product launch) =="
$PY examples/seed_demo.py
echo
echo "== 1. What does the memory hold? =="
$PY loom.py --db demo.rl stats
echo
echo "== 2. Brief me on the project: a context pack for PantryPal =="
$PY loom.py --db demo.rl recall "PantryPal"
echo
echo "== 3. Why is the designer blocked by a payment provider? =="
$PY loom.py --db demo.rl connect "Dana Kim" "Stripe"
echo
echo "== 4. How does the product lead connect to the database choice? =="
$PY loom.py --db demo.rl connect "Maya Chen" "Relate"
echo
echo "== 5. What does the agent still not know? =="
$PY loom.py --db demo.rl gaps
echo
echo "== 6. Teach it something new, then ask raw Cypher (read-only) =="
$PY loom.py --db demo.rl add "Tom Becker" "escalated" "Stripe Account Review" \
    --kind-s Person --kind-o Blocker \
    --note "Tom escalated the review with the provider on Dec 1" --source "standup, Dec 1"
$PY loom.py --db demo.rl ask "MATCH (e:Entity {kind: 'Person'}) RETURN e.name AS person ORDER BY person"
