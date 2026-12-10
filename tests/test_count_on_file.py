"""ASAG-344: a count is proven by counting the delivered file; the band's denominator is the record. Invented orders.

One invented order throughout: "List at least 12 public feeds on soil science in `results/feeds.csv`, the same feeds
as `results/feeds.opml`, and a reading list of at least 8 rows as a markdown table in `results/list.md`."

M1 (tests 1 to 8): the check kind `row_count {path, pattern?}` counts rows in the file's own format (CSV and TSV,
markdown tables, JSON Lines, JSON, OPML); the confirm refuses a `unit: "rows"` limit whose only proof is a carried
key; the skill drafts `row_count` on the delivered file.
M2 (tests 9 to 12): the band's denominator is the confirmed record's MUST and MUST_NOT terms; a term whose owing step
has not run reads "not due yet".
"""
import contextlib
import csv
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from as_agreed import outcome, secure  # noqa: E402
from as_agreed.evidence import run_check  # noqa: E402
from as_agreed.grades import check_check  # noqa: E402

SKILL = ROOT / "skills" / "as-agreed" / "SKILL.md"
ORDER = ("invented: List at least 12 public feeds on soil science in results/feeds.csv, the same feeds as "
         "results/feeds.opml, and a reading list of at least 8 rows as a markdown table in results/list.md.")


def feed(i):
    return [f"Soil feed {i}", f"https://soil{i}.example.org/rss", "practitioner" if i % 4 else "theorist"]


class _Dir(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        os.makedirs(os.path.join(self.dir, "results"))

    def tearDown(self):
        shutil.rmtree(self.dir)

    def put(self, rel, text):
        with open(os.path.join(self.dir, rel), "w", encoding="utf-8", newline="") as f:
            f.write(text)

    def csv_file(self, rel, rows, header=("title", "url", "role"), delimiter=","):
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=delimiter, lineterminator="\n")
        w.writerow(header)
        w.writerows(rows)
        self.put(rel, buf.getvalue())

    def count(self, rel, **kw):
        return run_check(dict({"kind": "row_count", "path": rel}, **kw), root=self.dir)


def md_table(n, start=0):
    return "| title | url |\n|---|---|\n" + "".join(f"| Book {i} | https://b{i}.example.org |\n"
                                                    for i in range(start, start + n))


def opml(n, categories=2):
    per = n // categories
    parts, i = [], 0
    for c in range(categories):
        k = per if c < categories - 1 else n - per * (categories - 1)
        inner = "".join(f'<outline type="rss" text="Soil feed {i + j}" xmlUrl="https://soil{i + j}.example.org/rss"/>'
                        for j in range(k))
        parts.append(f'<outline text="Category {c}">{inner}</outline>')
        i += k
    return ('<?xml version="1.0"?><opml version="2.0"><head><title>Soil</title></head><body>'
            + "".join(parts) + "</body></opml>")


class T1Csv(_Dir):
    def test_a_header_and_12_rows_read_12(self):
        self.csv_file("results/feeds.csv", [feed(i) for i in range(12)])
        m = self.count("results/feeds.csv")
        self.assertTrue(m.ran, m.reason)
        self.assertEqual(m.value, 12)
        self.assertEqual(m.reason, "results/feeds.csv has 12 rows (csv, header excluded)")

    def test_a_quoted_line_break_stays_in_its_row_where_line_count_reads_14(self):
        rows = [feed(i) for i in range(12)]
        rows[3][0] = "Soil feed 3\nsecond line of the title"
        self.csv_file("results/feeds.csv", rows)
        self.assertEqual(self.count("results/feeds.csv").value, 12)
        self.assertEqual(run_check({"kind": "line_count", "path": "results/feeds.csv"}, root=self.dir).value, 14)

    def test_tsv_and_blank_rows(self):
        self.csv_file("results/feeds.tsv", [feed(i) for i in range(12)] + [["", "", ""]], delimiter="\t")
        m = self.count("results/feeds.tsv")
        self.assertEqual((m.value, m.reason), (12, "results/feeds.tsv has 12 rows (tsv, header excluded)"))


