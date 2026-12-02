"""Three one-line text fixes found by the pilot drawings (ASAG-172, for ASAG-196): the word list frees "cascade" as
the research question's name, `conformance --help` says which adapters ship, and `hook --help` gives its exit code."""
import contextlib
import io
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))


def help_of(*argv):
    from as_agreed.__main__ import main
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.suppress(SystemExit):
        main(list(argv) + ["--help"])
    return " ".join(out.getvalue().split())


class TextFixes(unittest.TestCase):
    def test_cascade_is_not_banned_but_cascading_failure_is(self):
        text = (ROOT / "docs" / "WORDLIST.md").read_text(encoding="utf-8")
        banned = [w.strip() for ln in text.splitlines() if ln.startswith("Banned: ")
                  for w in ln[len("Banned: "):].split(",")]
        self.assertNotIn("cascade", banned)
        self.assertNotIn("cascading", banned)
        self.assertIn("cascading failure", banned)
        self.assertRegex(text, r'"Cascade" is the programme\'s name, lineage and research question')

    def test_conformance_help_says_the_adapters_ship(self):
        text = help_of("conformance")
        self.assertNotIn("when their adapters land", text)
        self.assertIn("langgraph", text)
        self.assertIn("tests/test_adapter_temporal.py", text)

    def test_hook_help_gives_its_exit_code(self):
        text = help_of("hook")
        self.assertTrue(re.search(r"exits 0 when it stops a call", text), text)
        self.assertIn("permissionDecision", text)

    def test_the_changelog_names_the_three(self):
        top = next(x for x in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## ")
                   if x.startswith("0.2.4"))  # 0.2.4 ships inside 0.3.1, so its entry is not the top one
        for needle in ("WORDLIST.md", "conformance --help", "hook --help"):
            self.assertIn(needle, top)


if __name__ == "__main__":
    unittest.main()
