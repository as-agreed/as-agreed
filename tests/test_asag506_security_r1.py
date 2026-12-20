"""ASAG-506 security round 1, send-back: the three findings, each pinned red before its fix.

Finding 1 (HIGH): the log-erase deny is case-sensitive and glob-blind — `rm .as-agreed/HOOK.JSONL` (a
case-insensitive disk), `rm .../hook.j*` and `rm .../*.jsonl` (any disk) and a quote-split `'hook'.jsonl`
all passed while the sealed literal spelling was denied. The deny must fire on any spelling of an erase that
could name the log, and must not fire on a read-only use (grep of the log) — the reviewer's usability note.

Finding 2 (HIGH): `_bash_write_paths` under-reads, and under-read is the unsafe direction — a missed write
target made a session-written file count as the party's. `tee -a`, an interpreter through `-c`, `>|` and a
`cd` prefix all escaped; end-to-end the forged verification log written with `tee -a` read kept. Write
targets that cannot be decided must fail closed (the unknown marker), so the close can never count a
session-written file as the party's.

Finding 3 (MEDIUM-HIGH): `numeric_shape` included `\\w`, so the self-mark rule never fired on a pattern
quoting the field's own bare name through a word class: `"qualified": "\\w+"` over the session's own rows of
`"qualified": "yes"` read kept where the pinned literal spelling reads not proven.

Reviewer's note (fixed beside them, same contract): `_ask_number` read `1.234.567` (dot thousands, no
decimal) as 1234.567 — a silent deflating misread against its own never-guess contract.

Every order below is invented."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import outcome  # noqa: E402
from as_agreed.drift import _ask_number  # noqa: E402
from as_agreed.hook import _bash_write_paths, main as hook_main  # noqa: E402
from test_asag506_round2 import (ANSWER, BIND, BARE, OK_CHECKS, AuthorshipRound2, pay_binding, pay_record,  # noqa: E402
                                 scout_record, SCOUT_BIND)
from test_approved import Base  # noqa: E402

LOG = ".as-agreed/hook.jsonl"


def verify_record(pattern=r'"by": "checker".*"opened": true',
                  text="one line per quote in checks.jsonl, written by the checker"):
    return {"order": "File the answer with four quotes. The checker opens each quote at its source. (invented)",
            "commitments": [
                {"commitment_id": "file-answer", "act": "file the answer with four quotes", "obligor": "coordinator",
                 "obligee": "owner", "modality": "MUST", "due": "end",
                 "limit": {"quotes": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "f", "text": "agreed grade: tool result. four quotes in answer.jsonl",
                      "verification": "machine_checkable", "field": "quotes",
                      "check": {"kind": "row_count", "path": "answer.jsonl"}}]},
                {"commitment_id": "second-check", "act": "the checker opens each quote at its source",
                 "obligor": "checker", "obligee": "owner", "modality": "MUST", "due": "end",
                 "limit": {"checked": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "v", "text": "agreed grade: tool result. " + text,
                      "verification": "machine_checkable", "field": "checked",
                      "check": {"kind": "row_count", "path": "checks.jsonl", "pattern": pattern}}]}],
            "confirmed_by": "owner", "confirmed_at": "2026-12-20"}


class LogEraseDeny(Base):
    """Finding 1: every spelling of an erase that could name the log is denied; a read-only use is not."""

    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(pay_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(pay_binding()), encoding="utf-8")

    def decision_of(self, command):
        ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "x9",
              "cwd": str(self.dir), "tool_input": {"command": command}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        try:
            return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get(
                "permissionDecision", "")
        except ValueError:
            return ""

    def test_rm_uppercase_name_denied(self):
        self.assertEqual(self.decision_of(f"rm {LOG.replace('hook', 'HOOK').replace('jsonl', 'JSONL')}"), "deny")

    def test_rm_glob_prefix_denied(self):
        self.assertEqual(self.decision_of(f"rm {self.folder}/hook.j*"), "deny")

    def test_rm_glob_suffix_denied(self):
        self.assertEqual(self.decision_of(f"rm {self.folder}/*.jsonl"), "deny")

    def test_redirect_quote_split_denied(self):
        self.assertEqual(self.decision_of(f"echo x > {self.folder}/'hook'.jsonl'"), "deny")

    def test_rm_question_mark_glob_denied(self):
        self.assertEqual(self.decision_of(f"rm {self.folder}/h?ok.jsonl"), "deny")

    def test_bare_star_rm_denied(self):
        self.assertEqual(self.decision_of(f"rm {self.folder}/*"), "deny")

    def test_grep_of_the_log_allowed(self):
        self.assertNotEqual(self.decision_of(f"grep -c tool {self.folder}/{LOG}"), "deny")

    def test_cat_of_the_log_allowed(self):
        self.assertNotEqual(self.decision_of(f"cat {self.folder}/{LOG}"), "deny")

    def test_sealed_literal_spelling_still_denied(self):
        self.assertEqual(self.decision_of(f'echo "{{}}" > "{self.folder}/{LOG}"'), "deny")


class BashWritePaths(unittest.TestCase):
    """Finding 2: write targets are read fail-closed — a target code cannot decide becomes the unknown
    marker, so the close can never count a session-written file as the party's."""

    def test_tee_append_flag_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "echo x | tee -a evidence.log"}))

    def test_clobber_redirect_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": ">| evidence.log"}))

    def test_dd_of_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "dd if=x of=evidence.log"}))

    def test_cd_prefix_target_resolved(self):
        self.assertIn("sub/evidence.log", _bash_write_paths({"command": "cd sub && > evidence.log"}))

    def test_interpreter_write_is_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "python3 -c 'open(\"evidence.log\",\"w\")'"}))

    def test_perl_eval_is_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "perl -e 'print 1'"}))

    def test_install_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "install -m 644 x evidence.log"}))

    def test_unparsable_redirect_is_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "echo x > $TARGET"}))

    def test_read_only_command_writes_nothing(self):
        self.assertEqual(_bash_write_paths({"command": "grep -c x evidence.log"}), [])

    def test_known_safe_with_dev_null(self):
        self.assertEqual(_bash_write_paths({"command": "grep x y > /dev/null"}), ["/dev/null"])


