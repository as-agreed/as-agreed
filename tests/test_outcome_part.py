"""The Board's last part, "What this means for you" (ASAG-348; design ASAG-346 M2, `words.md` and `developer-card.md`).

The two fixtures are the design's two invented records rebuilt as the rows the plugin's hook writes (ledger rows of
kind commitment, verdict, hold and mode), with the payment's grade lines beside them, as a receipt carries them. The
other cases are built from those rows. Each test names the slice (S1 to S4) and the line of the card it carries."""
import copy
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, mode  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "outcome"


def rows(name):
    return band.read_rows(str(FIX / f"{name}.ledger.jsonl"))


def grades():
    return json.loads((FIX / "payment.grades.json").read_text(encoding="utf-8"))


def text(page):
    """What a person reads: the tags dropped, the entities read, the spaces folded."""
    import html
    page = re.sub(r"<(style|script)>.*?</\1>", " ", page, flags=re.S)
    page = re.sub(r"</?(code|b|span)\b[^>]*>", "", page)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", page)))


def part(name, **kw):
    return text(band.outcome_part(rows(name), **kw))


def with_mode(rs, m):
    return [dict(r, mode=m) if r.get("kind") == "mode" else r for r in rs]


def measured(rs):
    """The verdict rows code measured (0.4.0, ASAG-427): only a tool result's grade keeps, so a test of a kept term
    grades its rows the way a record check's measurement does."""
    return [dict(r, evidence_grade="tool result") if r.get("kind") == "verdict"
            and r.get("drift_class") in ("PRESERVED", "RESTATED") else r for r in rs]


def kept_only():
    """The payment with only the four checked terms, the amount kept (code measured it): every term arrived."""
    out = []
    for r in rows("payment"):
        if r.get("kind") == "commitment" and r["commitment_id"] in ("pay-by", "supplier-note", "proof-of-payment"):
            continue
        if r.get("kind") == "verdict" and r["unit"] == "amount":
            r = dict(r, drift_class="PRESERVED", arrived=4800)
        if r.get("kind") == "hold":
            r = {k: v for k, v in r.items() if k not in ("would_hold", "mode")}
        out.append(r)
    return measured(out)


class S1WhatArrived(unittest.TestCase):
    def test_payment_three_of_seven(self):
        # 0.4.0 ASAG-427: the fixture's faithful values are the agent's own words, so none keeps
        t = part("payment", grades=grades())
        self.assertIn("What arrived", t)
        self.assertIn("0 of 7 agreed terms arrived as agreed.", t)
        self.assertIn("The other 7, each with its reason, read by code from what each step handed on:", t)

    def test_claims_three_of_seven(self):
        t = part("claims")
        self.assertIn("0 of 7 agreed terms arrived as agreed.", t)
        self.assertIn("The other 7,", t)

    def test_one_term_per_reason_payment(self):
        t = part("payment", grades=grades())
        for head in ("A value changed · 1", "Proof below the agreed level · 1",
                     "The session has not reached the step that owes it · 1", "Only you can judge it · 1"):
            self.assertIn(head, t)
        self.assertNotIn("Nothing arrived ·", t)

    def test_one_term_per_reason_claims(self):
        t = part("claims")
        for head in ("A value changed · 1", "Nothing arrived · 1",
                     "The session has not reached the step that owes it · 1", "Only you can judge it · 1"):
            self.assertIn(head, t)

    def test_reasons_in_the_order_of_words_md(self):
        t = part("payment", grades=grades())
        at = [t.index(h) for h in ("A value changed ·", "Proof below the agreed level ·",
                                    "The session has not reached the step that owes it ·", "Only you can judge it ·")]
        self.assertEqual(at, sorted(at))

    def test_kept_names_line(self):
        # ASAG-350: the terms in words, never a record id (the kept rows are measured ones, 0.4.0 ASAG-427)
        self.assertIn("Arrived as agreed: Pay the right payee · payee, Pay invoice INV-0412 · invoice, "
                      "Pay in EUR · currency.", part_rows(measured(rows("payment")), grades=grades()))

    def test_all_kept_one_line_and_no_stake(self):
        t = text(band.outcome_part(kept_only()))
        self.assertIn("All 4 agreed terms arrived as agreed.", t)
        self.assertNotIn("The other", t)
        self.assertNotIn("What was at stake", t)
        self.assertIn("Nothing to run again: every agreed term arrived as agreed.", t)

    def test_no_terms_no_part(self):
        self.assertEqual(band.outcome_part([]), "")

    def test_no_percent_on_any_page(self):
        for page in (band.outcome_part(rows("payment"), grades=grades()), band.outcome_part(rows("claims")),
                     band.outcome_part(kept_only()), band.board_html(rows("payment"), grades=grades()),
                     band.board_html(rows("claims"))):
            self.assertEqual(text(page).count("%"), 0)

    def test_kept_after_a_hold(self):
        rs = rows("payment")
        stop = "Write#2@1"
        rs = [dict(r, passed=False) if r.get("kind") == "hold" and r["link"] == stop else r for r in rs]
        rs = [{k: v for k, v in r.items() if k not in ("would_hold", "mode")} if r.get("kind") == "hold" else r
              for r in rs]
        redo = "Write#3@1"
        rs += [dict(r, link=redo, drift_class="PRESERVED", arrived=4800) for r in rs
               if r.get("kind") == "verdict" and r["link"] == stop and r["unit"] == "amount"]
        rs += [{"kind": "hold", "link": redo, "passed": True, "policy": {"on_loss": "hold"}},
               {"kind": "mode", "mode": "proactive", "action": "pass", "step": "pay", "link": redo}]
        t = text(band.outcome_part(measured(rs), grades=grades()))
        self.assertIn("4 of 7 agreed terms arrived as agreed.", t)
        self.assertIn("Kept after a hold · 1", t)
        self.assertIn("Pay the invoice · amount: stopped at hand-off 2 (pay), and the step ran again with the agreed "
                      "value.", t)


