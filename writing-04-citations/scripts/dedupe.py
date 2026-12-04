#!/usr/bin/env python3
"""Precision-first DOI, normalized-title, and author-year deduplication."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set

from bibparse import normalized_title, parse_library, record_field


def normalize_doi(value: str) -> str:
    doi = unicodedata.normalize("NFKC", value or "").strip().casefold()
    doi = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi)
    return doi.rstrip(" .;,;")


def _years(record: Dict[str, Any]) -> str:
    match = re.search(r"(?:18|19|20|21)\d{2}", record_field(record, "year"))
    return match.group(0) if match else ""


def _author_tokens(record: Dict[str, Any]) -> Set[str]:
    authors = record_field(record, "author")
    output = set()
    for author in re.split(r"\s+and\s+|;", authors, flags=re.I):
        author = author.strip()
        if not author:
            continue
        surname = author.split(",", 1)[0].strip() if "," in author else author.split()[-1]
        normalized = "".join(char for char in unicodedata.normalize("NFKC", surname).casefold() if char.isalnum())
        if normalized:
            output.add(normalized)
    return output


def compare_records(left: Dict[str, Any], right: Dict[str, Any]) -> Dict[str, Any]:
    base = {
        "left_key": left.get("key"), "right_key": right.get("key"),
        "left_evidence": left.get("evidence"), "right_evidence": right.get("evidence"),
    }
    left_doi = normalize_doi(record_field(left, "doi"))
    right_doi = normalize_doi(record_field(right, "doi"))
    left_title = normalized_title(left)
    right_title = normalized_title(right)
    left_year = _years(left)
    right_year = _years(right)
    left_authors = _author_tokens(left)
    right_authors = _author_tokens(right)
    base["criteria"] = {
        "doi": {"left": left_doi or None, "right": right_doi or None},
        "normalized_title": {"left": left_title or None, "right": right_title or None},
        "author_year": {
            "left": {"surnames": sorted(left_authors), "year": left_year or None},
            "right": {"surnames": sorted(right_authors), "year": right_year or None},
        },
    }
    if left_doi and right_doi and left_doi == right_doi:
        if left_title and right_title and left_title != right_title:
            return {**base, "decision": "conflict", "criterion": "doi", "reason": "same DOI but conflicting normalized titles"}
        if left_year and right_year and left_year != right_year:
            return {**base, "decision": "conflict", "criterion": "doi", "reason": "same DOI but conflicting years"}
        return {**base, "decision": "merge", "criterion": "doi", "reason": "exact normalized DOI match", "normalized_doi": left_doi}
    if left_doi and right_doi and left_doi != right_doi and left_title and left_title == right_title:
        return {**base, "decision": "conflict", "criterion": "doi", "reason": "same title but conflicting DOIs"}
    if left_title and left_title == right_title:
        if left_year and right_year and left_year != right_year:
            return {**base, "decision": "conflict", "criterion": "normalized_title", "reason": "same normalized title but conflicting years"}
        if left_authors and right_authors and left_authors.isdisjoint(right_authors):
            return {**base, "decision": "review", "criterion": "normalized_title", "reason": "same title but no shared author surname"}
        if not left_year or not right_year:
            return {**base, "decision": "review", "criterion": "normalized_title", "reason": "same title but publication year is missing"}
        return {**base, "decision": "merge", "criterion": "normalized_title", "reason": "exact normalized title and year match with compatible metadata"}
    if left_authors and left_authors == right_authors and left_year and left_year == right_year:
        return {**base, "decision": "review", "criterion": "author_year", "reason": "author-year match alone is insufficient for automatic merging"}
    non_match_reasons = [
        "different normalized DOIs" if left_doi and right_doi else "DOI missing on at least one record",
        "different normalized titles" if left_title and right_title else "title missing on at least one record",
        "author surnames or year differ" if left_authors and right_authors and left_year and right_year
        else "author or year missing on at least one record",
    ]
    return {**base, "decision": "distinct", "criterion": "none", "reason": ", ".join(non_match_reasons)}


def deduplicate_records(
    records: List[Dict[str, Any]],
) -> tuple[Dict[str, Any], List[Dict[str, Any]], Dict[str, str]]:
    comparisons = []
    indexed_comparisons = {}
    merge_edges = []
    for left_index in range(len(records)):
        for right_index in range(left_index + 1, len(records)):
            result = compare_records(records[left_index], records[right_index])
            comparisons.append(result)
            indexed_comparisons[left_index, right_index] = result
            if result["decision"] == "merge":
                merge_edges.append((left_index, right_index))
    parent = list(range(len(records)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    merge_edges.sort(key=lambda pair: indexed_comparisons[pair]["criterion"] != "doi")
    for left, right in merge_edges:
        left_root, right_root = root(left), root(right)
        if left_root != right_root:
            members = [i for i in range(len(records)) if root(i) in {left_root, right_root}]
            blocker = next((
                indexed_comparisons[a, b]
                for pos, a in enumerate(members) for b in members[pos + 1 :]
                if indexed_comparisons[a, b]["decision"] == "conflict"
            ), None)
            if blocker is None:
                parent[right_root] = left_root
            else:
                indexed_comparisons[left, right]["merge_blocker"] = {
                    key: blocker[key] for key in ("left_key", "right_key", "criterion", "reason")
                }
    for (left, right), comparison in indexed_comparisons.items():
        comparison["same_merged_group"] = root(left) == root(right)
    groups: Dict[int, List[int]] = {}
    for index in range(len(records)):
        groups.setdefault(root(index), []).append(index)
    doi_members = {
        index for left, right in merge_edges
        if indexed_comparisons[left, right]["criterion"] == "doi" and root(left) == root(right)
        for index in (left, right)
    }
    merged = []
    retained = set()
    canonical_keys: Dict[str, Set[str]] = {}
    for indices in groups.values():
        canonical_index = min(indices, key=lambda index: (
            index not in doi_members, not normalize_doi(record_field(records[index], "doi")), index,
        ))
        retained.add(canonical_index)
        canonical = records[canonical_index]["key"]
        keys = [records[index]["key"] for index in indices]
        for key in keys:
            canonical_keys.setdefault(key, set()).add(canonical)
        if len(indices) > 1:
            merged.append({
                "keys": keys,
                "canonical": canonical,
                "merged_keys": list(dict.fromkeys(key for key in keys if key != canonical)),
                "basis": "doi" if canonical_index in doi_members else "title_year",
                "criterion": "transitive_strong_matches",
                "requires_review": False,
            })
    report = {
        "comparisons": comparisons,
        "merged_groups": merged,
        "merge_count": len(merged),
        "review_count": sum(item["decision"] == "review" for item in comparisons),
        "conflict_count": sum(item["decision"] == "conflict" for item in comparisons),
        "policy": "Author-year matches never merge automatically; conflicts remain separate.",
    }
    canonical_records = [record for index, record in enumerate(records) if index in retained]
    retained_keys = {record["key"] for record in canonical_records}
    aliases = {key: next(iter(targets)) for key, targets in canonical_keys.items()
               if key not in retained_keys and len(targets) == 1}
    return report, canonical_records, aliases


def deduplicate(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    return deduplicate_records(records)[0]


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("libraries", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    records, issues = [], []
    for filename in args.libraries:
        parsed, parse_issues = parse_library(Path(filename))
        records.extend(parsed)
        issues.extend(parse_issues)
    result = deduplicate(records)
    result["issues"] = issues
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
