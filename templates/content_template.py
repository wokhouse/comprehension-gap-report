"""Starter content.py for one comprehension gap report.

Copy this file to REPORT_DIR/content.py and fill in each section.
Text fields accept a small markup: paragraphs, "- " bullets, "1. " lists,
`code`, **bold**, and raw LaTeX between lines containing only <<< and >>>.

Discover hunk keys first:
  python3 /path/to/comprehension-gap-report/scripts/build_report.py REPORT_DIR --list-hunks
"""
import json
from pathlib import Path

# ------------------------------------------------------------------ Scope
# Single-repo mode: set REPO, BASE, and HEAD.
REPO = Path("~/code/my-repo")
BASE = "<base-sha>"  # Commit the reader already knows (parent PR head for stacked PRs).
HEAD = "<head-sha>"  # Final commit under review.

# Multi-repo or stacked-PR mode: replace REPO/BASE/HEAD with SOURCES.
# Every path, hunk key, FILE_ORDER, SPLITS, FILE_INTROS, and TESTS entry then starts with "<label>/".
# SOURCES = [
#     dict(label="api", repo="~/code/service-api", base="<base-sha>", head="<head-sha>"),
#     dict(label="sdk", repo="~/code/service-sdk", base="<base-sha>", head="<head-sha>"),
# ]

# Optional: load verified SHAs, test counts, and metrics from a sibling evidence.json file.
# REPORT_DIR = Path(__file__).resolve().parent
# EVIDENCE = json.loads((REPORT_DIR / "evidence.json").read_text())

NAME = "comprehension-gap-report-<slug>"  # Output PDF basename (<NAME>.pdf).
PAGE_BUDGET = 15

TITLE = "<short active-voice title for the change>"
SUBTITLE = "<owner/repo>, commit <head> on top of <base>"
AUTHOR_TEX = "Prepared for <reader>"
DATE = "<Month D, YYYY>"

# Reading order for source files (types and data layer first, then core logic, then API/glue).
FILE_ORDER = []
# Split a large hunk before lines starting with each prefix: {("path", new_start_line): ["prefix", ...]}.
SPLITS = {}
# Extra globs to skip beyond lock files and generated files.
EXCLUDE = []
# Set False on large diffs (40+ hunks) so the page-1 glance table lists only BLOCKS.
GLANCE_SMALL = True
# GLANCE_SMALL_TEXT = "N wiring and refactor hunks, listed at the end of Part II."
# SMALL_INTRO = "These blocks are imports, renames, or refactors with no new behavior."
# COLOR_CODE = True  # Set False to disable Pygments syntax highlighting.

# ------------------------------------------------------------------ Page 1
SUMMARY = r"""
<One paragraph of 4 to 6 sentences: what existed at BASE, what problem or gap triggered the work,
what the final branch changes, where state lives, and what stays unchanged.>
"""

PART_GUIDE = {  # 2 to 3 sentences per part. LaTeX inserts page ranges automatically.
    "system": "Request or data flow with new parts in green, external infrastructure, and failure modes.",
    "changes": "Explained code blocks with Before/After/Why, followed by a table of small changes.",
    "tests": "Changed test files, test counts against BASE, and what each file proves.",
    "evidence": "Offline and live checks run on HEAD, known limits, and reviewer questions.",
    "check": "Self-check questions with answers and a short glossary.",
}

PART_SHORT = {  # One "In short" box at the start of Parts I through IV (1 to 2 sentences).
    "system": "...",
    "changes": "...",
    "tests": "...",
    "evidence": "...",
}

FILE_INTROS = {  # 1 to 3 sentences per source file that has entries in BLOCKS.
    "src/example.ts": "Handles the main workflow and owns the state transition that this change updates.",
}