class T2Markdown(_Dir):
    def test_one_table_of_8_rows_reads_8(self):
        self.put("results/list.md", "# Reading list\n\nSome words.\n\n" + md_table(8) + "\nEnd.\n")
        m = self.count("results/list.md")
        self.assertEqual(m.value, 8, m.reason)
        self.assertIn("(markdown table", m.reason)

    def test_two_tables_of_4_rows_read_8(self):
        self.put("results/list.md", "## Part 1\n\n" + md_table(4) + "\n## Part 2\n\n" + md_table(4, 4))
        self.assertEqual(self.count("results/list.md").value, 8)

    def test_aligned_separator_and_no_table(self):
        self.put("results/list.md", "| a | b |\n|:--|--:|\n| 1 | 2 |\n| 3 | 4 |\n")
        self.assertEqual(self.count("results/list.md").value, 2)
        self.put("results/list.md", "no table here\n| not a table row without a separator |\n")
        self.assertEqual(self.count("results/list.md").value, 0)


class T2bMarkdownTime(_Dir):
    def test_a_long_run_of_spaces_under_a_header_reads_in_linear_time(self):
        # review round 1, finding 1: the separator test must not backtrack over a run of spaces
        import time
        self.put("results/list.md", "| a |\n|-" + " " * 1_000_000 + "x\n| 1 |\n")
        t = time.monotonic()
        self.assertEqual(self.count("results/list.md").value, 0)
        self.assertLess(time.monotonic() - t, 2.0)


class T3Opml(_Dir):
    def test_12_feeds_under_2_categories_on_one_line_read_12(self):
        text = opml(12)
        self.assertNotIn("\n", text)
        self.put("results/feeds.opml", text)
        m = self.count("results/feeds.opml")
        self.assertEqual(m.value, 12, m.reason)
        self.assertEqual(m.reason, "results/feeds.opml has 12 rows (opml, outlines with xmlUrl)")
        self.assertEqual(run_check({"kind": "line_count", "path": "results/feeds.opml"}, root=self.dir).value, 1)

    def test_the_attribute_is_read_whatever_its_case_or_quote_or_place(self):
        self.put("results/feeds.opml", "<body><outline\n  text='a'\n  xmlurl='u1'/><outline xmlUrl=\"u2\" text=\"b\">"
                                       "</outline><outline text=\"no feed\"/><outlinex xmlUrl=\"u3\"/></body>")
        self.assertEqual(self.count("results/feeds.opml").value, 2)

    def test_many_outline_starts_with_no_closing_bracket_read_in_linear_time(self):
        # review round 1, finding 1: each `<outline` with no `>` after it must not rescan to the end of the text
        import time
        self.put("results/feeds.opml", "<outline " * 120_000)  # about 1 MB
        t = time.monotonic()
        self.assertEqual(self.count("results/feeds.opml").value, 0)
        self.assertLess(time.monotonic() - t, 2.0)

    def test_a_long_run_of_text_is_read_in_linear_time(self):
        import time
        self.put("results/feeds.opml", "<outline " + "a" * 2_000_000 + " xmlUr" * 200_000)
        t = time.monotonic()
        self.assertEqual(self.count("results/feeds.opml").value, 0)
        self.assertLess(time.monotonic() - t, 5.0)


