"""ASAG-427, red first: the engine measures what was owed (fixes 1-5), the board renders one source per row (fixes 6-7).

Each test names the criterion it proves; the expected boards live in tests/fixtures/board-fix/expected-boards.md,
committed before any code change.
"""
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import band, version  # noqa: E402
from as_agreed.evidence import run_check  # noqa: E402
from as_agreed.hold import tally  # noqa: E402

FIXTURES = ROOT / "tests" / "fixtures" / "board-fix"
RUN_A = "7fc339be-a3f1-4374-bab9-0f893fb6ea89"
RUN_B = "b65934a9-916e-4b3f-9b98-241236c21a7c"


def rows_of(run: str):
    return band.read_rows(str(FIXTURES / run / "ledger.jsonl"))


def checks_of(rows):
    """(commitment_id, criterion mapping) for every criterion that carries a record check."""
    out = []
    for c in rows:
        if not (isinstance(c, dict) and c.get("kind") == "commitment"):
            continue
        for a in c.get("acceptance_criteria") or []:
            if isinstance(a, dict) and isinstance(a.get("check"), dict) and a.get("criterion_id"):
                out.append((str(c.get("commitment_id")), a))
    return out


def make_disk(tmp: str, run: str) -> str:
    """A disk snapshot with the exact names the run's checks read: the letter-case criterion gets only its
    uppercase spelling (the run's folder held CONSISTENCY.md, not consistency.md) — the disk ignores letter
    case; the listing must not. A pattern check's file holds the check's pattern, so the snapshot proves only
    existence, case and the pattern, never prose (the fixtures are runner-scrubbed, security r1 / 0.4.1)."""
    root = os.path.join(tmp, run[:8], "disk")
    rows = rows_of(run)
    for cid, a in checks_of(rows):
        path = str(a["check"].get("path") or "")
        if not path or os.path.isabs(path):
            continue
        if os.path.basename(os.path.normpath(path)) == "consistency.md":
            path = "CONSISTENCY.md"
        full = os.path.join(root, path)
        os.makedirs(os.path.dirname(full) or root, exist_ok=True)
        with open(full, "w") as f:
            if a["check"].get("kind") == "pattern_in_file":
                f.write(str(a["check"].get("pattern") or "") + "\n")
    return root


def missing_key_row(**kw):
    r = {"kind": "verdict", "format": "as-agreed/1", "pipeline": "default", "run_id": "r", "link": "Write#1@1",
         "state": "as_delivered", "unit": "deliverables-exist", "unit_kind": "commitment", "unit_class": "MUST",
         "must": True, "field": "acceptance_criteria.research-statement.md", "tier": 1, "reason": "owed by this "
         "takes_effect step, and its key exists_x is not in the output", "as_agreed": "aa", "version": "1",
         "ts": "2026-12-08T17:11:34Z", "drift_class": "DROPPED", "missing_key": "exists_x"}
    r.update(kw)
    return r


