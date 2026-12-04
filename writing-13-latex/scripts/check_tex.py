#!/usr/bin/env python3
"""Static checks for the supported article subset. This is not a TeX engine."""

import argparse
import json
import re
from pathlib import Path

BIB_ENTRY = re.compile(
    r"(?mi)^[ \t]*@(?!comment\b|preamble\b|string\b)[a-z]+\s*[{(]\s*([^,\s{}()]+)\s*,"
)
TOKEN = re.compile(
    r"\\(?:[a-zA-Z@]+\*?|[^\n])|\$\$|[{}%&_#$\n]"
)
GROUP = re.compile(r"\s*\{([^{}\n]*)\}")
OPTIONAL = re.compile(r"\s*\[[^\]\n]*\]")
SEARCH_PATH = re.compile(r"\\input@path\{(?:\{[^{}\n]+/\})+\}(?=$)", re.MULTILINE)
INCLUDE = {"input", "include", "bibliography"}
CITES = {"cite", "citep", "citet", "citealp", "citealt", "citeauthor", "citeyear", "nocite"}
MATH = {"math", "displaymath", "equation", "align", "aligned", "alignat", "gather",
        "multline", "split", "array", "matrix", "pmatrix", "bmatrix", "vmatrix", "cases",
        "eqnarray"}
ALIGNMENT = {"tabular", "tabularx", "longtable", "array", "align", "alignat", "aligned",
             "split", "matrix", "pmatrix", "bmatrix", "vmatrix", "cases", "eqnarray"}


def bib_keys(text):
    return [match.group(1) for match in BIB_ENTRY.finditer(text)]


def template_files(root, *, output=None):
    """Find case template assets, excluding a nested output directory on reruns."""
    root = Path(root).resolve()
    excluded = Path(output).resolve() if output is not None else root
    exclude_output = excluded != root and excluded.is_relative_to(root)
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*")
                  if (path.suffix.lower() in {".cls", ".sty"}
                      or path.is_relative_to(root / "template"))
                  and not (exclude_output and path.is_relative_to(excluded))
                  and path.is_file() and path.resolve().is_relative_to(root))


