"""ASAG-400: the update path names the command that works, in the README, the 0.3.9 changelog entry and the hint.

Yuri ran `/plugin update as-agreed` in Claude Code on 2026-12-04 and nothing happened. The command that works is
`claude plugin update as-agreed` in a terminal, then a restart. These tests read the three surfaces a person
updates from and refuse the line that does nothing.
"""
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "src"))

OLD_COMMAND = "/plugin update as-agreed"
NEW_COMMAND = "claude plugin update as-agreed"


def readme_text() -> str:
    return (REPO / "README.md").read_text(encoding="utf-8")


def changelog_head() -> str:
    """The CHANGELOG down to the first released section heading (## 0.3.8), i.e. the 0.3.9 entry."""
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    marker = "## 0.3.8"
    cut = text.find(marker)
    return text[:cut] if cut != -1 else text


class TestReadmeUpdating(unittest.TestCase):
    def test_readme_names_no_chat_command(self):
        self.assertNotIn(OLD_COMMAND, readme_text())

    def test_readme_names_the_terminal_command_and_the_restart(self):
        text = readme_text()
        self.assertIn(NEW_COMMAND, text)
        updating = text.split("## Updating", 1)[1]
        self.assertIn("In a terminal", updating)
        self.assertIn("new session", updating)


class TestChangelog039(unittest.TestCase):
    def test_entry_names_the_terminal_command(self):
        self.assertIn(NEW_COMMAND, changelog_head())

    def test_entry_corrects_the_old_line(self):
        """One line in the 0.3.9 entry corrects the old chat command for earlier entries."""
        head = changelog_head()
        self.assertIn(NEW_COMMAND, head)
        self.assertIn("did nothing", head)

    def test_entry_keeps_no_bare_chat_command_in_its_update_steps(self):
        head = changelog_head()
        self.assertNotIn(f"In Claude Code: `{OLD_COMMAND}`", head)


class TestVersionHint(unittest.TestCase):
    def test_hint_constant_names_the_terminal_plugin_command(self):
        from as_agreed import version

        self.assertEqual(getattr(version, "PLUGIN_COMMAND", ""), NEW_COMMAND)
        self.assertNotIn(OLD_COMMAND, version.DEFAULT_COMMAND)


if __name__ == "__main__":
    unittest.main()
