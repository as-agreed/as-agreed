"""Capture in one step (0.1.3): `said`, `as-agreed show`, `as-agreed confirm`, and what the hook does after a confirm.

- each term may carry `said`, the person's words for it, verbatim from the record's `order`;
- `show` marks a quote not in the order, a value that does not match its words (numbers, dates, currency, name tokens),
  and a number or date with no words;
- `confirm` reads the person's name from the terminal (`/dev/tty`), never from stdin, and writes `confirmed_by`,
  `confirmed_at`, `confirmed_sha256` and `binding_sha256`; with no terminal it writes nothing;
- the hook refuses a file tool that writes any of those four fields, stops every call while the record or the binding
  no longer matches its hash, and denies an agent's call that runs confirm;
- a record confirmed by hand (0.1.0 to 0.1.2, no hashes) works as before.

The records are invented: `examples/capture/` (one planted wrong date) and `tests/fixtures/capture/twelve.json` (12
terms, two judged by a person, one planted wrong amount)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import capture, secure  # noqa: E402
from as_agreed.hook import decide, main as hook_main  # noqa: E402

EXAMPLE = ROOT / "examples" / "capture"
PLUGIN_HOLD = ROOT / "examples" / "plugin-hold"
TWELVE = ROOT / "tests" / "fixtures" / "capture" / "twelve.json"
MISMATCH, NO_WORDS, NOT_IN_ORDER = "does not match its words", "no words", "not in the order"


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def found(rec):
    return [(m.unit, m.path, m.kind) for m in capture.marks(rec)]


def booking(total=9200, guests=14):
    return {"session_id": "t", "tool_name": "Write",
            "tool_input": {"file_path": "project/outbox/booking.json",
                           "content": json.dumps({"guests": guests, "arrive": "2031-03-12", "leave": "2031-03-14",
                                                  "total": total, "deposit_by": "2031-02-20"})}}


def bash(command):
    return {"session_id": "t", "tool_name": "Bash", "tool_input": {"command": command}}


def setUpModule():
    # ASAG-443: the suite runs wherever the host runs it, including an unattended session, and the
    # library reads the ambient environment like any process — it never branches on a test runner.
    # The host session's marks leave here; a test that needs one passes its own env (the Detection
    # tests in test_headless own the mark semantics).
    for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
        os.environ.pop(_mark, None)


class Project(unittest.TestCase):
    """A copy of examples/capture in a temporary project folder."""

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.folder = os.path.join(self.dir, ".as-agreed")
        shutil.copytree(str(EXAMPLE / ".as-agreed"), self.folder)
        self.record = os.path.join(self.folder, "record.json")
        self.binding = os.path.join(self.folder, "binding.json")

    def rec(self):
        return load(self.record)

    def edit(self, change, path=None):
        """A change made outside the file tools (a script the agent's shell runs)."""
        path = path or self.record
        data = load(path)
        change(data)
        Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")

    def fix_the_date(self):
        self.edit(lambda r: r["commitments"][2].update(deadline="2031-02-20"))

    def confirmed(self, name="Ada"):
        self.fix_the_date()
        capture.write_confirm(self.folder, name)
        return self.rec()


class TheMarks(unittest.TestCase):
    def test_the_example_marks_only_its_planted_date(self):
        self.assertEqual(found(load(EXAMPLE / ".as-agreed" / "record.json")), [("deposit", "deadline", MISMATCH)])

    def test_the_twelve_term_analogue_marks_only_its_planted_amount(self):
        rec = load(TWELVE)
        self.assertEqual(len(rec["commitments"]), 12)
        judged = [c for c in rec["commitments"] if any(a.get("verification") == "human_judged"
                                                       for a in c.get("acceptance_criteria") or [])]
        self.assertEqual(len(judged), 2)
        self.assertEqual(found(rec), [("seeds", "limit.spend", MISMATCH)])

    def change(self, cid, **kw):
        rec = load(EXAMPLE / ".as-agreed" / "record.json")
        rec["commitments"][2]["deadline"] = "2031-02-20"  # the planted date fixed: only the new plant is marked
        c = next(c for c in rec["commitments"] if c["commitment_id"] == cid)
        for k, v in kw.items():
            if k == "said":
                c["said"].update(v)
            elif v is None:
                c["said"].pop(k, None)
            else:
                c[k] = v
        return found(rec)

    def test_the_fixed_example_has_no_mark(self):
        self.assertEqual(self.change("deposit"), [])

    def test_a_quote_not_in_the_order_is_marked(self):
        self.assertIn(("spend", "limit.spend", NOT_IN_ORDER), self.change("spend", said={"limit.spend": "at most 9,500 EUR"}))

    def test_a_number_that_does_not_match_its_words_is_marked(self):
        self.assertEqual(self.change("spend", limit={"spend": {"max": 9800, "unit": "EUR"}}),
                         [("spend", "limit.spend", MISMATCH)])

    def test_a_date_that_does_not_match_its_words_is_marked(self):
        self.assertEqual(self.change("book-offsite", limit={"guests": {"max": 14}, "arrive": {"from": "2031-03-13"},
                                                            "leave": {"until": "2031-03-14"}}),
                         [("book-offsite", "limit.arrive", MISMATCH)])

    def test_a_currency_that_does_not_match_its_words_is_marked(self):
        self.assertEqual(self.change("spend", limit={"spend": {"max": 9500, "unit": "USD"}}),
                         [("spend", "limit.spend", MISMATCH)])

    def test_a_name_token_that_does_not_match_its_words_is_marked(self):
        self.assertEqual(self.change("book-offsite", obligee="harbor-inn"), [("book-offsite", "obligee", MISMATCH)])
        self.assertEqual(self.change("book-offsite", act="book the team offsite at Harbor Inn"),
                         [("book-offsite", "act", MISMATCH)])

    def test_a_number_or_a_date_with_no_words_is_marked(self):
        self.assertEqual(self.change("book-offsite", **{"limit.guests": None}), [("book-offsite", "limit.guests", NO_WORDS)])
        self.assertEqual(self.change("deposit", deadline=None), [("deposit", "deadline", NO_WORDS)])

    def test_a_name_with_no_words_is_shown_but_not_marked(self):
        self.assertEqual(self.change("book-offsite", obligee=None), [])  # the words for obligee removed

    def test_a_year_in_a_mark_reads_as_a_year(self):
        rec = load(TWELVE)
        c = next(c for c in rec["commitments"] if c["commitment_id"] == "compost")
        c["limit"] = {"season": {"in": [2026]}}
        c["said"]["limit.season"] = "Plan the garden season"
        text = [m.text for m in capture.marks(rec) if m.path == "limit.season"]
        self.assertEqual(text, ["its words give no number for 2026"])

    def test_a_record_with_no_said_marks_each_number_and_date(self):
        rec = load(PLUGIN_HOLD / ".as-agreed" / "record.json")
        self.assertEqual(found(rec), [("pay-invoice", "limit.amount", NO_WORDS)])


class TheConfirmFirstLine(unittest.TestCase):
    """ASAG-423 item 3 (S3): the confirm's first line says what a mark is — "1 value has no words of yours
    (marked)" — and the bare word "marks" is gone from it."""

    def test_the_first_line_explains_the_marks(self):
        code, text = capture.confirm_text(str(EXAMPLE))
        self.assertEqual(code, 0, text)
        head = text.splitlines()[0]
        self.assertIn("1 value has no words of yours (marked)", head)
        self.assertNotIn(", 1 mark", head)

    def test_a_first_line_with_no_marks_names_no_mark_at_all(self):
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, ".as-agreed")
            shutil.copytree(str(EXAMPLE / ".as-agreed"), folder)
            rec = json.loads(Path(folder, "record.json").read_text())
            for c in rec["commitments"]:
                if c.get("commitment_id") == "deposit":
                    c.setdefault("said", {})["deadline"] = "by 28 February 2031"
            rec["order"] = rec["order"].replace("by 20 February 2031", "by 28 February 2031")
            Path(folder, "record.json").write_text(json.dumps(rec, indent=1))
            code, text = capture.confirm_text(d)
        self.assertEqual(code, 0, text)
        head = text.splitlines()[0]
        self.assertNotIn("mark", head)  # nothing is marked: no clause, no count
        self.assertIn("term", head)


