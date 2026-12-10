"""Discover-mode deny: the marks, the mode, the deny reason (round 3 debug)."""
import json, os, sys

sys.path.insert(0, "tests")
sys.path.insert(0, "src")
import test_amend_loop as tal

print("marks in env:", {k: os.environ.get(k) for k in
                        ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS")})
case = tal.OneDecisionOnce("test_ask_amend_allow_band_recompute_no_second_question")
case.setUp()
try:
    tal.capture.write_confirm(str(case.folder), "tester")
    tal.band.write_run(str(case.dir), "s1", tal.hold_rows())
    print("held:", case.band()["held"])
    case.amend()
    print("record after amend, binding hash:", json.loads(case.case_record()).get("binding_sha256", "")[:12]
          if hasattr(case, "case_record") else "n/a")
    out = case.call(tal.pre_event(".as-agreed/binding.json", json.dumps(tal.binding(("rows",)))))
    out = out or {}
    print("answer:", json.dumps(out)[:500])
    from as_agreed import mode as m
    print("mode file:", m.read(case.folder))
finally:
    case.tearDown()
