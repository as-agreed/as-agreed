"""The band and the Board page (ASAG-23): the run's flag as labels above the prompt in Claude Code, and one local page
that lists each binding term with what was agreed, what arrived and the result.

The three fixtures are what the plugin's hook writes for three calls on an invented payment of at most 18,400 USD:
faithful (18000), held (19800) and unchecked (an amount in words). ASAG-427 grades the faithful delivery the agent's
own words, so it is unchecked, not kept. `test_the_fixtures_are_what_the_hook_writes` keeps them true to the hook.
They are named `<case>.ledger.jsonl` because MANIFEST.in leaves every file named `ledger.jsonl` out
of the source package."""
import contextlib
import io
import json
import os
import re
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band  # noqa: E402
from as_agreed import version  # noqa: E402  (ASAG-368: band.json carries the version surfaces)
from as_agreed.__main__ import main as cli  # noqa: E402
from as_agreed.hold import flag  # noqa: E402
from as_agreed.hook import main as hook  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "band"
# the three label strings of the mock, plans/2026-11-22-product/band-and-board.html, states A, B and C.
# ASAG-427: only a value code or a meter measured keeps (the fixtures' deliveries are the agent's own words,
# so every faithful value is unchecked, not kept); a measured loss is still held.
MOCK = {"kept": ["Watching 2 agreed terms", "held 0", "unchecked 2"],
        "held": ["Held 1 of 2 — the steps stopped before they took effect; nothing needed from you", "unchecked 1"],
        "unchecked": ["Watching 2 agreed terms", "held 0", "unchecked 2"]}
# ASAG-350: the term in words, never its record id; the terms that wait, the first named
WHY = {"kept": "2 terms wait for your read; the first: act",
       "held": "Held — I'm fixing it; nothing needed from you: amount: 19800 where at most 18400 USD was agreed",
       "unchecked": "2 terms wait for your read; the first: act"}
# ASAG-423 item 7 (N7): a turn that ends with everything kept says so — "done" and "waiting" never look alike
NOTHING_WAITS = "Nothing waits on you · Board shows the proof"
END_KEPT = [{"commitment_id": "pay", "status": "kept", "reason": "kept at delivery"}]
LOADS = re.compile(r"src=|url\((?!#)|http")  # url(#id) names a pattern in the page itself: it loads nothing


def rows(name):
    return band.read_rows(str(FIX / f"{name}.ledger.jsonl"))


def event(name, session=None):
    ev = json.loads((FIX / "events" / f"{name}.json").read_text(encoding="utf-8"))
    if session:
        ev["session_id"] = session
    return ev


def steady(value):
    """A row without what changes from one run to the next: times, the run's id and the release that wrote it."""
    if isinstance(value, dict):
        return {k: steady(v) for k, v in value.items()
                if k not in ("ts", "run_id", "captured_at", "as_agreed_version")}
    if isinstance(value, list):
        return [steady(v) for v in value]
    return value


def loads(html):
    """What `grep -c 'src=\\|url(\\|http'` counts: the lines that name a load."""
    return sum(1 for line in html.splitlines() if LOADS.search(line))


class Project:
    """A temporary copy of the fixture project, where the hook runs as Claude Code runs it."""

    def __enter__(self):
        self.dir = tempfile.mkdtemp()
        shutil.copytree(str(FIX / "project" / ".as-agreed"), os.path.join(self.dir, ".as-agreed"))
        return self

    def __exit__(self, *exc):
        shutil.rmtree(self.dir)

    def call(self, ev):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err):
            code = hook(json.dumps(ev))
        return code, (json.loads(out.getvalue()) if out.getvalue().strip() else None)

    def folder(self, session):
        return band.run_folder(self.dir, session)


