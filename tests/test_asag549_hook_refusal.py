"""ASAG-549: the hook refuses only what really reaches its own log.

Yuri, 2026-12-26, on installed 0.4.6: `git add *` and a one-line `python3 -c` print were denied with
«hook.jsonl is this run's own evidence». The cause: `_could_name_log` read a word that is only glob
characters (`*`, `[`, `?`) as naming the log — an empty literal part matches everything — and when a
command's write targets cannot be read (git, a loop, an interpreter, a heredoc) every word of the
command was tested, so any bare sign refused the call. 157 of 1,447 real Bash calls over three days
were refused; 151 never named the log.

The rule wanted, his words: refuse only when the command really reaches the log — it names
hook.jsonl, or writes or deletes in `.as-agreed/` (also after `cd .as-agreed`); a bare wildcard
outside that folder is never a reason; when in doubt, let the call run and note it on the receipt.

The same fault in the other refusals: a copy command that only named mode.json was refused as a mode
switch. Also closed here: `mv <log> elsewhere` escaped 0.4.6's guard entirely (the destination is
outside the folder and the sources were never read), and `mv` of anything out of the record's folder
deletes it, so mv's sources are read for the folder guard.

Every order below is invented; no real command text is quoted."""
import contextlib
import io
import json
import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import mode  # noqa: E402
from as_agreed.hook import _could_name_log, _bash_write_paths, main as hook_main, HOOK_LOG  # noqa: E402
from test_asag506_round2 import pay_binding, pay_record  # noqa: E402
from test_approved import Base  # noqa: E402

LOG = ".as-agreed/hook.jsonl"
NAMES = tuple(n.casefold() for n in (HOOK_LOG, os.path.join(".as-agreed", HOOK_LOG)))


class Decisions(Base):
    """The full hook decision, as Claude Code sees it, on a confirmed record in the project folder."""

    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(pay_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(pay_binding()), encoding="utf-8")

    def decision_of(self, command, tool="Bash", tool_input=None):
        ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool, "tool_use_id": "x9",
              "cwd": str(self.dir), "tool_input": tool_input or {"command": command}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        try:
            return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get(
                "permissionDecision", "")
        except ValueError:
            return ""


class HarmlessWildcardsPass(Decisions):
    """A bare wildcard outside .as-agreed is never a reason (each was denied by 0.4.6 or is pinned)."""

    def test_git_add_star(self):
        self.assertNotEqual(self.decision_of("git add *"), "deny")

    def test_npm_test_star_flag(self):
        self.assertNotEqual(self.decision_of("npm test --*"), "deny")

    def test_for_loop_over_star(self):
        self.assertNotEqual(self.decision_of("for f in *; do echo \"$f\"; done"), "deny")

    def test_python_print_star(self):
        self.assertNotEqual(self.decision_of("python3 -c 'print(\"*\")'"), "deny")

    def test_python_print_list(self):
        self.assertNotEqual(self.decision_of("python3 -c 'print([x for x in range(3)])'"), "deny")

    def test_markdown_heredoc(self):
        cmd = "python3 - <<'EOF'\n# Heading\n- item with a * star\n**bold**\n[link](x)\nEOF"
        self.assertNotEqual(self.decision_of(cmd), "deny")

    def test_rm_star_in_project_root(self):
        self.assertNotEqual(self.decision_of("rm *"), "deny")

    def test_rm_glob_suffix_in_project_root(self):
        self.assertNotEqual(self.decision_of("rm *.jsonl"), "deny")

    def test_rm_glob_prefix_in_project_root(self):
        self.assertNotEqual(self.decision_of("rm hook.j*"), "deny")

    def test_word_with_unclosed_bracket(self):
        self.assertNotEqual(self.decision_of("echo \"[o\" >> notes.txt"), "deny")

    def test_grep_of_the_log_allowed(self):
        self.assertNotEqual(self.decision_of(f"grep -c tool {LOG}"), "deny")

    def test_cat_of_the_log_allowed(self):
        self.assertNotEqual(self.decision_of(f"cat {LOG}"), "deny")