class TestExactCase(unittest.TestCase):
    """Fix 1: path_exists measures the disk and matches exact letter case (acceptance 1)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        with open(os.path.join(self.tmp, "CONSISTENCY.md"), "w") as f:
            f.write("")

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_the_exact_name_exists(self):
        m = run_check({"kind": "path_exists", "path": "CONSISTENCY.md"}, root=self.tmp)
        self.assertTrue(m.ran and m.value is True)

    def test_another_letter_case_is_not_there(self):
        m = run_check({"kind": "path_exists", "path": "consistency.md"}, root=self.tmp)
        self.assertTrue(m.ran, m.reason)
        self.assertFalse(m.value, "the disk ignores letter case; the check must not")

    def test_the_reason_names_the_case(self):
        m = run_check({"kind": "path_exists", "path": "consistency.md"}, root=self.tmp)
        self.assertIn("case", m.reason)

    def test_an_unlistable_folder_is_not_measured(self):
        """Security r1 finding 2: a folder code cannot list grades unchecked, never exists."""
        sub = os.path.join(self.tmp, "sub")
        os.makedirs(sub)
        with open(os.path.join(sub, "report.md"), "w") as f:
            f.write("")
        os.chmod(sub, 0)
        try:
            m = run_check({"kind": "path_exists", "path": "sub/report.md"}, root=self.tmp)
            self.assertFalse(m.ran)
            self.assertIsNone(m.value)
        finally:
            os.chmod(sub, 0o755)

    def test_a_wrong_case_symlink_does_not_pass(self):
        """Security r1 finding 2: a symlink whose own name differs in letter case does not exist. The check
        compares every component against its folder's listing before any symlink resolves, so the wrong-case
        name cannot pass; on a disk that cannot hold both spellings the construction is impossible and skips."""
        with open(os.path.join(self.tmp, "NOTE.md"), "w") as f:
            f.write("")
        try:
            os.symlink(os.path.join(self.tmp, "NOTE.md"), os.path.join(self.tmp, "note.md"))
        except FileExistsError:
            self.skipTest("this filesystem cannot hold both letter cases of one name")
        m = run_check({"kind": "path_exists", "path": "note.md"}, root=self.tmp)
        self.assertTrue(m.ran)
        self.assertFalse(m.value)

    def test_a_middle_component_case_is_checked(self):
        """Security r1 finding 2: every name below the root is checked, not only the last."""
        sub = os.path.join(self.tmp, "out")
        os.makedirs(sub)
        with open(os.path.join(sub, "report.md"), "w") as f:
            f.write("")
        m = run_check({"kind": "path_exists", "path": "Out/report.md"}, root=self.tmp)
        self.assertTrue(m.ran)
        self.assertFalse(m.value)

    def test_a_broken_symlink_is_not_there(self):
        """Security r2 finding 3: a symlink whose name is in the listing but whose target is gone
        does not measure as the file existing."""
        os.symlink(os.path.join(self.tmp, "missing-target"), os.path.join(self.tmp, "report.md"))
        m = run_check({"kind": "path_exists", "path": "report.md"}, root=self.tmp)
        self.assertTrue(m.ran)
        self.assertFalse(m.value)


class TestMissingNotProven(unittest.TestCase):
    """Fix 2: a missing value is NOT PROVEN — never dropped, never kept (acceptance 2)."""

    def test_a_missing_key_counts_unchecked_never_lost(self):
        rows = [missing_key_row()]
        t = tally(rows)
        self.assertEqual(t.through, [])
        self.assertEqual(len(t.open_), 1)
        self.assertNotIn("changed and not held", " ".join(band.labels(rows)))

    def test_a_missing_key_is_never_kept(self):
        rows = [missing_key_row()]
        t = tally(rows)
        self.assertEqual(t.kept, [])

    def test_a_measured_loss_still_stands(self):
        rows = [missing_key_row(drift_class="DROPPED", missing_key=None, undecided=None,
                                reason="measured by code: consistency.md is not there")]
        t = tally(rows)
        self.assertEqual(len(t.through), 1)

    def test_a_missing_key_at_a_stopped_step_counts_held(self):
        """Security r1 note: the band says held when the deny happened — the missing key still stopped the
        step, so the count cannot read as a mere wait."""
        rows = [missing_key_row(),
                {"kind": "hold", "format": "as-agreed/1", "run_id": "r", "link": "Write#1@1", "passed": False,
                 "policy": {"on_loss": "hold"}, "ts": "t"}]
        t = tally(rows)
        self.assertEqual(len(t.held), 1)
        self.assertEqual(t.open_, [])

    def test_a_value_delivered_then_left_out_stays_a_loss(self):
        """Security r1 note: tally and the hook agree — a value an earlier call delivered and a later call
        left out is owed and gone: a loss, not not-proven."""
        gone = missing_key_row(link="Write#2@1", missing_key="exists_x")
        had = missing_key_row(link="Write#1@1", drift_class="PRESERVED", missing_key=None,
                              evidence_grade="tool result", arrived=True, reason="measured by code")
        t = tally([had, gone])
        self.assertEqual(len(t.through) + len(t.held), 1)
        self.assertEqual(t.open_, [])


class TestEvidenceGrade(unittest.TestCase):
    """Fix 3: every verdict carries an evidence grade; an ungraded self-report never yields kept (acceptance 3)."""

    def test_a_preserved_self_report_is_not_kept(self):
        rows = [missing_key_row(drift_class="PRESERVED", missing_key=None, reason="exists_x = True")]
        t = tally(rows)
        self.assertEqual(t.kept, [])
        self.assertEqual(len(t.open_), 1)
        r = t.last[("deliverables-exist", "acceptance_criteria.research-statement.md")]
        self.assertEqual(r.get("undecided"), "NOT_PROVEN")

    def test_a_measured_value_is_kept(self):
        rows = [missing_key_row(drift_class="PRESERVED", missing_key=None, evidence_grade="tool result",
                                reason="measured by code")]
        t = tally(rows)
        self.assertEqual(len(t.kept), 1)
        self.assertEqual(t.open_, [])

    def test_own_words_kept_only_at_the_agreed_grade(self):
        rows = [missing_key_row(drift_class="PRESERVED", missing_key=None,
                                evidence_grade="the agent's own words", agreed_grade="the agent's own words",
                                reason="declared")]
        t = tally(rows)
        self.assertEqual(len(t.kept), 1)
        rows = [missing_key_row(drift_class="PRESERVED", missing_key=None,
                                evidence_grade="the agent's own words", agreed_grade="tool result", reason="declared")]
        self.assertEqual(tally(rows).kept, [])

    def test_the_hook_stamps_the_grade(self):
        from as_agreed.hook import _marked
        from as_agreed.check import Verdict
        v = Verdict(run_id="r", link="Write#1@1", state="as_delivered", unit="c1", unit_kind="commitment",
                    unit_class="MUST", must=True, field="acceptance_criteria.x", tier=1, reason="declared",
                    as_agreed="aa", version="1", ts="t", drift_class="PRESERVED")
        out = _marked([v], {("c1", "acceptance_criteria.x"): ("kept", "measured by code", False)})
        self.assertEqual(out[0].evidence_grade, "tool result")


class TestClaimGateFlag(unittest.TestCase):
    """Fix 4: the claim gate's fire rate; above about 90% or below about 1% it is uninformative and its counts
    hide (acceptance 6)."""

    def test_run_a_gate_is_uninformative_and_hides_counts(self):
        rows = rows_of(RUN_A)
        g = band.claim_gate(rows)
        self.assertFalse(g["informative"])
        self.assertNotIn("174", g["line"])
        self.assertNotIn("176", g["line"])
        self.assertIn("uninformative", g["line"])

    def test_a_mid_rate_keeps_its_counts(self):
        def claim(status):
            return {"kind": "verdict", "unit_kind": "claim", "unit": "c", "field": "status", "must": False,
                    "link": "L#1@1", "state": "as_delivered", "status": status, "tier": "ledger", "reason": "",
                    "as_agreed": "aa", "version": "1", "ts": "t", "run_id": "r", "unit_class": "flat",
                    "format": "as-agreed/1", "pipeline": "default"}
        rows = [claim("PRESERVED" if i < 50 else "DROPPED") for i in range(100)]
        g = band.claim_gate(rows)
        self.assertTrue(g["informative"])
        self.assertIn("50", g["line"])

    def test_a_rate_under_one_percent_is_uninformative(self):
        def claim(status):
            return {"kind": "verdict", "unit_kind": "claim", "unit": "c", "field": "status", "must": False,
                    "link": "L#1@1", "state": "as_delivered", "status": status, "tier": "ledger", "reason": "",
                    "as_agreed": "aa", "version": "1", "ts": "t", "run_id": "r", "unit_class": "flat",
                    "format": "as-agreed/1", "pipeline": "default"}
        rows = [claim("PRESERVED")] + [claim("DROPPED") for _ in range(200)]
        self.assertFalse(band.claim_gate(rows)["informative"])

    def test_the_board_shows_the_flag(self):
        html = band.board_html(rows_of(RUN_A))
        self.assertIn("uninformative", html)


class TestReleaseVersion(unittest.TestCase):
    """Fix 5: every ledger row carries the as-agreed release version (acceptance 9)."""

    def test_written_rows_carry_the_version(self):
        tmp = tempfile.mkdtemp()
        try:
            os.makedirs(os.path.join(tmp, ".as-agreed"))
            for name in ("record.json", "binding.json"):
                with open(os.path.join(tmp, ".as-agreed", name), "w") as f:
                    f.write("{}")
            folder = band.write_run(tmp, "sess", [{"kind": "link"}])
            with open(os.path.join(folder, "ledger.jsonl")) as f:
                rows = [json.loads(x) for x in f if x.strip()]
            self.assertTrue(rows)
            for r in rows:
                self.assertEqual(r.get("as_agreed_version"), version.installed())
        finally:
            shutil.rmtree(tmp)


class TestOneSourcePerRow(unittest.TestCase):
    """Fix 6: verdict and what-arrived from one call, labelled with the call number; every value renders
    (acceptance 10, 11)."""

    def test_run_a_rows_render_arrived_with_the_call(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_A)
            rows = band.replay(rows_of(RUN_A), root=root)
            html = band.board_html(rows)
            self.assertNotIn("not recorded", html)
            m = re.search(r"<td class=\"m\">([^<]*true[^<]*)</td>", html, re.I)
            self.assertIsNotNone(m, "the True the ledger holds must render")
            self.assertIn("call", m.group(1))
        finally:
            shutil.rmtree(tmp)

    def test_run_b_shows_no_not_recorded(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_B)
            html = band.board_html(band.replay(rows_of(RUN_B), root=root))
            self.assertNotIn("not recorded", html)
        finally:
            shutil.rmtree(tmp)


class TestExpectedBoards(unittest.TestCase):
    """The replayed boards match the expected boards (acceptance 4, 5), committed before any code change.
    0.4.1: the expected boards are kept by hash, with no prose in the shipped folder (Mika, 2026-12-10)."""

    def expected_hashes(self):
        out = {}
        with open(FIXTURES / "expected-boards.sha256", encoding="utf-8") as f:
            for line in f:
                tag, digest = line.split()
                out[tag] = digest
        return out

    def test_the_expected_boards_are_kept_by_hash(self):
        import hashlib
        want = self.expected_hashes()
        tmp = tempfile.mkdtemp()
        try:
            for tag, run in (("run-a", RUN_A), ("run-b", RUN_B)):
                rows = band.replay(rows_of(run), root=make_disk(tmp, run))
                labels = json.dumps(band.labels(rows), ensure_ascii=False)
                self.assertEqual(hashlib.sha256(labels.encode("utf-8")).hexdigest(), want[tag], tag)
        finally:
            shutil.rmtree(tmp)

    def test_run_a_matches_its_expected_board(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_A)
            rows = band.replay(rows_of(RUN_A), root=root)
            labels = " | ".join(band.labels(rows))
            self.assertIn("Kept as agreed 18 of 26", labels)
            self.assertIn("changed and not held 1", labels)
            dropped = [r for r in rows if r.get("kind") == "verdict" and r.get("drift_class") == "DROPPED"
                       and r.get("missing_key")]
            self.assertEqual(dropped, [], "a missing value is never dropped (acceptance 2)")
            ctx = [r for r in rows if r.get("unit") == "context-handoff" and r.get("drift_class") == "PRESERVED"]
            for r in ctx:
                self.assertNotIn(r.get("evidence_grade"), ("tool result",),
                                 "the context peak was the agent's estimate, never measured")
        finally:
            shutil.rmtree(tmp)

    def test_run_b_matches_its_expected_board(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_B)
            rows = band.replay(rows_of(RUN_B), root=root)
            labels = " | ".join(band.labels(rows))
            self.assertIn("Kept as agreed 18 of 26", labels)
            self.assertIn("changed and not held", labels)
            kept = [r for r in rows if r.get("kind") == "verdict" and r.get("drift_class") == "PRESERVED"
                    and r.get("evidence_grade") == "tool result"]
            self.assertGreaterEqual(len(kept), 18)
        finally:
            shutil.rmtree(tmp)

    def test_every_replayed_row_is_graded_and_stamped(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_A)
            rows = band.replay(rows_of(RUN_A), root=root)
            for r in rows:
                self.assertTrue(r.get("as_agreed_version"))
                self.assertIn(r.get("evidence_grade"), ("tool result", "the agent's own words", None))
        finally:
            shutil.rmtree(tmp)


class TestLabelsMatchSummary(unittest.TestCase):
    """Fix 7: every drawing label comes from the same counts as the summary line (acceptance 12)."""

    def test_no_step_label_reads_as_a_summary_count(self):
        tmp = tempfile.mkdtemp()
        try:
            root = make_disk(tmp, RUN_A)
            html = band.board_html(band.replay(rows_of(RUN_A), root=root))
            self.assertNotIn("arrived as agreed 26", html)
            for lab in re.findall(r">arrived as agreed[^<]*", html):
                self.assertIn("at this step", lab, lab)
            self.assertIn("Kept as agreed 18 of 26", html)
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main()
