"""The live hook reads the step's delivery with its evidence, grades each owed criterion and writes the grade on the
receipt (ASAG-290, cascade fix 5). Invented data only. Fix 6 (ASAG-292): the step takes effect, so a short grade
asks the person in every mode; a met grade passes."""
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

from as_agreed import receipt as rc  # noqa: E402
from as_agreed.grade import check_grades  # noqa: E402
from as_agreed.hook import main  # noqa: E402

AT = "2026-12-02T12:00:00Z"
FIELD = "acceptance_criteria.c1"
RECORD = {"order": "invented", "commitments": [
    {"commitment_id": "pay", "act": "send the payment", "obligor": "payer", "obligee": "buyer", "modality": "MUST",
     "carried_by": {FIELD: "payment_ref"},
     "acceptance_criteria": [{"criterion_id": "c1", "text": "agreed grade: tool result. The payment reference is stated",
                              "verification": "machine_checkable", "field": "payment_ref", "equals": "PAY-123"}]}],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01"}
BINDING = {"steps": [{"tool": "Write", "path": "*/outbox/handoff.json", "json": "content",
                      "binding": {"serves": ["pay"], "kind": "takes_effect", "author": "payer"}}],
           "baseline_minutes": None}
TOOL = {"grade": "tool result", "pointer": "out/log.txt", "judged_by": "payments tool", "at": AT}
CASES = {  # evidence, the file under the root (None: no file), the grade the receipt carries
    "value in the tool result": (TOOL, "payment_ref: PAY-123\n", "met"),
    "another value in the tool result": (TOOL, "payment_ref: PAY-999\n", "short"),
    "the agent's own words": ({"grade": "the agent's own words", "pointer": "the agent said so", "judged_by": "payer",
                               "at": AT}, None, "short"),
    "a pointer to no file": (dict(TOOL, pointer="out/missing.txt"), None, "short"),
}


# ASAG-341: a result Write under the project root can be undone, so a short proof there is recorded, not asked. These
# tests pin the ask at a step that cannot be undone, so the bound Write goes to a file outside the project root.
OUTSIDE = os.path.join(os.path.realpath(tempfile.gettempdir()), "as-agreed-outside-the-project", "outbox",
                       "handoff.json")

class HookGrades(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        os.makedirs(self.folder)
        for name, obj in (("record.json", RECORD), ("binding.json", BINDING)):
            with open(os.path.join(self.folder, name), "w") as f:
                json.dump(obj, f)

    def tearDown(self):
        shutil.rmtree(self.dir)

    def put(self, body):
        if body is not None:
            os.makedirs(os.path.join(self.dir, "out"), exist_ok=True)
            Path(self.dir, "out", "log.txt").write_text(body)

    def hand(self, output):
        event = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
                 "tool_input": {"file_path": OUTSIDE, "content": json.dumps(output)}}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(event))
        with open(os.path.join(self.folder, "runs", "s", "receipts.jsonl")) as f:
            rows = [json.loads(x) for x in f]
        self.assertEqual(len(rows), 1)
        return code, out.getvalue(), rows[0]

    def line(self, receipt):
        found = [x for x in receipt["lines"] if x["field"] == FIELD]
        self.assertEqual(len(found), 1)
        return found[0]

    def test_the_delivery_form_is_read_and_each_owed_criterion_graded(self):
        for name, (ev, body, want) in CASES.items():
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                self.put(body)
                delivery = {"values": {"payment_ref": "PAY-123"}, "evidence": {"c1": ev, "payment_ref": ev}}
                by_library = check_grades(RECORD, rc.read_hop(RECORD, delivery, hop="h1", at=AT), root=self.dir)
                self.assertEqual([g.status for g in by_library], [want])
                code, _, row = self.hand(delivery)
                self.assertEqual(code, 0)
                self.assertEqual(row["decision"], "pass" if want == "met" else "ask",
                                 "a short grade on a step that takes effect asks (fix 6)")
                line = self.line(row["receipt"])
                self.assertEqual((line["status"], line["value"]), ("kept", "PAY-123"))
                self.assertIsNotNone(line["evidence"], "the delivery's evidence reaches the receipt")
                grades = [g for g in row["receipt"]["grades"] if (g["commitment_id"], g["field"]) == ("pay", FIELD)]
                self.assertEqual(grades, [g.to_dict() for g in by_library])

    def test_a_plain_output_reads_as_before(self):
        self.put("payment_ref: PAY-123\n")
        code, out, row = self.hand({"payment_ref": "PAY-123"})
        self.assertEqual((code, row["decision"]), (0, "ask"))
        line = self.line(row["receipt"])
        self.assertEqual((line["status"], line["value"], line["evidence"]), ("kept", "PAY-123", None))
        self.assertEqual([g["status"] for g in row["receipt"]["grades"]], ["short"], "no evidence: short, so it asks")

    def test_a_mapping_with_other_keys_beside_values_is_all_values(self):
        code, _, row = self.hand({"values": "a key of the step's own", "payment_ref": "PAY-123"})
        self.assertEqual((code, row["decision"]), (0, "ask"), "no evidence: short on a step that takes effect")
        self.assertEqual(self.line(row["receipt"])["status"], "kept")

    def test_a_changed_value_holds_as_before_whatever_its_grade(self):
        self.put("payment_ref: PAY-999\n")
        code, _, row = self.hand({"values": {"payment_ref": "PAY-999"}, "evidence": {"c1": TOOL}})
        self.assertEqual(self.line(row["receipt"])["status"], "changed")
        self.assertEqual(row["decision"], "ask", "Watch records the break; the short grade on a step that takes "
                                                 "effect asks, and the strongest wins")

    def test_a_failing_grade_writes_the_receipt_without_grades(self):
        with mock.patch("as_agreed.grade.check_grades", side_effect=RuntimeError("invented")):
            code, _, row = self.hand({"payment_ref": "PAY-123"})
        self.assertEqual(code, 0)
        self.assertNotIn("grades", row["receipt"])
        self.assertEqual(rc.Receipt.from_dict(row["receipt"]).grades, ())


