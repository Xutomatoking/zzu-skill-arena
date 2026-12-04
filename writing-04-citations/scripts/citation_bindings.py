"""Prepare sentence-level candidates and validate agent citation bindings."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List, Tuple

from bibparse import evidence, record_field
from citeresolve import resolve_citations, split_sentences
from renumber import document_lines

BINDING_BASES = ("题名词项", "显式标记", "方法名")
BINDING_CONFIDENCES = ("high", "low")


def prepare_points(
    text: str, source_file: str, records: List[Dict[str, Any]],
    *, include_inferred: bool = True,
) -> Tuple[List[Dict[str, Any]], Dict[str, List[Dict[str, Any]]]]:
    # Keep offsets stable while excluding headings and bibliography entries.
    prose = "".join(
        re.sub(r"[^\r\n]", " ", line) if zone in {"heading", "reference_list"} else line
        for _, line, zone, _ in document_lines(text)
    )
    sentences = split_sentences(prose, source_file)
    for sentence in sentences:
        location = sentence["evidence"]
        sentence["evidence"] = evidence(source_file, text, location["char_start"], location["char_end"])
        sentence["text"] = sentence["evidence"]["quote"]

    rule_rows: Dict[str, List[Dict[str, Any]]] = {}
    for row in resolve_citations(
        text, records, source_file, sentences=sentences, include_inferred=include_inferred,
    ):
        rule_rows.setdefault(row["sentence_id"], []).append(row)
    points = []
    for sentence in sentences:
        sentence_id = sentence["sentence_id"]
        points.append({
            "sentence_id": sentence_id,
            "sentence_text": sentence["text"],
            "evidence": sentence["evidence"],
            "candidates": [
                {"bibkey": row["bibkey"], "reason": row["basis"]}
                for row in rule_rows.get(sentence_id, [])
                if row["library_evidence"] is not None
            ],
        })
    return points, rule_rows


def library_summary(records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [
        {"bibkey": record["key"], **{field: record_field(record, field) for field in ("title", "author", "year")}}
        for record in records if record["key"]
    ]


def _unique_object(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result: Dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def apply_bindings(
    bindings_path: Path, points: List[Dict[str, Any]], explicit_rows: Dict[str, List[Dict[str, Any]]],
    records: List[Dict[str, Any]], source_hashes: Dict[str, str],
) -> Tuple[List[Dict[str, Any]], List[str]]:
    known = {record["key"]: record for record in records if record["key"]}
    point_ids = {point["sentence_id"] for point in points}
    issues = []
    bindings: Dict[str, Any] = {}
    try:
        prepared_path = bindings_path.with_name("citations.json")
        if prepared_path.exists():
            prepared = json.loads(prepared_path.read_text(encoding="utf-8-sig"))
            if not isinstance(prepared, dict) or prepared.get("source_hashes") != source_hashes:
                raise ValueError("Prepared citation points do not match the current inputs.")
        payload = json.loads(
            bindings_path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique_object,
        )
        if not isinstance(payload, dict) or not isinstance(payload.get("bindings"), dict) or not payload["bindings"]:
            raise ValueError("Expected a nonempty bindings object.")
        bindings = payload["bindings"]
    except (OSError, ValueError) as exc:
        issues.append(str(exc))

    accepted = {}
    for sentence_id, binding in bindings.items():
        if sentence_id not in point_ids:
            issues.append(f"{sentence_id}: unknown sentence_id")
        elif not isinstance(binding, dict):
            issues.append(f"{sentence_id}: expected a binding object")
        elif not isinstance(binding.get("bibkey"), str) or binding["bibkey"] not in known:
            issues.append(f"{sentence_id}: unknown bibkey")
        elif binding.get("basis") not in BINDING_BASES:
            issues.append(f"{sentence_id}: invalid basis")
        elif binding.get("confidence") not in BINDING_CONFIDENCES:
            issues.append(f"{sentence_id}: invalid confidence")
        else:
            accepted[sentence_id] = binding

    citations = []
    for point in points:
        sentence_id = point["sentence_id"]
        binding = accepted.get(sentence_id)
        if binding is None:
            citations.extend(
                {**row, "basis": "显式标记", "binding_source": "manuscript"}
                for row in explicit_rows.get(sentence_id, [])
            )
            continue
        key = binding["bibkey"]
        citations.append({
            "sentence_id": sentence_id, "sentence_text": point["sentence_text"],
            "bibkey": key, "basis": binding["basis"], "confidence": binding["confidence"],
            "action": "confirmed" if binding["confidence"] == "high" else "review",
            "placement": "sentence", "binding_source": "agent",
            "evidence": point["evidence"], "library_evidence": known[key]["evidence"],
        })
    return citations, issues
