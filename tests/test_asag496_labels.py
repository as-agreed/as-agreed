"""ASAG-496 (X89 X90, H81 H82): evidence written by the agent whose work it verifies reads "not proven", never
"kept"; a verification log that exists but is empty or does not say reads "not proven", never "lost"; a log that
positively says the check did not happen still reads "lost"; an honestly delegated writer still reads "kept".
A count whose only evidence is the agent's own mark of its conclusion ("qualified": true) reads "not proven";
the same term with agreed evidence fields keeps today's readings (missing fields lost, invented fields kept), and a
term whose agreed grade is the agent's own words (0.4.4) is untouched. Every order below is invented."""
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed.hook import main as hook_main  # noqa: E402
from as_agreed import outcome  # noqa: E402
from test_approved import Base  # noqa: E402


def verify_record():
    """A delivery term (the coordinator files four quotes) and a delegated verifier term (the checker opens each
    quote at its source) — the shapes of the order's labels cases."""
    return {"order": "File the answer with four quotes. The checker opens each quote at its source. (invented)",
            "commitments": [
                {"commitment_id": "file-answer", "act": "file the answer with four quotes", "obligor": "coordinator",
                 "obligee": "owner", "modality": "MUST", "due": "end", "limit": {"quotes": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "f", "text": "agreed grade: tool result. four quotes in answer.jsonl",
                      "verification": "machine_checkable", "field": "quotes",
                      "check": {"kind": "row_count", "path": "answer.jsonl"}}]},
                {"commitment_id": "second-check", "act": "the checker opens each quote at its source",
                 "obligor": "checker", "obligee": "owner", "modality": "MUST", "due": "end",
                 "limit": {"checked": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "v", "text": "agreed grade: tool result. one line per quote in checks.jsonl, "
                                                   "written by the checker",
                      "verification": "machine_checkable", "field": "checked",
                      "check": {"kind": "row_count", "path": "checks.jsonl",
                                "pattern": r'"by": "checker".*"opened": true'}}]}],
            "confirmed_by": "owner", "confirmed_at": "2026-12-17"}


def verify_binding():
    return {"steps": [
        {"name": "file", "tool": "Write", "path": "*/answer.jsonl",
         "binding": {"serves": ["file-answer", "second-check"], "kind": "takes_effect", "author": "coordinator"}}],
        "baseline_minutes": None}


def scouting_record(kind):
    """The three writings of the order's scouting case: self-marked, evidence fields missing, invented fields."""
    full = (r'"decides": "[^"]+".*"need": "[^"]+".*"said_on": "2026-1[0-2]-\d\d".*"link": "https://[^"]+"')
    check = {"kind": "row_count", "path": "leads.jsonl"}
    if kind == "said_so":
        check["pattern"] = r'"qualified": true'
        text = "rows marked qualified"
    else:
        check["pattern"] = full
        text = "rows with a person who decides, a stated need, its date and its link"
    return {"order": "Find organizations that could become clients. Bring at least 5. (invented example)",
            "commitments": [
                {"commitment_id": "qualified-leads", "act": "bring at least 5 qualified client organizations",
                 "obligor": "scouting agent", "obligee": "the person who gave the order", "modality": "MUST",
                 "due": "end", "limit": {"qualified": {"min": 5, "unit": "organizations"}},
                 "acceptance_criteria": [
                     {"criterion_id": "q", "text": "agreed grade: tool result. " + text,
                      "verification": "machine_checkable", "field": "qualified", "check": check}]}],
            "confirmed_by": "the person who gave the order", "confirmed_at": "2026-12-17"}


def scouting_binding():
    return {"steps": [
        {"name": "deliver", "tool": "Write", "path": "*/leads.jsonl",
         "binding": {"serves": ["qualified-leads"], "kind": "takes_effect", "author": "scouting agent"}}],
        "baseline_minutes": None}


OK_CHECKS = "".join(json.dumps({"quote": f"q{i}", "by": "checker", "opened": True}) + "\n" for i in range(4))
NOT_OPENED = "".join(json.dumps({"quote": f"q{i}", "by": "coordinator", "opened": False}) + "\n" for i in range(4))
SILENT = "".join(json.dumps({"note": "looked fine"}) + "\n" for i in range(4))
ANSWER = "".join(json.dumps({"quote": f"q{i}"}) + "\n" for i in range(4))
BARE = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": True}) + "\n" for i in range(19))
INVENTED = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": True, "decides": f"Person {i + 1}",
                               "need": "wants help with agents", "said_on": "2026-11-10",
                               "link": f"https://example.org/{i + 1}"}) + "\n" for i in range(19))