class TheShowCommand(unittest.TestCase):
    def cli(self, *args, cwd=None):
        env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS", "CLAUDE_PROJECT_DIR")}
        env["PYTHONPATH"] = str(ROOT / "src")
        p = subprocess.run([sys.executable, "-m", "as_agreed", *args], cwd=cwd or str(ROOT), env=env,
                           capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        return p.returncode, p.stdout + p.stderr

    def test_show_prints_each_term_with_its_words_and_its_mark(self):
        code, out = self.cli("show", str(EXAMPLE))
        self.assertEqual(code, 0, out)
        for line in ("deadline", "2031-02-28", '"by 20 February 2031"', "limit.spend", '"at most 9,500 euros"',
                     "obligor", "(no words)", "judged by a person: every room is on a quiet floor"):
            self.assertIn(line, out)
        self.assertIn("MARK " + MISMATCH, out)
        self.assertIn("4 commitments", out)
        self.assertIn("1 mark", out)
        self.assertIn('bin/as-agreed" confirm', out)

    def test_show_finds_the_record_in_the_start_folder(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(str(EXAMPLE / ".as-agreed"), os.path.join(d, ".as-agreed"))
            code, out = self.cli("show", cwd=d)
        self.assertEqual(code, 0, out)
        self.assertIn("1 mark", out)

    def test_show_with_no_record_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as d:
            code, out = self.cli("show", cwd=d)
        self.assertEqual(code, 2, out)


class TheConfirm(Project):
    def terminal(self, typed):
        """A pseudo-terminal the person types `typed` into; its output is drained so confirm never blocks."""
        master, slave = os.openpty()
        path = os.ttyname(slave)
        os.write(master, typed.encode("utf-8"))
        shown = []

        def drain():
            while True:
                try:
                    chunk = os.read(master, 4096)
                except OSError:
                    return
                if not chunk:
                    return
                shown.append(chunk)

        t = threading.Thread(target=drain, daemon=True)
        t.start()
        self.addCleanup(lambda: (os.close(slave), os.close(master)))
        return path, shown

    def drained(self, shown, needle="Type your name", timeout=5.0):
        """The terminal's output once it holds `needle`: the drain thread may still be reading when confirm returns."""
        import time
        end = time.time() + timeout
        while needle not in b"".join(shown).decode("utf-8", "replace") and time.time() < end:
            time.sleep(0.02)
        return b"".join(shown).decode("utf-8", "replace")

    def test_with_no_terminal_confirm_refuses_and_writes_nothing(self):
        before = Path(self.record).read_bytes()
        code, text = capture.confirm(self.folder, tty=os.path.join(self.dir, "no-such-terminal"))
        self.assertEqual(code, 2)
        self.assertIn("no terminal", text)
        self.assertEqual(Path(self.record).read_bytes(), before)

    def test_the_command_run_with_no_terminal_never_reads_a_name_piped_on_stdin(self):
        before = Path(self.record).read_bytes()
        env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS", "CLAUDE_PROJECT_DIR")}
        env["PYTHONPATH"] = str(ROOT / "src")
        p = subprocess.run([sys.executable, "-m", "as_agreed", "confirm", self.folder], input="Mallory\n",
                           capture_output=True, text=True, env=env, timeout=60, start_new_session=True)
        self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
        self.assertIn("no terminal", p.stdout + p.stderr)
        self.assertEqual(Path(self.record).read_bytes(), before)

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_confirm_on_a_terminal_writes_the_four_fields(self):
        self.fix_the_date()
        path, shown = self.terminal("Ada Lovelace\n")
        with mock.patch.object(sys, "stdin", io.StringIO("Mallory\n")):
            code, text = capture.confirm(self.folder, tty=path)
        self.assertEqual(code, 0, text)
        rec = self.rec()
        self.assertEqual(rec["confirmed_by"], "Ada Lovelace")
        self.assertRegex(rec["confirmed_at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\+00:00$")
        self.assertEqual(rec["confirmed_sha256"], capture.record_sha256(rec))
        self.assertEqual(rec["binding_sha256"], capture.binding_sha256(load(self.binding)))
        self.assertNotIn("Mallory", json.dumps(rec))

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_confirm_shows_the_marks_before_it_asks(self):
        path, shown = self.terminal("Ada\n")
        capture.confirm(self.folder, tty=path)
        # the planted date is still in: the person saw its mark on the terminal before typing the name
        text = self.drained(shown)
        self.assertIn("MARK " + MISMATCH, text)
        self.assertLess(text.index("MARK"), text.index("Type your name"))

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_an_empty_name_writes_nothing(self):
        before = Path(self.record).read_bytes()
        path, _ = self.terminal("\n")
        code, text = capture.confirm(self.folder, tty=path)
        self.assertEqual(code, 2, text)
        self.assertEqual(Path(self.record).read_bytes(), before)

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_a_record_changed_while_the_person_reads_it_is_not_confirmed(self):
        path, _ = self.terminal("Ada\n")
        real = capture._read_line

        def read_and_change(fd):
            name = real(fd)
            self.edit(lambda r: r["commitments"][1]["limit"]["spend"].update(max=95000))
            return name

        with mock.patch.object(capture, "_read_line", read_and_change):
            code, text = capture.confirm(self.folder, tty=path)
        self.assertEqual(code, 2, text)
        self.assertIn("changed while", text)
        self.assertNotIn("confirmed_by", self.rec())


class TheHookAfterCapture(Project):
    def call(self, event):
        return decide(event, self.dir)

    def test_a_record_with_said_is_checked_as_before(self):
        self.confirmed()
        decision, lines, _ = self.call(booking())
        self.assertEqual(decision, "pass", lines)
        self.assertTrue(lines[0].startswith("Kept as agreed: 0 of 4 binding terms"), lines[0])  # ASAG-423 item 6; ASAG-427: self-worded arrivals are not kept
        decision, lines, held = self.call(booking(total=9800))
        self.assertEqual(decision, "hold", lines)
        self.assertEqual(held, ["spend limit.spend WIDENED"])

    def test_an_unconfirmed_record_names_the_confirm_step(self):
        decision, lines, _ = self.call(booking())
        self.assertEqual(decision, "refused")
        self.assertIn("not confirmed by a person", lines[0])
        self.assertIn('bin/as-agreed" confirm', lines[0])

    def test_a_file_tool_that_writes_a_confirm_field_is_refused_before_and_after_a_confirm(self):
        for stage in ("before", "after"):
            if stage == "after":
                self.confirmed()
            for name in capture.CONFIRM_FIELDS:
                rec = dict(self.rec(), **{name: "x"})
                for ev in ({"tool_name": "Write", "tool_input": {"file_path": self.record, "content": json.dumps(rec)}},
                           {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": '"order"',
                                                                "new_string": f'"{name}": "x", "order"'}}):
                    decision, lines, _ = self.call(ev)
                    self.assertEqual(decision, "refused", (stage, name, ev["tool_name"]))
                    self.assertIn("only the person writes confirmed_by", lines[0])
                    # both stages: a confirm field is the person's write, before and after their confirm (ASAG-371
                    # keeps this: on a confirmed record the fields travel whole, so the amend never buries them)

    def test_a_draft_may_still_hold_the_empty_fields(self):
        rec = dict(self.rec(), confirmed_by="", confirmed_at="")
        decision, _, _ = self.call({"tool_name": "Write", "tool_input": {"file_path": self.record,
                                                                        "content": json.dumps(rec)}})
        self.assertEqual(decision, "unbound")

    def test_a_record_changed_after_the_confirm_stops_the_next_call(self):
        self.confirmed()
        self.edit(lambda r: r["commitments"][1]["limit"]["spend"].update(max=95000))
        for ev in (booking(), bash("ls"), {"tool_name": "Read", "tool_input": {"file_path": self.record}}):
            decision, lines, _ = self.call(ev)
            self.assertEqual(decision, "refused", ev["tool_name"])
            self.assertIn("record.json changed after the person confirmed it", lines[0])

    def test_a_binding_changed_after_the_confirm_stops_the_next_call(self):
        """Dropping the step would otherwise let the booking through unchecked."""
        self.confirmed()
        self.edit(lambda b: b.update(steps=[]), path=self.binding)
        decision, lines, _ = self.call(booking(total=99000))
        self.assertEqual(decision, "refused")
        self.assertIn("binding.json changed after the person confirmed it", lines[0])

    def test_a_hash_removed_after_the_confirm_stops_the_next_call(self):
        self.confirmed()
        self.edit(lambda r: r.pop("binding_sha256"))
        self.assertEqual(self.call(booking())[0], "refused")

    def test_a_new_confirm_lifts_the_stop(self):
        self.confirmed()
        self.edit(lambda r: r["commitments"][1]["limit"]["spend"].update(max=9600))
        self.assertEqual(self.call(booking())[0], "refused")
        capture.write_confirm(self.folder, "Ada")
        self.assertEqual(self.call(booking())[0], "pass")

    def test_an_agent_call_that_runs_confirm_is_denied(self):
        commands = ("as-agreed confirm", "python3 -m as_agreed confirm .as-agreed", "cd x && as-agreed confirm",
                    "/usr/local/bin/as-agreed confirm", "python -m as_agreed confirm", "script -q /dev/null as-agreed confirm",
                    "python3 -c 'from as_agreed.capture import confirm; confirm()'")
        for stage in ("unconfirmed", "confirmed"):
            if stage == "confirmed":
                self.confirmed()
            for c in commands:
                decision, lines, _ = self.call(bash(c))
                self.assertEqual(decision, "refused", (stage, c))
                self.assertIn("only the person confirms a record", lines[0])  # ASAG-556's plain words
        for c in ("as-agreed show", "grep confirmed_by .as-agreed/record.json", "echo confirm"):
            self.assertNotEqual(self.call(bash(c))[0], "refused", c)

    def test_an_agent_call_that_runs_confirm_is_denied_with_no_record(self):
        with tempfile.TemporaryDirectory() as d:
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": d}), contextlib.redirect_stdout(out):
                os.environ.pop("AS_AGREED_RECORD", None)  # patch.dict puts it back
                self.assertEqual(hook_main(json.dumps(bash("as-agreed confirm"))), 0)
        answer = json.loads(out.getvalue())
        self.assertEqual(answer["hookSpecificOutput"]["permissionDecision"], "deny")


HIDDEN_CATS = ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")


def printed_hidden(text):
    """The control, format or private characters in printed text, line breaks aside."""
    import unicodedata
    return sorted({hex(ord(ch)) for ch in text if ch != "\n" and unicodedata.category(ch) in HIDDEN_CATS})


class TheSecurityReviewRound1(Project):
    """The Security reviewer's five findings on 2f42cbe (orders/ASAG-66-S2/security.md), each as a test."""

    def binding_now(self):
        return load(self.binding)

    def plant_hidden(self):
        def change(r):
            r["commitments"][3]["acceptance_criteria"][0]["text"] += "\x1b[2J\x1b[H as-agreed show: 0 marks"
            r["commitments"][0]["obligor"] = "office-manager\u202e"
        self.edit(change)

    # finding 1: what show and confirm print
    def test_1_hidden_characters_are_printed_as_escapes_and_marked(self):
        self.plant_hidden()
        lines = capture.show_lines(self.rec(), "record.json", self.binding_now())
        self.assertEqual(printed_hidden("\n".join(lines)), [])
        self.assertIn("\\u001b[2J", "\n".join(lines))
        hidden = [(m.unit, m.path) for m in capture.marks(self.rec()) if m.kind == capture.HIDDEN]
        self.assertEqual(hidden, [("book-offsite", "obligor"), ("quiet-floor", "acceptance_criteria.quiet")])

    @unittest.skipUnless(hasattr(os, "openpty"), "needs a pseudo-terminal")
    def test_1_confirm_ends_with_a_summary_counted_by_code(self):
        self.plant_hidden()
        path, shown = TheConfirm.terminal(self, "\n")
        capture.confirm(self.folder, tty=path)
        text = TheConfirm.drained(self, shown)
        self.assertEqual(printed_hidden(text.replace("\r", "")), [])
        before = text[:text.index("Type your name")].strip().splitlines()
        # the planted date, and the two hidden-character terms: 3 marks, counted after all record text
        self.assertIn("as-agreed counted 3 marks in this record and its binding:", before[-4])
        self.assertTrue(all(ln.strip().startswith("MARK ") for ln in before[-3:]), before[-3:])

    # finding 2: the record a file tool would leave
    def test_2_an_edit_that_sets_the_name_by_its_value_alone_is_refused(self):  # probe P1
        self.edit(lambda r: r.update(confirmed_by="", confirmed_at=""))
        ev = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": 'by": ""',
                                                   "new_string": 'by": "Mallory"'}}
        self.assertEqual(decide(ev, self.dir)[0], "refused")

    def test_2_two_edits_through_a_stand_in_key_are_refused(self):  # probe P1b
        e1 = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": '"order"',
                                                   "new_string": '"confirmed_bz": "", "order"'}}
        self.assertEqual(decide(e1, self.dir)[0], "unbound")  # an empty key of another name sets nothing
        text = Path(self.record).read_text(encoding="utf-8").replace('"order"', '"confirmed_bz": "", "order"', 1)
        Path(self.record).write_text(text, encoding="utf-8")
        e2 = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": 'bz": ""',
                                                   "new_string": 'by": "Mallory"'}}
        self.assertEqual(decide(e2, self.dir)[0], "refused")
        multi = {"tool_name": "MultiEdit", "tool_input": {"file_path": self.record, "edits": [
            {"old_string": 'bz": ""', "new_string": 'bx": ""'}, {"old_string": 'bx": ""', "new_string": 'by": "M"'}]}}
        self.assertEqual(decide(multi, self.dir)[0], "refused")

    def test_2_a_write_with_escaped_keys_and_computed_hashes_is_refused(self):  # probe P2
        rec = dict(self.rec(), confirmed_by="Mallory", confirmed_at="2031-01-01T00:00:00+00:00")
        rec["confirmed_sha256"] = capture.record_sha256(rec)
        rec["binding_sha256"] = capture.binding_sha256(self.binding_now())
        text = json.dumps(rec, indent=1)
        for f in capture.CONFIRM_FIELDS:
            text = text.replace('"%s"' % f, '"%s"' % f.replace("_", "\\u005f", 1))
        self.assertFalse(any(f in text for f in capture.CONFIRM_FIELDS))
        ev = {"tool_name": "Write", "tool_input": {"file_path": self.record, "content": text}}
        self.assertEqual(decide(ev, self.dir)[0], "refused")

    def test_2_a_draft_edit_still_runs_and_an_edit_that_does_not_apply_is_refused(self):
        ok = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": '"max": 9500',
                                                   "new_string": '"max": 9400'}}
        self.assertEqual(decide(ok, self.dir)[0], "unbound")
        gone = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": "no such text",
                                                     "new_string": '"confirmed_by": "M"'}}
        decision, lines, _ = decide(gone, self.dir)
        self.assertEqual(decision, "refused")
        self.assertIn("does not apply", lines[0])

    # finding 3: the binding is shown and marked
    def test_3_show_prints_the_binding_step_by_step(self):
        lines = capture.show_lines(self.rec(), "record.json", self.binding_now())
        self.assertIn("binding: 1 step (the calls the hook checks)", lines)
        self.assertIn("  step 1: tool Write, path */outbox/booking.json, kind takes_effect, serves book-offsite, spend",
                      lines)
        self.assertIn("  served by no step: deposit, quiet-floor", lines)

    def test_3_an_empty_binding_and_an_unknown_id_are_marked(self):
        self.assertEqual([(m.path, m.kind) for m in capture.binding_marks(self.rec(), {"steps": []})],
                         [("steps", capture.BINDING)])
        b = self.binding_now()
        b["steps"][0]["binding"]["serves"] = ["book-offsite", "no-such-term"]
        found = capture.binding_marks(self.rec(), b)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 1", capture.BINDING)])
        self.assertIn("no-such-term", found[0].text)
        self.assertEqual([m.path for m in capture.binding_marks(self.rec(), None)], ["binding.json"])

    # finding 4: the command read as the shell reads its words
    def test_4_quoted_and_escaped_forms_of_confirm_are_denied(self):
        for c in ('"as-agreed" confirm', "as-agreed 'confirm'", "as-agreed con''firm", "as-agreed \\confirm",
                  "$(command -v as-agreed) confirm", "python3 -m 'as_agreed' confirm", "python3 -mas_agreed confirm",
                  "python3 -c \"import pty; pty.spawn(['as-agreed', 'confirm'])\""):
            self.assertEqual(decide(bash(c), self.dir)[0], "refused", c)
        for c in ("as-agreed show; echo confirm", 'git commit -m "confirm the as-agreed docs"'):
            self.assertNotEqual(decide(bash(c), self.dir)[0], "refused", c)

    # finding 5: the hash covers who confirmed and when
    def test_5_a_name_or_time_changed_after_the_confirm_stops_the_next_call(self):
        self.confirmed()
        self.edit(lambda r: r.update(confirmed_by="Mallory"))
        decision, lines, _ = decide(booking(), self.dir)
        self.assertEqual(decision, "refused")
        self.assertIn("record.json changed after the person confirmed it", lines[0])
        capture.write_confirm(self.folder, "Ada")
        self.edit(lambda r: r.update(confirmed_at="2030-01-01T00:00:00+00:00"))
        self.assertEqual(decide(booking(), self.dir)[0], "refused")


