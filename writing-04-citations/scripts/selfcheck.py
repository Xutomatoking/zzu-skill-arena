#!/usr/bin/env python3
"""Run local, reversible checks; exit nonzero when a required invariant fails."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import List

sys.dont_write_bytecode = True
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from bibparse import evidence, parse_bibtex
from citeresolve import resolve_citations, split_sentences
from dedupe import compare_records, deduplicate
from format_convert import convert_record
from renumber import renumber_document
from verify import audit_sources, validate_result


def require(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run_unit_checks() -> List[str]:
    passed = []
    text = "Body claim [2]. Another claim [1].\nFigure 1: prior result [2].\nTable 1: data [1-2].\n\n## References\n[1] First reference.\n[2] Second reference.\n\n## Appendix\nAdditional comparison [2].\n"
    numbered = renumber_document(text, "fixture.md")
    require(numbered["old_to_new"] == {"2": 1, "1": 2}, "first-appearance mapping failed")
    require(numbered["continuous"], "numbering is not continuous")
    require(numbered["cross_references_resolved"], "cross reference did not resolve")
    require(numbered["occurrences_by_zone"]["figure_caption"] == 1, "figure caption was not processed")
    require(numbered["occurrences_by_zone"]["table_note"] == 1, "table note was not processed")
    require(numbered["occurrences_by_zone"]["appendix"] == 1, "appendix was not processed")
    require(numbered["occurrences_by_zone"]["reference_list"] == 2, "reference entries were not synchronized")
    require("## References\n[1] Second reference.\n[2] First reference." in numbered["revised_text"], "reference entries were not sorted")
    passed.append("number continuity and five-zone synchronization")

    bib = "@article{a1,\n author = {Doe, Jane},\n title = {A reproducible citation test},\n year = {2024},\n doi = {10.1000/example},\n custom = {keep-me}\n}"
    records, issues = parse_bibtex(bib, "fixture.bib")
    require(len(records) == 1 and not issues, "BibTeX parse failed")
    converted = convert_record(records[0], "bibtex")
    require(converted["round_trip"]["zero_field_loss"], "BibTeX round-trip lost fields")
    require(converted["round_trip"]["recovered_fields"].get("custom") == "keep-me", "unknown BibTeX field was lost")
    passed.append("BibTeX round-trip with unknown-field preservation")

    gbt = convert_record(records[0], "gbt7714")
    apa = convert_record(records[0], "apa")
    require(gbt["round_trip"]["recovered_fields"].get("title") == "A reproducible citation test", "GB/T 7714 reverse parsing failed")
    require(apa["round_trip"]["recovered_fields"].get("title") == "A reproducible citation test", "APA reverse parsing failed")
    require("custom" in gbt["round_trip"]["missing_fields"] and "custom" in apa["round_trip"]["missing_fields"], "plain-text conversion did not report omitted fields")
    audit = audit_sources(records, [])
    require(len(audit[0]["field_checks"]) == 5, "five-field source audit is incomplete")
    passed.append("GB/T 7714 and APA reverse checks plus five-field source audit")

    manuscript = "A reproducible citation test establishes the baseline. Other unrelated prose."
    found = resolve_citations(manuscript, records, "fixture.md")
    require(found and found[0]["bibkey"] == "a1", "sentence-level title matching failed")
    sentence = split_sentences(manuscript, "fixture.md")[0]
    start = sentence["evidence"]["char_start"]
    end = sentence["evidence"]["char_end"]
    require(manuscript[start:end] == sentence["evidence"]["quote"], "evidence cannot be re-sliced")
    fallback = resolve_citations("Two claims. Another claim. [@a1]", records, "fixture.md")
    require(len(fallback) == 1 and fallback[0]["placement"] == "paragraph_end_fallback", "paragraph-end placement was not labeled")
    require(fallback[0]["action"] == "review", "paragraph-end placement was treated as a confirmed sentence citation")
    passed.append("sentence-level citation and exact evidence slicing")

    other = {"key": "a2", "entry_type": "article", "fields": {"author": "Doe, Jane", "title": "A different title", "year": "2024"}}
    require(compare_records(records[0], other)["decision"] == "review", "author-year-only match should require review")
    same_doi_conflict = {"key": "a3", "entry_type": "article", "fields": {"author": "Doe, Jane", "title": "A reproducible citation test", "year": "2023", "doi": "10.1000/example"}}
    require(compare_records(records[0], same_doi_conflict)["decision"] == "conflict", "same-DOI year conflict was not retained")
    deduplicated = deduplicate([records[0], other, same_doi_conflict])
    require(deduplicated["merge_count"] == 0, "uncertain records were merged")
    passed.append("precision-first deduplication and conflict retention")
    return passed


def run_entry_check(temp: Path, passed: List[str]) -> None:
    input_dir = temp / "input"
    out_dir = temp / "output"
    work_dir = temp / "work"
    input_dir.mkdir()
    (input_dir / "case.json").write_text(json.dumps({
        "case_id": "selfcheck",
        "output_contract": {"citations": "array", "编号映射": "array", "核验结果": "object"}
    }, ensure_ascii=False), encoding="utf-8")
    (input_dir / "task.md").write_text("检查引用并输出 BibTeX。", encoding="utf-8")
    manuscript = "Documented result \\cite{a1}.\n\n## References\n[1] Example entry.\n"
    bib = "@article{a1, author={Doe, Jane}, title={Documented result}, year={2024}}"
    (input_dir / "manuscript.md").write_text(manuscript, encoding="utf-8")
    (input_dir / "references.bib").write_text(bib, encoding="utf-8")
    command = [sys.executable, "-B", str(ROOT / "src" / "reproduce.py"), "--input", str(input_dir), "--out", str(out_dir), "--work", str(work_dir)]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    first = subprocess.run(command, capture_output=True, text=True, env=env, timeout=45)
    require(first.returncode == 0, "entry point failed: " + first.stderr)
    result_path = out_dir / "result.json"
    initial_bytes = result_path.read_bytes()
    result = json.loads(initial_bytes.decode("utf-8"))
    require(result["case_id"] == "selfcheck", "case_id was not preserved")
    require(all(field in result for field in ("citations", "编号映射", "核验结果")), "output contract field missing")
    require(result["citations"][0]["bibkey"] == "a1", "explicit citation did not resolve")
    require(len(result["citations"]) == 1, "one explicit citation was counted more than once")
    report = validate_result(result, {"manuscript.md": manuscript, "references.bib": bib, "case.json": (input_dir / "case.json").read_text(encoding="utf-8"), "task.md": "检查引用并输出 BibTeX。"}, {"a1"})
    require(report["valid"], "generated result failed verification: " + json.dumps(report, ensure_ascii=False))
    second = subprocess.run(command, capture_output=True, text=True, env=env, timeout=45)
    require(second.returncode == 0 and result_path.read_bytes() == initial_bytes, "identical input did not produce deterministic output")
    passed.append("entry contract, citation resolution, validation, and determinism")

    (input_dir / "references.bib").write_text("@article{broken,", encoding="utf-8")
    degraded = subprocess.run(command, capture_output=True, text=True, env=env, timeout=45)
    require(degraded.returncode == 0, "degraded input crashed the entry process")
    degraded_result = json.loads(result_path.read_text(encoding="utf-8"))
    require(degraded_result["status"] in {"partial", "failed"}, "bad BibTeX did not degrade status")
    passed.append("malformed-input graceful degradation")


def main() -> int:
    try:
        passed = run_unit_checks()
        with tempfile.TemporaryDirectory(prefix="reference-skill-selfcheck-") as directory:
            run_entry_check(Path(directory), passed)
    except Exception as exc:
        print("SELFCHECK FAILED: %s" % exc, file=sys.stderr)
        return 1
    for name in passed:
        print("PASS: " + name)
    print("PASS: %d check groups" % len(passed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
