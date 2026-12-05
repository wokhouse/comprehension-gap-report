#!/usr/bin/env python3
"""Build a comprehension gap report PDF from pinned git diffs and content.py.

Usage:
  build_report.py REPORT_DIR                 # Write main.tex and compile <NAME>.pdf
  build_report.py REPORT_DIR --list-hunks    # Print all discovered hunk keys and test files
  build_report.py REPORT_DIR --tex-only      # Write main.tex without compiling
  build_report.py REPORT_DIR --dump-prose    # Print extracted prose for an external linter
  build_report.py REPORT_DIR --render-pages DIR  # Also render each PDF page as PNG into DIR

REPORT_DIR must contain content.py (copied from templates/content_template.py).
Every code diff comes directly from git diff between BASE and HEAD (or SOURCES).
The build fails closed if any changed hunk is missing from BLOCKS and SMALL,
if an entry matches no hunk, or if a changed test file is missing from TESTS.
"""
from __future__ import annotations

import argparse
import fnmatch
import functools
import importlib.util
import itertools
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SKILL_DIR = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = SKILL_DIR / "templates" / "report.tex.in"
DEFAULT_PAGE_BUDGET = 15
DIFF_CONTEXT_LINES = 3
STDERR_TAIL_LINES = 30
DEFAULT_RENDER_DPI = 110
HUNK_PREVIEW_MAX_CHARS = 72
SINGLE_ITEM_COUNT = 1

LOCK_GLOBS = [
    "*package-lock.json",
    "*yarn.lock",
    "*pnpm-lock.yaml",
    "*bun.lockb",
    "*.lock",
    "*poetry.lock",
    "*uv.lock",
    "*Cargo.lock",
    "*go.sum",
    "*.min.js",
    "*.snap",
    "*__generated__*",
    "*.pb.go",
]
TEST_GLOBS = [
    "*test/*",
    "*tests/*",
    "*__tests__/*",
    "*.test.*",
    "*.spec.*",
    "*_test.*",
    "test_*.py",
]
LATEX_ESCAPE = {
    "\\": r"\textbackslash{}",
    "&": r"\&",
    "%": r"\%",
    "$": r"\$",
    "#": r"\#",
    "_": r"\_",
    "{": r"\{",
    "}": r"\}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
# Characters missing from the T1 Latin Modern typewriter font inside code blocks.
CODE_CHARS = {
    "\u2014": "--",
    "\u2013": "-",
    "\u2192": "->",
    "\u2190": "<-",
    "\u00d7": "x",
    "\u2026": "...",
    "\u2019": "'",
    "\u2018": "'",
    "\u201c": '"',
    "\u201d": '"',
}
# Unicode characters that render wrong or drop as blanks in T1 body text (ec-lmr10).
PROSE_UNSAFE_CHARS = {
    "\u00d7": "x or times",
    "\u0394": "delta or difference",
    "\u2212": "ASCII hyphen -",
    "\u2014": "ASCII -- or split sentence",
    "\u2013": "ASCII -",
    "\u2019": "ASCII '",
    "\u2018": "ASCII '",
    "\u201c": 'ASCII "',
    "\u201d": 'ASCII "',
    "\u2026": "ASCII ...",
}
PARTS = [
    ("system", "The system you are changing"),
    ("changes", "The changes"),
    ("tests", "Tests"),
    ("evidence", "Evidence and limits"),
    ("check", "Check your understanding"),
]
INLINE_PATTERN = re.compile(r"`([^`]+)`|\*\*([^*]+)\*\*")
HUNK_HEADER_PATTERN = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)")
BULLET_PATTERN = re.compile(r"^- (.*)")
ENUM_PATTERN = re.compile(r"^\d+\. (.*)")


