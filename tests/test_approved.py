"""What the person approved, kept by code (ASAG-316): the plugin's UserPromptSubmit keeps each prompt and its
PostToolUse on AskUserQuestion keeps each question with the answer the person chose or typed, in the project's
`.as-agreed/approved.jsonl`. At confirm, `as-agreed show` and the confirm question list each kept item with a must cue
beside the term whose `said` quotes it, and an item no term quotes as "approved, not in the record", at the top.
Code only shows: nothing here decides or holds. Every order below is invented."""
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import approved, capture  # noqa: E402

PROMPT_SH = ROOT / "hooks" / "prompt-submit.sh"
# ASAG-556: approved.sh is gone; the one PostToolUse command routes an AskUserQuestion post to the approved
# module, so its contract is tested as that module runs from the plugin's src, exactly as the command runs it.
APPROVED_CMD = 'cd "' + str(ROOT / "src") + '" && python3 -m as_agreed.approved'
SH = shutil.which("sh")

RU_ORDER = ("Найди гранты для нашей лаборатории и сведи их в таблицу.\n"
            "Не более 5 грантов; сумма каждого не менее 5000 евро.\n"
            "Срок подачи до 2027-03-01.")
RU_QUESTIONS = [{"question": "Какие страны брать?", "header": "Регион", "multiSelect": False,
                 "options": [{"label": "Только Европа", "description": ""}, {"label": "Весь мир", "description": ""}]},
                {"question": "Сколько источников проверить на каждый грант?", "header": "Проверка",
                 "multiSelect": False,
                 "options": [{"label": "Не меньше 2", "description": ""}, {"label": "Один", "description": ""}]}]
RU_ANSWERS = {"Какие страны брать?": "Только Европа",
              "Сколько источников проверить на каждый грант?": "Не меньше 2"}

EN_ORDER = "Book a hotel in Lisbon for the offsite. At most 300 euros a night, and it must be within 2 km of the venue."
EN_QUESTIONS = [{"question": "Which nights?", "header": "Dates", "multiSelect": False,
                 "options": [{"label": "14 to 16 May", "description": ""}, {"label": "21 to 23 May", "description": ""}]}]
EN_ANSWERS = {"Which nights?": "14 to 16 May"}


def term(cid, act, said, limit=None):
    c = {"commitment_id": cid, "act": act, "obligor": "agent", "obligee": "lab", "modality": "MUST", "said": said}
    if limit:
        c["limit"] = limit
    return c


def ru_record(drop_region):
    cs = [term("count", "at most 5 grants", {"limit.count": "Не более 5 грантов"}, {"count": {"max": 5}}),
          term("amount", "each grant at least 5000 EUR", {"limit.amount": "сумма каждого не менее 5000 евро"},
               {"amount": {"min": 5000, "unit": "EUR"}}),
          term("deadline", "deadline until 2027-03-01", {"limit.deadline": "Срок подачи до 2027-03-01"},
               {"deadline": {"until": "2027-03-01"}}),
          term("sources", "check at least 2 sources per grant", {"limit.sources": "Не меньше 2"},
               {"sources": {"min": 2}}),
          term("region", "Europe only", {"limit.region": "Только Европа"}, {"region": {"in": ["Europe"]}})]
    if drop_region:
        cs = cs[:-1]
    return {"order": RU_ORDER, "commitments": cs}


def en_record():
    return {"order": EN_ORDER, "commitments": [
        term("price", "at most 300 EUR a night", {"limit.price": "At most 300 euros a night"},
             {"price": {"max": 300, "unit": "EUR"}}),
        term("distance", "within 2 km of the venue", {"limit.distance": "within 2 km of the venue"},
             {"distance": {"max": 2}}),
        term("nights", "the nights of 14 to 16 May", {"limit.nights": "14 to 16 May"},
             {"nights": {"from": "2027-05-14", "until": "2027-05-16"}})]}