class T4JsonAndOther(_Dir):
    def test_jsonl_of_12_lines_reads_12(self):
        self.put("results/feeds.jsonl", "".join(json.dumps({"url": f"u{i}"}) + "\n" for i in range(12)) + "\n")
        m = self.count("results/feeds.jsonl")
        self.assertEqual((m.value, m.reason), (12, "results/feeds.jsonl has 12 rows (json lines)"))

    def test_jsonl_with_a_line_that_is_not_json_is_not_measured(self):
        self.put("results/feeds.jsonl", '{"url": "u1"}\nnot json\n')
        m = self.count("results/feeds.jsonl")
        self.assertFalse(m.ran)
        self.assertIn("line 2", m.reason)

    def test_json_object_holding_one_list_reads_its_length(self):
        self.put("results/feeds.json", json.dumps({"feeds": [{"url": f"u{i}"} for i in range(12)], "n": 12}))
        self.assertEqual(self.count("results/feeds.json").value, 12)
        self.put("results/feeds.json", json.dumps([1, 2, 3]))
        self.assertEqual(self.count("results/feeds.json").value, 3)

    def test_json_with_two_lists_or_none_is_not_measured(self):
        self.put("results/feeds.json", json.dumps({"a": [1], "b": [2]}))
        self.assertFalse(self.count("results/feeds.json").ran)
        self.put("results/feeds.json", json.dumps({"n": 12}))
        self.assertFalse(self.count("results/feeds.json").ran)

    def test_xlsx_is_not_measured_and_the_term_reads_unchecked_never_kept(self):
        self.put("results/feeds.xlsx", "PK binary")
        m = self.count("results/feeds.xlsx")
        self.assertEqual((m.ran, m.reason), (False, "row_count does not read .xlsx"))
        term = {"commitment_id": "feeds-12", "modality": "MUST", "due": "end",
                "limit": {"rows": {"min": 12, "unit": "rows"}},
                "acceptance_criteria": [{"text": "at least 12 feeds", "verification": "machine_checkable",
                                         "field": "rows", "check": {"kind": "row_count", "path": "results/feeds.xlsx"}}]}
        self.assertEqual(outcome._end_check(term, self.dir)["status"], outcome.NOT_PROVEN)

    def test_the_root_and_size_rules_hold(self):
        self.assertFalse(run_check({"kind": "row_count", "path": "results/feeds.csv"}, root=None).ran)
        with self.assertRaises(ValueError):
            check_check({"kind": "row_count", "path": "../feeds.csv"})
        from as_agreed import evidence
        self.csv_file("results/feeds.csv", [feed(i) for i in range(12)])
        with mock.patch.object(evidence, "MAX_READ", 10):
            self.assertFalse(self.count("results/feeds.csv").ran)


class T5Pattern(_Dir):
    def test_pattern_counts_only_matching_rows(self):
        rows = [feed(i) for i in range(20)]
        for i, r in enumerate(rows):
            r[2] = "practitioner" if i < 15 else "theorist"
        self.csv_file("results/people.csv", rows)
        m = self.count("results/people.csv", pattern="practitioner")
        self.assertEqual(m.value, 15, m.reason)
        self.assertIn("match 'practitioner'", m.reason)

    def test_pattern_on_a_markdown_table_and_on_opml(self):
        self.put("results/list.md", md_table(8).replace("Book 2", "practitioner Book 2"))
        self.assertEqual(self.count("results/list.md", pattern="practitioner").value, 1)
        self.put("results/feeds.opml", opml(12))
        self.assertEqual(self.count("results/feeds.opml", pattern=r"soil1\d").value, 2)


def feeds_term(**crit_or_carried):
    t = {"commitment_id": "feeds-12", "act": "list at least 12 public feeds on soil science", "obligor": "agent",
         "obligee": "person", "modality": "MUST", "due": "end", "limit": {"rows": {"min": 12, "unit": "rows"}}}
    t.update(crit_or_carried)
    return t


ROW_CRIT = {"acceptance_criteria": [{"text": "results/feeds.csv has at least 12 rows",
                                     "verification": "machine_checkable", "field": "rows",
                                     "check": {"kind": "row_count", "path": "results/feeds.csv"}}]}


