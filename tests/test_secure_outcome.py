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


SELF_ONLY = "only the agent&#x27;s own words say it arrived, and nothing has measured it yet."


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
        for line in ("        Proven by:  code compares the value of due in drafts/*.json, a file the agent writes, with "
                     "the agreed one\n"
                     "        Owed by:    the step draft\n"
                     "        If lost:    the mode decides (Watch by default: write it down and go on)",
                     "        Proven by:  code checks that report.md exists\n"
                     "        Owed by:    checked once, at the end (not at each hand-off)",
                     "        Proven by:  you decide, at the end; the page will ask you\n"
                     "        Owed by:    checked once, at the end (not at each hand-off)\n"
                     "        If lost:    the mode decides (Watch by default: write it down and go on)"):
            self.assertIn(line, text)
        self.assertIn("All 4 terms are secured: each one says how it is proven and which step owes it.", text)

    def test_a_set_setting_is_shown(self):
        rec = self.rec()
        rec["commitments"][1]["setting"] = "ask"
        self.put(rec)
        self.assertIn("Owed by:    the step pay\n        If lost:    ask you first", capture.show(self.folder)[1])

    def test_the_agents_own_words_are_named_as_such(self):
        rec = self.rec()
        rec["commitments"][3]["acceptance_criteria"][0]["text"] = "agreed grade: the agent's own words. polite"
        self.assertEqual(secure.plain_route(rec["commitments"][3]), "the agent's own words (stated, not checked by code)")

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
        self.assertIn("1 of 4 terms are not secured yet, so the list cannot be confirmed.", text)
        self.assertIn(" 2. MUST  pay the supplier invoice (pay-within-limit)\n        Missing: the step that owes it",
                      text)
        self.assertIn("Nothing is confirmed. Fix the 1 terms above, then run as-agreed confirm again.", text)
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_a_secured_record_reaches_the_name_prompt(self):
        code, text = capture.confirm(self.folder, tty=os.devnull)  # /dev/null gives no name: stops at the prompt
        self.assertEqual((code, text), (2, "confirm: no name given; nothing was written"))

    def test_the_engine_never_reads_due(self):
        self.assertNotIn("due", capture.engine_view(self.rec()["commitments"][0]))