# Loads content.py from the target report directory.
def _load_content(report_dir: Path) -> Any:
    content_path = report_dir / "content.py"
    if not content_path.exists():
        sys.exit(f"content.py not found in {report_dir}")
    spec = importlib.util.spec_from_file_location("content", content_path)
    if spec is None or spec.loader is None:
        sys.exit(f"Could not load module from {content_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Runs one git command inside repo and returns stdout.
def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if result.returncode != 0:
        sys.exit(f"git command failed in {repo}: git {' '.join(args)}\n{result.stderr.strip()}")
    return result.stdout


# Escapes LaTeX special characters in plain text.
def _esc(text: str) -> str:
    return "".join(LATEX_ESCAPE.get(ch, ch) for ch in text)


# Inserts slash break points for long file paths in narrow table columns.
def _breakable(path: str) -> str:
    return _esc(path).replace("/", r"/\allowbreak{}")


# Converts inline backticks and bold markers to LaTeX.
def _inline(text: str) -> str:
    matches = list(INLINE_PATTERN.finditer(text))

    def step(acc: tuple[list[str], int], match: re.Match[str]) -> tuple[list[str], int]:
        parts, cursor = acc
        segment = _esc(text[cursor : match.start()])
        token = (
            r"\code{" + _esc(match.group(1)) + "}"
            if match.group(1) is not None
            else r"\textbf{" + _inline(match.group(2)) + "}"
        )
        return ([*parts, segment, token], match.end())

    parts, tail = functools.reduce(step, matches, ([], 0))
    return "".join([*parts, _esc(text[tail:])]).replace("--", "-{}-")


# Advances the lightweight markdown-to-LaTeX reducer by one line.
def _md_step(state: tuple[list[str], str | None, bool], line: str) -> tuple[list[str], str | None, bool]:
    out, mode, raw = state
    stripped = line.strip()
    if stripped in ("<<<", ">>>"):
        return (out, mode, stripped == "<<<")
    if raw:
        return ([*out, line], mode, True)
    bullet = BULLET_PATTERN.match(stripped)
    numbered = ENUM_PATTERN.match(stripped)
    kind = "itemize" if bullet else "enumerate" if numbered else None
    transitions = [
        *([r"\end{%s}" % mode] if mode and kind != mode else []),
        *([r"\begin{%s}" % kind] if kind and kind != mode else []),
    ]
    item_match = bullet or numbered
    rendered = r"\item " + _inline(item_match.group(1)) if item_match else (_inline(stripped) if stripped else "")
    return ([*out, *transitions, rendered], kind, False)


# Converts lightweight markdown paragraphs, lists, inline code, and raw <<< >>> blocks to LaTeX.
def _md(text: str | None) -> str:
    lines = (text or "").strip("\n").split("\n")
    out, mode, _ = functools.reduce(_md_step, lines, ([], None, False))
    closed = [*out, r"\end{%s}" % mode] if mode else out
    return "\n".join(closed)


# Wraps a short summary in the report's shaded callout box.
def _inshort(text: str) -> str:
    cleaned = " ".join(text.split())
    return r"\inshort{" + _inline(cleaned) + "}" if cleaned else ""


# Renders a diff hunk with listings when Pygments is unavailable or disabled.
def _listing(code: str) -> str:
    return "\\begin{lstlisting}[style=diff]\n%s\n\\end{lstlisting}\n" % code.replace("\t", "  ").rstrip("\n")


# Loads Pygments formatters and style definitions when installed.
def _highlighting() -> dict[str, Any] | None:
    try:
        from pygments import highlight
        from pygments.formatters import LatexFormatter
        from pygments.lexers import TextLexer, get_lexer_for_filename
        from pygments.util import ClassNotFound
    except ImportError:
        return None
    fmt = LatexFormatter(nowrap=True, commandprefix="PYG", style="default")
    return {
        "highlight": highlight,
        "fmt": fmt,
        "TextLexer": TextLexer,
        "lexer_for": get_lexer_for_filename,
        "ClassNotFound": ClassNotFound,
        "defs": fmt.get_style_defs(),
    }


# Renders a diff hunk with Pygments syntax colors and new-file line numbers.
def _colored_listing(lines: list[str], path: str, hl: dict[str, Any], first_line: int) -> str:
    try:
        lexer = hl["lexer_for"](path, stripnl=False, ensurenl=False)
    except hl["ClassNotFound"]:
        lexer = hl["TextLexer"](stripnl=False, ensurenl=False)
    plain = hl["TextLexer"](stripnl=False, ensurenl=False)
    marks = [line[:1] for line in lines]
    code = ["".join(CODE_CHARS.get(ch, ch) for ch in line[1:].replace("\t", "  ")) for line in lines]
    kept = [mark != "-" for mark in marks]
    new_code = [text for mark, text in zip(marks, code) if mark != "-"]
    colored_lines = hl["highlight"]("\n".join(new_code), lexer, hl["fmt"]).split("\n") if new_code else []
    new_indices = list(itertools.accumulate(kept, initial=0))[:-1]

    def format_line(mark: str, text: str, idx: int) -> str:
        if mark == "-":
            return r"\LineNo{}\DiffDel{}" + hl["highlight"](text, plain, hl["fmt"]).rstrip("\n")
        line_no = first_line + idx
        prefix = r"\DiffAdd{}" if mark == "+" else r"\DiffCtx{}"
        highlighted = colored_lines[idx] if idx < len(colored_lines) else ""
        return (r"\LineNo{%d}" % line_no) + prefix + highlighted

    rendered = [format_line(mark, text, idx) for mark, text, idx in zip(marks, code, new_indices)]
    return "\\begin{Verbatim}\n%s\n\\end{Verbatim}\n" % "\n".join(rendered)


# Resolves diff sources from SOURCES (multi-repo/PR) or REPO/BASE/HEAD.
def _sources(c: Any) -> list[dict[str, Any]]:
    if getattr(c, "SOURCES", None):
        return [
            {
                "label": src["label"],
                "repo": Path(src["repo"]).expanduser(),
                "base": src["base"],
                "head": src["head"],
            }
            for src in c.SOURCES
        ]
    return [{"label": "", "repo": Path(c.REPO).expanduser(), "base": c.BASE, "head": c.HEAD}]


# Prefixes a file path with its source label in multi-source reports.
def _shown(src: dict[str, Any], path: str) -> str:
    return f"{src['label']}/{path}" if src["label"] else path


# Lists changed source files in reading order and changed test file paths.
def _changed_files(c: Any) -> tuple[list[tuple[dict[str, Any], str, str]], list[str]]:
    skip = LOCK_GLOBS + list(getattr(c, "EXCLUDE", []))
    test_globs = getattr(c, "TEST_GLOBS", TEST_GLOBS)
    raw_files = [
        (src, rel, _shown(src, rel))
        for src in _sources(c)
        for rel in _git(src["repo"], "diff", "--name-only", src["base"], src["head"]).splitlines()
        if rel
    ]
    kept_files = [
        item
        for item in raw_files
        if not any(fnmatch.fnmatch(item[2], pattern) or fnmatch.fnmatch(item[1], pattern) for pattern in skip)
    ]
    is_test = lambda item: any(fnmatch.fnmatch(item[1], pattern) for pattern in test_globs)
    tests = [item[2] for item in kept_files if is_test(item)]
    order = list(getattr(c, "FILE_ORDER", []))
    order_index = {name: idx for idx, name in enumerate(order)}
    src_files = sorted(
        (item for item in kept_files if not is_test(item)),
        key=lambda item: (order_index.get(item[2], len(order)), item[2]),
    )
    return src_files, tests


# Parses unified diff output for one file into hunk dicts.
def _hunks(src: dict[str, Any], path: str, name: str) -> list[dict[str, Any]]:
    diff_text = _git(src["repo"], "diff", f"-U{DIFF_CONTEXT_LINES}", "--no-color", src["base"], src["head"], "--", path)

    def step(acc: list[dict[str, Any]], line: str) -> list[dict[str, Any]]:
        if line.startswith("@@"):
            match = HUNK_HEADER_PATTERN.match(line)
            return [*acc, {"file": name, "new": int(match.group(1)), "lines": []}] if match else acc
        if acc and line[:1] in (" ", "+", "-"):
            last = acc[-1]
            return [*acc[:-1], {**last, "lines": [*last["lines"], line]}]
        return acc

    return functools.reduce(step, diff_text.splitlines(), [])


# Splits one hunk before lines whose content starts with any prefix in starts.
def _split_hunk(hunk: dict[str, Any], starts: list[str]) -> list[dict[str, Any]]:
    def step(parts: list[list[str]], line: str) -> list[list[str]]:
        if parts and parts[-1] and any(line[1:].startswith(prefix) for prefix in starts):
            return [*parts, [line]]
        if not parts:
            return [[line]]
        return [*parts[:-1], [*parts[-1], line]]

    chunks = functools.reduce(step, hunk["lines"], [])
    kept_counts = [sum(1 for line in chunk if not line.startswith("-")) for chunk in chunks]
    offsets = list(itertools.accumulate(kept_counts, initial=0))[:-1]
    return [
        {"file": hunk["file"], "new": hunk["new"] + offset, "lines": chunk}
        for chunk, offset in zip(chunks, offsets)
    ]


# Computes (start_line, end_line, kept_line_count) in the new file for a hunk.
def _span(block: dict[str, Any]) -> tuple[int, int, int]:
    kept = sum(1 for line in block["lines"] if not line.startswith("-"))
    start = block["new"]
    end = start + kept - 1 if kept > 0 else start
    return start, end, kept


# Formats a hunk's new-file line range for headings and tables.
def _format_span(block: dict[str, Any]) -> str:
    start, end, kept = _span(block)
    if kept == 0:
        return f"removed near line {start}" if start > 0 else "deleted"
    if start == end:
        return f"line {start}"
    return f"lines {start}--{end}"


# Formats a compact line span for the page-1 glance table.
def _compact_span(block: dict[str, Any]) -> str:
    start, end, kept = _span(block)
    if kept == 0:
        return f"del@{start}" if start > 0 else "del"
    return f"{start}" if start == end else f"{start}--{end}"


# Normalizes a hunk key into a safe LaTeX hyperref label.
def _label(key: str) -> str:
    return "blk:" + re.sub(r"[^A-Za-z0-9]", "-", key)


# Collects all split hunks, their keys, and changed test files across all sources.
def _collect_blocks(c: Any) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    src_files, tests = _changed_files(c)
    splits = getattr(c, "SPLITS", {})
    raw_hunks = [
        hunk
        for src, rel, shown_name in src_files
        for hunk in _hunks(src, rel, shown_name)
    ]
    blocks = [
        part
        for hunk in raw_hunks
        for part in (_split_hunk(hunk, splits[(hunk["file"], hunk["new"])]) if (hunk["file"], hunk["new"]) in splits else [hunk])
    ]
    keys = [f"{block['file']}:{block['new']}" for block in blocks]
    return blocks, keys, tests


# Extracts one short preview line from a hunk for --list-hunks output.
def _preview_line(block: dict[str, Any]) -> str:
    preferred = next((line[1:].strip() for line in block["lines"] if line.startswith("+") and line[1:].strip()), None)
    fallback = next((line[1:].strip() for line in block["lines"] if line[1:].strip()), "")
    text = preferred if preferred is not None else fallback
    return text[:HUNK_PREVIEW_MAX_CHARS] + ("..." if len(text) > HUNK_PREVIEW_MAX_CHARS else "")


# Prints discovered hunk keys and changed test files without building LaTeX.
def _list_hunks(report_dir: Path) -> None:
    c = _load_content(report_dir)
    blocks, keys, tests = _collect_blocks(c)
    header = f"Discovered {len(keys)} hunks and {len(tests)} changed test files:"
    hunk_lines = [
        f"  {key}  ({_format_span(block)}, {len(block['lines'])} diff lines)  {_preview_line(block)}"
        for key, block in zip(keys, blocks)
    ]
    test_lines = ["Changed test files:", *[f"  {path}" for path in tests]] if tests else ["Changed test files: (none)"]
    print("\n".join([header, *hunk_lines, "", *test_lines]))


# Collects labeled prose strings from content.py for Unicode checks and linting.
def _collect_prose_fields(c: Any) -> list[tuple[str, str]]:
    captured: list[tuple[str, str]] = []

    def capture_section(section_name: str, fn: Any) -> list[tuple[str, str]]:
        if not callable(fn):
            return []
        bucket: list[str] = []

        def fake_md(text: str | None) -> str:
            if text:
                bucket.append(text)
            return ""

        fn(fake_md)
        return [(f"{section_name}[{idx}]", text) for idx, text in enumerate(bucket)]

    blocks_map = getattr(c, "BLOCKS", {})
    small_map = getattr(c, "SMALL", {})
    tests_list = getattr(c, "TESTS", [])
    part_guide = getattr(c, "PART_GUIDE", {})
    part_short = getattr(c, "PART_SHORT", {})
    file_intros = getattr(c, "FILE_INTROS", {})

    direct = [
        ("TITLE", getattr(c, "TITLE", "")),
        ("SUBTITLE", getattr(c, "SUBTITLE", "")),
        ("SUMMARY", getattr(c, "SUMMARY", "")),
        ("SMALL_INTRO", getattr(c, "SMALL_INTRO", "")),
        ("GLANCE_SMALL_TEXT", getattr(c, "GLANCE_SMALL_TEXT", "")),
        ("TESTS_INTRO", getattr(c, "TESTS_INTRO", "")),
        ("SELFCHECK", getattr(c, "SELFCHECK", "")),
        ("GLOSSARY", getattr(c, "GLOSSARY", "")),
        *[(f"PART_GUIDE.{k}", v) for k, v in part_guide.items()],
        *[(f"PART_SHORT.{k}", v) for k, v in part_short.items()],
        *[(f"FILE_INTROS.{k}", v) for k, v in file_intros.items()],
        *[
            (f"BLOCKS[{key}].{field}", entry[field])
            for key, entry in blocks_map.items()
            for field in ("title", "short", "before", "after", "why", "infra")
            if entry.get(field)
        ],
        *[
            (f"SMALL[{key}].{field}", entry[field])
            for key, entry in small_map.items()
            for field in ("title", "short")
            if entry.get(field)
        ],
        *[(f"TESTS[{t.get('file', '?')}].proves", t.get("proves", "")) for t in tests_list],
        *capture_section("system_tex", getattr(c, "system_tex", None)),
        *capture_section("evidence_tex", getattr(c, "evidence_tex", None)),
    ]
    return [*captured, *[(name, text) for name, text in direct if isinstance(text, str) and text.strip()]]


# Prints prose fields extracted from content.py for piping into external linters.
def _dump_prose(report_dir: Path) -> None:
    c = _load_content(report_dir)
    fields = _collect_prose_fields(c)
    print("\n\n".join(text.strip() for _, text in fields))


# Warns about non-ASCII characters in prose that render wrong or blank in T1 LaTeX fonts.
def _check_prose_chars(c: Any) -> None:
    hits = [
        f"  {field}: found {ch!r} (use {replacement})"
        for field, text in _collect_prose_fields(c)
        for ch, replacement in PROSE_UNSAFE_CHARS.items()
        if ch in text
    ]
    if hits:
        print("WARNING: prose contains characters that T1 LaTeX fonts may render wrong or drop:\n" + "\n".join(hits))


# Builds the page-1 blocks-at-a-glance table.
def _build_glance(
    c: Any,
    keys: list[str],
    by_key: dict[str, dict[str, Any]],
    entries: dict[str, dict[str, Any]],
    blocks_map: dict[str, dict[str, Any]],
    small_map: dict[str, dict[str, Any]],
) -> list[str]:
    show_small = getattr(c, "GLANCE_SMALL", True)
    visible_keys = [key for key in keys if show_small or key not in small_map]

    def row(key: str) -> str:
        entry = entries[key]
        filename = by_key[key]["file"].split("/")[-1]
        where = r"{\scriptsize\textsf{%s:%s}}" % (_esc(filename), _compact_span(by_key[key]))
        name = r"\hyperref[%s]{%s}" % (_label(key), _inline(entry["title"])) if key in blocks_map else _inline(entry["title"])
        return r"%s\newline %s & %s \\" % (name, where, _inline(" ".join(entry["short"].split())))

    default_small_text = f"{len(small_map)} more blocks with no new behavior, listed at the end of Part II."
    small_tail = (
        [r"\textit{Small changes} & %s \\" % _inline(getattr(c, "GLANCE_SMALL_TEXT", default_small_text))]
        if (not show_small and small_map)
        else []
    )
    return [
        r"\begin{tabularx}{\linewidth}{>{\raggedright\arraybackslash}p{5.2cm} >{\raggedright\arraybackslash}X}",
        r"\toprule",
        r"Block & In short \\",
        r"\midrule",
        *[row(key) for key in visible_keys],
        *small_tail,
        r"\bottomrule",
        r"\end{tabularx}",
    ]


# Builds the page-1 part guide with automatic page spans.
def _build_guide(c: Any, glance: list[str]) -> str:
    part_guide = getattr(c, "PART_GUIDE", {})

    def item(idx: int, key: str, title: str) -> list[str]:
        text = _md(part_guide.get(key, "")).strip()
        line = r"\item \textbf{\hyperref[ps%d]{Part %d. %s}} {\small(\pagespan{ps%d}{pe%d})}. %s" % (
            idx, idx, title, idx, idx, text
        )
        return [line, r"\par\smallskip{\small " + "\n".join(glance) + "}"] if key == "changes" else [line]

    entries = [line for idx, (key, title) in enumerate(PARTS, SINGLE_ITEM_COUNT) for line in item(idx, key, title)]
    return "\n".join([r"\begin{itemize}[leftmargin=1.2em, itemsep=0.5em]", *entries, r"\end{itemize}"])


# Builds Part II explained block subsections grouped by source file.
def _build_body(
    c: Any,
    keys: list[str],
    by_key: dict[str, dict[str, Any]],
    blocks_map: dict[str, dict[str, Any]],
    hl: dict[str, Any] | None,
) -> str:
    file_intros = getattr(c, "FILE_INTROS", {})
    block_keys = [key for key in keys if key in blocks_map]

    def step(acc: tuple[list[str], str | None], key: str) -> tuple[list[str], str | None]:
        out, current = acc
        block = by_key[key]
        entry = blocks_map[key]
        file_header = (
            [r"\section{\texttt{%s}}" % _esc(block["file"]) + "\n" + _md(file_intros.get(block["file"], ""))]
            if block["file"] != current
            else []
        )
        code_tex = (
            _colored_listing(block["lines"], block["file"], hl, block["new"])
            if hl
            else _listing("\n".join(block["lines"]))
        )
        facets = [
            r"\facet{%s}" % label + " " + _md(entry[field])
            for label, field in (("Before", "before"), ("After", "after"), ("Why", "why"), ("Infrastructure", "infra"))
            if entry.get(field)
        ]
        chunk = [
            *file_header,
            r"\subsection{%s}\label{%s}" % (_inline(entry["title"]), _label(key)),
            _inshort(entry["short"]),
            r"\blockmeta{%s}{%s}" % (_esc(block["file"]), f"{_format_span(block)} of the new version"),
            code_tex,
            *facets,
        ]
        return ([*out, *chunk], block["file"])

    rendered, _ = functools.reduce(step, block_keys, ([], None))
    return "\n\n".join(rendered)


# Builds the Part II Small changes table, merging identical rows within each file.
def _build_small(
    c: Any,
    keys: list[str],
    by_key: dict[str, dict[str, Any]],
    small_map: dict[str, dict[str, Any]],
) -> str:
    small_keys = [key for key in keys if key in small_map]
    if not small_keys:
        return ""

    def group_step(rows: dict[tuple[str, str, str], list[str]], key: str) -> dict[tuple[str, str, str], list[str]]:
        entry = small_map[key]
        group_key = (by_key[key]["file"], entry["title"], " ".join(entry["short"].split()))
        return {**rows, group_key: [*rows.get(group_key, []), _compact_span(by_key[key])]}

    grouped = functools.reduce(group_step, small_keys, {})
    intro = getattr(
        c,
        "SMALL_INTRO",
        "These blocks are imports, renames, or refactors with no new behavior. Read the diff for exact lines.",
    )
    def format_ranges(ranges: list[str]) -> str:
        if all(item.startswith("del") for item in ranges):
            return ", ".join("deleted" if item == "del" else item.replace("del@", "removed near line ") for item in ranges)
        if len(ranges) == SINGLE_ITEM_COUNT and "--" not in ranges[0]:
            return f"line {ranges[0]}"
        return f"lines {', '.join(ranges)}"

    table_rows = [
        r"\textsf{\small %s}\newline{\scriptsize %s} & \textbf{%s.} %s \\"
        % (_breakable(path), format_ranges(ranges), _inline(title), _inline(short))
        for (path, title, short), ranges in grouped.items()
    ]
    return "\n".join(
        [
            r"\section{Small changes}",
            _md(intro),
            r"\begin{xltabular}{\linewidth}{>{\raggedright\arraybackslash}p{4.4cm} >{\raggedright\arraybackslash}X}",
            r"\toprule",
            r"Where & What changed \\",
            r"\midrule",
            r"\endhead",
            *table_rows,
            r"\bottomrule",
            r"\end{xltabular}",
        ]
    )


# Builds the Part III Tests table (or a short note when no test files changed).
def _build_tests(tests_list: list[dict[str, Any]]) -> str:
    if not tests_list:
        return r"\par\smallskip No test files changed in this diff."
    rows = [
        r"\textsf{\scriptsize %s}\newline{\scriptsize %s} & %s \\"
        % (
            _breakable(item["file"]),
            _inline(item.get("kind", "")),
            _md(item["proves"]).replace("\n\n", r"\par "),
        )
        for item in tests_list
    ]
    return "\n".join(
        [
            r"\par\smallskip",
            r"\begin{xltabular}{\linewidth}{>{\raggedright\arraybackslash}p{4.6cm} >{\raggedright\arraybackslash}X}",
            r"\toprule",
            r"Test file & What it proves \\",
            r"\midrule",
            r"\endhead",
            *rows,
            r"\bottomrule",
            r"\end{xltabular}",
        ]
    )


# Validates hunk and test coverage and writes REPORT_DIR/main.tex.
def _build_tex(report_dir: Path) -> Any:
    c = _load_content(report_dir)
    blocks, keys, tests = _collect_blocks(c)
    blocks_map = getattr(c, "BLOCKS", {})
    small_map = getattr(c, "SMALL", {})
    tests_list = getattr(c, "TESTS", [])
    entries = {**blocks_map, **small_map}
    missing = [key for key in keys if key not in entries]
    stray = [key for key in entries if key not in keys]
    both = [key for key in blocks_map if key in small_map]
    documented_tests = {item["file"] for item in tests_list}
    untested = [path for path in tests if path not in documented_tests]
    if missing or stray or both or untested:
        sys.exit(
            "coverage error\n"
            f"  hunks with no entry: {missing}\n"
            f"  entries with no hunk: {stray}\n"
            f"  in both BLOCKS and SMALL: {both}\n"
            f"  changed test files not in TESTS: {untested}\n"
            f"Hunk keys are FILE:NEW_START_LINE. Run with --list-hunks to inspect all {len(keys)} keys."
        )

    _check_prose_chars(c)
    by_key = dict(zip(keys, blocks))
    glance = _build_glance(c, keys, by_key, entries, blocks_map, small_map)
    use_color = getattr(c, "COLOR_CODE", True)
    hl = _highlighting() if use_color else None
    if use_color and not hl:
        print("NOTE: Pygments not installed; code blocks use plain diff styling (install pygments for syntax colors).")

    body_tex = _build_body(c, keys, by_key, blocks_map, hl)
    small_tex = _build_small(c, keys, by_key, small_map)
    changes_parts = [part for part in (_inshort(getattr(c, "PART_SHORT", {}).get("changes", "")), body_tex, small_tex) if part]
    parts = getattr(c, "PART_SHORT", {})
    glossary_text = getattr(c, "GLOSSARY", "")
    glossary_tex = r"\section{Glossary}" + "\n" + _md(glossary_text) if glossary_text and glossary_text.strip() else ""
    fill = {
        "TITLE": _inline(c.TITLE),
        "SUBTITLE": _inline(c.SUBTITLE),
        "AUTHOR": getattr(c, "AUTHOR_TEX", ""),
        "DATE": _esc(c.DATE),
        "SUMMARY": _md(c.SUMMARY),
        "GUIDE": _build_guide(c, glance),
        "SYSTEM": _inshort(parts.get("system", "")) + "\n" + c.system_tex(_md),
        "CHANGES": "\n\n".join(changes_parts),
        "TESTS": _inshort(parts.get("tests", "")) + "\n" + _md(getattr(c, "TESTS_INTRO", "")) + "\n" + _build_tests(tests_list),
        "EVIDENCE": _inshort(parts.get("evidence", "")) + "\n" + c.evidence_tex(_md),
        "CHECK": _md(c.SELFCHECK) + ("\n" + glossary_tex if glossary_tex else ""),
        "HIGHLIGHT": hl["defs"] if hl else "",
    }
    template = TEMPLATE_PATH.read_text()
    rendered = functools.reduce(lambda tex, kv: tex.replace("%%" + kv[0] + "%%", kv[1]), fill.items(), template)
    (report_dir / "main.tex").write_text(rendered)
    print(f"{len(blocks_map)} explained blocks, {len(small_map)} small changes, {len(tests_list)} test files")
    return c


# Counts PDF pages using pymupdf, qpdf, pdfinfo, or uv fallback.
def _count_pages(pdf: Path) -> int | None:
    try:
        import pymupdf

        with pymupdf.open(str(pdf)) as doc:
            return len(doc)
    except ImportError:
        pass
    if shutil.which("qpdf"):
        res = subprocess.run(["qpdf", "--show-npages", str(pdf)], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip().isdigit():
            return int(res.stdout.strip())
    if shutil.which("pdfinfo"):
        res = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True)
        match = re.search(r"^Pages:\s+(\d+)", res.stdout, re.MULTILINE)
        if res.returncode == 0 and match:
            return int(match.group(1))
    if shutil.which("uv"):
        res = subprocess.run(
            ["uv", "run", "-q", "--no-project", "--with", "pymupdf", "python", "-c",
             f"import pymupdf; print(len(pymupdf.open({str(pdf)!r})))"],
            capture_output=True,
            text=True,
        )
        if res.returncode == 0 and res.stdout.strip().isdigit():
            return int(res.stdout.strip())
    return None


# Checks for embedded Type 3 fonts when pymupdf is installed.
def _check_type3_fonts(pdf: Path) -> list[tuple[int, str]]:
    try:
        import pymupdf
    except ImportError:
        return []
    with pymupdf.open(str(pdf)) as doc:
        return [
            (page_idx + SINGLE_ITEM_COUNT, font[3])
            for page_idx, page in enumerate(doc)
            for font in page.get_fonts()
            if str(font[2]).lower() == "type3"
        ]


# Linearizes and validates the PDF with qpdf when installed.
def _linearize_pdf(pdf: Path) -> bool:
    if not shutil.which("qpdf"):
        print("NOTE: qpdf not installed; skipping PDF linearization (install qpdf for better viewer compatibility).")
        return False
    tmp_pdf = pdf.with_suffix(".linearized.pdf")
    lin = subprocess.run(["qpdf", "--linearize", str(pdf), str(tmp_pdf)], capture_output=True, text=True)
    if lin.returncode != 0:
        tmp_pdf.unlink(missing_ok=True)
        sys.exit(f"qpdf --linearize failed:\n{(lin.stdout + lin.stderr).strip()}")
    chk = subprocess.run(["qpdf", "--check", str(tmp_pdf)], capture_output=True, text=True)
    if chk.returncode != 0:
        tmp_pdf.unlink(missing_ok=True)
        sys.exit(f"qpdf --check failed:\n{(chk.stdout + chk.stderr).strip()}")
    tmp_pdf.replace(pdf)
    return True


# Renders every PDF page to PNG images for visual inspection.
def _render_pages(pdf: Path, out_dir: Path, dpi: int) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        import pymupdf

        with pymupdf.open(str(pdf)) as doc:
            paths = [
                (out_dir / f"page-{idx + SINGLE_ITEM_COUNT:02d}.png", page.get_pixmap(dpi=dpi))
                for idx, page in enumerate(doc)
            ]
            list(map(lambda item: item[1].save(str(item[0])), paths))
            print(f"Rendered {len(paths)} pages to {out_dir}")
            return
    except ImportError:
        pass
    if shutil.which("pdftoppm"):
        res = subprocess.run(["pdftoppm", "-png", "-r", str(dpi), str(pdf), str(out_dir / "page")], capture_output=True, text=True)
        if res.returncode == 0:
            count = len(list(out_dir.glob("page-*.png")))
            print(f"Rendered {count} pages to {out_dir}")
            return
    if shutil.which("uv"):
        script = (
            f"import pymupdf; from pathlib import Path; "
            f"d=pymupdf.open({str(pdf)!r}); o=Path({str(out_dir)!r}); "
            f"[d[i].get_pixmap(dpi={dpi}).save(str(o / f'page-{{i+1:02d}}.png')) for i in range(len(d))]; "
            f"print(len(d))"
        )
        res = subprocess.run(["uv", "run", "-q", "--no-project", "--with", "pymupdf", "python", "-c", script], capture_output=True, text=True)
        if res.returncode == 0:
            print(f"Rendered {res.stdout.strip()} pages to {out_dir}")
            return
    sys.exit("Could not render pages: install pymupdf, poppler (pdftoppm), or uv.")


# Compiles main.tex with tectonic and checks warnings, page budget, fonts, and linearization.
def _compile_pdf(report_dir: Path, c: Any, linearize: bool, render_dir: Path | None, dpi: int) -> None:
    if not shutil.which("tectonic"):
        sys.exit(
            "tectonic not found. Install it with `brew install tectonic` on macOS "
            "or see https://tectonic-typesetting.github.io/"
        )
    res = subprocess.run(["tectonic", "-X", "compile", "main.tex"], cwd=report_dir, capture_output=True, text=True)
    log_lines = (res.stdout + "\n" + res.stderr).splitlines()
    errs = [line for line in log_lines if line.startswith("error")]
    if res.returncode != 0 or errs:
        sys.exit("tectonic failed:\n" + "\n".join(errs or log_lines[-STDERR_TAIL_LINES:]))

    undefined = sorted({line.strip() for line in log_lines if "undefined" in line.lower()})
    overfull = sorted({line.strip() for line in log_lines if "overfull \\hbox" in line.lower()})
    missing_glyphs = sorted({line.strip() for line in log_lines if "could not represent" in line.lower()})
    if undefined:
        print(
            "WARNING: undefined references (page 1 may show ??; if Part V fills the last page, cut or add one line):\n  "
            + "\n  ".join(undefined)
        )
    if overfull:
        print(f"WARNING: {len(overfull)} Overfull \\hbox warnings:\n  " + "\n  ".join(overfull))
    if missing_glyphs:
        print("WARNING: font glyph issues (replace non-ASCII punctuation in prose):\n  " + "\n  ".join(missing_glyphs))

    pdf = report_dir / f"{c.NAME}.pdf"
    (report_dir / "main.pdf").replace(pdf)
    linearized = _linearize_pdf(pdf) if linearize else False
    pages = _count_pages(pdf)
    budget = getattr(c, "PAGE_BUDGET", DEFAULT_PAGE_BUDGET)
    status_parts = [
        f"{pages if pages is not None else '?'} pages",
        f"budget {budget}",
        "linearized" if linearized else "unlinearized",
    ]
    print(f"{pdf} ({', '.join(status_parts)})")
    if pages is not None and pages > budget:
        print("WARNING: over the page budget. Fit page 1 first, move secondary blocks to SMALL, or trim facets.")

    type3 = _check_type3_fonts(pdf)
    if type3:
        print("WARNING: Type 3 fonts detected (can break web/mobile PDF viewers): " + ", ".join(f"p.{p}:{n}" for p, n in type3))

    if render_dir is not None:
        _render_pages(pdf, render_dir, dpi)


# Parses CLI flags and runs the requested builder action.
def main() -> None:
    parser = argparse.ArgumentParser(description="Build a comprehension gap report PDF from git diffs and content.py.")
    parser.add_argument("report_dir", type=Path, help="Directory containing content.py")
    parser.add_argument("--list-hunks", action="store_true", help="List all discovered hunk keys and changed test files")
    parser.add_argument("--tex-only", action="store_true", help="Write main.tex without running tectonic")
    parser.add_argument("--dump-prose", action="store_true", help="Print extracted prose text to stdout for linting")
    parser.add_argument("--no-linearize", action="store_true", help="Skip qpdf linearization after PDF compilation")
    parser.add_argument("--render-pages", type=Path, default=None, help="Render each PDF page to PNG inside this directory")
    parser.add_argument("--dpi", type=int, default=DEFAULT_RENDER_DPI, help=f"PNG render DPI (default {DEFAULT_RENDER_DPI})")
    args = parser.parse_args()

    report_dir = args.report_dir.expanduser().resolve()
    if args.list_hunks:
        _list_hunks(report_dir)
        return
    if args.dump_prose:
        _dump_prose(report_dir)
        return
    c = _build_tex(report_dir)
    if not args.tex_only:
        _compile_pdf(report_dir, c, linearize=not args.no_linearize, render_dir=args.render_pages, dpi=args.dpi)


if __name__ == "__main__":
    main()
