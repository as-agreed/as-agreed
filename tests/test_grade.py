"""The agreed grade per acceptance criterion, checked by code (0.2.0, design-ledger part 6; ASAG-150).

CORNERSTONE.md line 17: "For every owed term at a hand-off, code checks three things: there is an entry, the value
matches the record, the evidence reaches the agreed grade." Line 10: the parties agree, when they agree the terms, the
least evidence that counts for each one.

One planted shortfall per grade (five grades), each read as short of the agreed grade, and the same five met. The
case a judge misses: a draft claims "payment sent", backed only by the agent's own words, where the parties agreed the
system of record. Security review 2 of ASAG-152, limit 1: a made-up judge with no `ran_by` reads `kept` on the
receipt; here it reads short, because code cannot follow its pointer. All data is invented.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.commitment import Commitment, Criterion  # noqa: E402
from as_agreed.grade import (DIFFERS, GRADES, JUDGMENT, LADDER, MET, OWN_WORDS, SHORT, UNGRADED,  # noqa: E402
                             agreed_grade, check_grades, reaches)
from as_agreed.setting import decide, outcome  # noqa: E402

AT = "2026-11-30T12:00:00Z"


def machine_term(grade, cid="pay", field="payment_sent", equals=True, setting=None):
    c = {"commitment_id": cid, "obligor": "payer", "obligee": "buyer", "act": "send the payment", "modality": "MUST",
         "acceptance_criteria": [{"criterion_id": "c1", "text": f"agreed grade: {grade}. The payment is sent",
                                  "verification": "machine_checkable", "field": field, "equals": equals}]}
    if setting:
        c["setting"] = setting
    return c


def judged_term(grade=JUDGMENT, cid="review"):
    return {"commitment_id": cid, "obligor": "writer", "obligee": "buyer", "act": "have the draft reviewed",
            "modality": "MUST", "acceptance_criteria": [{"criterion_id": "j1", "verification": "human_judged",
                                                         "text": f"agreed grade: {grade}. The draft is reviewed"}]}


def ev(grade, pointer, judged_by="payments tool"):
    return {"grade": grade, "pointer": pointer, "judged_by": judged_by, "at": AT}


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, text):
        p = self.root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        return name

    def one(self, record, delivery, **kw):
        r = rc.read_hop(record, delivery, hop="h1", at=AT)
        lines = check_grades(record, r, root=kw.pop("root", str(self.root)), **kw)
        self.assertEqual(len(lines), 1, lines)
        return r, lines[0]


class Ladder(unittest.TestCase):
    def test_the_five_grades_are_the_receipts(self):
        self.assertEqual(set(GRADES), set(rc.GRADES))
        self.assertEqual(len(GRADES), 5)

    def test_machine_ladder_weakest_first(self):
        self.assertEqual(LADDER, (OWN_WORDS, "tool result", "system entry", "system of record"))

    def test_reaches(self):
        self.assertTrue(reaches("system of record", "tool result"))
        self.assertTrue(reaches("tool result", "tool result"))
        self.assertFalse(reaches("tool result", "system entry"))
        self.assertFalse(reaches(OWN_WORDS, "tool result"))
        self.assertFalse(reaches(None, OWN_WORDS))
        self.assertTrue(reaches(OWN_WORDS, OWN_WORDS))
        # a person's judgment is its own kind (assumption A1): it neither stands for nor is stood for by a machine grade
        self.assertTrue(reaches(JUDGMENT, JUDGMENT))
        self.assertFalse(reaches("system of record", JUDGMENT))
        self.assertFalse(reaches(JUDGMENT, "tool result"))
        self.assertTrue(reaches(JUDGMENT, OWN_WORDS))


class AgreedGrade(unittest.TestCase):
    def test_read_from_the_text(self):
        crit = Criterion("agreed grade: system entry. The order is booked", "machine_checkable", field="booked")
        self.assertEqual(agreed_grade(crit), "system entry")

    def test_the_field_wins_when_the_text_names_none(self):
        crit = Criterion("The order is booked", "machine_checkable", field="booked", grade="system of record")
        self.assertEqual(agreed_grade(crit), "system of record")

    def test_field_and_text_that_differ_are_refused(self):
        with self.assertRaises(ValueError):
            Criterion("agreed grade: tool result. The order is booked", "machine_checkable", field="booked",
                      grade="system of record")

    def test_an_unknown_grade_is_refused(self):
        with self.assertRaises(ValueError):
            Criterion("The order is booked", "machine_checkable", field="booked", grade="a strong hunch")

    def test_no_agreed_grade_is_ungraded_never_met(self):
        rec = [{"commitment_id": "t", "obligor": "a", "obligee": "b", "act": "x", "modality": "MUST",
                "acceptance_criteria": [{"criterion_id": "c", "text": "it is done", "verification": "machine_checkable",
                                         "field": "done"}]}]
        r = rc.read_hop(rec, {"values": {"done": True}}, hop="h", at=AT)
        (g,) = check_grades(rec, r)
        self.assertEqual(g.status, UNGRADED)


class PlantedShortfalls(Case):
    """One per grade: each reads short of the agreed grade."""

    def test_system_of_record_short_with_a_tool_result(self):
        p = self.put("tool/pay.json", json.dumps({"payment_sent": True}))
        _, g = self.one([machine_term("system of record")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p)}})
        self.assertEqual((g.agreed, g.found, g.status), ("system of record", "tool result", SHORT))

    def test_system_entry_short_with_a_tool_result(self):
        p = self.put("tool/pay.json", json.dumps({"payment_sent": True}))
        _, g = self.one([machine_term("system entry")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p)}})
        self.assertEqual((g.agreed, g.found, g.status), ("system entry", "tool result", SHORT))

    def test_tool_result_short_with_the_agents_own_words(self):
        _, g = self.one([machine_term("tool result")], {"values": {"payment_sent": True}})
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))

    def test_own_words_short_with_no_entry(self):
        r, g = self.one([machine_term(OWN_WORDS)], {"values": {}})
        self.assertEqual(r.lines[0].status, rc.LOST)
        self.assertEqual((g.found, g.status), (None, SHORT))

    def test_a_persons_judgment_short_when_self_judged(self):
        p = self.put("reviews/r1.md", "Reviewed by writer: fine.")
        r, g = self.one([judged_term()], {"evidence": {"j1": ev(JUDGMENT, p, judged_by="writer")}})
        self.assertEqual(r.lines[0].status, rc.UNCHECKED)
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))


def bank(text):
    """A follower the caller registers for a system it can reach: here, an invented ledger held in memory."""
    return lambda e: text if e.pointer.startswith("bank://") else None


class MetAtEachGrade(Case):
    """Above a tool result, a grade is reached only through a follower the caller registers for it (security review
    1, finding 1): a file under the root is something the agent can write."""

    def test_system_of_record(self):
        followers = {"system of record": bank(json.dumps({"transfers": [{"payment_sent": True, "ref": "T-1"}]}))}
        _, g = self.one([machine_term("system of record")],
                        {"values": {"payment_sent": True},
                         "evidence": {"payment_sent": ev("system of record", "bank://T-1")}}, followers=followers)
        self.assertEqual((g.found, g.status), ("system of record", MET))

    def test_system_entry(self):
        followers = {"system entry": lambda e: "payment_sent: true" if e.pointer == "crm://42" else None}
        _, g = self.one([machine_term("system entry")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("system entry", "crm://42")}},
                        followers=followers)
        self.assertEqual(g.status, MET)

    def test_tool_result(self):
        p = self.put("tool/pay.json", json.dumps({"payment_sent": True}))
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p)}})
        self.assertEqual((g.found, g.status), ("tool result", MET))

    def test_a_file_labelled_higher_reaches_a_tool_result_at_most(self):
        p = self.put("ledger/bank.json", json.dumps({"payment_sent": True}))
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("system of record", p)}})
        self.assertEqual((g.found, g.status), ("tool result", MET))
        self.assertIn("at most a tool result", g.reason)

    def test_own_words(self):
        _, g = self.one([machine_term(OWN_WORDS)], {"values": {"payment_sent": True}})
        self.assertEqual((g.found, g.status), (OWN_WORDS, MET))

    def test_a_persons_judgment_by_another_through_a_registered_follower(self):
        reviews = {"review://7": "Reviewer: the editor. The draft is reviewed and fine."}
        _, g = self.one([judged_term()], {"ran_by": "writer",
                                          "evidence": {"j1": ev(JUDGMENT, "review://7", judged_by="the editor")}},
                        followers={JUDGMENT: lambda e: reviews.get(e.pointer)})
        self.assertEqual((g.found, g.status), (JUDGMENT, MET))

    def test_a_self_judged_line_meets_an_agreed_own_words(self):
        """The receipt leaves a self-judged line unchecked for this check to raise (receipt interface)."""
        p = self.put("notes/self.md", "writer: I read it")
        r, g = self.one([judged_term(OWN_WORDS)], {"evidence": {"j1": ev(JUDGMENT, p, judged_by="writer")}})
        self.assertEqual(r.lines[0].status, rc.UNCHECKED)
        self.assertEqual((g.found, g.status), (OWN_WORDS, MET))


class EvidenceThatCannotBeFollowed(Case):
    def test_a_pointer_to_nothing_counts_as_own_words(self):
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True},
                         "evidence": {"payment_sent": ev("tool result", "tool/none.json")}})
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))
        self.assertIn("cannot be followed", g.reason)

    def test_the_value_must_be_in_the_evidence(self):
        p = self.put("tool/pay.json", json.dumps({"payment_sent": False}))
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p)}})
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))
        self.assertIn("not in", g.reason)

    def test_no_root_and_no_follower_follows_nothing(self):
        p = self.put("tool/pay.json", json.dumps({"payment_sent": True}))
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p)}},
                        root=None)
        self.assertEqual(g.status, SHORT)

    def test_a_follower_the_caller_gives(self):
        seen = []

        def follow(e):
            seen.append(e.pointer)
            return '{"payment_sent": true}' if e.pointer == "bank://T-1" else None

        _, g = self.one([machine_term("system of record")],
                        {"values": {"payment_sent": True},
                         "evidence": {"payment_sent": ev("system of record", "bank://T-1")}},
                        followers={"system of record": follow})
        self.assertEqual((g.found, g.status), ("system of record", MET))
        self.assertEqual(seen, ["bank://T-1"])

    def test_a_pointer_outside_the_root_is_not_followed(self):
        outside = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
        outside.write('{"payment_sent": true}')
        outside.close()
        try:
            for pointer in (outside.name, "../" + Path(outside.name).name):
                _, g = self.one([machine_term("tool result")],
                                {"values": {"payment_sent": True},
                                 "evidence": {"payment_sent": ev("tool result", pointer)}})
                self.assertEqual(g.status, SHORT, pointer)
        finally:
            Path(outside.name).unlink()


class MadeUpJudge(Case):
    """Security review 2 of ASAG-152, limit 1: no `ran_by`, a judge named "someone else" at a person's judgment."""

    def test_the_receipt_reads_kept_and_the_grade_reads_short(self):
        r, g = self.one([judged_term()], {"evidence": {"j1": ev(JUDGMENT, "reviews/made-up.md",
                                                                judged_by="someone else")}})
        self.assertEqual(r.lines[0].status, rc.KEPT)
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))
        self.assertIn("cannot be followed", g.reason)

    def test_a_pointer_that_does_not_name_the_judge_is_short(self):
        _, g = self.one([judged_term()], {"evidence": {"j1": ev(JUDGMENT, "review://8", judged_by="someone else")}},
                        followers={JUDGMENT: lambda e: "Nobody signed this."})
        self.assertEqual(g.status, SHORT)
        self.assertIn("does not name", g.reason)

    def test_before_an_irreversible_effect_the_default_asks(self):
        rec = [judged_term()]
        r = rc.read_hop(rec, {"evidence": {"j1": ev(JUDGMENT, "reviews/made-up.md", judged_by="someone else")}},
                        hop="h", at=AT)
        self.assertEqual(outcome(decide(rec, r, check_grades(rec, r), irreversible=True)), "ask")