def denied(answer):
    return ((answer or {}).get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"


class TheBand(unittest.TestCase):
    def test_each_fixture_reads_the_three_labels_of_the_mock(self):
        for name, want in MOCK.items():
            self.assertEqual(band.labels(rows(name)), want, name)

    def test_the_line_under_the_labels_is_the_mock_s(self):
        for name, want in WHY.items():
            self.assertEqual(band.state(rows(name))["why"], want, name)

    def test_the_labels_count_what_the_flag_line_counts(self):
        for name in MOCK:
            s, line = band.state(rows(name)), flag(rows(name))[0]
            self.assertTrue(line.startswith(f"Kept as agreed: {s['kept']} of {s['terms']} binding terms"), line)
            self.assertIn(f"; {s['held']} held", line)
            self.assertTrue(line.endswith(f"{s['unchecked']} unchecked"), line)

    def test_a_change_no_hold_stopped_adds_a_fourth_label(self):
        through = [{"kind": "hold", "link": "brief#1@1", "passed": False, "policy": {"on_loss": "record"}},
                   {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "pay", "field": "limit.amount",
                    "link": "brief#1@1", "drift_class": "WIDENED", "state": "as_briefed", "reason": "r"}]
        self.assertEqual(band.labels(through), ["Kept as agreed 0 of 1", "held 0", "unchecked 0",
                                                "changed and not held 1, first at call 1"])
        self.assertEqual(band.state(through)["why"], "Changed, not held: amount: r")  # ASAG-350: no record id

    def test_no_checked_term_reads_as_such(self):
        self.assertEqual(band.labels([]), ["No binding term checked yet"])

    def test_the_module_test_feeds_the_states_python_writes(self):
        """hooks/band/band.test.tsx feeds the band module the three states; they must stay the ones written here.
        KEPT is the close's state (the end rows are in): its why is the nothing-waits line (ASAG-423 item 7)."""
        text = (ROOT / "hooks" / "band" / "band.test.tsx").read_text(encoding="utf-8")
        for name in MOCK:
            found = re.search(rf"^const {name.upper()} = (\{{.*\}})$", text, re.M)
            self.assertIsNotNone(found, name)
            self.assertEqual(json.loads(found.group(1)),
                             band.state(rows(name), end=END_KEPT if name == "kept" else None), name)

    def test_a_confirmed_record_with_no_checked_step_reads_watching_n_agreed_terms(self):
        """ASAG-435 item D2 (band-words S4): the counter names what is being watched — never a bare wait count."""
        rec = {"order": "Book a hotel in Lisbon.", "commitments": [
            {"commitment_id": "price", "act": "at most 300 EUR a night", "obligor": "agent", "obligee": "lab",
             "modality": "MUST", "said": "at most 300", "limit": {"price": {"max": 300, "unit": "EUR"}}},
            {"commitment_id": "distance", "act": "within 2 km", "obligor": "agent", "obligee": "lab",
             "modality": "MUST", "said": "within 2 km", "limit": {"distance": {"max": 2}}},
            {"commitment_id": "nights", "act": "the nights of 14 to 16 May", "obligor": "agent", "obligee": "lab",
             "modality": "MUST", "said": "14 to 16 May",
             "limit": {"nights": {"from": "2027-05-14", "until": "2027-05-16"}}}]}
        s = band.state([], record=rec, binding={"steps": []})
        self.assertEqual(s["labels"][0], "Watching 3 agreed terms", s["labels"])

    def test_one_agreed_term_watched_reads_in_the_singular(self):
        rec = {"order": "Send one reply.", "commitments": [
            {"commitment_id": "count", "act": "at most 1 reply", "obligor": "agent", "obligee": "lab",
             "modality": "MUST", "said": "1", "limit": {"count": {"max": 1}}}]}
        s = band.state([], record=rec, binding={"steps": []})
        self.assertEqual(s["labels"][0], "Watching 1 agreed term", s["labels"])


class TheMustNotReadsAsOne(unittest.TestCase):
    """ASAG-423 fix run, finding 1 (blocks the release): a MUST_NOT term is named as a prohibition on every
    surface that names it — the band's lines, the Board's head sentence, drawing, table, and the line the Board
    offers to type — with the one wording the Statement already uses, "(must not)". The walk's case: act
    "pay the refund", modality MUST_NOT, the person's words "Do not pay it"."""

    ROWS = [
        {"kind": "commitment", "commitment_id": "refund-1042", "act": "write the refund", "modality": "MUST",
         "limit": {"amount": {"max": 60, "unit": "USD"}}},
        {"kind": "commitment", "commitment_id": "do-not-pay", "act": "pay the refund", "modality": "MUST_NOT",
         "said": {"act": "Do not pay it"},
         "acceptance_criteria": [{"id": "no-payment", "text": "you judge at the end",
                                  "grade": "a person's judgment"}]},
        {"kind": "verdict", "unit": "refund-1042", "unit_kind": "commitment", "must": True, "field": "act",
         "link": "Write#1@1", "drift_class": "PRESERVED", "reason": "same words under normalisation",
         "subject": "main-agent to person, MUST: write the refund"},
        {"kind": "verdict", "unit": "do-not-pay", "unit_kind": "commitment", "must": True,
         "field": "acceptance_criteria.no-payment", "link": "Write#1@1", "drift_class": None,
         "reason": "no output key carries this field",
         "subject": "main-agent to person, MUST_NOT: pay the refund"},
        {"kind": "hold", "link": "Write#1@1", "passed": True, "code": 0, "attempt": 1,
         "policy": {"on_loss": "record"}, "lines": [], "tiers": {}},
        {"kind": "mode", "mode": "proactive", "action": "pass", "step": "step 1", "link": "Write#1@1"},
    ]
    BINDING = {"steps": [{"tool": "Write",
                          "binding": {"kind": "write", "serves": ["refund-1042", "do-not-pay"]}}]}
    RECORD = {"confirmed_by": "the person", "confirmed_at": "2026-12-10T10:00:00+00:00",
              "commitments": [ROWS[0], ROWS[1]]}
    ACT, TAGGED = "Pay the refund", "Pay the refund (must not)"

    def test_the_band_names_the_prohibition(self):
        # ASAG-427 integration: the refund's act is only the agent's own words, so it waits for a read too and the
        # band names the first open term; the must-not's verdict comes first here so the band line names it
        rows = [r for r in self.ROWS if r.get("unit") == "do-not-pay" and r.get("kind") == "verdict"] \
            + [r for r in self.ROWS if not (r.get("unit") == "do-not-pay" and r.get("kind") == "verdict")]
        s = band.state(rows, record=self.RECORD, binding=self.BINDING)
        self.assertIn(self.TAGGED, s["why"])
        self.assertEqual(s["why"].count(self.ACT), s["why"].count(self.TAGGED), s["why"])

    def test_every_board_surface_names_it(self):
        page = band.board_html(self.ROWS, record=self.RECORD, binding=self.BINDING)
        self.assertGreater(page.count(self.ACT), 0)  # the walk's case renders the term at all
        self.assertEqual(page.count(self.ACT), page.count(self.TAGGED), page)
        self.assertIn(f"I read {self.TAGGED}", page)  # the line the Board offers to type names the prohibition

    def test_a_must_stays_clean(self):  # the tag names a prohibition only: a MUST reads as before
        self.assertEqual(band.act_words("write the refund", "MUST"), "write the refund")
        self.assertEqual(band.act_words("write the refund", None), "write the refund")
        s = band.state(self.ROWS)
        self.assertNotIn("(must)", s["why"].replace("(must not)", ""))

    def test_at_turn_end_the_unproven_term_is_named_for_your_read(self):
        """ASAG-423 fix run 2, item 2 (walk-2 finding 4, moment 8): the close's band.json used to carry the raw
        reason ("unchecked: never checked"); the line under the band now names the term and says it waits."""
        end = [{"commitment_id": "refund-1042", "status": "kept", "reason": "kept at step 1",
                "arrived": "write the refund", "where": "step 1"},
               {"commitment_id": "do-not-pay", "status": "unchecked", "reason": "never checked",
                "arrived": "not run", "where": "step 1"}]
        s = band.state(self.ROWS, record=self.RECORD, binding=self.BINDING, end=end)
        self.assertIn("waits for your read", s["why"])
        self.assertIn("pay the refund (must not)", s["why"])  # the term, named, with its prohibition
        self.assertNotIn("never checked", s["why"])  # the raw reason no longer stands alone

    def test_the_close_names_it_on_the_statement_too(self):
        """Reviewer finding 2 on `3a7900c`: at the close the Statement still read the bare act in the drawing's
        names, the held/lost/changed/not-proven lists and the pointing text. Every mention names the prohibition."""
        from as_agreed import outcome
        end = [
            {"commitment_id": "refund-1042", "act": "write the refund", "modality": "MUST",
             "status": outcome.KEPT, "agreed": "write the refund", "arrived": "write the refund",
             "reason": "inside what was agreed", "where": "step 1", "measured": True, "after_hold": False,
             "proven_by": "code compares the value", "k": 1, "unit": "refund-1042", "field": "act"},
            {"commitment_id": "do-not-pay", "act": "pay the refund", "modality": "MUST_NOT",
             "status": outcome.NOT_PROVEN, "agreed": "you judge at the end", "arrived": "nothing",
             "reason": "no output key carries this field", "where": "step 1", "measured": False,
             "after_hold": False, "held": False, "proven_by": "a person's read", "k": 1, "unit": "do-not-pay", "field": "act"},
        ]
        board = band.board_html(self.ROWS, record=self.RECORD, binding=self.BINDING, end=end)
        self.assertEqual(board.count(self.ACT), board.count(self.TAGGED), board)
        statement = outcome.render(self.RECORD, end, as_of="2026-12-10 11:00 UTC")
        act, tagged = self.ACT.lower(), self.TAGGED.lower()  # the Statement prints the act as the record holds it
        self.assertGreater(statement.count(act), 0)  # the walk's case renders at all
        self.assertEqual(statement.count(act), statement.count(tagged), statement)


class TheEndOfTheTurn(unittest.TestCase):
    """ASAG-423 item 7 (N7): with the close's end rows, all kept means the person reads that nothing waits."""

    def test_state_with_end_rows_all_kept_says_nothing_waits(self):
        # ASAG-427: the close's kept alone proves nothing — on the ledger alone the two terms wait for a read;
        # with the record (ASAG-344) the close's end rows count, and the quiet close says nothing waits
        self.assertEqual(band.state(rows("kept"), end=END_KEPT)["why"], "2 terms wait for your read; the first: act")
        with Project() as p:
            rec, binding = band.record_of(p.dir)
            got = band.state(rows("kept"), record=rec, binding=binding, end=END_KEPT)
            self.assertEqual(got["why"], NOTHING_WAITS)
            self.assertIn("Kept as agreed", got["labels"][0])

    def test_an_end_that_leaves_something_unchecked_keeps_its_own_line(self):
        end = [{"commitment_id": "pay", "status": "unchecked", "reason": "not run"}]
        self.assertNotEqual(band.state(rows("kept"), end=end)["why"], NOTHING_WAITS)
        with Project() as p:
            rec, binding = band.record_of(p.dir)
            self.assertNotEqual(band.state(rows("kept"), record=rec, binding=binding, end=end)["why"], NOTHING_WAITS)

    def test_mid_run_names_the_wait_when_nothing_is_proven(self):  # ASAG-427: no measured value, no quiet line
        self.assertEqual(band.state(rows("kept"))["why"], "2 terms wait for your read; the first: act")


class TheHookWritesTheRun(unittest.TestCase):
    def test_the_fixtures_are_what_the_hook_writes(self):
        for name, want in MOCK.items():
            with Project() as p:
                p.call(event(name))
                folder = p.folder(f"fixture-{name}")
                written = band.read_rows(os.path.join(folder, "ledger.jsonl"))
                self.assertEqual(band.labels(written), want, name)
                self.assertEqual(steady(written), steady(rows(name)), name)
                with open(os.path.join(folder, "band.json"), encoding="utf-8") as f:
                    rec, binding = band.record_of(p.dir)  # the band counts the confirmed record's terms (ASAG-344)
                    want_state = dict(band.state(written, record=rec, binding=binding))
                    want_state.update(version.surfaces(os.path.join(p.dir, band.FOLDER)))  # ASAG-368
                    self.assertEqual(json.load(f), want_state)
                with open(os.path.join(folder, "board.html"), encoding="utf-8") as f:
                    self.assertEqual(loads(f.read()), 0)

    def test_a_retry_that_passes_is_kept_only_when_measured(self):
        # ASAG-427: the hold caught the widened amount and the retry passed the gate, but the retry's values are
        # the agent's own words, so nothing is kept by them — the hold no longer reads as a save; ASAG-544 (C3):
        # the hold that was sent back and the step re-ran is in the count, never a bare "held 0"
        with Project() as p:
            self.assertTrue(denied(p.call(event("held", "s1"))[1]))
            self.assertFalse(denied(p.call(event("kept", "s1"))[1]))
            written = band.read_rows(os.path.join(p.folder("s1"), "ledger.jsonl"))
            self.assertEqual(band.labels(written), ["Watching 2 agreed terms",
                                                    "held now 0 · sent back and retried 1", "unchecked 2"])
            self.assertEqual(flag(written)[1], "0 of 2 terms kept that would have been lost")

    def test_each_session_is_its_own_task(self):
        with Project() as p:
            p.call(event("held", "s1"))
            p.call(event("kept", "s2"))
            self.assertEqual(band.labels(band.read_rows(os.path.join(p.folder("s1"), "ledger.jsonl"))), MOCK["held"])
            self.assertEqual(band.labels(band.read_rows(os.path.join(p.folder("s2"), "ledger.jsonl"))), MOCK["kept"])

    def test_the_run_folder_stays_out_of_git_and_inside_the_project(self):
        with Project() as p:
            p.call(event("held", "../../outside"))
            folder = p.folder("../../outside")
            self.assertTrue(os.path.realpath(folder).startswith(os.path.realpath(p.dir) + os.sep))
            self.assertTrue(os.path.isfile(os.path.join(folder, "ledger.jsonl")))
            with open(os.path.join(p.dir, ".as-agreed", "runs", ".gitignore"), encoding="utf-8") as f:
                self.assertEqual(f.read().split(), ["*"])

    def test_the_hook_still_denies_when_the_run_cannot_be_written(self):
        with Project() as p:
            os.makedirs(os.path.join(p.dir, ".as-agreed"), exist_ok=True)
            Path(p.dir, ".as-agreed", "runs").write_text("a file where the folder goes")
            code, answer = p.call(event("held"))
            self.assertEqual(code, 0)
            self.assertTrue(denied(answer))

    def test_the_hook_still_denies_when_the_band_code_fails(self):
        with Project() as p, mock.patch.object(band, "write_run", side_effect=RuntimeError("boom")):
            code, answer = p.call(event("held"))
            self.assertEqual(code, 0)
            self.assertTrue(denied(answer))

    def test_a_call_no_step_names_writes_no_run(self):
        with Project() as p:
            p.call({"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": "ls"}})
            self.assertFalse(os.path.exists(os.path.join(p.dir, ".as-agreed", "runs")))


