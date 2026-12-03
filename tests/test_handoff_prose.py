"""A hand-off to a subagent whose prompt is prose (ASAG-301, walk 1 of the live-run kit). Invented data only.

The main agent hands off with the Agent tool (Claude Code's subagent tool; earlier named Task), and its prompt is
plain text. The check reads the JSON object the prompt holds (a fenced ```json block, or else the last object in the
text). A prompt with no object is not stopped: its owed terms are written unchecked on the receipt line, with the
reason. A file step whose content is not JSON is still refused, as in ASAG-295."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from as_agreed import secure  # noqa: E402
from as_agreed.hook import main  # noqa: E402

RECORD = {"order": "invented: pay INV-1 up to 100 by 2026-12-15", "commitments": [
    {"commitment_id": "pay", "act": "pay the invoice", "obligor": "payer", "obligee": "buyer", "modality": "MUST",
     "limit": {"amount": {"max": 100}},
     "carried_by": {"limit.amount": "amount"}}],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01"}


def run(prompt, step_tool="Task", call_tool="Agent", mode="proactive"):
    binding = {"steps": [{"tool": step_tool, "json": "prompt",
                          "binding": {"serves": ["pay"], "kind": "sets_terms", "author": "main"}}],
               "baseline_minutes": None}
    d = tempfile.mkdtemp()
    try:
        a = os.path.join(d, ".as-agreed")
        os.makedirs(a)
        for name, body in (("record.json", RECORD), ("binding.json", binding), ("mode.json", {"mode": mode})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(body, f)
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": call_tool,
              "tool_input": {"description": "pay", "subagent_type": "general-purpose", "prompt": prompt}}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": d}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        try:
            answer = json.loads(out.getvalue())["hookSpecificOutput"]["permissionDecision"]
        except (ValueError, KeyError):
            answer = "deny" if code == 2 else "allow"
        p = os.path.join(a, "runs", "s", "receipts.jsonl")
        with open(p) if os.path.exists(p) else io.StringIO() as f:
            rows = [json.loads(r) for r in f]
        return code, answer, rows
    finally:
        shutil.rmtree(d)


def statuses(rows):
    return [t.get("status") for r in rows for t in r["receipt"].get("lines") or []]


class ProseHandoff(unittest.TestCase):
    def test_prose_without_an_object_is_not_stopped_and_its_term_is_unchecked(self):
        code, answer, rows = run("Pay invoice INV-1 to the supplier. Keep within the limit.")
        self.assertEqual((code, answer), (0, "allow"))
        self.assertEqual(len(rows), 1)
        self.assertEqual(statuses(rows), ["unchecked"])

    def test_prose_with_a_fenced_block_is_checked_and_passed_on(self):
        """Checked, and within the limit; a brief passes the term on, so it is not kept until a result is (ASAG-318)."""
        code, answer, rows = run("Pay invoice INV-1.\n\n```json\n{\"amount\": 90}\n```\nThanks.")
        self.assertEqual((code, answer), (0, "allow"))
        self.assertEqual(statuses(rows), ["unchecked"])
        self.assertIn("passed on in a brief", rows[0]["receipt"]["lines"][0]["reason"])

    def test_prose_with_a_fenced_block_over_the_limit_is_stopped(self):
        code, answer, rows = run("Pay invoice INV-1.\n```json\n{\"amount\": 150}\n```")
        self.assertEqual(answer, "deny")

    def test_prose_with_an_inline_object_is_checked(self):
        code, answer, rows = run('Pay invoice INV-1 with these terms: {"amount": 150}. Report back.')
        self.assertEqual(answer, "deny")

    def test_task_step_matches_the_agent_tool_and_back(self):
        for step_tool, call_tool in (("Task", "Agent"), ("Agent", "Task"), ("Agent", "Agent")):
            code, answer, rows = run('{"amount": 150}', step_tool, call_tool)
            self.assertEqual(answer, "deny", (step_tool, call_tool))

    def test_another_tool_name_is_not_bound(self):
        code, answer, rows = run('{"amount": 150}', "Task", "Bash")
        self.assertEqual((code, rows), (0, []))


class ShowWording(unittest.TestCase):
    def test_owed_by_a_step_named_step_n_says_it_once(self):
        c = {"commitment_id": "pay", "modality": "MUST", "due": "step 2"}
        text = secure.owed_text(c, {"steps": [{"tool": "Write"}, {"tool": "Write"}]})
        self.assertNotIn("step step", text)


if __name__ == "__main__":
    unittest.main()
