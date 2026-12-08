#!/usr/bin/env python3
"""Structural linter for the evidence briefs.

Three checks that the evidence README's "Maintenance" section asks authors to
keep, and that nothing enforced until now:

  1. Every evidence/NN-*.md brief has a row in the index table of
     evidence/README.md (matched on the linked filename).
  2. In any markdown table whose header has a "Source status" column, every
     data row carries exactly one of the four backticked tags
     `number read in full text`, `number from abstract only`,
     `direction only`, `no data found` in that column, and nothing else.
  3. Every paragraph that starts with "**Correction," carries a valid ISO date
     straight after the comma: "**Correction, YYYY-MM-DD" followed by ".",
     ":" or " (". A bold lead-in, optionally behind a "> " quote or list
     marker, is what counts as starting a paragraph.

Standard library only. Exits 1 on any failure, with file:line messages.

Usage: tools/lint-evidence.py [--root REPO_ROOT]
"""

import argparse
import datetime
import re
import sys
from pathlib import Path
from typing import List, Optional

STATUS_TAGS = (
    "number read in full text",
    "number from abstract only",
    "direction only",
    "no data found",
)
STATUS_COLUMN = "source status"

BRIEF_RE = re.compile(r"^\d{2}-.+\.md$")
CORRECTION_START_RE = re.compile(r"^\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s+)?\*\*Correction,")
CORRECTION_OK_RE = re.compile(
    r"^\s*(?:>\s*)*(?:(?:[-*+]|\d+[.)])\s+)?\*\*Correction, (\d{4}-\d{2}-\d{2})(?:[.:]| \()"
)
SEPARATOR_RE = re.compile(r"^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")


def split_row(line: str) -> List[str]:
    """Split a table row into cells. A pipe inside a backtick span, or
    escaped with a backslash, does not separate cells."""
    text = line.strip()
    if text.startswith("|"):
        text = text[1:]
    if text.endswith("|") and not text.endswith("\\|"):
        text = text[:-1]
    cells: List[str] = []
    buf: List[str] = []
    in_code = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "\\" and i + 1 < len(text) and text[i + 1] == "|":
            buf.append("\\|")
            i += 2
            continue
        if ch == "`":
            in_code = not in_code
        if ch == "|" and not in_code:
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
        i += 1
    cells.append("".join(buf).strip())
    return cells


def check_index(root: Path) -> List[str]:
    errors: List[str] = []
    ev = root / "evidence"
    readme = ev / "README.md"
    briefs = sorted(p.name for p in ev.glob("[0-9][0-9]-*.md") if BRIEF_RE.match(p.name))
    if not readme.is_file():
        return [f"{readme}:1: evidence/README.md not found"] if briefs else []
    text = readme.read_text(encoding="utf-8")
    linked = set()
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            linked.update(re.findall(r"\]\(([^)\s]+\.md)\)", line))
    for name in briefs:
        if name not in linked:
            errors.append(
                f"{readme}:1: {name} has no row in the index table "
                f"(expected a link to ({name}))"
            )
    return errors


def check_status_tables(path: Path, lines: List[str]) -> List[str]:
    errors: List[str] = []
    in_fence = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if FENCE_RE.match(line):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence or not line.lstrip().startswith("|"):
            i += 1
            continue
        # A table starts at a header row followed by a separator row.
        if i + 1 < len(lines) and SEPARATOR_RE.match(lines[i + 1]):
            header = [c.lower() for c in split_row(line)]
            col: Optional[int] = None
            for n, name in enumerate(header):
                if name == STATUS_COLUMN:
                    col = n
                    break
            j = i + 2
            while j < len(lines) and lines[j].lstrip().startswith("|"):
                if col is not None:
                    cells = split_row(lines[j])
                    if len(cells) != len(header):
                        errors.append(
                            f"{path}:{j + 1}: row has {len(cells)} cells, header has "
                            f"{len(header)}; cannot read the Source status column "
                            f"(a stray or unescaped pipe?)"
                        )
                    else:
                        cell = cells[col]
                        tags = [t for t in STATUS_TAGS if cell == f"`{t}`"]
                        if len(tags) != 1:
                            errors.append(
                                f"{path}:{j + 1}: Source status must be exactly one of "
                                + ", ".join(f"`{t}`" for t in STATUS_TAGS)
                                + f"; found {cell[:80]!r}"
                            )
                j += 1
            i = j
            continue
        i += 1
    return errors


def check_corrections(path: Path, lines: List[str]) -> List[str]:
    errors: List[str] = []
    in_fence = False
    for n, line in enumerate(lines, start=1):
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence or not CORRECTION_START_RE.match(line):
            continue
        m = CORRECTION_OK_RE.match(line)
        if not m:
            errors.append(
                f"{path}:{n}: correction must read '**Correction, YYYY-MM-DD.**' "
                f"(an ISO date straight after the comma); found {line.strip()[:60]!r}"
            )
            continue
        try:
            datetime.date.fromisoformat(m.group(1))
        except ValueError:
            errors.append(f"{path}:{n}: '{m.group(1)}' is not a real calendar date")
    return errors


def lint(root: Path) -> List[str]:
    errors = check_index(root)
    for path in sorted((root / "evidence").rglob("*.md")):
        lines = path.read_text(encoding="utf-8").split("\n")
        errors += check_status_tables(path, lines)
        errors += check_corrections(path, lines)
    return errors


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Lint the evidence briefs.")
    parser.add_argument(
        "--root",
        default=str(Path(__file__).resolve().parent.parent),
        help="repository root (default: the repository containing this script)",
    )
    args = parser.parse_args(argv)
    root = Path(args.root)
    errors = lint(root)
    prefix = str(root) + "/"
    for e in errors:
        print(e.replace(prefix, "", 1) if e.startswith(prefix) else e)
    if errors:
        print(f"lint-evidence: {len(errors)} problem(s)")
        return 1
    print("lint-evidence: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