class ReceiptGrades(unittest.TestCase):
    def receipt(self):
        return rc.read_hop(RECORD, {"values": {"payment_ref": "PAY-123"}}, hop="h1", at=AT)

    def test_a_receipt_with_grades_reads_back(self):
        r = self.receipt()
        graded = rc.with_grades(r, [g.to_dict() for g in check_grades(RECORD, r)])
        self.assertNotEqual(graded.receipt_id, r.receipt_id)
        back = rc.Receipt.from_dict(json.loads(json.dumps(graded.to_dict())))
        self.assertEqual(back, graded)
        self.assertEqual(back.to_dict()["grades"][0]["status"], "short")

    def test_no_grades_keeps_the_receipt_and_its_id(self):
        r = self.receipt()
        self.assertEqual(rc.with_grades(r, ()), r)
        self.assertNotIn("grades", r.to_dict())

    def test_a_grade_with_keys_not_known_is_refused(self):
        r = self.receipt()
        d = rc.with_grades(r, [g.to_dict() for g in check_grades(RECORD, r)]).to_dict()
        d["grades"][0]["extra"] = 1
        with self.assertRaises(ValueError):
            rc.Receipt.from_dict(d)

    def test_one_delivery_rule(self):
        from as_agreed import statement
        self.assertIs(statement._delivery, rc.delivery_of)
        self.assertEqual(rc.delivery_of({"values": {"a": 1}, "evidence": {}}), {"values": {"a": 1}, "evidence": {}})
        self.assertEqual(rc.delivery_of({"values": 1, "a": 2}), {"values": {"values": 1, "a": 2}})
        self.assertEqual(rc.delivery_of([1]), {"values": {}})


if __name__ == "__main__":
    unittest.main()
