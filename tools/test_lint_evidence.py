"""Tests for lint-evidence.py. Standard library only.

Run from the repo root:  python3 -m unittest tools/test_lint_evidence.py
"""

import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("lint_evidence", HERE / "lint-evidence.py")
le = importlib.util.module_from_spec(_spec)
sys.modules["lint_evidence"] = le
_spec.loader.exec_module(le)

README_OK = """# Evidence

| Brief | Title | Feeds |
|---|---|---|
| [E-01](01-first.md) | First | x |
| [E-02](02-second.md) | Second | y |
"""

TABLE_HEAD = (
    "| # | Observation | Source status | Number |\n"
    "|---|---|---|---|\n"
)


def make_repo(tmp: Path, readme: str = README_OK, briefs=None) -> Path:
    ev = tmp / "evidence"
    ev.mkdir()
    (ev / "README.md").write_text(readme, encoding="utf-8")
    if briefs is None:
        briefs = {"01-first.md": "# One\n", "02-second.md": "# Two\n"}
    for name, body in briefs.items():
        (ev / name).write_text(body, encoding="utf-8")
    return tmp


class Lint(unittest.TestCase):
    def run_lint(self, readme=README_OK, briefs=None):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d), readme, briefs)
            return le.lint(root)

    def test_clean_repo_passes(self):
        self.assertEqual(self.run_lint(), [])

    # Check 1
    def test_brief_missing_from_index_fails(self):
        errors = self.run_lint(briefs={"01-first.md": "x\n", "02-second.md": "x\n",
                                       "07-extra.md": "x\n"})
        self.assertEqual(len(errors), 1)
        self.assertIn("07-extra.md", errors[0])

    def test_link_outside_a_table_row_does_not_count(self):
        readme = README_OK + "\nSee also [E-07](07-extra.md).\n"
        errors = self.run_lint(readme=readme, briefs={
            "01-first.md": "x\n", "02-second.md": "x\n", "07-extra.md": "x\n"})
        self.assertEqual(len(errors), 1)

    # Check 2
    def test_valid_status_tags_pass(self):
        body = TABLE_HEAD + "".join(
            f"| A{n} | obs | `{t}` | n |\n" for n, t in enumerate(le.STATUS_TAGS))
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    def test_missing_tag_fails_with_line_number(self):
        body = TABLE_HEAD + "| A1 | obs | `direction only` | n |\n| A2 | obs |  | n |\n"
        errors = self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"})
        self.assertEqual(len(errors), 1)
        self.assertIn("01-first.md:4:", errors[0])

    def test_unknown_or_double_tag_fails(self):
        body = (TABLE_HEAD + "| A1 | obs | `number from memory` | n |\n"
                "| A2 | obs | `direction only` `no data found` | n |\n"
                "| A3 | obs | direction only | n |\n")
        errors = self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"})
        self.assertEqual(len(errors), 3)

    def test_pipe_inside_backticks_is_not_a_cell_separator(self):
        body = TABLE_HEAD + "| A1 | uses `a | b` here | `no data found` | n |\n"
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    def test_stray_pipe_is_reported_not_misread(self):
        body = TABLE_HEAD + "| A1 | a | b | `direction only` | n |\n"
        errors = self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"})
        self.assertEqual(len(errors), 1)
        self.assertIn("cells", errors[0])

    def test_table_without_status_column_is_ignored(self):
        body = "| a | b |\n|---|---|\n| 1 | 2 |\n"
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    def test_table_in_code_fence_is_ignored(self):
        body = "```\n" + TABLE_HEAD + "| A1 | obs | nothing | n |\n```\n"
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    # Check 3
    def test_valid_corrections_pass(self):
        body = ("**Correction, 2026-11-23.** text\n"
                "> **Correction, 2026-11-19 (E-11, row B10).** text\n"
                "   - **Correction, 2026-11-23 (E-12):** text\n"
                "**Correction, 2026-11-19: stronger than the data.**\n")
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    def test_correction_without_date_fails(self):
        body = "ok\n**Correction, undated.** text\n"
        errors = self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"})
        self.assertEqual(len(errors), 1)
        self.assertIn("01-first.md:2:", errors[0])

    def test_correction_with_impossible_date_fails(self):
        body = "**Correction, 2026-13-45.** text\n"
        errors = self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"})
        self.assertEqual(len(errors), 1)
        self.assertIn("calendar", errors[0])

    def test_correction_in_prose_is_not_a_paragraph_start(self):
        body = "As the **Correction, below** says, nothing.\n"
        self.assertEqual(self.run_lint(briefs={"01-first.md": body, "02-second.md": "x\n"}), [])

    # CLI
    def test_main_exit_codes(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_repo(Path(d))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(le.main(["--root", str(root)]), 0)
                (root / "evidence" / "01-first.md").write_text(
                    TABLE_HEAD + "| A1 | obs | | n |\n", encoding="utf-8")
                self.assertEqual(le.main(["--root", str(root)]), 1)


if __name__ == "__main__":
    unittest.main()