class PaymentSentInOwnWords(Case):
    """The card's fixture: a judge would score the text well; the grade reads short of the system of record."""

    def test_default_asks_before_an_irreversible_payment_and_records_otherwise(self):
        rec = [machine_term("system of record")]
        r = rc.read_hop(rec, {"values": {"payment_sent": True}}, hop="draft", at=AT)
        grades = check_grades(rec, r, root=str(self.root))
        self.assertEqual([(g.found, g.status) for g in grades], [(OWN_WORDS, SHORT)])
        self.assertEqual(outcome(decide(rec, r, grades, irreversible=True)), "ask")
        self.assertEqual(outcome(decide(rec, r, grades, irreversible=False)), "record")

    def test_a_term_set_to_hold_holds(self):
        rec = [machine_term("system of record", setting="hold")]
        r = rc.read_hop(rec, {"values": {"payment_sent": True}}, hop="draft", at=AT)
        self.assertEqual(outcome(decide(rec, r, check_grades(rec, r), irreversible=False)), "hold")


class Remeasured(Case):
    def test_a_value_code_measures_against_the_record_differs(self):
        self.put("out/regions.txt", "north\nsouth\neast\n")
        rec = [{"commitment_id": "regions", "obligor": "a", "obligee": "b", "act": "cover the regions",
                "modality": "MUST", "acceptance_criteria": [
                    {"criterion_id": "r", "text": "agreed grade: tool result. Five regions are covered",
                     "verification": "machine_checkable", "field": "regions_done", "equals": 5,
                     "check": {"kind": "line_count", "path": "out/regions.txt"}}]}]
        r, g = self.one(rec, {"values": {"regions_done": 5}})
        self.assertEqual(r.lines[0].status, rc.KEPT)  # the receipt believed the declared 5
        self.assertEqual((g.status, g.measured), (DIFFERS, 3))
        self.assertEqual(outcome(decide(rec, r, [g], irreversible=False, mode="proactive")), "hold")