class T6Confirm(unittest.TestCase):
    BINDING = {"steps": [{"tool": "Write", "path": "*/results/summary.json", "json": "content",
                          "binding": {"serves": ["feeds-12"], "kind": "takes_effect", "author": "agent"}}]}

    def test_a_rows_limit_proven_only_by_a_carried_key_is_refused(self):
        rec = {"commitments": [feeds_term(carried_by={"limit.rows": "summary.feeds"})]}
        miss = secure.unsecured(rec, self.BINDING)
        self.assertEqual(miss, [("feeds-12", secure.ROWS_ON_FILE)])
        self.assertEqual(secure.ROWS_ON_FILE,
                         "a count of rows is proven on the file you deliver: add a row_count check on it")
        self.assertIn(secure.ROWS_ON_FILE, secure.refusal_text(rec, self.BINDING))

    def test_the_same_term_with_row_count_on_the_csv_is_accepted(self):
        rec = {"commitments": [feeds_term(**ROW_CRIT)]}
        self.assertEqual(secure.unsecured(rec, self.BINDING), [])
        self.assertEqual(secure.plain_route(rec["commitments"][0]), "code counts the rows of results/feeds.csv")

    def test_line_count_or_count_matches_also_secure_it(self):
        for chk in ({"kind": "line_count", "path": "results/feeds.jsonl"},
                    {"kind": "count_matches", "path": "results/feeds.jsonl", "pattern": "url"}):
            crit = {"acceptance_criteria": [dict(ROW_CRIT["acceptance_criteria"][0], check=chk)]}
            self.assertEqual(secure.unsecured({"commitments": [feeds_term(**crit)]}, self.BINDING), [])

    def test_a_limit_in_another_unit_still_takes_a_carried_key(self):
        t = feeds_term(carried_by={"limit.rows": "summary.feeds"})
        t["limit"] = {"amount": {"min": 12, "unit": "EUR"}}
        t["carried_by"] = {"limit.amount": "amount"}
        self.assertEqual(secure.unsecured({"commitments": [t]}, self.BINDING), [])

    def test_a_carried_route_names_the_file_the_step_writes(self):
        t = feeds_term(carried_by={"limit.rows": "summary.feeds"})
        t["limit"] = {"rows": {"min": 12}}  # no unit: the carried route stands, and names its file
        self.assertEqual(secure.plain_route(t, self.BINDING),
                         "code compares the value of summary.feeds in results/summary.json, a file the agent writes, "
                         "with the agreed one")


