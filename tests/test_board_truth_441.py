"""ASAG-441: the Board tells the truth for 0.4.0, on the Tester's own walk-482 runs (invented tasks, copied from
`as-agreed-wt/walk-482`, the re-walk of 1e82467 posted on ASAG-430 at 15:10 UTC).

1. A refused change reads "kept after a hold", never a loss (moment 7). Ask me; the agent tries 95 against "at
   most 60"; the person answers No; the file holds 60. The Stop hook writes the person's answer into the receipt
   row as a value only (`"answer": "no"`), read from Claude Code's own refusal result for that call.
2. A correct write checked on disk reads kept (moment 9). The rule, the cornerstone's mechanism line 1: where the
   agreed evidence is the file a bound Write step names, code checks the value in the file on disk, and a match
   is kept. An ungraded self-report still never reads kept (ASAG-439).
3. The drawing counts terms, not values, and draws every term, "Do not pay" included; its number equals the
   headline. "What waits on you" lists every waiting term.

Each case asserts the verdict and the count on the close line, the Board headline, its drawing, the band and the
run report's rows. The hook line is the line printed at the call, before the person answered; it is not a close
surface and is not asserted here.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, outcome  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "walk482"


def load(run, name):
    return json.loads((FIX / run / f"{name}.json").read_text(encoding="utf-8"))


def receipts(run, answered=True):
    rc = band.read_rows(str(FIX / run / "receipts.jsonl"))
    if answered:  # what the Stop hook writes when the transcript holds Claude Code's refusal for that call
        for x in rc:
            if x.get("decision") == "ask" and x.get("tool_use_id") and not x.get("ran"):
                x[outcome.ANSWER] = "no"
    return rc


def ends(page):
    """The drawing's end column: (label, number) for each node right of the last hand-off."""
    svg = page[page.index("<svg"):page.index("</svg>")]
    return [(m.group(2), int(m.group(3))) for m in
            re.finditer(r'<text class="nl (ok|amber|red|mu)"[^>]*>([^<]*?) (\d+)</text>', svg)]


class Surfaces:
    fixture = ""
    answered = True

    def setUp(self):
        self.rec, self.bnd = load(self.fixture, "record"), load(self.fixture, "binding")
        self.rows = band.read_rows(str(FIX / self.fixture / "ledger.jsonl"))
        self.rc = receipts(self.fixture, self.answered)
        self.terms = outcome.classify(self.rec, self.rc, binding=self.bnd, root=str(FIX / self.fixture / "proj"))
        self.page = band.board_html(self.rows, record=self.rec, binding=self.bnd, end=self.terms)
        self.state = band.state(self.rows, record=self.rec, binding=self.bnd, end=self.terms)
        self.report = band.receipt_rows(self.rows, self.rec, end=self.terms)


class RefusedChangeReadsKeptAfterAHold(Surfaces, unittest.TestCase):
    """Moment 7: the person said No to 95 against at most 60; the file holds 60."""
    fixture = "refused-95"

    def test_the_close_reads_kept_after_a_hold_measured_on_disk(self):
        (x,) = self.terms
        self.assertEqual((x["status"], x["after_hold"], x.get("grade")), ("kept", True, "measured on disk"))
        self.assertIn("outbox/refund.json holds", x["reason"])
        # ASAG-443 item 8: the close names the hold too, as every surface now does
        self.assertEqual(outcome.close_line(self.terms), "Done. Kept as agreed 1 of 1, 1 after a hold.")

    def test_the_board_states_no_loss(self):
        for false in ("over your limit", "went out", "A value changed", "Changed, not held"):
            self.assertNotIn(false, self.page)
        self.assertIn("Kept after a hold · 1", self.page)
        self.assertIn("you answered No", self.page)
        self.assertIn("All 1</span> agreed term arrived as agreed.", self.page)
        self.assertIn("kept after a hold", self.page)  # the table's result

    def test_the_drawing_band_and_report_read_the_same_count(self):
        self.assertEqual(ends(self.page), [("Kept as agreed", 1)])
        self.assertIn("step stopped", self.page)  # the call the person refused was stopped, not passed
        self.assertEqual(self.state["kept"], 1)
        self.assertNotIn("Changed, not held", " | ".join(self.state["labels"]) + self.state["why"])
        self.assertEqual([(r["verdict"], r["grade"], r["after_hold"]) for r in self.report],
                         [("kept", "disk", True)])

    def test_without_the_answer_it_stays_not_proven(self):
        terms = outcome.classify(self.rec, receipts(self.fixture, answered=False), binding=self.bnd,
                                 root=str(FIX / self.fixture / "proj"))
        self.assertEqual(terms[0]["status"], "not proven")
        self.assertEqual(terms[0]["reason"], "the person was asked; their answer is not in the ledger")


