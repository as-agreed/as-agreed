"""ASAG-317: a drafted record reaches the confirm. In the lab (ASAG-313, L1), 64 of 64 refused terms over 16 sessions
lacked only a proof route: each was served by a step, none had a carried key or a criterion. Invented records only.

(a) code derives what it can: the owing step from the binding's `serves`, and a row term's proof route from a key the
    result already carries for another term;
(b) `as-agreed show` prints, per unsecured term, the one thing missing and the exact field to add; the skill and the
    prompt line tell the agent to complete each one before the confirm;
(c) a term code cannot check is filled in as "you judge at the end", the person's own check.
No term is confirmed that the person did not see: the confirm writes what it showed, and names each filled term.
"""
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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import capture, prompt, secure  # noqa: E402
from as_agreed.grades import JUDGMENT  # noqa: E402
from as_agreed.hook import main  # noqa: E402

ORDER = ("List parcels from two depots. Every parcel's region must be one of N1 or N2. Every parcel's weight must be "
         "at most 30 kg. No parcel whose code is on the hold list may be listed. Sort the rows by weight. The list "
         "must have at least 5 rows.")


ROWS_CHECK = {"text": "the list has at least 5 rows", "verification": "machine_checkable", "field": "rows",
              "check": {"kind": "line_count", "path": "outbox/list.json"}}


def drafted(rows_checked=False):
    """The shape the lab's agent drafts: keyed terms, and terms with no key and no criterion. `rows_checked`: the
    row-count term has the check code runs, as `show` asks for it (Reviewer round 1)."""
    def term(cid, act, said, **kw):
        return dict({"commitment_id": cid, "act": act, "obligor": "main-agent", "obligee": "person",
                     "modality": "MUST", "said": {"act": said, "obligee": "the person"}}, **kw)
    return {"order": ORDER, "commitments": [
        term("region", "list only parcels in the allowed regions", "Every parcel's region must be one of N1 or N2",
             limit={"region": {"in": ["N1", "N2"]}}, carried_by={"limit.region": "region"}),
        term("weight", "list only light parcels", "Every parcel's weight must be at most 30 kg",
             limit={"weight": {"max": 30}}, carried_by={"limit.weight": "weight"}),
        term("hold", "leave out parcels on the hold list", "No parcel whose code is on the hold list may be listed",
             limit={"region": {"not_in": ["N9"]}}),
        term("sorted", "sort the rows by weight", "Sort the rows by weight"),
        term("min-rows", "list at least 5 rows", "The list must have at least 5 rows", limit={"rows": {"min": 5}},
             **({"acceptance_criteria": [dict(ROWS_CHECK)]} if rows_checked else {})),
    ]}


def binding():
    return {"steps": [
        {"tool": "Agent", "json": "prompt", "binding": {"serves": ["region", "weight", "hold"], "kind": "sets_terms",
                                                       "author": "main-agent"}},
        {"tool": "Write", "path": "*/outbox/list.json", "json": "content",
         "binding": {"serves": ["region", "weight", "hold", "sorted", "min-rows"], "kind": "takes_effect",
                     "author": "main-agent"}}]}


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        os.makedirs(self.folder)
        self.put(drafted(), binding())
        self.home = tempfile.mkdtemp()  # the approved ledger lives outside the project (ASAG-316)
        self.env = mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir, "HOME": self.home,
                                                "AS_AGREED_HOME": self.home})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.dir)
        shutil.rmtree(self.home)

    def put(self, rec, b=None):
        Path(self.folder, "record.json").write_text(json.dumps(rec, indent=1))
        if b is not None:
            Path(self.folder, "binding.json").write_text(json.dumps(b, indent=1))

    def rec(self):
        return json.loads(Path(self.folder, "record.json").read_text())

    def term(self, rec, cid):
        return next(c for c in rec["commitments"] if c["commitment_id"] == cid)


