"""Tests for tools/build-dashboard.py: evidence-first order, evidence counts,
the 00- companion page, and the rendering fixes.

Standard library only; every test builds a throwaway repository tree.

    python3 -m unittest tools/test_build_dashboard.py -v
"""

import datetime
import importlib.util
import re
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parent / "build-dashboard.py"
# The module goes into sys.modules before exec_module: with postponed
# annotations a dataclass looks itself up there (breaks on Python 3.11).
spec = importlib.util.spec_from_file_location("build_dashboard", TOOL)
bd = importlib.util.module_from_spec(spec)
sys.modules["build_dashboard"] = bd
spec.loader.exec_module(bd)

NOW = datetime.datetime(2026, 12, 8, tzinfo=datetime.timezone.utc)

TABLE = (
    "| # | Observation | Source status | Number |\n"
    "|---|---|---|---|\n"
    "| A1 | one | `number read in full text` | 1 |\n"
    "| A2 | two | `number read in full text` | 2 |\n"
    "| A3 | three | `number from abstract only` | 3 |\n"
    "| A4 | four | `direction only` | - |\n"
    "| A5 | five | `no data found` | - |\n"
)

DECISIONS = """# Decisions

## D-001. Wrapped <bold> test. 2026-09-01

**Decision.** The programme does not **buy
wrapped bold** and keeps <script>x</script> & friends out.
"""


def make_tree(tmp: Path, briefs: dict) -> Path:
    (tmp / "evidence").mkdir()
    (tmp / "ledger").mkdir()
    (tmp / "ledger" / "DECISIONS.md").write_text(DECISIONS, encoding="utf-8")
    for name, body in briefs.items():
        (tmp / "evidence" / name).write_text(body, encoding="utf-8")
    return tmp


BRIEFS = {
    "01-marked.md": (
        "# E-01. Marked\n\n> Literature brief, 1 September 2026.\n\n"
        "ESTABLISHED a. ESTABLISHED b. CONTESTED c. SPECULATIVE d.\n\n"
        "**Correction, 2026-12-08.** Something.\n\n"
        "- **Correction, 2026-12-09:** Another.\n"
    ),
    "02-tagged.md": "# E-02. Tagged\n\n> Evidence map, 19 November 2026.\n\n" + TABLE,
    "03-plain.md": "# E-03. Plain\n\nNo markers and no table.\n",
}


def build(briefs: dict) -> str:
    with tempfile.TemporaryDirectory() as d:
        root = make_tree(Path(d), briefs)
        return bd.build_html(root, NOW)


def evidence_row(page: str, brief_no: str) -> str:
    m = re.search(
        r'<tr><td><a href="../evidence/%s-[^"]*">.*?</tr>' % brief_no, page, re.S
    )
    assert m, brief_no
    return m.group(0)


class Order(unittest.TestCase):
    def test_evidence_before_archive_and_decisions_before_archive(self):
        page = build(BRIEFS)
        for h in ("evidence-h", "decisions-h", "archive-h"):
            self.assertIn(f'id="{h}"', page)
        ev = page.index('id="evidence-h"')
        dec = page.index('id="decisions-h"')
        arc = page.index('id="archive-h"')
        self.assertLess(ev, dec)
        self.assertLess(dec, arc)
        for archived in ("lineage-h", "cal-h", "hardcore-h", "panel-h", "refuted-h"):
            self.assertLess(arc, page.index(f'id="{archived}"'), archived)
        self.assertIn("Archived programme (closed 2026-11-19, D-003)", page)

    def test_status_line_states_only_the_decided_part_of_d004(self):
        page = build(BRIEFS)
        self.assertIn('id="evidence-h"', page)
        head = page[: page.index('id="evidence-h"')]
        self.assertIn("no further predictions or simulations", head)
        self.assertIn("briefs are updated when relevant papers appear", head)
        self.assertNotIn("paused", head)
        self.assertNotIn("suspended", head)


class EvidenceCounts(unittest.TestCase):
    def test_source_status_table_shows_tag_counts(self):
        row = evidence_row(build(BRIEFS), "02")
        self.assertIn("2 read in full text", row)
        self.assertIn("1 abstract only", row)
        self.assertIn("1 direction only", row)
        self.assertIn("1 no data found", row)
        self.assertNotIn("E 0", row)
        self.assertIn("19 November 2026", row)

    def test_brief_with_no_markers_and_no_table_shows_no_counts(self):
        row = evidence_row(build(BRIEFS), "03")
        self.assertNotIn("E 0", row)
        self.assertNotIn("ev-counts", row)
        self.assertNotIn("<svg", row)

    def test_markers_still_counted(self):
        row = evidence_row(build(BRIEFS), "01")
        self.assertIn("E 2 · C 1 · S 1", row)
        self.assertIn("1 September 2026", row)

    def test_correction_notes_are_counted(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_tree(Path(d), BRIEFS)
            by_id = {e["id"]: e for e in bd.parse_evidence(root)}
        self.assertEqual(by_id["01"].get("corrections"), 2)
        self.assertEqual(by_id["02"].get("corrections"), 0)


class Companion(unittest.TestCase):
    COMPANION = {"00-questions.md": "# Questions for a treating team\n\nText.\n"}

    def test_companion_listed_first_and_not_counted(self):
        with_c = build({**self.COMPANION, **BRIEFS})
        without = build(BRIEFS)
        self.assertIn("Start here", with_c)
        self.assertIn("Questions for a treating team", with_c)
        self.assertLess(with_c.index("Start here"), with_c.index("<table"))
        # not in the table of briefs, and the brief count is unchanged
        table = with_c[with_c.index("<table"): with_c.index("</table>")]
        self.assertNotIn("Questions for a treating team", table)
        count = lambda page: re.search(
            r'stat-n">(\d+)</span><span class="stat-label">evidence briefs', page
        ).group(1)
        self.assertEqual(count(with_c), "3")
        self.assertEqual(count(without), "3")

    def test_page_builds_without_the_companion(self):
        self.assertNotIn("Start here", build(BRIEFS))


class Rendering(unittest.TestCase):
    def test_bold_is_not_left_as_asterisks_and_html_is_escaped(self):
        page = build(BRIEFS)
        self.assertNotIn("**", page)
        self.assertIn("wrapped bold", page)
        self.assertNotIn("<script>x", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&amp;", page)

    def test_vote_in_votes_txt_is_not_listed_twice(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_tree(Path(d), BRIEFS)
            run = root / "pipeline" / "reviews" / "C-001-x" / "20260901T000000Z"
            run.mkdir(parents=True)
            (run / "vote-a.md").write_text(
                "> Reviewer: `m/a` · lab zai\n> 2026-09-01T00:00:00+00:00\n\n"
                "VERDICT: NONE\n", encoding="utf-8")
            (run / "votes.txt").write_text(
                "m/a   VERDICT: NONE\nm/b   VOTE FAILED TO RUN VERDICT: VOTE FAILED TO RUN\n",
                encoding="utf-8")
            rows, _ = bd.parse_panel_runs(root)
        models = sorted(r["model"] for r in rows)
        self.assertEqual(models, ["m/a", "m/b"])


if __name__ == "__main__":
    unittest.main()
