"""ASAG-327: "approved, not in the record" lists only what is really missing. Claude Code's own paste markers and
other tool scaffolding are not approved items (the pasted text inside them is); an item whose every number and key
word a term's value and words carry reads "covered by <term>"; an item a later answer to the same question, or a
later prompt, changed reads "replaced by your later answer" (or prompt); and the person is asked once: a call that
runs `as-agreed show` with other commands, or names the record or the binding, is not where the confirm is asked.
Code only shows; the person decides. Every order below is invented."""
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

from as_agreed import approved, capture  # noqa: E402
from as_agreed.hook import main  # noqa: E402
from test_approved import Base, answer_event, prompt_event, term  # noqa: E402

RU_FIRST = ('Собери список конференций по робототехнике. Минимум 3 источника на каждую.\n'
            '<pasted_content id="p-7f3a91">\n'
            'Список с сайта: подача до 2027-02-15.\n'
            '</pasted_content id="p-7f3a91">')
RU_LATER = "Минимум 5 источников на каждую конференцию."
RU_Q = [{"question": "Сколько конференций и до какой даты?", "header": "Объём", "multiSelect": False,
         "options": [{"label": "Не более 10 конференций, подача до 2027-02-15", "description": ""},
                     {"label": "Сколько найдёшь", "description": ""}]}]
RU_A = {"Сколько конференций и до какой даты?": "Не более 10 конференций, подача до 2027-02-15"}


def ru_record():
    return {"order": RU_FIRST, "commitments": [
        term("count", "at most 10 conferences", {"act": "Собери список конференций по робототехнике"},
             {"count": {"max": 10}}),
        term("deadline", "submission until 2027-02-15", {"limit.deadline": "подача до 2027-02-15"},
             {"deadline": {"until": "2027-02-15"}}),
        term("sources", "at least 5 sources per conference",
             {"limit.sources": "Минимум 5 источников на каждую конференцию"}, {"sources": {"min": 5}})]}


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class Scaffolding(unittest.TestCase):
    def test_paste_markers_are_not_items_and_the_pasted_text_stays(self):
        got = [it.text for it in approved.items([{"kind": "prompt", "text": RU_FIRST}])]
        self.assertFalse([t for t in got if "pasted_content" in t], got)
        self.assertIn("Список с сайта: подача до 2027-02-15.", got)

    def test_other_scaffolding_is_dropped(self):
        text = ("<command-name>/discuss</command-name>\n<command-message>discuss is running 2 steps</command-message>\n"
                "<command-args>at most 4 hotels</command-args>\n"
                "<system-reminder>Today is 2026-12-03, use 3 tools</system-reminder>\nBook by Friday.")
        got = [it.text for it in approved.items([{"kind": "prompt", "text": text}])]
        self.assertEqual(got, ["/discuss", "at most 4 hotels", "Book by Friday."])

    def test_a_paste_marker_in_an_answer_is_dropped_too(self):
        got = approved.items([{"kind": "answer", "question": "q", "text": '<pasted_content id="9">at most 2</pasted_content>'}])
        self.assertEqual([it.text for it in got], ["at most 2"])

    def test_the_words_for_the_order_mark_drop_markers_too(self):
        self.assertNotIn("pasted_content", approved.clean(RU_FIRST))
        self.assertIn("подача до 2027-02-15", approved.clean(RU_FIRST))


class RussianOrder(Base):
    def keep(self):
        approved.keep_prompt(prompt_event(RU_FIRST), str(self.dir), now="2026-12-03T12:00:00Z")
        approved.keep_answers(answer_event(RU_Q, RU_A), str(self.dir), now="2026-12-03T12:01:00Z")
        approved.keep_prompt(prompt_event(RU_LATER), str(self.dir), now="2026-12-03T12:02:00Z")

    def test_nothing_is_missing_and_each_is_named(self):
        self.keep()
        rec = ru_record()
        self.write_record(rec)
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        self.assertNotIn("not in the record", text)
        self.assertNotIn("pasted_content", text.split("The order:")[0])  # the record's own order text is the agent's
        self.assertIn("covered by count, deadline", text)
        self.assertIn("Минимум 3 источника на каждую.", text)
        self.assertIn("replaced by your later prompt", text)

    def test_show_names_them_too(self):
        self.keep()
        self.write_record(ru_record())
        code, text = capture.show(str(self.folder))
        self.assertEqual(code, 0)
        self.assertNotIn("Approved, not in the record", text)
        self.assertIn("covered by count, deadline", text)
        self.assertIn("replaced by your later prompt", text)

    def test_a_term_really_missing_is_still_missing(self):
        self.keep()
        rec = ru_record()
        rec["commitments"] = [c for c in rec["commitments"] if c["commitment_id"] != "count"]
        self.write_record(rec)
        code, text = capture.confirm_text(str(self.folder))
        self.assertIn("Approved, not in the record (1)", text)
        self.assertIn("Не более 10 конференций", text.split("\n\n")[1])

    def test_a_number_with_another_word_is_not_covered(self):
        rec = ru_record()
        kept = approved.items([{"kind": "answer", "question": "Сколько докладчиков?", "text": "Не более 10 докладчиков"}])
        missing, covered = approved.coverage(rec, kept)
        self.assertEqual([m.text for m in missing], ["Не более 10 докладчиков"])

    def test_a_number_against_the_other_direction_is_not_covered(self):
        rec = ru_record()  # sources is a minimum; "не более 5 источников" is a maximum
        kept = approved.items([{"kind": "answer", "question": "?", "text": "Не более 5 источников"}])
        missing, _ = approved.coverage(rec, kept)
        self.assertEqual(len(missing), 1)


