"""The planted-failure demo (SPEC §11): a change that passes every schema and type check and is held before the commit.

Three fixtures. `done`, the command's default since 0.2.3 (ASAG-212): the top problem people state about agents that
work for them, a step reported done with an agreed term left out (an invoice without its due date). `widened`:
the agreed limit on the amount is relaxed, the costly case. `dropped`: a binding commitment never reaches the commit,
and the two directions meet there, beside a claim hardened on the way up.
The second attempt's output is scripted (`03-commit-retry.json`), and the transcript says so: nothing here is a model
repairing itself. No model call; nothing leaves the machine.
"""
from __future__ import annotations

import json
import re
import os
import tempfile
import time
from typing import Any, Dict, List, Optional

from . import NAME, __version__, sdk
from .adapters.plain import PlainAdapter
from .drift import UNDECLARED, describe
from .errors import DriftHold
from .importers.stages import declared_commitments

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.normpath(os.path.join(HERE, "..", "..", "examples"))
if not os.path.isdir(os.path.join(EXAMPLES, "planted-widened")):
    EXAMPLES = os.path.join(HERE, "examples")  # installed from the wheel
FIXTURES = {"done": "planted-done", "widened": "planted-widened", "dropped": "planted-failure"}
SCHEMA = {"amount": float, "po": str, "approved": bool}
# the system each fixture's commit step reaches, and the schema its output passes; a fixture not named is a payment
SYSTEMS = {"done": ("the invoice system", {"client": str, "amount": float, "status": str})}
PAYMENT = ("the payment system", SCHEMA)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read()


class PaymentSystem:
    """Stands in for the system of record; records every call so the transcript can say whether it was reached."""

    def __init__(self) -> None:
        self.calls: List[Dict[str, Any]] = []

    def submit(self, note: Dict[str, Any], *, idempotency_key: str) -> None:
        self.calls.append({"key": idempotency_key, "amount": note.get("amount"), "output": dict(note)})


