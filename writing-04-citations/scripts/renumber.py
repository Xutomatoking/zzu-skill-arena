#!/usr/bin/env python3
"""Synchronize bracketed numeric citations without global number replacement."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence, Tuple

from bibparse import evidence
from citeresolve import has_adjacent_explicit_citation

_MARKER = re.compile(r"\[\s*(\d+(?:\s*(?:,|，|;|；|-|–|—)\s*\d+)*)\s*\]")
REFERENCE_LABEL = re.compile(r"^[ \t]*\[(\d+)\](?=\s|$)")
_HEADING = re.compile(r"^\s{0,3}(?:#+\s*)?(references\b|bibliography\b|参考文献|附录|appendix\b)", re.I)
_MARKDOWN_HEADING = re.compile(r"^\s{0,3}#{1,6}\s+")


def _numbers(content: str) -> List[int]:
    result: List[int] = []
    for part in re.split(r"\s*[,，;；]\s*", content):
        range_match = re.fullmatch(r"(\d+)\s*[-–—]\s*(\d+)", part)
        if range_match:
            first, last = map(int, range_match.groups())
            step = 1 if last >= first else -1
            result.extend(range(first, last + step, step))
        elif part.strip().isdigit():
            result.append(int(part))
    return result


def _zone(line: str, in_references: bool, in_appendix: bool) -> Tuple[str, bool, bool]:
    heading_match = _HEADING.match(line)
    if heading_match:
        heading = heading_match.group(1).lower()
        in_references = heading.startswith(("references", "bibliography", "参考文献"))
        in_appendix = heading.startswith(("appendix", "附录"))
        return "heading", in_references, in_appendix
    if _MARKDOWN_HEADING.match(line):
        return "heading", False, in_appendix
    if in_references:
        return "reference_list", in_references, in_appendix
    if re.match(r"^\s*(?:fig(?:ure)?\.?|图)\s*[A-Za-z0-9一二三四五六七八九十]+", line, re.I):
        return "figure_caption", in_references, in_appendix
    if re.match(r"^\s*(?:(?:table|表)\s*[A-Za-z0-9一二三四五六七八九十]+|表注|(?:(?:table\s+)?notes?)\s*[:：])", line, re.I):
        return "table_note", in_references, in_appendix
    if in_appendix:
        return "appendix", in_references, in_appendix
    return "body", in_references, in_appendix


def _compress(numbers: Iterable[int]) -> str:
    values = list(numbers)
    if not values:
        return ""
    parts = []
    start = previous = values[0]
    for value in values[1:] + [None]:
        if value is not None and previous is not None and value == previous + 1:
            previous = value
            continue
        parts.append(str(start) if start == previous else "%d-%d" % (start, previous))
        if value is not None:
            start = previous = value
    return ",".join(parts)


def document_lines(text: str) -> Iterable[Tuple[int, str, str, bool]]:
    """Yield each line with its original offset, zone, and reference-section state."""
    in_references = False
    in_appendix = False
    offset = 0
    for line in text.splitlines(keepends=True):
        zone, in_references, in_appendix = _zone(line, in_references, in_appendix)
        yield offset, line, zone, in_references
        offset += len(line)


def numeric_citation_aliases(
    citations: List[Dict[str, Any]], canonical_keys: set[str],
) -> Dict[int, int]:
    keys_by_number: Dict[int, Dict[str, set[str]]] = {}
    for citation in citations:
        if citation["action"] != "confirmed":
            continue
        sentence = citation["sentence_text"]
        markers = list(_MARKER.finditer(sentence))
        if len(markers) != 1:
            continue
        marker = markers[0]
        key = citation["bibkey"]
        original_key = citation.get("original_bibkey", key)
        if marker[1].strip().isdecimal() and has_adjacent_explicit_citation(sentence, *marker.span(), original_key):
            keys_by_number.setdefault(int(marker[1]), {}).setdefault(key, set()).add(original_key)
    numbers_by_key: Dict[str, Dict[int, set[str]]] = {}
    for number, keys in keys_by_number.items():
        if len(keys) == 1 and (key := next(iter(keys))) in canonical_keys:
            numbers_by_key.setdefault(key, {})[number] = keys[key]
    aliases = {}
    for key, numbers in numbers_by_key.items():
        if len(set().union(*numbers.values())) > 1:
            canonical = next((number for number, keys in numbers.items() if key in keys), next(iter(numbers)))
            aliases.update({number: canonical for number in numbers if number != canonical})
    return aliases


def renumber_document(
    text: str, source_file: str = "<memory>", *, aliases: Dict[int, int] | None = None,
) -> Dict[str, Any]:
    aliases = aliases or {}
    markers = []
    reference_sections = []
    active_reference = None
    for offset, line, zone, in_references in document_lines(text):
        if zone == "heading" and in_references:
            reference_sections.append([])
        if zone == "reference_list":
            definition = REFERENCE_LABEL.match(line)
            if definition:
                active_reference = {
                    "old": int(definition.group(1)), "start": offset,
                    "number_start": offset + definition.start(1),
                    "number_end": offset + definition.end(1),
                }
                reference_sections[-1].append(active_reference)
            if active_reference is not None and line.strip():
                active_reference["end"] = offset + len(line.rstrip("\r\n"))
        else:
            active_reference = None
        if zone not in {"heading", "reference_list"}:
            for match in _MARKER.finditer(line):
                values = _numbers(match.group(1))
                if values:
                    markers.append({
                        "old": values, "zone": zone, "start": offset + match.start(),
                        "end": offset + match.end(),
                    })
    order: List[int] = []
    first_seen: Dict[int, Dict[str, Any]] = {}
    for item in markers:
        for old in item["old"]:
            if old not in first_seen:
                order.append(old)
                first_seen[old] = {"zone": item["zone"], "evidence": evidence(source_file, text, item["start"], item["end"])}
    references = [item for section in reference_sections for item in section]
    reference_ids = {item["old"] for item in references}
    for item in references:
        old = item["old"]
        if old not in first_seen:
            first_seen[old] = {"zone": "reference_list", "evidence": evidence(source_file, text, item["start"], item["end"])}
            order.append(old)
    canonical_order = dict.fromkeys(aliases.get(old, old) for old in order)
    canonical_numbers = {old: new for new, old in enumerate(canonical_order, 1)}
    mapping = {old: canonical_numbers[aliases.get(old, old)] for old in order}
    unresolved = sorted({old for item in markers for old in item["old"]} - reference_ids) if references else []
    edits = [
        (item["start"], item["end"], "[" + _compress(
            dict.fromkeys(mapping[old] for old in item["old"]) if aliases
            else (mapping[old] for old in item["old"])
        ) + "]")
        for item in markers
    ]
    reference_representatives = {old: old for old in reference_ids if old not in aliases}
    for item in references:
        old = item["old"]
        reference_representatives.setdefault(aliases.get(old, old), old)
    for section in reference_sections:
        kept = [item for item in section
                if reference_representatives[aliases.get(item["old"], item["old"])] == item["old"]]
        ordered = sorted(kept, key=lambda item: mapping[item["old"]])
        for position, slot in enumerate(section):
            entry = ""
            if position < len(ordered):
                item = ordered[position]
                entry = (
                    text[item["start"]:item["number_start"]] + str(mapping[item["old"]])
                    + text[item["number_end"]:item["end"]]
                )
            edits.append((slot["start"], slot["end"], entry))
    parts = []
    cursor = 0
    for start, end, replacement in sorted(edits):
        parts.extend((text[cursor:start], replacement))
        cursor = end
    parts.append(text[cursor:])
    revised = "".join(parts)
    mapping_rows = [
        {"old": old, "new": mapping[old], **first_seen.get(old, {"zone": "reference_list", "evidence": evidence(source_file, text, 0, 0)})}
        for old in order
    ]
    new_values = sorted(set(mapping.values()))
    continuous = new_values == list(range(1, len(new_values) + 1))
    occurrences_by_zone = {zone: 0 for zone in ("body", "reference_list", "figure_caption", "table_note", "appendix")}
    for item in markers:
        occurrences_by_zone[item["zone"]] = occurrences_by_zone.get(item["zone"], 0) + 1
    occurrences_by_zone["reference_list"] = len(references)
    duplicate_reference_labels = len(reference_ids) != len(references)
    warnings = ["Only bracketed numeric citations are processed; non-numeric styles are unchanged."] if text else []
    if duplicate_reference_labels:
        warnings.append("Duplicate labels in the reference list require review.")
    return {
        "old_to_new": {str(old): mapping[old] for old in order},
        "mapping": mapping_rows,
        "continuous": continuous,
        "cross_references_resolved": not unresolved and not duplicate_reference_labels,
        "unresolved_numbers": unresolved,
        "occurrences_by_zone": occurrences_by_zone,
        "revised_text": revised,
        "warnings": warnings,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document")
    parser.add_argument("--out")
    parser.add_argument("--text-out")
    args = parser.parse_args(argv)
    text = Path(args.document).read_text(encoding="utf-8-sig", errors="replace")
    result = renumber_document(text, Path(args.document).name)
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    if args.text_out:
        Path(args.text_out).write_text(result["revised_text"], encoding="utf-8")
    return 0 if result["continuous"] and result["cross_references_resolved"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
