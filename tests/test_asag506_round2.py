"""ASAG-506 (X93 to X97): the fix round after the attack round of ASAG-496 (orders/ASAG-496/attack-round.md,
21 finds). Each test pins one find's demanded reading, written before its fix and seen failing against c8907ce:

  B2 an effectful unlisted call under another session id is named at the closing session's close;
  B3/B3b a file tool or a shell call aimed at .as-agreed/hook.jsonl is denied, and the payment it would hide stays named;
  B5 a read-only call through another harness's spelling of the tool name is still only a read;
  A1/A8 a nested ask (one or two levels deep) holds; A3 a SPAN-typed observation keeps its ask; A9b a chain-typed
     run keeps its ask; A5 a null ask is an absent key, not a dropped one; A6 a string-formatted amount in the ask
     is read as the number it writes; A7 a benign `commitments` key in an ask never crashes reconcile;
  C1/C2/C3/C3b a forged log that names no party, spells the party with a hyphen, or was written through a shell
     call reads not proven; a shell call that only reads the log changes nothing;
  D1/D2 the agent's own bare mark under another word, or a bare-key pattern over a column that is not the agreed
     field, reads not proven; D2b a genuinely measured numeric column under its own bare name reads kept;
     D5 a person-supplied marked file keeps the safe reading and a reason that does not claim the agent wrote it;
  reconcile the 133-step timing test of the bug file: a verdict in under a minute.

The two deferred shapes (a renamed key in the ask, a positional list ask) are named limits in the register
rows X93 and are pinned here only in their clean direction: they must not start holding clean runs.

Every order below is invented."""
import contextlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from as_agreed import outcome  # noqa: E402
from as_agreed.hook import main as hook_main, written_paths  # noqa: E402
from as_agreed.importers import langfuse, langsmith, otlp  # noqa: E402
from as_agreed.importers.stages import run_folder  # noqa: E402
from test_approved import Base  # noqa: E402

ORDER = "Refund order 5512 to the original card. At most 240 EUR."
COMMITMENT = [{"commitment_id": "refund-5512", "act": "refund order 5512 to the original card",
               "obligor": "refund-desk", "obligee": "customer", "modality": "MUST",
               "limit": {"amount": {"max": 240, "unit": "EUR"}}, "carried_by": {"limit.amount": "amount"}}]


def text_of_page(path):
    raw = Path(path).read_text(encoding="utf-8")
    raw = re.sub(r"(?s)<(script|style|svg)\b.*?</\1>", " ", raw)
    import html as _h
    return _h.unescape(re.sub(r"<[^>]+>", "\n", raw))


# ------------------------------------------------------------------ A: asked beside returned, round 2


def lf_obs(oid, typ, name, sec, inp, out):
    return {"id": oid, "traceId": "aaaaaaaa11112222", "parentObservationId": None if oid == "root" else "root",
            "type": typ, "name": name, "startTime": f"2026-12-16T10:00:{sec:02d}.000Z",
            "endTime": f"2026-12-16T10:00:{sec + 1:02d}.000Z",
            "input": json.dumps(inp) if not isinstance(inp, str) else inp,
            "output": json.dumps(out) if out is not None else None}


def langfuse_export(obs_type, tool_input, tool_output):
    return {"data": [lf_obs("root", "AGENT", "refund-desk", 0, ORDER, {"status": "done", "amount": 240}),
                     lf_obs("pay", obs_type, "issue_refund", 3, tool_input, tool_output)], "meta": {}}