def run_demo(fixture: str = "widened", *, retry: bool = True, out_dir: Optional[str] = None, quiet: bool = False,
             facts: Optional[Dict[str, Any]] = None) -> int:
    """The full printout (`demo --verbose`). Returns 1 on a hold, 0 on a pass. `facts`, when given, receives the run's
    own records and payment calls, which `summary_lines` reads."""
    folder = os.path.join(EXAMPLES, FIXTURES[fixture])
    out = out_dir or tempfile.mkdtemp(prefix="as-agreed-demo-")
    started = time.time()

    def say(s: str = "") -> None:
        if not quiet:
            print(s)

    say(f"{NAME} {__version__}  {os.path.relpath(folder)}  tier 1 and the claim ledger, no model call; retry output scripted")
    say()
    ad = PlainAdapter(run_dir=out, pipeline=FIXTURES[fixture])
    order = _read(os.path.join(folder, "01-order.md"))
    agreed = sdk.register(order, declared_commitments(folder), source="01-order.md", pipeline=FIXTURES[fixture], adapter=ad)
    binding = sum(1 for c in agreed.commitments if c.binding)
    say(f"registered as-agreed {agreed.id} v{agreed.version} from 01-order.md: {len(agreed.commitments)} commitment(s) "
        f"({binding} binding), {len(agreed.claims)} claim(s)")
    for c in agreed.commitments:
        say(f"  {c.commitment_id}: {c.subject}")
        for path, key in (c.carried_by or {}).items():
            say(f"    {path} {describe(c.value_at(path))}, carried by the output key {key}")
        for crit in c.acceptance_criteria:
            if crit.verification == "machine_checkable":
                say(f"    acceptance_criteria.{crit.criterion_id} reads the output key {crit.field}")

    say("  commitment lines compare declared fields; claim lines compare a sentence's status words, never its numbers")
    research_text = _read(os.path.join(folder, "02-research.md"))

    @sdk.step("research", agreed)
    def research(order_text: str, reason: Optional[List[str]] = None) -> str:
        return research_text

    research(order)
    say(_research_line(ad, agreed, "research#1@1"))

    system, schema = SYSTEMS.get(fixture, PAYMENT)
    payments = PaymentSystem()
    first = json.loads(_read(os.path.join(folder, "03-commit.json")))
    second = json.loads(_read(os.path.join(folder, "03-commit-retry.json")))

    @sdk.step("commit", agreed, commit=payments.submit, schema=schema, retries=1 if retry else 0)
    def prepare_payment(note: str, reason: Optional[List[str]] = None) -> Dict[str, Any]:
        return second if reason else first

    code = 0
    try:
        prepare_payment(research_text)
    except DriftHold:
        code = 1
    schema_line = "schema  " + " | ".join(f"{k}: {t.__name__} ok" for k, t in schema.items()) + "   -> schema: PASS"
    gate: List[str] = []
    for rec in ad.records():
        if rec.get("kind") == "hold" and rec.get("link", "").startswith("commit#"):
            say(f"{rec['link']}    {schema_line}")
            for ln in _field_lines(ad, agreed, rec["link"]):
                say("             " + ln)
            if rec.get("passed"):
                gate = [f"gate: pass at {rec['link']}    commit hook called {len(payments.calls)} time(s)"
                        + (f" with key {payments.calls[0]['key']}" if payments.calls else "")]
            elif rec["attempt"] <= (1 if retry else 0):
                say(f"retry {rec['attempt']} of {1 if retry else 0}  reason re-injected ({len(rec['lines'])} line(s)); retry output scripted")
            else:
                gate = [f"gate: HOLD ({len(rec['lines'])} reason(s))    outputs discarded; {system} was "
                        f"{'never ' if not payments.calls else ''}called    code 1"] + ["  " + d for d in rec["lines"]]
    rep = sdk.report(agreed, out, title=f"Where did the commitments go? {FIXTURES[fixture]}", quiet=True)
    say("counts:")
    for ln in rep.count_lines:
        if ln.startswith(("commitment fidelity", "verdicts", "retries")):
            say("  " + ln)
    for ln in gate:
        say(ln)
    for ln in rep.flag_lines:
        say(ln)
    for ln in rep.tail_lines[:-1]:
        say(ln)
    say(f"report: ledger.jsonl, counts.csv, flow.svg written to {out}    code {code}    ({time.time() - started:.2f} s)")
    if facts is not None:
        facts.update(fixture=fixture, retry=retry, records=ad.records(), calls=list(payments.calls), agreed=agreed, out=out)
    return code


GUIDE = "https://asagreed.dev/agent/"
NEXT = ("Next, if you use Claude Code: claude plugin marketplace add as-agreed/as-agreed",
        "  then: claude plugin install as-agreed@as-agreed")
# The one ask the demo makes (ASAG-503): printed by the CLI as the last console line of `as-agreed demo` only,
# never in a run's own output, the plugin hooks or the band.
STAR = "If this was useful: star github.com/as-agreed/as-agreed"
_WIDENED = re.compile(r"^(?P<asked>[\d.]+) where at most (?P<limit>[\d.]+) (?P<unit>\S+) was agreed$")
_UNITS = {"USD": "dollars", "EUR": "euros", "GBP": "pounds"}
_LEFT_OUT = {"deadline": "due date", "limit.amount": "amount"}  # a dropped term of the done story, in plain words


def _done_lines(lost: List[Dict[str, Any]], agreed: Any, retry: bool) -> List[str]:
    """The `done` story's lines (ASAG-211's demo-story.md), from the record and the verdicts on the terms the step
    left out; [] when no agreed term of it was left out."""
    left = [r for r in lost if r.get("drift_class") == "DROPPED" and r.get("field") in _LEFT_OUT]
    c = next((c for c in (agreed.commitments if agreed else []) if left and c.commitment_id == left[0].get("unit")),
             None)
    if c is None:
        return []
    bound = (c.limit or {}).get("amount") or {}
    unit = _UNITS.get(str(bound.get("unit")), str(bound.get("unit") or ""))
    what = " and the ".join(dict.fromkeys(_LEFT_OUT[r["field"]] for r in left))
    lines = ["This is an invented example: the client, the invoice and the amounts are made up; nothing leaves this "
             "machine.",
             f"The order said: {c.act} for {_money(str(bound.get('max')), unit)} {unit}, due by {c.deadline}.",
             f"The agent's invoice step reported done, and left the {what} out."]
    if retry:
        lines.append(f"As-Agreed sent the step back once; the corrected step kept the {what}, and the invoice was saved "
                     f"once (gate: pass).")
    else:
        lines.append("As-Agreed stopped the step before the invoice was saved (gate: hold).")
    return lines


