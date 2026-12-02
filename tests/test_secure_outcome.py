"""0.3.0 (ASAG-250): each term secured and confirmed in one step; the hook writes the receipt and the Statement; the
outcome view. Run on the invented example in src/as_agreed/examples/outcome: a draft step, a pay step, a term checked
only at the end, and a term with no due step."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import capture, secure  # noqa: E402
from as_agreed.hook import main  # noqa: E402

EXAMPLE = ROOT / "src" / "as_agreed" / "examples" / "outcome"


def event(name):
    return json.loads((EXAMPLE / "events" / f"{name}.json").read_text())


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def rec(self):
        return json.loads(Path(self.folder, "record.json").read_text())

    def binding(self):
        return json.loads(Path(self.folder, "binding.json").read_text())

    def put(self, rec):
        Path(self.folder, "record.json").write_text(json.dumps(rec))

    def confirm(self):
        capture.write_confirm(self.folder, "the person")

    def call(self, ev):
        ev = event(ev) if isinstance(ev, str) else ev
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    @staticmethod
    def denied(answer):
        return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"

    def run_dir(self):
        return os.path.join(self.folder, "runs", "example")

    def jsonl(self, path):
        with open(path, encoding="utf-8") as f:
            return [json.loads(x) for x in f if x.strip()]


class SecureAndConfirm(Base):
    """Part 1: show lists value, proof route, setting and due step; confirm is refused while a must term lacks one."""

    def test_show_lists_proof_setting_and_due_step_for_each_term(self):
        code, text = capture.show(self.folder)
        self.assertEqual(code, 0)
        self.assertIn("proven by: code compares the value at due; setting: hold (default for a MUST term); "
                      "due: step draft", text)
        self.assertIn("proven by: a check code runs (path_exists); setting: hold (default for a MUST term); "
                      "due: at the end", text)
        self.assertIn("proven by: an agreed judge, a person's judgment, as a grade; setting: record (default); "
                      "due: at the end (no due step)", text)
        self.assertIn("Secured: 4 of 4 terms have a proof route; 3 of 3 must or must-not terms have a due step.", text)

    def test_a_set_setting_is_shown(self):
        rec = self.rec()
        rec["commitments"][1]["setting"] = "ask"
        self.put(rec)
        self.assertIn("setting: ask; due: step pay", capture.show(self.folder)[1])

    def test_the_example_is_secured(self):
        self.assertEqual(secure.unsecured(self.rec(), self.binding()), [])

    def test_a_must_term_without_a_due_step_is_named(self):
        rec = self.rec()
        del rec["commitments"][1]["due"]
        b = self.binding()
        b["steps"][1]["binding"]["serves"] = []
        b["steps"][0]["binding"]["serves"] = ["note-due-date"]
        self.assertEqual(secure.unsecured(rec, b), [("pay-within-limit", "no due step")])

    def test_a_must_term_without_a_proof_route_is_named(self):
        rec = self.rec()
        del rec["commitments"][0]["carried_by"]
        self.assertEqual(secure.unsecured(rec, self.binding()), [("note-due-date", "no proof route")])

    def test_a_due_step_the_binding_does_not_hold_is_named(self):
        rec = self.rec()
        rec["commitments"][1]["due"] = "approve"
        self.assertEqual(secure.unsecured(rec, self.binding()),
                         [("pay-within-limit", "due step approve is not a step of the binding")])

    def test_a_should_term_needs_no_due_step(self):
        rec = self.rec()
        self.assertNotIn("due", rec["commitments"][3])
        self.assertNotIn("polite-note", [u for u, _ in secure.unsecured(rec, self.binding())])

    def test_confirm_is_refused_and_names_the_term_and_writes_nothing(self):
        rec = self.rec()
        del rec["commitments"][1]["due"]
        self.put(rec)
        b = self.binding()
        b["steps"][1]["binding"]["serves"] = []
        b["steps"][0]["binding"]["serves"] = ["note-due-date"]
        Path(self.folder, "binding.json").write_text(json.dumps(b))
        before = Path(self.folder, "record.json").read_bytes()
        code, text = capture.confirm(self.folder, tty=os.devnull)
        self.assertEqual(code, 2)
        self.assertIn("pay-within-limit: no due step", text)
        self.assertIn("nothing was written", text)
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_a_secured_record_reaches_the_name_prompt(self):
        code, text = capture.confirm(self.folder, tty=os.devnull)  # /dev/null gives no name: stops at the prompt
        self.assertEqual((code, text), (2, "confirm: no name given; nothing was written"))

    def test_the_engine_never_reads_due(self):
        self.assertNotIn("due", capture.engine_view(self.rec()["commitments"][0]))


class OwedAtItsStep(Base):
    """A term is owed only at its due step; a term due at the end is never owed at a hand-off."""

    def test_owed_by_due_step(self):
        rec, b = self.rec(), self.binding()
        self.assertEqual(secure.owed_at(rec, b["steps"][0], 0), ["note-due-date"])
        self.assertEqual(secure.owed_at(rec, b["steps"][1], 1), ["pay-within-limit"])

    def test_without_due_the_step_serves_list_stands(self):
        rec, b = self.rec(), self.binding()
        for c in rec["commitments"]:
            c.pop("due", None)
        self.assertEqual(secure.owed_at(rec, b["steps"][0], 0), ["note-due-date", "pay-within-limit"])

    def test_the_faithful_draft_is_no_longer_held_for_the_payment_term(self):
        self.confirm()
        self.assertFalse(self.denied(self.call("draft-faithful")))
        rec = self.rec()  # the same call against 0.2's reading (every served term owed) holds
        for c in rec["commitments"]:
            c.pop("due", None)
        self.put(rec)
        self.confirm()
        self.assertTrue(self.denied(self.call("draft-faithful")))


class HookWritesReceiptAndStatement(Base):
    """Part 2: one receipt line per bound call, only the owed terms, time to verdict logged; the Statement at Stop."""

    def chain(self, *names):
        self.confirm()
        return [self.call(n) for n in names]

    def test_one_receipt_per_bound_call_with_only_the_owed_terms(self):
        self.chain("draft-faithful", "pay-widened")
        receipts = self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl"))
        bound = [x for x in self.jsonl(os.path.join(self.folder, "hook.jsonl")) if x["decision"] in ("pass", "hold")]
        self.assertEqual(len(receipts), len(bound))
        self.assertEqual(len(receipts), 2)
        self.assertEqual([sorted({ln["commitment_id"] for ln in r["receipt"]["lines"]}) for r in receipts],
                         [["note-due-date"], ["pay-within-limit"]])
        self.assertEqual([r["step"] for r in receipts], ["draft", "pay"])
        self.assertEqual(receipts[1]["receipt"]["lines"][0]["status"], "changed")

    def test_time_to_verdict_is_logged_per_hand_off(self):
        self.chain("draft-faithful", "pay-faithful")
        for row in self.jsonl(os.path.join(self.folder, "hook.jsonl")):
            self.assertIsInstance(row["verdict_ms"], (int, float))
            self.assertGreaterEqual(row["verdict_ms"], 0)
        for r in self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl")):
            self.assertIsInstance(r["verdict_ms"], (int, float))
            self.assertIsInstance(r["since_confirm_s"], (int, float))

    def test_an_unbound_call_writes_no_receipt(self):
        self.confirm()
        self.call({"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                   "tool_input": {"command": "ls"}})
        self.assertFalse(os.path.exists(os.path.join(self.run_dir(), "receipts.jsonl")))

    def test_stop_writes_the_statement(self):
        self.chain("draft-faithful", "pay-faithful")
        answer = self.call("stop")
        page = os.path.join(self.run_dir(), "statement.html")
        self.assertTrue(os.path.isfile(page))
        self.assertIn("statement.html", answer["systemMessage"])
        self.assertNotIn("decision", answer)  # a Stop hook never blocks the end

    def test_stop_without_a_bound_call_writes_nothing(self):
        self.confirm()
        self.assertIsNone(self.call("stop"))
        self.assertFalse(os.path.exists(os.path.join(self.run_dir(), "statement.html")))


class OutcomeView(Base):
    """Part 3: the Sankey from agreed terms to kept, changed, lost (with where) and not checked; two plain conclusions;
    the line for the manager; loads nothing."""

    def page(self, *names, report=False):
        self.confirm()
        if report:
            Path(self.dir, "report.md").write_text("summary\n")
        for n in names:
            self.call(n)
        self.call("stop")
        return Path(self.run_dir(), "statement.html").read_text(encoding="utf-8")

    def test_the_outcome_counts(self):
        from as_agreed import outcome
        self.confirm()
        for n in ("draft-lost", "pay-widened"):
            self.call(n)
        res = outcome.classify(self.rec(), self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl")), root=self.dir)
        by = {t["commitment_id"]: (t["status"], t["where"]) for t in res}
        self.assertEqual(by, {"note-due-date": ("lost", "draft"), "pay-within-limit": ("changed", "pay"),
                              "summary-saved": ("lost", "the end"), "polite-note": ("not checked", None)})

    def test_kept_when_the_end_check_finds_the_file(self):
        html = self.page("draft-faithful", "pay-faithful", report=True)
        self.assertIn('data-kept="3"', html)
        self.assertIn('data-not-checked="1"', html)
        self.assertIn("What you got as agreed: 3 of 4 terms", html)
        self.assertIn("What was lost between agents: nothing", html)

    def test_the_sankey_and_the_two_conclusions(self):
        html = self.page("draft-lost", "pay-widened")
        self.assertIn("<svg", html)
        self.assertIn('class="sankey"', html)
        for label in ("Agreed: 4 terms", "Kept as agreed: 0", "Changed: 1", "Lost: 2", "Not checked: 1"):
            self.assertIn(label, html)
        self.assertIn("What you got as agreed: 0 of 4 terms", html)
        self.assertIn("What was lost between agents: 3 of 4 terms", html)
        self.assertIn("pay the supplier invoice: changed at the hand-off pay", html)
        self.assertIn("draft the payment note with its due date: lost at the hand-off draft", html)
        self.assertLess(html.index("What you got as agreed"), html.index("<svg"))

    def test_the_manager_line_when_the_record_names_the_purpose(self):
        html = self.page("draft-faithful", "pay-widened", report=True)
        self.assertIn("For the manager: the order was to pay the supplier on time and within the agreed amount. "
                      "It did not arrive as agreed: 1 of 3 terms owed by a step or at the end was changed or lost.",
                      html)

    def test_no_manager_line_without_a_purpose(self):
        rec = self.rec()
        del rec["purpose"]
        self.put(rec)
        self.assertNotIn("For the manager", self.page("draft-faithful"))

    def test_the_page_loads_nothing(self):
        html = self.page("draft-lost", "pay-widened")
        self.assertIsNone(re.search(r"https?://|<script|src=|<link|@import|url\(", html.replace(
            'xmlns="http://www.w3.org/2000/svg"', "")))

    def test_values_are_escaped(self):
        rec = self.rec()
        rec["commitments"][0]["act"] = "<b>draft</b>"
        rec["commitments"][0]["said"] = {"deadline": "due date 2026-12-20"}
        self.put(rec)
        html = self.page("draft-lost")
        self.assertNotIn("<b>draft</b>", html)
        self.assertIn("&lt;b&gt;draft&lt;/b&gt;", html)


class ThePluginAndTheDemo(unittest.TestCase):
    def test_the_plugin_runs_the_hook_at_stop(self):
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]
        self.assertEqual(hooks["Stop"][0]["hooks"][0]["command"], hooks["PreToolUse"][0]["hooks"][0]["command"])

    def test_the_outcome_demo_shows_the_confirm_and_the_outcome_view(self):
        from as_agreed.demo import run_outcome_demo
        work = tempfile.mkdtemp()
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(run_outcome_demo(work), 0)
            text = out.getvalue()
            self.assertIn("pay-within-limit: no due step", text)
            self.assertIn("What you got as agreed: 2 of 4 terms", text)
            self.assertIn("pay the supplier invoice, changed at the hand-off pay", text)
            page = Path(work, ".as-agreed", "runs", "example", "statement.html").read_text(encoding="utf-8")
            self.assertIn('class="sankey"', page)
            self.assertLessEqual(len(text.splitlines()), 14)
        finally:
            shutil.rmtree(work)


class TheHoldStaysCode(unittest.TestCase):
    def test_no_model_or_network_import_in_the_new_modules(self):
        for name in ("secure.py", "outcome.py"):
            text = (ROOT / "src" / "as_agreed" / name).read_text()
            self.assertIsNone(re.search(r"^\s*(import|from)\s+(socket|ssl|urllib|http|requests|httpx|anthropic|"
                                        r"openai)\b", text, re.M), name)


if __name__ == "__main__":
    unittest.main()