class A_Derived(Base):
    def test_the_drafted_record_is_unsecured_as_written(self):
        self.assertEqual(secure.unsecured(drafted(), binding()),
                         [("hold", "no proof route"), ("sorted", "no proof route"), ("min-rows", "no proof route")])

    def test_the_owing_step_comes_from_serves_when_the_term_has_none(self):
        for cid in ("hold", "sorted", "min-rows"):
            step, why = secure.due_step(self.term(drafted(), cid), binding())
            self.assertIsNotNone(step, cid)
            self.assertIn("step 2", step)

    def test_a_row_term_is_proven_at_a_key_the_result_already_carries(self):
        done, filled = secure.complete(drafted(), binding())
        self.assertEqual(self.term(done, "hold")["carried_by"], {"limit.region": "region"})
        self.assertIn("code compares", secure.proof_route(self.term(done, "hold")))
        self.assertIn(("hold", "proven by code at the key region, which the result already carries"), filled)

    def test_a_limit_on_a_key_no_term_carries_is_not_given_a_key(self):
        done, _ = secure.complete(drafted(), binding())
        self.assertNotIn("carried_by", self.term(done, "min-rows"))

    def test_the_drafted_record_is_secured_after_completion_and_the_input_is_untouched(self):
        rec = drafted(rows_checked=True)
        done, filled = secure.complete(rec, binding())
        self.assertEqual(secure.unsecured(done, binding()), [])
        self.assertEqual(rec, drafted(rows_checked=True))
        self.assertEqual([cid for cid, _ in filled], ["hold", "sorted"])

    def test_a_typed_value_code_can_check_is_never_made_a_judgment(self):
        """Reviewer round 1, finding 1: a term with a limit or a deadline and no route stays unsecured."""
        done, filled = secure.complete(drafted(), binding())
        self.assertNotIn("min-rows", [cid for cid, _ in filled])
        self.assertNotIn("acceptance_criteria", self.term(done, "min-rows"))
        self.assertEqual(secure.unsecured(done, binding()), [("min-rows", "no proof route")])
        rec = drafted()
        self.term(rec, "sorted")["deadline"] = "2026-12-20"
        done, filled = secure.complete(rec, binding())
        self.assertNotIn("sorted", [cid for cid, _ in filled])

    def test_a_secured_record_is_left_as_it_is(self):
        rec = drafted(rows_checked=True)
        done, _ = secure.complete(rec, binding())
        again, filled = secure.complete(done, binding())
        self.assertEqual((again, filled), (done, []))

    def test_a_should_term_is_not_filled(self):
        rec = drafted()
        self.term(rec, "sorted")["modality"] = "SHOULD"
        done, filled = secure.complete(rec, binding())
        self.assertNotIn("sorted", [cid for cid, _ in filled])
        self.assertNotIn("acceptance_criteria", self.term(done, "sorted"))


class B_ShowSaysWhatToAdd(Base):
    def show(self):
        return "\n".join(capture.show_lines(self.rec(), binding=binding()))

    def test_show_names_the_missing_proof_and_the_exact_field(self):
        text = self.show()
        self.assertIn("MISSING: how it is proven", text)
        self.assertIn('"carried_by": {"limit.<field>": "<key in the result>"}', text)
        self.assertIn('"acceptance_criteria": [{"text": "you judge at the end", "grade": "a person\'s judgment"}]', text)
        self.assertEqual(text.count("MISSING: how it is proven"), 3)

    def test_show_says_what_the_confirm_would_fill_in(self):
        text = self.show()
        self.assertIn("Left as it is, the confirm fills in: proven by code at the key region", text)
        self.assertIn("Left as it is, the confirm fills in: you judge at the end", text)
        self.assertIn("Left as it is, the confirm refuses it: it has a value code can compare. Give the limit's field "
                      "a key in `carried_by`, or add a line_count or count_matches check", text)

    def test_show_names_the_missing_step_and_the_exact_field(self):
        b = binding()
        b["steps"][1]["binding"]["serves"].remove("sorted")
        text = "\n".join(capture.show_lines(self.rec(), binding=b))
        self.assertIn("MISSING: the step that owes it", text)
        self.assertIn('"due": "step 1"', text)
        self.assertIn('"due": "end"', text)

    def test_a_secured_term_has_no_missing_line(self):
        rec, _ = secure.complete(drafted(rows_checked=True), binding())
        text = "\n".join(capture.show_lines(rec, binding=binding()))
        self.assertNotIn("MISSING", text)

    def test_the_skill_and_the_prompt_line_say_complete_then_confirm(self):
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text()
        for text in (skill, prompt.LINE):
            self.assertIn("complete each term it marks MISSING", " ".join(text.split()))
            self.assertIn("only then ask for the confirm", " ".join(text.split()))


