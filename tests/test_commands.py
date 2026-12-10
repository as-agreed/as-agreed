"""The plugin's two typed commands, /as-agreed:help and /as-agreed:update (ASAG-431).

A newcomer typed "as-agreed update" and Claude Code said no such command exists. These tests hold the two command
files to one source each: the help carries every command (each plugin skill) and the library's own mode help word for word; the update
steps carry the library's own two update lines (src/as_agreed/version.py), the restart, and how to turn on
auto-update, which is off by default for a third-party marketplace. Neither file asks for a network call of ours.
"""
import os
import re
import unittest

from as_agreed import mode, version

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SKILLS = os.path.join(ROOT, "skills")  # each plugin skill is a typed command: skills/help/SKILL.md is /as-agreed:help


def _read(name: str) -> str:
    with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as f:
        return f.read()


def _front(text: str) -> dict:
    """The command file's frontmatter, as Claude Code reads it: `key: value` lines between two `---` lines."""
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if m is None:
        return {}
    return dict(line.split(": ", 1) for line in m.group(1).splitlines() if ": " in line)


def _shown(text: str) -> str:
    """What the person reads: the block between the two ``` lines the command tells the agent to print unchanged."""
    m = re.search(r"\n```text\n(.*?)\n```\n", text, re.S)
    return m.group(1) if m else ""


class TheHelpCommand(unittest.TestCase):
    def setUp(self):
        self.text = _read("help")
        self.shown = _shown(self.text)

    def test_it_has_a_name_and_a_description_for_the_slash_menu(self):
        self.assertEqual(_front(self.text).get("name"), "help")
        self.assertTrue(_front(self.text).get("description"))

    def test_it_names_every_command_file_of_the_plugin(self):
        for name in sorted(os.listdir(SKILLS)):
            if os.path.isfile(os.path.join(SKILLS, name, "SKILL.md")):
                self.assertIn(f"/as-agreed:{name}", self.shown, name)

    def test_it_carries_the_mode_help_of_the_library_word_for_word(self):
        for line in mode.HELP:
            self.assertIn(line.strip(), self.shown)

    def test_it_names_the_two_buttons(self):
        self.assertIn("mode word on the left", self.shown)
        self.assertIn("Board ↗", self.shown)

    def test_it_fits_one_screen(self):
        self.assertLessEqual(len(self.shown.splitlines()), 24)

    def test_the_agent_prints_it_and_runs_nothing(self):
        self.assertIn("run no tool", self.text.lower())


class TheUpdateCommand(unittest.TestCase):
    def setUp(self):
        self.text = _read("update")
        self.shown = _shown(self.text)

    def test_it_has_a_name_and_a_description_for_the_slash_menu(self):
        self.assertEqual(_front(self.text).get("name"), "update")
        self.assertTrue(_front(self.text).get("description"))

    def test_it_gives_the_two_documented_update_lines(self):
        self.assertIn(version.PLUGIN_COMMAND, self.shown)
        self.assertIn(version.DEFAULT_COMMAND, self.shown)

    def test_the_plugin_update_comes_before_the_restart(self):
        self.assertLess(self.shown.index(version.PLUGIN_COMMAND), self.shown.index("open a new session"))

    def test_it_says_how_to_turn_on_auto_update(self):
        self.assertIn("auto-update", self.shown)
        self.assertIn("off by default", self.shown)

    def test_the_menu_label_is_the_one_claude_code_shows(self):
        """ASAG-443 item 5 (Tester, walk of the 0.4.0 cut): the skill said "Enable auto-update" where Claude
        Code's plugin menu says "Turn on auto-update", so the person could not find the words to type."""
        self.assertIn("choose Turn on auto-update", self.shown)
        self.assertNotIn("Enable auto-update", self.shown)

    def test_it_says_how_to_check_the_version_after(self):
        self.assertIn("as-agreed --version", self.shown)

    def test_the_agent_runs_the_update_only_on_the_persons_yes(self):
        self.assertIn("only if the person says yes", self.text)


class TheReadmeAndTheUpdateCommandAgree(unittest.TestCase):
    def test_the_readme_updating_section_names_the_command(self):
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        section = readme.split("## Updating", 1)[1].split("\n## ", 1)[0]
        self.assertIn("/as-agreed:update", section)


if __name__ == "__main__":
    unittest.main()


class TheHookLinesSayAsAgreedIsWorking(unittest.TestCase):
    """While a hook of ours runs, Claude Code shows its statusMessage: the person sees As-Agreed at work at every
    prompt and every step, not a silent plugin (ASAG-431, PonyTail's hooks/claude-codex-hooks.json pattern)."""

    def test_every_hook_entry_carries_a_status_message_that_names_as_agreed(self):
        import json
        with open(os.path.join(ROOT, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        entries = [h for groups in hooks.values() for g in groups for h in g["hooks"]]
        self.assertTrue(entries)
        for h in entries:
            self.assertTrue(h.get("statusMessage", "").startswith("As-Agreed"), h["command"])


class TheUpdateStepsRefreshTheMarketplaceFirst(unittest.TestCase):
    """The Tester's walk (ASAG-430): `claude plugin update as-agreed` alone answers "already at the latest
    version", exits 0 and updates nothing — the marketplace's local copy is never refreshed. Every place that
    names the plugin update names `claude plugin marketplace update as-agreed` before it (ASAG-434)."""

    def setUp(self):
        self.shown = _shown(_read("update"))
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
            readme = f.read()
        self.readme_section = readme.split("## Updating", 1)[1].split("\n## ", 1)[0]

    def test_the_marketplace_command_is_a_constant_of_the_library(self):
        self.assertEqual(version.MARKETPLACE_COMMAND, "claude plugin marketplace update as-agreed")

    def test_the_readme_refreshes_the_marketplace_before_the_plugin_update(self):
        self.assertIn(version.MARKETPLACE_COMMAND, self.readme_section)
        self.assertLess(self.readme_section.index(version.MARKETPLACE_COMMAND),
                        self.readme_section.index(version.PLUGIN_COMMAND))

    def test_the_update_command_refreshes_the_marketplace_before_the_plugin_update(self):
        self.assertIn(version.MARKETPLACE_COMMAND, self.shown)
        self.assertLess(self.shown.index(version.MARKETPLACE_COMMAND),
                        self.shown.index(version.PLUGIN_COMMAND))

    def test_the_update_hint_names_the_marketplace_before_the_plugin_update(self):
        line = version.hint("0.3.7", {"latest": "0.3.8", "checked_at": "2026-12-10"})
        self.assertLess(line.index(version.MARKETPLACE_COMMAND), line.index(version.PLUGIN_COMMAND))

    def test_the_align_line_names_the_marketplace_before_the_plugin_update(self):
        line = version.align_line("0.3.8", "0.3.7")
        self.assertLess(line.index(version.MARKETPLACE_COMMAND), line.index(version.PLUGIN_COMMAND))