class ConfirmedOnce(Base):
    """ASAG-284: every path refuses an unsecured record, and an unchanged confirmed record keeps its first confirm."""

    def unsecure(self):
        rec = self.rec()
        del rec["commitments"][1]["due"]
        self.put(rec)
        b = self.binding()
        b["steps"][1]["binding"]["serves"] = []
        b["steps"][0]["binding"]["serves"] = ["note-due-date"]
        Path(self.folder, "binding.json").write_text(json.dumps(b))

    def test_write_confirm_refuses_an_unsecured_record_and_writes_nothing(self):
        self.unsecure()
        before = Path(self.folder, "record.json").read_bytes()
        with self.assertRaises(ValueError) as e:
            capture.write_confirm(self.folder, "someone")
        self.assertIn("not secured", str(e.exception))
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_a_second_confirm_of_an_unchanged_record_is_refused_and_writes_nothing(self):
        first = capture.write_confirm(self.folder, "first person")
        before = Path(self.folder, "record.json").read_bytes()
        with self.assertRaises(ValueError) as e:
            capture.write_confirm(self.folder, "second person")
        self.assertIn(f"already confirmed by first person at {first['confirmed_at']}", str(e.exception))
        code, text = capture.confirm(self.folder, tty=os.devnull)
        self.assertEqual(code, 2)
        self.assertIn(f"already confirmed by first person at {first['confirmed_at']}", text)
        self.assertIn("change the terms first", text)
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_a_record_changed_since_its_confirm_may_be_confirmed_again(self):
        capture.write_confirm(self.folder, "first person")
        rec = self.rec()
        rec["commitments"][0]["act"] = rec["commitments"][0].get("act", "") + " (changed)"
        self.put(rec)
        self.assertEqual(capture.write_confirm(self.folder, "second person")["confirmed_by"], "second person")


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
        # a 0.2 record, confirmed before the secure rule: written directly, since every confirm path now refuses it
        capture._write(self.folder, capture._confirmed(rec, self.binding(), "the person"))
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

    def test_stop_without_a_bound_call_names_the_confirm_it_reads_from_disk(self):
        """ASAG-443 (Tester's walk of `469d137`, finding 2): after Esc, then Allow, the turn ends on a confirmed
        record with no checked step. No Statement is written, and the line names the confirm the hook reads from
        record.json now — never the earlier turn's paused words the agent quoted."""
        self.confirm()
        answer = self.call("stop")
        self.assertIn("confirmed by", answer["systemMessage"])
        self.assertNotIn("Paused", answer["systemMessage"])
        self.assertNotIn("decision", answer)  # a Stop hook never blocks the end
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
        # both stopped calls read held (Mika's default); the end check that finds nothing stays lost
        self.assertEqual(by, {"note-due-date": ("held", "draft"), "pay-within-limit": ("held", "pay"),
                              "summary-saved": ("lost", "the end"), "polite-note": ("not proven", None)})

    def test_kept_after_a_hold_when_the_step_runs_again(self):
        html = self.page("draft-faithful", "pay-widened", "pay-faithful", report=True)
        # ASAG-439: the re-run payment's value is the agent's own words, so it is not kept, after a hold or not;
        # the hold itself stays on the page, at its hand-off
        self.assertNotIn("kept after a hold</b>", html)
        self.assertIn("Hand-off 2 · pay", html)
        self.assertIn("<b>pay the supplier invoice:</b> check not done — " + SELF_ONLY, html)
        self.assertIn("Done. 1 of 4 terms arrived as agreed; the other 3 are written below.", html)

    def test_kept_when_the_end_check_finds_the_file(self):
        html = self.page("draft-faithful", "pay-faithful", report=True)
        # ASAG-439: the file is measured on disk and kept; the note's date and the payment are the agent's own words
        self.assertIn('data-kept="1"', html)
        self.assertIn('data-not-proven="3"', html)
        self.assertIn("1 of 4 terms arrived as agreed: save the summary to report.md.", html)
        self.assertIn("Nothing was shown lost. 3 terms could not be proven:", html)
        self.assertIn("keep the note polite:</b> check not done — waiting for your answer.", html)

    def test_the_sankey_and_the_two_conclusions(self):
        html = self.page("draft-lost", "pay-widened")
        self.assertIn('class="sankey"', html)
        self.assertIn('aria-label="4 terms agreed: 0 kept as agreed, 2 held, 1 lost, 0 changed, 1 not proven"', html)
        for label in ("AGREED", "OWED AT", "WHAT ARRIVED", "Hand-off 1 · draft · <tspan font-weight=\"700\">1",
                      "Hand-off 2 · pay", "At the end · <tspan font-weight=\"700\">2",
                      "<tspan font-weight=\"700\">0</tspan> Kept as agreed", "<tspan font-weight=\"700\">2</tspan> Held",
                      "url(#hatch)", "url(#dots)"):
            self.assertIn(label, html)
        self.assertIn("None of the 4 terms can be shown as arrived as agreed.", html)
        self.assertIn("<b>pay the supplier invoice:</b> agreed at most 18,400 USD, arrived 19800, at hand-off 2 (pay). "
                      "Held before it took effect.", html)
        self.assertIn("<b>draft the payment note with its due date:</b> agreed 2026-12-20; nothing arrived at hand-off 1 "
                      "(draft). Held before it took effect.", html)
        self.assertIn("Held before the step draft took effect: draft the payment note with its due date was "
                      "held at hand-off 1.", html)
        self.assertLess(html.index("What you got as agreed"), html.index("<svg"))
        self.assertLess(html.index("<svg"), html.index("Each hand-off, in detail"))

    def test_the_manager_line_when_the_record_names_the_purpose(self):
        html = self.page("draft-faithful", "pay-widened", report=True)
        self.assertIn("<b>Outcome for you:</b> pay the supplier on time and within the agreed amount. Not reached as "
                      "agreed: 1 of the 3 must and must-not terms it rests on was held: pay the supplier invoice.",
                      html)

    def test_no_manager_line_without_a_purpose(self):
        rec = self.rec()
        del rec["purpose"]
        self.put(rec)
        self.assertNotIn("Outcome for you", self.page("draft-faithful"))

    def test_the_page_loads_nothing(self):
        html = self.page("draft-lost", "pay-widened")
        self.assertIsNone(re.search(r"https?://|<script|src=|<link|@import|url\((?!#)", html.replace(
            'xmlns="http://www.w3.org/2000/svg"', "")))

    def test_values_are_escaped(self):
        rec = self.rec()
        rec["commitments"][0]["act"] = "<b>draft</b>"
        rec["commitments"][0]["said"] = {"deadline": "due date 2026-12-20"}
        self.put(rec)
        html = self.page("draft-lost")
        self.assertNotIn("<b>draft</b>", html)
        self.assertIn("&lt;b&gt;draft&lt;/b&gt;", html)


