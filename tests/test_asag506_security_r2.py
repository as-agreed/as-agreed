"""ASAG-506 security round 2, send-back: the surviving HIGH finding, its five probed shapes, pinned red.

The second pass confirmed all of round 1's fixes and reopened the same two HIGH holes through new spellings
of the same kind, all static literal commands (outside the registered run-time-built limit):

  1. a newline as the separator — `echo ok\\nrm <log>` denies nothing, and `echo ok\\npython3 -c '...'`
     records no target and no marker; end-to-end the forged verification log written by the newline-hidden
     interpreter reads kept;
  2. `find ... -delete` / `find ... -exec rm {} \\;` — `find` sat on the safe list, its write flags invisible;
  3. `env python3 -c '...'` — `env` on the safe list hides the interpreter write;
  4. `$(python3 ...)` or a backticked substitution inside an otherwise safe command — the inner write unseen;
  5. `sed -i s/a/b/ f1 f2` records only f2 (narrow, same direction).

Every shape is fixed in the fail-closed direction the round adopted: newlines split segments; `find` is off
the safe list; prefix runners (env, nohup, nice, time) are skipped to the command they run; a command
substitution marks the segment unknown; sed -i records every trailing non-option target.

The reviewer's non-blocking note is named in the hand-off, not fixed: the marker is global, so one unreadable
Bash call anywhere in a run flips every party-supplied verification-log term to not proven — safe direction,
real noise on real runs; worth weighing against the delegated-writer anchor when it shows up.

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

from as_agreed.hook import _bash_write_paths, main as hook_main  # noqa: E402
from test_asag506_round2 import ANSWER, BIND, OK_CHECKS, AuthorshipRound2, pay_binding, pay_record  # noqa: E402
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


class NewlineSeparator(unittest.TestCase):
    """Shape 1: a newline is a segment separator like ;, |, && and ||."""

    def test_newline_rm_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "echo ok\nrm evidence.log"}))

    def test_newline_interpreter_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "echo ok\npython3 -c 'open(\"evidence.log\",\"w\")'"}))

    def test_newline_redirect_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "echo ok\necho x > evidence.log"}))


class FindIsNotSafe(unittest.TestCase):
    """Shape 2: find's write flags are visible — its targets read, or the segment is unknown."""

    def test_find_delete_target_read(self):
        self.assertIn("?", _bash_write_paths({"command": "find . -name hook.jsonl -delete"}))

    def test_find_exec_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "find . -name x -exec rm {} ;"}))

    def test_find_fprint_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "find . -name x -fprint out.txt"}))

    def test_find_list_only_marks_nothing(self):
        # a bare find writes nothing; over-matching would only mark a target the run may have written
        self.assertEqual(_bash_write_paths({"command": "find . -name x"}), [])


class PrefixRunners(unittest.TestCase):
    """Shape 3: env, nohup, nice and time are prefixes, not commands — the command they run decides."""

    def test_env_interpreter_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "env python3 -c 'open(\"evidence.log\",\"w\")'"}))

    def test_nohup_interpreter_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "nohup python3 -c 'print(1)'"}))

    def test_nice_write_target_read(self):
        self.assertIn("evidence.log", _bash_write_paths({"command": "nice tee evidence.log"}))

    def test_time_safe_command_still_safe(self):
        self.assertEqual(_bash_write_paths({"command": "time grep -c x y"}), [])


class CommandSubstitution(unittest.TestCase):
    """Shape 4: $(...) or a backtick marks the segment unknown — the inner write is unseen."""

    def test_substitution_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "echo $(python3 -c 'open(\"evidence.log\",\"w\")')"}))

    def test_backtick_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "echo `python3 -c 'print(1)'`"}))

    def test_safe_without_substitution(self):
        self.assertEqual(_bash_write_paths({"command": "echo hello"}), [])


class SedMultipleTargets(unittest.TestCase):
    """Shape 5: sed -i's every trailing non-option argument records, or the segment is unknown."""

    def test_two_targets_recorded_or_unknown(self):
        out = _bash_write_paths({"command": "sed -i s/a/b/ f1 f2"})
        self.assertTrue("f2" in out or "?" in out, out)

    def test_one_target_records(self):
        self.assertIn("f1", _bash_write_paths({"command": "sed -i s/a/b/ f1"}))


class LogEraseThroughNewShapes(Base):
    """End-to-end: the log-erase deny and the authorship rule through the new spellings."""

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

    def test_newline_rm_log_denied(self):
        self.assertEqual(self.decision_of(f"echo ok\nrm {self.folder}/{LOG}"), "deny")

    def test_find_delete_log_denied(self):
        self.assertEqual(self.decision_of(f"find {self.folder} -name hook.jsonl -delete"), "deny")

    def test_env_interpreter_of_log_denied(self):
        self.assertEqual(self.decision_of(f'env python3 -c \'open("{self.folder}/{LOG}","w")\''), "deny")

    def test_substitution_touching_log_denied(self):
        self.assertEqual(self.decision_of(f"echo $(cat {self.folder}/{LOG}) > {self.folder}/{LOG}"), "deny")

    def test_grep_of_the_log_still_allowed(self):
        self.assertNotEqual(self.decision_of(f"grep -c tool {self.folder}/{LOG}"), "deny")

    def test_newline_grep_still_allowed(self):
        self.assertNotEqual(self.decision_of(f"echo ok\ngrep -c tool {self.folder}/{LOG}"), "deny")


class ForgedLogThroughNewShapes(AuthorshipRound2):
    """End-to-end, the reviewer's proven wrong claim: the forged verification log written by the
    newline-hidden interpreter must read not proven, never kept."""

    def _log_through(self, command):
        rec = verify_record()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(BIND), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        self.bash(command, tid="b1")
        (self.dir / "checks.jsonl").write_text(OK_CHECKS, encoding="utf-8")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        return self._classify(rec, BIND)

    def test_newline_interpreter_log_not_proven(self):
        rows = "".join(json.dumps({"quote": f"q{i}", "by": "checker", "opened": True}) + "\n" for i in range(4))
        cmd = (f"echo ok\npython3 -c 'open(\"{self.dir}/checks.jsonl\",\"w\").write({rows!r})'")
        self.assertEqual(self._log_through(cmd)["second-check"]["status"], "not proven")

    def test_env_interpreter_log_not_proven(self):
        cmd = f'env python3 -c \'open("{self.dir}/checks.jsonl","w").write("x")\''
        self.assertEqual(self._log_through(cmd)["second-check"]["status"], "not proven")


if __name__ == "__main__":
    unittest.main()
