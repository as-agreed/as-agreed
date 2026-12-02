"""The per-term setting hold, ask or record, in the record (0.2.0, design-ledger part 7; ASAG-150).

CORNERSTONE.md line 19: "A sure loss of a must or must-not term holds before the effect. By default, proof below the
agreed grade goes to a person only where the effect cannot be undone; everywhere else it is written on the receipt as a
grade, together with what could not be proven. Each term's setting (hold, ask, record) travels in the record and can
be changed (D-263, D-273)."

D-263's default, unchanged: hold before the effect when code finds a must or must-not term changed or missing; record
every other change. A term with no setting behaves as before: its record and fingerprint are the same bytes, and its
decision is the default. All data is invented.
"""
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.capture import engine_view  # noqa: E402
from as_agreed.commitment import Commitment, Criterion  # noqa: E402
from as_agreed.grade import check_grades  # noqa: E402
from as_agreed.setting import ASK, HOLD, PASS, RECORD, SETTINGS, decide, outcome  # noqa: E402

AT = "2026-11-30T12:00:00Z"


def term(modality="MUST", setting=None, grade="tool result", cid="regions"):
    c = {"commitment_id": cid, "obligor": "researcher", "obligee": "lead", "act": "cover every region",
         "modality": modality, "acceptance_criteria": [
             {"criterion_id": "done", "text": f"agreed grade: {grade}. Five regions are done",
              "verification": "machine_checkable", "field": "regions_done", "equals": 5}]}
    if setting is not None:
        c["setting"] = setting
    return c


def run(rec, delivery, irreversible=False, mode="watch"):
    r = rc.read_hop(rec, delivery, hop="h1", at=AT, owed=[c["commitment_id"] for c in rec])
    return r, decide(rec, r, check_grades(rec, r), irreversible=irreversible, mode=mode)


class TheField(unittest.TestCase):
    def test_settings(self):
        self.assertEqual(SETTINGS, ("hold", "ask", "record"))

    def test_an_unknown_setting_is_refused(self):
        with self.assertRaises(ValueError):
            Commitment.from_mapping(term(setting="ignore"))

    def test_it_travels_in_the_record(self):
        c = Commitment.from_mapping(term(setting="ask"))
        self.assertEqual(c.record("rec-1")["setting"], "ask")
        again = Commitment.from_mapping({k: v for k, v in c.record("rec-1").items() if k not in ("kind", "as_agreed")})
        self.assertEqual(again.setting, "ask")
        self.assertNotEqual(c.fingerprint(), Commitment.from_mapping(term()).fingerprint())

    def test_it_travels_through_a_captured_record_to_the_receipt(self):
        captured = {"commitments": [dict(term(setting="hold"), said="the words")]}
        terms = rc.load_terms({"commitments": [engine_view(c) for c in captured["commitments"]]})
        self.assertEqual(terms[0].setting, "hold")


