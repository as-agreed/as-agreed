"""python3 -m as_agreed {reconcile,statement,import,demo,example,conformance,hook,band,show,confirm,screen,mode} and the ledger's own {run,register,check,report,flow}.

`run`, `register`, `check`, `report` and `flow` are today's command line, delegated unchanged to
`as_agreed.ledger`. `reconcile <folder>` is the SDK's folder run: every link checked against the
registered as-agreed record, numeric file order, the README's recommended selection. `import langfuse|langsmith|otlp
<export>... <out_folder>` writes one stage folder per trace of a Langfuse, LangSmith or OpenTelemetry export, for
`reconcile` (SPEC §8.2 to §8.4). `statement <folder> --irreversible|--reversible` is the 0.2.0 folder run: the
local Hold over the commit stage, read against `commitments.json`, and the Statement page (`as_agreed/statement.py`).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import List, Optional

from . import NAME, __version__

LEDGER_COMMANDS = ("run", "register", "check", "report", "flow")


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] in LEDGER_COMMANDS:
        from . import ledger
        sys.argv = [f"{NAME}"] + argv
        try:
            ledger.main()
        except SystemExit as e:
            return int(e.code or 0)
        return 0
    ap = argparse.ArgumentParser(prog=NAME, description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"{NAME} {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rc = sub.add_parser("reconcile", help="check every stage file of a folder against the registered as-agreed record")
    rc.add_argument("folder")
    rc.add_argument("--fail-on", default="danger,dropped_must", help="for claims: any of danger,dropped_must,changed,dropped")
    rc.add_argument("--on-undecided", default=None, choices=("hold", "record"),
                    help="at the commit, a binding commitment no tier could decide: hold (default) or record")
    rc.add_argument("--min-words", type=int, default=3)
    rc.add_argument("--retries", type=int, default=0, help="reflective retries at the commit (0 to 3)")
    rc.add_argument("--out", default=None, help="where ledger.jsonl, counts.csv and flow.svg go (default <folder>/as-agreed)")
    rc.add_argument("--title", default="")
    rc.add_argument("--baseline-minutes", type=float, default=None,
                    help="your minutes of review per run of this kind; the flag then states the review time returned")
    map_flags = ((("--values",), "put the agreed and arrived values on flow.svg (that file is then not for sending)"),
                 (("--expand-claims",), "draw one ribbon per claim on flow.svg instead of one grey band per link"))
    for names, text in map_flags:
        rc.add_argument(*names, action="store_true", help=text)
    st = sub.add_parser("statement", help="the local Hold and the Statement page for a folder's commit stage, read "
                                          "against commitments.json; the prose is never cut into claims. Exit 0 "
                                          "lets the effect go ahead; any other exit stops it (1: the Hold stops it, "
                                          "or the record or stage could not be read; 2: a usage error)")
    st.add_argument("folder")
    effect = st.add_mutually_exclusive_group(required=True)
    effect.add_argument("--irreversible", action="store_true", help="the effect after this hand-off cannot be undone")
    effect.add_argument("--reversible", action="store_true", help="the effect after this hand-off can be undone")
    st.add_argument("--out", default=None, help="where the page goes (default <folder>/as-agreed/statement.html)")
    st.add_argument("--root", default=None, help="the folder evidence pointers and the record's checks are read under")
    im = sub.add_parser("import", help="write a trace export as stage folders that reconcile reads (SPEC §8.2 to §8.4)")
    fmt = im.add_subparsers(dest="format", required=True)
    from .importers import langfuse, langsmith, otlp
    importers = {"langfuse": (langfuse, "a Langfuse observation export: an API page or a blob-storage file"),
                 "langsmith": (langsmith, "LangSmith runs: JSON or JSON Lines run objects (SDK or API), or CSV"),
                 "otlp": (otlp, "an OpenTelemetry span file: OTLP JSON or JSON Lines TracesData")}
    for kind, (module, text) in importers.items():
        module.add_arguments(fmt.add_parser(kind, help=text))
    dm = sub.add_parser("demo", help="the planted-failure demo: a change that passes every schema check and is held before the commit")
    dm.add_argument("--fixture", choices=("done", "widened", "dropped"), default="done",
                    help="done (the default): an invoice reported done without its agreed due date; widened and "
                         "dropped: an invoice paid over its limit, or without a check the order named")
    dm.add_argument("--no-retry", action="store_true")
    dm.add_argument("--out", default=None)
    dm.add_argument("--verbose", action="store_true", help="the full printout of every link, verdict and count, "
                    "with its code (1 when the step was held)")
    dm.add_argument("--capture", action="store_true",
                    help="the capture demo: an invented record, its marks before the confirm, and the hook after it")
    dm.add_argument("--outcome", action="store_true",
                    help="the 0.3.0 demo: terms secured and confirmed once, a receipt per hand-off, and the Statement's "
                         "outcome view (keeps its folder; --out names it)")
    for names, text in map_flags:
        dm.add_argument(*names, action="store_true", help=text)
    from .example import EXAMPLES
    ex = sub.add_parser("example", help="copy an example the wheel carries into a new or empty folder: an example task "
                                        "(invoice, refund, booking) or plugin-hold, each a confirmed "
                                        "record, its binding and planted calls (see as_agreed/example.py)")
    ex.add_argument("name", choices=EXAMPLES)
    ex.add_argument("dir", nargs="?", default=None, help="a new folder (its parent must exist) or an empty one; "
                                                          "default: a folder named after the example, here")
    sub.add_parser("hook", help="the agent plugin's check: a Claude Code PreToolUse event on stdin, checked against "
                                "record.json and binding.json in .as-agreed/, or in the folder AS_AGREED_RECORD or a "
                                ".as-agreed-record pointer names (see as_agreed/hook.py and as_agreed/locate.py)",
                   description="It exits 0 when it stops a call: the stop is the JSON on stdout, with "
                               "permissionDecision deny. It exits 2 only when it cannot find the record or check the call. "
                               "as-agreed statement differs: there any exit other than 0 stops the effect.")
    bd = sub.add_parser("band", help="the band's labels for a run's ledger.jsonl, as JSON; with --board, its Board page "
                                     "(see as_agreed/band.py)")
    bd.add_argument("ledger")
    bd.add_argument("--board", default=None, help="write the Board page, one HTML file that loads nothing, here")
    bd.add_argument("--board-temp", action="store_true",
                    help="the Board button's call: read the ledger only as a regular file, never through a link, write "
                         "the page to a new private temporary file and give its path in the JSON as `board`")
    bd.add_argument("--check-root", default=None,
                    help="replay the ledger first (band.replay): each criterion with a record check is re-measured "
                         "on the disk under this folder, exact letter case (ASAG-427)")
    bd.add_argument("--disk-facts", default=None,
                    help="with the replay: a JSON file of {source, paths: {path: bool}} — what the disk held when "
                         "the obligee verified it, for a ledger whose disk is gone (ASAG-427)")
    brd = sub.add_parser("board", help="the receipt page people forward (ASAG-428), from a run's close: the local "
                                       "page with the values hidden, and with --share the copy a person forwards")
    brd.add_argument("ledger")
    brd.add_argument("--out", default=None, help="the local page here (default: receipt.html in the run folder)")
    brd.add_argument("--share", default=None, help="write the share copy here: every value its sender did not "
                                                   "choose is left out of the file")
    brd.add_argument("--show", default=None, help="with --share: all, or comma-separated term names whose values "
                                                  "the copy holds")
    brd.add_argument("--card", default=None, help="write the 1200x630 share image's source here (the PNG waits "
                                                  "for a screenshot)")
    sh = sub.add_parser("show", help="each term of the record with its value, the person's words (`said`) and its "
                                     "marks, before the person confirms (see as_agreed/capture.py)")
    sh.add_argument("folder", nargs="?", default=None, help="the folder that holds record.json, or its parent; "
                                                             "default: the record the hook finds from here")
    co = sub.add_parser("confirm", help="the person's one step, in their own terminal: show the record, read the name "
                                        "from the terminal (never stdin) and write confirmed_by, confirmed_at and the "
                                        "two hashes")
    co.add_argument("folder", nargs="?", default=None, help="as for show")
    sc = sub.add_parser("screen", help="hold an outgoing text to the record of what was agreed: each line that "
                                       "states a duty or a value not in the record is listed (ASAG-413; "
                                       "as_agreed/promise_screen.py). Exit 0 clean, 1 when a line is listed, 2 cannot read")
    sc.add_argument("text")
    sc.add_argument("--record", required=True, help="the record of what was agreed: an As-Agreed "
                                                    "record.json, or the register of permitted promises")
    sc.add_argument("--json", action="store_true", help="the full report as JSON instead of one line per hit")
    md = sub.add_parser("mode", help="the hook's mode for the record found from here: no word prints it and the three "
                                     "choices; proactive, ask or watch (the default) sets it (see as_agreed/mode.py)")
    md.add_argument("word", nargs="?", default=None, help="proactive, ask or watch")
    md.add_argument("--next", action="store_true", help="the band's click: the next mode, proactive, ask, watch")
    md.add_argument("--stage", action="store_true", help="for the band's idle line: none, received, drafted or "
                                                         "recorded (as_agreed/mode.py `stage`)")
    md.add_argument("--json", action="store_true", help="with --stage: {\"stage\", \"update\"} as JSON — the stage "
                                                        "and the align line that names a second copy at another "
                                                        "version (as_agreed/mode.py `stage_state`)")
    md.add_argument("--project", default=None, help="the folder to find the record from; default: here")
    cf = sub.add_parser("conformance", help="run the suite of SPEC §10 against an adapter registered by name (default: plain)")
    cf.add_argument("adapter", nargs="?", default="plain", help="plain, or langgraph where langgraph is installed; the Temporal adapter ships too, and its suite runs from tests/test_adapter_temporal.py on a Temporal test server")
    cf.add_argument("--only", default="", help="comma-separated sentence ids")
    a = ap.parse_args(argv)
    if a.cmd == "reconcile":
        from .errors import AsAgreedError
        from .importers.stages import run_folder
        from .ledger import parse_fail_on as ledger_fail_on
        try:
            code = run_folder(a.folder, fail_on=ledger_fail_on(a.fail_on), on_undecided=a.on_undecided,
                              min_words=a.min_words, out_dir=a.out, retries=a.retries, title=a.title,
                              baseline_minutes=a.baseline_minutes)
            if a.values or a.expand_claims:  # the run's files stand; only its map is drawn again, as asked
                from .report import redraw
                out = a.out or os.path.join(a.folder, "as-agreed")
                redraw(os.path.join(out, "ledger.jsonl"), os.path.join(out, "flow.svg"), title=a.title or
                       f"Where did the commitments go? {os.path.basename(a.folder)}", values=a.values,
                       expand_claims=a.expand_claims)
            return code
        except (AsAgreedError, ValueError, json.JSONDecodeError) as e:
            # SPEC §6: a bad argument or a bad input is code 2 (1 is only a standing hold); one line, no traceback;
            # an error that carries its own code keeps it, the others are usage errors
            print(f"{NAME}: {' '.join(str(e).split())}", file=sys.stderr)
            return int(getattr(e, "code", 2))
    if a.cmd == "statement":
        from .statement import run_folder as statement_folder
        try:
            code, lines = statement_folder(a.folder, irreversible=a.irreversible, out=a.out, root=a.root)
        except (ValueError, OSError) as e:  # SPEC §6: a bad input is code 2, one line, no traceback
            print(f"{NAME}: {' '.join(str(e).split())}", file=sys.stderr)
            return 2
        print("\n".join(lines))
        return code
    if a.cmd == "import":
        try:
            return importers[a.format][0].run_cli(a)
        except (ValueError, OSError) as e:  # SPEC §6: a bad input is code 2, one line, no traceback
            print(f"{NAME}: {' '.join(str(e).split())}", file=sys.stderr)
            return 2
    if a.cmd == "demo" and a.outcome:
        from .demo import run_outcome_demo, STAR
        code = run_outcome_demo(a.out)
        print(STAR)  # the demo's last console line (ASAG-503); never in a run's own output, the hooks or the band
        return code
    if a.cmd == "demo" and a.capture:
        from .demo import run_capture_demo, STAR
        code = run_capture_demo()
        print(STAR)
        return code
    if a.cmd == "demo":
        from .demo import run_demo, STAR
        if a.verbose and not (a.values or a.expand_claims):
            code = run_demo(a.fixture, retry=not a.no_retry, out_dir=a.out)
        elif not (a.values or a.expand_claims):
            from .demo import run_short
            code = run_short(a.fixture, retry=not a.no_retry, out_dir=a.out)
        else:
            import tempfile  # not imported at module level; `os` is, and a local import here shadows it
            from .demo import FIXTURES
            from .report import redraw
            out = a.out or tempfile.mkdtemp(prefix="as-agreed-demo-")
            code = run_demo(a.fixture, retry=not a.no_retry, out_dir=out)
            redraw(os.path.join(out, "ledger.jsonl"), os.path.join(out, "flow.svg"),
                   title=f"Where did the commitments go? {FIXTURES[a.fixture]}", values=a.values, expand_claims=a.expand_claims)
        print(STAR)
        return code
    if a.cmd == "example":
        from .example import copy
        code, text = copy(a.name, a.dir or a.name)
        print(text if code == 0 else f"{NAME}: {text}", file=sys.stdout if code == 0 else sys.stderr)
        return code
    if a.cmd == "hook":
        from .hook import main as hook
        return hook(sys.stdin.read())
    if a.cmd == "band":
        from .band import main as band
        return band(a.ledger, a.board, a.board_temp, check_root=a.check_root, disk_facts=a.disk_facts)
    if a.cmd == "board":
        from .band import board_main
        return board_main(a.ledger, out=a.out, share=a.share, card=a.card, show=a.show)
    if a.cmd in ("show", "confirm"):
        from . import capture
        code, text = (capture.show if a.cmd == "show" else capture.confirm)(a.folder)
        print(text if code == 0 else f"{NAME} {text}", file=sys.stdout if code == 0 else sys.stderr)
        return code
    if a.cmd == "screen":
        from .promise_screen import main as screen_main
        return screen_main([a.text, "--record", a.record] + (["--json"] if a.json else []))
    if a.cmd == "mode":
        from .mode import cli as mode_cli, stage, stage_state
        if a.stage:
            print(json.dumps(stage_state(a.project or os.getcwd()), ensure_ascii=False) if a.json
                  else stage(a.project or os.getcwd()))
            return 0
        code, text = mode_cli(a.word, a.next, a.project)
        print(text if code == 0 else f"{NAME}: {text}", file=sys.stdout if code == 0 else sys.stderr)
        return code
    if a.cmd == "conformance":
        from .conformance import run_suite, load_factory
        results = run_suite(load_factory(a.adapter), only=[s for s in a.only.split(",") if s.strip()] or None)
        failed = [r for r in results if r.status == "fail"]
        for r in results:
            print(f"{r.id:<4} {r.status:<5} {r.message}")
        print(f"\n{sum(1 for r in results if r.status == 'pass')} of {len(results)} pass, "
              f"{sum(1 for r in results if r.status == 'skip')} skipped (named above), {len(failed)} failed")
        return 1 if failed else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
