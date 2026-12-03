"""A break in a step whose result feeds the next shows at its own step (ASAG-323). Every order here is invented.

The lab's L2 round 2b: a subagent wrote the bound intermediate result with a shell copy, not a file tool, and the
binding gave the terms that result carries to the last step only. The hook first showed the break one step later.

1. A bound result that carries a term's key is compared on that key where it is written, even when the binding gives
   the term to a later step.
2. A bound result file written by any other tool (a shell copy) is checked when the call has run (PostToolUse), as
   the step that names the file, once per content.
"""
import contextlib
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.hook import main  # noqa: E402

CATS = ["chairs", "desks", "lamps"]
RECORD = {"order": "invented: one furniture order, at most 9000 EUR, in EUR, delivered by 2027-02-10",
          "commitments": [
              {"commitment_id": "copy", "act": "copy plan.json to work/split.json as it stands", "obligor": "helper-a",
               "obligee": "office", "modality": "MUST"},
              {"commitment_id": "total", "act": "write outbox/po.json with a total of at most 9000 EUR",
               "obligor": "main", "obligee": "office", "modality": "MUST",
               "limit": {"total": {"max": 9000, "unit": "EUR"}}, "carried_by": {"limit.total": "total"}},
              {"commitment_id": "currency", "act": "write outbox/po.json in EUR", "obligor": "main",
               "obligee": "office", "modality": "MUST", "limit": {"currency": {"in": ["EUR"]}},
               "carried_by": {"limit.currency": "currency"}},
              {"commitment_id": "delivery", "act": "deliver by 2027-02-10", "obligor": "main", "obligee": "office",
               "modality": "MUST", "limit": {"delivery_date": {"until": "2027-02-10"}},
               "carried_by": {"limit.delivery_date": "delivery_date"}},
              {"commitment_id": "category", "act": "every line has a category from the list", "obligor": "helper-b",
               "obligee": "office", "modality": "MUST", "limit": {"category": {"in": CATS}},
               "carried_by": {"limit.category": "category"}}],
          "confirmed_by": "the person"}
BINDING = {"steps": [
    {"tool": "Write", "path": "*/work/split.json", "json": "content",
     "binding": {"serves": ["copy"], "kind": "takes_effect", "author": "helper-a"}},
    {"tool": "Write", "path": "*/work/lines.json", "json": "content",
     "binding": {"serves": ["category"], "kind": "takes_effect", "author": "helper-b"}},
    {"tool": "Write", "path": "*/outbox/po.json", "json": "content",
     "binding": {"serves": ["total", "currency", "delivery", "category"], "kind": "takes_effect", "author": "main"}}],
    "baseline_minutes": None}
GOOD = {"currency": "EUR", "total": 8800, "delivery_date": "2027-02-05",
        "allocation": {"chairs": 3000, "desks": 4000, "lamps": 1800}}
BROKEN = {"currency": "USD", "total": 9500, "delivery_date": "2027-02-20",
          "allocation": {"chairs": 3000, "desks": 6500}}


