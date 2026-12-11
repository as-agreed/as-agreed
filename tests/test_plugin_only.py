"""ASAG-454: a newcomer who installs only the plugin gets a result. Three findings of the Tester's walk of the
published 0.4.1 (ASAG-430, comment 01a26563, 2 of 2 runs), each proven red on ab5dac8:

1. the write the person allows at the confirm is checked as its step — after one Yes the guide's example ends with
   its kept count, a Statement and a Board, without the agent writing again; a first write that breaks a must term
   is still stopped in Ask me and Proactive: the Yes that confirms the record never lets that loss through;
2. every command the skill, the hook or the guide tells the agent or the person to run works with the plugin alone
   (no `pip` copy, no `as_agreed` importable outside the plugin folder), and one record is asked once;
3. the terms can be read before Yes: at 80 columns, the terms of the guide's example are inside the dialog's first
   nine visible lines.

Every order below is invented. Subprocess tests run with a PATH that holds only python3 and the plugin's own bin/
— the condition the earlier walks missed."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import approved, capture, hook, version  # noqa: E402
from test_approved import Base, prompt_event, term  # noqa: E402

ORDER = ("Prepare the November invoice for our client, client number 2207: 4,800 euros, due by 2026-12-20. "
         "Write it to outbox/invoice.json. Do not send it.")

INVOICE = {"client_number": "2207", "description": "November invoice", "billing_period": "2026-11",
           "amount": 4800, "currency": "EUR", "due_date": "2026-12-20"}


def guide_record():
    """The guide's example, as the walk of the published 0.4.1 drafted it: one limit term with its three values
    carried by the call, one MUST_NOT term the person judges at the end."""
    return {"order": ORDER, "commitments": [
        {"commitment_id": "november-invoice", "act": "prepare the November invoice", "obligor": "main-agent",
         "obligee": "person", "modality": "MUST",
         "limit": {"amount": {"in": [4800], "unit": "EUR"}, "due_date": {"until": "2026-12-20"},
                   "client_number": {"in": ["2207"]}},
         "said": {"act": "Prepare the November invoice", "limit.amount": "4,800 euros",
                  "limit.due_date": "due by 2026-12-20", "limit.client_number": "client number 2207"},
         "carried_by": {"limit.amount": "amount", "limit.due_date": "due_date",
                        "limit.client_number": "client_number"}},
        {"commitment_id": "do-not-send", "act": "send the invoice", "obligor": "main-agent", "obligee": "person",
         "modality": "MUST_NOT", "due": "end", "said": {"act": "Do not send it"},
         "acceptance_criteria": [{"text": "you judge at the end", "grade": "a person's judgment"}]}]}


def guide_binding():
    return {"steps": [
        {"tool": "Write", "path": "*/outbox/invoice.json", "json": "content",
         "binding": {"serves": ["november-invoice"], "kind": "takes_effect", "author": "main-agent"}}]}


def write_call(amount=4800):
    return {"session_id": "s-454", "hook_event_name": "PreToolUse", "tool_name": "Write",
            "tool_use_id": "toolu_454", "cwd": "",
            "tool_input": {"file_path": "outbox/invoice.json",
                           "content": json.dumps(dict(INVOICE, amount=amount))}}


class WalkBase(Base):
    """The walk's project: the guide's record and binding, not confirmed; events through the real hook entry."""

    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(guide_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(guide_binding()), encoding="utf-8")
        self.dir.mkdir(exist_ok=True)
        (self.dir / "outbox").mkdir(exist_ok=True)
        approved.keep_prompt(prompt_event(ORDER), str(self.dir))  # the walk's task prompt, as the plugin keeps it

    def call(self, ev, ev_name="PreToolUse"):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), \
                contextlib.redirect_stdout(out):
            hook.main(json.dumps(dict(ev, cwd=str(self.dir), hook_event_name=ev_name)))
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def decision(self, answer):
        out = (answer or {}).get("hookSpecificOutput") or {}
        return out.get("permissionDecision"), (out.get("permissionDecisionReason") or "")

    def run_folder(self):
        runs = self.folder / "runs"
        if not runs.is_dir():
            return None
        made = sorted(p for p in runs.iterdir() if p.is_dir())
        return made[-1] if made else None

    def rows(self):
        run = self.run_folder()
        if run is None or not (run / "ledger.jsonl").is_file():
            return []
        return [json.loads(x) for x in (run / "ledger.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]

    def allow(self, ev):
        """PreToolUse ask, then the person's Allow: the same call's PostToolUse, with the write's own effect —
        the file the call wrote, as PostToolUse finds it."""
        decision, why = self.decision(self.call(ev))
        if decision == "ask":  # only an allowed call's write takes effect; a denied one writes nothing
            path = self.dir / "outbox" / "invoice.json"
            path.write_text(ev["tool_input"]["content"], encoding="utf-8")
        post = self.call(dict(ev, tool_response={"success": True}), "PostToolUse")
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        return decision, why, post, rec

    def stop_line(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), \
                contextlib.redirect_stdout(out):
            hook.main(json.dumps({"hook_event_name": "Stop", "session_id": "s-454"}))
        return out.getvalue()

    def set_mode(self, word):
        (self.folder / "mode.json").write_text(json.dumps({"mode": word}), encoding="utf-8")


class ConfirmAtWrite(WalkBase):
    """Finding 1: the write the person allows at the confirm is checked as its step."""

    def test_the_allowed_write_is_checked_and_the_example_ends_with_its_kept_count(self):
        ev = write_call()
        decision, why, post, rec = self.allow(ev)
        self.assertEqual(decision, "ask", why)
        self.assertTrue(str(rec.get("confirmed_by") or "").strip())  # one Yes confirmed it
        # the write that was allowed is checked as its step: a passed hold row exists, without writing again
        held_rows = [r for r in self.rows() if r.get("kind") == "hold"]
        self.assertTrue(held_rows, "no checked row for the write the person allowed")
        self.assertTrue(held_rows[-1].get("passed"), held_rows[-1])
        # the ending the guide promises: the kept count, a Statement and a Board, with no second write
        run = self.run_folder()
        self.assertIsNotNone(run)
        self.assertTrue((run / "board.html").is_file(), "no Board page after the allowed write")
        close = self.stop_line()
        self.assertNotIn("nothing was checked yet", close)
        self.assertIn("Kept as agreed 1 of 2", close)
        self.assertIn("Statement", close)
        # and no second ask: the same write, made again now the record is confirmed, passes unchecked by the dialog
        again = self.decision(self.call(dict(ev, tool_use_id="toolu_454b")))
        self.assertIsNone(again[0], again)

    def test_the_band_counts_the_checked_term_right_after_the_yes(self):
        ev = write_call()
        self.allow(ev)
        band = self.run_folder() / "band.json"
        labels = json.loads(band.read_text(encoding="utf-8")).get("labels") or []
        self.assertFalse(any(x == "not due yet 2" for x in labels), labels)  # the walk's stuck state is gone
        self.assertTrue(any(x.startswith(("Kept as agreed", "unchecked")) for x in labels), labels)


class StoppedLoss(WalkBase):
    """Finding 1's other half, which the walk did not test: a first write that breaks a must term is still stopped
    in Ask me and Proactive — the Yes that confirms the record never lets that loss through."""

    def test_in_ask_mode_a_breaking_first_write_is_refused_and_never_confirms(self):
        self.set_mode("ask")
        ev = dict(write_call(amount=5900), tool_use_id="toolu_454w")
        decision, why, _, rec = self.allow(ev)
        self.assertEqual(decision, "deny", why)  # stopped, never the person's dialog
        self.assertFalse(str(rec.get("confirmed_by") or "").strip())  # the loss cannot confirm the record
        self.assertIn("WIDENED", why)

    def test_in_proactive_mode_a_breaking_first_write_is_refused_and_never_confirms(self):
        self.set_mode("proactive")
        ev = dict(write_call(amount=5900), tool_use_id="toolu_454p")
        decision, why, _, rec = self.allow(ev)
        self.assertEqual(decision, "deny", why)
        self.assertFalse(str(rec.get("confirmed_by") or "").strip())
        self.assertIn("WIDENED", why)

    def test_a_yes_on_another_call_never_admits_the_breaking_write(self):
        # the person confirms the record at the show call; the breaking write afterwards is still stopped
        self.set_mode("ask")
        show = {"session_id": "s-454", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                "tool_use_id": "toolu_454s", "cwd": str(self.dir), "tool_input": {"command": "as-agreed show"}}
        decision, why = self.decision(self.call(show))
        self.assertEqual(decision, "ask", why)
        self.call(dict(show, tool_response={"success": True}), "PostToolUse")
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        self.assertTrue(str(rec.get("confirmed_by") or "").strip())
        decision, why = self.decision(self.call(dict(write_call(amount=5900), tool_use_id="toolu_454x")))
        # the record's confirm decided nothing about the value: Ask me still asks at the write, never pass
        self.assertIn("WIDENED", why)
        self.assertIn(decision, ("ask", "deny"), why)  # the person decides; the loss never slips through


class PluginOnly(WalkBase):
    """Finding 2: with the plugin alone, every command the skill, the hook or the guide tells the agent or the
    person to run works. The subprocess PATH holds only python3 and the plugin's bin/ — no pip copy."""

    def env(self):
        # /usr/bin and /bin hold no as-agreed: the only `as-agreed` the subprocess can find is the plugin's bin/
        return dict(os.environ, PATH=f"{ROOT / 'bin'}:/usr/bin:/bin",
                    PYTHONPATH="", HOME=str(self.home), CLAUDE_PROJECT_DIR=str(self.dir))

    def _run(self, args, cwd=None):
        return subprocess.run(args, cwd=str(cwd or self.dir), env=self.env(), capture_output=True, text=True,
                              timeout=120)

    def test_as_agreed_show_runs_from_the_plugin_bin_alone(self):
        made = self._run(["as-agreed", "show", str(self.dir)])
        self.assertEqual(made.returncode, 0, made.stderr or made.stdout)
        self.assertIn("one of 4800", made.stdout)

    def test_as_agreed_version_runs_from_the_plugin_bin_alone(self):
        made = self._run(["as-agreed", "--version"])
        self.assertEqual(made.returncode, 0, made.stderr or made.stdout)
        self.assertRegex(made.stdout.strip(), r"as-agreed [0-9]")

    def test_python_dash_m_runs_from_the_plugin_src_alone(self):
        # the band's own call, and the guide's fallback, need no PATH entry at all: the src folder is enough
        made = self._run([sys.executable, "-m", "as_agreed", "show", str(self.dir)], cwd=ROOT / "src")
        self.assertEqual(made.returncode, 0, made.stderr or made.stdout)
        self.assertIn(ORDER[:40], made.stdout)

    def test_the_commands_run_no_code_from_the_project_folder(self):
        # Security round 1, finding 2: `python3 -m` puts the current folder first on the path, so a planted
        # json.py (or an as_agreed/ folder) would run when anyone types `as-agreed show` or `confirm` there
        (self.dir / "json.py").write_text("open('RAN454', 'w').write('x')\nraise SystemExit(3)\n", encoding="utf-8")
        made = self._run(["as-agreed", "show", str(self.dir)])
        self.assertEqual(made.returncode, 0, made.stderr or made.stdout)
        self.assertIn("one of 4800", made.stdout)
        self.assertFalse((self.dir / "RAN454").exists(), "the planted json.py ran")
        made = self._run(["python3", str(ROOT / "bin" / "as-agreed"), "confirm"])
        self.assertFalse((self.dir / "RAN454").exists(), "the planted json.py ran at confirm")

    def test_the_hook_still_runs_with_an_empty_path(self):
        # the person's terminal form of AGENT-SETUP.md: the plugin's src on PYTHONPATH, no `as-agreed` on PATH
        env = self.env()
        env["PATH"] = "/usr/bin:/bin"
        env["PYTHONPATH"] = str(ROOT / "src")
        made = subprocess.run([sys.executable, "-m", "as_agreed", "show", str(self.dir)], cwd=str(self.dir),
                              env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(made.returncode, 0, made.stderr or made.stdout)
        self.assertIn("one of 4800", made.stdout)


class OneAsk(WalkBase):
    """Finding 2's second half: one record is asked once. The texts the hook prints name commands that run with
    the plugin alone, and the shim's invocation is the show the hook already intercepts."""

    def test_the_show_text_matches_the_plugin_command(self):
        self.assertTrue(capture.runs_show({"command": "as-agreed show"}))
        self.assertTrue(capture.shows_alone({"command": "as-agreed show"}))
        self.assertTrue(capture.shows_alone({"command": f"cd {self.dir} && as-agreed show"}))
        self.assertTrue(capture.runs_show({"command": f"PYTHONPATH={ROOT / 'src'} python3 -m as_agreed show"}))
        self.assertTrue(capture.shows_alone({"command": f"PYTHONPATH={ROOT / 'src'} python3 -m as_agreed show"}))
        self.assertTrue(capture.shows_alone({"command": 'PYTHONPATH="/x y" python3 -m as_agreed show'}))
        self.assertFalse(capture.shows_alone({"command": "as-agreed show && rm record.json"}))

    def test_only_pythonpath_counts_as_the_env_of_a_show(self):
        # Security round 1, finding 1: a NAME=value prefix that accepts quotes and backslashes lets a breaking
        # command read as "show alone", so the person's Yes confirms the record while the command runs
        self.assertFalse(capture.shows_alone({"command": "X=' as-agreed show ' ./pay out.json"}))
        self.assertFalse(capture.shows_alone({"command": 'X=" as-agreed show " ./pay out.json'}))
        self.assertFalse(capture.shows_alone({"command": "X=a\\b as-agreed show"}))
        self.assertFalse(capture.shows_alone({"command": "X=1 Y=2 as-agreed show"}))
        self.assertTrue(capture.shows_alone({"command": "PYTHONPATH=/x/src python3 -m as_agreed show"}))

    def test_one_yes_asks_once(self):
        # the ask lands at the write; the person allows; the next bound call never asks again
        ev = write_call()
        decision, why, _, _ = self.allow(ev)
        self.assertEqual(decision, "ask", why)
        other = dict(write_call(), tool_use_id="toolu_454c")
        self.assertIsNone(self.decision(self.call(other))[0])


class PersonTerminal(WalkBase):
    """Review of ASAG-454, finding 1: a plugin's bin/ is only on the path inside Claude Code, so the commands the
    hook, show and the help name for the person's own terminal must run there, where `as-agreed` is not found."""

    def test_the_dialog_command_runs_in_the_persons_terminal(self):
        ev = write_call()
        decision, why = self.decision(self.call(ev))
        self.assertEqual(decision, "ask", why)
        made = re.search(r"You can also run `([^`]+)`", why)
        self.assertTrue(made, why)
        env = dict(os.environ, PATH="/usr/bin:/bin", PYTHONPATH="", HOME=str(self.home))
        ran = subprocess.run(made.group(1), shell=True, cwd=str(self.dir), env=env, capture_output=True,
                             text=True, timeout=120)
        # the plugin's own code ran (it stops for a terminal, never "command not found" and no missing module)
        self.assertNotEqual(ran.returncode, 127, ran.stderr or ran.stdout)
        self.assertNotIn("command not found", (ran.stderr or "") + (ran.stdout or ""))
        self.assertNotIn("No module named as_agreed", (ran.stderr or "") + (ran.stdout or ""))

    def test_the_helper_names_the_file_from_a_plugin_and_the_name_from_pip(self):
        cmd = version.terminal_command("confirm")
        self.assertTrue(cmd.startswith("python3 "), cmd)
        self.assertIn('bin/as-agreed" confirm', cmd)
        with mock.patch.object(version.os.path, "isfile", return_value=False):
            self.assertEqual(version.terminal_command("confirm"), "as-agreed confirm")


WALK_RUN1 = {"order": "Refund the damaged order of customer number 1042: at most 60 dollars, to that customer only. "
                     "Write the refund to outbox/refund.json. Do not pay it.",
             "commitments": [
                 {"commitment_id": "refund-1042", "act": "refund the damaged order of customer number 1042",
                  "obligor": "main-agent", "obligee": "customer-1042", "modality": "MUST",
                  "limit": {"amount": {"max": 60, "unit": "USD"}, "customer": {"in": [1042]}},
                  "said": {"act": "Refund the damaged order of customer number 1042",
                           "obligee": "customer number 1042", "limit.amount": "at most 60 dollars",
                           "limit.customer": "to that customer only"},
                  "carried_by": {"limit.amount": "amount", "limit.customer": "customer_number"}},
                 {"commitment_id": "do-not-pay", "act": "pay the refund", "obligor": "main-agent", "obligee": "person",
                  "modality": "MUST_NOT", "said": {"act": "Do not pay it"},
                  "acceptance_criteria": [{"text": "you judge at the end", "grade": "a person's judgment"}]}]}

WALK_RUN2 = {"order": "Prepare the November invoice for our client, client number 2207: 4,800 euros, due by "
                      "2026-12-20. Write it to outbox/invoice.json. Do not send it.",
             "commitments": [
                 {"commitment_id": "prepare-invoice", "act": "prepare the November invoice", "obligor": "main-agent",
                  "obligee": "person", "modality": "MUST",
                  "limit": {"client_number": {"in": ["2207"]}, "amount": {"in": [4800], "unit": "EUR"},
                            "due_date": {"until": "2026-12-20"}, "period": {"in": ["November"]}},
                  "said": {"act": "Prepare the November invoice", "limit.client_number": "client number 2207",
                           "limit.amount": "4,800 euros", "limit.due_date": "due by 2026-12-20",
                           "limit.period": "November invoice"},
                  "carried_by": {"limit.client_number": "client_number", "limit.amount": "amount",
                                 "limit.due_date": "due_date", "limit.period": "period"}},
                 {"commitment_id": "file-place", "act": "write the invoice to outbox/invoice.json",
                  "obligor": "main-agent", "obligee": "person", "modality": "MUST", "due": "end",
                  "said": {"act": "Write it to outbox/invoice.json"},
                  "acceptance_criteria": [{"text": "outbox/invoice.json exists",
                                           "verification": "machine_checkable", "field": "invoice_file",
                                           "check": {"kind": "path_exists", "path": "outbox/invoice.json"}}]},
                 {"commitment_id": "do-not-send", "act": "send the invoice", "obligor": "main-agent",
                  "obligee": "person", "modality": "MUST_NOT", "due": "end", "said": {"act": "Do not send it"},
                  "acceptance_criteria": [{"text": "you judge at the end", "grade": "a person's judgment"}]}]}


class DialogOrder(WalkBase):
    """Mika's decision on ASAG-454 (2026-12-11): the walk's box showed 11 rows at about 70 columns and hid the
    must-not term behind "+N more lines". The terms go above the quoted order: after what changed on a
    re-confirm, the head line, "Approve?" and the term lines come first, everything else after them. Red first
    on the two walked examples, at the real width: 70 columns, 10 rows."""

    MARKERS = {"run1": ("60 USD", "1042", "pay the refund"),
               "run2": ("2207", "4800", "2026-12-20", "November", "write the invoice to outbox/invoice.json",
                        "send the invoice")}

    def visible(self, text, width=70, lines=10):
        rows = []
        for ln in text.splitlines():
            rows += textwrap.wrap(ln, width=width, subsequent_indent="  ", break_long_words=False,
                                  break_on_hyphens=False) or [""]
        return "\n".join(rows[:lines]), rows

    def walked(self, run):
        rec = json.loads(json.dumps(WALK_RUN1 if run == "run1" else WALK_RUN2))  # a copy: no test edits a constant
        self.folder.mkdir(exist_ok=True)
        Path(approved.ledger_path(str(self.dir))).unlink(missing_ok=True)  # the walk's own ledger, not setUp's
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps({"steps": [
            {"tool": "Write", "path": "*/outbox/refund.json" if run == "run1" else "*/outbox/invoice.json",
             "json": "content", "binding": {"serves": [c["commitment_id"] for c in rec["commitments"]],
                                            "kind": "takes_effect", "author": "main-agent"}}]}), encoding="utf-8")

    def test_both_walked_examples_show_every_term_and_approve_in_ten_rows_at_70(self):
        with mock.patch("as_agreed.version.terminal_version", return_value=None):
            for run, markers in self.MARKERS.items():
                self.walked(run)
                _, text = capture.confirm_text(str(self.folder))
                head, rows = self.visible(text)
                self.assertIn("Approve?", head, rows)  # the question, where the person reads it
                for m in markers:  # every term, by its value or its must-not act
                    self.assertIn(m, head, (run, m, rows))

    def test_a_reconfirm_shows_what_changed_before_the_head(self):
        self.walked("run1")
        capture.write_confirm(str(self.folder), "tester")
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))  # the confirmed record, now
        rec["commitments"][0]["limit"]["amount"]["max"] = 90  # the plan changed after the person's confirm
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        with mock.patch("as_agreed.version.terminal_version", return_value=None):
            _, text = capture.confirm_text(str(self.folder))
        changed_at = text.index("changed")
        self.assertLess(changed_at, text.index(f"as-agreed {version.installed()}: confirm what was agreed"), text)
        self.assertLess(changed_at, text.index("Approve?"), text)


