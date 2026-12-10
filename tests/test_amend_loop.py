"""ASAG-371: the amendment loop is one decision, once. The Experience designer's design (ASAG-366, comment
01a24349) is the copy source: the ask, the agent's amend through the sanctioned path, the band that recomputes when
the change lands, and the work resuming with no second question — never a hand-edit of a machine file. Code renders
and counts; it never decides a hold here, and no record or binding format changes. Every order below is invented."""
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, capture, endings, hook, mode  # noqa: E402
from as_agreed.band import run_folder, state  # noqa: E402
from as_agreed.hook import main as hook_main  # noqa: E402
from test_approved import Base, term  # noqa: E402

PAUSED = "Paused — waiting for your answer"


def loop_record():
    """An invented order like his: rows due at the sweep's write, a window the brief cannot prove yet."""
    return {"order": "Sweep the job boards into a positions file for the October report.", "commitments": [
        term("rows", "at least 20 rows, each with a posted date", {"limit.rows": "at least 20 rows"}),
        term("window", "every posted date from 2026-11-01 to 2026-12-04",
             {"limit.window": "posted dates 2026-11-01 to 2026-12-04"})]}


def binding(serves_brief=("rows", "window")):
    """The plan: the brief write and the deliver write; the window terms move off the brief when amended."""
    brief = [c for c in serves_brief]
    deliver = [c for c in ("rows", "window") if c not in brief]
    steps = [{"tool": "Write", "path": "*/positions-draft.json", "json": "content",
              "binding": {"serves": list(brief), "kind": "takes_effect", "author": "agent"}},
             {"tool": "Write", "path": "*/positions.json", "json": "content",
              "binding": {"serves": deliver, "kind": "takes_effect", "author": "agent"}}]
    return {"steps": steps}


def pre_event(path, content, tid="t9", session="s1"):
    return {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": tid,
            "tool_input": {"file_path": path, "content": content}}


def post_event(tid="t9", session="s1"):
    return {"session_id": session, "hook_event_name": "PostToolUse", "tool_name": "Write", "tool_use_id": tid,
            "tool_input": {"file_path": "project/positions-draft.json", "content": "{}"}, "tool_response": {}}