class EndDueComparedByValue(Base):
    """ASAG-262 (D-398): a term due at the end with a key that carries its value is compared by value, the same compare
    as at a named step: at each hand-off whose delivery holds the key, and at the binding's last step when no hand-off
    delivered it yet, where a lost must term holds before the effect. ASAG-261: `carried_by` stored as a list."""

    def setUp(self):
        super().setUp()
        rec = self.rec()
        rec["commitments"][0]["due"] = "end"
        rec["commitments"][0]["carried_by"] = [{"field": "deadline", "key": "due"}]  # the form commitment.py writes
        self.put(rec)
        self.confirm()

    def draft(self, due):
        values = {"supplier": "4471", "text": "Dear supplier, payment follows."}
        if due is not None:
            values["due"] = due
        return {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Write",
                "tool_input": {"file_path": "project/drafts/note.json", "content": json.dumps(values)}}

    def lines(self):
        return [[(ln["commitment_id"], ln["status"]) for ln in r["receipt"]["lines"]]
                for r in self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl"))]

    def outcome(self):
        from as_agreed import outcome
        res = outcome.classify(self.rec(), self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl")), root=self.dir,
                               binding=self.binding())
        return {t["commitment_id"]: (t["status"], t["where"]) for t in res}

    def test_the_list_form_has_a_proof_route(self):
        c = self.rec()["commitments"][0]
        self.assertEqual(secure.proof_route(c), "code compares the value at due")
        self.assertEqual(secure.plain_route(c), "code compares the value the step delivers with the agreed one")
        self.assertEqual(secure.unsecured(self.rec(), self.binding()), [])
        self.assertIn("Owed by:    the end: compared where a step delivers it, and at the last step at the latest",
                      capture.show(self.folder)[1])

    def test_a_changed_value_at_a_hand_off_holds_there(self):
        self.assertTrue(self.denied(self.call(self.draft("2026-12-31"))))
        self.assertEqual(self.lines(), [[("note-due-date", "changed")]])
        self.assertEqual(self.outcome()["note-due-date"], ("held", "draft"))

    @unittest.skipIf(secure.STICKY, "arm B: a key that arrived and is missing later is a loss (OnlyTheKeysThatArrived)")
    def test_kept_where_it_arrived_and_not_owed_again_at_the_last_step(self):
        self.assertFalse(self.denied(self.call(self.draft("2026-12-20"))))
        self.assertFalse(self.denied(self.call("pay-faithful")))  # the payment does not repeat the due date
        self.assertEqual(self.lines(), [[("note-due-date", "kept")], [("pay-within-limit", "kept")]])
        # decision-w1 (ASAG-262): a later hand-off left the key out, so the view cannot say kept
        self.assertEqual(self.outcome()["note-due-date"], ("not proven", "draft"))

    def test_left_out_later_reads_not_proven_last_kept_at_its_hand_off(self):
        from as_agreed import outcome
        self.call(self.draft("2026-12-20"))
        self.call("pay-faithful")
        t = next(t for t in outcome.classify(self.rec(), self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl")),
                                             root=self.dir, binding=self.binding())
                 if t["commitment_id"] == "note-due-date")
        self.assertEqual((t["status"], t["k"]), ("not proven", 1))
        self.assertIn("last kept at hand-off 1 (draft)", t["reason"])
        self.call("stop")
        page = Path(self.run_dir(), "statement.html").read_text(encoding="utf-8")
        self.assertIn("last kept at hand-off 1 (draft)", page)

    def test_restated_later_with_the_agreed_value_stays_kept(self):
        self.call(self.draft("2026-12-20"))
        pay = event("pay-faithful")
        pay["tool_input"]["content"] = json.dumps({"supplier": "4471", "amount": 18400, "due": "2026-12-20"})
        self.assertFalse(self.denied(self.call(pay)))
        # ASAG-439: restated with the agreed value, it is not lost; but only the agent's words carry it: not proven
        self.assertEqual(self.outcome()["note-due-date"], ("not proven", "pay"))

    def test_restated_later_with_another_value_at_a_held_step_reads_held(self):
        self.call(self.draft("2026-12-20"))
        pay = event("pay-faithful")
        pay["tool_input"]["content"] = json.dumps({"supplier": "4471", "amount": 18400, "due": "2026-12-31"})
        self.call(pay)
        self.assertEqual(self.outcome()["note-due-date"], ("held", "pay"))

    def test_a_hand_off_without_the_key_does_not_owe_it(self):
        self.assertFalse(self.denied(self.call(self.draft(None))))
        self.assertEqual(self.lines(), [[]])

    def test_never_arrived_is_lost_at_the_last_step_and_holds_before_the_effect(self):
        self.call(self.draft(None))
        answer = self.call("pay-faithful")
        self.assertTrue(self.denied(answer))
        self.assertIn("note-due-date", answer["hookSpecificOutput"]["permissionDecisionReason"])
        self.assertIn(("note-due-date", "lost"), self.lines()[1])
        self.assertEqual(self.outcome()["note-due-date"], ("held", "pay"))
        self.call("stop")
        page = Path(self.run_dir(), "statement.html").read_text(encoding="utf-8")
        self.assertIn("<b>draft the payment note with its due date:</b> agreed 2026-12-20; nothing arrived at hand-off 2 "
                      "(pay). Held before it took effect.", page)

    def test_owed_at_reads_the_delivery_and_the_last_step(self):
        rec, steps = self.rec(), self.binding()["steps"]
        self.assertEqual(secure.owed_at(rec, steps[0], 0, outputs={"due": "x"}, last=False), ["note-due-date"])
        self.assertEqual(secure.owed_at(rec, steps[0], 0, outputs={}, last=False), [])
        self.assertEqual(secure.owed_at(rec, steps[1], 1, outputs={}, last=True),
                         ["note-due-date", "pay-within-limit"])
        self.assertEqual(secure.owed_at(rec, steps[1], 1, outputs={}, last=True, arrived={"note-due-date"}),
                         ["pay-within-limit"])
        self.assertEqual(secure.owed_at(rec, steps[0], 0), [])  # 0.3.0's call: unchanged

    def test_a_term_served_by_no_step_is_compared_like_one_due_at_the_end(self):
        rec, steps = self.rec(), self.binding()["steps"]
        c = dict(rec["commitments"][3], carried_by={"tone": "tone"})
        rec["commitments"] = [c]
        self.assertEqual(secure.owed_at(rec, steps[0], 0, outputs={"tone": "polite"}), ["polite-note"])


class OnlyTheKeysThatArrived(Base):
    """ASAG-262 arms (D-400). Arm A, ASAG-269: a term due at the end with several keys is compared at a middle hand-off
    only on the keys that arrived there. Arm B (`secure.STICKY`): a key that arrived at one hand-off and is missing at
    a later one is a loss."""

    draft, lines = EndDueComparedByValue.draft, EndDueComparedByValue.lines

    def setUp(self):
        super().setUp()
        rec = self.rec()
        c = rec["commitments"][0]
        c["due"] = "end"
        c["limit"] = {"words": {"max": 200}}
        c["carried_by"] = [{"field": "deadline", "key": "due"}, {"field": "limit.words", "key": "words"}]
        self.put(rec)
        self.confirm()

    def test_only_the_key_that_arrived_is_compared(self):
        self.assertFalse(self.denied(self.call(self.draft("2026-12-20"))))  # `words` is not in the draft
        self.assertEqual(self.lines(), [[("note-due-date", "kept")]])

    def test_a_changed_key_that_arrived_still_holds(self):
        self.assertTrue(self.denied(self.call(self.draft("2026-12-31"))))
        self.assertEqual(self.lines(), [[("note-due-date", "changed")]])

    def test_a_key_that_arrived_then_went_missing(self):
        self.call(self.draft("2026-12-20"))
        answer = self.call("pay-faithful")  # the payment holds no `due`
        if secure.STICKY:
            self.assertTrue(self.denied(answer))
            self.assertIn(("note-due-date", "lost"), self.lines()[1])
        else:
            self.assertFalse(self.denied(answer))
            self.assertEqual(self.lines()[1], [("pay-within-limit", "kept")])

    def test_a_term_never_delivered_is_owed_whole_at_the_last_step(self):
        self.call(self.draft(None))
        self.assertTrue(self.denied(self.call("pay-faithful")))
        self.assertEqual(sorted(x for x in self.lines()[1] if x[0] == "note-due-date"),
                         [("note-due-date", "lost"), ("note-due-date", "lost")])

    def test_a_term_with_a_named_step_is_unchanged(self):
        rec = self.rec()  # pay-within-limit is due at `pay`: a draft that carries its key does not owe it
        self.assertEqual(secure.owed_at(rec, self.binding()["steps"][0], 0, outputs={"amount": 1}), [])


class ADeliveryKeyWithADot(Base):
    """ASAG-263: a delivery whose keys hold a dot (a file name, a version) was refused by the serialiser, so the hook
    exited 2 and wrote no time line. Dots join nested keys, so no carried key reaches such a key: the check runs."""

    def test_the_hand_off_is_checked_and_gets_its_time_line(self):
        self.confirm()
        ev = event("draft-faithful")
        values = json.loads(ev["tool_input"]["content"])
        values.update({"report.md": "the summary", "v1.2": {"notes.txt": "ok"}})
        ev["tool_input"]["content"] = json.dumps(values)
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(ev)), 0)
        self.assertFalse(self.denied(json.loads(out.getvalue())))
        rows = self.jsonl(os.path.join(self.folder, "hook.jsonl"))
        self.assertEqual([r["decision"] for r in rows], ["pass"])
        self.assertIsInstance(rows[0]["verdict_ms"], (int, float))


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
            self.assertIn("(pay-within-limit)", text)
            self.assertIn("Missing: the step that owes it", text)
            self.assertIn("What you got as agreed: 1 of 4 terms", text)
            self.assertIn("pay the supplier invoice at the hand-off pay", text)
            page = Path(work, ".as-agreed", "runs", "example", "statement.html").read_text(encoding="utf-8")
            self.assertIn('class="sankey"', page)
            self.assertLessEqual(len(text.splitlines()), 32)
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


