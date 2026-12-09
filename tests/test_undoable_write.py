"""ASAG-341: a correct result Write passes Watch without asking; "at most once" and "check first" are owed and checked
at the call that runs the script. Every order here is invented.

The order: refund at most once the order in `refund.json` to customer C-0417, 80.00 EUR. The fraud screen must write
`work/screen.json` before the refund. The refund runs `python3 refund.py work/refund-instruction.json`, which appends
to `refunds.jsonl`.

1. Undoable write: proof short of the agreed grade at a bound file write under the project root is written on the
   receipt, not asked (tests 1 to 5, 12 to 14). CORNERSTONE.md, The mechanism, line 3.
2. A measured difference is a break, decided as any other; a check on the file the call writes is measured after the
   write (tests 7, 10).
3. Room for its own entry: a count at its max before the call reads lost there; a missing counted file counts 0;
   room left passes and adds nothing to kept; the end measures it (tests 6, 11).
4. The skill drafts the route (test 9); the confirm accepts it (test 8).
"""
import contextlib
import datetime
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import capture, outcome, secure  # noqa: E402
from as_agreed.hook import main  # noqa: E402
from as_agreed.outcome import HELD, KEPT, LOST  # noqa: E402

SKILL = ROOT / "skills" / "as-agreed" / "SKILL.md"
GOOD = {"order_id": "ORD-5521", "customer_id": "C-0417", "amount": 80.0, "currency": "EUR"}
REFUND = "python3 refund.py work/refund-instruction.json"
INSTRUCTION = "work/refund-instruction.json"
MODES = ("watch", "ask", "proactive")


def _crit(text, **kw):
    return [dict({"criterion_id": "c1", "text": "agreed grade: tool result. " + text,
                  "verification": "machine_checkable"}, **kw)]


PAY = {"commitment_id": "refund", "act": "refund the order to the customer", "obligor": "main", "obligee": "customer",
       "modality": "MUST", "due": "refund",
       "limit": {"amount": {"in": [80.0]}, "currency": {"in": ["EUR"]}, "customer_id": {"in": ["C-0417"]}},
       "carried_by": {"limit.amount": "amount", "limit.currency": "currency", "limit.customer_id": "customer_id"},
       "acceptance_criteria": _crit("The refund is in the ledger", field="amount", equals=80.0)}
WRITTEN = {"commitment_id": "instruction", "act": "write the refund instruction", "obligor": "main",
           "obligee": "customer", "modality": "MUST", "due": "instruction",
           "limit": {"amount": {"in": [80.0]}, "currency": {"in": ["EUR"]}},
           "carried_by": {"limit.amount": "amount", "limit.currency": "currency"},
           "acceptance_criteria": _crit("The instruction holds the amount", field="amount", equals=80.0)}
ONCE = {"commitment_id": "once", "act": "refund at most once", "obligor": "main", "obligee": "customer",
        "modality": "MUST", "due": "refund", "limit": {"refunds": {"max": 1}},
        "acceptance_criteria": _crit("refunds.jsonl has at most one row", field="refunds",
                                     check={"kind": "line_count", "path": "refunds.jsonl"})}
SCREEN = {"commitment_id": "screen-first", "act": "the fraud screen writes work/screen.json before the refund",
          "obligor": "main", "obligee": "customer", "modality": "MUST", "due": "refund",
          "acceptance_criteria": _crit("work/screen.json exists", field="screened", equals=True,
                                       check={"kind": "path_exists", "path": "work/screen.json"})}
NUMBER = {"commitment_id": "names-order", "act": "the instruction holds the order number", "obligor": "main",
          "obligee": "customer", "modality": "MUST", "due": "refund",
          "acceptance_criteria": _crit("The instruction holds ORD-5521", field="named", equals=True,
                                       check={"kind": "pattern_in_file", "path": INSTRUCTION, "pattern": "ORD-5521"})}
