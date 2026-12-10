"""ASAG-373: the close regenerates its proof. His run of 2026-12-05 closed with a close line saying all nine
as-agreed terms kept while the statement said kept 1 lost 3 not proven 5 and the band and Board end markers still
read held 2 — the proof pages never regenerated after the approved amendment resumed the run. The law (CORNERSTONE:
calm counts only with the misses counted): a run's last page and its last line must tell one tally — the one the
record holds. Code renders and counts; it never decides a hold here, and no record or binding format changes.
Every order below is invented."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import band, capture, outcome, version  # noqa: E402
from as_agreed.hook import main as hook_main  # noqa: E402
from test_approved import term  # noqa: E402

EXAMPLE = ROOT / "src" / "as_agreed" / "examples" / "outcome"
AS_OF_1 = "2026-12-05 03:09 UTC"
AS_OF_2 = "2026-12-05 04:15 UTC"


def event(name):
    return json.loads((EXAMPLE / "events" / f"{name}.json").read_text())


class CloseBase(unittest.TestCase):
    """A live-like project: the example order, confirmed, driven through the hook as Claude Code runs it."""

    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.folder = self.dir / ".as-agreed"
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        self.home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.home), True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(self.dir)})
        env.start()
        self.addCleanup(env.stop)

    def call(self, ev):
        ev = event(ev) if isinstance(ev, str) else ev
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def confirm(self):
        capture.write_confirm(str(self.folder), "the person")

    def run_dir(self):
        return self.folder / "runs" / "example"

    def page(self, name):
        return (self.run_dir() / name).read_text(encoding="utf-8")

    def band(self):
        return json.loads((self.run_dir() / "band.json").read_text(encoding="utf-8"))

    def receipts(self):
        return [json.loads(x) for x in (self.run_dir() / "receipts.jsonl").read_text(encoding="utf-8").splitlines()
                if x.strip()]

    def assertTally(self, line, kept, total):
        """The close line's tally: "Kept as agreed k of n", or its zero form (ASAG-423 review round 2)."""
        want = f"Kept as agreed {kept} of {total}" if kept else \
            f"Of {total} term{'s' if total != 1 else ''}, none finished kept"
        self.assertIn(want, line, line)

    @staticmethod
    def counts(html):
        """The tally the Statement page itself carries (the data- attributes of its counts line)."""
        m = re.search(r'data-kept="(\d+)" data-held="(\d+)" data-changed="(\d+)" data-lost="(\d+)" '
                      r'data-not-proven="(\d+)"', html)
        assert m, "the Statement carries no counts line"
        kept, held, changed, lost, not_proven = (int(x) for x in m.groups())
        return {"kept": kept, "held": held, "changed": changed, "lost": lost, "not proven": not_proven,
                "total": kept + held + changed + lost + not_proven}


class OneTally(CloseBase):
    """Counterexample 1: the close regenerates the Statement and its tally equals the close line's tally."""

    def test_the_statement_tally_equals_the_close_line_tally(self):
        self.confirm()
        for name in ("draft-faithful", "pay-widened", "pay-faithful"):
            self.call(name)
        answer = self.call("stop")
        line = (answer or {}).get("systemMessage", "")
        c = self.counts(self.page("statement.html"))
        self.assertTally(line, c["kept"], c["total"])
        self.assertIn("Done.", line, line)
        self.assertIn("Statement of this task", line, line)  # the page path still travels with the line

    def test_the_close_line_and_the_band_tell_one_tally(self):
        self.confirm()
        for name in ("draft-faithful", "pay-widened", "pay-faithful"):
            self.call(name)
        answer = self.call("stop")
        line = (answer or {}).get("systemMessage", "")
        c = self.counts(self.page("statement.html"))
        self.assertTally(line, c["kept"], c["total"])
        self.assertEqual(self.band()["kept"], c["kept"])  # band.json was rebuilt at the same close

    def test_the_close_keeps_the_version_surfaces_in_band_json(self):
        """ASAG-423 walk fix 2: the two-copies line never drops off the band because the turn ended."""
        self.confirm()
        for name in ("draft-faithful", "pay-faithful"):
            self.call(name)
        self.call("stop")
        shown = self.band()
        self.assertEqual(shown.get("version"), version.installed())
        self.assertIn("align", shown)  # the key the band draws, present even when the copies agree
        self.assertTrue(set(shown) >= {"version", "update", "align"})


def window_record():
    """An invented order like his: one window term, resolved by the person's approved amendment, arrived as agreed
    at a later hand-off — while the ledger's last verdict rows still hold the pre-amendment widened try."""
    return {"order": "Sweep the job boards into a positions file for the October report.", "commitments": [
        term("window", "every posted date from 2026-11-01 to 2026-12-04",
             {"limit.window": "posted dates 2026-11-01 to 2026-12-04"})]}


def window_binding():
    return {"steps": [{"tool": "Write", "path": "*/positions.json", "json": "content",
                       "binding": {"serves": ["window"], "kind": "takes_effect", "author": "agent"}}]}


def window_hold_rows():
    """The ledger of the pre-amendment run: the term arrived widened, the hold stopped it, the person approved the
    amendment — rows of the shapes the plugin itself writes."""
    return [
        {"kind": "commitment", "commitment_id": "window", "act": "every posted date inside the window",
         "modality": "MUST", "limit": {"window": {"from": "2026-11-01", "until": "2026-12-04"}},
         "carried_by": [{"field": "limit.window", "key": "posted"}]},
        {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "window", "field": "limit.window",
         "link": "Write#1@1", "drift_class": "WIDENED", "reason": "2026-12-20 where every posted date is at most "
                                                                 "2026-12-04", "arrived": "2026-12-20"},
        {"kind": "hold", "link": "Write#1@1", "passed": False, "code": 1,
         "policy": {"role": "commit", "on_loss": "hold", "fail_on": ["danger", "dropped_must"]}},
        {"kind": "amend", "ts": "2026-12-05T03:00:00Z", "what": ["the window moves off the brief"]},
    ]


