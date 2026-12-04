#!/usr/bin/env python3
"""Offline source slicing, cross-reference, and metadata consistency checks."""
from __future__ import annotations

import argparse
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, Iterator, List, Sequence, Set, Tuple
from xml.etree import ElementTree as ET

from bibparse import parse_library
from renumber import renumber_document

_REQUIRED_EVIDENCE = ("source_file", "char_start", "char_end", "quote")


def _walk(value: Any, path: str = "$") -> Iterator[Tuple[str, Dict[str, Any]]]:
    if isinstance(value, dict):
        if all(name in value for name in _REQUIRED_EVIDENCE):
            yield path, value
        for key, item in value.items():
            yield from _walk(item, path + "." + str(key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, path + "[%d]" % index)


def validate_evidence(result: Dict[str, Any], source_texts: Dict[str, str]) -> List[Dict[str, Any]]:
    issues = []
    checked = 0
    for path, item in _walk(result):
        source = item.get("source_file")
        if source not in source_texts:
            issues.append({"code": "missing_evidence_source", "path": path, "source_file": source})
            continue
        start, end, quote = item.get("char_start"), item.get("char_end"), item.get("quote")
        if not isinstance(start, int) or not isinstance(end, int) or start < 0 or end < start or not isinstance(quote, str):
            issues.append({"code": "invalid_evidence_offsets", "path": path})
            continue
        checked += 1
        if source_texts[source][start:end] != quote:
            issues.append({"code": "evidence_slice_mismatch", "path": path, "expected": quote, "actual": source_texts[source][start:end]})
    return issues


def validate_renumbering(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    outputs = result.get("renumbering", [])
    if isinstance(outputs, dict):
        outputs = [outputs]
    issues = []
    for index, item in enumerate(outputs or []):
        mapping = item.get("old_to_new", {})
        values = sorted(set(mapping.values())) if isinstance(mapping, dict) else []
        if values != list(range(1, len(values) + 1)):
            issues.append({"code": "noncontinuous_numbering", "path": "$.renumbering[%d]" % index})
        if item.get("cross_references_resolved") is False:
            issues.append({"code": "unresolved_cross_reference", "path": "$.renumbering[%d]" % index})
        revised = renumber_document(item.get("revised_text", ""))
        unexpected = sorted({int(number) for number in revised["old_to_new"]} - set(values))
        for number in unexpected:
            issues.append({"code": "citation_without_reference", "path": "$.renumbering[%d]" % index, "marker": str(number)})
    if "library_numbering_map" in result:
        maps = {item.get("source_file"): item.get("old_to_new", {}) for item in outputs or []}
        expected = next(iter(maps.values())) if len(maps) == 1 else maps
        if result.get("numbering_map") != expected:
            issues.append({"code": "numbering_map_mismatch", "path": "$.numbering_map"})
    return issues


def validate_library_numbering(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    field = "library_numbering_map" if "library_numbering_map" in result else "numbering_map"
    if field not in result:
        return []
    mapping = result[field]
    keys = {record["key"] for record in result.get("references", [])}
    if (not isinstance(mapping, dict) or set(mapping) != keys
            or any(type(number) is not int for number in mapping.values())
            or sorted(mapping.values()) != list(range(1, len(keys) + 1))):
        return [{"code": "invalid_library_numbering", "path": "$." + field}]
    return [
        {"code": "invalid_library_citation_number", "path": "$.citations[%d]" % index}
        for index, item in enumerate(result.get("citations", []))
        if (item.get("action") == "mapped"
            or ("library_numbering_map" in result and item.get("action") == "confirmed"))
        and (item.get("bibkey") not in mapping or mapping[item["bibkey"]] != item.get("library_number"))
    ]


def validate_round_trips(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    conversion = result.get("conversion", {})
    if not isinstance(conversion, dict):
        return []
    issues = []
    for index, item in enumerate(conversion.get("items", [])):
        report = item.get("round_trip", {})
        if not report.get("zero_field_loss", False):
            issues.append({
                "code": "round_trip_loss", "path": "$.conversion.items[%d]" % index,
                "missing_fields": report.get("missing_fields", []), "differences": report.get("differences", []),
            })
    return issues


def validate_citation_keys(result: Dict[str, Any], library_keys: Set[str]) -> List[Dict[str, Any]]:
    numbering = result.get("library_numbering_map")
    output_keys = library_keys.intersection(numbering) if isinstance(numbering, dict) else library_keys
    issues = []
    for index, item in enumerate(result.get("citations", []) or []):
        key = item.get("bibkey")
        action = item.get("action")
        if action == "unresolved" or ((key is not None or action == "confirmed") and key not in output_keys):
            issues.append({"code": "unknown_citation_key", "path": "$.citations[%d]" % index, "bibkey": key})
    return issues


def audit_sources(records: List[Dict[str, Any]], comparisons: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Report all five requested fields without claiming external verification."""
    conflicting: Dict[str, Set[str]] = {}
    for comparison in comparisons:
        if comparison.get("decision") != "conflict":
            continue
        reason = str(comparison.get("reason", "")).casefold()
        fields = {name for name, needle in (("doi", "doi"), ("title", "title"), ("year", "year")) if needle in reason}
        for side in ("left_key", "right_key"):
            key = str(comparison.get(side))
            conflicting.setdefault(key, set()).update(fields)
    output = []
    for record in records:
        fields = record.get("fields", {})
        checks = []
        for name in ("doi", "title", "author", "year", "pages"):
            value = fields.get(name)
            status = "missing" if value is None or str(value).strip() == "" else "unverified"
            reason = "No online authority consulted; only the supplied value is reported."
            if name in conflicting.get(str(record.get("key")), set()):
                status = "conflict"
                reason = "A pairwise metadata conflict is retained for author review."
            doi_value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", str(value or "").strip(), flags=re.I)
            if name == "doi" and status == "unverified" and not re.match(r"^10\.\d{4,9}/\S+$", doi_value, re.I):
                status = "conflict"
                reason = "The supplied DOI does not match DOI syntax."
            if name == "year" and status == "unverified" and not re.search(r"(?:18|19|20|21)\d{2}", str(value)):
                status = "conflict"
                reason = "No four-digit publication year was found in the supplied field."
            checks.append({"field": name, "value": value if value is not None else None, "status": status, "reason": reason})
        output.append({"key": record.get("key"), "evidence": record.get("evidence"), "field_checks": checks})
    return output


def validate_result(result: Dict[str, Any], source_texts: Dict[str, str], library_keys: Set[str] | None = None) -> Dict[str, Any]:
    issues = []
    issues.extend(validate_evidence(result, source_texts))
    issues.extend(validate_renumbering(result))
    issues.extend(validate_library_numbering(result))
    issues.extend(validate_citation_keys(result, library_keys or set()))
    round_trip_findings = validate_round_trips(result)
    if result.get("status") not in {"success", "partial", "failed", "refused"}:
        issues.append({"code": "invalid_status"})
    return {
        "valid": not issues,
        "issues": issues,
        "round_trip_findings": round_trip_findings,
        "checks": ["evidence_reslice", "number_continuity", "cross_references", "library_numbering", "citation_keys", "round_trip", "status_enum"],
        "external_verification": "unverified: no network authority is consulted",
    }


def read_source(path: Path) -> str:
    if path.suffix.lower() == ".docx":
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
        namespace = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        paragraphs = []
        for paragraph in root.iter(namespace + "p"):
            paragraphs.append("".join(node.text or "" for node in paragraph.iter(namespace + "t")))
        return "\n".join(paragraphs)
    return path.read_text(encoding="utf-8-sig", errors="replace")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result")
    parser.add_argument("--input", required=True)
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    result = json.loads(Path(args.result).read_text(encoding="utf-8-sig"))
    input_dir = Path(args.input)
    texts = {}
    keys = set()
    for path in sorted(input_dir.rglob("*")):
        if path.is_file() and path.suffix.lower() in {".md", ".tex", ".txt", ".docx", ".bib", ".ris", ".json"}:
            relative = path.relative_to(input_dir).as_posix()
            try:
                texts[relative] = read_source(path)
            except (OSError, zipfile.BadZipFile, ET.ParseError) as exc:
                texts[relative] = ""
                continue
            if relative != "case.json" and path.suffix.lower() in {".bib", ".ris", ".json"}:
                try:
                    records, _ = parse_library(path)
                except (OSError, TypeError, ValueError):
                    continue
                keys.update(record["key"] for record in records if record.get("key"))
    report = validate_result(result, texts, keys)
    rendered = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if report["valid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