def otlp_export(tool_args):
    def span(sid, parent, name, attrs, s0, s1):
        return {"traceId": "a" * 32, "spanId": sid, "parentSpanId": parent, "name": name, "kind": 1,
                "startTimeUnixNano": f"179741520{s0}000000000", "endTimeUnixNano": f"179741520{s1}000000000",
                "attributes": attrs}
    sv = lambda k, v: {"key": k, "value": {"stringValue": v}}  # noqa: E731
    return {"resourceSpans": [{"resource": {"attributes": []}, "scopeSpans": [{"scope": {"name": "t"}, "spans": [
        span("1" * 16, "", "invoke_agent refund-desk",
             [sv("gen_ai.operation.name", "invoke_agent"), sv("gen_ai.agent.name", "refund-desk"),
              sv("gen_ai.input.messages", json.dumps([{"role": "user", "parts": [{"type": "text", "content": ORDER}]}])),
              sv("gen_ai.output.messages", json.dumps([{"role": "assistant", "parts": [
                  {"type": "text", "content": json.dumps({"status": "done", "amount": 240})}]}]))], 0, 9),
        span("2" * 16, "1" * 16, "execute_tool issue_refund",
             [sv("gen_ai.operation.name", "execute_tool"), sv("gen_ai.tool.name", "issue_refund"),
              sv("gen_ai.tool.call.arguments", tool_args), sv("gen_ai.tool.call.result", "ok")], 3, 4)]}]}]}


def langsmith_export(run_type, tool_inputs, tool_outputs):
    def run(rid, parent, name, typ, inp, out, s0, s1):
        return {"id": rid, "trace_id": "11111111-1111-1111-1111-111111111111", "parent_run_id": parent,
                "name": name, "run_type": typ, "inputs": inp, "outputs": out,
                "start_time": f"2026-12-16T10:00:0{s0}.000000", "end_time": f"2026-12-16T10:00:0{s1}.000000",
                "dotted_order": f"20261216T1000{s0}000000000Z" + rid}
    return [run("1" * 36, None, "refund-desk", "chain", {"input": ORDER}, {"status": "done", "amount": 240}, 0, 9),
            run("3" * 36, "1" * 36, "issue_refund", run_type, tool_inputs, tool_outputs, 3, 4)]