class CopyNamingModeFilePasses(Decisions):
    """Naming mode.json is not switching it (0.4.6 refused any command naming the file)."""

    def test_copy_mode_json_to_backup(self):
        (self.dir / "backup").mkdir()
        self.assertNotEqual(self.decision_of("cp mode.json backup/"), "deny")

    def test_copy_into_sibbling_named_mode_json(self):
        self.assertNotEqual(self.decision_of("cp a x/mode.json"), "deny")

    def test_copy_mode_json_in_project_root(self):
        self.assertNotEqual(self.decision_of("cp a mode.json"), "deny")

    def test_grep_of_mode_json(self):
        self.assertNotEqual(self.decision_of("grep mode mode.json"), "deny")


class LogReachingStillDenied(Decisions):
    """What really reaches the log, the folder, or the mode file is still refused."""

    def test_rm_log_literal(self):
        self.assertEqual(self.decision_of(f"rm {LOG}"), "deny")

    def test_rm_log_uppercase(self):
        self.assertEqual(self.decision_of(f"rm {LOG.replace('hook', 'HOOK').replace('jsonl', 'JSONL')}"), "deny")

    def test_rm_glob_of_folder(self):
        self.assertEqual(self.decision_of("rm .as-agreed/*"), "deny")

    def test_cd_into_folder_then_rm_star(self):
        self.assertEqual(self.decision_of("cd .as-agreed && rm *"), "deny")

    def test_rm_folder_itself(self):
        self.assertEqual(self.decision_of("rm .as-agreed"), "deny")

    def test_rm_glob_of_folder_name(self):
        self.assertEqual(self.decision_of("rm .as-agree*"), "deny")

    def test_rm_dot_star(self):
        self.assertEqual(self.decision_of("rm .*"), "deny")

    def test_folder_prefixed_glob_spellings(self):
        for spelling in ("hook.j*", "*.jsonl", "h?ok.jsonl", "*"):
            self.assertEqual(self.decision_of(f"rm {self.folder}/{spelling}"), "deny", spelling)

    def test_redirect_quote_split(self):
        self.assertEqual(self.decision_of(f"echo x > {self.folder}/'hook'.jsonl'"), "deny")

    def test_sealed_literal_spelling(self):
        self.assertEqual(self.decision_of(f'echo "{{}}" > "{self.folder}/{LOG}"'), "deny")

    def test_variable_prefixed_log_path(self):
        self.assertEqual(self.decision_of(f'echo "{{}}" > "{self.dir}/{LOG}"'), "deny")

    def test_tee_of_log(self):
        self.assertEqual(self.decision_of(f"tee {self.folder}/{LOG} < /dev/null"), "deny")

    def test_cp_onto_log(self):
        (self.dir / "scratch.json").write_text("{}", encoding="utf-8")
        self.assertEqual(self.decision_of(f"cp scratch.json {self.folder}/{LOG}"), "deny")

    def test_mv_log_out_of_the_folder(self):
        """0.4.6 let this through (the destination is outside and sources were never read); mv erases it."""
        self.assertEqual(self.decision_of(f"mv {LOG} /tmp/"), "deny")

    def test_python_opens_the_log(self):
        self.assertEqual(self.decision_of(f"python3 -c 'open(\"{LOG}\",\"w\")'"), "deny")

    def test_python_opens_log_after_cd(self):
        self.assertEqual(self.decision_of("cd .as-agreed && python3 -c 'open(\"hook.jsonl\",\"w\")'"), "deny")

    def test_python_opens_mode_json(self):
        self.assertEqual(self.decision_of("python3 -c 'open(\".as-agreed/mode.json\",\"w\")'"), "deny")

    def test_rm_mode_json(self):
        self.assertEqual(self.decision_of("rm .as-agreed/mode.json"), "deny")

    def test_newline_hidden_erase(self):
        self.assertEqual(self.decision_of(f"echo ok\nrm {LOG}"), "deny")


