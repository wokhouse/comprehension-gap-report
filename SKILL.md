---
name: comprehension-gap-report
description: "Use when explaining or reviewing an unfamiliar or AI-written git diff, PR, or multi-repo change. Builds a coverage-checked LaTeX PDF report."
version: 1.0.0
license: MIT
compatibility: "Requires git, python3, and tectonic. Optional: pygments (syntax colors), qpdf (PDF linearization), pymupdf or poppler (page count and PNG renders)."
metadata:
  tags: [code-review, git, diff, documentation, latex, pdf, comprehension-gap, pull-request]
---

# Comprehension Gap Report

Build a concise, coverage-checked LaTeX PDF that helps an engineer understand a code change before review, merge, or handoff.

The report pulls every code block directly from `git diff` between pinned commits. The build fails if any changed hunk or test file is missing from the report.

## When to Use

Use this skill when a user asks for a "comprehension gap report", "walk me through this diff", or "help me understand this change". It handles these inputs:

- One commit range or pull request (`BASE..HEAD`).
- One feature across several repositories or stacked pull requests (`SOURCES`).
- Only the differences since an earlier report (a delta report).
- A short executive brief of a focused change (`PAGE_BUDGET = 5`).

Do not use this skill for a trivial typo fix or a single-hunk edit that fits in one short chat reply.

## Report Structure

Target 15 pages or fewer (configurable via `PAGE_BUDGET`). Keep every facet to 1 to 4 sentences.

1. **Page 1:** Write "The change in one paragraph", then "What each part covers". LaTeX inserts automatic page ranges and a linked blocks-at-a-glance table under Part II. Omit "how to read this document" sections and color legends.
2. **Part I, The system you are changing:** Add an "In short" box and a TikZ system or request-path diagram. Highlight new components in green and external infrastructure in dashed boxes. Add a failure-mode or rule-comparison table.
3. **Part II, The changes:** Add an "In short" box and one subsection per hunk with new behavior (`BLOCKS`). Give each block an active-voice title, an "In short" box, and the exact syntax-colored diff with new-file line numbers. Add **Before**, **After**, **Why**, and **Infrastructure** facets (omit Infrastructure when none applies). Group imports, renames, wiring, and pure refactors into the **Small changes** table (`SMALL`) with no code listings.
4. **Part III, Tests:** Add an "In short" box, the test command, and net-new counts against `BASE`. Add one table that maps each changed test file to what it proves. Omit raw test code listings.
5. **Part IV, Evidence and limits:** Add an "In short" box, checks run on `HEAD`, and known limits of the final branch. List concrete questions a reviewer may ask.
6. **Part V, Check your understanding:** Add five to six self-check questions with answers, plus a short glossary.

## Prerequisites

- Required: `git`, `python3` (3.9 or later), and `tectonic` (first compile downloads LaTeX packages and needs network access).
- Recommended: `pygments` (syntax-colored diffs), `qpdf` (PDF linearization and integrity check), and `pymupdf` or `poppler` (`pdftoppm` and `pdfinfo` for page counting and PNG renders).

Run `scripts/build_report.py` from a shell whose `PATH` includes `tectonic` and `qpdf`.

## Workflow

1. **Pin the diff range.**
   Check the repository path, `BASE`, and `HEAD`. Commit local work first so the report matches a fixed SHA. For a stacked pull request, set `BASE` to the parent pull request head. For multiple repositories or stacked pull requests, read `references/report-modes.md` and use `SOURCES`.

2. **Gather verified facts before you write.**
   Read every changed function, its callers, and its tests. Trace environment variables, database keys, queues, external APIs, platform limits, and client retry or transaction behavior. Run checks and derive every count or capability table from code or test output, never from memory. Save pinned SHAs, check results, and test counts in `evidence.json` inside the report directory, and read those numbers in `content.py`.

3. **Create the report directory.**
   Place reports outside the target repository unless the user asks to commit them there, for example `./comprehension-gap-reports/<slug>/`. Avoid ephemeral temp directories that clear automatically. Copy `templates/content_template.py` to `<REPORT_DIR>/content.py`.