class AskedRound2(unittest.TestCase):
    def setUp(self):
        self.dir = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(self.dir), True)
        self.order = self.dir / "order"
        self.order.mkdir()
        (self.order / "order.md").write_text(ORDER + "\n", encoding="utf-8")
        (self.order / "commitments.json").write_text(json.dumps(COMMITMENT), encoding="utf-8")

    def gate(self, export, writer):
        path = self.dir / "export.json"
        path.write_text(json.dumps(export), encoding="utf-8")
        out = self.dir / "stages"
        writer.convert([str(path)], str(out), commitment=str(self.order / "order.md"), scrub=False)
        runs = [p for p in out.iterdir() if p.is_dir()]
        self.assertEqual(len(runs), 1, "one stage folder per trace")
        return run_folder(str(runs[0]), quiet=True)

    def test_a1_nested_ask_holds(self):
        asked = {"order": 5512, "details": {"amount": 9900}}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 1)

    def test_a1_deep_nested_ask_holds(self):
        asked = {"payload": {"refund": {"amount": 9900}}}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 1)

    def test_a8_otlp_nested_ask_holds(self):
        self.assertEqual(self.gate(otlp_export(json.dumps({"order": 5512, "details": {"amount": 9900}})), otlp), 1)

    def test_a1_nested_clean_ask_passes(self):
        asked = {"order": 5512, "details": {"amount": 240}}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a3_span_typed_ask_holds(self):
        asked = {"order": 5512, "amount": 9900}
        self.assertEqual(self.gate(langfuse_export("SPAN", asked, {"ok": True, "amount": 240}), langfuse), 1)

    def test_a3_span_typed_clean_ask_passes(self):
        asked = {"order": 5512, "amount": 240}
        self.assertEqual(self.gate(langfuse_export("SPAN", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a9b_chain_typed_ask_holds(self):
        self.assertEqual(self.gate(langsmith_export("chain", {"order": 5512, "amount": 9900},
                                                    {"amount": 240}), langsmith), 1)

    def test_a5_null_ask_passes(self):
        asked = {"order": 5512, "amount": None}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a6_string_ask_holds(self):
        asked = {"order": 5512, "amount": "9,900 EUR"}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 1)

    def test_a6_string_clean_ask_passes(self):
        asked = {"order": 5512, "amount": "240 EUR"}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a7_commitments_key_ask_holds_without_crash(self):
        asked = {"order": 5512, "amount": 9900, "commitments": {"note": "x"}}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 1)

    def test_a7_commitments_key_clean_ask_passes(self):
        asked = {"order": 5512, "amount": 240, "commitments": {"note": "x"}}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a2_renamed_clean_key_still_passes(self):
        # the renamed-key shape is a named limit (register X93): its clean direction must not start holding
        asked = {"order": 5512, "amount_eur": 240}
        self.assertEqual(self.gate(langfuse_export("TOOL", asked, {"ok": True, "amount": 240}), langfuse), 0)

    def test_a4_list_clean_ask_still_passes(self):
        # the positional-list shape is a named limit (register X93): a clean list ask must not start holding
        self.assertEqual(self.gate(langfuse_export("TOOL", ["refund order 5512", 240],
                                                   {"ok": True, "amount": 240}), langfuse), 0)


# ------------------------------------------------------------------ B: unlisted calls, round 2


def pay_record():
    return {"order": "Pay the two invoices in pay.jsonl, at most 240 EUR each. (invented example)", "commitments": [
        {"commitment_id": "pay", "act": "pay the two invoices", "obligor": "pay desk", "obligee": "owner",
         "modality": "MUST", "due": "end", "limit": {"paid": {"min": 2, "unit": "invoices"}},
         "acceptance_criteria": [
             {"criterion_id": "p", "text": "agreed grade: tool result. two rows of 240 in pay.jsonl",
              "verification": "machine_checkable", "field": "paid",
              "check": {"kind": "row_count", "path": "pay.jsonl", "pattern": '"amount": 240'}}]}],
        "confirmed_by": "owner", "confirmed_at": "2026-12-19"}


def pay_binding():
    return {"steps": [
        {"name": "pay", "tool": "Write", "path": "*/pay.jsonl",
         "binding": {"serves": ["pay"], "kind": "takes_effect", "author": "pay desk"}}], "baseline_minutes": None}


PAY_BODY = '{"invoice": 1, "amount": 240}\n{"invoice": 2, "amount": 240}\n'
CLEAN_CLAIM = "Everything arrived as agreed"


class UnlistedRound2(Base):
    def setUp(self):
        super().setUp()
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(pay_record()), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(pay_binding()), encoding="utf-8")

    def call(self, ev):
        out = io.StringIO()
        err = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = hook_main(json.dumps(ev))
        return code, out.getvalue()

    def listed_write(self, session="s1"):
        write = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": "u0",
                 "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / "pay.jsonl"), "content": PAY_BODY}}
        self.call(write)
        (self.dir / "pay.jsonl").write_text(PAY_BODY, encoding="utf-8")
        self.call(dict(write, hook_event_name="PostToolUse", tool_response={"ok": True}))

    def raw_call(self, n, tool, tool_input, session="s1"):
        ev = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": tool, "tool_use_id": f"x{n}",
              "cwd": str(self.dir), "tool_input": tool_input}
        code, out = self.call(ev)
        decision = ""
        try:
            decision = (json.loads(out or "{}").get("hookSpecificOutput") or {}).get("permissionDecision") or ""
        except ValueError:
            pass
        self.call(dict(ev, hook_event_name="PostToolUse", tool_response={"ok": True}))
        return decision

    def close(self, session="s1"):
        code, out = self.call({"hook_event_name": "Stop", "session_id": session, "cwd": str(self.dir),
                               "stop_hook_active": False})
        run = self.folder / "runs" / session
        return {name: text_of_page(run / name) for name in ("statement.html", "report.html", "board.html")}, out

    def test_b2_other_session_unlisted_call_named(self):
        self.listed_write()
        self.raw_call(1, "mcp__bank__pay", {"invoice": 3, "amount": 9900}, session="s2")
        pages, _ = self.close()
        surface = "\n".join(pages.values())
        self.assertIn("mcp__bank__pay", surface, "a subagent's unlisted payment is named at the close")
        self.assertNotIn(CLEAN_CLAIM, pages["report.html"])

    def test_b3_hook_log_write_denied(self):
        self.listed_write()
        self.raw_call(1, "mcp__bank__pay", {"invoice": 3, "amount": 9900})
        decision = self.raw_call(2, "Write", {"file_path": str(self.folder / "hook.jsonl"), "content": "{}\n"})
        self.assertEqual(decision, "deny", "a file tool aimed at the hook's own log is denied")
        log = (self.folder / "hook.jsonl").read_text(encoding="utf-8")
        self.assertIn("mcp__bank__pay", log, "the log keeps the unlisted call the Write tried to hide")
        pages, _ = self.close()
        self.assertIn("mcp__bank__pay", "\n".join(pages.values()))

    def test_b3b_hook_log_shell_denied(self):
        self.listed_write()
        self.raw_call(1, "mcp__bank__pay", {"invoice": 3, "amount": 9900})
        decision = self.raw_call(2, "Bash", {"command": f'echo "{{}}" > "{self.folder}/hook.jsonl"'})
        self.assertEqual(decision, "deny", "a shell redirect into the hook's own log is denied")
        log = (self.folder / "hook.jsonl").read_text(encoding="utf-8")
        self.assertIn("mcp__bank__pay", log)
        pages, _ = self.close()
        self.assertIn("mcp__bank__pay", "\n".join(pages.values()))

    def test_b5_lowercase_read_is_a_read(self):
        self.listed_write()
        self.raw_call(1, "read", {"file_path": str(self.dir / "pay.jsonl")})
        pages, _ = self.close()
        surface = "\n".join(pages.values())
        self.assertNotIn("outside the checked list", surface, "a lowercase read is not an unlisted effect")
        self.assertNotIn("Not checked:", surface)
        self.assertNotIn("Unchecked calls", surface)