def prompt_event(text):
    return {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": text}


def answer_event(questions, answers):
    return {"hook_event_name": "PostToolUse", "session_id": "s1", "tool_name": "AskUserQuestion",
            "tool_use_id": "t1", "tool_input": {"questions": questions},
            "tool_response": {"questions": questions, "answers": answers}}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.folder = self.dir / ".as-agreed"
        self.home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.home), True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(self.dir)})
        env.start()
        self.addCleanup(env.stop)

    def ledger(self, project=None):
        return Path(approved.ledger_path(str(project or self.dir)))

    def write_record(self, rec):
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps({"steps": [
            {"tool": "Write", "path": "*/out.json", "json": "content",
             "binding": {"serves": [c["commitment_id"] for c in rec["commitments"]], "kind": "takes_effect",
                         "author": "agent"}}]}), encoding="utf-8")

    def entries(self):
        path = self.ledger()
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Cues(unittest.TestCase):
    def test_must_cues_in_english_and_russian(self):
        for text in ("At most 300 euros a night", "it must be within 2 km", "never on a weekend", "14 to 16 May",
                     "Не более 5 грантов", "Срок подачи до 2027-03-01", "Только Европа", "Не меньше 2",
                     "отчёт обязательно в пятницу", "нельзя писать людям", "no later than Friday", "only in Europe"):
            self.assertTrue(approved.has_cue(text), text)

    def test_no_cue(self):
        for text in ("Find grants for our lab and put them in a table", "Таблица CSV", "Весь мир", "sounds good"):
            self.assertFalse(approved.has_cue(text), text)

    def test_a_prompt_is_cut_into_items(self):
        items = approved.items([{"kind": "prompt", "text": RU_ORDER}])
        self.assertEqual([i.text for i in items if i.must],
                         ["Не более 5 грантов", "сумма каждого не менее 5000 евро.", "Срок подачи до 2027-03-01."])


class Ledger(Base):
    def test_a_prompt_is_kept(self):
        self.assertTrue(approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir)))
        rows = self.entries()
        self.assertEqual([(r["kind"], r["text"]) for r in rows], [("prompt", EN_ORDER)])
        self.assertIn("time", rows[0])

    def test_the_ledger_is_private_and_outside_the_project(self):
        """Security finding 2: the person's words go to a folder only they can read, keyed by the project path; the
        project folder gets no new file."""
        approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir))
        approved.keep_answers(answer_event(EN_QUESTIONS, EN_ANSWERS), str(self.dir))
        self.assertEqual(list(self.dir.iterdir()), [])
        path = self.ledger()
        self.assertTrue(str(path).startswith(str(self.home) + os.sep), path)
        self.assertNotIn(str(self.dir), str(path))
        if hasattr(os, "getuid"):
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(os.stat(path.parent).st_mode), 0o700)
        self.write_record(ru_record(drop_region=True))
        approved.keep_prompt(prompt_event(RU_ORDER), str(self.dir))
        approved.keep_answers(answer_event(RU_QUESTIONS, RU_ANSWERS), str(self.dir))
        self.assertEqual(sorted(p.name for p in self.folder.iterdir()), ["binding.json", "record.json"])
        code, text = capture.confirm_text(str(self.folder))
        self.assertIn("Только Европа (your answer): approved, not in the record", text)

    def test_two_projects_keep_two_ledgers(self):
        other = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(other), True)
        approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir))
        self.assertNotEqual(self.ledger(), self.ledger(other))
        self.assertFalse(self.ledger(other).exists())

    def test_a_link_at_the_ledger_is_not_written_through(self):
        target = self.home / "elsewhere.txt"
        target.write_text("")
        self.ledger().parent.mkdir(parents=True, mode=0o700)
        os.symlink(str(target), str(self.ledger()))
        self.assertFalse(approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir)))
        self.assertEqual(target.read_text(), "")

    def test_click_answers_are_kept_with_their_questions(self):
        self.assertEqual(approved.keep_answers(answer_event(RU_QUESTIONS, RU_ANSWERS), str(self.dir)), 2)
        rows = self.entries()
        self.assertEqual([(r["kind"], r["question"], r["text"]) for r in rows],
                         [("answer", q, a) for q, a in RU_ANSWERS.items()])
        self.assertEqual(rows[0]["options"], ["Только Европа", "Весь мир"])

    def test_typed_words_are_kept(self):
        typed = {"Which nights?": "the 15th only, one night"}
        approved.keep_answers(answer_event(EN_QUESTIONS, typed), str(self.dir))
        self.assertEqual(self.entries()[0]["text"], "the 15th only, one night")

    def test_no_answers_writes_nothing(self):
        self.assertEqual(approved.keep_answers(answer_event(EN_QUESTIONS, {}), str(self.dir)), 0)
        self.assertFalse(self.ledger().exists())
        self.assertEqual(approved.keep_answers({"tool_name": "Bash", "tool_input": {}}, str(self.dir)), 0)

    def test_after_confirm_answers_are_not_kept_but_a_new_prompt_is(self):
        rec = en_record()
        rec["confirmed_by"], rec["confirmed_at"] = "the person", "2026-12-03T00:00:00Z"
        self.write_record(rec)
        self.assertEqual(approved.keep_answers(answer_event(EN_QUESTIONS, EN_ANSWERS), str(self.dir)), 0)
        self.assertTrue(approved.keep_prompt(prompt_event("Also: never a room below the third floor."),
                                             str(self.dir)))
        self.assertEqual([r["kind"] for r in self.entries()], ["prompt"])