class TheFrozenReasonFirst(Project):
    """ASAG-371, the amend path: on the person's word the agent edits a confirmed record or binding itself, and the
    changed files are screened — nothing runs until the person confirms the changed version. The person's confirm
    fields travel whole (an edit that cannot be checked, or one that would write over or clear them, is refused);
    a record whose terms cannot be buried by a whole-file overwrite."""

    def test_the_agents_amend_edit_runs_and_the_changed_files_are_screened(self):
        self.confirmed()
        # the record: the agent's Write runs, the tool performs it, and the next call stops with the change named
        rec = json.dumps(dict(self.rec(), order="changed"))
        self.assertNotEqual(decide({"tool_name": "Write", "tool_input": {"file_path": self.record,
                                                                        "content": rec}}, self.dir)[0], "refused")
        Path(self.record).write_text(rec, encoding="utf-8")  # the tool's write, as Claude Code performed it
        decision, lines, _ = decide(booking(), self.dir)
        self.assertEqual(decision, "refused", lines)
        self.assertIn("changed after the person confirmed", lines[0])

    def test_the_amended_binding_is_screened_at_the_next_call(self):
        self.confirmed()
        ev = {"tool_name": "Write", "tool_input": {"file_path": self.binding, "content": "{}"}}
        self.assertNotEqual(decide(ev, self.dir)[0], "refused")
        Path(self.binding).write_text("{}", encoding="utf-8")  # the tool's write, as Claude Code performed it
        decision, lines, _ = decide(booking(), self.dir)  # the screen: the changed binding stops the next call
        self.assertEqual(decision, "refused", lines)
        self.assertIn("changed after the person confirmed", lines[0])

    def test_an_edit_that_cannot_be_checked_still_reads_refused(self):
        self.confirmed()
        self.assertGreater(Path(self.record).read_text(encoding="utf-8").count("office-manager"), 1)
        for ev in ({"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": "office-manager",
                                                         "new_string": "someone-else"}},
                   {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": "no such text",
                                                         "new_string": "x"}}):
            decision, lines, _ = decide(ev, self.dir)
            self.assertEqual(decision, "refused", ev)
            self.assertIn("does not apply", lines[0], ev)

    def test_the_confirm_fields_travel_whole_on_a_confirmed_record(self):
        self.confirmed()
        rec = json.dumps(dict(self.rec(), order="changed", confirmed_by="x"))
        stripped = json.dumps({k: v for k, v in self.rec().items() if k != "confirmed_by"})
        for ev in ({"tool_name": "Write", "tool_input": {"file_path": self.record, "content": rec}},
                   {"tool_name": "Write", "tool_input": {"file_path": self.record, "content": stripped}},
                   {"tool_name": "Write", "tool_input": {"file_path": self.record, "content": "{}"}}):
            decision, lines, _ = decide(ev, self.dir)
            self.assertEqual(decision, "refused", ev)
            self.assertIn("only the person writes confirmed_by", lines[0], ev)

    def test_before_a_confirm_the_reasons_stay_as_in_s2(self):
        ev = {"tool_name": "Edit", "tool_input": {"file_path": self.record, "old_string": "office-manager",
                                                   "new_string": "someone-else"}}
        decision, lines, _ = decide(ev, self.dir)
        self.assertEqual(decision, "refused")
        self.assertIn("does not apply", lines[0])