def decision(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def reason(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecisionReason", "")


def asked(answer):
    """The person is asked at this call: the dialog shows as an `ask` whose reason is the confirm's own words."""
    return decision(answer) == "ask" and "Allow confirms" in reason(answer)


def hold_rows(unit="window", field="limit.window"):
    """The ledger of a run whose step was stopped: the term arrived widened, the hold stopped it, Proactive sent
    the step back twice — rows of the shapes the plugin itself writes (the band fixture's shapes)."""
    rows = [
        {"kind": "commitment", "commitment_id": unit, "act": "every posted date inside the window",
         "modality": "MUST", "limit": {"window": {"from": "2026-11-01", "until": "2026-12-04"}},
         "carried_by": [{"field": "limit.window", "key": "posted"}]},
        {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": unit, "field": "act",
         "link": "Write#1@1", "drift_class": "PRESERVED", "reason": "same words under normalisation"},
        {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": unit, "field": field,
         "link": "Write#1@1", "drift_class": "WIDENED", "reason": "2026-12-20 where every posted date is at most "
                                                                 "2026-12-04", "arrived": "2026-12-20"},
        {"kind": "hold", "link": "Write#1@1", "passed": False, "code": 1,
         "policy": {"role": "commit", "on_loss": "hold", "fail_on": ["danger", "dropped_must"]}},
    ]
    for try_n in (1, 2):
        rows.append({"kind": "mode", "mode": "proactive", "action": "redo", "step": "step 1",
                     "link": "Write#1@1", "try": try_n})
    return rows


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class Driver(Base):
    """A live-like project: the hook runs as Claude Code runs it."""

    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(loop_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(binding()), encoding="utf-8")

    def call(self, ev):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = hook_main(json.dumps(ev))
        self.assertEqual(code, 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else {}

    def band(self, session="s1"):
        with open(os.path.join(run_folder(str(self.dir), session), "band.json"), encoding="utf-8") as f:
            return json.load(f)

    def ledger(self, session="s1"):
        return band.read_rows(os.path.join(run_folder(str(self.dir), session), "ledger.jsonl"))

    def amend(self, serves_brief=("rows",)):
        """The agent amends through the sanctioned path: a file-tool edit of the binding, on the person's word."""
        (self.folder / "binding.json").write_text(json.dumps(binding(serves_brief)), encoding="utf-8")


class AmendRoute(Driver):
    """Counterexample 3: no refusal tells the person to edit a machine file; the agent's amend edit goes through,
    and the changed files stay screened — nothing runs until the person confirms the changed version."""

    def test_the_agents_amend_edit_is_not_denied_and_routes_no_file_edit_to_the_person(self):
        capture.write_confirm(str(self.folder), "tester")
        answer = self.call(pre_event(".as-agreed/binding.json", json.dumps(binding(("rows",)))))
        self.assertNotIn(decision(answer), ("deny", "refused"), reason(answer))
        text = reason(answer) + json.dumps(answer)
        self.assertNotIn("they edit the files", text)
        self.assertNotIn("you edit", text)

    def test_the_agent_still_never_writes_the_confirm_itself(self):
        capture.write_confirm(str(self.folder), "tester")
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        rec["confirmed_by"] = "the agent"
        answer = self.call(pre_event(".as-agreed/record.json", json.dumps(rec)))
        self.assertEqual(decision(answer), "deny")
        self.assertIn("only the person", reason(answer))


class OneDecisionOnce(Driver):
    """Counterexamples 1 and 2, live-like: ask once — the person's Allow registers the approved change, the band
    recomputes in the same session, the resolved hold disappears, and no surface asks again."""

    def test_ask_amend_allow_band_recompute_no_second_question(self):
        capture.write_confirm(str(self.folder), "tester")
        band.write_run(str(self.dir), "s1", hold_rows())  # the earlier run: the window term held, the step sent back
        self.assertEqual(self.band()["held"], 1)  # the band shows the hold while it stands
        # the person's ask, the agent's amend (allowed through), the next call asks the person once — in place
        self.amend()
        self.assertNotIn(decision(self.call(pre_event(".as-agreed/binding.json",
                                                     json.dumps(binding(("rows",)))))), ("deny", "refused"))
        answer = self.call(pre_event("other-notes.md", "scratch", tid="t9"))
        self.assertTrue(asked(answer), reason(answer))  # the one question, about the changed plan
        # the person allows: the confirm registers, an amend row lands, the band recomputes — the hold is gone
        posted = self.call(post_event("t9"))
        self.assertIn("confirmed by", json.dumps(posted))  # the Allow says what landed, once
        self.assertIsNone(capture.stale(str(self.folder), json.loads((self.folder / "record.json").read_text(
            encoding="utf-8"))))
        kinds = [r["kind"] for r in self.ledger()]
        self.assertIn("amend", kinds)
        b = self.band()
        self.assertEqual(b["held"], 0)
        self.assertNotIn("redone 2", b["labels_mode"])  # the redo count of the old agreement does not linger
        # no surface asks again about the same revision
        again = self.call(pre_event("other-notes.md", "scratch", tid="t10"))
        self.assertFalse(asked(again), reason(again))
        self.assertNotIn("changed after the person confirmed", reason(again) + json.dumps(again))


class SecondConfirm(Driver):
    """Counterexample 7: a change that differs from what the person approved asks again — the second-confirm path
    stays alive for real deltas."""

    def test_a_further_change_asks_again(self):
        capture.write_confirm(str(self.folder), "tester")
        self.amend()
        self.assertTrue(asked(self.call(pre_event("other-notes.md", "scratch", tid="t1"))))
        self.call(post_event("t1"))
        self.amend(serves_brief=())  # a second, different change: the terms move off the brief entirely
        self.assertTrue(asked(self.call(pre_event("other-notes.md", "scratch", tid="t2"))))


class FixingWords(unittest.TestCase):
    """Counterexample 4: while the agent fixes a hold, the band says so in words — never a bare key, and past
    Proactive's cap it names the person's decision instead of counting retries."""

    def fixing(self, tries):
        rows = hold_rows()
        rows += [{"kind": "mode", "mode": "proactive", "action": "redo", "step": "step 1", "link": "Write#1@1",
                  "try": n} for n in range(3, tries + 1)]
        return state(rows, mode="proactive")

    def test_a_hold_being_fixed_reads_i_am_fixing_it_nothing_needed_from_you(self):
        s = self.fixing(2)
        self.assertTrue(s["why"].startswith("Held — I'm fixing it; nothing needed from you"), s["why"])
        self.assertIn("2026-12-20 where every posted date is at most 2026-12-04", s["why"])

    def test_past_the_cap_the_band_names_the_decision_it_waits_for(self):
        s = self.fixing(3)
        self.assertIn("waiting for your decision", s["why"], s["why"])
        self.assertNotIn("redone 3", s["labels_mode"])
        self.assertIn("sent back 3 times", s["labels_mode"])


class CountersCarryMeaning(Base):
    """Counterexample 5: no bare 0 of N counter — a counter says what is waiting or what was kept."""

    def test_nothing_kept_and_nothing_decided_reads_as_checks_waiting(self):
        rec = {"order": "Sweep the job boards.", "commitments": [
            term("rows", "at least 20 rows", {"limit.rows": "at least 20 rows"}),
            term("window", "posted dates inside the window", {"limit.window": "posted dates in the window"})]}
        self.write_record(rec)
        binding_json = json.loads((self.folder / "binding.json").read_text(encoding="utf-8"))
        s = state([], record=rec, binding=binding_json)
        self.assertEqual(s["labels"][0], "Watching 2 agreed terms", s["labels"])  # ASAG-435 item D2 (S4)
        self.assertNotIn("Kept as agreed 0 of", s["labels"][0])

    def test_a_band_of_only_holds_says_the_steps_stopped_and_nothing_is_needed(self):
        rec = {"order": "Sweep the job boards.", "commitments": [
            term("rows", "at least 20 rows", {"limit.rows": "at least 20 rows"}),
            term("window", "posted dates inside the window", {"limit.window": "posted dates in the window"})]}
        self.write_record(rec)
        binding_json = json.loads((self.folder / "binding.json").read_text(encoding="utf-8"))
        s = state(hold_rows(unit="rows", field="limit.rows"), record=rec, binding=binding_json)
        self.assertEqual(s["labels"][0], "Held 1 of 2 — the steps stopped before they took effect; nothing needed "
                                         "from you", s["labels"])

    def test_a_kept_count_stays_kept_as_agreed(self):
        self.assertIn("Kept as agreed", endings.finished(3, 4))

    def test_a_finished_run_that_kept_nothing_says_what_happened_not_a_naked_zero(self):
        line = endings.finished(0, 2)
        self.assertNotIn("0 of 2", line)
        self.assertIn("Done", line)

    def test_a_held_close_reads_in_one_line_for_the_person(self):
        """ASAG-423 fix run 4b (walk moment 7): the close read "Of 1 terms, none finished kept — 1 were held";
        it now says what was held in the band's own words, singular and plural right."""
        self.assertEqual(endings.finished(0, 1, held=1),
                         "Done. Held 1 of 1 — the step stopped before the change took effect; nothing went through.")
        self.assertEqual(endings.finished(0, 3, held=2),
                         "Done. Held 2 of 3 — the steps stopped before the change took effect; nothing went through.")
        self.assertEqual(endings.finished(0, 1), "Done. Of 1 term, none finished kept.")

    def test_a_held_close_next_to_a_change_names_the_change(self):
        """Reviewer finding 1 on `3a7900c`: with a held term beside one that went through, "nothing went through"
        was false — it hid a change the cornerstone says is always shown."""
        line = endings.finished(0, 2, held=1, changed=1)
        self.assertNotIn("nothing went through", line)
        self.assertIn("1 term changed and went through", line)
        self.assertIn("Held 1 of 2", line)
        self.assertIn("nothing went through", endings.finished(0, 2, held=1, changed=0))
        self.assertIn("2 terms changed and went through", endings.finished(0, 4, held=1, changed=2))

    def test_a_held_close_never_claims_nothing_went_through_unless_every_term_is_held_or_kept(self):
        """Reviewer finding 1 on `02273f0`: a not-proven term's step ran and its effect is unknown, so
        "nothing went through" is a claim no proof backs. The words name each other count; a lost term reads
        "lost", never "changed and went through" — nothing arrived for it."""
        line = endings.finished(0, 2, held=1, not_proven=1)
        self.assertNotIn("nothing went through", line)
        self.assertIn("1 term not proven", line)
        lost = endings.finished(0, 3, held=1, lost=1)
        self.assertNotIn("nothing went through", lost)
        self.assertIn("1 term lost", lost)
        self.assertNotIn("changed and went through", lost)


class PausedNamesQuestion(Base):
    """Counterexample 6: a run that ends for the person's answer ends with the one question named."""

    def test_the_waiting_ending_carries_the_question(self):
        line = endings.paused(question="Do you approve the changed plan?")
        self.assertIn(f"{PAUSED}: Do you approve the changed plan?", line)
        self.assertIn("Nothing runs until you reply", line)

    def test_the_plain_ending_keeps_its_words(self):
        line = endings.paused()
        self.assertIn(PAUSED, line)
        self.assertIn("Nothing runs until you reply", line)

    def test_a_turn_that_ends_on_a_draft_names_the_one_question(self):
        self.write_record(loop_record())
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s-371"})), 0)
        self.assertIn(f"{PAUSED}: ", out.getvalue())
        self.assertIn("?", out.getvalue())

    def test_a_turn_that_ends_on_an_unchanged_amendment_names_the_changed_plan(self):
        self.write_record(loop_record())
        capture.write_confirm(str(self.folder), "tester")
        (self.folder / "binding.json").write_text(json.dumps(binding(("rows",))), encoding="utf-8")
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s-371"})), 0)
        self.assertIn("changed plan", out.getvalue())


class SkillCarriesTheLoop(Base):
    """The skill copy routes the amendment through the sanctioned path: the person's words are the authority, the
    agent edits, one line of diff, the Allow is the same decision, and a differing change asks again."""

    def test_the_skill_names_the_amend_path_and_the_one_decision_rule(self):
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("one decision", skill)
        self.assertIn("never ask them to edit", skill)
        self.assertIn("Everything else unchanged", skill)


if __name__ == "__main__":
    unittest.main()