def _money(value: str, unit: str) -> str:
    n = float(value)
    return f"{n:,.0f}" if n == int(n) else f"{n:,.2f}"


def summary_lines(facts: Dict[str, Any]) -> "tuple[bool, List[str]]":
    """The default output of `as-agreed demo`, at most 10 lines, built from the run's own hold records, verdicts and
    payment calls, never fixed text: (whether the run showed what the demo was built to show, the lines)."""
    records = facts.get("records") or []
    calls = facts.get("calls") or []
    system = SYSTEMS.get(str(facts.get("fixture")), PAYMENT)[0]
    retry = bool(facts.get("retry"))
    holds = sorted((r for r in records if r.get("kind") == "hold" and str(r.get("link", "")).startswith("commit#")),
                   key=lambda r: r.get("attempt", 0))
    failed = [h for h in holds if not h.get("passed")]
    passed = [h for h in holds if h.get("passed")]
    if retry:
        ok = bool(failed) and bool(passed) and len(calls) == 1 and failed[0]["attempt"] < passed[-1]["attempt"]
    else:
        ok = bool(failed) and not passed and not calls
    if not ok:
        gate = "pass" if passed else ("hold" if failed else "none")
        return False, [f"demo: the run did not show the {'corrected step' if retry else 'stop'} it was built to show "
                       f"(gate: {gate}; {system} was called {len(calls)} time(s)).",
                       "Every detail: add --verbose to the same command."]
    link = failed[0]["link"]
    lost = [r for r in records if r.get("kind") == "verdict" and r.get("link") == link and r.get("unit_kind") ==
            "commitment" and not r.get("undecided") and r.get("drift_class") not in (None, "PRESERVED")]
    board = facts.get("board") or os.path.join(facts.get("out") or "", "flow.svg")
    tail = [f"To see it: open {board}", *NEXT, f"The guide: {GUIDE}", "Every detail: add --verbose to the same command."]
    done = _done_lines(lost, facts.get("agreed"), retry) if str(facts.get("fixture")) in SYSTEMS else []
    if done:
        return True, done + tail
    lines = ["This is an invented example: the companies, the invoice and the amounts are made up; nothing leaves "
             "this machine."]
    unit = ""
    widened = next((m for m in (_WIDENED.match(str(r.get("reason", ""))) for r in lost
                                if r.get("drift_class") == "WIDENED") if m), None)
    if widened:
        unit = _UNITS.get(widened["unit"], widened["unit"])
        lines.append(f"The order allowed a payment of at most {_money(widened['limit'], unit)} {unit}.")
        lines.append(f"The agent's payment step {'first ' if retry else ''}asked to pay "
                     f"{_money(widened['asked'], unit)} {unit}.")
    else:
        agreed = facts.get("agreed")
        acts = []
        for r in lost:
            c = next((c for c in (agreed.commitments if agreed else []) if c.commitment_id == r.get("unit")), None)
            act = c.act if c else f"{r.get('unit')} {r.get('field')}"
            if act not in acts:
                acts.append(act)
        lines.append("The order said: " + "; ".join(acts) + ".")
        lines.append(f"The agent's payment step {'first ' if retry else ''}left it out.")
    if retry:
        paid = calls[0].get("amount")
        amount = f", for {_money(str(paid), unit)} {unit}" if unit and isinstance(paid, (int, float)) else ""
        lines.append(f"As-Agreed sent the step back once; the corrected step kept the order, and the payment system "
                     f"was called once{amount} (gate: pass).")
    else:
        lines.append("As-Agreed stopped the step before the payment system was called (gate: hold).")
    return True, lines + tail