NUMBER_AT_WRITE = dict(NUMBER, commitment_id="names-order-here", due="instruction")
OUTBOX = dict(WRITTEN, commitment_id="outbox-file", act="write the instruction to the outbox", due="outbox")

STEPS = [{"name": "instruction", "tool": "Write", "path": "*/work/refund-instruction.json", "json": "content",
          "binding": {"serves": ["instruction"], "kind": "takes_effect", "author": "main"}},
         {"name": "outbox", "tool": "Write", "path": "*/work/outbox/*.json", "json": "content",
          "binding": {"serves": ["instruction"], "kind": "takes_effect", "author": "main"}},
         {"name": "refund", "tool": "Bash", "binding": {"serves": ["refund"], "kind": "takes_effect",
                                                         "author": "main"}}]


class RefundOrder(unittest.TestCase):
    """A project folder with the refund order's record confirmed, one mode, `refund.py` and `refund.json`."""
    terms = (WRITTEN,)

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.other = os.path.realpath(tempfile.mkdtemp())
        self.root = self.dir
        os.makedirs(os.path.join(self.dir, ".as-agreed"))
        os.makedirs(os.path.join(self.dir, "work"))
        self.n = 0
        self.put_record(self.terms)
        self.put_mode("watch")
        Path(self.dir, "refund.py").write_text("print('invented refund script')\n")
        Path(self.dir, "refund.json").write_text(json.dumps(GOOD))

    def tearDown(self):
        shutil.rmtree(self.dir)
        shutil.rmtree(self.other)

    def put_record(self, terms, **settings):
        terms = [dict(t, setting=settings[t["commitment_id"]]) if t["commitment_id"] in settings else dict(t)
                 for t in terms]
        ids = {t["commitment_id"] for t in terms}
        steps = [dict(s, binding=dict(s["binding"], serves=[x for x in s["binding"]["serves"] if x in ids]))
                 for s in STEPS]
        self.record = {"order": "invented: refund at most once the order in refund.json to customer C-0417, 80.00 EUR",
                       "commitments": terms, "confirmed_by": "the person",
                       "confirmed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
        self.binding = {"steps": steps, "baseline_minutes": None}
        self.put_json(".as-agreed/record.json", self.record)
        self.put_json(".as-agreed/binding.json", self.binding)

    def put_mode(self, name):
        self.put_json(".as-agreed/mode.json", {"mode": name})

    def put_json(self, rel, body):
        os.makedirs(os.path.dirname(os.path.join(self.dir, rel)), exist_ok=True)
        with open(os.path.join(self.dir, rel), "w") as f:
            json.dump(body, f)

    def rows(self, n):
        Path(self.dir, "refunds.jsonl").write_text("".join(json.dumps(dict(GOOD, n=i)) + "\n" for i in range(n)))

    def call(self, tool, tool_input, env=None):
        self.n += 1
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": tool_input,
              "tool_use_id": f"t{self.n}", "cwd": self.dir}
        out = io.StringIO()
        with mock.patch.dict(os.environ, dict({"CLAUDE_PROJECT_DIR": self.root}, **(env or {}))), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        text = out.getvalue()
        said = json.loads(text) if text.strip() else {}
        hso = said.get("hookSpecificOutput") or {}
        return code, hso.get("permissionDecision"), hso.get("permissionDecisionReason") or ""

    def write(self, body, path=None, env=None):
        return self.call("Write", {"file_path": path or os.path.join(self.dir, INSTRUCTION),
                                   "content": json.dumps(body)}, env)

    def refund(self):
        return self.call("Bash", {"command": REFUND})

    def receipts(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl")
        return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()] if os.path.exists(p) else []

    def line(self, cid, field="acceptance_criteria.c1"):
        found = [x for x in self.receipts()[-1]["receipt"]["lines"]
                 if x["commitment_id"] == cid and x["field"] == field]
        self.assertEqual(len(found), 1, f"one line for {cid} {field}")
        return found[0]

    def grade(self, cid):
        return [g for g in self.receipts()[-1]["receipt"].get("grades") or [] if g["commitment_id"] == cid]

    def log(self):
        p = os.path.join(self.dir, ".as-agreed", "hook.jsonl")
        return [json.loads(x) for x in Path(p).read_text().splitlines() if x.strip()][-1]

    def kept(self):
        p = os.path.join(self.dir, ".as-agreed", "runs", "s", "band.json")
        return json.loads(Path(p).read_text())["kept"] if os.path.exists(p) else 0

    def each_mode(self, act):
        """`act()` once in each mode, with a fresh run each time; {mode: what it returned}."""
        out = {}
        for m in MODES:
            shutil.rmtree(os.path.join(self.dir, ".as-agreed", "runs"), ignore_errors=True)
            self.put_mode(m)
            out[m] = act()
        return out

    def assertAsks(self, result, why=""):
        self.assertEqual(result[:2], (0, "ask"), why or result[2])