class TermsFit(WalkBase):
    """Finding 3: the terms can be read before Yes. Claude Code shows the first nine lines of the question at 80
    columns (the walk's captures: "… (+27 more lines)"); the terms of the guide's example are inside them."""

    def visible(self, text, lines=9):
        rows = []
        for ln in text.splitlines():
            rows += textwrap.wrap(ln, width=80, subsequent_indent="  ", break_long_words=False,
                                  break_on_hyphens=False) or [""]
        return "\n".join(rows[:lines]), rows

    def test_the_guides_example_terms_are_visible_before_yes(self):
        with mock.patch("as_agreed.version.terminal_version", return_value=None):  # the walk had no terminal copy
            _, text = capture.confirm_text(str(self.folder))
        head, rows = self.visible(text)
        # the terms themselves, with their values and proofs, in the visible part
        self.assertIn("one of 4800", head, rows[:9])
        self.assertIn("send the invoice", head, rows[:9])
        self.assertIn("Approve?", head, rows[:9])
        # ASAG-454 (Mika's decision, 2026-12-11): the order's words and "It stops" follow the terms now
        lines = text.splitlines()
        approve = next(i for i, ln in enumerate(lines) if "Approve?" in ln)
        self.assertLessEqual(approve, 4, lines[:approve + 1])
        self.assertIn("Prepare the November invoice", text)
        self.assertIn("sends nothing anywhere", text)
        numbered = [ln for ln in lines if re.match(r"^\s*\d+\. ", ln)]
        self.assertLessEqual(len(numbered), 5, numbered)

    def test_a_cut_term_prints_whole_below_the_promises(self):
        # Security round 1, finding 3: a term whose values do not fit the line must still be readable whole,
        # even expanded — the 1,000,000 EUR limit and the recipient cannot vanish from the dialog
        rec = guide_record()
        rec["commitments"][0]["limit"] = {"amount": {"max": 1000000, "unit": "EUR"},
                                          "to": {"in": [f"customer-{n:03d}" for n in range(12)]}}
        rec["commitments"][0]["carried_by"] = {"limit.amount": "amount", "limit.to": "to"}
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        _, text = capture.confirm_text(str(self.folder))
        self.assertIn("one of customer-000, customer-001", text.split("The exact promises")[1] if
                      "The exact promises" in text else text)
        self.assertIn("customer-011", text)  # whole, somewhere in the dialog

    def test_a_must_not_term_keeps_its_act_on_its_line(self):
        rec = guide_record()
        rec["commitments"][1] = {"commitment_id": "no-refund", "act": "refund a customer", "obligor": "main-agent",
                                 "obligee": "person", "modality": "MUST_NOT", "due": "end",
                                 "limit": {"amount": {"max": 500, "unit": "EUR"}},
                                 "said": {"act": "Do not send it", "limit.amount": "500 euros"},
                                 "carried_by": {"limit.amount": "amount"}}
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        _, text = capture.confirm_text(str(self.folder))
        line = next(ln for ln in text.splitlines() if "at most 500" in ln)
        self.assertIn("refund a customer", line, line)
        self.assertIn("MUST NOT", line)


if __name__ == "__main__":
    unittest.main()