class EnglishOrder(Base):
    Q = [{"question": "Price per night?", "header": "Price", "multiSelect": False,
          "options": [{"label": "At most 200 EUR", "description": ""}, {"label": "At most 250 EUR", "description": ""}]}]

    def rec(self):
        return {"order": "Book a hotel in Porto.", "commitments": [
            term("price", "at most 250 EUR a night", {"act": "Book a hotel in Porto"},
                 {"price": {"max": 250, "unit": "EUR"}})]}

    def test_a_later_answer_to_the_same_question_replaces_the_earlier(self):
        approved.keep_prompt(prompt_event("Book a hotel in Porto."), str(self.dir), now="2026-12-03T10:00:00Z")
        approved.keep_answers(answer_event(self.Q, {"Price per night?": "At most 200 EUR"}), str(self.dir),
                              now="2026-12-03T10:01:00Z")
        approved.keep_answers(answer_event(self.Q, {"Price per night?": "At most 250 EUR"}), str(self.dir),
                              now="2026-12-03T10:02:00Z")
        self.write_record(self.rec())
        code, text = capture.confirm_text(str(self.folder))
        self.assertNotIn("not in the record", text)
        self.assertIn("At most 200 EUR (your answer): replaced by your later answer", text)

    def test_an_unrelated_later_prompt_replaces_nothing(self):
        approved.keep_prompt(prompt_event("At most 3 rooms."), str(self.dir), now="2026-12-03T10:00:00Z")
        approved.keep_prompt(prompt_event("At most 250 EUR a night."), str(self.dir), now="2026-12-03T10:01:00Z")
        self.write_record(self.rec())
        code, text = capture.confirm_text(str(self.folder))
        self.assertIn("Approved, not in the record (1)", text)
        self.assertNotIn("replaced", text)

    def test_a_later_item_never_replaces_a_later_one(self):
        kept = approved.items([{"kind": "prompt", "text": "At most 5 sources a city.", "time": "1"},
                               {"kind": "prompt", "text": "At most 3 sources a city.", "time": "2"}])
        rec = {"commitments": [term("other", "something", {"act": "x"}, {"rooms": {"max": 1}})]}
        missing, covered, replaced = approved.sort(rec, kept)
        self.assertEqual([m.text for m in missing], ["At most 3 sources a city."])
        self.assertEqual([(r[0].text, r[1]) for r in replaced], [("At most 5 sources a city.", "prompt")])


class OneAsk(unittest.TestCase):
    EXAMPLE = ROOT / "examples" / "plugin-hold"

    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(self.EXAMPLE / ".as-agreed", self.folder)
        rec = json.loads(Path(self.folder, "record.json").read_text())
        for k in capture.CONFIRM_FIELDS:
            rec.pop(k, None)
        Path(self.folder, "record.json").write_text(json.dumps(rec, indent=1))

    def call(self, command, tid):
        ev = {"session_id": "example", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": tid,
              "tool_input": {"command": command}}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            main(json.dumps(ev))
        got = (json.loads(out.getvalue()) if out.getvalue().strip() else {}).get("hookSpecificOutput") or {}
        return got.get("permissionDecision"), got.get("permissionDecisionReason", "")

    def test_show_chained_with_an_edit_is_refused_not_asked(self):
        for command in ("python3 fix_hash.py && as-agreed show", "as-agreed show; sed -i '' s/a/b/ .as-agreed/record.json",
                        "as-agreed show | tee out.txt", "as-agreed show\npython3 edit.py"):
            decision, why = self.call(command, "toolu_X" + str(len(command)))
            self.assertEqual(decision, "deny", command)
            self.assertIn("`as-agreed show` alone", why)

    def test_show_alone_is_asked(self):
        self.assertEqual(self.call("as-agreed show", "toolu_Y1")[0], "ask")
        self.assertEqual(self.call("cd /x && as-agreed show", "toolu_Y2")[0], "ask")

    def test_skill_and_prompt_line_say_never_in_the_same_call(self):
        from as_agreed.prompt import LINE
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        for text in (skill, LINE):
            self.assertIn("never in the same call as `as-agreed show`", text)


if __name__ == "__main__":
    unittest.main()