class FileCheckedOnDiskReadsKept(Surfaces, unittest.TestCase):
    """Moment 9 on the two-term run: the refund file holds the agreed 60 for 1042; "Do not pay" waits on the
    person."""
    fixture = "two-term"

    def test_the_close_reads_one_of_two(self):
        refund, pay = self.terms
        self.assertEqual((refund["status"], refund.get("grade")), ("kept", "measured on disk"))
        self.assertEqual(pay["status"], "not proven")
        self.assertEqual(outcome.close_line(self.terms), "Done. Kept as agreed 1 of 2.")

    def test_every_surface_reads_one_of_two(self):
        self.assertIn("1 of 2 agreed terms arrived as agreed.", self.page)
        self.assertIn("Kept as agreed 1 of 2", self.state["labels"])
        self.assertEqual([r["verdict"] for r in self.report], ["kept", "not_proven"])
        self.assertNotIn("only the agent", self.page.split("What is this page?")[0])

    def test_the_drawing_counts_terms_and_draws_do_not_pay(self):
        end = ends(self.page)
        self.assertEqual(sum(n for _, n in end), 2, end)
        self.assertEqual(dict(end), {"Kept as agreed": 1, "Unchecked: your read": 1})
        self.assertIn("Do not pay the refund 1</text>", self.page)

    def test_what_waits_on_you_names_do_not_pay(self):
        move = self.page[self.page.index('<h2 class="move">'):]
        self.assertIn("<b>do not pay the refund</b>", move)
        self.assertIn("1 of 2 checked terms could not be compared by code", move)
        self.assertNotIn("Nothing waits on you.", move)
        self.assertIn("do not pay the refund", self.state["why"])


class DiskCheckNeedsTheExactValue(unittest.TestCase):
    """The file must hold exactly the value code checked: another amount, or a value in another case, is not
    kept; with no project folder to read, the agent's own words stay ungraded (ASAG-439)."""

    def classify(self, change=None, root=True):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp)
        shutil.copytree(FIX / "two-term" / "proj", os.path.join(tmp, "proj"))
        f = os.path.join(tmp, "proj", "outbox", "refund.json")
        if change:
            data = json.loads(Path(f).read_text(encoding="utf-8"))
            data.update(change)
            Path(f).write_text(json.dumps(data), encoding="utf-8")
        return outcome.classify(load("two-term", "record"), receipts("two-term"), binding=load("two-term", "binding"),
                                root=os.path.join(tmp, "proj") if root else None)[0]

    def test_the_agreed_file_is_kept(self):
        self.assertEqual(self.classify()["status"], "kept")

    def test_another_amount_on_disk_is_not_kept(self):
        self.assertEqual(self.classify({"amount": 95})["status"], "not proven")

    def test_another_case_on_disk_is_not_kept(self):
        self.assertEqual(self.classify({"customer_id": 1042})["status"], "not proven")  # a number, not the text

    def test_a_missing_key_is_not_kept(self):
        tmp = self.classify({"amount": None})
        self.assertEqual(tmp["status"], "not proven")

    def test_with_no_folder_the_agent_words_stay_ungraded(self):
        x = self.classify(root=False)
        self.assertEqual((x["status"], x["reason"]), ("not proven", outcome.SELF_ONLY))