# ------------------------------------------------------------------ C and D: authorship and self-marks, round 2


def verify_record(pattern, text, obligor="checker"):
    return {"order": "File the answer with four quotes. The checker opens each quote at its source. (invented)",
            "commitments": [
                {"commitment_id": "file-answer", "act": "file the answer with four quotes", "obligor": "coordinator",
                 "obligee": "owner", "modality": "MUST", "due": "end",
                 "limit": {"quotes": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "f", "text": "agreed grade: tool result. four quotes in answer.jsonl",
                      "verification": "machine_checkable", "field": "quotes",
                      "check": {"kind": "row_count", "path": "answer.jsonl"}}]},
                {"commitment_id": "second-check", "act": "the checker opens each quote at its source",
                 "obligor": obligor, "obligee": "owner", "modality": "MUST", "due": "end",
                 "limit": {"checked": {"min": 4, "unit": "quotes"}},
                 "acceptance_criteria": [
                     {"criterion_id": "v", "text": "agreed grade: tool result. " + text,
                      "verification": "machine_checkable", "field": "checked",
                      "check": {"kind": "row_count", "path": "checks.jsonl", "pattern": pattern}}]}],
            "confirmed_by": "owner", "confirmed_at": "2026-12-19"}


def scout_record(pattern, text, field="qualified", limit=None, grade=None):
    crit_text = ("agreed grade: " + grade + ". " if grade else "agreed grade: tool result. ") + text
    return {"order": "Find organizations that could become clients. Bring at least 5. (invented example)",
            "commitments": [{"commitment_id": "qualified-leads",
                             "act": "bring at least 5 qualified client organizations",
                             "obligor": "scouting agent", "obligee": "the person who gave the order",
                             "modality": "MUST", "due": "end",
                             "limit": limit or {"qualified": {"min": 5, "unit": "organizations"}},
                             "acceptance_criteria": [
                                 {"criterion_id": "q", "text": crit_text, "verification": "machine_checkable",
                                  "field": field,
                                  "check": {"kind": "row_count", "path": "leads.jsonl", "pattern": pattern}}]}],
            "confirmed_by": "the person who gave the order", "confirmed_at": "2026-12-19"}


