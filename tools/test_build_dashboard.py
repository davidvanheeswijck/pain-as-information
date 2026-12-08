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

## D-003. Close the original hard core. 2026-11-19

**Decision.** Closed.

## D-004. Keep it open. 2026-11-21

**Decision.** Open.
"""

INDEX = """# Evidence base

| Brief | Subject | Bears on |
|---|---|---|
| [E-01](01-marked.md) | What the marked brief covers | x |
| [E-02](02-tagged.md) | What the tagged brief covers | x |
"""


def make_tree(tmp: Path, briefs: dict) -> Path:
    (tmp / "evidence").mkdir()
    (tmp / "ledger").mkdir()
    (tmp / "ledger" / "DECISIONS.md").write_text(DECISIONS, encoding="utf-8")
    (tmp / "evidence" / "README.md").write_text(INDEX, encoding="utf-8")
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
    "04-retracted.md": (
        "# E-04. Retracted\n\n> Prepared 1 September 2026.\n\n"
        "> ### Retraction and re-verification, 2026-09-01. Resolved.\n"
    ),
    "05-badtable.md": (
        "# E-05. Bad table\n\n"
        "| # | Source status |\n|---|---|\n| A1 | not a tag |\n"
    ),
}


def build(briefs: dict) -> str:
    with tempfile.TemporaryDirectory() as d:
        root = make_tree(Path(d), briefs)
        return bd.build_html(root, NOW)


def evidence_row(page: str, brief_no: str) -> str:
    for row in re.findall(r"<tr>.*?</tr>", page, re.S):
        if f'<span class="ev-id">E-{brief_no}' in row:
            return row
    raise AssertionError(brief_no)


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
        self.assertIn(
            "Archive: the original programme (hard core closed 2026-11-19, D-003)", page
        )
        self.assertNotIn("Archived programme (closed", page)

    def test_status_line_states_only_the_decided_part_of_d004(self):
        page = build(BRIEFS)
        self.assertIn('id="evidence-h"', page)
        head = page[: page.index('id="evidence-h"')]
        # the D-004 wording lives in the Decisions note, not the intro
        self.assertNotIn("no further predictions", head)
        dec = page[page.index('id="decisions-h"'): page.index('<section id="archive"')]
        self.assertIn("no further predictions are registered", dec)
        self.assertIn("no further simulations are run", dec)
        self.assertNotIn("D-003", head)
        self.assertNotIn("D-004", head)
        self.assertIn("briefs are updated when relevant papers appear", dec)
        self.assertNotIn("paused", head)
        self.assertNotIn("suspended", head)


class EvidenceCounts(unittest.TestCase):
    def test_source_status_table_shows_tag_counts(self):
        row = evidence_row(build(BRIEFS), "02")
        for n, label in ((2, "read in full text"), (1, "abstract only"),
                         (1, "direction only"), (1, "no data found")):
            self.assertIn(f"<strong>{n}</strong> {label}", row)
        self.assertNotIn("E 0", row)
        self.assertIn("19 November 2026", row)

    def test_brief_with_no_markers_and_no_table_shows_no_counts(self):
        row = evidence_row(build(BRIEFS), "03")
        self.assertNotIn("E 0", row)
        self.assertIn("no labels in this brief", row)
        self.assertNotIn("<svg", row)

    def test_markers_still_counted(self):
        row = evidence_row(build(BRIEFS), "01")
        self.assertIn("E 2 · C 1 · S 1", row)
        self.assertIn("legend", build(BRIEFS))
        self.assertIn("1 September 2026", row)

    def test_correction_notes_are_counted(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_tree(Path(d), BRIEFS)
            by_id = {e["id"]: e for e in bd.parse_evidence(root)}
        self.assertEqual(by_id["01"].get("corrections"), 2)
        self.assertEqual(by_id["02"].get("corrections"), 0)


class FirstScreen(unittest.TestCase):
    def test_title_and_plain_intro_before_the_evidence(self):
        page = build(BRIEFS)
        self.assertIn(
            "<title>Pain as Information: evidence summaries on chronic nerve pain</title>",
            page,
        )
        self.assertIn(
            "<h1>Pain as Information: evidence summaries on chronic nerve pain</h1>", page
        )
        self.assertNotIn("programme dashboard", page)
        head = page[: page.index('id="evidence-h"')]
        self.assertIn("This is not medical advice", head)
        self.assertIn("treating team", head)
        self.assertIn(
            "The original hard core of the research programme was closed on "
            "19 November 2026; its record is kept further down, under the archive heading.",
            head,
        )
        self.assertNotIn("programme ended", head)
        self.assertIn("Citation identifiers (DOI, PMID, arXiv, trial numbers) are checked "
                      "by a script against public registries on every change; identifiers "
                      "a brief could not confirm are marked unverified.", head)
        self.assertNotIn("every citation checked", head)
        self.assertEqual(len(re.findall(r"[^.]+\.", re.search(
            r'class="thesis">(.*?)</p>', head, re.S).group(1))), 2)
        # the notice sits directly under the title
        self.assertLess(head.index("<h1>"), head.index("not-medical-advice"))
        self.assertLess(head.index("not-medical-advice"), head.index('class="thesis"'))

    def test_meta_line_is_last_updated_only_and_build_details_move_to_footer(self):
        page = build(BRIEFS)
        header = page[page.index("<header"): page.index("</header>")]
        self.assertIn("Last updated", header)
        self.assertNotIn('id="git-sha"', header)
        footer = page[page.index("<footer"):]
        self.assertIn('id="git-sha"', footer)
        self.assertIn('id="git-count"', footer)
        self.assertNotIn("graveyard", page)
        self.assertNotIn("random walk", page)


class EvidenceRows(unittest.TestCase):
    def test_title_is_the_link_and_id_is_secondary(self):
        row = evidence_row(build(BRIEFS), "01")
        self.assertRegex(
            row, r'<a class="ev-link" href="https://github.com/[^"]*01-marked.md">Marked</a>'
        )
        self.assertIn('<span class="ev-id">E-01 · 1 September 2026</span>', row)

    def test_description_is_derived_from_the_index_row(self):
        row = evidence_row(build(BRIEFS), "01")
        self.assertIn("What the marked brief covers", row)
        # a brief with no index row gets no description line
        self.assertNotIn("ev-desc", evidence_row(build(BRIEFS), "03"))

    def test_zero_corrections_shown_as_zero(self):
        row = evidence_row(build(BRIEFS), "03")
        self.assertIn("<td>0</td>", row)
        self.assertNotIn("<td></td>", row)

    def test_tag_counts_are_separate_labelled_items(self):
        row = evidence_row(build(BRIEFS), "02")
        self.assertIn("<li><strong>2</strong> read in full text</li>", row)
        self.assertIn("<li><strong>1</strong> no data found</li>", row)

    def test_malformed_status_table_shows_no_counts(self):
        lines = BRIEFS["05-badtable.md"].split("\n")
        self.assertIsNone(bd.status_tag_counts(lines))
        row = evidence_row(build(BRIEFS), "05")
        self.assertIn("no labels in this brief", row)
        self.assertNotIn("0 read in full text", row)

    def test_retraction_note_is_explained_and_dated(self):
        row = evidence_row(build(BRIEFS), "04")
        self.assertIn(
            "one passage of this brief was withdrawn and re-verified (1 September 2026).", row
        )
        self.assertIn("Retraction note:", row)
        self.assertNotIn("RETRACTION</span>", row)
        self.assertNotIn("ev-retract", evidence_row(build(BRIEFS), "01"))

    def test_legend_and_renamed_columns(self):
        page = build(BRIEFS)
        for text in ("Marked unverified", "Citations found", "established (E)",
                     "a word count, not a count of claims",
                     "number read in full text", "sw-established"):
            self.assertIn(text, page)
        self.assertNotIn("<th>Identifiers</th>", page)
        self.assertIn("<details", page)

    def test_tagged_brief_list_in_legend_is_derived(self):
        self.assertIn("Brief E-02 tag each row", build(BRIEFS))
        plain = {k: v for k, v in BRIEFS.items() if k != "02-tagged.md"}
        self.assertNotIn("tag each row", build(plain))

    def test_escaped_pipe_in_index_subject_is_unescaped(self):
        with tempfile.TemporaryDirectory() as d:
            root = make_tree(Path(d), BRIEFS)
            (root / "evidence" / "README.md").write_text(
                "| Brief | Subject |\n|---|---|\n| [E-01](01-marked.md) | A \\| B |\n",
                encoding="utf-8")
            self.assertEqual(bd.parse_evidence_index(root)["01-marked.md"], "A | B")

    def test_top_strip_has_no_identifier_figure(self):
        page = build(BRIEFS)
        strip = page[page.index('aria-label="Evidence resource'): page.index('id="evidence"')]
        self.assertNotIn("citation identifiers found", strip)
        self.assertIn("Citations found", page)

    def test_links_point_at_github_not_relative_paths(self):
        page = build(BRIEFS)
        self.assertNotIn('href="../', page)
        self.assertIn("Each title opens the brief on GitHub", page)


class DecisionsAndArchive(unittest.TestCase):
    def test_decision_dates_use_one_format_and_old_ones_are_marked_historical(self):
        page = build(BRIEFS)
        dec = page[page.index('id="decisions-h"'): page.index('id="archive-h"')]
        self.assertNotRegex(dec, r"\d{4}-\d{2}-\d{2}")
        self.assertIn("1 September 2026", dec)
        d1 = dec[dec.index("D-001."): dec.index("D-003.")]
        self.assertIn("dated before D-003", d1)
        self.assertNotIn("historical", dec)
        self.assertEqual(dec.count("dated before D-003"), 1)
        self.assertIn("still stand", dec)

    def test_decisions_note_separates_the_decided_part(self):
        page = build(BRIEFS)
        dec = page[page.index('id="decisions-h"'): page.index('id="archive-h"')]
        self.assertIn("the programme owner's decision", dec)
        self.assertNotIn("paused", dec)

    def test_archive_sections_are_h3_children_and_zero_chips_hidden(self):
        page = build(BRIEFS)
        arc = page[page.index('<section id="archive"'): page.index("<footer")]
        for h in ("lineage-h", "cal-h", "hardcore-h", "panel-h", "refuted-h"):
            self.assertRegex(arc, r'<h3 class="sub-h" id="%s"' % h)
            self.assertNotIn(f'<h2 id="{h}"', page)
        self.assertEqual(arc.count("<h2"), 1)
        self.assertIn("not findings about treatment", " ".join(arc.split()))
        self.assertIn('href="#evidence"', arc)
        self.assertNotIn('class="chip"', arc)  # no conjectures: every chip is zero
        self.assertIn('href="#archive"', page[: page.index('id="evidence-h"')])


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
        self.assertEqual(count(with_c), "5")
        self.assertEqual(count(without), "5")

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