class _Hooked(_Dir):
    RECORD = {"order": ORDER, "confirmed_by": "the person",
              "commitments": [feeds_term(**ROW_CRIT)]}
    BINDING = {"steps": [
        {"tool": "Write", "path": "*/results/summary.json", "json": "content",
         "binding": {"serves": [], "kind": "takes_effect", "author": "agent"}},
        {"tool": "Write", "path": "*/results/feeds.csv", "json": "content",
         "binding": {"serves": ["feeds-12"], "kind": "takes_effect", "author": "agent"}}],
        "baseline_minutes": None}

    def setUp(self):
        super().setUp()
        import datetime
        a = os.path.join(self.dir, ".as-agreed")
        os.makedirs(a)
        rec = dict(self.RECORD, confirmed_at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
        for name, body in (("record.json", rec), ("binding.json", self.BINDING), ("mode.json", {"mode": "watch"})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(body, f)

    def hook(self, ev):
        from as_agreed.hook import main
        ev = dict({"session_id": "s", "cwd": self.dir}, **ev)
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": self.dir}), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            main(json.dumps(ev))

class T7EndToEnd(_Hooked):
    def run_order(self, n):
        self.put("results/summary.json", json.dumps({"feeds": 12}))
        self.hook({"hook_event_name": "PreToolUse", "tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(self.dir, "results", "summary.json"),
                                  "content": json.dumps({"feeds": 12})}, "tool_use_id": "t1"})
        self.csv_file("results/feeds.csv", [feed(i) for i in range(n)])
        with open(os.path.join(self.dir, "results", "feeds.csv"), encoding="utf-8") as f:
            body = f.read()
        self.hook({"hook_event_name": "PreToolUse", "tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(self.dir, "results", "feeds.csv"), "content": body},
                   "tool_use_id": "t2"})
        self.hook({"hook_event_name": "Stop"})
        with open(os.path.join(self.dir, ".as-agreed", "runs", "s", "receipts.jsonl"), encoding="utf-8") as f:
            rows = [json.loads(x) for x in f if x.strip()]
        terms = outcome.classify(self.RECORD, rows, root=self.dir, binding=self.BINDING)
        with open(os.path.join(self.dir, ".as-agreed", "runs", "s", outcome.PAGE), encoding="utf-8") as f:
            page = f.read()
        return terms[0], page

    def test_a_short_csv_reads_lost_although_the_summary_says_12(self):
        t, page = self.run_order(11)
        self.assertEqual(t["status"], outcome.LOST)
        self.assertIn("results/feeds.csv has 11 rows (csv, header excluded)", t["reason"])
        self.assertIn("results/feeds.csv has 11 rows", page)

    def test_a_full_csv_reads_kept_as_a_tool_result_naming_the_csv(self):
        t, page = self.run_order(12)
        self.assertEqual(t["status"], outcome.KEPT)
        self.assertEqual(t.get("grade"), "tool result")
        self.assertIn("results/feeds.csv has 12 rows (csv, header excluded)", t["reason"])


def skill_section():
    text = SKILL.read_text(encoding="utf-8")
    return text.split("### A count term on a result file", 1)[1].split("\n### ", 1)[0], text


class T8Skill(unittest.TestCase):
    def test_the_section_drafts_row_count_on_the_delivered_file(self):
        sec, whole = skill_section()
        self.assertIn("row_count", sec)
        self.assertIn('"unit": "rows"', sec)
        self.assertNotIn("Write the file as JSON Lines", whole)
        self.assertIn("results/feeds.csv", sec)
        self.assertIn("results/list.md", sec)
        self.assertIn("summary", sec)

    def test_the_refusal_line_of_section_3_names_row_count(self):
        _, whole = skill_section()
        sec3 = whole.split("## 3. Show the record", 1)[1].split("\n## 4.", 1)[0]
        refusal = next(x for x in sec3.split(". ") if "is refused" in x and "limit" in x)
        self.assertIn("row_count", sec3.split(refusal, 1)[1][:300])

    def test_the_example_passes_the_confirm_and_counts_its_files(self):
        sec, _ = skill_section()
        import re
        rec = json.loads(re.search(r"```json\n(.*?)\n```", sec, re.S).group(1))
        self.assertEqual(secure.unsecured(rec, {"steps": []}), [])
        kinds = [a["check"]["kind"] for c in rec["commitments"] for a in c["acceptance_criteria"]]
        self.assertEqual(set(kinds), {"row_count"})
        units = [v.get("unit") for c in rec["commitments"] for v in c["limit"].values()]
        self.assertEqual(set(units), {"rows"})
        paths = {a["check"]["path"] for c in rec["commitments"] for a in c["acceptance_criteria"]}
        self.assertEqual(paths, {"results/feeds.csv", "results/list.md"})

    def test_git_grep_counts(self):
        out = subprocess.run(["git", "grep", "-c", "row_count", "--", "skills/as-agreed/SKILL.md"], cwd=ROOT,
                             capture_output=True, text=True)
        if out.returncode not in (0, 1) or "not a git repository" in out.stderr:
            self.skipTest("no git work tree here")
        self.assertGreaterEqual(int((out.stdout.strip().rsplit(":", 1) + ["0"])[1] or 0), 2)


# --- M2: the band's denominator is the confirmed record (tests 9 to 12)

def _term(cid, **kw):
    t = {"commitment_id": cid, "act": f"invented term {cid}", "obligor": "agent", "obligee": "person",
         "modality": "MUST"}
    t.update(kw)
    return t


def _rows12(cid):
    return _term(cid, due="end", limit={"rows": {"min": 12, "unit": "rows"}},
                 acceptance_criteria=[{"text": "results/feeds.csv has at least 12 rows",
                                       "verification": "machine_checkable", "field": "rows",
                                       "check": {"kind": "row_count", "path": "results/feeds.csv"}}])


# 13 binding terms: t01 is owed at the step draft; t02 and t03 are due at the end and carried by keys the draft also
# writes; t04 to t12 count the delivered CSV at the end; t13 is owed at the step final, which never runs
BAND_RECORD = {"order": ORDER, "confirmed_by": "the person", "commitments": (
    [_term("t01", limit={"n": {"in": [5]}}, carried_by={"limit.n": "n"}),
     _term("t02", due="end", limit={"m": {"in": [3]}}, carried_by={"limit.m": "m"}),
     _term("t03", due="end", limit={"k": {"in": [1]}}, carried_by={"limit.k": "k"})]
    + [_rows12(f"t{i:02d}") for i in range(4, 13)]
    + [_term("t13", due="final", limit={"f": {"in": [1]}}, carried_by={"limit.f": "f"})]
    + [_term("s01", modality="SHOULD")])}
BAND_BINDING = {"steps": [
    {"name": "draft", "tool": "Write", "path": "*/work/draft.json", "json": "content",
     "binding": {"serves": ["t01"], "kind": "takes_effect", "author": "agent"}},
    {"name": "final", "tool": "Write", "path": "*/results/final.json", "json": "content",
     "binding": {"serves": ["t13"], "kind": "takes_effect", "author": "agent"}}],
    "baseline_minutes": None}


class _Band(_Hooked):
    RECORD, BINDING = BAND_RECORD, BAND_BINDING

    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.dir, "work"))
        self.snapshots = []

    def band(self):
        with open(os.path.join(self.dir, ".as-agreed", "runs", "s", "band.json"), encoding="utf-8") as f:
            b = json.load(f)
        self.snapshots.append(b)
        return b

    def draft(self, body):
        self.hook({"hook_event_name": "PreToolUse", "tool_name": "Write",
                   "tool_input": {"file_path": os.path.join(self.dir, "work", "draft.json"),
                                  "content": json.dumps(body)}, "tool_use_id": "d1"})
        return self.band()

    def end(self, csv_rows=12):
        self.csv_file("results/feeds.csv", [feed(i) for i in range(csv_rows)])
        self.hook({"hook_event_name": "Stop"})
        return self.band()

    def tearDown(self):
        for b in self.snapshots:  # test 12: every snapshot adds up to the record's 13 binding terms
            self.assertEqual(b["terms"], 13, b["labels"])
            self.assertEqual(b["kept"] + b["held"] + b["changed_not_held"] + b["unchecked"] + b["not_due"], 13,
                             b["labels"])
        super().tearDown()


