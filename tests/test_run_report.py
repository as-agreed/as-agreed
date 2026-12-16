"""ASAG-374: every closed order ends with a run report — one screen, five blocks, machine-written from checked
data (his words of 2026-12-05/06, ASAG-366: the statement is spectacular, but he wants "a short actionable report";
the Experience designer's copy spec is the design). The report is the third artifact: the Board for while the work
runs, the Statement for the full proof, the run report for what he keeps and acts from. Two laws (the designer's):
written by the machine at close, from the checked data — never from the agent's prose, so a success line can never
run ahead of the proof; and it lives next to the order, with a permanent name and an "as of" time — no temp folders.
Code renders and counts; it never decides a hold here, and no record or binding format changes.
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

from as_agreed import band, capture, outcome, runreport  # noqa: E402
from as_agreed.hook import main as hook_main  # noqa: E402

AS_OF_1 = "2026-12-06 01:00 UTC"
AS_OF_2 = "2026-12-06 02:30 UTC"


def check(kind, path, **kw):
    d = {"kind": kind, "path": path}
    d.update(kw)
    return d


def file_term(cid, act, path, kind="row_count", minimum=None, **kw):
    """A term measured at the end by code counting a deliverable file (the record's own check)."""
    c = {"commitment_id": cid, "act": act, "obligor": "agent", "obligee": "lab", "modality": "MUST",
         "due": "end",
         "acceptance_criteria": [{"criterion_id": cid, "text": f"agreed grade: tool result. code checks {path}",
                                  "verification": "machine_checkable", "field": "rows",
                                  "check": check(kind, path, **kw)}]}
    if minimum is not None:
        c["limit"] = {"rows": {"min": minimum}}
    return c


def kept_record():
    """An invented order like his (the market sweep of 2026-12-05): nine promises, each provable from a counted
    file or a kept hand-off."""
    return {"order": "Sweep the job boards into a ranked company and positions list for my December outreach. "
                     "(invented example)",
            "purpose": "a pitch list he can work from",
            "commitments": [
                file_term("companies-100", "at least 100 companies, each with a dated source",
                          "sweep/companies.jsonl", minimum=100),
                file_term("companies-dated", "every company row carries its read date",
                          "sweep/companies.jsonl", kind="count_matches", pattern='"read_date"', minimum=122),
                file_term("boards-named", "the boards list names Indeed, SimplyHired, Y Combinator",
                          "sweep/boards.json", kind="pattern_in_file", pattern="Indeed"),
                file_term("positions-window", "every position dated inside Nov 1 - Dec 4",
                          "sweep/positions.jsonl", minimum=400),
                file_term("apply-links", "apply-track roles each with an apply link",
                          "sweep/positions.csv", minimum=300),
                file_term("readme-front-door", "the README exists as the front door",
                          "sweep/README.md", kind="path_exists"),
                receipt_term("boards-mapped", "the sweep covers the agreed boards", "boards", {"min": 3}),
                receipt_term("roles-tagged", "each role tagged by track and relevance", "tagged", {"min": 1}),
                receipt_term("nothing-sent", "nothing was sent anywhere; drafts only", "sent", {"max": 0}),
            ]}


def receipt_term(cid, act, bound_field, bound):
    """A term a bound step owes and its hand-off receipt keeps (the window shape of ASAG-373's fixtures)."""
    return {"commitment_id": cid, "act": act, "obligor": "agent", "obligee": "lab", "modality": "MUST",
            "due": "assemble", "said": {f"limit.{bound_field}": act}, "limit": {bound_field: bound},
            "carried_by": [{"field": f"limit.{bound_field}", "key": bound_field}]}


def receipt_rows():
    """The receipts of the run: one hand-off that kept the three receipt terms."""
    return [{"step": "assemble", "decision": "pass", "ts": "2026-12-05T21:00:00Z",
             "receipt": {"receipt_id": "r1", "lines": [
                 {"commitment_id": "boards-mapped", "field": "limit.boards", "owed": "the agreed boards",
                  "value": "3", "status": "kept",
                  "reason": "code compares the value the step delivers with the agreed one"},
                 {"commitment_id": "roles-tagged", "field": "limit.tagged", "owed": "every role tagged",
                  "value": "1", "status": "kept",
                  "reason": "code compares the value the step delivers with the agreed one"},
                 {"commitment_id": "nothing-sent", "field": "limit.sent", "owed": "nothing sent",
                  "value": "0", "status": "kept",
                  "reason": "code compares the value the step delivers with the agreed one"}]}}]


def binding(serves):
    return {"steps": [{"name": "assemble", "tool": "Write", "path": "*/sweep/*", "json": "content",
                       "binding": {"serves": serves, "kind": "takes_effect", "author": "agent"}}]}


def mixed_record():
    """The same sweep with a lost term and a term only he can judge — the honest-headline case."""
    rec = kept_record()
    by_id = {c["commitment_id"]: c for c in rec["commitments"]}
    by_id["companies-dated"]["limit"] = {"rows": {"min": 500}}  # the file cannot meet it: lost at the end
    rec["commitments"].append(
        {"commitment_id": "pitch-tone", "act": "the pitch reads well", "obligor": "agent", "obligee": "lab",
         "modality": "SHOULD", "due": "end",
         "acceptance_criteria": [{"criterion_id": "tone", "text": "agreed grade: a person's judgment. you judge "
                                                                  "at the end", "grade": "a person's judgment"}]})
    return rec


def write_deliverables(dir):
    """The invented deliverable files the record's checks count."""
    d = dir / "sweep"
    d.mkdir(exist_ok=True)
    (d / "companies.jsonl").write_text(
        "".join(json.dumps({"name": f"Company {i}", "read_date": "2026-12-01"}) + "\n" for i in range(122)),
        encoding="utf-8")
    (d / "boards.json").write_text(json.dumps(["Indeed", "SimplyHired", "Y Combinator"]), encoding="utf-8")
    (d / "positions.jsonl").write_text(
        "".join(json.dumps({"title": f"Role {i}", "posted_date": "2026-11-15"}) + "\n" for i in range(491)),
        encoding="utf-8")
    (d / "positions.csv").write_text(
        "title,apply_link\n" + "".join(f"Role {i},https://example.test/{i}\n" for i in range(344)), encoding="utf-8")
    (d / "README.md").write_text("# Your sweep\n\nStart here: it leads to every file.\n", encoding="utf-8")


def count_file(dir, path):
    """Count a deliverable the way the report's block 2 must: by code, from the file (a csv's header is
    excluded, as evidence._rows_of reads it)."""
    p = dir / path
    text = p.read_text(encoding="utf-8")
    lines = [x for x in text.splitlines() if x.strip()]
    return len(lines) - 1 if path.endswith(".csv") else len(lines)


class ReportBase(unittest.TestCase):
    """A live-like project: the invented sweep order, confirmed, closed through the hook's own close path."""

    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.folder = self.dir / ".as-agreed"
        self.folder.mkdir()
        write_deliverables(self.dir)
        self.home = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.home), True)
        env = mock.patch.dict(os.environ, {"HOME": str(self.home), "CLAUDE_PROJECT_DIR": str(self.dir)})
        env.start()
        self.addCleanup(env.stop)

    def install(self, record):
        (self.folder / "record.json").write_text(json.dumps(record), encoding="utf-8")
        (self.folder / "binding.json").write_text(
            json.dumps(binding(["boards-mapped", "roles-tagged", "nothing-sent"])), encoding="utf-8")
        capture.write_confirm(str(self.folder), "the person")
        runs = self.folder / "runs" / "s1"
        runs.mkdir(parents=True, exist_ok=True)
        (runs / "receipts.jsonl").write_text(
            "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in receipt_rows()), encoding="utf-8")

    def close(self, as_of=None):
        with mock.patch.object(outcome, "_now", return_value=as_of or AS_OF_1):
            return outcome.write_session(str(self.dir), "s1", str(self.folder))

    def page(self, name):
        return (self.folder / "runs" / "s1" / name).read_text(encoding="utf-8")

    def block(self, html, marker):
        """One block's HTML, from its heading text to the section's end (each block is its own section)."""
        m = re.search(re.escape(marker) + r"</h2>(.*?)</section>", html, re.S)
        return m.group(1) if m else ""

    @staticmethod
    def counts(html):
        m = re.search(r'data-kept="(\d+)" data-held="(\d+)" data-changed="(\d+)" data-lost="(\d+)" '
                      r'data-not-proven="(\d+)"', html)
        assert m, "the page carries no counts line"
        kept, held, changed, lost, not_proven = (int(x) for x in m.groups())
        return {"kept": kept, "held": held, "changed": changed, "lost": lost, "not proven": not_proven,
                "total": kept + held + changed + lost + not_proven}


class FiveBlocks(ReportBase):
    """Counterexample 1: a closed 9-of-9 order — every block renders from the record, ledger and deliverables;
    every count traces to a receipt or a counted file; no prose claims beyond them."""

    def test_the_close_writes_the_report_next_to_the_order(self):
        self.install(kept_record())
        page, line, report = self.close()
        self.assertTrue(report, "the close returns the report's path")
        self.assertEqual(Path(report).name, "report.html")  # a permanent name, not a temp folder
        self.assertEqual(Path(report).parent, Path(page).parent)  # it lives next to the order's proof pages
        self.assertTrue(os.path.isfile(report))

    def test_every_count_traces_to_a_counted_file(self):
        self.install(kept_record())
        self.close()
        report = self.page("report.html")
        arrived = self.block(report, "What arrived as agreed")
        self.assertIn("companies", arrived)
        for path, marker in (("sweep/companies.jsonl", "122"), ("sweep/positions.jsonl", "491"),
                             ("sweep/positions.csv", "344")):
            self.assertIn(marker, arrived, f"the count of {path} is not in block 2")
            self.assertEqual(int(marker), count_file(self.dir, path),
                             f"block 2's number for {path} is not what counting the file gives")

    def test_block_2_has_one_line_per_promise_and_the_headline_is_9_of_9(self):
        self.install(kept_record())
        self.close()
        report = self.page("report.html")
        # ASAG-439: the three hand-off promises rest on the agent's own words only, so 6 of 9 arrived as agreed
        self.assertIn("6 of 9", report)
        self.assertNotIn("Everything arrived as agreed", report)
        arrived = self.block(report, "What arrived as agreed")
        self.assertEqual(arrived.count("<li"), 6, "block 2: one line per measured promise")
        self.assertNotIn("agreed grade:", arrived, "block 2 speaks business words, not the record's machinery")
        self.assertIn("at least 100", arrived)  # the bound says what he asked

    def test_the_files_block_names_the_deliverables_the_record_checks(self):
        self.install(kept_record())
        self.close()
        files = self.block(self.page("report.html"), "Your files")
        self.assertIn("sweep/README.md", files)
        self.assertIn("front door", files)
        self.assertIn("sweep/positions.csv", files)
        self.assertIn("spreadsheet", files)

    def test_the_move_block_names_only_what_he_can_do(self):
        self.install(kept_record())
        self.close()
        report = self.page("report.html")
        move = self.block(report, "Your move")
        self.assertIn("sweep/README.md", move.split("<h2")[0] + move)  # links first: the front door is named
        self.assertNotIn("the agent will", move)


class HonestHeadline(ReportBase):
    """Counterexample 2: an order with a lost or not-proven term — the headline never says "everything arrived";
    block 3 lists each with a one-line does-it-matter."""

    def test_the_headline_never_claims_everything_arrived(self):
        self.install(mixed_record())
        self.close()
        report = self.page("report.html")
        self.assertNotIn("Everything arrived as agreed", report)
        c = self.counts(report)
        self.assertLess(c["kept"], c["total"])
        self.assertGreater(c["lost"] + c["not proven"], 0)

    def test_block_3_lists_each_miss_with_whether_it_matters(self):
        self.install(mixed_record())
        self.close()
        missed = self.block(self.page("report.html"), "What didn't")
        self.assertIn("every company row carries its read date", missed)  # the lost term, named in business words
        self.assertIn("the pitch reads well", missed)  # the not-proven term, named
        self.assertIn("matters", missed)  # the one-line does-it-matter

    def test_an_all_kept_order_has_no_misses_block(self):
        rec = kept_record()  # ASAG-439: all kept means every term measured, so only the six file promises
        rec["commitments"] = [c for c in rec["commitments"] if c.get("acceptance_criteria")]
        self.assertEqual(len(rec["commitments"]), 6)
        self.install(rec)
        self.close()
        report = self.page("report.html")
        self.assertNotIn("What didn't", report)  # block 3 renders only when non-zero


class TallyEqualsClose(ReportBase):
    """Counterexample 3: the stale-close case (ASAG-373) — the report's tally equals the regenerated close tally,
    never a stale snapshot's."""

    def test_the_report_is_rebuilt_from_the_same_rows_as_the_statement(self):
        self.install(mixed_record())
        stale = ("<!DOCTYPE html><html><body><h1>stale</h1>"
                 '<p data-kept="9" data-changed="0" data-lost="0" data-not-proven="0">'
                 "Everything arrived as agreed - 9 of 9 promises</p></body></html>")
        runs = self.folder / "runs" / "s1"
        (runs / "report.html").write_text(stale, encoding="utf-8")  # a stale snapshot left by an earlier close
        self.close()
        report, statement = self.page("report.html"), self.page("statement.html")
        self.assertNotIn("data-kept=\"9\" data-changed=\"0\"", report)  # the stale tally is gone
        self.assertEqual(self.counts(report), self.counts(statement))  # one tally with the regenerated Statement

    def test_the_close_line_names_the_report_with_one_tally(self):
        self.install(mixed_record())
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s1"})), 0)
        message = json.loads(out.getvalue()).get("systemMessage", "")
        c = self.counts(self.page("report.html"))
        self.assertIn(f"Kept as agreed {c['kept']} of {c['total']}", message, message)
        self.assertIn("run report", message, message)  # the page he acts from travels with the close line


class YourMove(ReportBase):
    """Counterexample 4: "Your move" names only person-acts (sends stay his), links first, at most ~10 lines;
    a person reading only the report can answer: what happened, is anything waiting on me, what do I do next."""

    def report(self):
        self.install(mixed_record())
        self.close()
        return self.page("report.html")

    def test_links_first(self):
        report = self.report()
        move = self.block(report, "Your move")
        first = move.split("<li")[1] if "<li" in move else move
        self.assertIn("sweep/", first, "the first move line names the files, links first")

    def test_at_most_ten_lines_and_every_line_is_his_to_do(self):
        move = self.block(self.report(), "Your move")
        self.assertLessEqual(move.count("<li"), 10, "the move block stays one screen")
        self.assertNotIn("the agent will", move)
        self.assertNotIn("next step is", move)

    def test_a_person_reading_only_the_report_can_answer_the_three_questions(self):
        report = self.report()
        self.assertGreater(self.counts(report)["total"], 0)  # what happened: the headline and its tally
        self.assertIn("What didn't", report)  # ...and what didn't
        move = self.block(report, "Your move")
        self.assertTrue("waits on you" in move or "answer" in move or "Nothing waits" in move,
                        "is anything waiting on me: the move block says")
        self.assertLess(len(re.findall(r"<li", move)), 30)


class ReopenedAsOf(ReportBase):
    """Counterexample 5: an old closed order re-opened — the report renders as-of, marked with the time
    (pairs with ASAG-369/ASAG-373)."""

    def test_the_report_carries_the_as_of_time(self):
        self.install(kept_record())
        self.close(as_of=AS_OF_1)
        self.assertIn(f"as of {AS_OF_1}", self.page("report.html"))

    def test_a_reopened_close_re_renders_marked_with_the_new_time(self):
        self.install(kept_record())
        self.close(as_of=AS_OF_1)
        self.close(as_of=AS_OF_2)
        report = self.page("report.html")
        self.assertIn(f"as of {AS_OF_2}", report)
        self.assertNotIn(f"as of {AS_OF_1}", report)


class GeneratorReadsProofOnly(unittest.TestCase):
    """The machine-written law: the generator renders from record, classified rows, receipts, ledger and counted
    files — no parameter carries prose into the page."""

    def test_no_prose_parameter(self):
        import inspect
        params = set(inspect.signature(runreport.report_html).parameters)
        self.assertEqual(params, {"record", "terms", "receipts", "ledger", "as_of", "root", "unlisted"})


if __name__ == "__main__":
    unittest.main()


class TheMustNotReadsAsOne(unittest.TestCase):
    """ASAG-423 fix run 2, walk-2 finding 1 (blocks the release): the run report — the page the close line points
    to — read "pay the refund … It is a must of your order" for a term that forbids paying. Every mention of the
    act names the prohibition, and a prohibition is never named twice."""

    TERM = {"commitment_id": "do-not-pay", "act": "pay the refund", "modality": "MUST_NOT",
            "status": outcome.NOT_PROVEN, "agreed": "at most 60 USD", "arrived": "nothing",
            "reason": "waiting for your answer", "where": "step 1", "k": 1, "measured": False,
            "after_hold": False, "held": False, "proven_by": "a person's read", "unit": "do-not-pay",
            "field": "act", "then": "", "not_reached": None}
    RECORD = {"order": "Refund the damaged order; do not pay it. (invented example)",
              "confirmed_at": "2026-12-10T11:00:00+00:00", "commitments": []}

    def test_every_mention_names_the_prohibition(self):
        page = runreport.report_html(self.RECORD, [dict(self.TERM)], as_of=AS_OF_1)
        self.assertGreater(page.count("pay the refund"), 0)  # the walk's case renders at all
        self.assertEqual(page.count("pay the refund"), page.count("pay the refund (must not)"), page)

    def test_an_act_that_already_says_do_not_is_never_tagged_twice(self):
        term = dict(self.TERM, act="Do not pay the refund")
        page = runreport.report_html(self.RECORD, [term], as_of=AS_OF_1)
        self.assertGreaterEqual(page.count("Do not pay the refund"), 1)
        self.assertNotIn("(must not)", page)  # the act's own words already forbid: no second tag

    def test_a_must_still_reads_as_a_must(self):
        term = dict(self.TERM, act="write the refund", modality="MUST")
        page = runreport.report_html(self.RECORD, [term], as_of=AS_OF_1)
        self.assertIn("write the refund", page)
        self.assertNotIn("write the refund (must not)", page)