class Coverage(Base):
    def keep_ru(self):
        approved.keep_prompt(prompt_event(RU_ORDER), str(self.dir))
        approved.keep_answers(answer_event(RU_QUESTIONS, RU_ANSWERS), str(self.dir))

    def test_a_dropped_answer_is_named_missing_at_confirm(self):
        self.keep_ru()
        self.write_record(ru_record(drop_region=True))
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        head = text.split("\n\n")[1]
        self.assertIn("Approved, not in the record (1)", head)
        self.assertIn("Только Европа (your answer)", head)
        self.assertNotIn("Не меньше 2", head)
        self.assertIn("approved, not in the record", text)

    def test_a_complete_record_shows_none_missing(self):
        self.keep_ru()
        self.write_record(ru_record(drop_region=False))
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        self.assertNotIn("not in the record", text)
        self.assertIn("Approved and quoted (5)", text)
        self.assertIn("region limit.region", text)

    def test_show_lists_them_too(self):
        self.keep_ru()
        self.write_record(ru_record(drop_region=True))
        code, text = capture.show(str(self.folder))
        self.assertEqual(code, 0)
        self.assertIn("Approved, not in the record (1)", text)
        self.assertLess(text.index("Approved, not in the record"), text.index("count  MUST"))

    def test_an_item_with_two_numbers_and_one_quoted_is_missing(self):
        approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir))
        rec = en_record()
        rec["commitments"] = rec["commitments"][:1]
        self.write_record(rec)
        missing, covered = approved.coverage(rec, approved.items(approved.load(str(self.dir))))
        self.assertEqual([m.text for m in missing], ["and it must be within 2 km of the venue."])
        self.assertEqual([(c[1], c[2]) for c in covered], [("price", "limit.price")])

    def test_english_order_and_answer_complete(self):
        approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir))
        approved.keep_answers(answer_event(EN_QUESTIONS, EN_ANSWERS), str(self.dir))
        rec = en_record()
        self.write_record(rec)
        missing, covered = approved.coverage(rec, approved.items(approved.load(str(self.dir))))
        self.assertEqual(missing, [])
        self.assertEqual(len(covered), 3)

    def test_no_ledger_changes_nothing(self):
        self.write_record(en_record())
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(code, 0)
        self.assertNotIn("Approved", text)

    def test_hidden_characters_in_kept_words_are_escaped(self):
        approved.keep_prompt(prompt_event("Pay at most 5 ‮dollars"), str(self.dir))
        self.write_record(en_record())
        code, text = capture.confirm_text(str(self.folder))
        self.assertNotIn("‮", text)
        self.assertIn("\\u202e", text)


