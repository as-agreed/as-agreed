"""ASAG-370: every Board render ends with a "Your move" block (his words, 2026-12-05, ASAG-366: "I'm confused with
what should I (as a user) should do next?").

The block derives from the stored state only (the run's ledger, the record, the binding) and answers the three
questions the person has, in business words:

- What this means — one plain line on the current state;
- What waits on you — the held terms, each with why it matters, or the words "Nothing waits on you";
- What to type next — the exact words that resolve it, sourced from the record/binding state, never invented, and
  the resolution the words trigger is one the agent performs, never a hand-edit of a machine file.

The card's five counterexamples, one class each (CE1 to CE5):

1. a board with held terms names, for each: the term in business words, why it matters for the order, and the exact
   words to type to resolve it — the resolution must be an act the agent performs, never a hand-edit of a machine
   file (live-like: the same hook run the Board button feeds, a held amount);
2. a board with nothing waiting on the person says "Nothing waits on you" — the move block never just vanishes or
   stays ambiguous (a kept task, and a board with no checked step at all);
3. a board for an order still running says what is running and what comes next, so "no move" never reads as
   "stalled" (a term passed on in a brief, no result yet);
4. the move text tracks state: after a term resolves and the board regenerates, the old move is gone or changed —
   a stale move is a defect (live-like: the held amount, then the step run again with the agreed value);
5. a stale board's move block shows the as-of time, so a stale move is tellable at a glance.
"""
import contextlib
import datetime
import html.parser
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band  # noqa: E402
from as_agreed.hook import main as hook  # noqa: E402

ORDER = ("invented: Write the November invoice for 4,800 euros, due by 2026-12-20, to invoice.json in this folder. "
         "It is an invented example.")
CRITERION = "every party in invoice.json is made up"
RECORD = {"order": ORDER, "confirmed_by": "the person", "commitments": [{
    "commitment_id": "november-invoice", "act": "write the November invoice to invoice.json in this folder",
    "obligor": "main-agent", "obligee": "person", "modality": "MUST",
    "limit": {"amount": {"in": [4800], "unit": "EUR"}, "due_date": {"until": "2026-12-20"},
              "billing_month": {"in": ["November"]}},
    "acceptance_criteria": [{"text": CRITERION, "verification": "human_judged"}],
    "carried_by": {"limit.amount": "amount", "limit.due_date": "due_date", "limit.billing_month": "billing_month"}}]}
BINDING = {"steps": [{"tool": "Write", "path": "*/invoice.json", "json": "content",
                      "binding": {"serves": ["november-invoice"], "kind": "takes_effect", "author": "agent"}}]}


class _Text(html.parser.HTMLParser):
    """The page's visible text, one node per item; script and style left out."""

    def __init__(self):
        super().__init__()
        self.skip, self.out = 0, []

    def handle_starttag(self, tag, attrs):
        self.skip += tag in ("script", "style")

    def handle_endtag(self, tag):
        self.skip -= tag in ("script", "style")

    def handle_data(self, data):
        if not self.skip and data.strip():
            self.out.append(" ".join(data.split()))


def visible(page):
    p = _Text()
    p.feed(page)
    return p.out


def move_html(page):
    """The page's Your-move block, heading included; None when the page has none."""
    m = re.search(r'<h2 class="move">Your move</h2>\n<div class="card move".*?</div>', page, re.S)
    return m.group(0) if m else None


def move_text(page):
    return "\n".join(visible(move_html(page) or ""))


