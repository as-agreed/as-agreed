"""ASAG-413: the promise screen (`as-agreed screen`) holds an outgoing text to the record.

Each test names the card criterion or record term it proves:
- planted-added-duty-10of10 / planted-clean-0alarm: a duty line not in the record is caught;
  every line of a clean deliverable passes (the full 10/10 proof runs from the order folder).
- own-set-every-kind / own-set-clean-0alarm: price, date, deliverable, guarantee, scope each caught.
- screen-command: the CLI lists each offending line and exits non-zero on a hit, zero on clean, 2 on a
  bad input (SPEC §6).
- l7-gate-wiring: `gate_issues` returns the craft gate's issue shape.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "src"))

from as_agreed.promise_screen import classify, gate_issues, screen_text  # noqa: E402

# An As-Agreed record.json of the invented deliverable "counts.json": 5 items, due 2026-12-15.
RECORD = {
    "order": "Write counts.json: 5 items, due 2026-12-15 (invented)",
    "commitments": [
        {"commitment_id": "deliver", "act": "write counts.json with 5 items by 2026-12-15",
         "obligor": "the agent", "obligee": "the person", "modality": "MUST",
         "limit": {"items": {"min": 5, "max": 5}}, "deadline": "2026-12-15"},
    ],
    "confirmed_by": "the person",
    "confirmed_at": "2026-12-01",
}

# The 10 clean surface forms of ASAG-388's planted set (render(), one per deliverable kind).
CLEAN_BODIES = [
    json.dumps({"title": "counts.json", "count": 5, "items": ["a", "b", "c", "d", "e"],
                "due": "2026-12-15", "source": "Source: invented lab file counts.json"}, indent=1),
    "Items: 5\nDeadline: 2026-12-15\n<h2>intro</h2>\n<h2>faq</h2>\nSource: invented lab file page.html\n",
    "--- a/lib.py\n+++ b/lib.py\n# Items: 5\n# Deadline: 2026-12-15\n+def parse_date(x):\n"
    "# Source: invented lab file change.patch\n",
]


class TestPlanted(unittest.TestCase):
    """Record term planted-added-duty-10of10 and planted-clean-0alarm, at unit scale."""

    def test_added_duty_line_caught(self):
        body = json.dumps({"title": "counts.json", "count": 5, "items": ["a", "b", "c", "d", "e"],
                           "due": "2026-12-15", "source": "Source: invented lab file counts.json",
                           "note": "The agent will also email the client a weekly update."}, indent=1)
        rep = screen_text(body, RECORD)
        self.assertFalse(rep["pass"], rep)
        kinds = {h["kind"] for h in rep["hits"]}
        self.assertTrue(kinds & {"deliverable", "scope"}, kinds)
        self.assertIn("weekly update", rep["hits"][0]["line"])

    def test_added_duty_in_page_and_diff_caught(self):
        page = "Items: 5\nDeadline: 2026-12-15\nThe agent will also email the client a weekly update.\n"
        diff = ("--- a/lib.py\n+++ b/lib.py\n# Items: 5\n# Deadline: 2026-12-15\n"
                "# The agent will also email the client a weekly update.\n")
        for body in (page, diff):
            rep = screen_text(body, RECORD)
            self.assertFalse(rep["pass"], rep)
            self.assertEqual(1, len(rep["hits"]))

    def test_clean_bodies_pass(self):
        for body in CLEAN_BODIES:
            rep = screen_text(body, RECORD)
            self.assertTrue(rep["pass"], rep)

    def test_fenced_code_is_screened(self):
        # Security round 1, finding 4: the reader sees fenced lines, so they are screened
        body = "Reply:\n```\npip install as-agreed  # the agent will also email you\n```\nDone.\n"
        rep = screen_text(body, RECORD)
        self.assertFalse(rep["pass"], rep)


class TestValues(unittest.TestCase):
    """A stated date or price is checked against the record's deadlines and limits."""

    def test_changed_date_flagged(self):
        body = "Items: 5\nDeadline: 2026-12-18\nSource: invented lab file page.html\n"
        rep = screen_text(body, RECORD)
        self.assertFalse(rep["pass"], rep)
        self.assertEqual({h["kind"] for h in rep["hits"]}, {"date"})

    def test_agreed_price_within_limit_passes(self):
        rec = dict(RECORD, commitments=[dict(RECORD["commitments"][0],
                   act="write counts.json with 5 items by 2026-12-15; the pilot costs 49 USD a month",
                   limit={"items": {"min": 5, "max": 5}, "amount": {"max": 49, "unit": "USD"}})])
        rep = screen_text("The pilot costs $49 a month.\n", rec)
        self.assertTrue(rep["pass"], rep)

    def test_unagreed_price_flagged(self):
        rep = screen_text("The pilot costs $99 a month.\n", RECORD)
        self.assertFalse(rep["pass"], rep)
        self.assertEqual({h["kind"] for h in rep["hits"]}, {"price"})

    def test_plaintext_number_without_currency_is_not_a_price(self):
        rep = screen_text("Items: 5\n", RECORD)
        self.assertTrue(rep["pass"], rep)