class Milestone2(Base):
    """Milestone 2: a quote of a click answer is not marked "not in the order"; a dismissed card's typed reply is kept."""

    def not_in_order(self, text):
        return [line for line in text.splitlines() if "these words are not in the order" in line]

    def test_a_quoted_click_answer_is_not_marked_not_in_the_order(self):
        approved.keep_prompt(prompt_event(RU_ORDER), str(self.dir))
        approved.keep_answers(answer_event(RU_QUESTIONS, RU_ANSWERS), str(self.dir))
        self.write_record(ru_record(drop_region=False))
        for code, text in (capture.confirm_text(str(self.folder)), capture.show(str(self.folder))):
            self.assertEqual(code, 0)
            self.assertEqual(self.not_in_order(text), [], text)

    def test_words_in_neither_the_order_nor_the_ledger_keep_the_mark(self):
        approved.keep_prompt(prompt_event(RU_ORDER), str(self.dir))
        approved.keep_answers(answer_event(RU_QUESTIONS, RU_ANSWERS), str(self.dir))
        rec = ru_record(drop_region=False)
        rec["commitments"][4]["said"]["limit.region"] = "Только Азия"
        self.write_record(rec)
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(len(self.not_in_order(text)), 1, text)

    def test_with_no_ledger_a_quoted_answer_keeps_the_mark(self):
        self.write_record(ru_record(drop_region=False))
        code, text = capture.confirm_text(str(self.folder))
        self.assertEqual(len(self.not_in_order(text)), 2, text)

    def test_a_dismissed_card_keeps_the_typed_response(self):
        for where in ("tool_response", "tool_input"):
            ev = answer_event(EN_QUESTIONS, {})
            ev[where] = dict(ev[where], response="only the night of the 15th, under 250 euros")
            if where == "tool_input":
                ev["tool_response"] = {}
            sub = self.dir / where
            sub.mkdir()
            self.assertEqual(approved.keep_answers(ev, str(sub)), 1, where)
            rows = [json.loads(x) for x in self.ledger(sub).read_text().splitlines()]
            self.assertEqual([(r["kind"], r["question"], r["text"]) for r in rows],
                             [("answer", "Which nights?", "only the night of the 15th, under 250 euros")])

    def test_a_dismissed_reply_shows_as_approved_not_in_the_record(self):
        ev = answer_event(EN_QUESTIONS, {})
        ev["tool_response"]["response"] = "under 250 euros a night"
        approved.keep_answers(ev, str(self.dir))
        self.write_record(en_record())
        code, text = capture.confirm_text(str(self.folder))
        self.assertIn("under 250 euros a night (your answer): approved, not in the record", text)


class LargeLedger(Base):
    """Security finding 1: the confirm question is built inside the PreToolUse hook's 30 s, so a large ledger must not
    slow it: coverage is linear, only the ledger's newest part is read, the lists are capped, and a confirm clears the
    ledger it showed."""

    def terminal(self, typed):
        """A pseudo-terminal the person types `typed` into, its output drained (as tests/test_capture.py)."""
        import threading
        master, slave = os.openpty()
        os.write(master, typed.encode("utf-8"))

        def drain():
            while True:
                try:
                    if not os.read(master, 4096):
                        return
                except OSError:
                    return

        threading.Thread(target=drain, daemon=True).start()
        self.addCleanup(lambda: (os.close(slave), os.close(master)))
        return os.ttyname(slave)

    def fill(self, n=100):
        said = ["at most 300 euros a night", "within 2 km of the venue", "14 to 16 May", "no more than 5 rooms",
                "until 2027-05-01", "only in Lisbon", "every guest", "at least 3 stars"]
        rec = {"order": "Book rooms. " + "; ".join(said), "commitments": [
            term(f"c{i}", s, {f"limit.v{i}": s}, {f"v{i}": {"max": i + 1}}) for i, s in enumerate(said)]}
        self.write_record(rec)
        for k in range(n):
            lines, i = [], 0
            while sum(len(x) + 1 for x in lines) < 19900:
                lines.append(f"Item {k}-{i}: price {i * 7 % 500}, qty {i % 9}, date 2026-{i % 12 + 1:02d}-"
                             f"{i % 28 + 1:02d}, at most 300 euros a night")
                i += 1
            approved.keep_prompt(prompt_event("\n".join(lines)[:20000]), str(self.dir))
        return rec

    def test_a_2mb_ledger_builds_the_confirm_within_3_seconds(self):
        self.fill()
        t = time.monotonic()
        code, text = capture.confirm_text(str(self.folder))
        took = time.monotonic() - t
        self.assertEqual(code, 0)
        self.assertLess(took, 3.0, f"{took:.1f} s")
        self.assertLess(len(text), 20000)

    def test_the_lists_are_capped_with_a_count(self):
        self.fill(2)
        code, text = capture.confirm_text(str(self.folder))
        top = [x for x in text.splitlines() if x.endswith("approved, not in the record")]
        self.assertEqual(len(top), approved.DIALOG_ITEMS)  # the dialog caps at 5 one-liners (ASAG-367)
        self.assertRegex(text, r"and \d+ more not in the record")

    def test_a_confirm_clears_the_ledger_it_showed(self):
        approved.keep_prompt(prompt_event(EN_ORDER), str(self.dir))
        shutil.copytree(str(ROOT / "examples" / "plugin-hold" / ".as-agreed"), str(self.folder))
        rec = json.loads((self.folder / "record.json").read_text())
        for k in ("confirmed_by", "confirmed_at", "confirmed_sha256", "binding_sha256"):
            rec.pop(k, None)
        (self.folder / "record.json").write_text(json.dumps(rec))
        capture.write_confirm(str(self.folder), "the demo")  # the demo's confirm is not the person's: kept
        self.assertEqual(len(approved.load(str(self.dir))), 1)
        (self.folder / "record.json").write_text(json.dumps(rec))
        code, text = capture.confirm(str(self.folder), tty=self.terminal("the person\n"))
        self.assertEqual(code, 0, text)
        self.assertEqual(approved.load(str(self.dir)), [])
        approved.keep_prompt(prompt_event("Also: never a room below the third floor."), str(self.dir))
        self.assertEqual([e["text"] for e in approved.load(str(self.dir))],
                         ["Also: never a room below the third floor."])


