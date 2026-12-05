# Report Modes and Page-Budget Trimming

Use these patterns when a change spans multiple repositories, updates an earlier report, needs a short brief, or exceeds `PAGE_BUDGET`.

## 1. Multi-Repo or Stacked-PR Reports (`SOURCES`)

Use `SOURCES` in place of `REPO`, `BASE`, and `HEAD` when one feature spans several repositories (for example an API plus SDKs) or stacked pull requests.

```python
SOURCES = [
    dict(label="api", repo="~/code/service-api", base="46e0a2f", head="4c37bff"),
    dict(label="js", repo="~/code/service-js", base="1a08c11", head="3ced54f"),
    dict(label="py", repo="~/code/service-py", base="91fec1f", head="355602a"),
]
```

Rules for `SOURCES` reports:

- Every file path, hunk key, `FILE_ORDER` entry, `SPLITS` key, `FILE_INTROS` key, and `TESTS` entry starts with `<label>/`.
- Keep labels short (`api`, `js`, `py`, `pr17`, `pr18`).
- Use the merge base with the target branch as each pull request's `base`. For a stacked pull request, use the parent pull request's `head` as `base`.
- List every source file in `FILE_ORDER`. Unlisted files sort alphabetically by labeled path, which can put wrappers ahead of core code.
- Show each repeated pattern once. When two repositories implement the same logic, put the primary copy in `BLOCKS` and send the mirror copy to `SMALL` with `"Same pattern as <label>/<file>"`.
- Add one comparison table in Part I (rows = behavioral rules, columns = repositories) derived from code and tests, not pull request descriptions. Include a cross-repo dependency row when relevant.
- Count base and head tests without touching active checkouts by creating detached worktrees:

  ```bash
  git -C <repo> worktree add --detach /tmp/gap-check-head <head-sha>
  # run the repo's CI test command inside the worktree
  git -C <repo> worktree remove --force /tmp/gap-check-head
  ```

  Report net-new tests (`head - base`), because feature branches often remove obsolete tests.
- Before running unauthenticated behavior probes in a worktree, unset live API keys from the shell environment. Otherwise the probe takes an authenticated path silently.

## 2. Delta Reports

When the reader already read an earlier report and wants only later changes, build a delta report in `<REPORT_DIR>/delta-<YYYY-MM-DD>/`. Keep the full report intact.

- If the branch merged `main` after the previous report, inspect the merge commit against a clean merge first. If the merge contains no manual conflict edits, set `BASE` to the merge commit so upstream `main` commits stay out of the diff.
- If a stacked pull request sits on top, include it as a second entry in `SOURCES` with the parent pull request head as `base`.
- Reference sections of the earlier report by name instead of repeating unchanged system context.
- Keep `Before` anchored to the delta's `BASE` and `After` anchored to `HEAD`.

## 3. Revisions After New Commits (`v2`, `v3`, ...)

When new commits land on a branch that already has a full report:

1. Copy the previous `content.py`, `main.tex`, PDF, and delivery summary into `v1/` (or `v<previous>/`).
2. Update `HEAD` (and `evidence.json`) to the new commit SHA.
3. Run `build_report.py <REPORT_DIR> --list-hunks` to find moved hunk line numbers and new hunks.
4. Check that every prefix in `SPLITS` still appears in the new code. A refactored prefix stops splitting silently and merges blocks back together.
5. Rerun checks and recount tests against `BASE`.
6. Rewrite facets against `BASE` only. Keep revision commentary out of the PDF. Explain what changed since the previous version only in the delivery message or email reply.
7. Name the new output `<slug>-<YYYY-MM-DD>-v2.pdf`.

## 4. Short Briefs (5 Pages or Fewer)

For a focused prototype or fast decision brief, set `PAGE_BUDGET = 5` and apply these adjustments:

- Keep 2 `BLOCKS`: the core decision function and one primary wiring hunk.
- Use `SPLITS` to move long doc comments out of a `BLOCK` into `SMALL`.
- Set `GLANCE_SMALL = False` and set `GLANCE_SMALL_TEXT` to describe accurately what `SMALL` contains (the default text says "no new behavior", which is wrong when `SMALL` summarizes new helper files).
- Merge related `SMALL` hunks inside each file by giving them the same `title` and `short`.
- Replace the Part I failure-mode table with 2 concise sentences if space is tight.
- Keep 2 self-check questions and omit `GLOSSARY` if the text defines every term inline.
- Load benchmark or evaluation numbers directly from a sibling JSON results file inside `content.py` so prose and tables never drift.

## 5. Trimming Large Diffs to Fit `PAGE_BUDGET`

Large diffs (40 or more hunks) rarely fit 15 pages with one glance row per hunk. Trim in this exact order:

1. **Fit Page 1 completely.** Part I starts on a new page (`\clearpage`). Two lines of the part guide spilling onto page 2 waste an entire page. Shorten `SUMMARY`, shorten `PART_GUIDE` sentences, keep each `BLOCK` title under about 30 characters (one line in the 5.2 cm column), and keep each `short` to one line.
2. **Switch to `GLANCE_SMALL = False`.** List only `BLOCKS` on page 1 (aim for 6 to 8 core blocks) and summarize `SMALL` in one `GLANCE_SMALL_TEXT` row.
3. **Merge `SMALL` rows per file.** Give related `SMALL` hunks in the same file identical `title` and `short` strings. `build_report.py` combines their line ranges into one row.
4. **Exclude repetitive boilerplate.** Use `EXCLUDE` for docs (`*README.md`, `*CHANGELOG.md`, `*examples/*`), comment-only files, or 10+ files receiving an identical one-line mechanical edit. List those excluded files and their change in one `SMALL_INTRO` sentence so nothing goes unexplained.
5. **Demote secondary blocks.** Move any `BLOCK` whose logic Part I or another block already explains into `SMALL`.
6. **Trim tails.** Tighten test `proves` sentences, drop minor known limits, and cut glossary entries already defined in Part I or II. Keep Part I and the reviewer questions.