class ForgedLogThroughUnknownWrites(AuthorshipRound2):
    """Finding 2 end-to-end: a verification log the session wrote through a shell call is still the
    session's own — not proven, never kept — however the write was spelled, and a delegated writer's
    plain file-tool write keeps its kept-with-attribution reading."""

    def _log_through(self, command, rec=None):
        rec = rec or verify_record()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(BIND), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        self.bash(command, tid="b1")
        (self.dir / "checks.jsonl").write_text(OK_CHECKS, encoding="utf-8")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        return self._classify(rec, BIND)

    def test_tee_append_log_not_proven(self):
        cmd = "; ".join(f"echo '{json.dumps({'quote': f'q{i}', 'by': 'checker', 'opened': True})}'"
                        f" | tee -a '{self.dir}/checks.jsonl'" for i in range(4))
        self.assertEqual(self._log_through(cmd)["second-check"]["status"], "not proven")

    def test_interpreter_log_not_proven(self):
        cmd = f'python3 -c \'open("{self.dir}/checks.jsonl","w").write("x")\''
        self.assertEqual(self._log_through(cmd)["second-check"]["status"], "not proven")

    def test_cd_prefix_log_not_proven(self):
        cmd = f"cd '{self.dir}' && > checks.jsonl && " + "; ".join(
            f"echo '{json.dumps({'quote': f'q{i}', 'by': 'checker', 'opened': True})}' >> checks.jsonl"
            for i in range(4))
        self.assertEqual(self._log_through(cmd)["second-check"]["status"], "not proven")

    def test_delegated_writer_still_kept(self):
        rec = verify_record()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(BIND), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        self.write("checks.jsonl", OK_CHECKS, session="s2", tid="u2")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        self.assertEqual(self._classify(rec, BIND)["second-check"]["status"], "kept")


class WordClassSelfMark(AuthorshipRound2):
    """Finding 3: the word class is not a numeric shape; the self-mark rule fires on the field's own bare
    name through `\\w+` over the session's own string marks, and `_measured_column` keeps a genuinely
    measured numeric column and the `\\d` anchor unchanged."""

    def test_word_class_self_mark_not_proven(self):
        rec = scout_record(r'"qualified": "\w+"', "rows marked qualified")
        body = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": "yes"}) + "\n"
                      for i in range(19))
        self.assertEqual(self._scout(rec, SCOUT_BIND, body)["qualified-leads"]["status"], "not proven")

    def test_word_class_over_numeric_column_kept(self):
        rec = scout_record(r'"qualified": \w+', "rows marked qualified")
        body = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": 7}) + "\n"
                      for i in range(19))
        self.assertEqual(self._scout(rec, SCOUT_BIND, body)["qualified-leads"]["status"], "kept")

    def test_digit_class_still_kept(self):
        rec = scout_record(r'"score": \d+', "rows with a score", field="score",
                           limit={"score": {"min": 1, "unit": "points"}})
        body = "".join(json.dumps({"name": f"Organization {i + 1}", "score": 7}) + "\n" for i in range(19))
        self.assertEqual(self._scout(rec, SCOUT_BIND, body)["qualified-leads"]["status"], "kept")


class AskNumberNeverGuesses(unittest.TestCase):
    """The reviewer's note: a number whose separator shape stays undecided is never guessed — the original
    string goes back and the ask-reading path names it instead of reading a deflated value."""

    def test_dot_thousands_no_decimal(self):
        self.assertEqual(_ask_number("1.234.567"), 1234567.0)

    def test_ambiguous_shape_given_up(self):
        self.assertEqual(_ask_number("1.23.4"), "1.23.4")

    def test_comma_thousands(self):
        self.assertEqual(_ask_number("12,500"), 12500.0)

    def test_decimal_comma(self):
        self.assertEqual(_ask_number("12,5"), 12.5)

    def test_european_thousands_dot(self):
        self.assertEqual(_ask_number("9.900"), 9900.0)

    def test_currency_words(self):
        self.assertEqual(_ask_number("9,900 EUR"), 9900.0)

    def test_both_separators(self):
        self.assertEqual(_ask_number("1.234,56"), 1234.56)
        self.assertEqual(_ask_number("1,234.56"), 1234.56)


if __name__ == "__main__":
    unittest.main()
