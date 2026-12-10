import json, re, sys
from pathlib import Path
sys.path.insert(0, "src")
from as_agreed import outcome, runreport
from as_agreed.demo import run_outcome_demo
import contextlib, io

buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    out = run_outcome_demo(out_dir=Path("/tmp/asag-demo-dbg"), quiet=True)
    rec = json.loads(Path("/tmp/asag-demo-dbg/.as-agreed/record.json").read_text())
    receipts = [json.loads(x) for x in Path("/tmp/asag-demo-dbg/.as-agreed/runs/example/receipts.jsonl").read_text().splitlines() if x.strip()]
    terms = outcome.classify(rec, receipts, root="/tmp/asag-demo-dbg")
for t in terms:
    print(t.get("commitment_id"), t.get("status"), "grade-route?", outcome.secure.plain_route(t)[:50] if False else "")
counts = {k: sum(1 for t in terms if t["status"] == k) for k in outcome.OUTCOMES}
print(counts)