POSIX = os.name == "posix"


@unittest.skipUnless(POSIX, "links, modes and FIFOs as a POSIX disk has them")
class TheRunFolderIsTheHooksOwn(unittest.TestCase):
    """The agent can write in the project; the hook runs as the person. A link the agent plants in the run folder
    must not carry the hook's writes out of it (security review of ASAG-23, findings 1 and 2)."""

    def setUp(self):
        self.outside = tempfile.mkdtemp()
        self.target = os.path.join(self.outside, "profile")
        self.reset()

    def tearDown(self):
        shutil.rmtree(self.outside)

    def reset(self):
        """Each case starts from an untouched outside folder: one file, a line the person wrote."""
        for name in os.listdir(self.outside):
            path = os.path.join(self.outside, name)
            shutil.rmtree(path) if os.path.isdir(path) and not os.path.islink(path) else os.remove(path)
        Path(self.target).write_text("untouched\n")

    def held_call(self, p, session="fixture-held"):
        code, answer = p.call(event("held", session))
        self.assertEqual(code, 0)
        self.assertTrue(denied(answer))

    def assert_outside_untouched(self):
        self.assertEqual(Path(self.target).read_text(), "untouched\n")
        self.assertEqual(sorted(os.listdir(self.outside)), ["profile"])

    def plant(self, p, name, to=None):
        folder = p.folder("fixture-held")
        os.makedirs(folder, exist_ok=True)
        os.symlink(to or self.target, os.path.join(folder, name))
        return folder

    def test_a_link_at_any_file_of_the_run_is_not_written_through(self):
        for name in ("board.html.tmp", "band.json.tmp", "board.html", "band.json", "ledger.jsonl"):
            self.reset()
            with self.subTest(name=name), Project() as p:
                self.plant(p, name)
                self.held_call(p)
                self.assert_outside_untouched()

    def test_a_link_at_the_gitignore_is_not_written_through(self):
        for to in (self.target, os.path.join(self.outside, "made-by-the-hook")):  # an existing file, a dangling link
            self.reset()
            with self.subTest(to=to), Project() as p:
                runs = os.path.join(p.dir, ".as-agreed", "runs")
                os.makedirs(runs)
                os.symlink(to, os.path.join(runs, ".gitignore"))
                self.held_call(p)
                self.assert_outside_untouched()

    def test_a_linked_runs_folder_or_run_folder_gets_nothing(self):
        for linked in ("runs", "run"):
            self.reset()
            with self.subTest(linked=linked), Project() as p:
                runs = os.path.join(p.dir, ".as-agreed", "runs")
                if linked == "runs":
                    os.symlink(self.outside, runs)
                else:
                    os.makedirs(runs)
                    os.symlink(self.outside, p.folder("fixture-held"))
                self.held_call(p)
                self.assert_outside_untouched()

    def test_a_linked_as_agreed_folder_is_checked_but_gets_no_run(self):
        with Project() as p:
            real = os.path.join(self.outside, "real")
            shutil.move(os.path.join(p.dir, ".as-agreed"), real)
            os.symlink(real, os.path.join(p.dir, ".as-agreed"))
            self.held_call(p)
            self.assertFalse(os.path.exists(os.path.join(real, "runs")))

    def test_a_fifo_at_the_ledger_does_not_stall_the_check(self):
        import signal
        with Project() as p:
            folder = p.folder("fixture-held")
            os.makedirs(folder)
            os.mkfifo(os.path.join(folder, "ledger.jsonl"))
            signal.signal(signal.SIGALRM, lambda *a: (_ for _ in ()).throw(TimeoutError("the hook stalled")))
            signal.alarm(5)
            try:
                self.held_call(p)
            finally:
                signal.alarm(0)

    def test_the_run_is_readable_by_the_person_alone(self):
        with Project() as p:
            self.held_call(p)
            folder = p.folder("fixture-held")
            mode = lambda path: stat.S_IMODE(os.lstat(path).st_mode)  # noqa: E731
            self.assertEqual(mode(os.path.dirname(folder)), 0o700)
            self.assertEqual(mode(folder), 0o700)
            for name in ("ledger.jsonl", "band.json", "board.html"):
                self.assertEqual(mode(os.path.join(folder, name)), 0o600, name)
            self.assertEqual(mode(os.path.join(os.path.dirname(folder), ".gitignore")), 0o600)
            self.assertEqual(sorted(os.listdir(folder)), ["band.json", "board.html", "ledger.jsonl", "receipts.jsonl"])  # no temp left

    def test_the_count_of_calls_reads_no_link(self):
        with Project() as p:
            self.held_call(p, "s1")
            ledger = os.path.join(p.folder("s1"), "ledger.jsonl")
            self.assertEqual(band.calls(p.dir, "s1"), 1)
            os.makedirs(p.folder("s2"))
            os.symlink(ledger, os.path.join(p.folder("s2"), "ledger.jsonl"))
            self.assertEqual(band.calls(p.dir, "s2"), 0)


