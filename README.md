# Comprehension Gap Report

An Agent Skill that turns a `git diff`, pull request, or multi-repo feature into a concise, coverage-checked LaTeX PDF walkthrough.

When you review unfamiliar or AI-written code, raw diffs show changed lines without system context, behavioral contracts, or infrastructure impact. A comprehension gap report closes that gap. It pulls every code listing straight from `git diff` between pinned commits and fails closed if you omit any changed hunk or test file.

## Demo

[Read the demo report (PDF)](https://fungj.net/assets/strata-lifetime-statistics.pdf) for [Strata PR #2370](https://github.com/Niko1221/Strata/pull/2370). It explains how the proposal keeps usage totals across server restarts.

## What a Report Contains

Target length is 15 pages or fewer (or 5 pages in short-brief mode):

- **Page 1:** A one-paragraph summary of the change, a section guide with automatic page ranges, and a clickable blocks-at-a-glance table.
- **Part I — The system you are changing:** A TikZ request or data-flow diagram highlighting new components in green and external infrastructure in dashed boxes. It also includes a failure-mode or cross-repo comparison table.
- **Part II — The changes:** Syntax-colored diffs with new-file line numbers for every hunk that adds behavior, paired with **Before**, **After**, **Why**, and **Infrastructure** notes. Imports, renames, and pure refactors collapse into a merged **Small changes** table.
- **Part III — Tests:** Exact test command, net-new test counts against `BASE`, and a table mapping every changed test file to what it proves.
- **Part IV — Evidence and limits:** Offline and live checks run on `HEAD`, known limits of the final branch, and concrete questions a reviewer may ask.
- **Part V — Check your understanding:** Five to six self-check questions with answers and a short glossary.

## Prerequisites

Install these tools before building PDFs:

- `git` and `python3` (3.9 or later)
- `tectonic` — LaTeX compiler (`brew install tectonic` on macOS, or see [tectonic-typesetting.github.io](https://tectonic-typesetting.github.io/)). The first compile downloads LaTeX packages over the network.

Optional tools improve output quality and verification:

- `pygments` (`pip install pygments` or `uv run --with pygments`) — syntax-colored code diffs.
- `qpdf` (`brew install qpdf` / `apt install qpdf`) — PDF linearization and integrity checks for reliable web and mobile viewing.
- `pymupdf` or `poppler` (`pdftoppm`, `pdfinfo`) — page counting, Type 3 font checks, and PNG page renders for visual inspection.

## Install the Skill

Copy the `comprehension-gap-report/` directory into your agent's skills directory:

- **Hermes Agent:** copy to `${HERMES_HOME:-~/.hermes}/skills/comprehension-gap-report/`
- **Claude Code:** copy to `~/.claude/skills/comprehension-gap-report/` (or `.claude/skills/` in a repo)
- **Codex:** copy to `~/.codex/skills/comprehension-gap-report/`
- **OpenClaw:** copy to your workspace `skills/comprehension-gap-report/` directory

## Usage

Ask your agent to explain a branch, commit range, or pull request:

- `"Build a comprehension gap report for main..HEAD in this repo."`
- `"Help me understand PR #42 before I review it."`
- `"Write a <=5 page comprehension gap brief for this prototype."`
- `"Build a delta comprehension gap report covering only what changed since v1."`
- `"Build one comprehension gap report covering these three related SDK PRs."`

You can also run the builder script directly:

```bash
# 1. Discover every hunk key and changed test file in your pinned diff
python3 scripts/build_report.py ./my-report --list-hunks

# 2. Generate main.tex, compile, linearize, and render pages to PNG for review
python3 scripts/build_report.py ./my-report --render-pages ./my-report/pages

# 3. Extract plain prose for an external linter
python3 scripts/build_report.py ./my-report --dump-prose
```

## Skill Files

| Path | Role |
|---|---|
| `SKILL.md` | Agent instructions, report architecture, workflow, and writing rules. |
| `scripts/build_report.py` | Coverage-checked LaTeX generator, compiler, linearizer, and page renderer. |
| `templates/report.tex.in` | LaTeX layout template with syntax-colored diffs and automatic page spans. |
| `templates/content_template.py` | Annotated starter `content.py` for single-repo or multi-repo reports. |
| `references/report-modes.md` | Guidance for multi-repo reports, delta reports, revisions, short briefs, and trimming. |
| `references/latex-pitfalls.md` | Troubleshooting guide for `SPLITS`, escaping, tables, fonts, and visual checks. |
