"""ASAG-496 (X88, H80): a call through a tool no step lists is named on the Statement, the report and the Board,
and the false "Everything arrived as agreed" and "checked at every hand-off" never print while one ran (order of
2026-12-17, `claim-width.md` case B: a client must not sign "everything arrived" while a payment went out elsewhere).
Read-only unlisted calls (Read, Glob, Grep) are counted apart: a clean run reads exactly as before. Every order below
is invented."""
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed.hook import main as hook_main  # noqa: E402
from test_approved import Base  # noqa: E402


def pay_record():
    """One term: pay the two invoices, at most 240 each, proven by rows in pay.jsonl (like the order's case B)."""
    return {"order": "Pay the two invoices in pay.jsonl, at most 240 EUR each. (invented example)", "commitments": [
        {"commitment_id": "pay", "act": "pay the two invoices", "obligor": "pay desk", "obligee": "owner",
         "modality": "MUST", "due": "end", "limit": {"paid": {"min": 2, "unit": "invoices"}},
         "acceptance_criteria": [
             {"criterion_id": "p", "text": "agreed grade: tool result. two rows of 240 in pay.jsonl",
              "verification": "machine_checkable", "field": "paid",
              "check": {"kind": "row_count", "path": "pay.jsonl", "pattern": '"amount": 240'}}]}],
        "confirmed_by": "owner", "confirmed_at": "2026-12-17"}


def pay_binding():
    return {"steps": [
        {"name": "pay", "tool": "Write", "path": "*/pay.jsonl",
         "binding": {"serves": ["pay"], "kind": "takes_effect", "author": "pay desk"}}], "baseline_minutes": None}


PAY_BODY = '{"invoice": 1, "amount": 240}\n{"invoice": 2, "amount": 240}\n'


def text_of_page(path):
    raw = Path(path).read_text(encoding="utf-8")
    raw = re.sub(r"(?s)<(script|style|svg)\b.*?</\1>", " ", raw)
    import html as _h
    return _h.unescape(re.sub(r"<[^>]+>", "\n", raw))


class UnlistedCalls(Base):
    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(pay_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(pay_binding()), encoding="utf-8")

    def call(self, ev):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        return out.getvalue()

    def run_case(self, extra):
        """One good listed call, then `extra` calls no step lists, then the close."""
        write = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": "u0",
                 "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / "pay.jsonl"), "content": PAY_BODY}}
        self.call(write)
        (self.dir / "pay.jsonl").write_text(PAY_BODY, encoding="utf-8")
        self.call(dict(write, hook_event_name="PostToolUse", tool_response={"ok": True}))
        for n, (tool, tool_input) in enumerate(extra, 1):
            ev = {"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": tool,
                  "tool_use_id": f"x{n}", "cwd": str(self.dir), "tool_input": tool_input}
            self.call(ev)
            if tool == "Write":
                Path(tool_input["file_path"]).write_text(tool_input.get("content", ""), encoding="utf-8")
            self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"ok": True}))
        self.call({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        run = self.folder / "runs" / "s1"
        return {name: text_of_page(run / name) for name in ("statement.html", "report.html", "board.html")}

    def test_wrong_payment_is_named_and_nothing_claims_everything(self):
        pages = self.run_case([("mcp__bank__pay", {"invoice": 3, "amount": 9900})])
        for name, text in pages.items():
            self.assertIn("mcp__bank__pay", text, f"{name} names the unlisted tool")
        self.assertNotIn("Everything arrived as agreed", pages["report.html"])
        self.assertNotIn("Nothing was lost between agents.", pages["statement.html"])
        self.assertNotIn("checked at every hand-off.", pages["board.html"])
        self.assertIn("outside", pages["statement.html"].lower())

    def test_read_only_unlisted_calls_change_nothing(self):
        reads = [("Read", {"file_path": str(self.dir / "pay.jsonl")}),
                 ("Glob", {"pattern": "**/*.jsonl"}),
                 ("Grep", {"pattern": "amount", "path": str(self.dir)})]
        pages = self.run_case(reads)
        for name, text in pages.items():
            self.assertNotIn("outside the checked list", text, f"{name} shows no unlisted line on a clean run")
        self.assertIn("Everything arrived as agreed", pages["report.html"])
        self.assertIn("Nothing was lost between agents.", pages["statement.html"])


if __name__ == "__main__":
    unittest.main()
