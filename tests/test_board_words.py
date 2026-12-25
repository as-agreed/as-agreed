"""ASAG-350: the Board in words a newcomer reads in ten seconds (from the one-minute check of 0.3.7).

An invented order (an invoice of 4,800 EUR, due by 2026-12-20, for November, every party made up) is confirmed as
the other hook tests confirm it, one Write of invoice.json goes through the hook, and the Board page is built the way
the band's button builds it: `python3 -m as_agreed band <ledger> --board-temp`. The page's visible text then:

a. labels no term by a 12-hex hash: a criterion is named by its own words;
b. carries no internal words ("output key");
c. states a single agreed value as the value ("4,800 EUR"), never "one of 4800";
d. names the term that waits for the person's read in its lead, never "Board shows which";
e. labels nodes in words: no record id, no "Hand-off 1" for a task of one step;
f. opens with one sentence that says what the page is for;
h. on a held task, no band reads "changed or lost".
Words and labels only: since 0.4.0 (ASAG-427) the counts themselves moved — a value only the agent's own delivery
states no longer keeps, so a self-reported invoice reads unchecked, and the band and lead say what waits.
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


class _Invoice(unittest.TestCase):
    AMOUNT, MODE = 4800, "watch"

    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="asag350-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        rec = dict(RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        for name, body in (("record.json", rec), ("binding.json", BINDING), ("mode.json", {"mode": self.MODE})):
            with open(os.path.join(a, name), "w", encoding="utf-8") as f:
                json.dump(body, f)
        invoice = {"note": "Invented example; every party is made up.", "billing_month": "November",
                   "amount": self.AMOUNT, "currency": "EUR", "due_date": "2026-12-20",
                   "seller": {"name": "Example Studio (made up)"}, "buyer": {"name": "Example Client (made up)"}}
        ev = {"session_id": "s", "cwd": self.dir, "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_use_id": "t1", "tool_input": {"file_path": os.path.join(self.dir, "invoice.json"),
                                                  "content": json.dumps(invoice, indent=1)}}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            hook(json.dumps(ev))
        self.ledger = os.path.join(a, "runs", "s", "ledger.jsonl")
        out = subprocess.run([sys.executable, "-m", "as_agreed", "band", self.ledger, "--board-temp"],
                             cwd=str(ROOT / "src"), capture_output=True, text=True, check=True)
        self.state = json.loads(out.stdout)
        with open(self.state["board"], encoding="utf-8") as f:
            self.page = f.read()
        os.unlink(self.state["board"])
        self.text = visible(self.page)
        self.joined = "\n".join(self.text)


class KeptButOneWaits(_Invoice):
    def test_the_counts_are_unchanged(self):
        # 0.4.0 ASAG-427: every value here is the agent's own words, so nothing keeps; all four read unchecked
        self.assertEqual(self.state["labels"], ["Watching 4 agreed terms", "held 0", "unchecked 4"])

    def test_d_the_band_names_the_term_that_waits(self):
        self.assertEqual(self.state["why"], "4 terms wait for your read; the first: amount")

    def test_a_no_term_is_labelled_by_a_hash(self):
        self.assertIsNone(re.search(r"\b[0-9a-f]{12}\b", self.joined), self.joined)
        self.assertNotIn("proof:", self.joined)
        self.assertIn(CRITERION, self.joined)

    def test_b_no_internal_words(self):
        self.assertNotIn("output key", self.joined.lower())
        self.assertNotIn("this field", self.joined.lower())

    def test_c_a_single_agreed_value_reads_as_the_value(self):
        self.assertNotIn("one of", self.joined)
        self.assertIn("4,800 EUR", self.text)
        self.assertIn("November", self.text)

    def test_d_the_lead_names_the_term_that_waits(self):
        self.assertNotIn("Board shows which", self.joined)
        lead = re.search(r'<p class="lead">(.*?)</p>', self.page, re.S).group(1)
        self.assertIn(CRITERION, lead)
        # ASAG-544 (C1): the compared terms are said so; only the unmeasured one keeps "no check measured"
        self.assertIn("your read settles them", lead.lower())
        self.assertIn("no check measured", lead.lower())

    def test_e_no_record_id_and_no_hand_off_for_one_step(self):
        self.assertNotIn("november-invoice", self.joined)
        self.assertNotIn("Hand-off", self.joined)

    def test_f_a_first_sentence_says_what_the_page_is_for(self):
        i = self.text.index("Did what you agreed arrive?")
        self.assertTrue(self.text[i + 1].startswith("This page compares what you asked your agent for"),
                        self.text[i + 1])

    def test_h_no_changed_or_lost_on_a_kept_task(self):
        self.assertNotIn("changed or lost", self.joined)


class Held(_Invoice):
    AMOUNT, MODE = 5000, "proactive"

    def test_the_counts_are_unchanged(self):
        # 0.4.0 ASAG-427: the held amount is a real loss; the other three values are self-reported, so unchecked 3
        self.assertEqual(self.state["labels"],
                         ["Held 1 of 4 — the steps stopped before they took effect; nothing needed from you",
                          "unchecked 3"])

    def test_h_no_band_reads_changed_or_lost(self):
        self.assertNotIn("changed or lost", self.joined)
        self.assertNotIn("changed or lost", " ".join(self.state["labels"]) + self.state["why"])
        self.assertIn("did not match what was agreed", self.joined)
        self.assertEqual(self.state["why"], "Held — I'm fixing it; nothing needed from you: amount: 5000 where 4800 EUR was agreed")  # e: no record id; ASAG-371: a hold being fixed says so

    def test_the_held_term_is_named_in_words(self):
        lead = re.search(r'<p class="lead">(.*?)</p>', self.page, re.S).group(1)
        self.assertIn("amount", lead)
        self.assertNotIn("limit:", lead)


class TwoAgreements(unittest.TestCase):
    """With two agreements, each term says which agreement it belongs to, by its act, not its id; steps are numbered."""

    def test_terms_carry_the_act_and_steps_are_numbered(self):
        rows = []
        for n, (cid, act) in enumerate((("pay-1", "pay the first invoice"), ("pay-2", "pay the second invoice"))):
            rows.append({"kind": "commitment", "commitment_id": cid, "act": act, "modality": "MUST",
                         "limit": {"amount": {"max": 100, "unit": "EUR"}}})
            for link in ("Write#1@1", "Write#2@1"):
                rows.append({"kind": "verdict", "link": link, "unit": cid, "unit_kind": "commitment", "must": True,
                             "field": "limit.amount", "tier": 1, "status": "PRESERVED", "arrived": "90",
                             "reason": "inside the bound: at most 100 EUR"})
        text = "\n".join(visible(band.board_html(rows)))
        self.assertIn("Pay the first invoice", text)
        self.assertNotIn("pay-1", text)
        self.assertIn("Step 2", text)
        self.assertNotIn("Hand-off", text)


class AgreedWords(unittest.TestCase):
    def test_single_values_read_as_the_value(self):
        self.assertEqual(band._agreed({"in": [4800], "unit": "EUR"}), "4,800 EUR")
        self.assertEqual(band._agreed({"in": ["November"]}), "November")
        self.assertEqual(band._agreed({"until": "2026-12-20"}), "on or before 2026-12-20")

    def test_several_values_still_read_as_a_choice(self):
        self.assertEqual(band._agreed({"in": ["EUR", "USD"]}), "one of EUR, USD")
        self.assertEqual(band._agreed({"max": 18400, "unit": "USD"}), "at most 18,400 USD")

    def test_a_reason_with_a_single_choice_reads_as_the_value(self):
        self.assertEqual(band._plain("5000 where one of 4800 EUR was agreed"), "5000 where 4800 EUR was agreed")
        self.assertEqual(band._plain("inside the bound: one of November"), "inside the bound: November")
        self.assertEqual(band._plain("x where one of EUR, USD was agreed"), "x where one of EUR, USD was agreed")
        self.assertEqual(band._plain("no output key carries this field"),
                         "no step's output names it, so code could not decide it")


if __name__ == "__main__":
    unittest.main()