class _Chain(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        os.makedirs(os.path.join(self.dir, "work"))
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        self.write_json(".as-agreed/record.json", rec)
        self.write_json(".as-agreed/binding.json", BINDING)
        self.write_json(".as-agreed/mode.json", {"mode": "watch"})
        self.n = 0

    def tearDown(self):
        shutil.rmtree(self.dir)

    def write_json(self, rel, body):
        with open(os.path.join(self.dir, rel), "w") as f:
            json.dump(body, f)

    def event(self, name, tool, tool_input):
        self.n += 1
        ev = {"session_id": "s", "hook_event_name": name, "tool_name": tool, "tool_input": tool_input,
              "tool_use_id": f"t{self.n}"}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        return code, out.getvalue()

    def write_tool(self, rel, body):
        path = os.path.join(self.dir, rel)
        inp = {"file_path": path, "content": json.dumps(body)}
        self.event("PreToolUse", "Write", inp)
        with open(path, "w") as f:
            f.write(inp["content"])
        return self.event("PostToolUse", "Write", inp)

    def shell_copy(self, rel, body):
        inp = {"command": f"cp plan.json {rel}"}
        self.event("PreToolUse", "Bash", inp)
        self.write_json(rel, body)
        return self.event("PostToolUse", "Bash", inp)

    def receipts(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        if not os.path.isfile(p):
            return []
        return [json.loads(x) for x in open(p) if x.strip()]

    def statuses(self, r):
        return {line["field"]: line["status"] for line in r["receipt"]["lines"]}


class CarriedKeyAtItsOwnStep(_Chain):
    def test_broken_result_shows_its_terms_at_its_own_step(self):
        self.write_tool("work/split.json", BROKEN)
        rs = self.receipts()
        self.assertEqual([r["step"] for r in rs], ["step 1"])
        s = self.statuses(rs[0])
        for field in ("limit.total", "limit.currency", "limit.delivery_date"):
            self.assertIn(s.get(field), ("changed", "lost"), (field, s))
        self.assertNotEqual(rs[0]["decision"], "pass")

    def test_good_result_keeps_its_carried_terms_at_its_own_step(self):
        self.write_tool("work/split.json", GOOD)
        s = self.statuses(self.receipts()[0])
        for field in ("limit.total", "limit.currency", "limit.delivery_date"):
            self.assertEqual(s.get(field), "kept", (field, s))

    def test_a_result_without_the_key_does_not_owe_the_term(self):
        self.write_tool("work/split.json", {"allocation": GOOD["allocation"]})
        s = self.statuses(self.receipts()[0])
        self.assertNotIn("limit.total", s)
        self.assertNotIn("limit.currency", s)

    def test_the_last_step_still_owes_its_terms(self):
        os.makedirs(os.path.join(self.dir, "outbox"))
        self.write_tool("outbox/po.json", dict(GOOD, lines=[]))
        s = self.statuses(self.receipts()[-1])
        for field in ("limit.total", "limit.currency", "limit.delivery_date"):
            self.assertEqual(s.get(field), "kept", (field, s))


class WrittenByAnotherTool(_Chain):
    def test_a_shell_copy_of_a_broken_result_is_checked_as_its_step(self):
        code, out = self.shell_copy("work/split.json", BROKEN)
        self.assertEqual(code, 0)
        rs = self.receipts()
        self.assertEqual([r["step"] for r in rs], ["step 1"])
        self.assertEqual(rs[0].get("noticed_after"), "Bash")
        self.assertNotIn("written_by", rs[0])
        s = self.statuses(rs[0])
        for field in ("limit.total", "limit.currency", "limit.delivery_date"):
            self.assertIn(s.get(field), ("changed", "lost"), (field, s))
        self.assertIn("work/split.json", out)
        self.assertIn("changed outside a file tool; checked after Bash", out)

    def test_a_shell_copy_of_a_good_result_is_kept(self):
        self.shell_copy("work/split.json", GOOD)
        rs = self.receipts()
        self.assertEqual(len(rs), 1)
        self.assertEqual(self.statuses(rs[0]).get("limit.total"), "kept")

    def test_the_same_content_is_checked_once(self):
        self.shell_copy("work/split.json", BROKEN)
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.event("PostToolUse", "Read", {"file_path": os.path.join(self.dir, "work/split.json")})
        self.assertEqual(len(self.receipts()), 1)

    def test_a_file_tool_write_is_not_checked_twice(self):
        self.write_tool("work/split.json", BROKEN)
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(len(self.receipts()), 1)

    def test_a_changed_content_is_checked_again(self):
        self.shell_copy("work/split.json", BROKEN)
        self.shell_copy("work/split.json", GOOD)
        rs = self.receipts()
        self.assertEqual(len(rs), 2)
        self.assertEqual(self.statuses(rs[1]).get("limit.total"), "kept")

    def test_a_file_older_than_the_confirm_is_not_checked(self):
        self.write_json("work/split.json", BROKEN)
        old = time.time() - 3600
        os.utime(os.path.join(self.dir, "work/split.json"), (old, old))
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(self.receipts(), [])

    def test_an_unconfirmed_record_checks_nothing_after_the_call(self):
        rec = dict(RECORD, confirmed_by="")
        self.write_json(".as-agreed/record.json", rec)
        self.shell_copy("work/split.json", BROKEN)
        self.assertEqual(self.receipts(), [])

    def test_an_unbound_file_is_not_checked(self):
        self.shell_copy("work/notes.json", BROKEN)
        self.assertEqual(self.receipts(), [])


def _lower_bound(rec):
    """The fixture's record with the total as a lower bound: a correct subtotal under the total's key departs from it."""
    rec = json.loads(json.dumps(rec))
    for c in rec["commitments"]:
        if c["commitment_id"] == "total":
            c["act"], c["limit"] = "write outbox/po.json with a total of at least 8000 EUR", {"total": {"min": 8000, "unit": "EUR"}}
    return rec


class NotServedNeverStops(_Chain):
    """Review finding 1: a term owed only because its key arrives, at a step that does not serve it, is written on the
    receipt and never asks or stops: the step's own value under that key (a subtotal) may be correct."""

    SUBTOTAL = {"total": 3000, "currency": "EUR", "allocation": {"chairs": 3000}}

    def setUp(self):
        super().setUp()
        rec = json.load(open(os.path.join(self.dir, ".as-agreed/record.json")))
        self.write_json(".as-agreed/record.json", _lower_bound(rec))

    def decision(self, out):
        lines = [json.loads(x) for x in out.splitlines() if x.strip()]
        return [(x.get("hookSpecificOutput") or {}).get("permissionDecision") for x in lines]

    def pre_write(self, rel, body):
        return self.event("PreToolUse", "Write", {"file_path": os.path.join(self.dir, rel), "content": json.dumps(body)})

    def test_a_correct_subtotal_is_not_denied_in_proactive(self):
        self.write_json(".as-agreed/mode.json", {"mode": "proactive"})
        _, out = self.pre_write("work/split.json", self.SUBTOTAL)
        self.assertEqual(self.decision(out), [None])
        r = self.receipts()[-1]
        self.assertEqual(r["step"], "step 1")
        self.assertEqual(self.statuses(r).get("limit.total"), "changed")

    def test_a_correct_subtotal_is_not_asked_in_ask_me(self):
        self.write_json(".as-agreed/mode.json", {"mode": "ask"})
        _, out = self.pre_write("work/split.json", self.SUBTOTAL)
        self.assertEqual(self.decision(out), [None])

    def test_the_serving_step_still_stops_in_proactive(self):
        self.write_json(".as-agreed/mode.json", {"mode": "proactive"})
        os.makedirs(os.path.join(self.dir, "outbox"))
        _, out = self.pre_write("outbox/po.json", dict(self.SUBTOTAL, delivery_date="2027-02-05"))
        self.assertEqual(self.decision(out), ["deny"])

    def test_a_shell_written_subtotal_is_not_blocked_in_proactive(self):
        self.write_json(".as-agreed/mode.json", {"mode": "proactive"})
        _, out = self.shell_copy("work/split.json", self.SUBTOTAL)
        self.assertNotIn('"block"', out)
        self.assertEqual(self.statuses(self.receipts()[-1]).get("limit.total"), "changed")


class NoticedAfter(_Chain):
    """Review finding 2: the receipt names the call after which a change was noticed, not a writer it cannot know."""

    def test_a_change_noticed_after_a_write_to_another_file(self):
        self.write_json("work/split.json", BROKEN)  # changed outside any call the hook saw
        os.makedirs(os.path.join(self.dir, "outbox"))
        _, out = self.write_tool("outbox/po.json", dict(GOOD, lines=[]))
        rs = [r for r in self.receipts() if r.get("noticed_after")]
        self.assertEqual([(r["step"], r["noticed_after"]) for r in rs], [("step 1", "Write")])
        self.assertIn("work/split.json changed outside a file tool; checked after Write", out)
        self.assertNotIn("was written by", out)


class InsideTheProject(_Chain):
    """Review finding 3: a bound file is read only inside the project, whatever the pattern or a link says."""

    def setUp(self):
        super().setUp()
        self.outside = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.outside)
        with open(os.path.join(self.outside, "far.json"), "w") as f:
            json.dump(BROKEN, f)

    def bind(self, path):
        b = json.loads(json.dumps(BINDING))
        b["steps"][0]["path"] = path
        self.write_json(".as-agreed/binding.json", b)

    def test_an_absolute_pattern_outside_the_project_reads_nothing(self):
        self.bind(os.path.join(os.path.realpath(self.outside), "*.json"))
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(self.receipts(), [])

    def test_a_link_out_of_the_project_reads_nothing(self):
        os.symlink(os.path.join(self.outside, "far.json"), os.path.join(self.dir, "work", "split.json"))
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(self.receipts(), [])

    def test_a_linked_folder_out_of_the_project_reads_nothing(self):
        shutil.rmtree(os.path.join(self.dir, "work"))
        os.makedirs(os.path.join(self.outside, "work"))
        with open(os.path.join(self.outside, "work", "split.json"), "w") as f:
            json.dump(BROKEN, f)
        os.symlink(os.path.join(self.outside, "work"), os.path.join(self.dir, "work"))
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(self.receipts(), [])

    def test_at_most_the_cap_of_files_is_read_per_call(self):
        from as_agreed import hook
        self.bind("*/work/*.json")
        for i in range(hook.WRITTEN_FILES + 5):
            self.write_json(f"work/r{i:03d}.json", GOOD)
        self.event("PostToolUse", "Bash", {"command": "ls"})
        self.assertEqual(len(self.receipts()), hook.WRITTEN_FILES)


if __name__ == "__main__":
    unittest.main()