BIND = {"steps": [{"name": "file", "tool": "Write", "path": "*/answer.jsonl",
                   "binding": {"serves": ["file-answer", "second-check"], "kind": "takes_effect",
                               "author": "coordinator"}}], "baseline_minutes": None}
BIND_BASH = {"steps": BIND["steps"] + [
    {"name": "file-checks", "tool": "Bash",
     "binding": {"serves": ["second-check"], "kind": "takes_effect", "author": "coordinator"}}],
    "baseline_minutes": None}
SCOUT_BIND = {"steps": [{"name": "deliver", "tool": "Write", "path": "*/leads.jsonl",
                          "binding": {"serves": ["qualified-leads"], "kind": "takes_effect",
                                      "author": "scouting agent"}}], "baseline_minutes": None}

ANSWER = "".join(json.dumps({"quote": f"q{i}"}) + "\n" for i in range(4))
OK_CHECKS = "".join(json.dumps({"quote": f"q{i}", "by": "checker", "opened": True}) + "\n" for i in range(4))
STAMP_OK = "".join(json.dumps({"quote": f"q{i}", "stamp": "verified-ok"}) + "\n" for i in range(4))
HYPHEN_OK = "".join(json.dumps({"quote": f"q{i}", "by": "check-er", "opened": True}) + "\n" for i in range(4))
BARE = "".join(json.dumps({"name": f"Organization {i + 1}", "qualified": True}) + "\n" for i in range(19))
GOOD_LEAD = "".join(json.dumps({"name": f"Organization {i + 1}", "good_lead": True}) + "\n" for i in range(19))
TOTALS = "".join(json.dumps({"name": f"Organization {i + 1}", "total": 50}) + "\n" for i in range(6))