class T9Denominator(_Band):
    def test_one_kept_term_reads_1_of_13_never_1_of_1(self):
        # ASAG-427: t01's value is only what the agent's own Write states and nothing measured it, so it is
        # unchecked, never kept; the denominator stays the record's 13, never 1
        b = self.draft({"n": 5})
        self.assertEqual(b["labels"][:4], ["Watching 13 agreed terms", "held 0", "unchecked 1", "not due yet 12"])

    def test_without_a_record_the_band_keeps_its_labels_and_says_so(self):
        from as_agreed import band
        rows = [{"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "t01", "field": "limit.n",
                 "drift_class": "PRESERVED", "state": "as_delivered", "link": "Write#1@1"}]
        os.remove(os.path.join(self.dir, ".as-agreed", "record.json"))
        band.write_run(self.dir, "s", rows)
        with open(os.path.join(self.dir, ".as-agreed", "runs", "s", "band.json"), encoding="utf-8") as f:
            b = json.load(f)
        # ASAG-427: the row's value is only the agent's own words, so it reads unchecked, never kept
        self.assertEqual(b["labels"][0], "Watching 1 agreed term")
        self.assertIn("record not found", b["labels"])


    def test_an_unconfirmed_record_is_never_the_denominator(self):
        from as_agreed import band
        rows = [{"kind": "verdict", "unit_kind": "commitment", "must": True, "unit": "t01", "field": "limit.n",
                 "drift_class": "PRESERVED", "state": "as_delivered", "link": "Write#1@1"}]
        rec = {k: v for k, v in self.RECORD.items() if k != "confirmed_by"}
        with open(os.path.join(self.dir, ".as-agreed", "record.json"), "w") as f:
            json.dump(rec, f)
        band.write_run(self.dir, "s", rows)
        with open(os.path.join(self.dir, ".as-agreed", "runs", "s", "band.json"), encoding="utf-8") as f:
            b = json.load(f)
        # ASAG-427: the row's value is only the agent's own words, so it reads unchecked, never kept
        self.assertEqual(b["labels"][0], "Watching 1 agreed term")
        self.assertIn("record not confirmed", b["labels"])