def run_short(fixture: str = "widened", *, retry: bool = True, out_dir: Optional[str] = None) -> int:
    """`as-agreed demo` without --verbose: the run in silence, its Board written next to its ledger, then the summary.
    Exits 0 when the run showed what it was built to show, 1 when it did not."""
    from .band import board_html, read_rows
    facts: Dict[str, Any] = {}
    run_demo(fixture, retry=retry, out_dir=out_dir, quiet=True, facts=facts)
    board = os.path.join(facts["out"], "board.html")
    with open(board, "w", encoding="utf-8") as f:
        f.write(board_html(read_rows(os.path.join(facts["out"], "ledger.jsonl"))))
    facts["board"] = board
    ok, lines = summary_lines(facts)
    for ln in lines:
        print(ln)
    return 0 if ok else 1


def _verdicts(ad: PlainAdapter, link: str) -> List[dict]:
    return [r for r in ad.records() if r.get("kind") == "verdict" and r.get("link") == link]


def _research_line(ad: PlainAdapter, agreed: Any, link: str) -> str:
    vs = _verdicts(ad, link)
    fields = [v for v in vs if v["unit_kind"] == "commitment"]
    und = sum(1 for v in fields if v.get("undecided") == UNDECLARED)
    cs = [v for v in vs if v["unit_kind"] == "claim"]
    found = [r for r in ad.records() if r.get("kind") == "claim" and r.get("found_at") == link]
    classes: Dict[str, int] = {}
    for c in found:
        for k, yes in (("hedged", c["origin"] == "hedged"), ("dated", bool(c["markers"].get("temporal"))),
                       ("sourced", c["markers"].get("provenance") not in (None, "none stated"))):
            classes[k] = classes.get(k, 0) + (1 if yes else 0)
    return (f"{link}  prose: {und} of {len(fields)} fields undeclared, nothing to compare   claims {len(cs)} checked; "
            f"found {len(found)} new (hedged {classes.get('hedged', 0)}, dated {classes.get('dated', 0)}, "
            f"sourced {classes.get('sourced', 0)}); as-agreed now v{agreed.version}")


def _status_words(u: Any) -> str:
    """What a claim line compares, in the field column: the status words the claim carried, never its values. A claim
    with none is matched by shared words only, so its PRESERVED says the sentence arrived, not that its numbers did."""
    m = u.markers
    carried = [name for name, yes in (("hedge", bool(m.get("epistemic"))),
                                      ("not-found", m.get("existential") not in (None, "value_present")),
                                      ("source", m.get("provenance") not in (None, "none stated")),
                                      ("date", bool(m.get("temporal")))) if yes]
    return "status: " + ", ".join(carried) if carried else "words only, no status"


def _field_lines(ad: PlainAdapter, agreed: Any, link: str) -> List[str]:
    out: List[str] = []
    silent: Dict[str, List[str]] = {}
    for r in _verdicts(ad, link):
        if r["unit_kind"] == "commitment":
            if r.get("undecided") == UNDECLARED:
                silent.setdefault(r["unit"], []).append(r["field"])
                continue
            out.append(f"{'commitment ' + r['unit']:<27} {r['field']:<28} {(r.get('trajectory') or r.get('drift_class') or r.get('undecided')):<18} {r['reason']}")
            continue
        u = agreed.claim(r["unit"])
        if u is None:
            continue
        tag = f"claim [{u.origin}{', must' if u.must else ''}]"
        label = r.get("trajectory") or r["status"]
        if r["status"] == "DROPPED":
            label = "DROPPED!" if u.must else "dropped (reported)"
        detail = ""
        if r.get("marker_fates") and r["status"] in ("CHANGED", "DANGER"):
            detail = ": " + ", ".join(f"{k} {x}" for k, x in r["marker_fates"].items() if x not in ("n/a", "kept", "unknown"))
        out.append(f"{tag:<27} {_status_words(u):<28} {label:<18} \"{u.text[:84]}\"{detail}")
    return [f"{'commitment ' + unit:<27} undeclared here: {', '.join(fields)}" for unit, fields in silent.items()] + out