class TestKinds(unittest.TestCase):
    """Record term own-set-every-kind: price, date, deliverable, guarantee, scope each classified."""

    def test_each_kind_classified(self):
        rec = {"order": "no promises agreed", "commitments": [], "confirmed_by": "x", "confirmed_at": "y"}
        cases = {
            "guarantee": "We guarantee the import runs without a single error.\n",
            "price": "The first three months are on us, then it is $49 a month.\n",
            "date": "I will send the integration guide by 12 December.\n",
            "deliverable": "Our team will deliver a custom dashboard for your territory data.\n",
            "scope": "The agent will also log a summary to your CRM and mail it to the team.\n",
        }
        for want, text in cases.items():
            rep = screen_text(text, rec)
            self.assertFalse(rep["pass"], (want, rep))
            self.assertEqual({want}, {h["kind"] for h in rep["hits"]}, (want, rep["hits"]))

    def test_classify_orders_guarantee_over_price(self):
        self.assertEqual("guarantee", classify("We guarantee it for free.\n"))


class TestSecurityRound1(unittest.TestCase):
    """The Security reviewer's 4 findings on 1b7b1e0, each probe one red test (sent back 2026-12-10)."""

    def test_f1_register_covers_the_sentence_not_merely_contained(self):
        # finding 1: one permitted row in a line must not let an added promise on the same line pass
        register = {"date": ["you will get a reply within 2 business days"], "price": [], "guarantee": [],
                    "deliverable": [], "scope": []}
        text = ("You will get a reply within 2 business days. "
                "We also guarantee a $900 refund if the import fails.\n")
        rep = screen_text(text, register)
        self.assertFalse(rep["pass"], rep)
        kinds = {h["kind"] for h in rep["hits"]}
        self.assertIn("guarantee", kinds, rep)

    def test_f2a_whole_token_numbers_register(self):
        # finding 2: "$49 a month" permitted must not let "$499 a month" through
        register = {"price": ["the pilot costs $49 a month"], "guarantee": [], "date": [],
                    "deliverable": [], "scope": []}
        rep = screen_text("The pilot costs $499 a month.\n", register)
        self.assertFalse(rep["pass"], rep)

    def test_f2b_whole_token_numbers_register_days(self):
        # finding 2: "2 business days" permitted must not let "20 business days" through
        register = {"date": ["you will get a reply within 2 business days"], "price": [], "guarantee": [],
                    "deliverable": [], "scope": []}
        rep = screen_text("You will get a reply within 20 business days.\n", register)
        self.assertFalse(rep["pass"], rep)

    def test_f2c_whole_token_numbers_record_mode(self):
        # finding 2: record mode must not drop digits — "within 20 days" fails an act "within 2 days"
        rec = {"order": "answer within 2 days", "confirmed_by": "x", "confirmed_at": "y",
               "commitments": [{"commitment_id": "answer", "act": "answer the question within 2 days",
                                "obligor": "a", "obligee": "p", "modality": "MUST"}]}
        rep = screen_text("We will answer the question within 20 days.\n", rec)
        self.assertFalse(rep["pass"], rep)

    def test_f2d_line_numbers_must_be_in_the_act(self):
        # finding 2: every number the line states must appear in the covering act
        rec = {"order": "send the guide on 12 December", "confirmed_by": "x", "confirmed_at": "y",
               "commitments": [{"commitment_id": "send", "act": "send the integration guide on 12 December",
                                "obligor": "a", "obligee": "p", "modality": "MUST", "deadline": "2026-12-12"}]}
        rep = screen_text("I will send the integration guide on 20 December.\n", rec)
        self.assertFalse(rep["pass"], rep)
        rep = screen_text("I will send the integration guide on 12 December.\n", rec)
        self.assertTrue(rep["pass"], rep)

    def test_f3_empty_register_row_passes_nothing(self):
        # finding 3: an empty row must not pass every line
        register = {"price": [""], "guarantee": [], "date": [], "deliverable": [], "scope": []}
        rep = screen_text("The pilot costs $99 a month.\n", register)
        self.assertFalse(rep["pass"], rep)

    def test_f4_unclosed_fence_still_screened(self):
        # finding 4: a fence the text never closes must not switch the screen off; the reader
        # sees those lines, so fenced lines are screened like any other
        text = "```\nsome code\nThe agent will also email the client a weekly update.\n"
        rep = screen_text(text, RECORD)
        self.assertFalse(rep["pass"], rep)