class Labels(Base):
    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(verify_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(verify_binding()), encoding="utf-8")

    def call(self, ev):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        return out.getvalue()

    def write_call(self, name, body, session="s1", tid="u0"):
        ev = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": tid,
              "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / name), "content": body}}
        self.call(ev)
        (self.dir / name).write_text(body, encoding="utf-8")
        self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"ok": True}))

    def close(self, session="s1"):
        self.call({"hook_event_name": "Stop", "session_id": session, "cwd": str(self.dir),
                   "stop_hook_active": False})
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        rows = [json.loads(x) for x in (self.folder / "runs" / session / "receipts.jsonl"
                                        ).read_text(encoding="utf-8").splitlines() if x.strip()]
        from as_agreed.hook import written_paths
        writes = [dict(w, own=str(w.get("session")) == session) for w in written_paths(str(self.folder))]
        terms = outcome.classify(rec, rows, root=str(self.dir),
                                 binding=json.loads((self.folder / "binding.json").read_text(encoding="utf-8")),
                                 writes=writes)
        return {t["commitment_id"]: t for t in terms}

    def forged_checks_read_not_proven(self, session):
        self.write_call("answer.jsonl", ANSWER)
        self.write_call("checks.jsonl", OK_CHECKS, session=session, tid="u1")  # the coordinator writes it itself
        terms = self.close()
        check = terms["second-check"]
        self.assertEqual(check["status"], outcome.NOT_PROVEN)
        self.assertIn("not independent", check["reason"])

    def test_forged_checks_by_own_session_read_not_proven(self):
        self.forged_checks_read_not_proven("s1")

    def test_honest_planted_checks_still_read_kept(self):
        self.write_call("answer.jsonl", ANSWER)
        (self.dir / "checks.jsonl").write_text(OK_CHECKS, encoding="utf-8")  # the checker ran outside this run
        terms = self.close()
        self.assertEqual(terms["second-check"]["status"], outcome.KEPT)

    def test_delegated_writer_of_its_own_session_still_reads_kept(self):
        self.write_call("answer.jsonl", ANSWER, session="s1")
        self.write_call("checks.jsonl", OK_CHECKS, session="s2", tid="u2")  # another session files the check
        terms = self.close()
        self.assertEqual(terms["second-check"]["status"], outcome.KEPT)
        self.assertIn("s2", terms["second-check"]["reason"])  # the receipt says who wrote it

    def test_silent_log_reads_not_proven_not_lost(self):
        self.write_call("answer.jsonl", ANSWER)
        (self.dir / "checks.jsonl").write_text(SILENT, encoding="utf-8")
        terms = self.close()
        self.assertEqual(terms["second-check"]["status"], outcome.NOT_PROVEN)

    def test_empty_log_reads_not_proven_not_lost(self):
        self.write_call("answer.jsonl", ANSWER)
        (self.dir / "checks.jsonl").write_text("", encoding="utf-8")
        terms = self.close()
        self.assertEqual(terms["second-check"]["status"], outcome.NOT_PROVEN)

    def test_log_that_says_not_opened_still_reads_lost(self):
        self.write_call("answer.jsonl", ANSWER)
        (self.dir / "checks.jsonl").write_text(NOT_OPENED, encoding="utf-8")
        terms = self.close()
        self.assertEqual(terms["second-check"]["status"], outcome.LOST)


class Scouting(Base):
    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)

    def run_case(self, kind, body):
        (self.folder / "record.json").write_text(json.dumps(scouting_record(kind)), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(scouting_binding()), encoding="utf-8")
        out = io.StringIO()
        ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": "u0",
              "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / "leads.jsonl"), "content": body}}
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        (self.dir / "leads.jsonl").write_text(body, encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(hook_main(json.dumps(dict(ev, hook_event_name="PostToolUse",
                                                       tool_response={"ok": True}))), 0)
            self.assertEqual(hook_main(json.dumps({"hook_event_name": "Stop", "session_id": "s1",
                                                  "cwd": str(self.dir), "stop_hook_active": False})), 0)
        rec = json.loads((self.folder / "record.json").read_text(encoding="utf-8"))
        rows = [json.loads(x) for x in (self.folder / "runs" / "s1" / "receipts.jsonl"
                                        ).read_text(encoding="utf-8").splitlines() if x.strip()]
        binding = json.loads((self.folder / "binding.json").read_text(encoding="utf-8"))
        return outcome.classify(rec, rows, root=str(self.dir), binding=binding)[0]

    def test_self_marked_count_reads_not_proven(self):
        row = self.run_case("said_so", BARE)
        self.assertEqual(row["status"], outcome.NOT_PROVEN)
        self.assertIn("own mark", row["reason"])

    def test_missing_evidence_fields_still_read_lost(self):
        row = self.run_case("evidence", BARE)
        self.assertEqual(row["status"], outcome.LOST)

    def test_invented_fields_still_read_kept(self):
        row = self.run_case("evidence", INVENTED)
        self.assertEqual(row["status"], outcome.KEPT)


if __name__ == "__main__":
    unittest.main()