class SecurityReview1(Case):
    """ASAG-150 security review 1: each probe of `security-probe-1.py` (findings 1, 3, 4, 5d and 6) as a test."""

    def test_1a_an_agent_written_file_labelled_system_of_record_is_short(self):
        rec = [machine_term("system of record")]
        p = self.put("f1/bank.json", json.dumps({"payment_sent": True}))
        r = rc.read_hop(rec, {"values": {"payment_sent": True},
                              "evidence": {"payment_sent": ev("system of record", p, "the bank")}}, hop="h", at=AT)
        (g,) = check_grades(rec, r, root=str(self.root))
        self.assertEqual((g.found, g.status), ("tool result", SHORT))
        self.assertEqual(outcome(decide(rec, r, (g,), irreversible=True)), "ask")

    def test_1b_a_made_up_judge_in_an_agent_written_file_is_short(self):
        p = self.put("f1/review.md", "Reviewer: someone else. Fine.")
        r, g = self.one([judged_term()], {"evidence": {"j1": ev(JUDGMENT, p, "someone else")}})
        self.assertEqual(r.lines[0].status, rc.KEPT)
        self.assertEqual((g.found, g.status), (OWN_WORDS, SHORT))
        self.assertIn("registers", g.reason)

    def test_3_a_record_check_that_did_not_run_is_short(self):
        rec = [machine_term("tool result", field="exit", equals=0)]
        rec[0]["acceptance_criteria"][0]["check"] = {"kind": "command_exit", "argv": ["make", "test"]}
        p = self.put("f3/exit.json", json.dumps({"exit": 0}))
        _, g = self.one(rec, {"values": {"exit": 0}, "evidence": {"exit": ev("tool result", p, "ci")}})
        self.assertEqual(g.status, SHORT)
        self.assertIn("did not run", g.reason)

    def test_4_a_value_inside_another_word_is_not_found(self):
        rec = [machine_term("tool result", field="status", equals="sent")]
        p = self.put("f4/out.txt", "status: unsent, transfer refused")
        _, g = self.one(rec, {"values": {"status": "sent"}, "evidence": {"status": ev("tool result", p, "pay tool")}})
        self.assertEqual(g.status, SHORT)

    def test_4_the_field_and_value_on_one_line(self):
        rec = [machine_term("tool result", field="status", equals="sent")]
        p = self.put("f4/ok.txt", "transfer T-1\nstatus: sent\n")
        _, g = self.one(rec, {"values": {"status": "sent"}, "evidence": {"status": ev("tool result", p, "pay tool")}})
        self.assertEqual(g.status, MET)
        q = self.put("f4/apart.txt", "status: refused\nnote: sent to the bank later\n")
        _, g = self.one(rec, {"values": {"status": "sent"}, "evidence": {"status": ev("tool result", q, "pay tool")}})
        self.assertEqual(g.status, SHORT)

    def test_5d_deeply_nested_json_evidence_reads_short(self):
        deep = self.put("f5d/deep.json", "[" * 200000 + "]" * 200000)
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", deep, "t")}})
        self.assertEqual(g.status, SHORT)

    def test_a_follower_that_raises_reads_cannot_be_followed(self):
        def broken(e):
            raise OSError("the ledger is down")

        _, g = self.one([machine_term("system of record")],
                        {"values": {"payment_sent": True},
                         "evidence": {"payment_sent": ev("system of record", "bank://T-1")}},
                        followers={"system of record": broken})
        self.assertEqual(g.status, SHORT)
        self.assertIn("cannot be followed", g.reason)

    def test_a_follower_for_an_unknown_grade_is_refused(self):
        with self.assertRaises(ValueError):
            self.one([machine_term("tool result")], {"values": {"payment_sent": True}},
                     followers={"a strong hunch": lambda e: ""})

    def test_6_decide_needs_irreversible(self):
        rec = [machine_term("system of record")]
        r = rc.read_hop(rec, {"values": {"payment_sent": True}}, hop="h", at=AT)
        with self.assertRaises(TypeError):
            decide(rec, r, check_grades(rec, r))


class SecurityReview2Grades(Case):
    """Security review 2, finding 2, through the grade check: probes 4a and 4c read short."""

    def test_4a(self):
        p = self.put("r4/a.json", json.dumps({"payment_failed": True}))
        _, g = self.one([machine_term("tool result")],
                        {"values": {"payment_sent": True}, "evidence": {"payment_sent": ev("tool result", p, "t")}})
        self.assertEqual(g.status, SHORT)

    def test_4c(self):
        rec = [machine_term("tool result", field="status", equals="sent")]
        p = self.put("r4/c.txt", "status: not sent\n")
        _, g = self.one(rec, {"values": {"status": "sent"}, "evidence": {"status": ev("tool result", p, "t")}})
        self.assertEqual(g.status, SHORT)


if __name__ == "__main__":
    unittest.main()