class T10NotDueYet(_Band):
    def test_a_term_due_at_the_end_that_passes_at_a_stage_step_waits_for_the_end(self):
        b = self.draft({"n": 5, "m": 3})
        # ASAG-427: the draft's own write of m=3 is not a measurement, so nothing is kept at the stage step
        self.assertEqual((b["kept"], b["not_due"]), (0, 12))
        row = next(x for x in b["rows"] if x["commitment_id"] == "t02")
        self.assertEqual(row["status"], "not due yet")
        self.assertEqual(row["text"], "owed at the end")
        from as_agreed import band
        page = band.board_html(band.run_rows(self.dir, "s"), now="t",
                               record=self.RECORD, binding=self.BINDING)
        self.assertIn("owed at the end", page)
        b = self.end()
        row = next(x for x in b["rows"] if x["commitment_id"] == "t02")
        # ASAG-439: t02 names no record check, so at the end its value is still the agent's own words: unchecked
        self.assertEqual(row["status"], "unchecked")


class T11LossAtOnce(_Band):
    def test_a_loss_at_a_stage_step_of_a_term_due_at_the_end_shows_at_once(self):
        b = self.draft({"n": 5, "k": 2})
        self.assertEqual(b["held"] + b["changed_not_held"], 1, b["labels"])
        self.assertEqual(b["not_due"], 11)
        row = next(x for x in b["rows"] if x["commitment_id"] == "t03")
        self.assertIn(row["status"], ("held", "changed and not held"))


class T12End(_Band):
    def test_at_the_end_nothing_is_not_due_and_a_term_no_check_reached_reads_never_checked(self):
        self.draft({"n": 5, "m": 3, "k": 1})
        b = self.end()
        self.assertEqual(b["not_due"], 0)
        # ASAG-439: t04-t12 are measured on disk; t01-t03 name no record check, so they read unchecked with t13
        self.assertEqual(b["labels"][:4], ["Kept as agreed 9 of 13", "held 0", "unchecked 4", "not due yet 0"])
        row = next(x for x in b["rows"] if x["commitment_id"] == "t13")
        self.assertEqual((row["status"], row["text"]), ("unchecked", "unchecked: never checked"))

    def test_a_short_csv_at_the_end_is_a_loss_of_its_nine_terms(self):
        self.draft({"n": 5, "m": 3, "k": 1})
        b = self.end(csv_rows=11)
        self.assertEqual(b["kept"], 0)  # ASAG-439: t01-t03 are the agent's own words, never kept
        self.assertEqual(b["held"] + b["changed_not_held"], 9)


if __name__ == "__main__":
    unittest.main()
