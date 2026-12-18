"""`as-agreed hook` on the invented example in examples/plugin-hold: what the plugin's hook denies and lets through."""
import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed.hook import main  # noqa: E402

EXAMPLE = ROOT / "examples" / "plugin-hold"


def event(name):
    return json.loads((EXAMPLE / "events" / f"{name}.json").read_text())


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class TheHook(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        self.record = os.path.join(self.folder, "record.json")

    def tearDown(self):
        os.chmod(self.folder, stat.S_IRWXU)
        shutil.rmtree(self.dir)

    def call(self, ev, code=0):
        ev = event(ev) if isinstance(ev, str) else ev
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            self.assertEqual(main(json.dumps(ev)), code)
        self.err = err.getvalue()
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def log(self):
        with open(os.path.join(self.folder, "hook.jsonl")) as f:
            return [json.loads(ln) for ln in f]

    def denied(self, answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision") == "deny", out.get("permissionDecisionReason", "")

    def set_record(self, **kw):
        rec = json.loads(Path(self.record).read_text())
        rec.update(kw)
        Path(self.record).write_text(json.dumps(rec))

    def test_the_faithful_payment_goes_through(self):
        answer = self.call("faithful")
        self.assertFalse(self.denied(answer)[0])
        self.assertEqual(answer["systemMessage"], "as-agreed: Kept as agreed: 0 of 1 binding terms, checked at "
                                                  "delivery; 0 held; 1 unchecked")

    def test_a_dropped_amount_is_denied(self):
        deny, why = self.denied(self.call("dropped"))
        self.assertTrue(deny)
        self.assertIn("limit.amount DROPPED", why)

    def test_an_amount_over_the_limit_is_denied(self):
        deny, why = self.denied(self.call("widened"))
        self.assertTrue(deny)
        self.assertIn("19800 where at most 18400 USD was agreed", why)
        self.assertIn("1 held (pay-invoice limit.amount WIDENED", why)

    def test_a_log_that_cannot_be_written_still_denies(self):
        os.chmod(self.folder, stat.S_IRUSR | stat.S_IXUSR)
        self.assertTrue(self.denied(self.call("widened"))[0])

    def test_an_unconfirmed_record_is_refused(self):
        self.set_record(confirmed_by="")
        deny, why = self.denied(self.call("faithful"))
        self.assertTrue(deny)
        self.assertIn("not confirmed by a person", why)
        self.assertEqual(self.log()[-1]["decision"], "refused")

    def test_the_agent_cannot_write_the_confirmation(self):
        self.set_record(confirmed_by="")
        rec = json.loads(Path(self.record).read_text())
        rec["confirmed_by"] = "the person"
        for ev in ({"tool_name": "Write", "tool_input": {"file_path": self.record, "content": json.dumps(rec)}},
                   {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": '"confirmed_by": ""',
                                                        "new_string": '"confirmed_by": "the person"'}}):
            deny, why = self.denied(self.call(ev))
            self.assertTrue(deny)
            self.assertIn("only the person writes confirmed_by", why)
        rec["confirmed_by"] = ""
        self.assertIsNone(self.call({"tool_name": "Write", "tool_input": {"file_path": self.record,
                                                                         "content": json.dumps(rec)}}))

    def test_the_confirmed_record_is_frozen_against_file_tools(self):
        """This example's confirm carries no hashes (a hand-confirm), so the freeze stays as before — but its copy
        routes the agent to the amend path, never the person's hands (ASAG-371). A confirm with hashes amends and
        is screened: tests.test_amend_loop drives that loop live."""
        for target in (self.record, os.path.join(self.folder, "binding.json"),
                       os.path.join(self.dir, ".AS-AGREED", "Record.json"), ".as-agreed/./record.json"):
            edit = {"tool_name": "Edit", "tool_input": {"file_path": target, "old_string": "18400",
                                                         "new_string": "19800"}}
            if target.endswith("Record.json") and not os.path.exists(target):
                continue  # a case-sensitive disk: that path is another file
            deny, why = self.denied(self.call(edit))
            self.assertTrue(deny, target)
            self.assertIn("frozen", why)
            self.assertNotIn("they edit the files", why)

    def test_a_broken_record_blocks_only_the_bound_step(self):
        Path(self.record).write_text('{"order": "x",}')
        self.assertIsNone(self.call({"tool_name": "Read", "tool_input": {"file_path": self.record}}))
        self.assertIsNone(self.call({"tool_name": "Write", "tool_input": {"file_path": self.record, "content": "{}"}}))
        self.assertTrue(self.denied(self.call("faithful"))[0])

    def test_a_call_no_step_names_is_not_checked_but_is_logged_unlisted(self):
        # ASAG-496 (X88, H80): an unlisted effectful call still runs unchecked, but is logged "unlisted"
        # and named on the receipt at the close; read-only calls (Read, Glob, Grep) are counted apart, not logged
        self.assertIsNone(self.call({"tool_name": "Bash", "tool_input": {"command": "ls"}}))
        self.assertIsNone(self.call({"tool_name": "Read", "tool_input": {"file_path": "project/notes.md"}}))
        path = os.path.join(self.folder, "hook.jsonl")
        self.assertTrue(os.path.exists(path))
        logged = [json.loads(x) for x in open(path) if x.strip()]
        self.assertEqual([e.get("decision") for e in logged], ["unlisted"])
        self.assertEqual(logged[0].get("tool"), "Bash")
        other = event("dropped")
        other["tool_input"]["file_path"] = "project/notes.md"
        self.assertIsNone(self.call(other))

    def test_a_bound_path_matches_after_normalising(self):
        ev = event("dropped")
        ev["tool_input"]["file_path"] = "project//outbox/./payment.json"
        self.assertTrue(self.denied(self.call(ev))[0])

    def test_a_step_that_cannot_be_checked_does_not_run(self):  # in Ask me and Proactive; Watch lets it run (ASAG-310)
        for mode in ("ask", "proactive"):
            with open(os.path.join(self.folder, "mode.json"), "w") as f:
                json.dump({"mode": mode}, f)
            for content in ("not json", json.dumps([19800]), "19800", "null"):
                ev = event("faithful")
                ev["tool_input"]["content"] = content
                self.assertIsNone(self.call(ev, code=2))
                self.assertIn("could not check this call", self.err)

    def test_a_list_of_rows_is_checked_not_refused(self):  # ASAG-310: a result as rows is read row by row
        ev = event("faithful")
        ev["tool_input"]["content"] = json.dumps([{"amount": 19800}])
        answer = self.call(ev)
        self.assertEqual(answer["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("row 1 of 1", answer["hookSpecificOutput"]["permissionDecisionReason"])

    def test_a_project_without_the_folder_is_left_alone(self):
        shutil.rmtree(self.folder)
        os.makedirs(self.folder)  # tearDown expects it; without binding.json the hook does nothing
        self.assertIsNone(self.call("dropped"))
        self.assertEqual(os.listdir(self.folder), [])

    def test_the_log_holds_no_value_of_the_call(self):
        self.call("widened")
        text = json.dumps(self.log())
        self.assertNotIn("19800", text)
        self.assertNotIn("Northwind", text)
        self.assertEqual(self.log()[0]["held"], ["pay-invoice limit.amount WIDENED"])

    def set_binding_path(self, path):
        p = os.path.join(self.folder, "binding.json")
        b = json.loads(Path(p).read_text())
        b["steps"][0]["path"] = path
        Path(p).write_text(json.dumps(b))


class RelativeBindingPaths(TheHook):
    """ASAG-438: a binding path as the hook compares it — an absolute or */-led pattern as written, any other
    relative pattern read from the project folder. Before the fix, a relative pattern never matched the absolute
    path of a call, the step stayed unbound and the call went through unchecked."""

    def test_a_relative_path_pattern_matches_from_the_project_root(self):
        self.set_binding_path("project/outbox/payment.json")
        deny, _ = self.denied(self.call("dropped"))
        self.assertTrue(deny, "a relative binding path must match <root>/project/outbox/payment.json")

    def test_the_relative_pattern_is_anchored_not_matched_anywhere(self):
        self.set_binding_path("project/outbox/payment.json")
        ev = event("dropped")
        ev["tool_input"]["file_path"] = os.path.join("sub", "project", "outbox", "payment.json")
        self.assertIsNone(self.call(ev))  # a folder deeper than the pattern names is unbound

    def test_star_slash_and_absolute_patterns_behave_as_before(self):
        self.assertTrue(self.denied(self.call("dropped"))[0])  # */-led pattern, as written
        self.set_binding_path(os.path.join(self.dir, "project", "outbox", "payment.json"))
        self.assertTrue(self.denied(self.call("dropped"))[0])  # an absolute pattern inside the project
        self.set_binding_path(os.path.join(self.dir, "elsewhere", "payment.json"))
        self.assertIsNone(self.call("dropped"))  # an absolute pattern outside it

    def test_the_end_of_turn_finder_finds_a_relative_pattern(self):
        from as_agreed.hook import _bound_files
        os.makedirs(os.path.join(self.dir, "project", "outbox"), exist_ok=True)
        p = os.path.join(self.dir, "project", "outbox", "payment.json")
        Path(p).write_text('{"reference": "R-0417"}')
        self.set_binding_path("project/outbox/payment.json")
        steps = json.loads(Path(os.path.join(self.folder, "binding.json")).read_text())["steps"]
        self.assertEqual([x[0] for x in _bound_files(steps, self.dir)], [os.path.normpath(p)])

    def test_a_bracketed_project_folder_matches_in_both_matchers(self):
        """ASAG-438, review finding 1: the root joins into the pattern escaped, so a folder holding fnmatch's own
        special characters (`app [v2]`) still matches, in the PreToolUse matcher and in the end-of-turn finder."""
        from as_agreed.hook import _bound_files, _step
        root = os.path.join(self.dir, "app [v2]")
        os.makedirs(os.path.join(root, "outbox"), exist_ok=True)
        p = os.path.join(root, "outbox", "payment.json")
        Path(p).write_text('{"reference": "R-0417"}')
        steps = [{"tool": "Write", "path": "outbox/payment.json"}]
        self.assertEqual(_step(steps, "Write", p, root)[0], 0)
        self.assertEqual([x[0] for x in _bound_files(steps, root)], [os.path.normpath(p)])
        sub = os.path.join(root, "sub", "outbox", "payment.json")
        os.makedirs(os.path.dirname(sub), exist_ok=True)
        Path(sub).write_text("{}")
        self.assertEqual(_step(steps, "Write", sub, root), (-1, None))  # still anchored


if __name__ == "__main__":
    unittest.main()
