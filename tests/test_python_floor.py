"""The Python floor is 3.10 (ASAG-487, decided 2026-12-16): the LangGraph and Temporal extras publish
for Python 3.10 and later only, so the package asks for 3.10 or later everywhere packaging and CI read it.
This test pins the places a floor can silently drift apart — pyproject's requires-python and classifiers,
and the CI matrix — so a floor change that misses one of them fails here first."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def project_field(name):
    """One `key = "value"` line of [project], read by hand as the suite's floor has no tomllib."""
    text = (ROOT / "pyproject.toml").read_text()
    m = re.search(rf'^{name}\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else ""


class ThePythonFloor(unittest.TestCase):
    def test_requires_python_is_the_floor(self):
        self.assertEqual(project_field("requires-python"), ">=3.10")

    def test_classifiers_name_the_floor_and_the_current(self):
        text = (ROOT / "pyproject.toml").read_text()
        self.assertIn('"Programming Language :: Python :: 3.10"', text)
        self.assertIn('"Programming Language :: Python :: 3.14"', text)
        self.assertNotIn('"Programming Language :: Python :: 3.9"', text)

    def test_ci_matrix_runs_the_floor_and_the_current(self):
        text = (ROOT / ".github" / "workflows" / "tests.yml").read_text()
        self.assertIn('"3.10"', text)
        self.assertNotIn('"3.9"', text)


if __name__ == "__main__":
    unittest.main()