class NoSettingAsBefore(unittest.TestCase):
    """A term with no setting: the same record keys and fingerprint as 0.1.x, and D-263's default decision."""

    KEYS_01 = {"kind", "commitment_id", "parent_id", "source", "captured_at", "obligor", "obligee", "act", "modality",
               "condition", "limit", "deadline", "acceptance_criteria", "purpose", "version", "as_agreed",
               "carried_by"}
    CRIT_KEYS_01 = {"criterion_id", "text", "verification", "field", "equals"}

    def test_record_keys_unchanged(self):
        c = Commitment.from_mapping(term())
        rec = c.record("rec-1")
        self.assertEqual(set(rec), self.KEYS_01)
        self.assertEqual(set(rec["acceptance_criteria"][0]), self.CRIT_KEYS_01)

    def test_fingerprint_unchanged(self):
        c = Commitment.from_mapping(term())
        want = json.dumps({"commitment_id": c.commitment_id, "obligor": c.obligor, "obligee": c.obligee, "act": c.act,
                           "modality": c.modality, "condition": None, "limit": None, "deadline": None,
                           "purpose": None, "acceptance_criteria": [
                               {"criterion_id": "done", "text": c.acceptance_criteria[0].text,
                                "verification": "machine_checkable", "field": "regions_done", "equals": 5}]},
                          sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        self.assertEqual(c.fingerprint(), want)

    def test_the_shared_fixture_holds_as_the_receipt_does(self):
        """tests/test_parent.py's case: owed 5, delivered 3, a held line on the receipt; Proactive holds it (D-403)."""
        rec = [term()]
        r, ds = run(rec, {"values": {"regions_done": 3}}, mode="proactive")
        self.assertEqual(len(r.held), 1)
        self.assertEqual(outcome(ds), HOLD)


class Default(unittest.TestCase):
    """D-263 as D-403 amends it: a must or must-not term changed or missing holds under Proactive (Watch records it,
    tests/test_decide_mode.py); every other change is recorded."""

    def test_binding_changed_holds(self):
        self.assertEqual(outcome(run([term("MUST")], {"values": {"regions_done": 3}}, mode="proactive")[1]), HOLD)
        self.assertEqual(outcome(run([term("MUST_NOT")], {"values": {"regions_done": 3}}, mode="proactive")[1]), HOLD)

    def test_binding_missing_holds(self):
        self.assertEqual(outcome(run([term()], {"values": {}}, mode="proactive")[1]), HOLD)
        self.assertEqual(outcome(run([term()], {"delivers": []}, mode="proactive")[1]), HOLD)

    def test_a_should_change_is_recorded(self):
        self.assertEqual(outcome(run([term("SHOULD")], {"values": {"regions_done": 3}})[1]), RECORD)

    def test_kept_at_the_agreed_grade_passes(self):
        rec = [term(grade="the agent's own words")]
        self.assertEqual(outcome(run(rec, {"values": {"regions_done": 5}})[1]), PASS)

    def test_proof_below_the_grade_asks_only_where_the_effect_cannot_be_undone(self):
        rec = [term()]  # tool result agreed; the delivery gives its own words only
        self.assertEqual(outcome(run(rec, {"values": {"regions_done": 5}}, irreversible=True)[1]), ASK)
        _, ds = run(rec, {"values": {"regions_done": 5}}, irreversible=False)
        self.assertEqual(outcome(ds), RECORD)
        self.assertIn("below the agreed grade", ds[0].reason)

    def test_a_held_line_holds_even_without_grades(self):
        rec = [term()]
        r = rc.read_hop(rec, {"values": {"regions_done": 3}}, hop="h", at=AT)
        self.assertEqual(outcome(decide(rec, r, irreversible=False, mode="proactive")), HOLD)


class Explicit(unittest.TestCase):
    def test_hold_holds_a_short_grade_even_where_it_can_be_undone(self):
        self.assertEqual(outcome(run([term(setting="hold")], {"values": {"regions_done": 5}})[1]), HOLD)

    def test_ask_asks_on_a_loss(self):
        self.assertEqual(outcome(run([term(setting="ask")], {"values": {"regions_done": 3}})[1]), ASK)

    def test_record_records_a_loss_of_a_must(self):
        _, ds = run([term(setting="record")], {"values": {"regions_done": 3}})
        self.assertEqual(outcome(ds), RECORD)
        self.assertEqual(ds[0].setting, "record")

    def test_a_setting_acts_only_on_a_shortfall(self):
        rec = [term(setting="hold", grade="the agent's own words")]
        self.assertEqual(outcome(run(rec, {"values": {"regions_done": 5}})[1]), PASS)

    def test_each_term_by_its_own_setting(self):
        rec = [term(setting="record", cid="a"), term(setting="ask", cid="b")]
        _, ds = run(rec, {"values": {"regions_done": 3}})
        self.assertEqual({d.commitment_id: d.action for d in ds}, {"a": RECORD, "b": ASK})
        self.assertEqual(outcome(ds), ASK)


class Outcome(unittest.TestCase):
    def test_strongest_first(self):
        from as_agreed.setting import Decision
        mk = lambda a: Decision("c", "f", a, None, "r")  # noqa: E731
        self.assertEqual(outcome([]), PASS)
        self.assertEqual(outcome([mk(RECORD), mk(HOLD), mk(ASK)]), HOLD)
        self.assertEqual(outcome([mk(RECORD), mk(PASS)]), RECORD)


if __name__ == "__main__":
    unittest.main()
