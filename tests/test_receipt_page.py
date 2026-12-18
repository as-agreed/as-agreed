"""ASAG-428: the receipt page people forward — the board a person is proud to hand to a teammate.

The design (plans/2026-11-18-agent-swarm/orders/ASAG-428/slice.md) becomes the close's Board page and the
share copy (`as-agreed board --share`). The law the tests pin: every count and label on the page comes from
one source (`band.receipt_counts`, engine fix 7), a value leaves the machine only when the person chose it,
an example page says it is an example, and a kept verdict never rests on the agent's own words (engine fix 3).
Every order and value below is invented."""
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

from as_agreed import band, capture  # noqa: E402
from as_agreed.hook import main as hook_main  # noqa: E402

EXAMPLE = ROOT / "src" / "as_agreed" / "examples" / "outcome"

# The two invented fixtures of the design's mock (orders/ASAG-428/fixtures), trimmed to their rows.
MIXED = {"example": True, "order": "Quarterly market report for the board meeting",
         "confirmed": "2026-12-08 09:14", "built": "2026-12-08 11:52 UTC", "version": "0.4.0", "calls": 4,
         "fingerprint": "3f9a1c07be52",
         "rows": [
             {"term": "report.md is saved in out/", "agreed": "out/report.md exists",
              "arrived": "out/report.md, 14 KB", "call": 3, "grade": "disk", "verdict": "kept"},
             {"term": "Every region covered", "agreed": "EU, US, APAC, LATAM", "arrived": "EU, US, APAC, LATAM",
              "call": 2, "grade": "tool", "verdict": "kept"},
             {"term": "Context used stays within the limit", "agreed": "at most 400,000 tokens",
              "arrived": "371,200 tokens", "call": 4, "grade": "meter", "verdict": "kept"},
             {"term": "Spend on the search tool", "agreed": "at most 40 USD", "arrived": "52 USD", "call": 2,
              "grade": "meter", "verdict": "changed", "held": True, "effect": "the second search batch"},
             {"term": "Summary file name", "agreed": "out/Summary.md", "arrived": "out/summary.md", "call": 3,
              "grade": "disk", "verdict": "changed", "held": False},
             {"term": "Every figure has its source", "agreed": "each figure cites a row of sources.csv",
              "arrived": "the agent says all 23 do", "call": 3, "grade": "self", "verdict": "not_proven"}]}
ALL_KEPT = {"example": True, "order": "Weekly supplier invoices, paid within the approved limits",
            "confirmed": "2026-12-09 08:02", "built": "2026-12-09 08:41 UTC", "version": "0.4.0", "calls": 3,
            "fingerprint": "b81e44d90a6c",
            "rows": [
                {"term": "Invoice 1 paid at most the approved amount", "agreed": "at most 18,400 USD",
                 "arrived": "18,400 USD", "call": 2, "grade": "meter", "verdict": "kept", "after_hold": True},
                {"term": "Payment run saved before noon", "agreed": "by 12:00 on 9 December", "arrived": "08:39",
                 "call": 3, "grade": "disk", "verdict": "kept"},
                {"term": "Remittance file saved", "agreed": "out/remittance.csv exists",
                 "arrived": "out/remittance.csv, 3 rows", "call": 3, "grade": "disk", "verdict": "kept"}]}


def event(name):
    return json.loads((EXAMPLE / "events" / f"{name}.json").read_text())