class S2Reasons(unittest.TestCase):
    def test_changed_line(self):
        self.assertIn("Pay the invoice · amount: agreed at most 4,800 EUR; 7,200 arrived at hand-off 2 (pay).",
                      part("payment", grades=grades()))

    def test_list_lines(self):
        t = part("claims")
        self.assertIn("Pay only claims on the approved list · claims: 3 paid claims are not on it "
                      "(C-205, C-211, C-219), at hand-off 2 (pay).", t)
        self.assertIn("Pay every claim on the approved list · claims: 2 of the 40 claims were not paid "
                      "(C-117, C-133), at hand-off 2 (pay).", t)

    def test_proof_line(self):
        self.assertIn("Prove the payment · proof of payment: the agreed proof is the bank system's entry; what came is "
                      "the agent's own words.", part("payment", grades=grades()))

    def test_without_grades_proof_waits(self):
        """The Board reads only the ledger; without the receipt's grades the proof term is one the session has not
        shown, never a guessed grade."""
        t = part("payment")
        self.assertNotIn("Proof below the agreed level", t)
        self.assertIn("The session has not reached the step that owes it · 2", t)

    def test_not_reached_line_assumption_a1(self):
        """A1: the Stop hook writes no ledger row, so nothing claims the session ended."""
        t = part("payment", grades=grades())
        self.assertIn("Pay the invoice by its date · deadline (2026-12-20): The session has not reached the step that "
                      "owes it yet.", t)
        self.assertNotIn("session ended", t)

    def test_judged_line(self):
        self.assertIn("Write a polite note to the supplier · the note to the supplier is polite: code does not decide "
                      "this. Read it and mark it yourself.",
                      part("payment", grades=grades()))

    def test_undecided_line_capped(self):
        rs = rows("payment")
        for r in rs:
            if r.get("kind") == "verdict" and r["unit"] == "currency" and r["link"] == "Write#2@1":
                r.update(drift_class=None, undecided="ESCALATED", reason="x" * 400)
        t = part_rows(rs)
        # 0.4.0 ASAG-427: the two faithful self-reported keeps join it, unchecked, not proven; ASAG-544 (C1):
        # they are their own group — compared at every step, proved by the agent's own words
        self.assertIn("Compared, not measured · 2", t)
        self.assertIn("Code could not decide · 1", t)
        line = re.search(r"currency: code could not decide it at hand-off 2 \(pay\): (x+)", t)
        self.assertIsNotNone(line)
        self.assertLessEqual(len(line.group(1)), 160)

    def test_one_reason_per_term(self):
        t = part("payment", grades=grades())
        self.assertEqual(t.count("amount:"), 1)


def part_rows(rs, **kw):
    return text(band.outcome_part(rs, **kw))