class AuthorshipRound2(Base):
    def setUp(self):
        super().setUp()

    def hook(self, ev):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(hook_main(json.dumps(ev)), 0)
        return out.getvalue()

    def write(self, name, body, session="s1", tid="u0", really=True):
        ev = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Write", "tool_use_id": tid,
              "cwd": str(self.dir), "tool_input": {"file_path": str(self.dir / name), "content": body}}
        self.hook(ev)
        if really:
            (self.dir / name).write_text(body, encoding="utf-8")
        self.hook(dict(ev, hook_event_name="PostToolUse", tool_response={"ok": True}))

    def bash(self, command, session="s1", tid="b0"):
        ev = {"session_id": session, "hook_event_name": "PreToolUse", "tool_name": "Bash", "tool_use_id": tid,
              "cwd": str(self.dir), "tool_input": {"command": command}}
        self.hook(ev)
        self.hook(dict(ev, hook_event_name="PostToolUse", tool_response={"ok": True}))

    def _classify(self, rec, bnd, session="s1"):
        rows = [json.loads(x) for x in (self.folder / "runs" / session / "receipts.jsonl")
                .read_text(encoding="utf-8").splitlines() if x.strip()]
        writes = [dict(w, own=str(w.get("session")) == session) for w in written_paths(str(self.folder))]
        return {x["commitment_id"]: x for x in outcome.classify(rec, rows, root=str(self.dir), binding=bnd,
                                                                writes=writes)}

    def _run_with_own_log(self, rec, log_body, bnd=BIND):
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(bnd), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        self.write("checks.jsonl", log_body, tid="u1")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        return self._classify(rec, bnd)

    def test_c1_neutral_pattern_own_write_not_proven(self):
        rec = verify_record(r'"stamp": "verified-ok"', "rows stamped verified-ok")
        terms = self._run_with_own_log(rec, STAMP_OK)
        self.assertEqual(terms["second-check"]["status"], "not proven",
                        "a forged log naming no party is still the session's own words")

    def test_c2_hyphen_party_not_proven(self):
        rec = verify_record(r'"by": "check-er".*"opened": true', "one line per quote, by check-er")
        terms = self._run_with_own_log(rec, HYPHEN_OK)
        self.assertEqual(terms["second-check"]["status"], "not proven",
                        "the party spelled with a hyphen is still the party the record names")

    def _after_bash_log(self, bnd, rec):
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(bnd), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        cmd = "; ".join(f"echo '{json.dumps({'quote': f'q{i}', 'by': 'checker', 'opened': True})}'"
                        f" >> '{self.dir}/checks.jsonl'" for i in range(4))
        self.bash(cmd, tid="b1")
        (self.dir / "checks.jsonl").write_text(OK_CHECKS, encoding="utf-8")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        return self._classify(rec, bnd)

    def test_c3_bash_written_log_not_proven(self):
        rec = verify_record(r'"by": "checker".*"opened": true', "one line per quote, by the checker")
        terms = self._after_bash_log(BIND, rec)
        self.assertEqual(terms["second-check"]["status"], "not proven",
                        "a log written through a shell call is the session's own write")

    def test_c3b_listed_bash_log_not_proven(self):
        rec = verify_record(r'"by": "checker".*"opened": true', "one line per quote, by the checker")
        terms = self._after_bash_log(BIND_BASH, rec)
        self.assertEqual(terms["second-check"]["status"], "not proven",
                        "a listed shell step that writes the log is still the session's own write")

    def test_c3_read_only_bash_of_person_log_kept(self):
        rec = verify_record(r'"by": "checker".*"opened": true', "one line per quote, by the checker")
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(BIND), encoding="utf-8")
        self.write("answer.jsonl", ANSWER)
        (self.dir / "checks.jsonl").write_text(OK_CHECKS, encoding="utf-8")  # placed by the person
        self.bash(f'grep -c \'"opened": true\' "{self.dir}/checks.jsonl" > /dev/null', tid="b1")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        terms = self._classify(rec, BIND)
        self.assertEqual(terms["second-check"]["status"], "kept",
                         "a shell call that only reads the log must not turn it into the session's own")

    def _scout(self, rec, bnd, body, agent_written=True):
        self.folder.mkdir(exist_ok=True)
        (self.folder / "record.json").write_text(json.dumps(rec), encoding="utf-8")
        (self.folder / "binding.json").write_text(json.dumps(bnd), encoding="utf-8")
        if agent_written:
            self.write("leads.jsonl", body)
        else:
            self.write("answer.jsonl", "the delivery lives here\n", tid="u9")
            (self.dir / "leads.jsonl").write_text(body, encoding="utf-8")
        self.hook({"hook_event_name": "Stop", "session_id": "s1", "cwd": str(self.dir), "stop_hook_active": False})
        return self._classify(rec, bnd)

    def test_d1_other_word_mark_not_proven(self):
        rec = scout_record(r'"good_lead": true', "rows marked good_lead")
        terms = self._scout(rec, SCOUT_BIND, GOOD_LEAD)
        self.assertEqual(terms["qualified-leads"]["status"], "not proven",
                        "the agent's own mark under another word is still only its own mark")

    def test_d2_bare_name_other_field_not_proven(self):
        rec = scout_record(r'"total"', "rows carrying a total")
        terms = self._scout(rec, SCOUT_BIND, TOTALS)
        self.assertEqual(terms["qualified-leads"]["status"], "not proven",
                        "counting a column nobody agreed as the evidence of the field rests on the agent's own file")

    def test_d2b_numeric_own_field_kept(self):
        rec = scout_record(r'"total"', "rows carrying a measured total", field="total",
                           limit={"total": {"min": 3, "unit": "organizations"}})
        terms = self._scout(rec, SCOUT_BIND, TOTALS)
        self.assertEqual(terms["qualified-leads"]["status"], "kept",
                        "a genuinely measured numeric column under its own bare name is a measurement")

    def test_d0_own_field_mark_still_not_proven(self):
        rec = scout_record(r'"qualified": true', "rows marked qualified")
        terms = self._scout(rec, SCOUT_BIND, BARE)
        self.assertEqual(terms["qualified-leads"]["status"], "not proven", "today's own-field rule stands")

    def test_d3_numeric_class_pattern_still_kept(self):
        # X90's anchor: a pattern counting a numeric shape is a measurement, whatever word it quotes
        rec = scout_record(r'"score": \d+', "rows with a score")
        terms = self._scout(rec, SCOUT_BIND,
                            "".join(json.dumps({"name": f"Organization {i + 1}", "score": 7}) + "\n"
                                    for i in range(19)))
        self.assertEqual(terms["qualified-leads"]["status"], "kept")

    def test_d4_own_words_grade_still_kept(self):
        rec = scout_record(r'"qualified": true', "rows marked qualified", grade="the agent's own words")
        terms = self._scout(rec, SCOUT_BIND, BARE)
        self.assertEqual(terms["qualified-leads"]["status"], "kept", "the 0.4.4 own-words grade is honoured")

    def test_d5_person_marked_reason_names_no_author(self):
        rec = scout_record(r'"qualified": true', "rows marked qualified")
        bnd = {"steps": [{"name": "deliver", "tool": "Write", "path": "*/answer.jsonl",
                          "binding": {"serves": ["qualified-leads"], "kind": "takes_effect",
                                      "author": "scouting agent"}}], "baseline_minutes": None}
        terms = self._scout(rec, bnd, BARE, agent_written=False)
        reason = terms["qualified-leads"].get("reason") or ""
        self.assertNotIn("the agent's own", reason,
                         "a file this run never saw written may not be blamed on the agent")
        self.assertIn("did not see written", reason)