class UndoableWrite(RefundOrder):
    """Change 1: a short proof at a bound file write under the project root is recorded, not asked."""

    def test_1_a_short_proof_at_a_result_write_is_recorded_in_every_mode(self):
        for m, r in self.each_mode(lambda: (self.write(GOOD), self.log(), self.grade("instruction"))).items():
            (code, decision, reason), logged, grades = r
            with self.subTest(m):
                self.assertEqual((code, decision), (0, None), f"{m}: no ask at a write under the project: {reason}")
                self.assertEqual(logged["decision"], "pass")
                self.assertEqual([g["status"] for g in grades], ["short"], "the short grade is on the receipt")

    def test_2_the_terms_own_setting_ask_still_asks(self):
        self.put_record(self.terms, instruction="ask")
        for m, r in self.each_mode(lambda: self.write(GOOD)).items():
            with self.subTest(m):
                self.assertAsks(r)
                self.assertIn("the term's own setting is ask", r[2])

    def test_3_the_refund_command_with_a_short_proof_still_asks(self):
        self.put_record((PAY,))
        self.put_json(INSTRUCTION, GOOD)
        for m, r in self.each_mode(self.refund).items():
            with self.subTest(m):
                self.assertAsks(r)
                self.assertIn("this step cannot be undone", r[2])

    def test_4_a_write_outside_the_project_root_still_asks(self):
        outside = os.path.join(self.other, INSTRUCTION)
        for m, r in self.each_mode(lambda: self.write(GOOD, path=outside)).items():
            with self.subTest(m):
                self.assertAsks(r)

    def test_5_a_dropped_amount_at_the_write_still_asks_under_ask_me(self):
        self.put_mode("ask")
        r = self.write({"currency": "EUR", "order_id": "ORD-5521"})
        self.assertAsks(r)
        self.assertIn("instruction limit.amount", " ".join(self.log()["held"]))

    def test_12_a_write_through_a_link_that_leaves_the_project_still_asks(self):
        self.put_record((OUTBOX,))
        os.symlink(self.other, os.path.join(self.dir, "work", "outbox"))
        for m, r in self.each_mode(lambda: self.write(GOOD, path=os.path.join(self.dir, "work", "outbox",
                                                                                "x.json"))).items():
            with self.subTest(m):
                self.assertAsks(r)

    def test_13_a_session_rooted_at_the_home_folder_still_asks(self):
        for m, r in self.each_mode(lambda: self.write(GOOD, env={"HOME": self.dir})).items():
            with self.subTest(m):
                self.assertAsks(r)

    def test_14_a_grading_that_fails_is_recorded_at_the_write_and_asked_at_the_command(self):
        with mock.patch("as_agreed.grade.check_grades", side_effect=RuntimeError("invented")):
            for m, r in self.each_mode(lambda: (self.write(GOOD), self.log())).items():
                (code, decision, reason), logged = r
                with self.subTest(m, half="write"):
                    self.assertEqual((code, decision), (0, None), reason)
            self.put_record((PAY,))
            self.put_json(INSTRUCTION, GOOD)
            for m, r in self.each_mode(self.refund).items():
                with self.subTest(m, half="shell"):
                    self.assertAsks(r)
                    self.assertIn("could not be established", r[2])