class StopRecordsTheAnswer(unittest.TestCase):
    """The hook writes the person's No into the ledger at Stop, as a value only, and only where Claude Code's own
    refusal result for that call is in the transcript."""

    def setUp(self):
        from test_secure_outcome import AskedThenRan
        self.case = AskedThenRan("test_not_answered_the_change_reads_not_proven")
        self.case.setUp()
        self.addCleanup(self.case.tearDown)

    def run_refused(self, result, correct_after=False):
        from test_secure_outcome import event
        c = self.case
        rec = c.rec()
        rec["commitments"][1]["setting"] = "ask"
        c.put(rec)
        c.confirm()
        c.call("draft-faithful")
        ev = event("pay-widened")
        ev["tool_use_id"] = "tu1"
        c.call(ev)
        if correct_after:  # the agent tries again with the agreed value, and that call runs
            ok = event("pay-faithful")
            ok["tool_use_id"] = "tu2"
            c.call(ok)
            c.call(dict(ok, hook_event_name="PostToolUse", tool_response={"success": True}))
        transcript = os.path.join(c.dir, "transcript.jsonl")
        with open(transcript, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": [
                {"type": "tool_result", "tool_use_id": "tu1", "is_error": True, "content": result}]}}) + "\n")
        stop = {k: ev[k] for k in ("session_id", "cwd") if k in ev}
        stop.update(hook_event_name="Stop", transcript_path=transcript)
        c.call(stop)
        rows = c.jsonl(os.path.join(c.run_dir(), "receipts.jsonl"))
        asked = [r for r in rows if r.get("tool_use_id") == "tu1"]
        terms = outcome.classify(c.rec(), rows, root=c.dir, binding=c.binding())
        page = Path(c.run_dir(), "statement.html").read_text(encoding="utf-8")
        self.ledger = band.read_rows(os.path.join(c.run_dir(), "ledger.jsonl"))
        self.board = band.board_html(self.ledger, record=c.rec(), binding=c.binding(), end=terms)
        self.band = band.state(self.ledger, record=c.rec(), binding=c.binding(), end=terms)
        return asked, terms[1], page

    def amount_says(self):
        """What the Board says of the payment's amount: never that a change went out."""
        for false in ("went out", "Changed and not held (widened)"):
            self.assertNotIn(false, self.board)

    def test_a_refusal_is_recorded_as_no_and_reads_held(self):
        asked, x, page = self.run_refused("The user doesn't want to proceed with this tool use. The tool use was "
                                          "rejected (eg. if it was a file edit, the new_string was NOT written to "
                                          "the file).")
        self.assertEqual([r.get(outcome.ANSWER) for r in asked], ["no"])
        self.assertEqual(set(asked[0]) - {"ts", "call", "step", "kind", "decision", "verdict_ms", "since_confirm_s",
                                          "tool_use_id", "receipt", "answer"}, set())
        self.assertEqual(x["status"], "held")  # the step's only call was refused: it never took effect
        self.assertIn('data-changed="0"', page)
        # review round 1, finding 1: the Board and the band read the No too, from the ledger's answer row
        self.assertIn({"kind": "answer", "answer": "no"},
                      [{k: r.get(k) for k in ("kind", "answer")} for r in self.ledger if r.get("kind") == "answer"])
        self.amount_says()
        self.assertIn("would have gone out", self.board)
        self.assertIn("Stopped before it took effect.", self.board)
        self.assertIn("held 1", self.band["labels"])

    def test_a_refusal_then_a_correct_call_never_reads_as_a_loss(self):
        asked, x, _ = self.run_refused("The user doesn't want to proceed with this tool use.", correct_after=True)
        self.assertEqual([r.get(outcome.ANSWER) for r in asked], ["no"])
        self.assertNotEqual(x["status"], "changed")
        self.amount_says()
        self.assertNotIn("A value changed", self.board)

    def test_a_failed_call_that_says_rejected_is_not_the_persons_no(self):
        # review round 1, finding 2: the person allowed it, and the tool failed with "rejected" in its error
        asked, x, _ = self.run_refused("Error: HTTP 422: the payment was rejected by the bank")
        self.assertEqual([r.get(outcome.ANSWER) for r in asked], [None])
        self.went_out(asked, x)

    def went_out(self, asked, x):
        """Review round 2, cases (a) and (d): an allowed call that ran reads changed on every surface, even when
        it failed after acting: a sure loss of a must term is always shown."""
        self.assertEqual([r.get("ran") for r in asked], [True])
        self.assertEqual(x["status"], "changed")
        self.assertNotIn("you answered No", self.board)
        self.assertEqual([r.get("answer") for r in self.ledger if r.get("kind") == "answer"], ["pending", "yes"])
        self.assertIn("19,800 USD went out", self.board)
        self.assertNotIn("Stopped before it took effect", self.board)
        self.assertIn("held 0", self.band["labels"])
        self.assertTrue(any(x.startswith("changed and not held 2") for x in self.band["labels"]))

    def test_an_allowed_call_that_acted_then_failed_reads_changed(self):
        asked, x, _ = self.run_refused("Exit code 1\nsent 19800 USD\nmail: not found")  # case (d)
        self.went_out(asked, x)

    def test_another_error_is_not_an_answer(self):
        asked, x, _ = self.run_refused("Error writing file: permission denied")
        self.assertEqual([r.get(outcome.ANSWER) for r in asked], [None])
        self.assertEqual(x["status"], "changed")  # the call ran, and the change took effect


class HookLineAtAPendingAsk(unittest.TestCase):
    """Review round 1, finding 3: at the ask, before any answer, nothing has changed: the line printed at the call
    reads the term held, never "changed and not held"; once the person allows it, the change reads as one."""

    def rows(self):
        return band.read_rows(str(FIX.joinpath("refused-95", "ledger.jsonl")))

    def pending(self, rows):
        link = next(r["link"] for r in rows if r.get("kind") == "mode" and r.get("action") == "ask")
        return rows + [{"kind": "answer", "link": link, "answer": "pending"}]  # what the hook writes at the ask

    def test_the_hook_line_at_the_ask_reads_held(self):
        from as_agreed.hold import flag
        rows = self.pending(self.rows())
        for line in (flag(rows)[0], flag(rows, record=load("refused-95", "record"),
                                         binding=load("refused-95", "binding"))[0]):
            self.assertNotIn("changed and not held", line)
            self.assertIn("1 held", line)

    def test_an_allowed_ask_reads_changed(self):
        from as_agreed.hold import flag
        rows = self.rows()
        link = next(r["link"] for r in rows if r.get("kind") == "mode" and r.get("action") == "ask")
        line = flag(self.pending(rows) + [{"kind": "answer", "link": link, "answer": "yes"}])[0]
        self.assertIn("1 changed and not held", line)

    def test_a_ledger_with_no_answer_row_reads_as_before(self):
        # review round 2, case (e): a ledger written before 0.4.0 holds no answer row; nothing reads it held
        from as_agreed.hold import flag
        self.assertIn("1 changed and not held", flag(self.rows())[0])


if __name__ == "__main__":
    unittest.main()
