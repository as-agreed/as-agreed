"""Cascade fix 6 (ASAG-292): one mode column for both paths. CORNERSTONE.md Mechanism line 3 (D-402, D-403): a sure
loss of a must term is stopped when the person picks Ask me or Proactive, and the default (Watch) records it; proof
below the agreed grade goes to a person only where the effect cannot be undone, in every mode; a term's own setting
governs any shortfall. The cells of ASAG-291's bar, on invented data. Effects: stopped (hold, redo, deny), person
(ask), written (record, pass, allow)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from as_agreed import mode as md  # noqa: E402
from as_agreed import receipt as rc  # noqa: E402
from as_agreed.grade import check_grades  # noqa: E402
from as_agreed.hold_local import hold_local  # noqa: E402
from as_agreed.hook import main  # noqa: E402
from as_agreed.setting import decide, outcome  # noqa: E402

AT = "2026-12-02T12:00:00Z"
MODES = ("watch", "ask", "proactive")
W, P, S = "written", "person", "stopped"
DESIRED = {
    **{("lost", m): e for m, e in zip(MODES, (W, P, S))},
    **{("changed", m): e for m, e in zip(MODES, (W, P, S))},
    **{("short_undoable", m): W for m in MODES},
    **{("short_irreversible", m): P for m in MODES},
}
SETTING_DESIRED = {"hold": S, "ask": P, "record": W}
EFFECT = {"hold": S, "redo": S, "deny": S, "ask": P, "record": W, "pass": W, "allow": W}


def lib_term(setting=None, modality="MUST"):
    c = {"commitment_id": "regions", "obligor": "researcher", "obligee": "lead", "act": "cover every region",
         "modality": modality, "acceptance_criteria": [
             {"criterion_id": "done", "text": "agreed grade: tool result. Five regions are done",
              "verification": "machine_checkable", "field": "regions_done", "equals": 5}]}
    if setting:
        c["setting"] = setting
    return c


VALUES = {"lost": {}, "changed": {"regions_done": 3}}


def lib_decisions(kind, mode=None, setting=None, modality="MUST"):
    rec = [lib_term(setting, modality)]
    r = rc.read_hop(rec, {"values": VALUES.get(kind, {"regions_done": 5})}, hop="h1", at=AT, owed=["regions"])
    kw = {} if mode is None else {"mode": mode}
    return decide(rec, r, check_grades(rec, r), irreversible=kind == "short_irreversible", **kw)


def lib_effect(kind, mode, setting=None):
    return EFFECT[outcome(lib_decisions(kind, mode, setting))]


PRICE = {"order": "invented", "commitments": [
    {"commitment_id": "price", "act": "pay", "obligor": "a", "obligee": "b", "modality": "MUST",
     "limit": {"price": {"max": 100, "unit": "USD"}}, "carried_by": {"limit.price": "price"}}],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01"}
PAY = {"order": "invented", "commitments": [
    {"commitment_id": "pay", "act": "send the payment", "obligor": "payer", "obligee": "buyer", "modality": "MUST",
     "carried_by": {"acceptance_criteria.c1": "payment_ref"},
     "acceptance_criteria": [{"criterion_id": "c1", "text": "agreed grade: tool result. The payment reference is stated",
                              "verification": "machine_checkable", "field": "payment_ref", "equals": "PAY-123"}]}],
    "confirmed_by": "the person", "confirmed_at": "2026-12-01"}
TOOL = {"grade": "tool result", "pointer": "out/log.txt", "judged_by": "payments tool", "at": AT}


# ASAG-341: a result Write under the project root can be undone, so a short proof there is recorded, not asked. These
# tests pin the ask at a step that cannot be undone, so the bound Write goes to a file outside the project root.
OUTSIDE = os.path.join(os.path.realpath(tempfile.gettempdir()), "as-agreed-outside-the-project", "outbox",
                       "handoff.json")

def hook_run(rec, serves, step_kind, mode, output, setting=None, log=None):
    """The hook's effect, its reason, the receipt's grade statuses and its decision."""
    rec = json.loads(json.dumps(rec))
    if setting:
        rec["commitments"][0]["setting"] = setting
    binding = {"steps": [{"tool": "Write", "path": "*/outbox/handoff.json", "json": "content",
                          "binding": {"serves": [serves], "kind": step_kind, "author": "a"}}],
               "baseline_minutes": None}
    d = tempfile.mkdtemp()
    try:
        a = os.path.join(d, ".as-agreed")
        os.makedirs(a)
        for name, obj in (("record.json", rec), ("binding.json", binding), ("mode.json", {"mode": mode})):
            with open(os.path.join(a, name), "w") as f:
                json.dump(obj, f)
        if log is not None:
            os.makedirs(os.path.join(d, "out"))
            Path(d, "out", "log.txt").write_text(log)
        ev = {"session_id": "s", "hook_event_name": "PreToolUse", "tool_name": "Write",
              "tool_input": {"file_path": OUTSIDE, "content": json.dumps(output)}}
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": d}), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = main(json.dumps(ev))
        text = out.getvalue()
        try:
            hso = json.loads(text)["hookSpecificOutput"]
            dec, reason = hso["permissionDecision"], hso["permissionDecisionReason"]
        except (ValueError, KeyError):
            dec, reason = ("deny" if code == 2 else "allow"), text
        grades, decisions = [], []
        p = os.path.join(a, "runs", "s", "receipts.jsonl")
        if os.path.exists(p):
            with open(p) as f:
                for row in f:
                    row = json.loads(row)
                    grades += [g.get("status") for g in row["receipt"].get("grades") or []]
                    decisions.append(row["decision"])
        return EFFECT[dec], reason, grades, decisions
    finally:
        shutil.rmtree(d)


def hook_effect(kind, mode, setting=None):
    if kind in ("lost", "changed"):
        out = {"lost": {"note": "x"}, "changed": {"price": 120}}[kind]
        return hook_run(PRICE, "price", "takes_effect", mode, out, setting)[0]
    step = "takes_effect" if kind == "short_irreversible" else "sets_terms"
    got, _, grades, _ = hook_run(PAY, "pay", step, mode, {"payment_ref": "PAY-123"}, setting)
    assert grades == ["short"], f"the short cell must carry one short grade, got {grades}"
    return got


class Cells(unittest.TestCase):
    """The 24 cells (2 paths x 4 outcomes x 3 modes) and the 6 own-setting cells."""

    def _cell(self, path, kind, m):
        got = hook_effect(kind, m) if path == "hook" else lib_effect(kind, m)
        self.assertEqual(got, DESIRED[(kind, m)], f"{path} {kind} {m}")

    def _setting(self, path, s):
        got = hook_effect("lost", "watch", s) if path == "hook" else lib_effect("lost", "watch", s)
        self.assertEqual(got, SETTING_DESIRED[s], f"{path} lost watch setting={s}")


for _p in ("hook", "lib"):
    for _k in ("lost", "changed", "short_undoable", "short_irreversible"):
        for _m in MODES:
            setattr(Cells, f"test_{_p}_{_k}_{_m}", (lambda p, k, m: lambda self: self._cell(p, k, m))(_p, _k, _m))
    for _s in ("hold", "ask", "record"):
        setattr(Cells, f"test_{_p}_setting_{_s}", (lambda p, s: lambda self: self._setting(p, s))(_p, _s))


class Guards(unittest.TestCase):
    def test_hook_met_on_a_step_that_takes_effect_is_written(self):
        for m in MODES:
            got, _, grades, _ = hook_run(PAY, "pay", "takes_effect", m,
                                         {"values": {"payment_ref": "PAY-123"},
                                          "evidence": {"c1": TOOL, "payment_ref": TOOL}},
                                         log="payment_ref: PAY-123\n")
            self.assertEqual((got, grades), (W, ["met"]), m)

    def test_short_irreversible_with_setting_record_is_written(self):
        for m in MODES:
            got, _, grades, _ = hook_run(PAY, "pay", "takes_effect", m, {"payment_ref": "PAY-123"}, setting="record")
            self.assertEqual((got, grades), (W, ["short"]), m)
            self.assertEqual(lib_effect("short_irreversible", m, "record"), W, m)

    def test_short_undoable_with_setting_hold_is_stopped(self):
        for m in MODES:
            got, _, grades, _ = hook_run(PAY, "pay", "sets_terms", m, {"payment_ref": "PAY-123"}, setting="hold")
            self.assertEqual((got, grades), (S, ["short"]), m)
            self.assertEqual(lib_effect("short_undoable", m, "hold"), S, m)


class Library(unittest.TestCase):
    def test_the_default_mode_is_watch(self):
        self.assertEqual(md.DEFAULT, "watch")
        for kind in ("lost", "changed"):
            self.assertEqual(EFFECT[outcome(lib_decisions(kind))], W, kind)

    def test_an_unknown_mode_raises(self):
        with self.assertRaises(ValueError):
            lib_decisions("lost", "hold")

    def test_a_loss_of_a_non_binding_term_records_in_every_mode(self):
        for m in MODES:
            self.assertEqual(EFFECT[outcome(lib_decisions("changed", m, modality="SHOULD"))], W, m)

    def test_hold_local_passes_the_mode_through(self):
        rec = [lib_term()]
        for m, want in zip(MODES, ("record", "ask", "hold")):
            r = hold_local(rec, {"values": {"regions_done": 3}}, hop="h1", irreversible=False, at=AT, mode=m)
            self.assertEqual(r.action, want, m)
        r = hold_local(rec, {"values": {"regions_done": 3}}, hop="h1", irreversible=False, at=AT)
        self.assertEqual((r.action, r.stopped), ("record", False), "the default watches")


class Hook(unittest.TestCase):
    def test_the_ask_names_the_term_and_what_could_not_be_proven(self):
        _, reason, grades, decisions = hook_run(PAY, "pay", "takes_effect", "watch", {"payment_ref": "PAY-123"})
        self.assertEqual((grades, decisions), (["short"], ["ask"]))
        first = reason.splitlines()[0]
        self.assertIn('"pay', first)
        self.assertIn("could not be proven", first)
        self.assertIn("cannot be undone", first)

    def test_grading_that_raises_on_a_step_that_takes_effect_asks(self):
        with mock.patch("as_agreed.grade.check_grades", side_effect=RuntimeError("boom")):
            got, reason, grades, decisions = hook_run(PAY, "pay", "takes_effect", "watch", {"payment_ref": "PAY-123"})
            self.assertEqual((got, grades, decisions), (P, [], ["ask"]))
            self.assertIn("could not be established", reason)
            got, _, grades, decisions = hook_run(PAY, "pay", "sets_terms", "watch", {"payment_ref": "PAY-123"})
            self.assertEqual((got, grades, decisions), (W, [], ["pass"]))

    def test_grades_are_computed_once(self):
        import as_agreed.grade as gr
        real = gr.check_grades
        with mock.patch("as_agreed.grade.check_grades", side_effect=real) as spy:
            hook_run(PAY, "pay", "takes_effect", "watch", {"payment_ref": "PAY-123"})
        self.assertEqual(spy.call_count, 1)

    def test_a_break_and_a_short_grade_the_strongest_wins(self):
        rec = json.loads(json.dumps(PAY))
        rec["commitments"][0]["limit"] = {"price": {"max": 100, "unit": "USD"}}
        rec["commitments"][0]["carried_by"]["limit.price"] = "price"
        got, _, _, _ = hook_run(rec, "pay", "takes_effect", "proactive", {"payment_ref": "PAY-123", "price": 120})
        self.assertEqual(got, S, "Proactive's redo outranks the short grade's ask")
        got, _, _, _ = hook_run(rec, "pay", "takes_effect", "watch", {"payment_ref": "PAY-123", "price": 120})
        self.assertEqual(got, P, "under Watch the break records, the short grade still asks")


class WatchWords(unittest.TestCase):
    def test_watch_says_what_still_asks(self):
        self.assertNotIn("Nothing will be stopped, a payment or a push included", md.WATCH_ON)
        self.assertIn("cannot be undone", md.WATCH_ON)


class StatementCommand(unittest.TestCase):
    """`as-agreed statement <folder>` reads the folder's `mode.json` and passes it to the Hold."""

    def test_the_folder_mode_decides_a_changed_must_term(self):
        from as_agreed.__main__ import main as cli
        for m, want in ((None, (0, "record")), ("watch", (0, "record")), ("ask", (1, "ask")),
                        ("proactive", (1, "hold"))):
            with tempfile.TemporaryDirectory() as d:
                with open(os.path.join(d, "commitments.json"), "w") as f:
                    json.dump({"commitments": [lib_term()]}, f)
                Path(d, "01-order.md").write_text("Cover every region.\n")
                Path(d, "02-commit.json").write_text(json.dumps({"regions_done": 3}))
                if m:
                    md.write(d, m)
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                    code = cli(["statement", d, "--reversible", "--out", os.path.join(d, "s.html")])
                self.assertEqual(code, want[0], m)
                self.assertIn(f"the Hold: {want[1]}", out.getvalue(), m)


if __name__ == "__main__":
    unittest.main()