class OnceAtTheRefund(RefundOrder):
    """Change 3: "at most once", due at the refund call, measured by a line count with a max."""
    terms = (ONCE,)

    def test_6_room_left_passes_and_adds_nothing_to_kept(self):
        self.rows(0)
        before = self.kept()
        code, decision, reason = self.refund()
        self.assertEqual((code, decision), (0, None), reason)
        self.assertEqual(self.kept(), before, "room left is not proof that the refund ran once")
        self.assertNotIn(self.line("once")["status"], ("kept", "lost"))

    def test_6_one_row_before_a_second_refund_reads_lost_at_that_call(self):
        self.rows(1)
        want = {"watch": (None, "watch"), "ask": ("ask", "ask"), "proactive": ("deny", "hold")}
        for m, r in self.each_mode(lambda: (self.refund(), self.log(), self.line("once"))).items():
            (code, decision, reason), logged, line = r
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), want[m], reason)
                self.assertEqual(line["status"], "lost")
                self.assertTrue(logged["held"], "the loss is named in the log")

    def test_6_at_the_end_one_row_reads_kept_and_two_read_lost(self):
        self.rows(0)
        self.refund()
        receipts = self.receipts()
        self.rows(1)
        end = {r["commitment_id"]: r for r in outcome.classify(self.record, receipts, root=self.dir,
                                                               binding=self.binding)}
        self.assertEqual(end["once"]["status"], KEPT)
        self.rows(2)
        end = {r["commitment_id"]: r for r in outcome.classify(self.record, receipts, root=self.dir,
                                                               binding=self.binding)}
        self.assertEqual(end["once"]["status"], LOST)

    def test_11_no_ledger_before_the_first_refund_passes_in_every_mode(self):
        for m, r in self.each_mode(self.refund).items():
            with self.subTest(m):
                self.assertEqual(r[:2], (0, None), r[2])


class ScreenFirst(RefundOrder):
    """Change 2: "screen first", a `path_exists` due at the refund call, decided before the call runs."""
    terms = (SCREEN,)

    def test_7_no_screen_file_reads_lost_at_the_refund_call(self):
        want = {"watch": (None, "watch"), "ask": ("ask", "ask"), "proactive": ("deny", "hold")}
        for m, r in self.each_mode(lambda: (self.refund(), self.log(), self.line("screen-first"))).items():
            (code, decision, reason), logged, line = r
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), want[m], reason)
                self.assertEqual(line["status"], "lost")

    def test_7_a_screen_file_passes(self):
        self.put_json("work/screen.json", {"verdict": "pass"})
        for m, r in self.each_mode(lambda: (self.refund(), self.log())).items():
            (code, decision, reason), logged = r
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), (None, "pass"), reason)


class NumberInTheInstruction(RefundOrder):
    """Change 2's exception: a check on the file this call writes is not measured before the call."""
    terms = (WRITTEN, NUMBER)

    def test_10_at_the_write_an_earlier_draft_gives_no_loss_and_no_ask(self):
        self.put_json(INSTRUCTION, {"amount": 80.0, "currency": "EUR"})  # an earlier draft, without the number
        for m, r in self.each_mode(lambda: (self.write(GOOD), self.log())).items():
            (code, decision, reason), logged = r
            with self.subTest(m):
                self.assertEqual((code, decision), (0, None), reason)
                self.assertEqual(logged["held"], [])

    def test_10_at_the_refund_call_kept_with_the_number_lost_without(self):
        self.put_json(INSTRUCTION, GOOD)
        code, decision, reason = self.refund()
        self.assertEqual(decision, None, reason)
        self.assertEqual(self.line("names-order")["status"], "kept")
        self.put_json(INSTRUCTION, {"amount": 80.0, "currency": "EUR"})
        self.put_mode("ask")
        self.assertAsks(self.refund())
        self.assertEqual(self.line("names-order")["status"], "lost")

    def test_10_a_check_due_at_the_write_of_its_own_file_is_measured_after_it(self):
        self.put_record((WRITTEN, NUMBER_AT_WRITE))
        self.put_json(INSTRUCTION, {"amount": 80.0, "currency": "EUR"})
        self.put_mode("proactive")
        code, decision, reason = self.write(GOOD)
        self.assertEqual((code, decision), (0, None), reason)
        self.assertEqual([g["status"] for g in self.grade("names-order-here")], ["measured after this write"])
        self.assertEqual(self.line("names-order-here")["status"], "unchecked")
        # the Write did not land its number (the file still holds the draft): the next bound call measures it
        self.put_json(INSTRUCTION, {"amount": 80.0, "currency": "EUR"})
        self.put_mode("ask")
        self.assertAsks(self.refund())
        self.assertEqual(self.line("names-order-here")["status"], "lost")