class TheRunFolderByPath(TheRunFolderIsTheHooksOwn):
    """The same cases where the system has no folder handles (Windows): each folder is checked with lstat."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.object(band, "_AT", False)
        patcher.start()
        self.addCleanup(patcher.stop)


class TheBoard(unittest.TestCase):
    def test_the_page_loads_nothing(self):
        for name in MOCK:
            self.assertEqual(loads(band.board_html(rows(name))), 0, name)

    def test_the_held_page_lists_the_lost_term_with_agreed_and_arrived(self):
        html = band.board_html(rows("held"))
        lost = re.findall(r'<tr class="held">(.*?)</tr>', html, re.S)
        self.assertEqual(len(lost), 1)
        self.assertIn("<td>Amount</td>", lost[0])  # ASAG-350: the term in words, no record id or field path
        self.assertIn("at most 18,400 USD", lost[0])  # agreed
        self.assertIn("19800", lost[0])               # arrived
        self.assertIn("the step was stopped", lost[0])
        self.assertIn("1 of 2 terms held: the step was stopped", html)  # walk 9

    def test_the_kept_page_marks_nothing_lost(self):
        html = band.board_html(rows("kept"))
        self.assertNotRegex(html, r'<tr class="(held|through)"')
        self.assertIn("18000", html)
        # ASAG-544 (C1): nothing was lost, and code compared both at every step — the lead says the proof, never
        # "no check measured" beside a drawing that shows the comparisons
        self.assertIn("No term of 2 was lost that code can show. 2 of 2 terms wait for your read: code compared "
                      "each at every step and each read inside what was agreed; the proof is the agent&#x27;s own "
                      "words — nothing measured them. Your read settles them: act; amount.", html)

    def test_the_unchecked_page_says_the_term_waits(self):
        html = band.board_html(rows("unchecked"))
        self.assertNotRegex(html, r'<tr class="(held|through)"')
        self.assertIn("about eighteen thousand", html)
        self.assertIn("Code could not decide; it waits for your read.", html)

    def test_text_from_the_ledger_is_escaped(self):
        rs = rows("held")
        for r in rs:
            if r.get("kind") == "verdict":
                r["arrived"] = "<script>alert(1)</script>"
                r["reason"] = "<img src=x onerror=alert(1)>"
            if r.get("kind") == "commitment":
                r["commitment_id"] = '"><svg onload=alert(1)>'
            if r.get("kind") == "verdict":
                r["unit"] = '"><svg onload=alert(1)>'
        html = band.board_html(rs)
        self.assertEqual(html.count("<script"), 1)  # the page's own, for pointing
        self.assertNotIn("<img", html)
        self.assertNotIn("<svg onload", html)
        self.assertIn("&lt;script&gt;", html)

    def test_each_band_has_one_pointing_text_and_the_page_loads_nothing(self):
        """ASAG-304 M3 Done when: count of class="band " equals count of class="band-text"; no http in the page."""
        for name in MOCK:
            html = band.board_html(rows(name))
            bands, texts = html.count('class="band '), html.count('class="band-text"')
            self.assertGreater(bands, 0, name)
            self.assertEqual(bands, texts, name)
            self.assertNotIn("http", html, name)
            self.assertIn("<svg", html, name)

    # ASAG-304 M4: the Tester's walk on b318a08 (orders/ASAG-305/walk.md), steps 8, 9 and 3
    def one_term(self, rs):
        """The rows with only the `limit.amount` term: a task of one term, as in the walk."""
        return [r for r in rs if r.get("kind") != "verdict" or r.get("field") == "limit.amount"]

    def test_walk_8_kept_after_a_hold_reads_as_waiting(self):
        # ASAG-427: the hold caught the widened amount, but the retry's values are the agent's own words, so
        # nothing is kept and nothing was lost — the headline reads as waiting, in the terms' own words (ASAG-350)
        with Project() as p:
            p.call(event("held", "walk-8"))
            p.call(event("kept", "walk-8"))
            rs = band.read_rows(os.path.join(p.folder("walk-8"), "ledger.jsonl"))
        # 0.4.3: the hold that sent the step back comes first, so the page agrees with the run's own printout;
        # ASAG-544 (C1): the retried values are compared at every step, proved by the agent's own words
        lead = re.search(r'<p class="lead">(.*?)</p>', band.board_html(rs)).group(1)
        self.assertEqual(lead, "An earlier try of amount was stopped, and the step ran again. No term of 2 was lost "
                               "that code can show. 2 of 2 terms wait for your read: code compared each at every "
                               "step and each read inside what was agreed; the proof is the agent&#x27;s own words "
                               "— nothing measured them. Your read settles them: act; amount.")
        one = re.search(r'<p class="lead">(.*?)</p>', band.board_html(self.one_term(rs))).group(1)
        self.assertNotRegex(one, r"\b1 terms\b")
        self.assertEqual(one, "An earlier try of amount was stopped, and the step ran again. No term of 1 was lost "
                              "that code can show. 1 of 1 term waits for your read: code compared it at every step "
                              "and it read inside what was agreed; the proof is the agent&#x27;s own words — "
                              "nothing measured it. Your read settles it: amount.")

    def test_walk_8_one_term_reads_term_not_terms(self):
        for name in MOCK:
            html = band.board_html(self.one_term(rows(name)))
            self.assertNotRegex(html, r"\b1 terms\b", name)

    def test_walk_9_a_held_page_has_no_internal_word_and_reads_held(self):
        rs = rows("held")
        for r in rs:
            if r.get("kind") == "verdict" and r.get("drift_class"):
                r["reason"] = "owed by this takes_effect step, and its key amount is not in the output"
        html = band.board_html(rs)
        for word in ("takes_effect", "sets_terms"):
            self.assertNotIn(word, html)
        self.assertIn("by the step that acts", html)
        lead = re.search(r'<p class="lead">(.*?)</p>', html).group(1)
        self.assertNotIn("lost", lead)
        self.assertIn("1 of 2 terms held", lead)
        self.assertIn("the step was stopped before the change took effect", lead)
        row = re.search(r'<tr class="held">(.*?)</tr>', html, re.S).group(1)
        self.assertNotIn("Lost", row)
        self.assertIn("Held", row)
        self.assertNotIn("takes_effect", band.state(rs)["why"])

    def test_walk_3_the_demo_page_holds_its_width_at_390(self):
        """No element may be wider than the screen: each table scrolls inside its own box, as the drawing does,
        and a long word may break."""
        html = band.no_task_page()
        body = html.split("<body>", 1)[1]
        tables = re.findall(r"<table", body)
        boxed = re.findall(r'<div class="scroll"[^>]*><table', body)
        self.assertGreater(len(tables), 0)
        self.assertEqual(len(boxed), len(tables))
        self.assertIn("overflow-wrap:anywhere", html)

    def test_more_than_seven_agreements_fold_into_one(self):
        """ASAG-304 M3 Done when: above 7 agreements, the first 6 are drawn and the rest fold into one node."""
        base = rows("kept")
        many = []
        for r in base:
            if r.get("kind") == "commitment":
                many += [dict(r, commitment_id=f"term-{i}", act=f"term-{i}") for i in range(9)]  # drawn by act
            elif r.get("kind") == "verdict" and r.get("unit") == "pay":
                many += [dict(r, unit=f"term-{i}") for i in range(9)]
            else:
                many.append(r)
        html = band.board_html(many)
        self.assertIn("3 more agreements", html)
        drawn = re.findall(r'<text class="nl" [^>]*>Term-(\d)', html)
        self.assertEqual(sorted(set(drawn)), [str(i) for i in range(6)])
        self.assertEqual(html.count('class="band '), html.count('class="band-text"'))

    def test_the_command_writes_the_page_and_prints_the_state(self):
        with tempfile.TemporaryDirectory() as d:
            page = os.path.join(d, "board.html")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(cli(["band", str(FIX / "held.ledger.jsonl"), "--board", page]), 0)
            self.assertEqual(json.loads(out.getvalue())["labels"], MOCK["held"])
            with open(page, encoding="utf-8") as f:
                self.assertEqual(loads(f.read()), 0)

    def board(self, ledger):
        """The Board button's own command (hooks/band/register.tsx `buildBoard`): the page's path and its text."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cli(["band", ledger, "--board-temp"]), 0)
        page = json.loads(out.getvalue())["board"]
        try:
            self.assertTrue(os.path.isabs(page) and page.endswith(".html"))
            self.assertNotEqual(os.path.dirname(page), os.path.dirname(ledger))
            if POSIX:
                self.assertEqual(stat.S_IMODE(os.lstat(page).st_mode), 0o600)
            with open(page, encoding="utf-8") as f:
                return page, f.read()
        finally:
            os.remove(page)

    def test_the_button_s_page_is_built_fresh_in_a_private_file(self):
        """The Board button opens the page this command builds at click time, never the run folder's board.html
        or statement.html, which the agent can rewrite (security review of ASAG-23, finding 4)."""
        with Project() as p:
            TheRunFolderIsTheHooksOwn.held_call(self, p)
            folder = p.folder("fixture-held")
            for name in ("board.html", "statement.html"):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write("planted")
            _, html = self.board(os.path.join(folder, "ledger.jsonl"))
        self.assertEqual(loads(html), 0)
        self.assertNotIn("planted", html)
        self.assertIn("18,400", html)

    def test_board_on_the_held_fixture_opens_the_sankey_and_the_outcome_line(self):
        """ASAG-304 Done when 1: the page Board opens is the outcome view, built at the click from the folder's
        record and the session's receipts: the Sankey and the outcome line, never a table alone."""
        from as_agreed import outcome
        with Project() as p:
            TheRunFolderIsTheHooksOwn.held_call(self, p)
            folder = p.folder("fixture-held")
            _, html = self.board(os.path.join(folder, "ledger.jsonl"))
            with open(os.path.join(p.dir, ".as-agreed", "record.json"), encoding="utf-8") as f:
                rec = json.load(f)
            receipts = band.read_rows(os.path.join(folder, "receipts.jsonl"))
        line = outcome.status_line(outcome.classify(rec, receipts))[1]
        self.assertTrue(line.startswith("Held before the step"), line)
        self.assertIn("<svg", html)
        self.assertIn("terms held: the step was stopped", html)  # the outcome line of the designer's page (walk 9)
        self.assertIn("Did what you agreed arrive?", html)
        self.assertEqual(html.count('class="band '), html.count('class="band-text"'))
        self.assertNotIn(band.NO_TASK, html)
        self.assertEqual(loads(html), 0)

    def test_board_in_an_empty_folder_opens_the_demo_under_its_heading(self):
        """ASAG-304 Done when 2: no record, no checked step: a page that says so, gives the next step, and shows the
        built-in demo's Sankey under a heading that names it the demo; nothing above that heading is a number."""
        with tempfile.TemporaryDirectory() as d:
            ledger = os.path.join(d, ".as-agreed", "runs", "s1", "ledger.jsonl")
            _, html = self.board(ledger)
            self.assertFalse(os.path.exists(os.path.join(d, ".as-agreed")))  # the click writes nothing in the project
        mine, demo_heading, demo = html.partition(band.DEMO_HEADING)
        self.assertTrue(demo_heading, "no demo heading")
        self.assertIn(band.NO_TASK, mine)
        self.assertIn(band.NEXT_STEP, mine)
        body = mine.split("<body>", 1)[1]
        self.assertIsNone(re.search(r"\d", re.sub(r"<[^>]*>", "", body)), "a number above the demo's heading")
        self.assertNotIn("<svg", mine)
        self.assertIn("<svg", demo)
        self.assertIn("What arrived as agreed", demo)
        self.assertEqual(loads(html), 0)

    def test_the_empty_board_leads_with_the_agreed_line(self):
        """ASAG-360 Done when 3: a folder with no record leads with the nothing-agreed line that says what makes the
        page count — the first heading of the page, before anything else."""
        h1 = re.search(r"<h1>(.*?)</h1>", band.no_task_page(), re.S).group(1)
        self.assertIn("Nothing agreed in this folder yet", h1)
        self.assertIn("agree terms", h1)
        self.assertIn("this page counts your task", h1)

    def test_the_demo_is_collapsed_and_marked_as_an_example(self):
        """ASAG-360: the demo must not win the page: it sits collapsed inside a details block whose summary names it
        an example, and nothing of it draws until the reader opens it."""
        html = band.no_task_page()
        m = re.search(r"<details>(.*?)</details>", html, re.S)
        self.assertTrue(m, "the demo is not inside a collapsed details block")
        self.assertNotIn("<details open", html[:m.start()])
        block = m.group(1)
        self.assertIn(band.DEMO_HEADING, block)
        self.assertIn("<svg", block)
        summary = re.search(r"<summary[^>]*>(.*?)</summary>", html, re.S).group(1)
        self.assertIn("example", summary.lower())
        self.assertNotIn("<svg", html[:m.start()])  # nothing of the demo above the block

    def test_board_with_a_record_and_no_checked_step_opens_the_no_step_page(self):
        """band-words.md row 1: a record with no checked step says so in the record's words, not the folder's."""
        with Project() as p:
            _, html = self.board(os.path.join(p.folder("fresh"), "ledger.jsonl"))
        self.assertIn(band.NO_STEP, html)
        self.assertNotIn(band.NO_TASK, html)
        self.assertIn(band.DEMO_HEADING, html)

    def test_every_band_of_the_drawing_has_its_pointing_text(self):
        """ASAG-298's design: pointing at a band shows what was agreed, what arrived and what As-Agreed did; the count
        of bands equals the count of texts, on the held fixture and on the demo."""
        from as_agreed import outcome
        with Project() as p:
            TheRunFolderIsTheHooksOwn.held_call(self, p)
            _, held = self.board(os.path.join(p.folder("fixture-held"), "ledger.jsonl"))
        _, demo = self.board(os.path.join(tempfile.gettempdir(), "no-such-folder-asag-304", "runs", "s", "ledger.jsonl"))
        for name, html in (("demo", demo),):  # the held page: test_each_band_has_one_pointing_text_...
            svg = html[html.index("<svg"):html.index("</svg>")]
            bands = re.findall(r"<path [^>]*>(.*?)</path>", svg, re.S)
            self.assertGreater(len(bands), 1, name)
            self.assertEqual(len(re.findall(r"<path ", svg)), len(bands), name)
            self.assertTrue(all(b.startswith("<title>") and b.endswith("</title>") for b in bands), name)
        self.assertIn("Point at a band", held)

    def test_the_command_s_board_file_is_the_button_s_page(self):
        """band-words.md row 7: `as-agreed band <run>/ledger.jsonl --board <file>` writes the page the button opens."""
        with Project() as p:
            TheRunFolderIsTheHooksOwn.held_call(self, p)
            page = os.path.join(p.dir, "page.html")
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(cli(["band", os.path.join(p.folder("fixture-held"), "ledger.jsonl"), "--board",
                                      page]), 0)
            with open(page, encoding="utf-8") as f:
                self.assertIn("<svg", f.read())

    def test_the_table_page_asks_in_the_person_s_words(self):
        """band-words.md row 8: no run id in the title."""
        html = band.board_html(rows("held"), title="fixture-held")
        self.assertIn("<h1>Did what you agreed arrive?</h1>", html)
        self.assertNotIn("fixture-held:", html)

    def test_the_button_s_page_is_built_from_the_ledger_alone(self):
        """M3: the page is fed by the ledger; the run folder's receipts, record and pages are not read at the click."""
        with Project() as p:
            TheRunFolderIsTheHooksOwn.held_call(self, p)
            folder = p.folder("fixture-held")
            for name in ("receipts.jsonl", "statement.html", "board.html"):
                with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
                    f.write("planted\n")
            os.remove(os.path.join(p.dir, ".as-agreed", "record.json"))
            _, html = self.board(os.path.join(folder, "ledger.jsonl"))
        self.assertNotIn("planted", html)
        self.assertIn("1 of 2 terms held: the step was stopped", html)  # walk 9

    @unittest.skipUnless(POSIX, "links as a POSIX disk has them")
    def test_the_button_s_page_is_not_built_from_a_linked_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            link = os.path.join(d, "ledger.jsonl")
            os.symlink(str(FIX / "held.ledger.jsonl"), link)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(cli(["band", link, "--board-temp"]), 2)
            self.assertEqual(out.getvalue(), "")
            self.assertIn("not a regular file", err.getvalue())


if __name__ == "__main__":
    unittest.main()