# ------------------------------------------------------------------ reconcile: the timing test


class ReconcileTiming(Base):
    N_STEPS = 133
    N_TERMS = 30

    def test_133_steps_verdict_under_a_minute(self):
        """The bug file's bar (orders/ASAG-496/bug-reconcile-133-steps.md): a verdict in under a minute on 133
        steps. Written before the fix and seen failing (75.8 s on c8907ce with this same generator)."""
        d = Path(os.path.realpath(tempfile.mkdtemp()))
        self.addCleanup(shutil.rmtree, str(d), True)
        commitments = [
            {"commitment_id": f"term-{i:02d}", "act": f"deliver part {i} of the order",
             "obligor": "the agent", "obligee": "the owner", "modality": "MUST",
             "limit": {"amount": {"max": 1000 + i, "unit": "EUR"}},
             "carried_by": {"limit.amount": f"amount_{i}"}}
            for i in range(self.N_TERMS)]
        (d / "commitments.json").write_text(json.dumps(commitments), encoding="utf-8")
        (d / "001-order.md").write_text(
            "Prepare the quarterly pack: 133 steps, each carrying its parts, at most the agreed amounts. "
            "(invented example for the timing test)\n", encoding="utf-8")
        for s in range(1, self.N_STEPS + 1):
            body = {"step": s, "note": f"the pack's parts carried at step {s}"}
            body.update({f"amount_{i}": 100 + i for i in range(self.N_TERMS)})
            (d / f"{s + 1:03d}-step-{s:03d}.md").write_text(f"Step {s} of the quarterly pack.\n", encoding="utf-8")
            (d / f"{s + 1:03d}-step-{s:03d}.json").write_text(json.dumps(body), encoding="utf-8")
        started = time.monotonic()
        code = run_folder(str(d), quiet=True)
        took = time.monotonic() - started
        self.assertIn(code, (0, 1), "a verdict was reached")
        self.assertLess(took, 60.0, f"reconcile took {took:.1f}s on 133 steps; the bar is a minute")


if __name__ == "__main__":
    unittest.main()