class CloseRun:
    """A live-like close: the example order, confirmed, driven through the hook as Claude Code runs it."""

    def __enter__(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.add_cleanup = True
        self.folder = self.dir / ".as-agreed"
        shutil.copytree(EXAMPLE / ".as-agreed", self.folder)
        home = Path(os.path.realpath(tempfile.mkdtemp()))
        env = mock.patch.dict(os.environ, {"HOME": str(home), "CLAUDE_PROJECT_DIR": str(self.dir)})
        env.start()
        self._env = env
        capture.write_confirm(str(self.folder), "the person")
        for name in ("draft-faithful", "pay-widened", "pay-faithful"):
            self.call(name)
        self.call("stop")
        return self

    def __exit__(self, *exc):
        self._env.stop()
        shutil.rmtree(str(self.dir), True)

    def call(self, name):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            hook_main(json.dumps(event(name)))
        return out.getvalue()

    def page(self, name):
        return (self.folder / "runs" / "example" / name).read_text(encoding="utf-8")

    def statement_counts(self):
        m = re.search(r'data-kept="(\d+)" data-held="(\d+)" data-changed="(\d+)" data-lost="(\d+)" '
                      r'data-not-proven="(\d+)"', self.page("statement.html"))
        assert m, "the Statement carries no counts line"
        return {"kept": int(m.group(1)), "held": int(m.group(2)), "changed": int(m.group(3)),
                "lost": int(m.group(4)), "not_proven": int(m.group(5))}


def headline_of(page):
    m = re.search(r"<h1>(.*?)</h1>", page)
    return m.group(1) if m else ""


def chips_of(page):
    return re.findall(r'<li class="chip[^"]*">(.*?)</li>', page)


class CountsAreOneSource(unittest.TestCase):
    """Slice tests 1 and 2 (engine fix 7): the headline, the chips, the bar's label and the card's legend each
    carry the counts of `receipt_counts`, and the verdict counts add up."""

    def test_headline_chips_bar_and_legend_carry_the_same_counts(self):
        for fx in (MIXED, ALL_KEPT):
            with self.subTest(fx["order"]):
                k = band.receipt_counts(fx["rows"])
                local, card = band.receipt_page(fx), band.receipt_card(fx)
                big = (f"All {k['n']} agreed terms arrived as agreed." if k["kept"] == k["n"]
                       else f"{k['kept']} of {k['n']} agreed terms arrived as agreed.")
                self.assertIn(big, headline_of(local))
                self.assertIn(big, headline_of(card))
                chips = [f"Kept as agreed {k['kept']}", f"Held {k['held']}", f"Changed {k['changed']}",
                         f"Lost {k['lost']}"]
                # ASAG-496 (X91): the two named states replace the one "not proven" chip, each only when it counts
                a, b = k["np"]["check_not_done"], k["np"]["no_evidence"]
                chips += [f"Check not done {a}"] * bool(a) + [f"No evidence of a check {b}"] * bool(b)
                for chip in chips:
                    self.assertIn(chip, chips_of(local))
                words = [f"{k[v]} {w}" for v, w in (("kept", "kept as agreed"), ("changed", "changed"),
                                                    ("lost", "lost")) if k[v]]
                words += [f"{a} checks not done".replace("1 checks", "1 check")] * bool(a) \
                    + [f"{b} without evidence of a check"] * bool(b)
                label = f"{k['n']} terms agreed: " + ", ".join(words)
                self.assertIn(label, local)
                self.assertIn(f"Kept as agreed {k['kept']}", card)
                if a:
                    self.assertIn(f"Check not done {a}", card)
                if b:
                    self.assertIn(f"No evidence of a check {b}", card)

    def test_verdict_counts_add_up_and_held_never_exceeds_the_misses(self):
        for fx in (MIXED, ALL_KEPT):
            k = band.receipt_counts(fx["rows"])
            with self.subTest(fx["order"]):
                self.assertEqual(k["kept"] + k["changed"] + k["lost"] + k["not_proven"], k["n"])
                self.assertLessEqual(k["held"], k["changed"] + k["lost"])


class ShareCopyChooses(unittest.TestCase):
    """Slice test 3: a value leaves the machine only when the person chose it (`--show`)."""

    def test_the_share_copy_holds_only_the_chosen_values(self):
        values = {r[v] for r in MIXED["rows"] for v in ("agreed", "arrived")}
        plain = band.receipt_page(MIXED, share=True)
        self.assertFalse(values & set(re.findall(r"<span class=\"vv\">(.*?)</span>", plain)),
                         "the share copy leaks a value nobody chose")
        for v in values:
            self.assertNotIn(v, plain)
        every = band.receipt_page(MIXED, share=True, show=("all",))
        for v in values:
            self.assertIn(v, every)
        one = band.receipt_page(MIXED, share=True, show=("Summary file name",))
        self.assertIn("out/Summary.md", one)
        self.assertNotIn("at most 40 USD", one)
        self.assertNotIn("type=\"checkbox\"", plain)  # the copy has no switches: what is chosen is in the file


class VerdictSources(unittest.TestCase):
    """Slice test 4 (engine fixes 3 and 6): no kept verdict rests on the agent's own words, and no row says
    "not recorded" beside a verdict — one source per row."""

    def test_kept_never_sits_on_self_and_no_row_says_not_recorded(self):
        for fx in (MIXED, ALL_KEPT):
            page = band.receipt_page(fx)
            with self.subTest(fx["order"]):
                for r in fx["rows"]:
                    if r["verdict"] == "kept":
                        self.assertNotEqual(r.get("grade"), "self", r["term"])
                self.assertNotIn("not recorded", page)

    def test_the_renderer_downgrades_a_kept_self_row_to_not_proven(self):
        bad = [{"term": "x", "agreed": "a", "arrived": "b", "call": 1, "grade": "self", "verdict": "kept"}]
        page = band.receipt_page({"example": False, "order": "o", "confirmed": "c", "built": "b",
                                  "version": "v", "calls": 1, "fingerprint": "f", "rows": bad})
        self.assertIn("check not done", page)  # ASAG-496 (X91): the named state, never a bare "not proven"
        self.assertNotIn("kept as agreed 1", page.lower())

    def test_receipt_rows_downgrade_kept_on_self_and_label_the_call(self):
        # the widened try was held at call 1, the rerun kept at call 2 — but the close's kept rests on what the
        # step delivered, and until the engine grades it (ASAG-427), the page reads not proven (engine fix 3),
        # still labelled with the call that carried it
        rows = [
            {"kind": "commitment", "commitment_id": "cap", "act": "spend at most 40 USD", "modality": "MUST",
             "limit": {"spend": {"max": 40, "unit": "USD"}},
             "carried_by": [{"field": "limit.spend", "key": "amount"}]},
            {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "cap", "field": "limit.spend",
             "link": "Bash#1@1", "drift_class": "WIDENED", "reason": "52 USD where at most 40 USD was agreed",
             "arrived": "52"},
            {"kind": "hold", "link": "Bash#1@1", "passed": False, "code": 1,
             "policy": {"role": "commit", "on_loss": "hold"}},
            {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "cap", "field": "limit.spend",
             "link": "Bash#2@1", "status": "kept", "reason": "40 USD", "arrived": "40"},
        ]
        end = [{"commitment_id": "cap", "status": "kept", "after_hold": True, "reason": "kept at delivery",
                "agreed": "at most 40 USD", "arrived": "40"}]
        out = band.receipt_rows(rows, record={"order": "o", "commitments": rows[:1]}, end=end)
        self.assertEqual(len(out), 1)
        row = out[0]
        self.assertEqual((row["verdict"], row["grade"], row["call"], row["after_hold"]),
                         ("not_proven", "self", 2, False), out)  # a not-proven row never says "kept after a hold"

    def test_receipt_rows_keeps_on_a_measured_grade(self):
        # when the engine stamps the grade (ASAG-427), the close's kept stands and the page keeps it
        rows = [{"kind": "commitment", "commitment_id": "cap", "act": "spend at most 40 USD", "modality": "MUST"}]
        end = [{"commitment_id": "cap", "status": "kept", "agreed": "at most 40 USD", "arrived": "40 USD",
                "grade": "measured by a meter"}]
        out = band.receipt_rows(rows, record={"order": "o", "commitments": rows}, end=end)
        self.assertEqual((out[0]["verdict"], out[0]["grade"]), ("kept", "meter"), out)


class ExampleSaysSo(unittest.TestCase):
    """Slice test 5: an example page says it is an example; a real run's page never does."""

    def test_example_page_is_labelled_and_a_real_close_is_not(self):
        self.assertIn("Example", band.receipt_page(MIXED))
        self.assertIn("Example", band.receipt_card(MIXED))
        with CloseRun() as run:
            board = run.page("board.html")
        self.assertNotIn('class="example"', board)
        self.assertNotIn("Example · invented", board)


class CloseCountsEqualSummary(unittest.TestCase):
    """The close's Board page carries the receipt layout, and every count and label on it comes from one source
    (engine fix 7): the headline reads the chips, the bar reads the chips, the grade legend sums to the same
    total, and the total is the close's own row count. A kept verdict that rests on the agent's own words reads
    not proven (engine fix 3, H-A's failure bar) — before the engine grades its verdicts (ASAG-427), the page
    may honestly count fewer kept than the 0.3.x close line did; that gap is the fix."""

    def chip_counts(self, page):
        return {cls: int(text.rsplit(" ", 1)[1])
                for cls, text in re.findall(r'<li class="chip ([^"]*)">(.*?)</li>', page)}

    def test_the_close_board_counts_are_one_source(self):
        with CloseRun() as run:
            board = run.page("board.html")
            total = sum(run.statement_counts().values())
        chips = self.chip_counts(board)
        n = sum(chips.values())
        self.assertEqual(n, total)  # the page's rows are the close's rows
        kept = chips.get("kept", 0)
        big = (f"All {n} agreed terms arrived as agreed." if kept == n else
               f"{kept} of {n} agreed terms arrived as agreed.")
        self.assertIn(big, headline_of(board))
        self.assertIn(f"Kept as agreed {kept}", chips_of(board)[0])
        label = re.search(r'aria-label="([^"]*terms agreed[^"]*)"', board).group(1)
        self.assertIn(f"{n} terms agreed: ", label)
        for cls, word in (("kept", "kept as agreed"), ("changed", "changed"), ("lost", "lost")):
            if chips.get(cls):
                self.assertIn(f"{chips[cls]} {word}", label)
        for state in ("checks not done", "without evidence of a check"):  # ASAG-496 (X91)
            if state in label:
                self.assertIn(state, label)
        legend = re.search(r'<ul class="glegend">(.*?)</ul>', board, re.S).group(1)
        self.assertEqual(sum(int(x) for x in re.findall(r"<b>(\d+)</b>", legend)), n)
        for tr in re.findall(r'<tr class="kept">(.*?)</tr>', board, re.S):  # fix 3 on the rendered page
            self.assertNotIn('class="grade self"', tr)

    def test_the_close_page_tells_one_tally(self):
        # ASAG-373's law on the receipt page: the receipt header, "What this means for you" and "Your move"
        # never carry two different kept counts — the graded one stands
        with CloseRun() as run:
            board = run.page("board.html")
        chips = self.chip_counts(board)
        said = {int(m.group(1)) for m in re.finditer(r"(\d+) of \d+(</span>)? agreed terms arrived as agreed", board)}
        said |= {int(m.group(1)) for m in re.finditer(r"All (\d+)(</span>)? agreed terms arrived as agreed", board)}
        self.assertEqual(said, {chips.get("kept", 0)}, "the close page states two kept counts")
        self.assertNotIn("Nothing was lost", board)  # the downgraded kepts never read as nothing lost

    def test_the_midrun_board_keeps_its_own_header(self):
        rows = band.read_rows(str(EXAMPLE / ".as-agreed" / "runs" / "example" / "ledger.jsonl")) \
            if (EXAMPLE / ".as-agreed" / "runs" / "example" / "ledger.jsonl").exists() else []
        if not rows:  # no packaged ledger: a kept-only pair of rows, as test_band's fixtures hold
            rows = [{"kind": "commitment", "commitment_id": "cap", "act": "spend", "modality": "MUST"},
                    {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "cap",
                     "field": "limit.spend", "link": "Bash#1@1", "status": "kept", "arrived": "40"}]
        mid = band.board_html(rows)
        self.assertNotIn('class="chips"', mid)  # the receipt layout's chips and switches stay off the mid-run board
        self.assertNotIn('id="showall"', mid)
        self.assertIn("Did what you agreed arrive?", mid)


class ReadsAt390(unittest.TestCase):
    """Slice test 6: at 390 the page reads as cards, and only the drawing scrolls sideways, in its own box."""

    def test_the_narrow_layout_is_in_the_page(self):
        page = band.receipt_page(MIXED)
        self.assertIn("@media (max-width:700px)", page)
        self.assertIn("td::before{content:attr(data-l)", page)
        self.assertIn("tbody th{grid-column:1 / -1}", page)
        main = re.search(r"main\{[^}]*\}", page).group(0)
        self.assertNotIn("width:12", main)  # no fixed pixel width on the page itself

    def test_the_drawing_scrolls_in_its_own_box(self):
        with CloseRun() as run:
            board = run.page("board.html")
        self.assertIn("overflow-x:auto", board)


class GradeWords(unittest.TestCase):
    """A6: the page never says `measured on disk` of a row the engine did not measure; a person's route is
    `your judgment`, a delivered value is `the agent's own words`, a record check on a file is `measured on
    disk`, another record check is `a tool's result`; an explicit grade on the end row wins."""

    def _row(self, c, end=None):
        ledger = [{"kind": "commitment", "commitment_id": c["commitment_id"], "act": c["act"],
                   "modality": c["modality"], **({"limit": c["limit"]} if "limit" in c else {}),
                   **({"carried_by": c["carried_by"]} if "carried_by" in c else {})},
                  {"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": c["commitment_id"],
                   "field": "limit.spend", "link": "Bash#1@1", "drift_class": "PRESERVED", "arrived": "40",
                   # ASAG-427 integration: a row the record's check measured carries its grade; only then it keeps
                   **({"evidence_grade": "tool result"}
                      if any(isinstance(a.get("check"), dict) for a in c.get("acceptance_criteria") or []) else {})}]
        return band.receipt_rows(ledger, record={"order": "o", "commitments": [c]}, end=end)[0]

    def test_delivered_value_is_the_agents_own_words(self):
        c = {"commitment_id": "cap", "act": "spend at most 40 USD", "modality": "MUST",
             "limit": {"spend": {"max": 40}}, "carried_by": [{"field": "limit.spend", "key": "amount"}]}
        self.assertEqual(self._row(c)["grade"], "self")

    def test_disk_check_and_tool_check_and_person_route(self):
        disk = {"commitment_id": "cap", "act": "the file exists", "modality": "MUST",
                "acceptance_criteria": [{"text": "agreed grade: tool result. the file is there",
                                         "check": {"kind": "path_exists", "path": "out/report.md"}}]}
        self.assertEqual(self._row(disk)["grade"], "disk")
        tool = {"commitment_id": "cap", "act": "the count matches", "modality": "MUST",
                "acceptance_criteria": [{"text": "agreed grade: tool result. at least 2 sources",
                                         "check": {"kind": "count_matches", "path": "out/x.csv", "pattern": "row",
                                                   "min": 2}}]}
        self.assertEqual(self._row(tool)["grade"], "disk")  # a count read from a file is measured on disk too
        person = {"commitment_id": "cap", "act": "the tone is right", "modality": "MUST",
                  "acceptance_criteria": [{"text": "agreed grade: a person's judgment. the tone reads calm"}]}
        self.assertEqual(self._row(person)["grade"], "person")

    def test_an_explicit_engine_grade_wins(self):
        c = {"commitment_id": "cap", "act": "spend at most 40 USD", "modality": "MUST",
             "limit": {"spend": {"max": 40}}, "carried_by": [{"field": "limit.spend", "key": "amount"}]}
        end = [{"commitment_id": "cap", "status": "kept", "agreed": "at most 40 USD", "arrived": "40",
                "grade": "measured by a meter"}]
        self.assertEqual(self._row(c, end=end)["grade"], "meter")


class BoardCommand(unittest.TestCase):
    """`as-agreed board <ledger> [--share [--show ...]] [--card]`: the local page, the share copy and the
    share image's source, built from the close in the run folder."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, str(self.dir), True)

    def test_the_three_files_and_what_the_share_holds(self):
        with CloseRun() as run:
            ledger = str(run.folder / "runs" / "example" / "ledger.jsonl")
            out = self.dir / "page.html"
            code = band.board_main(ledger, out=str(out))
            self.assertEqual(code, 0)
            local = out.read_text(encoding="utf-8")
            self.assertIn("agreed terms arrived as agreed.", local)
            share_path = self.dir / "page-share.html"
            card_path = self.dir / "page-card.html"
            code = band.board_main(ledger, out=str(out), share=str(share_path), card=str(card_path))
            self.assertEqual(code, 0)
            share, card = share_path.read_text(encoding="utf-8"), card_path.read_text(encoding="utf-8")
        self.assertNotIn("type=\"checkbox\"", share)
        self.assertNotIn('<span class="vv">', share)  # no value sits in the copy: nobody chose one
        self.assertIn('<span class="vv">', local)  # the local page holds the values, hidden by CSS
        self.assertIn("1200", card)


if __name__ == "__main__":
    unittest.main()