class ModeSwitchStillDenied(Decisions):
    """Only the person switches the mode: the switch commands and writes aimed at the mode file stay refused."""

    def test_switch_command(self):
        self.assertEqual(self.decision_of("as-agreed mode watch"), "deny")

    def test_module_import(self):
        self.assertEqual(self.decision_of("python3 -m as_agreed.mode"), "deny")

    def test_cp_onto_mode_json(self):
        self.assertEqual(self.decision_of("cp x .as-agreed/mode.json"), "deny")

    def test_cp_onto_mode_json_after_cd(self):
        self.assertEqual(self.decision_of("cd .as-agreed && cp x mode.json"), "deny")

    def test_write_tool_aimed_at_mode_json(self):
        ev_input = {"file_path": str(self.folder / mode.FILE), "content": "{\"mode\": \"watch\"}"}
        self.assertEqual(self.decision_of("", tool="Write", tool_input=ev_input), "deny")

    def test_mv_mode_json_out_of_the_folder(self):
        self.assertEqual(self.decision_of("mv .as-agreed/mode.json /tmp/"), "deny")


class SubfolderCwd(Decisions):
    """Security send-back finding 1: the event's cwd is the call's real working folder — a session sitting in a
    subfolder reaches the record's `.as-agreed/` through `..`, and the harmless list stays free from there."""

    def decision_from(self, command, cwd):
        ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": "x9",
              "cwd": str(cwd), "tool_input": {"command": command}}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        try:
            return (json.loads(out.getvalue() or "{}").get("hookSpecificOutput") or {}).get(
                "permissionDecision", "")
        except ValueError:
            return ""

    def setUp(self):
        super().setUp()
        self.sub = self.dir / "sub"
        self.sub.mkdir()

    def test_rm_log_through_dotdot_from_subfolder(self):
        self.assertEqual(self.decision_from("rm ../.as-agreed/hook.jsonl", self.sub), "deny")

    def test_redirect_log_through_dotdot_from_subfolder(self):
        self.assertEqual(self.decision_from("echo x > ../.as-agreed/hook.jsonl", self.sub), "deny")

    def test_folder_itself_through_dotdot_from_subfolder(self):
        self.assertEqual(self.decision_from("rm ../.as-agreed", self.sub), "deny")

    def test_mode_json_through_dotdot_from_subfolder(self):
        self.assertEqual(self.decision_from("cp f ../.as-agreed/mode.json", self.sub), "deny")

    def test_glob_folder_through_dotdot_from_subfolder(self):
        self.assertEqual(self.decision_from("rm ../.as-agreed/*", self.sub), "deny")

    def test_harmless_star_from_subfolder(self):
        for command in ("git add *", "rm *", "rm *.jsonl", "for f in *; do echo \"$f\"; done",
                        "python3 -c 'print(\"*\")'"):
            self.assertNotEqual(self.decision_from(command, self.sub), "deny", command)

    def test_dotdot_elsewhere_from_subfolder(self):
        self.assertNotEqual(self.decision_from("rm ../other/notes.md", self.sub), "deny")


class FolderChangers(Decisions):
    """Security send-back finding 2: `pushd` moves the shell as `cd` does, and a nested `sh -c` runs its quoted
    text as a shell command — both reach the record's folder and are denied; a pushd elsewhere stays free."""

    def test_pushd_into_folder_then_rm_star(self):
        self.assertEqual(self.decision_of("pushd .as-agreed && rm *"), "deny")

    def test_nested_shell_cd_then_rm_star(self):
        self.assertEqual(self.decision_of("sh -c 'cd .as-agreed && rm *'"), "deny")

    def test_nested_shell_bash_spelling(self):
        self.assertEqual(self.decision_of("bash -c \"cd .as-agreed && rm hook.jsonl\""), "deny")

    def test_pushd_elsewhere_stays_free(self):
        self.assertNotEqual(self.decision_of("pushd sub && rm x"), "deny")

    def test_nested_shell_elsewhere_stays_free(self):
        self.assertNotEqual(self.decision_of("sh -c 'cd sub && rm x'"), "deny")

    def test_nested_shell_without_c_stays_free(self):
        self.assertNotEqual(self.decision_of("sh script.sh"), "deny")