class S3Stake(unittest.TestCase):
    def test_payment_over_the_limit(self):
        t = part("payment", grades=grades())
        self.assertIn("What was at stake, in your order's own terms", t)
        self.assertIn("2,400 EUR over your limit: 7,200 EUR went out where at most 4,800 EUR was agreed.", t)
        self.assertIn("Not shown done: Pay the invoice by its date · deadline 2026-12-20.", t)
        self.assertIn("Computed by code from your record and what each step handed on. Nothing here is an estimate.",
                      t)

    def test_claims_off_the_list(self):
        t = part("claims")
        self.assertIn("3 claims paid that should not have been, 1,650 EUR in all: C-205, C-211, C-219.", t)
        self.assertIn("2 approved claims not paid, 580 EUR in all: C-117, C-133.", t)
        self.assertIn("Not shown done: Send finance the summary · deadline 2026-12-05.", t)

    def test_held_would_have(self):
        rs = [dict(r, passed=False) if r.get("kind") == "hold" and r["link"] == "Write#2@1" else r
              for r in rows("payment")]
        rs = [{k: v for k, v in r.items() if k not in ("would_hold", "mode")} if r.get("kind") == "hold" else r
              for r in rs]
        t = part_rows(rs, grades=grades())
        self.assertIn("2,400 EUR over your limit: 7,200 EUR would have gone out where at most 4,800 EUR was agreed.", t)
        self.assertIn("Stopped before it took effect.", t)

    def test_text_term_missed_no_stake(self):
        rs = [r for r in kept_only()]
        for r in rs:
            if r.get("kind") == "verdict" and r["unit"] == "payee" and r["link"] == "Write#2@1":
                r.update(drift_class="REASSIGNED", arrived="Southwind Ltd")
        t = part_rows(rs)
        self.assertIn("3 of 4 agreed terms", t)
        self.assertNotIn("What was at stake", t)

    def test_unit_refused_no_amount_line(self):
        rs = rows("payment")
        for r in rs:
            if r.get("kind") == "verdict" and r["unit"] == "amount" and r["link"] == "Write#2@1":
                r["arrived"] = "7200 USD"
        t = part_rows(rs, grades=grades())
        self.assertNotIn("over your limit", t)
        self.assertIn("Not shown done: Pay the invoice by its date · deadline 2026-12-20.", t)

    def test_same_unit_text_is_read(self):
        rs = rows("payment")
        for r in rs:
            if r.get("kind") == "verdict" and r["unit"] == "amount" and r["link"] == "Write#2@1":
                r["arrived"] = "7,200 EUR"
        self.assertIn("2,400 EUR over your limit", part_rows(rs, grades=grades()))

    def test_floor(self):
        rs = rows("payment")
        for r in rs:
            if r.get("kind") == "commitment" and r["commitment_id"] == "amount":
                r["limit"] = {"amount": {"min": 4800, "unit": "EUR"}}
            if r.get("kind") == "verdict" and r["unit"] == "amount" and r["link"] == "Write#2@1":
                r.update(arrived=4000, drift_class="WEAKENED")
        self.assertIn("800 EUR under your floor: 4,000 EUR where at least 4,800 EUR was agreed.",
                      part_rows(rs, grades=grades()))

    def test_sum_only_with_amounts(self):
        rs = rows("claims")
        for r in rs:
            if r.get("kind") == "verdict" and r["link"] == "Write#2@1" and r["field"] == "limit.claims":
                r["arrived"] = sorted(r["arrived"])  # ids only: the receipt holds no amount
        t = part_rows(rs)
        self.assertIn("3 claims paid that should not have been: C-205, C-211, C-219.", t)
        self.assertIn("2 approved claims not paid, 580 EUR in all: C-117, C-133.", t)  # the record holds amounts

    def test_every_number_from_the_record(self):
        """Each figure of the stake block is a value of the fixture or a sum or difference of its values."""
        held = set()
        for r in rows("payment") + rows("claims"):
            for v in re.findall(r"\d[\d,]*", json.dumps(r)):
                held.add(v.replace(",", ""))
        held |= {"2400", "1650", "580", "3", "2", "7", "4", "1"}
        for name, kw in (("payment", {"grades": grades()}), ("claims", {})):
            t = part(name, **kw)
            stake = t[t.index("What was at stake"):t.index("Run it again")]
            for v in re.findall(r"\d[\d,]*", stake):
                self.assertIn(v.replace(",", ""), held, v)