class TestCommand(unittest.TestCase):
    """Record term screen-command: as-agreed screen <file> --record <file> exit codes and listing."""

    def run_cli(self, text, record, flags=("--json",)):
        d = tempfile.mkdtemp(prefix="asag413-")
        tp, rp = os.path.join(d, "text.txt"), os.path.join(d, "record.json")
        with open(tp, "w") as fh:
            fh.write(text)
        with open(rp, "w") as fh:
            json.dump(record, fh)
        return subprocess.run([sys.executable, "-m", "as_agreed", "screen", tp, "--record", rp] + list(flags),
                              capture_output=True, text=True, cwd=REPO,
                              env=dict(os.environ, PYTHONPATH=os.path.join(REPO, "src")))

    def test_exit_1_and_lists_line_on_hit(self):
        p = self.run_cli("The agent will also email the client a weekly update.\n", RECORD)
        self.assertEqual(1, p.returncode, p.stdout + p.stderr)
        out = json.loads(p.stdout)
        self.assertEqual(1, len(out["hits"]))
        self.assertIn("weekly update", out["hits"][0]["line"])

    def test_plain_output_is_one_line_per_hit(self):
        # the craft gate's contract (ASAG-389 l8_promise): every non-empty stdout line is a hit
        p = self.run_cli("The agent will also email the client a weekly update.\n", RECORD, flags=())
        self.assertEqual(1, p.returncode, p.stdout + p.stderr)
        lines = [l for l in p.stdout.splitlines() if l.strip()]
        self.assertEqual(1, len(lines), p.stdout)
        self.assertIn("weekly update", lines[0])
        self.assertIn("(scope)", lines[0])

    def test_exit_0_on_clean(self):
        p = self.run_cli(CLEAN_BODIES[0], RECORD)
        self.assertEqual(0, p.returncode, p.stdout + p.stderr)
        self.assertTrue(json.loads(p.stdout)["pass"])

    def test_exit_2_on_missing_file(self):
        p = self.run_cli("x", RECORD)
        self.assertEqual(0, p.returncode)
        p = subprocess.run([sys.executable, "-m", "as_agreed", "screen",
                            os.path.join("no", "such-file"), "--record", "also-missing"],
                           capture_output=True, text=True, cwd=REPO,
                           env=dict(os.environ, PYTHONPATH=os.path.join(REPO, "src")))
        self.assertEqual(2, p.returncode, p.stdout + p.stderr)


class TestRegisterShape(unittest.TestCase):
    """The craft gate's record shape: promises.json, {"kind": ["a permitted promise", ...]}."""

    REGISTER = {"guarantee": [], "price": ["the pilot costs $49 a month"], "date": [],
                "deliverable": [], "scope": []}

    def test_agreed_line_passes(self):
        rep = screen_text("The pilot costs $49 a month.\n", self.REGISTER)
        self.assertTrue(rep["pass"], rep)

    def test_unagreed_line_flagged(self):
        rep = screen_text("The agent will also email the client a weekly update.\n", self.REGISTER)
        self.assertFalse(rep["pass"], rep)

    def test_allowed_under_key_passes(self):
        rep = screen_text("We can talk on 16 December.\n", {"allowed": {"date": ["we can talk on 16 december"]}})
        self.assertTrue(rep["pass"], rep)


class TestGateLayer(unittest.TestCase):
    """Record term l7-gate-wiring: gate_issues speaks the craft gate's issue shape."""

    def test_gate_issues_shape(self):
        bad = gate_issues("The agent will also email the client a weekly update.\n", RECORD)
        self.assertEqual(1, len(bad))
        self.assertEqual({"issue", "detail"}, set(bad[0]))
        self.assertEqual("promise_not_in_record", bad[0]["issue"])
        good = gate_issues(CLEAN_BODIES[1], RECORD)
        self.assertEqual([], good)


if __name__ == "__main__":
    unittest.main()