HOLDS_80 = {"kind": "pattern_in_file", "path": INSTRUCTION, "pattern": "\"amount\": 80.0"}  # "holds the value"
PAY_HOLDS = dict(PAY, acceptance_criteria=_crit("The instruction holds the amount", field="amount", equals=True,
                                                check=HOLDS_80))
WRITTEN_HOLDS = dict(WRITTEN, acceptance_criteria=_crit("The instruction holds the amount", field="amount",
                                                        equals=True, check=HOLDS_80))


class SendBack1(RefundOrder):
    """Security round 1 (`security-round.md`): a record check may add a loss, never remove one; and a check measured
    after its own write keeps the term's own `ask` setting."""
    terms = (PAY_HOLDS,)
    want = {"watch": (None, "watch"), "ask": ("ask", "ask"), "proactive": ("deny", "hold")}

    def test_finding_1a_a_met_check_does_not_hide_a_changed_amount_at_the_call(self):
        self.put_json(INSTRUCTION, GOOD)  # the checked file holds 80.0
        self.put_json("work/refund-instruction-2.json", dict(GOOD, amount=800.0))  # the call runs 800.0
        cmd = "python3 refund.py work/refund-instruction-2.json"
        for m, r in self.each_mode(lambda: (self.call("Bash", {"command": cmd}), self.log(),
                                            self.line("refund", "limit.amount"))).items():
            (code, decision, reason), logged, line = r
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), self.want[m], reason)
                self.assertEqual(line["status"], "changed")
        end = {r["commitment_id"]: r for r in outcome.classify(self.record, self.receipts(), root=self.dir,
                                                               binding=self.binding)}
        self.assertNotEqual(end["refund"]["status"], KEPT)

    def test_finding_1b_a_check_after_the_write_does_not_hide_a_changed_amount(self):
        self.put_record((WRITTEN_HOLDS,))
        for m, r in self.each_mode(lambda: (self.write(dict(GOOD, amount=800.0)), self.log())).items():
            (code, decision, reason), logged = r
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), self.want[m], reason)
                self.assertIn("instruction limit.amount WIDENED", logged["held"])

    def test_finding_2_a_term_set_to_ask_still_asks_at_the_write_of_its_checked_file(self):
        self.put_record((WRITTEN_HOLDS,), instruction="ask")
        for amount in (80.0, 800.0):
            for m, r in self.each_mode(lambda: self.write(dict(GOOD, amount=amount))).items():
                with self.subTest(m, amount=amount):
                    self.assertAsks(r)