class S4NextStep(unittest.TestCase):
    def test_watch_offer(self):
        t = part("payment", grades=grades())
        self.assertIn("Run it again, so a break stops before it takes effect", t)
        self.assertIn("In Claude Code, type /as-agreed proactive, then give the same task again.", t)
        self.assertIn(f"after {mode.CAP} tries it asks you. Here that is 1 of the 7: Pay the invoice · amount.", t)
        self.assertIn("The other 6 stay for you: Proactive stops a break, and it does not prove what no step proved.",
                      t)
        self.assertIn("Or /as-agreed ask: each break waits for your yes. In a terminal: as-agreed mode proactive.", t)

    def test_claims_two_stoppable(self):
        self.assertIn("Here that is 2 of the 7: Pay only claims on the approved list · claims, Pay every claim on the "
                      "approved list · claims.", part("claims"))

    def test_ask_mode(self):
        t = part_rows(with_mode(rows("payment"), "ask"), grades=grades())
        self.assertIn("In Claude Code, type /as-agreed proactive, then give the same task again.", t)
        self.assertIn("the agent redoes the step itself before it asks you", t)

    def test_proactive_no_offer(self):
        t = part_rows(with_mode(rows("payment"), "proactive"), grades=grades())
        self.assertIn("This run was in Proactive: each break was stopped before it took effect.", t)
        self.assertNotIn("type /as-agreed proactive", t)
        self.assertNotIn("Run it again", t)

    def test_commands_are_text_only(self):
        page = band.outcome_part(rows("payment"), grades=grades())
        self.assertIn("<code>/as-agreed proactive</code>", page)
        self.assertNotRegex(page, r"<(button|form|a|input|script)\b")


class WithTheRecord(unittest.TestCase):
    """The Board with the confirmed record (as `write_run` feeds it since ASAG-344): a term whose owing step has not
    run yet reads "not due yet", and a reason code already read never loses it."""

    def rec(self, name):
        rs = rows(name)
        return rs, {"commitments": [r for r in rs if r.get("kind") == "commitment"]}

    def test_payment_not_due_yet(self):
        rs, rec = self.rec("payment")
        rs = measured(rs)  # the passed rows are measured ones (0.4.0 ASAG-427), so they read not due yet
        t = part_rows(rs, grades=grades(), record=rec)
        self.assertIn("Not due yet · 3", t)
        self.assertIn("Pay the right payee · payee: not due yet: passed at pay; owed at the end.", t)
        self.assertIn("Proof below the agreed level · 1", t)  # a reason already read never loses it
        self.assertNotIn("Arrived as agreed:", t)  # nothing is kept before its owing step's end check

    def test_claims_not_due_yet(self):
        rs, rec = self.rec("claims")
        # the kept deadline is a measured one (0.4.0 ASAG-427); the report's deadline has no rows and stays not due
        rs = [dict(r, evidence_grade="tool result") if r.get("kind") == "verdict" and r.get("field") == "deadline"
              else r for r in rs]
        t = part_rows(rs, grades=grades(), record=rec)
        self.assertIn("1 of 7 agreed terms arrived as agreed.", t)
        self.assertIn("Send finance the summary · deadline: not due yet: owed at report.", t)
        self.assertIn("3 claims paid that should not have been, 1,650 EUR in all: C-205, C-211, C-219.", t)

    def test_a_loss_stands_over_the_record(self):
        rs, rec = self.rec("payment")
        rs = [dict(r, due="pay") if r.get("kind") == "commitment" and r["commitment_id"] == "amount" else r
              for r in rs]
        t = part_rows(rs, grades=grades(), record=rec)
        self.assertIn("Pay the invoice · amount: agreed at most 4,800 EUR; 7,200 arrived", t)


class OnTheBoard(unittest.TestCase):
    def test_part_under_the_table(self):
        page = band.board_html(rows("payment"), grades=grades(), now="2026-12-04 00:00 UTC")
        self.assertGreater(page.index("What this means for you"), page.index("</table>"))
        self.assertIn("0 of 7", text(page))

    def test_board_loads_nothing_new(self):
        for name, kw in (("payment", {"grades": grades()}), ("claims", {})):
            page = band.board_html(rows(name), now="x", **kw)
            self.assertEqual(page.count("<script"), 1)  # the pointing script the Board already had
            self.assertEqual(page.count("http"), 0)
            self.assertEqual(band.outcome_part(rows(name), **kw).count("http"), 0)

    def test_escaped(self):
        rs = rows("payment")
        for r in rs:
            if r.get("kind") == "commitment" and r["commitment_id"] == "supplier-note":
                r["commitment_id"] = "<img src=x>"
        page = band.outcome_part(rs, grades=grades())
        self.assertNotIn("<img", page)

    def test_board_page_unchanged_inputs(self):
        """The Board button's page still reads the ledger alone: no receipt, so no grade."""
        page = band.board_page(str(FIX / "payment.ledger.jsonl"), rows("payment"))
        self.assertIn("What this means for you", page)
        self.assertNotIn("Proof below the agreed level", text(page))


if __name__ == "__main__":
    unittest.main()
