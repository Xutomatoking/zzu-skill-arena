#!/usr/bin/env python3
"""GB/T 7714, APA, and BibTeX rendering with explicit round-trip loss reports."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from bibparse import clean_value, parse_bibtex, parse_library, record_field

_CORE_FIELDS = ("author", "title", "year", "journal", "booktitle", "publisher", "address", "volume", "number", "pages", "doi", "url")


def _field(record: Dict[str, Any], name: str) -> str:
    return record_field(record, name).strip()


def _authors_apa(authors: str) -> str:
    people = [person.strip() for person in re.split(r"\s+and\s+|;", authors) if person.strip()]
    rendered = []
    for person in people:
        if "," in person:
            family, given = [part.strip() for part in person.split(",", 1)]
        else:
            words = person.split()
            family = words[-1] if words else ""
            given = " ".join(words[:-1])
        initials = " ".join((part[0].upper() + ".") for part in re.findall(r"[\w-]+", given) if part)
        rendered.append((family + (", " + initials if initials else "")).strip(", "))
    if len(rendered) > 1:
        return ", ".join(rendered[:-1]) + ", & " + rendered[-1]
    return rendered[0] if rendered else ""


def render_gbt(record: Dict[str, Any]) -> str:
    fields = record.get("fields", {})
    authors = _field(record, "author") or _field(record, "editor")
    title = _field(record, "title")
    year = _field(record, "year")
    journal = _field(record, "journal") or _field(record, "booktitle")
    entry_type = record.get("entry_type", "misc").lower()
    medium = "M" if entry_type == "book" else ("C" if entry_type in {"inproceedings", "conference"} else "J")
    main = ". ".join(part for part in (authors, title + "[" + medium + "]" if title else "") if part)
    publication = journal
    if not journal and (_field(record, "address") or _field(record, "publisher")):
        publication = ": ".join(part for part in (_field(record, "address"), _field(record, "publisher")) if part)
    volume_issue = _field(record, "volume")
    if _field(record, "number"):
        volume_issue += "(" + _field(record, "number") + ")"
    tail = ", ".join(part for part in (year, volume_issue) if part)
    if _field(record, "pages"):
        tail += (": " if tail else "") + _field(record, "pages").replace("--", "-")
    result = ". ".join(part.rstrip(". ") for part in (main, publication, tail) if part) + "."
    if _field(record, "doi"):
        result += " DOI: " + _field(record, "doi") + "."
    elif _field(record, "url"):
        result += " " + _field(record, "url") + "."
    return re.sub(r"\s+", " ", result).strip()


def render_apa(record: Dict[str, Any]) -> str:
    authors = _authors_apa(_field(record, "author") or _field(record, "editor"))
    year = _field(record, "year")
    title = _field(record, "title")
    journal = _field(record, "journal") or _field(record, "booktitle")
    prefix = authors + (" " if authors else "") + "(" + (year or "n.d.") + ")."
    result = " ".join(part for part in (prefix, title + ("." if title and not title.endswith(".") else "")) if part)
    if journal:
        source = journal
        if _field(record, "volume"):
            source += ", " + _field(record, "volume")
        if _field(record, "number"):
            source += "(" + _field(record, "number") + ")"
        if _field(record, "pages"):
            source += ", " + _field(record, "pages").replace("--", "–")
        result += " " + source + "."
    elif _field(record, "publisher"):
        result += " " + _field(record, "publisher") + "."
    if _field(record, "doi"):
        doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", _field(record, "doi"), flags=re.I)
        result += " https://doi.org/" + doi
    elif _field(record, "url"):
        result += " " + _field(record, "url")
    return re.sub(r"\s+", " ", result).strip()


def to_bibtex(record: Dict[str, Any]) -> str:
    key = record.get("key") or "missing_key"
    entry_type = record.get("entry_type") or "misc"
    fields = record.get("fields", {})
    lines = ["@" + entry_type + "{" + key + ","]
    for name in sorted(fields):
        value = fields[name]
        if isinstance(value, (dict, list)):
            value = json.dumps(value, ensure_ascii=False, sort_keys=True)
        value = clean_value(value).replace("\r", " ").replace("\n", " ")
        lines.append("  " + str(name).lower() + " = {" + value + "},")
    if lines[-1].endswith(","):
        lines[-1] = lines[-1][:-1]
    lines.append("}")
    return "\n".join(lines)


def parse_gbt(text: str) -> Dict[str, str]:
    """Conservative parser for references emitted by render_gbt."""
    fields: Dict[str, str] = {}
    doi_match = re.search(r"\bDOI:\s*([^\s.]+(?:\.[^\s.]+)*)\.?$", text, re.I)
    if doi_match:
        fields["doi"] = doi_match.group(1).rstrip(".")
        text = text[:doi_match.start()].rstrip()
    title_match = re.search(r"\.\s*([^.\[\]]+)\[([JMC])\]", text)
    if title_match:
        prefix = text[:title_match.start()].strip(" .")
        if prefix:
            fields["author"] = prefix
        fields["title"] = title_match.group(1).strip()
        remainder = text[title_match.end():].strip(" .")
    else:
        remainder = ""
    year_match = re.search(r"\b((?:18|19|20|21)\d{2})\b", remainder)
    if year_match:
        fields["year"] = year_match.group(1)
        journal = remainder[:year_match.start()].strip(" .,")
        if journal:
            fields["journal"] = journal
        after = remainder[year_match.end():].strip(" .,")
        pages_match = re.search(r":\s*([\d]+(?:[-–][\d]+)?)\.?$", after)
        if pages_match:
            fields["pages"] = pages_match.group(1).replace("–", "-").replace("-", "--")
            after = after[:pages_match.start()].strip(" .,")
        volume_match = re.match(r"^([^,]+?)(?:\(([^)]+)\))?$", after)
        if volume_match and volume_match.group(1).strip():
            fields["volume"] = volume_match.group(1).strip()
            if volume_match.group(2):
                fields["number"] = volume_match.group(2)
    return fields


def parse_apa(text: str) -> Dict[str, str]:
    """Conservative parser for common APA journal references."""
    fields: Dict[str, str] = {}
    doi_match = re.search(r"https?://doi\.org/(\S+)$", text, re.I)
    if doi_match:
        fields["doi"] = doi_match.group(1).rstrip(".")
        text = text[:doi_match.start()].rstrip()
    match = re.match(r"^(.*?)\s*\(((?:18|19|20|21)\d{2}|n\.d\.)\)\.\s*(.*)$", text)
    if not match:
        return fields
    authors, year, remainder = match.groups()
    fields["author"] = authors
    fields["year"] = "" if year == "n.d." else year
    title_parts = remainder.split(". ", 1)
    fields["title"] = title_parts[0].rstrip(".")
    if len(title_parts) > 1:
        source = title_parts[1].rstrip(".")
        journal_parts = source.split(",")
        fields["journal"] = journal_parts[0].strip()
        if len(journal_parts) > 1:
            volume_issue = journal_parts[1].strip()
            volume_match = re.match(r"^([^(]+)(?:\(([^)]+)\))?", volume_issue)
            if volume_match:
                fields["volume"] = volume_match.group(1).strip()
                if volume_match.group(2):
                    fields["number"] = volume_match.group(2)
            if len(journal_parts) > 2:
                fields["pages"] = journal_parts[2].strip().replace("–", "--").replace("-", "--")
    return fields


def _comparable(fields: Dict[str, Any]) -> Dict[str, str]:
    output = {}
    for name, value in fields.items():
        if name in _CORE_FIELDS:
            output[name] = clean_value(value).replace("–", "-")
    return output


def convert_record(record: Dict[str, Any], target: str) -> Dict[str, Any]:
    target = target.lower().replace("/", "").replace("_", "-")
    if target in {"bib", "bibtex"}:
        target = "bibtex"
        rendered = to_bibtex(record)
        parsed_records, issues = parse_bibtex(rendered, "<roundtrip>")
        recovered = parsed_records[0]["fields"] if parsed_records else {}
    elif target in {"gbt", "gb-t", "gbt7714", "gb-t-7714", "gb7714"}:
        target = "gbt7714"
        rendered = render_gbt(record)
        recovered, issues = parse_gbt(rendered), []
    elif target == "apa":
        rendered = render_apa(record)
        recovered, issues = parse_apa(rendered), []
    else:
        raise ValueError("Unsupported target format: " + target)
    original = record.get("fields", {})
    missing = sorted(name for name, value in original.items() if clean_value(value) and name not in recovered)
    differences = []
    for name in sorted(set(original) & set(recovered)):
        before_value = original[name]
        after_value = recovered[name]
        if isinstance(before_value, (dict, list)):
            before_value = json.dumps(before_value, ensure_ascii=False, sort_keys=True)
        left = clean_value(before_value).replace("–", "-")
        right = clean_value(after_value).replace("–", "-")
        if left != right:
            differences.append({"field": name, "before": left, "after": right})
    return {
        "key": record.get("key"), "target": target, "text": rendered,
        "source_record": {"entry_type": record.get("entry_type"), "fields": original},
        "evidence": record.get("evidence"),
        "round_trip": {
            "zero_field_loss": not missing and not differences and not issues,
            "missing_fields": missing, "differences": differences, "issues": issues,
            "recovered_fields": recovered,
        },
    }


def convert_records(records: Iterable[Dict[str, Any]], target: str) -> Dict[str, Any]:
    conversions = [convert_record(record, target) for record in records]
    return {
        "target": target, "items": conversions,
        "all_round_trips_lossless": all(item["round_trip"]["zero_field_loss"] for item in conversions),
        "missing_fields": {item["key"]: item["round_trip"]["missing_fields"] for item in conversions if item["round_trip"]["missing_fields"]},
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="+")
    parser.add_argument("--target", default="bibtex", choices=["bibtex", "apa", "gbt7714"])
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    records, issues = [], []
    for filename in args.libraries:
        parsed, parse_issues = parse_library(Path(filename))
        records.extend(parsed)
        issues.extend(parse_issues)
    result = convert_records(records, args.target)
    result["issues"] = issues
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0 if not issues else 1


if __name__ == "__main__":
    raise SystemExit(main())