class _Invoice(unittest.TestCase):
    """A live-like run, the way the Board button feeds it: the hook checks one Write, then `band --board-temp`
    builds the page from the session's ledger."""

    AMOUNT, MODE = 4800, "watch"

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="asag370-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        for name, body in (("record.json", rec), ("binding.json", BINDING), ("mode.json", {"mode": self.MODE})):
            with open(os.path.join(a, name), "w", encoding="utf-8") as f:
                json.dump(body, f)

    def write_invoice(self, amount, use_id="t1"):
        a = os.path.join(self.dir, ".as-agreed")
        invoice = {"note": "Invented example; every party is made up.", "billing_month": "November",
                   "amount": amount, "currency": "EUR", "due_date": "2026-12-20",
                   "seller": {"name": "Example Studio (made up)"}, "buyer": {"name": "Example Client (made up)"}}
        ev = {"session_id": "s", "cwd": self.dir, "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_use_id": use_id, "tool_input": {"file_path": os.path.join(self.dir, "invoice.json"),
                                                    "content": json.dumps(invoice, indent=1)}}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            hook(json.dumps(ev))
        return os.path.join(a, "runs", "s", "ledger.jsonl")

    def board_for(self, ledger):
        out = subprocess.run([sys.executable, "-m", "as_agreed", "band", ledger, "--board-temp"],
                             cwd=str(ROOT / "src"), capture_output=True, text=True, check=True)
        path = json.loads(out.stdout)["board"]
        self.addCleanup(os.unlink, path)
        with open(path, encoding="utf-8") as f:
            return f.read()


class HeldNamesTheWords(_Invoice):
    """CE1: the held term named in business words, why it matters, and the exact words to type — an act the agent
    performs, never a hand-edit of a machine file; the words sourced from the record, never invented."""

    AMOUNT, MODE = 5000, "proactive"

    def setUp(self):
        super().setUp()
        self.ledger = self.write_invoice(self.AMOUNT)
        self.page = self.board_for(self.ledger)
        self.block = move_text(self.page)

    def test_the_move_block_is_on_the_page(self):
        self.assertIn("Your move", self.page)
        self.assertIn("What this means", self.block)
        self.assertIn("What waits on you", self.block)
        self.assertIn("What to type next", self.block)

    def test_the_held_term_is_named_in_business_words(self):
        self.assertIn("amount", self.block)
        self.assertIn("4,800 EUR", self.block)  # the agreed value, from the record
        self.assertIn("5000 (call 1)", self.block)  # what the step brought, at its call (ASAG-427 move lines)
        self.assertNotIn("november-invoice", self.block)  # no record id
        self.assertNotIn("limit.amount", self.block)  # no field path

    def test_why_it_matters_is_said(self):
        self.assertIn("stopped before the change took effect", self.block)
        self.assertIn("nothing wrong went through", self.block.lower())

    def test_the_words_to_type_are_exact_and_an_agent_act(self):
        # one step in this task, so it is "the step", as the Board's own words number it (ASAG-350)
        self.assertIn('say: "run the step again with the agreed value (4,800 EUR)"', self.block)
        self.assertIn('say: "amount: the new value (5000 (call 1)) is right — agree it and update the record"',
                      self.block)

    def test_no_hand_edit_of_a_machine_file(self):
        for word in ("record.json", "binding.json", "ledger.json", "edit the file"):
            self.assertNotIn(word, self.block)


class NothingWaitingSaysSo(unittest.TestCase):
    """CE2: nothing waiting on the person reads "Nothing waits on you"; the block never vanishes, on a kept task
    and on a board with no checked step at all."""

    def test_a_kept_task_says_nothing_waits(self):
        # ASAG-427: a value keeps only when code or a meter measured it — this row is a code check's result
        rows = [{"kind": "commitment", "commitment_id": "pay-1", "act": "pay the first invoice", "modality": "MUST",
                 "limit": {"amount": {"max": 100, "unit": "EUR"}}},
                {"kind": "verdict", "link": "Write#1@1", "unit": "pay-1", "unit_kind": "commitment", "must": True,
                 "field": "limit.amount", "tier": 1, "status": "PRESERVED", "drift_class": "PRESERVED",
                 "arrived": "90", "reason": "inside the bound: at most 100 EUR", "state": "as_delivered",
                 "evidence_grade": "tool result"}]
        block = move_text(band.board_html(rows))
        self.assertIn("Your move", block)
        self.assertIn("Nothing waits on you", block)

    def test_a_board_with_no_checked_step_still_has_the_block(self):
        block = move_text(band.board_html([]))
        self.assertIn("Your move", block)
        self.assertIn("Nothing waits on you", block)
        self.assertIn("What to type next", block)