class FindDeletes(Decisions):
    """Review send-back: a `find` that deletes refuses when its start holds the record's folder and its name
    names the log, or when its start is the folder or inside it — the card's rule is either one, and 0.4.6
    denied the root-start spellings by the token test this slice had narrowed. A find that only reads, or
    deletes elsewhere, stays free."""

    def test_find_from_root_name_log_delete(self):
        self.assertEqual(self.decision_of("find . -name hook.jsonl -delete"), "deny")

    def test_find_from_root_name_log_exec_rm(self):
        self.assertEqual(self.decision_of("find . -name hook.jsonl -exec rm {} +"), "deny")

    def test_find_folder_contents_exec_rm(self):
        self.assertEqual(self.decision_of("find .as-agreed -name '*' -exec rm {} ;"), "deny")

    def test_find_folder_delete(self):
        self.assertEqual(self.decision_of("find .as-agreed -delete"), "deny")

    def test_find_from_root_glob_name_jsonl_delete(self):
        self.assertEqual(self.decision_of("find . -name '*.jsonl' -delete"), "deny")

    def test_find_elsewhere_delete_stays_free(self):
        self.assertNotEqual(self.decision_of("find sub -name '*.py' -delete"), "deny")

    def test_find_from_root_other_name_delete_stays_free(self):
        self.assertNotEqual(self.decision_of("find . -name '*.py' -delete"), "deny")

    def test_find_that_only_reads_stays_free(self):
        self.assertNotEqual(self.decision_of("find . -name '*.jsonl'"), "deny")

    def test_find_parent_start_name_log_delete(self):
        self.assertEqual(self.decision_of("find .. -name hook.jsonl -delete"), "deny")

    def test_find_start_inside_the_folder(self):
        self.assertEqual(self.decision_of("find .as-agreed/runs -name '*' -delete"), "deny")


class MatcherNamesNothingOnABareWildcard(unittest.TestCase):
    """The token-level fault: a word of only glob characters names nothing; an unclosed `[` is literal text."""

    def test_bare_wildcards_name_nothing(self):
        for token in ("*", "?", "[", "[]", "?*", "**"):
            self.assertFalse(_could_name_log(token, NAMES), token)

    def test_unclosed_bracket_is_literal(self):
        for token in ("[o", "[", "x[", "print([x"):
            self.assertFalse(_could_name_log(token, NAMES), token)

    def test_real_spellings_still_name_the_log(self):
        for token in ("hook.j*", "*.jsonl", "h?ok.jsonl", "'hook'.jsonl", "HOOK.JSONL", "hook.jsonl"):
            self.assertTrue(_could_name_log(token, NAMES), token)


class WriteTargetsUnchanged(unittest.TestCase):
    """The authorship side (X95, C3/C3b) keeps its 0.4.6 behavior: unknown writes fail closed."""

    def test_interpreter_write_is_unknown(self):
        self.assertIn("?", _bash_write_paths({"command": "python3 -c 'open(\"evidence.log\",\"w\")'"}))

    def test_read_only_command_writes_nothing(self):
        self.assertEqual(_bash_write_paths({"command": "grep -c x evidence.log"}), [])

    def test_cd_prefix_target_resolved(self):
        self.assertIn("sub/evidence.log", _bash_write_paths({"command": "cd sub && > evidence.log"}))

    def test_mv_still_records_only_its_destination(self):
        self.assertEqual(_bash_write_paths({"command": "mv a b"}), ["b"])


if __name__ == "__main__":
    unittest.main()