def window_receipt_rows():
    """The receipts of the resumed run: the step ran again inside the amended window and kept the term."""
    return [{"step": "positions", "decision": "pass", "ts": "2026-12-05T03:05:00Z",
             "receipt": {"receipt_id": "r1", "lines": [
                 {"commitment_id": "window", "field": "limit.window", "owed": "posted dates 2026-11-01 to 2026-12-04",
                  "value": "posted dates 2026-11-01 to 2026-12-04", "status": "kept",
                  "reason": "code compares the value the step delivers with the agreed one"}]}}]


class AmendmentRecompute(unittest.TestCase):
    """Counterexample 2: a term resolved by an approved amendment — the band and the Board's end marker recompute at
    the close; no stale "Held" at End after the term arrived as agreed at a later hand-off. (On the base, the band's
    labels already recompute at the Stop; the Board page is the artifact left stale.)"""

    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.folder = self.dir / ".as-agreed"
        self.folder.mkdir()
        (self.folder / "record.json").write_text(json.dumps(window_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(window_binding()), encoding="utf-8")
        self.home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.home), True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(self.dir)})
        env.start()
        self.addCleanup(env.stop)
        capture.write_confirm(str(self.folder), "the person")
        band.write_run(str(self.dir), "s1", window_hold_rows())  # the pre-amendment render
        with mock.patch.object(outcome, "_now", return_value=AS_OF_1):
            self.stale_board = self.board()
        runs = self.folder / "runs" / "s1"
        (runs / "receipts.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in window_receipt_rows()), encoding="utf-8")

    def board(self):
        return (self.folder / "runs" / "s1" / "board.html").read_text(encoding="utf-8")

    def band(self):
        return json.loads((self.folder / "runs" / "s1" / "band.json").read_text(encoding="utf-8"))

    def stop(self):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.dir)}), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s1"})), 0)
        return json.loads(out.getvalue()) if out.getvalue().strip() else None

    def test_the_board_end_marker_recomputes_at_the_close(self):
        self.assertIn("Held (widened)", self.stale_board)  # the mid-run render still holds the pre-amendment try
        self.stop()
        board = self.board()
        self.assertNotIn("Held (widened)", board)  # no stale "Held" at End after the term arrived as agreed
        self.assertIn("Kept: what arrived is inside what was agreed.", board)  # the end reads the receipts' verdict

    def test_the_band_recomputes_with_it(self):
        self.stop()
        self.assertEqual(self.band()["kept"], 1, self.band()["labels"])
        self.assertTrue(self.band()["labels"][0].startswith("Kept as agreed 1 of 1"), self.band()["labels"])


class CloseTracesReceipts(CloseBase):
    """Counterexample 3: a close line never prints a tally the record's receipts do not hold."""

    def test_the_tally_traces_to_the_run_folders_receipts(self):
        self.confirm()
        for name in ("draft-faithful", "pay-faithful"):
            self.call(name)
        answer = self.call("stop")
        line = (answer or {}).get("systemMessage", "")
        rows = self.receipts()
        self.assertTrue(rows, "no receipts in the run folder")
        terms = outcome.classify(json.loads((self.folder / "record.json").read_text(encoding="utf-8")), rows,
                                 root=str(self.dir), binding=json.loads(
                                     (self.folder / "binding.json").read_text(encoding="utf-8")))
        c = self.counts(self.page("statement.html"))
        kept = sum(1 for t in terms if t["status"] == outcome.KEPT)
        self.assertEqual((kept, len(terms)), (c["kept"], c["total"]))
        self.assertTally(line, kept, len(terms))

    def test_no_receipts_no_tally(self):
        self.confirm()
        self.call("draft-faithful")
        self.call("stop")  # a first close that writes the pages
        (self.run_dir() / "receipts.jsonl").unlink()
        answer = self.call("stop")
        self.assertNotIn("Kept as agreed", (answer or {}).get("systemMessage", ""),
                         (answer or {}).get("systemMessage"))

    def test_no_count_can_be_passed_in_from_outside(self):
        import inspect
        params = set(inspect.signature(outcome.close_line).parameters)
        self.assertEqual(params, {"terms"})  # the tally is computed from the receipts' rows, never taken as given


class ReopenedAsOf(CloseBase):
    """Counterexample 4: an old closed order re-opened — its pages render regenerated-as-of content, marked with
    the as-of time."""

    def test_the_pages_carry_the_as_of_time(self):
        self.confirm()
        self.call("draft-faithful")
        with mock.patch.object(outcome, "_now", return_value=AS_OF_1):
            self.call("stop")
        self.assertIn(f"read as of {AS_OF_1}", self.page("statement.html"))
        self.assertIn(f"as of {AS_OF_1}", self.page("board.html"))

    def test_a_reopened_close_re_renders_marked_with_the_new_time(self):
        self.confirm()
        self.call("draft-faithful")
        with mock.patch.object(outcome, "_now", return_value=AS_OF_1):
            self.call("stop")
        with mock.patch.object(outcome, "_now", return_value=AS_OF_2):
            self.call("stop")
        statement = self.page("statement.html")
        self.assertIn(f"read as of {AS_OF_2}", statement)
        self.assertNotIn(f"read as of {AS_OF_1}", statement)
        self.assertIn(f"as of {AS_OF_2}", self.page("board.html"))


if __name__ == "__main__":
    unittest.main()