# ------------------------------------------------------------------ Part II: Changes
# Every hunk key (FILE:NEW_START_LINE) must appear in either BLOCKS or SMALL.
BLOCKS = {  # Hunks with new behavior: rendered with syntax-colored diff and facets.
    "src/example.ts:12": dict(
        title="`processOrder`: validates input and records state",
        short="1 to 2 sentences. Also shown in the page-1 glance table.",
        before="What BASE does (1 to 3 sentences). Compare against BASE, never an earlier branch commit.",
        after="What the final HEAD does (1 to 4 sentences or short bullets).",
        why="Why this design exists and what alternative would fail (1 to 4 sentences).",
        infra="External systems touched: databases, queues, env vars, platform limits, or other repos. Omit if none.",
    ),
}

SMALL = {  # Imports, renames, wiring, and refactors: one table row, no code listing.
    # Identical (file, title, short) entries merge into one row with combined line ranges.
    "src/example.ts:1": dict(
        title="Module: imports validation helpers",
        short="Imports the schema helper used in `processOrder`.",
    ),
}

# ------------------------------------------------------------------ Part III: Tests
TESTS_INTRO = "Run with `<test command>` (N files, M tests; +K net new tests vs. `<base>`)."
TESTS = [  # Every changed test file in the diff must appear here.
    dict(
        file="tests/example.test.ts",
        kind="new, mocked store",
        proves="Rejects malformed payloads and writes the expected record on valid input.",
    ),
]


# ------------------------------------------------------------------ Part I and Part IV
def system_tex(md):
    """Build Part I: architecture/request path (TikZ diagram), infrastructure, and failure table."""
    return r"""
\section{System path}
\begin{center}
\begin{tikzpicture}[node distance=3.5mm,
  box/.style={draw, rounded corners=2pt, align=left, font=\footnotesize, text width=9.2cm, inner sep=3pt},
  new/.style={box, fill=newbox, draw=addgreen, thick},
  ext/.style={draw, dashed, rounded corners=2pt, align=left, font=\scriptsize, text width=3.8cm, inner sep=2pt},
  arr/.style={-{Stealth[length=2mm]}}]
\node[box] (in) {\textbf{Entry point}: receives request and validates auth.};
\node[new, below=of in] (chg) {\textbf{Changed component}: applies the new rule.};
\node[box, below=of chg] (out) {\textbf{Response}: returns result and records logs.};
\draw[arr] (in) -- (chg);
\draw[arr] (chg) -- (out);
\node[ext, right=4mm of chg] (db) {External store or API};
\draw[dashed] (chg) -- (db);
\end{tikzpicture}
\end{center}
""" + md(r"""
Green boxes mark changed components. Dashed boxes mark external infrastructure.

""") + r"""
\section{Infrastructure and failure modes}
\par\begin{center}\small
\begin{tabularx}{\linewidth}{>{\raggedright\arraybackslash}p{4.6cm} >{\raggedright\arraybackslash}X}
\toprule
Condition & Behavior \\
\midrule
Normal input & Succeeds and updates state once. \\
Downstream timeout & Returns error without writing partial state. \\
\bottomrule
\end{tabularx}
\end{center}
"""


def evidence_tex(md):
    """Build Part IV: checks run, known limits of HEAD, and reviewer questions."""
    return r"\section{Checks run on \texttt{" + HEAD + r"}}" + "\n" + md(r"""
- Typecheck: passed (0 errors).
- Unit tests: passed (M tests, +K net new vs. BASE).
- Build: passed.
- Not checked: live production calls and deployment configuration remain unverified.
""") + "\n" + r"\section{Known limits}" + "\n" + md(r"""
- State any known edge case, deferral, or external prerequisite that remains on HEAD.
""") + "\n" + r"\section{Questions a reviewer may ask}" + "\n" + md(r"""
- **Does this add extra network calls on the hot path?** Answer concisely with exact counts.
""")


# ------------------------------------------------------------------ Part V: Self-check and Glossary
SELFCHECK = r"""
1. **Question about an important edge case?** Concrete answer grounded in the code.
2. **Question about failure behavior?** Concrete answer grounded in the code.
"""

GLOSSARY = r"""
- **Term:** Short plain-language definition.
"""