class C_ConfirmWritesWhatItShowed(Base):
    def setUp(self):
        super().setUp()
        self.put(drafted(rows_checked=True))

    def test_a_typed_value_with_no_route_is_refused_at_the_confirm(self):
        """Reviewer round 1, finding 1: red on 0db705e, where it was filled as the person's judgment."""
        self.put(drafted())
        before = Path(self.folder, "record.json").read_bytes()
        with self.assertRaises(ValueError) as e:
            capture.write_confirm(self.folder, "someone")
        self.assertIn("(min-rows)", str(e.exception))
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)
        code, text = capture.confirm(self.folder, tty=os.devnull)
        self.assertEqual(code, 2)
        self.assertIn("not secured", text)

    def test_the_dialog_shows_each_filled_term(self):
        code, text = capture.confirm_text(self.folder)
        self.assertEqual(code, 0, text)
        self.assertIn("as-agreed filled in 2 terms before this confirm; read them:", text)
        self.assertIn("sorted: you judge at the end", text)
        self.assertIn("you decide, at the end", text)

    def test_the_terminal_confirm_shows_each_filled_term_before_the_name(self):
        tty = os.path.join(self.dir, "tty")
        Path(tty).write_text("")
        code, text = capture.confirm(self.folder, tty=tty)
        self.assertEqual((code, text), (2, "confirm: no name given; nothing was written"))
        shown = Path(tty).read_text()
        self.assertIn("as-agreed filled in 2 terms before this confirm; read them:", shown)
        self.assertIn("sorted: you judge at the end", shown)
        self.assertEqual(self.rec(), drafted(rows_checked=True))  # nothing written without a name

    def test_the_confirm_writes_the_completed_record(self):
        out = capture.write_confirm(self.folder, "the person")
        rec = self.rec()
        self.assertEqual(out["confirmed_by"], "the person")
        crit = self.term(rec, "sorted")["acceptance_criteria"][0]
        self.assertEqual((crit["text"], crit["grade"], crit["verification"]),
                         ("you judge at the end", JUDGMENT, "human_judged"))
        self.assertEqual(self.term(rec, "hold")["carried_by"], {"limit.region": "region"})
        self.assertEqual(rec["confirmed_sha256"], capture.record_sha256(rec))

    def test_a_term_no_step_owes_is_still_refused_and_nothing_is_written(self):
        b = binding()
        b["steps"][1]["binding"]["serves"].remove("sorted")
        self.put(drafted(rows_checked=True), b)
        before = Path(self.folder, "record.json").read_bytes()
        with self.assertRaises(ValueError) as e:
            capture.write_confirm(self.folder, "someone")
        self.assertIn("not secured", str(e.exception))
        self.assertIn("(sorted)", str(e.exception))
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_the_hook_asks_for_a_drafted_record_and_allow_writes_what_it_showed(self):
        ev = {"session_id": "lab", "hook_event_name": "PreToolUse", "tool_name": "Bash",
              "tool_use_id": "toolu_L1", "tool_input": {"command": "as-agreed show"}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(ev)), 0)
        answer = json.loads(out.getvalue())["hookSpecificOutput"]
        self.assertEqual(answer["permissionDecision"], "ask")
        self.assertIn("as-agreed filled in 2 terms", answer["permissionDecisionReason"])
        post = dict(ev, hook_event_name="PostToolUse", tool_response={"stdout": ""})
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(json.dumps(post)), 0)
        rec = self.rec()
        self.assertTrue(rec.get("confirmed_by"))
        self.assertEqual(self.term(rec, "sorted")["acceptance_criteria"][0]["text"], "you judge at the end")
        self.assertEqual(self.term(rec, "min-rows")["acceptance_criteria"], [ROWS_CHECK])


class D_ConfirmedMeansCheckable(Base):
    """Live sessions on the first head (ASAG-317): both reached the confirm, then the hook could not read the
    confirmed record (a window written as one limit with `from` and `until`) and every checked call stopped."""

    def windowed(self):
        rec, _ = secure.complete(drafted(rows_checked=True), binding())
        self.term(rec, "weight")["limit"] = {"weight": {"min": 1, "max": 30}}
        return rec

    def test_a_term_the_engine_cannot_read_is_not_secured(self):
        found = secure.unsecured(self.windowed(), binding())
        self.assertEqual([cid for cid, _ in found], ["weight"])
        self.assertIn("code cannot read it", found[0][1])

    def test_show_names_the_readable_form(self):
        text = "\n".join(capture.show_lines(self.windowed(), binding=binding()))
        self.assertIn("MISSING: a form code can read", text)
        self.assertIn('One bound per limit: write a window as two terms, one with "from" and one with "until"',
                      text)

    def test_the_confirm_refuses_it_and_writes_nothing(self):
        self.put(self.windowed())
        before = Path(self.folder, "record.json").read_bytes()
        with self.assertRaises(ValueError) as e:
            capture.write_confirm(self.folder, "someone")
        self.assertIn("(weight)", str(e.exception))
        self.assertIn("Missing: a form code can read", str(e.exception))
        self.assertEqual(Path(self.folder, "record.json").read_bytes(), before)

    def test_two_terms_one_bound_each_are_secured(self):
        rec = self.windowed()
        w = self.term(rec, "weight")
        w["limit"] = {"weight": {"max": 30}}
        rec["commitments"].append(dict(w, commitment_id="weight-floor", limit={"weight": {"min": 1}}))
        b = binding()
        b["steps"][1]["binding"]["serves"].append("weight-floor")
        self.assertEqual(secure.unsecured(rec, b), [])


if __name__ == "__main__":
    unittest.main()
