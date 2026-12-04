#!/usr/bin/env python3
"""Conservative BibTeX, RIS, and JSON reference parsing using only stdlib."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple


def evidence(source_file: str, text: str, start: int, end: int) -> Dict[str, Any]:
    start = max(0, min(len(text), start))
    end = max(start, min(len(text), end))
    return {
        "source_file": source_file,
        "line": text.count("\n", 0, start) + 1,
        "char_start": start,
        "char_end": end,
        "quote": text[start:end],
    }


def clean_value(value: Any) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    while len(text) >= 2 and text[0] == "{" and text[-1] == "}":
        text = text[1:-1].strip()
    text = re.sub(r"\s+", " ", text)
    return text.replace(r"\&", "&").strip()


def _matching_delimiter(text: str, opening: int) -> int:
    pairs = {"{": "}", "(": ")"}
    opener = text[opening]
    closer = pairs[opener]
    depth = 0
    quoted = False
    escaped = False
    for index in range(opening, len(text)):
        char = text[index]
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == '"':
            quoted = not quoted
            continue
        if quoted:
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return index
    return -1


def _parse_bib_fields(body: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    cursor = 0
    assignment = re.compile(r"\s*([A-Za-z][\w:-]*)\s*=\s*", re.S)
    while cursor < len(body):
        match = assignment.match(body, cursor)
        if not match:
            break
        name = match.group(1).lower()
        index = match.end()
        if index >= len(body):
            fields[name] = ""
            break
        if body[index] == "{":
            end = _matching_delimiter(body, index)
            if end < 0:
                fields[name] = clean_value(body[index + 1 :])
                break
            raw = body[index + 1 : end]
            cursor = end + 1
        elif body[index] == '"':
            end = index + 1
            escaped = False
            while end < len(body):
                char = body[end]
                if char == '"' and not escaped:
                    break
                escaped = char == "\\" and not escaped
                if char != "\\":
                    escaped = False
                end += 1
            raw = body[index + 1 : end]
            cursor = min(len(body), end + 1)
        else:
            end = body.find(",", index)
            if end < 0:
                end = len(body)
            raw = body[index:end]
            cursor = end
        fields[name] = clean_value(raw)
        comma = body.find(",", cursor)
        cursor = len(body) if comma < 0 else comma + 1
    return fields


def parse_bibtex(text: str, source_file: str = "<memory>") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    records: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    start_pattern = re.compile(r"@\s*([A-Za-z][\w:-]*)\s*([\{(])")
    cursor = 0
    while True:
        match = start_pattern.search(text, cursor)
        if not match:
            break
        entry_type = match.group(1).lower()
        opening = match.end() - 1
        closing = _matching_delimiter(text, opening)
        if closing < 0:
            issues.append({"code": "unclosed_bibtex_entry", "message": "Unclosed BibTeX entry", "evidence": evidence(source_file, text, match.start(), len(text))})
            break
        cursor = closing + 1
        if entry_type in {"comment", "preamble", "string"}:
            continue
        inside = text[opening + 1 : closing]
        comma = inside.find(",")
        if comma < 0:
            issues.append({"code": "missing_bibtex_fields", "message": "Entry has no key/field separator", "evidence": evidence(source_file, text, match.start(), closing + 1)})
            continue
        key = inside[:comma].strip()
        fields = _parse_bib_fields(inside[comma + 1 :])
        if not key:
            issues.append({"code": "missing_bibtex_key", "message": "Entry key is empty", "evidence": evidence(source_file, text, match.start(), closing + 1)})
        records.append({
            "key": key,
            "entry_type": entry_type,
            "fields": fields,
            "evidence": evidence(source_file, text, match.start(), closing + 1),
        })
    return records, issues


_RIS_FIELD_MAP = {
    "TY": "entry_type", "ID": "key", "TI": "title", "T1": "title", "T2": "journal",
    "JO": "journal", "JF": "journal", "JA": "journal", "PY": "year", "Y1": "year",
    "VL": "volume", "IS": "number", "SP": "start_page", "EP": "end_page", "DO": "doi",
    "UR": "url", "AB": "abstract", "PB": "publisher", "CY": "address", "SN": "issn",
    "KW": "keywords", "LA": "language", "N1": "note",
}


def parse_ris(text: str, source_file: str = "<memory>") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    records: List[Dict[str, Any]] = []
    issues: List[Dict[str, Any]] = []
    current: List[Tuple[str, str]] = []
    record_start = 0
    record_index = 0

    def finish(end: int) -> None:
        nonlocal current, record_index, current_record_start
        if not current:
            return
        record_index += 1
        fields: Dict[str, Any] = {}
        authors: List[str] = []
        entry_type = "misc"
        key = ""
        for tag, value in current:
            if tag in {"AU", "A1", "A2", "A3", "A4"}:
                if value.strip():
                    authors.append(value.strip())
                continue
            target = _RIS_FIELD_MAP.get(tag, tag.lower())
            if tag == "TY":
                entry_type = value.strip() or "misc"
            elif tag == "ID":
                key = value.strip()
            elif target == "year":
                year_match = re.search(r"(?:18|19|20|21)\d{2}", value)
                fields[target] = year_match.group(0) if year_match else value.strip()
            elif target in fields and fields[target] != value.strip():
                fields[target] = str(fields[target]) + "; " + value.strip()
            else:
                fields[target] = value.strip()
        if authors:
            fields["author"] = " and ".join(authors)
        if "start_page" in fields:
            fields["pages"] = fields.pop("start_page") + ("--" + fields.pop("end_page") if "end_page" in fields else "")
        if not key:
            key = "ris_record_%d" % record_index
        record_evidence = evidence(source_file, text, current_record_start, end)
        records.append({"key": key, "entry_type": entry_type.lower(), "fields": fields, "evidence": record_evidence})
        current = []

    tag_pattern = re.compile(r"^([A-Z][A-Z0-9])  - ?(.*)$")
    current_record_start = 0
    for line_match in re.finditer(r".*(?:\n|$)", text):
        line = line_match.group(0)
        if not line:
            continue
        stripped = line.rstrip("\r\n")
        match = tag_pattern.match(stripped)
        if match:
            tag, value = match.groups()
            if tag == "TY":
                current_record_start = line_match.start()
                current = []
            if tag == "ER":
                finish(line_match.end())
            elif current or tag == "TY":
                current.append((tag, value))
        elif current and stripped.strip():
            tag, value = current[-1]
            current[-1] = (tag, value + " " + stripped.strip())
    finish(len(text))
    if text.strip() and not records:
        issues.append({"code": "no_ris_records", "message": "No complete RIS records found", "evidence": evidence(source_file, text, 0, len(text))})
    return records, issues


def _json_authors(value: Any) -> str:
    if isinstance(value, str):
        return value
    if not isinstance(value, list):
        return clean_value(value)
    names = []
    for item in value:
        if isinstance(item, dict):
            literal = item.get("literal") or item.get("name")
            family = item.get("family", "")
            given = item.get("given", "")
            names.append(clean_value(literal or (family + ", " + given).strip(", ")))
        else:
            names.append(clean_value(item))
    return " and ".join(name for name in names if name)


def parse_json_library(text: str, source_file: str = "<memory>") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    issues: List[Dict[str, Any]] = []
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        return [], [{"code": "invalid_json", "message": str(exc), "evidence": evidence(source_file, text, 0, min(len(text), exc.pos + 1))}]
    if isinstance(payload, dict):
        raw_records = None
        for container in ("references", "items", "records"):
            if isinstance(payload.get(container), list):
                raw_records = payload[container]
                break
        if raw_records is None and any(key in payload for key in ("title", "DOI", "doi", "author")):
            raw_records = [payload]
    elif isinstance(payload, list):
        raw_records = payload
    else:
        raw_records = None
    if raw_records is None:
        return [], [{"code": "unsupported_json_library", "message": "Expected an array or references/items/records array", "evidence": evidence(source_file, text, 0, len(text))}]
    records = []
    for index, raw in enumerate(raw_records, 1):
        if not isinstance(raw, dict):
            issues.append({"code": "non_object_json_record", "message": "Record %d is not an object" % index, "evidence": evidence(source_file, text, 0, 0)})
            continue
        fields: Dict[str, Any] = {}
        for original_key, value in raw.items():
            if value is None:
                continue
            key = original_key.lower()
            if key in {"id", "key", "citation_key", "bibkey", "entry_type", "type"}:
                continue
            if key in {"doi"}:
                fields["doi"] = clean_value(value)
            elif key in {"author", "authors", "editor", "editors"}:
                fields["editor" if key.startswith("editor") else "author"] = _json_authors(value)
            elif key in {"issued", "published"}:
                parts = value.get("date-parts", []) if isinstance(value, dict) else []
                if parts and parts[0]:
                    fields["year"] = clean_value(parts[0][0])
            elif key == "page":
                fields["pages"] = clean_value(value).replace("-", "--")
            else:
                mapped = {"container-title": "journal", "shorttitle": "shorttitle", "publisher-place": "address"}.get(key, key)
                if isinstance(value, (dict, list)):
                    fields[mapped] = value
                else:
                    fields[mapped] = clean_value(value)
        key = clean_value(raw.get("key") or raw.get("citation_key") or raw.get("bibkey") or raw.get("id") or ("json_record_%d" % index))
        entry_type = clean_value(raw.get("entry_type") or raw.get("type") or "misc")
        title = clean_value(fields.get("title", ""))
        position = text.find(title) if title else -1
        if position >= 0:
            item_evidence = evidence(source_file, text, position, position + len(title))
        else:
            item_evidence = evidence(source_file, text, 0, 0)
        records.append({"key": key, "entry_type": entry_type.lower(), "fields": fields, "evidence": item_evidence})
    return records, issues


def parse_library(path: Path) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    source_file = path.name
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    suffix = path.suffix.lower()
    if suffix == ".bib":
        return parse_bibtex(text, source_file)
    if suffix == ".ris":
        return parse_ris(text, source_file)
    if suffix == ".json":
        return parse_json_library(text, source_file)
    return [], [{"code": "unsupported_library", "message": "Unsupported file type: " + suffix, "evidence": evidence(source_file, text, 0, 0)}]


def record_field(record: Dict[str, Any], name: str) -> str:
    value = record.get("fields", {}).get(name, "")
    if isinstance(value, list):
        return " and ".join(clean_value(item) for item in value)
    return clean_value(value)


def normalized_title(record: Dict[str, Any]) -> str:
    title = unicodedata.normalize("NFKC", record_field(record, "title")).casefold()
    return "".join(char for char in title if char.isalnum())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    output: Dict[str, Any] = {"records": [], "issues": []}
    for filename in args.files:
        records, issues = parse_library(Path(filename))
        output["records"].extend(records)
        output["issues"].extend(issues)
    rendered = json.dumps(output, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