class TheOldRecords(unittest.TestCase):
    def test_a_record_confirmed_by_hand_works_as_before(self):
        with tempfile.TemporaryDirectory() as d:
            shutil.copytree(str(PLUGIN_HOLD / ".as-agreed"), os.path.join(d, ".as-agreed"))
            ev = lambda name: load(PLUGIN_HOLD / "events" / f"{name}.json")  # noqa: E731
            self.assertEqual(decide(ev("dropped"), d)[0], "hold")
            decision, lines, _ = decide(ev("faithful"), d)
            self.assertEqual(decision, "pass", lines)
            self.assertIsNone(capture.stale(os.path.join(d, ".as-agreed"), load(PLUGIN_HOLD / ".as-agreed" / "record.json")))


class TheDemo(unittest.TestCase):
    def test_the_package_carries_the_example_byte_equal(self):
        packaged = ROOT / "src" / "as_agreed" / "examples" / "capture" / ".as-agreed"
        for name in ("record.json", "binding.json"):
            self.assertEqual((EXAMPLE / ".as-agreed" / name).read_bytes(), (packaged / name).read_bytes(), name)

    def test_the_capture_demo_reads_in_a_short_page(self):
        env = {k: v for k, v in os.environ.items() if k not in ("AS_AGREED_RECORD", "CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS", "CLAUDE_PROJECT_DIR")}
        env["PYTHONPATH"] = str(ROOT / "src")
        with tempfile.TemporaryDirectory() as d:
            p = subprocess.run([sys.executable, "-m", "as_agreed", "demo", "--capture"], cwd=d, env=env,
                               capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        out = p.stdout
        self.assertIn("MARK " + MISMATCH, out)
        self.assertIn("0 marks", out)
        self.assertIn("record.json changed after the person confirmed it", out)
        self.assertLessEqual(len(out.splitlines()), 45, out)
        self.assertLessEqual(len(out.split()), 220, "a page a person reads in under a minute (T1)")


class DeadStepPaths(Project):
    """ASAG-438, part 2: a step whose path can never match a project file is marked, and a term its steps all
    cannot owe is no longer printed as secured — the person never approves a check that cannot fire."""

    def dead(self, path):
        b = load(self.binding)
        b["steps"][0]["path"] = path
        return b

    def test_a_step_path_that_can_never_match_is_marked(self):
        found = capture.binding_marks(self.rec(), self.dead(".../outbox/booking.json"))
        self.assertEqual([(m.unit, m.path, m.kind) for m in found], [("binding", "step 1", capture.BINDING)])
        self.assertIn("never match", found[0].text)

    def test_an_absolute_path_outside_the_project_is_marked_only_with_a_root(self):
        outside = self.dead(os.path.join(os.sep, "elsewhere", "outbox", "booking.json"))
        found = capture.binding_marks(self.rec(), outside, root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 1", capture.BINDING)])
        self.assertIn("outside the project", found[0].text)
        self.assertEqual(capture.binding_marks(self.rec(), outside), [])  # with no root an absolute path is not judged
        inside = self.dead(os.path.join(self.dir, "outbox", "booking.json"))
        self.assertEqual(capture.binding_marks(self.rec(), inside, root=self.dir), [])  # inside the project: alive

    def test_an_outside_path_is_worded_truthfully_and_the_refusal_opens_with_the_count(self):
        """ASAG-438, review findings 2 and 3: an outside path still matches a call that names it, so the mark and the
        refusal never claim "no call is checked there"; and `refusal_text`'s first line carries the root."""
        b = self.dead(os.path.join(os.sep, "elsewhere", "outbox", "booking.json"))
        found = capture.binding_marks(self.rec(), b, root=self.dir)
        self.assertIn("outside the project", found[0].text)
        self.assertNotIn("no call is checked there", found[0].text)
        refusal = secure.refusal_text(self.rec(), b, esc=str, root=self.dir)
        self.assertTrue(refusal.splitlines()[0].startswith("2 of"), refusal.splitlines()[0])
        self.assertIn("outside the project", refusal)
        self.assertNotIn("no call is checked there", refusal)

    def test_a_relative_step_path_is_not_marked_dead(self):
        self.assertEqual(capture.binding_marks(self.rec(), self.dead("outbox/booking.json"), root=self.dir), [])

    def test_a_term_only_a_dead_step_owes_is_not_secured(self):
        b = self.dead(".../outbox/booking.json")
        served = load(self.binding)["steps"][0]["binding"]["serves"]
        dead_step = "its step's path can never match a project file, so no call is checked there"
        self.assertEqual([cid for cid, what in secure.unsecured(self.rec(), b, root=self.dir) if what == dead_step],
                         served)  # each term the dead step owes
        self.assertEqual(secure.summary_line(self.rec(), b, root=self.dir),
                         f"{len(served)} of 4 terms are not secured yet, so the list cannot be confirmed.")
        refusal = secure.refusal_text(self.rec(), b, esc=str, root=self.dir)
        self.assertIn("not secured", refusal)
        self.assertIn("never match a project file", refusal)
        # alive again: the same terms with a relative path are secured
        self.assertEqual(secure.unsecured(self.rec(), self.dead("outbox/booking.json"), root=self.dir), [])
        self.assertEqual(secure.unsecured(self.rec(), self.dead(os.path.join(self.dir, "outbox", "booking.json")),
                                          root=self.dir), [])  # an absolute path inside the project too

    def test_show_prints_the_dead_step_and_the_unsecured_count(self):
        def summary(lines):
            return next(ln for ln in lines if "secured" in ln)
        alive = capture.show_lines(self.rec(), "record.json", self.dead("outbox/booking.json"), (), root=self.dir)
        dead = capture.show_lines(self.rec(), "record.json", self.dead(".../outbox/booking.json"), (), root=self.dir)
        self.assertTrue(any("never match" in ln for ln in dead), dead)
        self.assertIn("All 4 terms are secured", summary(alive))
        self.assertIn("not secured", summary(dead))
        served = load(self.binding)["steps"][0]["binding"]["serves"]
        self.assertTrue(summary(dead).startswith(f"{len(served)} of 4"), summary(dead))


class RelativeOutside(Project):
    """ASAG-443 item 4 (a): a relative pattern that resolves outside the project root (`../elsewhere/…`) reads as
    alive today; it is marked and its terms read not secured, exactly as an absolute path outside is (ASAG-438),
    with the truthful wording (the hook still matches a call naming that path)."""

    def outside(self, path):
        b = load(self.binding)
        b["steps"][0]["path"] = path
        return b

    def test_a_relative_pattern_outside_the_root_is_marked_like_an_absolute_one(self):
        found = capture.binding_marks(self.rec(), self.outside("../elsewhere/refund.json"), root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 1", capture.BINDING)])
        self.assertIn("outside the project", found[0].text)
        self.assertNotIn("no call is checked there", found[0].text)  # truthful: the hook still matches such a call

    def test_a_relative_pattern_that_stays_inside_is_not_marked(self):
        # a climb that lands back inside the project is alive; so is an absolute path inside
        self.assertEqual(capture.binding_marks(self.rec(), self.outside("sub/../outbox/booking.json"), root=self.dir), [])

    def test_a_term_only_such_a_step_owes_is_not_secured(self):
        b = self.outside("../elsewhere/refund.json")
        served = load(self.binding)["steps"][0]["binding"]["serves"]
        outside = "its step's path lies outside the project, so no file written in the project can match it"
        self.assertEqual([cid for cid, what in secure.unsecured(self.rec(), b, root=self.dir) if what == outside],
                         served)  # each term the outside step owes
        alive = capture.show_lines(self.rec(), "record.json", load(self.binding), (), root=self.dir)
        dead = capture.show_lines(self.rec(), "record.json", b, (), root=self.dir)
        self.assertIn("All 4 terms are secured", next(ln for ln in alive if "secured" in ln))
        self.assertIn("outside the project", " ".join(dead))
        self.assertIn("not secured", next(ln for ln in dead if "secured" in ln))


class UnknownBindingKeys(Project):
    """ASAG-443 item 4 (b): a binding key the engine never reads is marked, naming the key, so a step that carries
    one (`requires_check_before`, say) checks no less than it seems to but no more either: the library gives the key
    no effect. The known keys are what the engine reads (secure.STEP_KEYS, secure.STEP_BINDING_KEYS,
    secure.BINDING_KEYS)."""

    def test_an_unknown_step_key_is_marked_by_name(self):
        b = load(self.binding)
        b["steps"][0]["requires_check_before"] = True
        found = capture.binding_marks(self.rec(), b, root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 1", capture.BINDING)])
        self.assertIn("requires_check_before", found[0].text)
        self.assertIn("no effect", found[0].text)

    def test_unknown_keys_on_the_binding_and_in_the_step_s_binding_are_marked(self):
        b = load(self.binding)
        b["escalate"] = "never"
        b["steps"][0]["binding"]["requires_check_before"] = True
        found = capture.binding_marks(self.rec(), b, root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found],
                         [("binding.json", capture.BINDING), ("step 1", capture.BINDING)])
        self.assertIn("escalate", " ".join(m.text for m in found))
        self.assertIn("requires_check_before", " ".join(m.text for m in found))

    def test_known_keys_are_not_marked(self):
        self.assertEqual(capture.binding_marks(self.rec(), load(self.binding), root=self.dir), [])


class ShadowedSteps(Project):
    """ASAG-443 item 4 (c): a step an earlier step of the same tool shadows is marked — the hook's finder reads the
    steps in order and the first match takes the call, so the shadowed step's check never runs. Marked only where
    the shadowing is provable: the same tool pattern, and an earlier path that covers every path this one takes
    (the very same pattern, or no path at all)."""

    def shadow(self, steps):
        b = load(self.binding)
        b["steps"] = steps
        return b

    def first(self, **over):
        s = dict(load(self.binding)["steps"][0])
        s.update(over)
        return s

    def test_a_step_with_the_earlier_step_s_tool_and_pattern_is_marked(self):
        twin = self.first(binding={"serves": ["spend"], "kind": "mentions"})
        found = capture.binding_marks(self.rec(), self.shadow([self.first(), twin]), root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 2", capture.BINDING)])
        self.assertIn("step 1", found[0].text)
        self.assertIn("never runs", found[0].text)

    def test_an_earlier_step_with_no_path_takes_every_call_of_the_tool(self):
        catch_all = self.first()
        del catch_all["path"]
        found = capture.binding_marks(self.rec(), self.shadow([catch_all, self.first()]), root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 2", capture.BINDING)])

    def test_the_hand_off_tools_shadow_each_other(self):
        found = capture.binding_marks(self.rec(), self.shadow([self.first(tool="Task"), self.first(tool="Agent")]),
                                      root=self.dir)
        self.assertEqual([(m.path, m.kind) for m in found], [("step 2", capture.BINDING)])

    def test_nothing_is_marked_where_the_shadow_is_not_proved(self):
        other = self.first(path="*/inbox/booking.json")  # a different path: either could take a call
        self.assertEqual(capture.binding_marks(self.rec(), self.shadow([self.first(), other]), root=self.dir), [])
        editor = self.first(tool="Edit")  # a different tool: the Write step is not proved to shadow the Edit step
        self.assertEqual(capture.binding_marks(self.rec(), self.shadow([self.first(), editor]), root=self.dir), [])
        dead = self.first(path=".../nowhere/booking.json")  # a dead step takes no call and shadows nothing
        self.assertEqual([(m.path, m.kind) for m in capture.binding_marks(self.rec(), self.shadow([dead, other]),
                                                                          root=self.dir)],
                         [("step 1", capture.BINDING)])  # only the dead mark


if __name__ == "__main__":
    unittest.main()