def check_project(entry):
    entry = Path(entry).resolve()
    root = entry.parent
    diagnostics = []
    labels = {}
    citations = {}
    references = []
    visited = set()
    active = set()

    def report(path, line, code, message):
        diagnostics.append({"file": path.relative_to(root).as_posix(), "line": line,
                            "code": code, "message": message})

    def scan(path):
        visited.add(path)
        active.add(path)
        try:
            source = path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as error:
            report(path, 1, "unreadable_file", str(error))
            active.remove(path)
            return
        if path.suffix == ".bib":
            for match in BIB_ENTRY.finditer(source):
                key = match.group(1)
                if key in citations:
                    report(path, source.count("\n", 0, match.start()) + 1,
                           "duplicate_citation", key)
                citations[key] = path
            active.remove(path)
            return

        environments = []
        braces = []
        math = None
        line = 1
        previous = 0
        cursor = 0
        while match := TOKEN.search(source, cursor):
            start, cursor = match.span()
            line += source.count("\n", previous, start)
            previous = start
            token = match.group()
            if token == "%":
                # The supported convention is a whole-line comment or whitespace before %.
                if start and not source[start - 1].isspace():
                    report(path, line, "unescaped_special", "Use \\% for a literal percent sign")
                newline = source.find("\n", cursor)
                cursor = len(source) if newline < 0 else newline
                continue
            if token == r"\verb" or token == r"\verb*":
                delimiter = source[cursor:cursor + 1]
                end = source.find(delimiter, cursor + 1) if delimiter else -1
                if end < 0 or "\n" in source[cursor:end]:
                    report(path, line, "unclosed_verbatim", "Missing verb delimiter")
                else:
                    cursor = end + 1
                continue
            command = token[1:].rstrip("*") if token.startswith("\\") else ""
            search_path = SEARCH_PATH.match(source, cursor) if command == "def" else None
            if search_path:
                cursor = search_path.end()
                continue
            if command == "documentclass":
                option = OPTIONAL.match(source, cursor)
                group = GROUP.match(source, option.end() if option else cursor)
                if group:
                    cursor = group.end()
                    name = group.group(1).strip()
                    if not name:
                        report(path, line, "missing_argument", token)
                    elif "/" in name or "\\" in name:
                        local_class = (root / (name + ".cls")).resolve()
                        if not local_class.is_relative_to(root) or not local_class.is_file():
                            report(path, line, "missing_class", f"Local document class missing: {name}.cls")
                else:
                    report(path, line, "missing_argument", token)
                continue
            if command in INCLUDE | CITES | {"begin", "end", "label", "ref", "pageref", "eqref"}:
                arg_start = cursor
                if command in CITES:
                    for _ in range(2):
                        option = OPTIONAL.match(source, arg_start)
                        if option:
                            arg_start = option.end()
                group = GROUP.match(source, arg_start)
                if not group:
                    report(path, line, "missing_argument", token)
                    continue
                cursor = group.end()
                value = group.group(1).strip()
                if command == "begin":
                    environments.append((value, line))
                    if value in {"verbatim", "verbatim*"}:
                        end = source.find(r"\end{" + value + "}", cursor)
                        if end >= 0:
                            cursor = end
                elif command == "end":
                    if not environments or environments[-1][0] != value:
                        expected = environments[-1][0] if environments else "(none)"
                        report(path, line, "mismatched_environment",
                               f"End of {value}; open environment is {expected}")
                    else:
                        environments.pop()
                elif command in INCLUDE:
                    suffix = ".bib" if command == "bibliography" else ".tex"
                    for name in value.split(","):
                        name = name.strip()
                        if not name:
                            report(path, line, "missing_include", token)
                            continue
                        child = (root / (name if name.endswith(suffix) else name + suffix)).resolve()
                        if not child.is_relative_to(root) or not child.is_file():
                            report(path, line, "missing_include", name)
                        elif child in active:
                            report(path, line, "include_cycle", name)
                        elif child not in visited:
                            scan(child)
                elif command == "label":
                    if not value or value in labels:
                        report(path, line, "invalid_label", value)
                    labels[value] = path
                elif not (command == "nocite" and value == "*"):
                    kind = "citation" if command in CITES else "reference"
                    references.extend((path, line, kind, key.strip()) for key in value.split(","))
            elif token == "{":
                braces.append(line)
            elif token == "}":
                if braces:
                    braces.pop()
                else:
                    report(path, line, "unmatched_brace", "Closing brace without opening brace")
            elif token in {"$", "$$", r"\(", r"\)", r"\[", r"\]"}:
                opening = {r"\(": r"\)", r"\[": r"\]"}
                if token == math:
                    math = None
                elif math or token in {r"\)", r"\]"}:
                    report(path, line, "mismatched_math", token)
                else:
                    math = opening.get(token, token)
            elif token == "#" or (
                token == "_" and not math and not any(name.rstrip("*") in MATH
                                                     for name, _ in environments)
            ) or (
                token == "&" and not any(name.rstrip("*") in ALIGNMENT for name, _ in environments)
            ):
                report(path, line, "unescaped_special", f"Use \\{token} for literal {token}")
        for opening_line in braces:
            report(path, opening_line, "unmatched_brace", "Unclosed opening brace")
        for name, opening_line in environments:
            report(path, opening_line, "unclosed_environment", name)
        if math:
            report(path, line, "unclosed_math", math)
        active.remove(path)

    scan(entry)
    for path, line, kind, key in references:
        keys = citations if kind == "citation" else labels
        if not key or key not in keys:
            report(path, line, "undefined_" + kind, key)
    return {"status": "failed" if diagnostics else "passed",
            "files_checked": sorted(path.relative_to(root).as_posix() for path in visited),
            "citation_keys": sorted(citations),
            "cited_keys": sorted({key for _, _, kind, key in references if kind == "citation"}),
            "labels": sorted(labels),
            "diag": diagnostics,
            "diagnostics": diagnostics}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("main", type=Path, help="Path to main.tex or its parent directory")
    args = parser.parse_args()
    main_path = args.main / "main.tex" if args.main.is_dir() else args.main
    report = check_project(main_path)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
