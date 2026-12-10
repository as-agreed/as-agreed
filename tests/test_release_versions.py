"""0.4.0 plan item 7: a kit whose plugin version differs from the package version is refused.

Claude Code hands a user a new copy of the plugin only when `version` in `.claude-plugin/plugin.json` changes
(code.claude.com plugins docs, read 2026-12-10). A release that bumps the package but not the plugin leaves every
plugin user on the old copy with nothing on screen to say so (ASAG-421: installed 0.3.8, released 0.3.9). This test
runs as part of the release gate's test step, so a mismatched kit fails the gate.

Every place that states the version must state the same one: pyproject.toml, `__version__`, plugin.json and
CITATION.cff. The marketplace entry must not set its own version: when both set it, plugin.json wins silently and
the two drift (same docs). The CHANGELOG's first heading names the same version, or reads "batch, not released".
"""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _one(pattern, text, where):
    m = re.search(pattern, text, re.M)
    if not m:
        raise AssertionError(f"no version found in {where}")
    return m.group(1)


def versions(root=ROOT):
    """Every version the kit states, by the file that states it."""
    plugin = json.loads((root / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
    return {
        "pyproject.toml": _one(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"),
                               "pyproject.toml"),
        "src/as_agreed/__init__.py": _one(r'^__version__\s*=\s*["\']([^"\']+)["\']',
                                          (root / "src" / "as_agreed" / "__init__.py").read_text(encoding="utf-8"),
                                          "__init__.py"),
        ".claude-plugin/plugin.json": plugin.get("version", ""),
        "CITATION.cff": _one(r'^version:\s*"?([^"\s]+)"?', (root / "CITATION.cff").read_text(encoding="utf-8"),
                             "CITATION.cff"),
    }


class ReleaseVersions(unittest.TestCase):
    def test_every_surface_states_the_package_version(self):
        found = versions()
        package = found["pyproject.toml"]
        wrong = {k: v for k, v in found.items() if v != package}
        self.assertEqual(wrong, {}, f"the package is {package}; these files state another version: {wrong}")

    def test_plugin_json_sets_a_version(self):
        # Without `version`, Claude Code keys the copy on the commit, and a release reads as no change at all.
        self.assertTrue(versions()[".claude-plugin/plugin.json"], "plugin.json has no version")

    def test_marketplace_entry_sets_no_second_version(self):
        market = json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
        package = versions()["pyproject.toml"]
        for entry in market.get("plugins", []):
            if "version" in entry:
                self.assertEqual(entry["version"], package,
                                 f"marketplace entry {entry.get('name')} states {entry['version']}, package {package}")

    def test_changelog_first_heading_is_this_version_or_unreleased(self):
        text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        first = _one(r"^## (.+)$", text, "CHANGELOG.md")
        package = versions()["pyproject.toml"]
        self.assertTrue(first.startswith(package + ",") or first == package or "not released" in first,
                        f"CHANGELOG's first heading '{first}' names neither {package} nor an unreleased batch")


if __name__ == "__main__":
    unittest.main()
