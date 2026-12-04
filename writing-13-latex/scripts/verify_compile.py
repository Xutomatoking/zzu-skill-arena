#!/usr/bin/env python3
"""Verify a trusted generated project with the platform's TeX executables."""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import contextlib
from pathlib import Path

from check_tex import check_project, template_files

FILE_ERROR = re.compile(r"^(.+?\.(?:tex|sty|cls|bbl|bib)):(\d+):\s*(.*)$")
LINE = re.compile(r"^l\.(\d+)\s", re.MULTILINE)
OPEN_TEX = re.compile(r'\(\s*"?([^"()\r\n]+?\.tex)(?=["\s)])')
UNDEFINED = re.compile(
    r"(?im)^(?:Package \S+|LaTeX) Warning: (?:Citation|Reference)\s+[^\n]+"
    r"(?:\n(?![^\n]*Warning:)[^\n]+)?\s+undefined\b.*$",
)
UNDEFINED_SUMMARY = re.compile(
    r"(?<!\bno )(?<!\b0 )\bundefined\s+(?:cross[- ]?)?(?:references|citations)"
    r"\b(?!\s*[:=]\s*0\b)|\b(?:references|citations)\s+(?:are\s+)?undefined\b",
    re.IGNORECASE,
)
RERUN = re.compile(r"\brerun\b.*(?:cross-references|citations|labels)|"
                   r"label\(s\) may have changed", re.IGNORECASE)
MISSING_FILE = re.compile(r"\bFile\s+[`'\"‘“]?([^\r\n]+?)[`'\"’”]?\s+not found\b", re.IGNORECASE)
MISSING_BIB_STYLE = re.compile(r"\bI couldn't open style file\s+(\S+)", re.IGNORECASE)


def classify(message):
    lower = message.lower()
    if "not found" in lower and any(ext in lower for ext in (".sty", ".cls", ".bst")):
        return "missing_package", "Install the named dependency or generate a package-free copy."
    if any(part in lower for part in ("alignment tab", "macro parameter", "missing $ inserted")):
        return "unescaped_special", "Check the indicated text or math boundary and escape literal symbols."
    if "\\begin" in lower or "ended by \\end" in lower:
        return "unclosed_environment", "Pair begin/end in the indicated source and rerun the static checker."
    if "unicode character" in lower:
        return "unicode_font", "Use a Unicode engine with fonts covering the input."
    return "tex_error", "Inspect the reported source context and surrounding log lines."


def locate_errors(log):
    errors = []
    for match in re.finditer(r"(?m)^.*$", log):
        text = match.group()
        file_error = FILE_ERROR.match(text)
        if file_error:
            source, line, message = file_error.groups()
            source = source.removeprefix("./").removeprefix(".\\")
        elif text.startswith("! "):
            source, message = None, text[2:]
            following = re.split(r"\n(?:! |[^\n]+\.tex:\d+:)", log[match.end():], maxsplit=1)[0]
            context = LINE.search(following)
            line = context.group(1) if context else None
            # Only trust a file opening on the immediately preceding log line.
            preceding = log[:match.start()].rstrip("\r\n").rsplit("\n", 1)[-1]
            opened = list(OPEN_TEX.finditer(preceding))
            if opened and ")" not in preceding[opened[-1].end():]:
                source = opened[-1].group(1).removeprefix("./").removeprefix(".\\")
        else:
            continue
        code, action = classify(message)
        errors.append({"file": source, "line": int(line) if line else None, "code": code,
                       "message": message, "action": action})
    return errors


def run(command, cwd, env=None):
    # A descendant holding a pipe open can delay timeout handling on Windows.
    with tempfile.TemporaryFile(dir=cwd) as output:
        try:
            completed = subprocess.run(command, cwd=cwd, stdout=output,
                                       stderr=subprocess.STDOUT, timeout=90, check=False, env=env)
            code, suffix = completed.returncode, ""
        except subprocess.TimeoutExpired:
            code, suffix = 124, "\nProcess timed out.\n"
        except OSError as error:
            return 127, str(error)
        output.seek(0)
        return code, output.read().decode("utf-8", errors="replace") + suffix


def diagnostic(code, message, file=None, line=None):
    return {"file": file, "line": line, "code": code, "message": message}


def run_bibtex(stem, build, platform_work, bibtex, work):
    # A platform wrapper may write the auxiliary files to its work directory.
    cwd = platform_work if (platform_work / (stem + ".aux")).is_file() else build
    env = dict(os.environ)
    env["BIBINPUTS"] = str(build) + os.pathsep + env.get("BIBINPUTS", "")
    code, log = run([bibtex, stem], cwd, env=env)
    (work / "bibtex.log").write_text(log, encoding="utf-8")
    errors = []
    if code == 124:
        errors.append(diagnostic("compile_timeout", "BibTeX exceeded the 90-second timeout."))
    elif code:
        locations = re.finditer(r"(?m)^(.+?)---line (\d+) of file (.+)$", log)
        errors = [diagnostic("bibtex_error", message.strip(), file.strip(), int(line))
                  for message, line, file in (match.groups() for match in locations)]
        if not errors:
            errors.append(diagnostic("bibtex_error", log.strip()[-1500:] or f"Exit code {code}"))
    return {"exit_code": code, "log": "bibtex.log", "summary": log.strip()[-1000:]}, errors