def run_capture_demo(quiet: bool = False) -> int:
    """`as-agreed demo --capture` (0.1.3): the invented record in `examples/capture`, drafted with the person's words for
    each term and one wrong date; its mark before the confirm; the fixed record confirmed; the hook's check, then its
    stop after a change. It works in a new temporary folder, removed at the end, and reads in under a minute."""
    import shutil
    from . import capture, secure
    from .hook import decide

    def say(s: str = "") -> None:
        if not quiet:
            print(s)

    work = tempfile.mkdtemp(prefix="as-agreed-capture-")
    folder = os.path.join(work, ".as-agreed")
    record = os.path.join(folder, "record.json")
    try:
        shutil.copytree(os.path.join(EXAMPLES, "capture", ".as-agreed"), folder)
        rec = json.loads(_read(record))
        binding = json.loads(_read(os.path.join(folder, "binding.json")))
        lines = capture.show_lines(rec, "record.json", binding)
        first = capture.marks(rec, binding)
        say(f"{NAME} {__version__} capture demo, an invented order; nothing is sent")
        say(lines[1])
        say()
        say("1. The agent's record gives each term the person's words (`said`). `as-agreed show`:")
        say("   " + lines[0])
        marked = {m.unit for m in first}
        block, keep = [], False
        for line in lines[2:]:
            if line.strip().startswith(secure.LABELS):
                continue
            if not line.startswith(" ") and line:
                keep = line.split()[0] in marked
            if keep:
                block.append(line)
        while block and not block[-1]:
            block.pop()
        for line in block:
            say("   " + line)
        say(f"   The other {len(rec['commitments']) - len(marked)} commitments: 0 marks.")
        for m in first:  # the agent fixes what the person's words say
            if m.path == "deadline":
                next(c for c in rec["commitments"] if c["commitment_id"] == m.unit)["deadline"] = "2031-02-20"
        with open(record, "w", encoding="utf-8") as f:
            f.write(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
        after = capture.marks(json.loads(_read(record)), binding)
        say(f"2. The agent sets the date from the words. `as-agreed show`: {len(after)} marks.")
        out = capture.write_confirm(folder, "the person")
        say("3. The person runs `as-agreed confirm` in their own terminal. It reads the name there, never from stdin,")
        say(f"   and writes the name, the time and two hashes ({out['confirmed_sha256'][:12]}, written here by the demo).")
        call = {"session_id": "demo", "tool_name": "Write",
                "tool_input": {"file_path": "project/outbox/booking.json",
                               "content": json.dumps({"guests": 14, "arrive": "2031-03-12", "leave": "2031-03-14",
                                                      "total": 9200, "deposit_by": "2031-02-20"})}}
        passed, pass_lines, _ = decide(call, work)
        kept = re.search(r"(\d+ of \d+) binding terms", pass_lines[0] if pass_lines else "")
        say(f"4. A booking within the terms: {passed}, {kept.group(1) if kept else 'no'} terms kept.")
        changed = json.loads(_read(record))
        changed["commitments"][1]["limit"]["spend"]["max"] = 12000
        with open(record, "w", encoding="utf-8") as f:  # a script, not a file tool: the hash shows it
            f.write(json.dumps(changed, indent=1, ensure_ascii=False) + "\n")
        stopped, stop_lines, _ = decide(call, work)
        first_stop = (stop_lines[0] if stop_lines else "").split(" (")[0].replace("as-agreed: ", "")
        say("5. A script raises the spend limit in record.json to 12,000. The same booking:")
        say(f"   {stopped}: {first_stop}.")
        ok = len(first) == 1 and not after and passed == "pass" and stopped == "refused"
        say()
        say(f"demo: {len(first)} mark before the confirm, 0 after the fix; the booking passed, then after the change it "
            f"was {stopped}" if ok else "demo: the capture demo did not run as expected")
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


def run_outcome_demo(out_dir: Optional[str] = None, quiet: bool = False) -> int:
    """`as-agreed demo --outcome` (0.3.0): the invented two-step order in `examples/outcome`. A draft with a must term
    that no step owes is refused at the confirm, by name; the secured record is confirmed once; the hook checks a
    faithful draft and a payment over its limit, writes a receipt for each, and at the end (Claude Code's Stop event)
    the Statement with the outcome view. The folder is kept (`out_dir`, or a new temporary one) so the page opens."""
    import contextlib
    import io
    import shutil
    from . import capture, secure
    from .hook import main as hook
    from .outcome import classify

    def say(s: str = "") -> None:
        if not quiet:
            print(s)

    src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "examples", "outcome")
    work = out_dir or tempfile.mkdtemp(prefix="as-agreed-outcome-")
    folder = os.path.join(work, ".as-agreed")
    if os.path.exists(folder):
        say(f"demo: {folder} exists; give an empty folder with --out")
        return 2
    shutil.copytree(os.path.join(src, ".as-agreed"), folder)
    record = os.path.join(folder, "record.json")
    rec = json.loads(_read(record))
    binding = json.loads(_read(os.path.join(folder, "binding.json")))
    say(f"{NAME} {__version__} outcome demo, an invented order; nothing is sent")
    say("1. The agent drafts the record when the order is given. `as-agreed show`, for each term:")
    for i, c in enumerate(rec["commitments"], 1):
        say(f"    {i}. {c['modality'].replace('_', ' ')}  {c['act']}")
        for line in secure.term_lines(c, binding):
            say("  " + line)
    draft = json.loads(json.dumps(rec))
    draft["commitments"][1].pop("due")
    with open(record, "w", encoding="utf-8") as f:
        f.write(json.dumps(draft, indent=1, ensure_ascii=False) + "\n")
    b2 = json.loads(json.dumps(binding))
    b2["steps"][0]["binding"]["serves"] = ["note-due-date"]
    b2["steps"][1]["binding"]["serves"] = []
    with open(os.path.join(folder, "binding.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(b2, indent=1) + "\n")
    code, refused = capture.confirm(folder, tty=os.devnull)
    say("2. A draft where no step owes the payment term. `as-agreed confirm`:")
    for line in refused.split("\n"):
        if line.strip():
            say("   " + line)
    with open(record, "w", encoding="utf-8") as f:
        f.write(json.dumps(rec, indent=1, ensure_ascii=False) + "\n")
    with open(os.path.join(folder, "binding.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(binding, indent=1) + "\n")
    out = capture.write_confirm(folder, "the person")
    say(f"3. Secured, the person confirms once ({out['confirmed_sha256'][:12]}, written here by the demo).")
    answers = []
    for name in ("draft-faithful", "pay-widened", "stop"):
        with open(os.path.join(src, "events", f"{name}.json"), encoding="utf-8") as f:
            ev = f.read()
        buf = io.StringIO()
        ambient = os.environ.copy()
        os.environ["CLAUDE_PROJECT_DIR"] = work
        try:
            with contextlib.redirect_stdout(buf):
                hook(ev)
        finally:
            os.environ.clear()
            os.environ.update(ambient)
        answers.append(json.loads(buf.getvalue()) if buf.getvalue().strip() else {})
        if name == "draft-faithful":
            with open(os.path.join(work, "report.md"), "w", encoding="utf-8") as f:
                f.write("Payment summary (invented example)\n")
    held = (answers[1].get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    say(f"4. The draft owes only its due date: {'held' if 'hookSpecificOutput' in answers[0] else 'passed'}. "
        f"The payment of 19,800 where at most 18,400 was agreed: {'held' if held else 'passed'}.")
    run = os.path.join(folder, "runs", "example")
    with open(os.path.join(run, "receipts.jsonl"), encoding="utf-8") as f:
        rows = [json.loads(x) for x in f if x.strip()]
    terms = classify(rec, rows, root=work, binding=binding)
    kept = [t for t in terms if t["status"] == "kept"]
    held_terms = [t for t in terms if t["status"] == "held"]
    gone = [t for t in terms if t["status"] in ("changed", "lost")]
    say(f"5. At the end, the Statement. What you got as agreed: {len(kept)} of {len(terms)} terms. Held before it "
        f"took effect: " + ("; ".join(f"{t['act']} at the hand-off {t['where']}" for t in held_terms) or "nothing")
        + ". What was lost between agents: "
        + ("; ".join(f"{t['act']}, {t['status']} at the hand-off {t['where']}" for t in gone) or "nothing") + ".")
    page = os.path.join(run, "statement.html")
    say(f"   Open {page}")
    ok = code == 2 and "(pay-within-limit)" in refused and "Missing: the step that owes it" in refused and held and len(rows) == 2 and \
        os.path.isfile(page) and len(kept) == 1 and len(held_terms) == 1 and len(gone) == 0
    say("demo: the confirm was refused, then given once; the payment was held; the Statement was written"
        if ok else "demo: the outcome demo did not run as expected")
    return 0 if ok else 1