@unittest.skipIf(SH is None, "no sh")
class Hooks(Base):
    def run_sh(self, script, event):
        env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS")}
        env.update(CLAUDE_PLUGIN_ROOT=str(ROOT), CLAUDE_PROJECT_DIR=str(self.dir))
        return subprocess.run([SH, str(script)], input=json.dumps(event).encode(), capture_output=True, env=env,
                              cwd=str(self.dir), timeout=30)

    def run_approved(self, event):
        env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS")}
        env.update(CLAUDE_PROJECT_DIR=str(self.dir))
        return subprocess.run([SH, "-c", APPROVED_CMD], input=json.dumps(event).encode(), capture_output=True,
                              env=env, cwd=str(self.dir), timeout=30)

    def test_the_prompt_hook_keeps_the_prompt_and_still_adds_its_line(self):
        p = self.run_sh(PROMPT_SH, prompt_event(RU_ORDER))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("draft the record", json.loads(p.stdout)["hookSpecificOutput"]["additionalContext"])
        self.assertEqual(self.entries()[0]["text"], RU_ORDER)

    def test_the_answer_hook_keeps_the_answers_and_prints_nothing(self):
        p = self.run_approved(answer_event(RU_QUESTIONS, RU_ANSWERS))
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, b"")
        self.assertEqual(len(self.entries()), 2)

    def test_bad_input_never_stops_anything(self):
        for run in (lambda e: self.run_sh(PROMPT_SH, e), self.run_approved):
            p = run({"not": "json"})
            self.assertEqual(p.returncode, 0, p.stderr)

    def test_hooks_json_wires_ask_user_question(self):
        """ASAG-556: the person's answers ride the one PostToolUse entry (no approved.sh of its own); the
        command routes an AskUserQuestion post to the approved module (test_asag556_consents proves the routing)."""
        hooks = json.loads((ROOT / "hooks" / "hooks.json").read_text())["hooks"]["PostToolUse"]
        self.assertEqual(len(hooks), 1)
        rx = re.compile(hooks[0]["matcher"])  # as Claude Code tests a matcher (re.search, not fullmatch)
        self.assertTrue(rx.search("AskUserQuestion"))
        self.assertFalse(rx.search("Read"))
        self.assertIn("pre-tool-use.sh", hooks[0]["hooks"][0]["command"])


class Skill(unittest.TestCase):
    def test_skill_and_prompt_line_ask_for_one_term_per_approved_must_item(self):
        from as_agreed.prompt import LINE
        skill = (ROOT / "skills" / "as-agreed" / "SKILL.md").read_text(encoding="utf-8")
        for text in (skill, LINE):
            self.assertIn("one term for each", text)
            self.assertIn("not checkable by code, you judge at the end", text)


if __name__ == "__main__":
    unittest.main()