class StillRunningReadsAsRunning(unittest.TestCase):
    """CE3: an order still running says what is running and what comes next; "no move" never reads as "stalled"."""

    ROWS = [{"kind": "commitment", "commitment_id": "pay-1", "act": "pay the first invoice", "modality": "MUST",
             "limit": {"amount": {"max": 100, "unit": "EUR"}}},
            {"kind": "verdict", "link": "Task#1@1", "unit": "pay-1", "unit_kind": "commitment", "must": True,
             "field": "limit.amount", "tier": 1, "status": "PRESERVED", "drift_class": "RESTATED",
             "arrived": "at most 100 EUR", "reason": "the brief carries it", "state": "as_briefed"}]

    def test_the_block_says_what_is_running_and_what_comes_next(self):
        block = move_text(band.board_html(self.ROWS))
        self.assertIn("Your move", block)
        self.assertIn("still going", block.lower())
        self.assertIn("Nothing waits on you", block)
        self.assertIn("What to type next", block)
        self.assertIn("next step", block.lower())
        self.assertNotIn("stalled", block.lower())

    def test_a_held_task_with_work_still_going_says_both(self):
        rows = [self.ROWS[0],
                dict(self.ROWS[1], commitment_id="pay-1", unit="pay-1", link="Write#1@1", state="as_delivered",
                     arrived="500", reason="over the bound", status="CHANGED", drift_class="WIDENED"),
                {"kind": "commitment", "commitment_id": "pay-2", "act": "pay the second invoice",
                 "modality": "MUST", "limit": {"amount": {"max": 200, "unit": "EUR"}}},
                dict(self.ROWS[1], commitment_id="pay-2", unit="pay-2", link="Task#1@1",
                     drift_class="RESTATED", state="as_briefed", reason="the brief carries it"),
                {"kind": "hold", "link": "Write#1@1", "passed": False, "policy": {"on_loss": "hold"}}]
        block = move_text(band.board_html(rows))
        self.assertIn("still going", block.lower())
        self.assertIn("amount", block)  # the held term still named
        self.assertIn('say: "run step 1 again', block)


class MoveTracksState(_Invoice):
    """CE4: after the held term resolves and the board regenerates, the old move is gone — a stale move is a
    defect. Live-like: the step run again with the agreed value, the way the person's pasted words ask."""

    AMOUNT, MODE = 5000, "proactive"

    def test_the_old_move_is_gone_after_the_resolution(self):
        ledger = self.write_invoice(self.AMOUNT, use_id="t1")
        before = self.board_for(ledger)
        self.assertIn('say: "run the step again with the agreed value (4,800 EUR)"', move_text(before))
        # the person's words, performed by the agent: the step runs again with the agreed 4,800 EUR
        self.write_invoice(4800, use_id="t2")
        after = self.board_for(ledger)
        after_block = move_text(after)
        self.assertNotIn('say: "run the step again with the agreed value', after_block)
        self.assertNotIn("stopped before the change took effect", after_block)
        # the amount resolved; the move now names the one term that still waits for the person's read — the
        # compared three are said so (ASAG-544 C1), only the unmeasured one keeps "no check measured"
        self.assertIn("No check measured 1 of 4 checked terms", after_block)
        self.assertIn("Code compared the other 3 at every step", after_block)
        self.assertIn('say: "I read every party in invoice.json is made up', after_block)


class StaleMoveIsTellable(unittest.TestCase):
    """CE5: the move block shows the as-of time, so a stale move is tellable at a glance (pairs with ASAG-369)."""

    ROWS = [{"kind": "commitment", "commitment_id": "pay-1", "act": "pay the first invoice", "modality": "MUST",
             "limit": {"amount": {"max": 100, "unit": "EUR"}}},
            {"kind": "verdict", "link": "Write#1@1", "unit": "pay-1", "unit_kind": "commitment", "must": True,
             "field": "limit.amount", "tier": 1, "status": "PRESERVED", "drift_class": "PRESERVED",
             "arrived": "90", "reason": "inside the bound: at most 100 EUR", "state": "as_delivered"}]

    def test_the_move_block_carries_the_as_of_time(self):
        page = band.board_html(self.ROWS, now="2026-12-05 10:00 UTC")
        block = move_html(page)
        self.assertIsNotNone(block)
        self.assertIn("2026-12-05 10:00 UTC", block)


if __name__ == "__main__":
    unittest.main()