class AskedThenRan(Base):
    """ASAG-439 review finding 1: the person was asked at a changed value. When the call ran (PostToolUse), they
    allowed it and the change took effect: the term reads changed on every surface (a sure loss is always shown).
    When nothing shows that it ran, the person's answer is not in the ledger: not proven."""

    def run_asked(self, allow):
        from as_agreed import outcome
        rec = self.rec()
        rec["commitments"][1]["setting"] = "ask"
        self.put(rec)
        self.confirm()
        self.call("draft-faithful")
        ev = event("pay-widened")
        ev["tool_use_id"] = "tu1"
        a = self.call(ev)
        self.assertEqual((a or {}).get("hookSpecificOutput", {}).get("permissionDecision"), "ask")
        if allow:
            self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"success": True}))
        stop = {k: ev[k] for k in ("session_id", "cwd") if k in ev}
        stop["hook_event_name"] = "Stop"
        self.call(stop)
        rows = self.jsonl(os.path.join(self.run_dir(), "receipts.jsonl"))
        terms = outcome.classify(self.rec(), rows, root=self.dir, binding=self.binding())
        with open(os.path.join(self.run_dir(), "band.json"), encoding="utf-8") as f:
            labels = json.load(f).get("labels")
        page = Path(self.run_dir(), "statement.html").read_text(encoding="utf-8")
        return terms[1], labels, page

    def test_allowed_the_change_reads_changed(self):
        x, labels, page = self.run_asked(allow=True)
        self.assertEqual(x["status"], "changed")
        self.assertIn("changed and not held 2, first at call 2", labels)
        self.assertIn('data-changed="1"', page)

    def test_not_answered_the_change_reads_not_proven(self):
        x, labels, page = self.run_asked(allow=False)
        self.assertEqual(x["status"], "not proven")
        self.assertEqual(x["reason"], "the person was asked; their answer is not in the ledger")
        self.assertIn('data-changed="0"', page)