def _ensure_tex_env():
    """把常见 TeX 安装目录加入 PATH；MiKTeX 在管理员会话下需要显式放行。"""
    import os
    os.environ.setdefault("MIKTEX_ADMIN", "1")
    os.environ.setdefault("MIKTEX_AUTOINSTALL", "1")
    roots = [
        os.path.expandvars(r"%LOCALAPPDATA%\Programs\MiKTeX\miktex\bin\x64"),
        r"C:\Program Files\MiKTeX\miktex\bin\x64",
    ]
    path = os.environ.get("PATH", "")
    for root in roots:
        if os.path.isdir(root) and root not in path:
            path = root + os.pathsep + path
    os.environ["PATH"] = path



@contextlib.contextmanager
def _SafeTemp(work):
    """固定构建目录；避免临时目录在受限环境下被拒写。"""
    path = Path(work) / "latex-build"
    path.mkdir(parents=True, exist_ok=True)
    try:
        yield path
    finally:
        pass
def verify(main, work, passes=3, engine=None, *, static=None, pdf_target=None, assets=None):
    main, work = main.resolve(), work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    _ensure_tex_env()
    static = check_project(main) if static is None else static
    report = {"status": "skipped", "engine": None, "pdf": None,
              "compilation_status": "compile_unverified", "compile_runs": [], "runs": [],
              "missing_files": [],
              "unverified_reason": "Static validation failed; TeX was not run.",
              "diagnostics": static["diagnostics"], "comparison": None}
    if static["diagnostics"]:
        return report
    if assets is None:
        assets = [*template_files(main.parent, output=work),
                  *(path.name for path in main.parent.glob("*.bib") if path.is_file())]
    files = sorted(set(static["files_checked"]).union(assets))
    needs_bibtex = any(file.lower().endswith(".bib") for file in files)
    candidates = (engine,) if engine else ("pdflatex", "latex-compiler")
    for candidate in candidates:
        executable = shutil.which(candidate)
        if executable:
            engine = candidate
            break
    else:
        report["status"] = "unavailable"
        report["reason"] = "no TeX toolchain"
        report["unverified_reason"] = "Static validation passed; no TeX toolchain was found."
        report["diagnostics"] = [
            diagnostic("missing_tool", f"Compiler not found on PATH: {candidate}", main.name)
            for candidate in candidates
        ]
        if needs_bibtex and not shutil.which("bibtex"):
            report["diagnostics"].append(diagnostic(
                "missing_tool", "BibTeX not found on PATH for the standalone bibliography build",
                main.name))
        return report
    report["engine"] = engine
    report["unverified_reason"] = "TeX did not produce a verified deliverable PDF."
    bibtex = shutil.which("bibtex") if needs_bibtex else None
    stem = main.stem
    with _SafeTemp(work) as scratch:
        build = Path(scratch)
        platform_work = build / "platform"
        is_platform = engine == "latex-compiler"
        if is_platform:
            platform_work.mkdir()
            command = [executable, "--main", main.name, "--work", str(platform_work)]
        else:
            command = [executable, "-interaction=nonstopmode", "-halt-on-error",
                       "-file-line-error", "-no-shell-escape", main.name]
        folders = (platform_work, build) if is_platform else (build,)
        log_paths = [folder / (stem + ".log") for folder in folders]
        pdf_paths = [folder / (stem + ".pdf") for folder in folders]
        for name in files:
            target = build / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(main.parent / name, target)
        for index in range(1, min(passes, 3) + 1):
            for path in log_paths + pdf_paths:
                path.unlink(missing_ok=True)
            code, stdout = run(command, build)
            file_logs = [path.read_text(encoding="utf-8", errors="replace")
                         for path in log_paths if path.is_file()]
            # The wrapper and the TeX log can each carry unique diagnostics.
            log = "\n".join([stdout, *file_logs]).strip()
            name = f"latex-pass-{index}.log"
            (work / name).write_text(log + "\n", encoding="utf-8")
            errors = []
            for error in locate_errors(log):
                if error not in errors:
                    errors.append(error)
            missing_files = list(dict.fromkeys(MISSING_FILE.findall(log)))
            report["missing_files"].extend(missing_files)
            for filename in missing_files:
                errors.append(diagnostic("missing_required_file", f"TeX file not found: {filename}",
                                         main.name))
            if code == 124:
                errors.append(diagnostic("compile_timeout",
                                         f"TeX pass {index} exceeded the 90-second timeout.", main.name))
            warnings = list(dict.fromkeys(" ".join(match.split()) for match in UNDEFINED.findall(log)))
            unresolved = bool(warnings or UNDEFINED_SUMMARY.search(log))
            if unresolved and not warnings:
                warnings.append("The compiler reported undefined references or citations.")
            for warning in warnings:
                line = re.search(r"on input line (\d+)", warning)
                errors.append(diagnostic("undefined_reference", warning,
                                         line=int(line.group(1)) if line else None))
            rerun = bool(RERUN.search(log))
            pdf = next((path for path in pdf_paths if path.is_file()), None)
            pages = re.findall(r"Output written on .+?\((\d+)\s+pages?", log, re.DOTALL)
            page_count = int(pages[-1]) if pages else None
            if pdf:
                with pdf.open("rb") as stream:
                    if stream.read(5) != b"%PDF-" or page_count == 0:
                        pdf = None
            summary = {"pass": index, "engine": engine, "exit_code": code, "log": name,
                       "summary": log[-1000:],
                       "undefined_count": len(warnings), "undefined_in_log": unresolved,
                       "cross_reference_rerun": rerun, "pdf_pages": (page_count or 0) if pdf else 0,
                       "diagnostics": errors}
            report["compile_runs"].append(summary)
            report["runs"].append({key: summary[key] for key in ("pass", "exit_code", "pdf_pages")})
            if code or any(error["code"] != "undefined_reference" for error in errors):
                if code and not any(error["code"] != "undefined_reference" for error in errors):
                    errors.append(diagnostic("engine_error", log[-1000:] or f"Exit code {code}",
                                             main.name))
                break
            if index == 1 and needs_bibtex:
                if bibtex:
                    summary["bibtex"], bib_errors = run_bibtex(stem, build, platform_work, bibtex, work)
                    errors.extend(bib_errors)
                    bib_log = (work / "bibtex.log").read_text(encoding="utf-8")
                    missing_files = list(dict.fromkeys(MISSING_FILE.findall(bib_log)
                                                       + MISSING_BIB_STYLE.findall(bib_log)))
                    report["missing_files"].extend(missing_files)
                    for filename in missing_files:
                        errors.append(diagnostic("missing_required_file",
                                                 f"BibTeX file not found: {filename}", main.name))
                    if bib_errors or missing_files:
                        break
                elif not is_platform:
                    errors.append(diagnostic("missing_tool", "BibTeX not found on PATH", main.name))
                    break
                else:
                    summary["bibtex"] = {"status": "delegated_to_platform"}
            if index == min(passes, 3) and index >= (3 if needs_bibtex else 2) and not unresolved and not rerun:
                if pdf and page_count is not None and page_count >= 2:
                    target = pdf_target or work / (stem + ".pdf")
                    try:
                        shutil.copyfile(pdf, target)
                    except OSError as error:
                        errors.append(diagnostic("pdf_delivery_failed", str(error), target.name))
                    else:
                        report["status"] = "compiled"
                        report["pdf"] = str(target)
                        report["compilation_status"] = "verified"
                        report["unverified_reason"] = None
                else:
                    errors.append(diagnostic("pdf_page_gate",
                                             "The final pass must produce a PDF with at least two verified pages.",
                                             main.name))
                break
    runs = report["compile_runs"]
    if runs:
        baseline, final = runs[0], runs[-1]
        report["diagnostics"] = final["diagnostics"]
        report["comparison"] = {
            "first_pass_undefined": baseline["undefined_count"],
            "final_pass_undefined": final["undefined_count"],
            "first_pass_meets_output_gate": bool(
                baseline["exit_code"] == 0 and baseline["pdf_pages"] >= 2
                and not baseline["undefined_in_log"] and not baseline["cross_reference_rerun"]
                and not baseline["diagnostics"]
            ),
            "final_pass_meets_output_gate": report["compilation_status"] == "verified",
            "additional_passes": len(runs) - 1,
        }
        if report["status"] != "compiled":
            report["status"] = "failed"
            report["compilation_status"] = "not_converged"
            if not report["diagnostics"]:
                report["diagnostics"].append(diagnostic(
                    "rerun_required", "The pass limit was reached before convergence", main.name))
            report["unverified_reason"] = next(
                (item["message"] for item in report["diagnostics"] if item["code"] == "compile_timeout"),
                report["diagnostics"][-1]["message"],
            )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--main", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--engine", choices=("latex-compiler", "pdflatex", "xelatex"))
    parser.add_argument("--passes", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args()
    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    report = verify(args.main.resolve(), work, args.passes, args.engine)
    path = work / "compile-report.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(path)
    return int(report["compilation_status"] != "verified")


if __name__ == "__main__":
    raise SystemExit(main())