4. **Discover hunk keys and plan splits.**
   Fill in `REPO`, `BASE`, and `HEAD` (or `SOURCES`) in `content.py`, then run:

   ```bash
   python3 scripts/build_report.py <REPORT_DIR> --list-hunks
   ```

   Set `FILE_ORDER` to conceptual reading order (types and data layer first, then core logic, then transport or glue). Use `SPLITS` to split large hunks at function or comment boundaries. After adding `SPLITS`, run `--list-hunks` again to get the exact split `FILE:NEW_START_LINE` keys.

5. **Write `content.py`.**
   Assign every discovered hunk key to either `BLOCKS` (core behavior changes) or `SMALL` (wiring, imports, renames, or refactors). List every changed test file in `TESTS`. Write Parts I through V following the Writing Rules below.

6. **Build and check warnings.**
   Run:

   ```bash
   python3 scripts/build_report.py <REPORT_DIR> --render-pages <REPORT_DIR>/pages
   ```

   The script fails closed on uncovered hunks, stray entries, duplicate keys, or undocumented test files. Fix every coverage error, Tectonic error, `Overfull \hbox`, undefined reference (`??` on page 1), missing glyph warning, or Type 3 font warning. If the page count exceeds `PAGE_BUDGET`, trim in the priority order in `references/report-modes.md`.

7. **Check every page visually.**
   Inspect all rendered PNG pages. Group them into contact sheets first, then zoom into dense code blocks, diagrams, or tables. Check that page 1 holds the complete part guide, TikZ boxes do not overlap, and tables stay inside margins. Also check that removed-line red color does not leak onto the next line and no page span prints `??`.

8. **Deliver the report.**
   Check that `qpdf --check` passes on the linearized PDF and name it clearly (`<slug>-<YYYY-MM-DD>.pdf`, or `-v2` for a revision). Keep earlier revisions in `v1/` and `v2/`, and keep delta reports in `delta-<YYYY-MM-DD>/`. When you send or share the PDF, open with a plain summary. Follow with 4 to 6 short bullets covering contents, main caveats, and the source path.

## Writing Rules

- **Compare `BASE` against final `HEAD` only.** Describe the final state. Never narrate intermediate commits, earlier drafts, review rounds, or changes the user requested during development. Put "what changed since v1" only in the delivery message, never inside the PDF.
- **Use active voice and plain sentences.** Write short sentences (20 words or fewer for instructions, 25 words or fewer for descriptions). Avoid semicolons, phrasal verbs, and marketing adjectives.
- **Write active-voice block titles.** Use `"Subject: verb phrase"`, for example ``"`formatTiming`: formats stage durations"``. Avoid noun lists such as `"Timing: a formatter for stage durations"`.
- **Separate offline and live evidence.** Never present mocked unit tests as live production verification. State plainly what did not run.
- **Use ASCII punctuation in prose.** Write `'` and `"` instead of curly quotes, `-` instead of en/em dashes or Unicode minus, and `x` or `times` instead of `×`. The builder warns if unsafe Unicode appears in prose.
- **Optional prose linting:** Run `python3 scripts/build_report.py <REPORT_DIR> --dump-prose` and pipe stdout to a prose linter if you use one.

## References

- `references/report-modes.md`: Multi-repo and stacked-PR reports (`SOURCES`), delta reports, revisions (`v2+`), short briefs (5 pages or fewer), and page-budget trimming order.
- `references/latex-pitfalls.md`: `SPLITS` matching edge cases, escaping rules, `??` page-range fixes, table layout, Pygments vs. fallback diffs, font checks, and visual-inspection checklist.
- `scripts/build_report.py`: Coverage-checked LaTeX generator, compiler, linearizer, and page renderer.
- `templates/report.tex.in`: LaTeX layout template.
- `templates/content_template.py`: Annotated starter `content.py`.