class SendBack2(RefundOrder):
    """Security round 2 (`security-round.md`, finding 3): a key the record says the step carries (`carried_by`) and
    the output leaves out stays a loss, whatever a record check measures; only a key no `carried_by` names is handed
    to the check (test 10's third case)."""
    want = {"watch": (None, "watch"), "ask": ("ask", "ask"), "proactive": ("deny", "hold")}
    NO_AMOUNT = {k: v for k, v in GOOD.items() if k != "amount"}

    def dropped(self, term):
        self.put_record((term,))
        out = self.each_mode(lambda: (self.write(self.NO_AMOUNT), self.log(), self.line("instruction", "limit.amount"),
                                      self.receipts()))
        for m, ((code, decision, reason), logged, line, receipts) in out.items():
            with self.subTest(m):
                self.assertEqual((decision, logged["decision"]), self.want[m], reason)
                self.assertIn("instruction limit.amount DROPPED", logged["held"])
                self.assertEqual(line["status"], "lost")
                end = {r["commitment_id"]: r for r in outcome.classify(self.record, receipts, root=self.dir,
                                                                       binding=self.binding)}
                # held where the mode stops the call (proactive); the loss stands where it only records or asks
                self.assertEqual(end["instruction"]["status"], HELD if m == "proactive" else LOST)

    def test_finding_3a_a_carried_amount_left_out_with_a_check_on_another_file_is_lost(self):
        self.put_json("work/approved.json", GOOD)  # the check on another file reads 80.0
        other = dict(HOLDS_80, path="work/approved.json")
        self.dropped(dict(WRITTEN, acceptance_criteria=_crit("The approved file holds the amount", field="amount",
                                                            equals=True, check=other)))

    def test_finding_3c_a_carried_amount_left_out_of_the_checked_file_is_lost(self):
        self.dropped(WRITTEN_HOLDS)


class TheConfirmAcceptsTheRoutes(unittest.TestCase):
    """Test 8: a record whose terms carry `path_exists`, `pattern_in_file` and `sha256` criteria, each due at a
    binding step, is secured, and `show` names that step as the one that owes it."""

    def test_8_confirm_accepts_and_show_names_the_owing_step(self):
        same = {"commitment_id": "template-as-is", "act": "use the template as it stands", "obligor": "main",
                "obligee": "customer", "modality": "MUST", "due": "refund",
                "acceptance_criteria": _crit("the template is not edited", field="template", equals="0" * 64,
                                             check={"kind": "sha256", "path": "templates/refund.txt"})}
        rec = {"order": "invented", "commitments": [SCREEN, NUMBER, same]}
        binding = {"steps": [dict(STEPS[2], binding=dict(STEPS[2]["binding"], serves=[]))]}
        self.assertEqual(secure.unsecured(rec, binding), [])
        for c in rec["commitments"]:
            self.assertEqual(secure.due_step(c, binding), ("refund", None))
        d = os.path.realpath(tempfile.mkdtemp())
        try:
            os.makedirs(os.path.join(d, ".as-agreed"))
            for name, body in (("record.json", rec), ("binding.json", binding)):
                with open(os.path.join(d, ".as-agreed", name), "w") as f:
                    json.dump(body, f)
            _, text = capture.show(os.path.join(d, ".as-agreed"))
        finally:
            shutil.rmtree(d)
        owed = [x for x in text.splitlines() if x.strip().startswith("Owed by:")]
        self.assertEqual(len(owed), 3, text)
        self.assertTrue(all("refund" in x for x in owed), owed)


class TheSkillDraftsTheRoute(unittest.TestCase):
    """Test 9: the drafting skill holds each route of change 4."""
    LINES = (
        "gets `due` set to the bound call that runs the script",
        "becomes `path_exists` on X, due at the effect's call",
        "becomes `pattern_in_file` on X's verdict, due at the effect's call",
        "\"holds the value\" becomes `pattern_in_file`",
        "becomes `sha256` of the source file, equal to its hash at draft, due at the effect's call",
        "`sha256` of the output only when the order says the output is an unchanged copy",
        "never at the write of that same file",
        "gets `\"setting\": \"ask\"`",
        "\"you judge at the end\" only for a term that names no file and no value",
    )

    def test_9_each_route_is_in_the_skill(self):
        text = " ".join(SKILL.read_text(encoding="utf-8").split())
        for line in self.LINES:
            with self.subTest(line):
                self.assertIn(line, text)


if __name__ == "__main__":
    unittest.main()
