# LaTeX, Builder, and Visual-Check Pitfalls

Consult this checklist when debugging builds, refining layout, or inspecting rendered pages.

## `SPLITS` Matching Edge Cases

- A prefix matches every line whose content (after the diff `+`/`-`/` ` marker) starts with that string. A broad prefix like `"/**"` splits at every JSDoc block. Use a distinctive first line such as `"/** True for a parsed 429"`.
- Prefixes also match removed (`-`) lines. When an old function and a new function share a signature prefix, pick a prefix unique to one version (for example `"def _resolve_key(api_key: Optional"`).
- Always rerun `build_report.py <REPORT_DIR> --list-hunks` after editing `SPLITS`. Split hunk keys use calculated new-file line numbers that are easy to miscount by hand.

## Escaping and Prose Characters

- The builder escapes `TITLE`, `SUBTITLE`, `SUMMARY`, `PART_GUIDE`, `PART_SHORT`, `FILE_INTROS`, `BLOCKS` facets, `SMALL` entries, `TESTS`, `SELFCHECK`, `GLOSSARY`, and `md()` text automatically. Write `#` and `_` literally, never `\#` or `\_`, or backslashes will appear in the PDF.
- Raw LaTeX inside `<<< ... >>>`, TikZ nodes, and hand-written `tabularx` blocks in `system_tex` or `evidence_tex` does not escape automatically. Escape `_`, `#`, `&`, and `%` there.
- Keep prose in plain ASCII punctuation. The T1 body font (`ec-lmr10`) prints `×` as `Œ` and drops `Δ`, Unicode minus (`−`), and curly quotes (`’`, `“`, `”`) as blanks. `build_report.py` warns on these characters in prose and checks Tectonic output for `could not represent`. Inside code blocks, `CODE_CHARS` maps common Unicode symbols to ASCII automatically.
- Long identifiers (file paths, branch names, model IDs) inside `\texttt{...}` can overflow margins. Inside raw LaTeX, wrap them in `\ident{...}` (`\nolinkurl{...}`). Do not pass a leading `~` to `\nolinkurl`, because it renders as a dash. Write `\texttt{\textasciitilde/...}` instead.
- File paths in the Small changes and Tests tables receive `\allowbreak{}` after each `/` automatically. Do not wrap them in `\texttt{}` yourself.

## Tables, Floats, and Page Spans

- Never place `\begin{table}[h]` floats in `content.py`. Floats can drift mid-sentence or onto another page. Place inline tables inside `\par\begin{center}\small ... \end{center}` and put `\par` between a preceding paragraph and any `tabularx`.
- Use `>{\raggedright\arraybackslash}X` for text columns in tables so long identifiers do not create awkward word spacing.
- Small changes and Tests tables use `xltabular` so they split cleanly across pages. A plain `tabularx` taller than one page clips silently with an `Overfull \vbox` warning.
- **Check page 1 and Tectonic warnings for undefined references (`??`).** Do not blindly search all PDF text for `??`, because TypeScript, JavaScript, and C# code diffs legitimately use the nullish coalescing operator `??`. When Part V ends at the exact bottom of the last page, `\label{pe5}` can fail to resolve and page 1 prints `pages N--??`. Cut or add one line in Part IV or Part V and rebuild.
- One unsplit table or section heading spilling onto a new page costs an entire page. If the final page holds only a two-line glossary, cut one self-check question or redundant glossary item instead of shrinking code blocks.

## Syntax Highlighting and Removed Lines

- By default (`COLOR_CODE = True`), `build_report.py` highlights code with Pygments (`style="default"`) in an `fvextra` `Verbatim` environment. The builder highlights the new file version (context plus `+` lines) as one text so multi-line strings and comments keep proper colors. Removed (`-`) lines render in plain red with blank line numbers.
- If Pygments is missing, `build_report.py` falls back to `listings` with fixed-column diff comments (`morecomment=[f][...][0]{+}`). Set `COLOR_CODE = False` in `content.py` to force plain diff mode.
- Whenever you customize `templates/report.tex.in` or `scripts/build_report.py`, test a hunk with removed lines. Check visually that red coloring stops at the end of each `-` line and does not bleed onto the next line.

## PDF Viewer Compatibility

- **Linearize the delivered PDF.** Non-linearized PDFs can fail to preview in webmail clients or mobile viewers even when they pass local desktop viewers. When `qpdf` exists on `PATH`, `build_report.py` runs `qpdf --linearize` and `qpdf --check` automatically.
- **Avoid Type 3 fonts.** If you embed custom Matplotlib or plotnine figures in Part I or Part IV, set `matplotlib.rcParams["pdf.fonttype"] = 42` and `matplotlib.rcParams["ps.fonttype"] = 42` in the figure script. `build_report.py` warns if any page contains a Type 3 font.

## Visual Inspection Checklist

Run `build_report.py <REPORT_DIR> --render-pages <REPORT_DIR>/pages` and inspect every rendered page before delivering the PDF:

- Page 1 holds the title, one-paragraph summary, full part guide, and glance table without spilling onto page 2.
- Every page span on page 1 shows real page numbers (no `??`).
- TikZ boxes have no clipped text, overlapping borders, or colliding arrows.
- Code blocks show aligned line numbers, green `+` marks, red `-` marks, no red color bleed, and clean line wrapping.
- Tables fit within margins with no clipped rows or orphaned headers.
- All numbers in Page 1, Part III, Part IV, and the delivery summary match `evidence.json`.

## Parallel Report Builds

When generating several reports concurrently in parallel agents, keep `scripts/build_report.py` and `templates/report.tex.in` read-only across workers. If the builder needs a change, apply and regression-test it first (`--tex-only` diff against a prior report), then run report workers in separate report directories.
