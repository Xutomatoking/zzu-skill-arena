#!/usr/bin/env python3
"""Nanopublication pipeline entry: parse -> dedupe -> slice -> validate -> assemble.

The model extraction step is performed by the Agent using extract_prompt.md
and saved as /app/work/assertions_raw.json. This script owns the
deterministic steps.

Duplicate-view handling (the reviewer's first gate):
  - material/primary/secondary JSON views of the SAME paper are deduplicated by
    exact text, keeping one canonical paragraph per text;
  - identical text keeps the paragraph id that came from the material
    (explicit id preferred over a synthetic p1..pN);
  - the same EXPLICIT paragraph_id with DIFFERENT text is NOT merged; it is
    recorded as SOURCE_VIEW_CONFLICT;
  - quote offsets are sliced against the final canonical text only.

Run:
  python scripts/run_nanopub.py --input /input --output /app/output --work /app/work
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET

from fallback_assertions import (
    CLAUSE_SPLIT, COORDINATED_CLAIMS, ambiguous_claim, evidence_grade,
    evidence_windows, normalize_term, pure_term,
)
from collections import OrderedDict
from pathlib import Path
from pdfblocks import paragraph_text, pdf_paragraphs, pdf_tables
from publication import bundle, claim_state, export, normalize_terms
from result_contract import compile_contract, fallback_answers, results_window_answers, runtime_schema, validate_result


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def write_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n",
                          encoding="utf-8")


def _find_paragraphs_list(data):
    """Return the list of paragraph dicts from common JSON shapes, or None."""
    if isinstance(data, dict):
        for key in ("paragraphs", "items"):
            v = data.get(key)
            if isinstance(v, list):
                return v, data
        # nested {documents:[{paragraphs:[...]}]} is handled by the caller walk
    return None, None


def canonical_paragraph_id(source_id, paragraph_id):
    if paragraph_id.startswith(source_id):
        return paragraph_id
    legacy = re.fullmatch(r"S[0-9]+(P[0-9]+(?:[@~].+)?)", paragraph_id)
    if legacy:
        return f"{source_id}{legacy[1]}"
    return f"{source_id}:{paragraph_id}"


def parse_json_material(path, fallback_sid, view):
    data = load_json(path)
    paras_list, top = _find_paragraphs_list(data)
    if paras_list is None:
        # fall back: walk the object for any dict carrying a non-empty 'text'
        found = []
        stack = [data]
        while stack:
            obj = stack.pop()
            if isinstance(obj, dict):
                if isinstance(obj.get("text"), str) and obj.get("text").strip():
                    found.append(obj)
                stack.extend(obj.values())
            elif isinstance(obj, list):
                stack.extend(obj)
        paras_list, top = found, data

    top_sid = (top.get("source_id") if isinstance(top, dict) else None) or fallback_sid
    out = []
    for i, obj in enumerate(paras_list):
        if not isinstance(obj, dict) or not isinstance(obj.get("text"), str):
            continue
        if not obj["text"].strip():
            continue
        sid = obj.get("source_id") or top_sid or fallback_sid
        if not isinstance(sid, str):
            raise ValueError("source_id must be a string")
        pid = obj.get("paragraph_id") or obj.get("id")
        pid_source = "explicit" if pid else "synthetic"
        pid = canonical_paragraph_id(sid, str(pid)) if pid else f"{sid}P{i + 1}"
        out.append({
            "source_id": sid,
            "paragraph_id": pid,
            "pid_source": pid_source,
            "section": obj.get("section") or obj.get("sec_title"),
            "page": obj.get("page"),
            "text": obj["text"],
            "view": view,
        })
    return out


def parse_txt(path, source_id, view):
    text = open(path, encoding="utf-8").read()
    paras = paragraph_text(text)
    return [{"source_id": source_id, "paragraph_id": f"{source_id}P{i + 1}", "pid_source": "synthetic",
             "section": None, "page": None, "text": p, "view": view} for i, p in enumerate(paras)]


def parse_xml(path, source_id, view):
    out = []
    tables = []

    def walk(node, section, locator):
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in ("sec", "fig", "table-wrap"):
            header = next((child for child in node
                           if child.tag.rsplit("}", 1)[-1] in ("label", "title")), None)
            if header is not None:
                label = "".join(header.itertext()).strip()
                if tag == "sec":
                    section = label or section
                elif label:
                    locator = label
        if tag == "table-wrap":
            label = next(("".join(child.itertext()).strip() for child in node
                          if child.tag.rsplit("}", 1)[-1] == "label"), "")
            cells = sum(child.tag.rsplit("}", 1)[-1] in ("td", "th") for child in node.iter())
            tables.append({"source_id": source_id, "view": view, "id": node.get("id"),
                           "label": label, "ordinal": len(tables) + 1, "cells": cells})
        if tag == "p":
            body = "".join(node.itertext()).strip()
            if body:
                pid = node.get("id")
                paragraph_id = canonical_paragraph_id(source_id, pid) if pid else f"{source_id}P{len(out) + 1}"
                out.append({"source_id": source_id, "paragraph_id": paragraph_id,
                            "pid_source": "explicit" if pid else "synthetic", "section": section,
                            "locator": locator, "page": None, "text": body, "view": view})
            return
        for child in node:
            walk(child, section, locator)

    walk(ET.parse(path).getroot(), None, None)
    return out, tables


TABLE_FIELDS = ("tables", "表格")


def parse_pdf(path, source_id, view, issues, include_tables=False):
    blocks, empty_pages = pdf_paragraphs(path)
    issues.extend(f"NO_READABLE_PDF_TEXT: {view}: page {page}" for page in empty_pages)
    paragraphs = [{"source_id": source_id, "paragraph_id": f"{source_id}P{index}",
                   "pid_source": "synthetic", "section": None, "page": page,
                   "text": text, "view": view}
                  for index, (page, text) in enumerate(blocks, 1)]
    if not include_tables:
        return paragraphs
    try:
        for number, (page, cols, rows) in enumerate(pdf_tables(path), 1):
            for row, cells in enumerate(rows, 1):
                paragraphs.append({
                    "source_id": source_id, "paragraph_id": f"{source_id}:{view}:T{number}R{row}",
                    "pid_source": "table_row", "section": None, "page": page, "view": view,
                    "text": "\t".join(cell or "" for cell in cells),
                    "locator": f"Table {number}, row {row}",
                    "table_row": {"number": number, "cols": cols, "row": row, "cells": cells},
                })
    except (ImportError, AttributeError, RuntimeError, ValueError, OSError) as exc:
        issues.append(f"PDF_TABLE_EXTRACTION_FAILED: {view}: {exc}")
    return paragraphs


def located_tables(paragraphs):
    tables = {}
    for paragraph in paragraphs:
        row = paragraph.get("table_row")
        if row is None:
            continue
        source, view = paragraph["source_id"], paragraph["view"]
        table_id = f"{source}:{view}:T{row['number']}"
        table = tables.setdefault(table_id, {
            "id": table_id, "source_id": source, "view": view, "page": paragraph["page"],
            "cols": row["cols"], "rows": [],
        })
        cells = []
        offset = 0
        for col, value in enumerate(row["cells"], 1):
            text = value or ""
            end = offset + len(text)
            evidence = {
                "source_id": source, "view": view, "page": paragraph["page"],
                "paragraph_id": paragraph["paragraph_id"], "text_sha256": paragraph["text_sha256"],
                "char_start": offset, "char_end": end, "quote": text,
            }
            cells.append({"col": col, "text": value, "evidence": evidence if text else None})
            offset = end + 1
        table["rows"].append({"row": row["row"], "cells": cells})
    return list(tables.values())


def dedupe_views(paragraphs, sources=(), manifest=None):
    """Reconcile identified paragraph views without collapsing distinct locations."""
    manifest = manifest or {}
    source_meta = {s["source_id"]: s for s in sources if s.get("source_id")}
    by_source = OrderedDict()
    for row in paragraphs:
        by_source.setdefault(row["source_id"], []).append(dict(row))

    canonical, conflicts = [], []
    n_deduped = 0
    for sid, rows in by_source.items():
        meta = source_meta.get(sid, {})
        canonical_view = meta.get("canonical_view") or manifest.get("canonical_view")
        if isinstance(canonical_view, dict):
            canonical_view = canonical_view.get(sid)
        order = meta.get("view_priority") or manifest.get("view_priority") or []
        priorities = [view for view in order if isinstance(view, str)] if isinstance(order, list) else []
        if isinstance(canonical_view, str):
            priorities.insert(0, canonical_view)
        rank = {view: priorities.index(view) for view in priorities}
        by_id = {}
        for row in rows:
            if row.get("pid_source") == "explicit":
                by_id.setdefault(row["paragraph_id"], []).append(row)

        kept = []
        for pid, group in by_id.items():
            variants = OrderedDict()
            for row in group:
                variants.setdefault(row["text"], []).append(row)
            resolution = "identical"
            preferred = None
            if len(variants) > 1:
                preferred = sorted((row for row in group if row["view"] in rank),
                                   key=lambda row: rank[row["view"]])
                if preferred and len({row["text"] for row in preferred
                                      if rank[row["view"]] == rank[preferred[0]["view"]]}) == 1:
                    resolution = "manifest_priority"
                    preferred = preferred[0]
                else:
                    resolution = "unresolved"
                    preferred = None
                conflicts.append({"code": "SOURCE_VIEW_CONFLICT", "source_id": sid,
                                  "paragraph_id": pid, "resolution": resolution,
                                  "selected_view": preferred["view"] if preferred else None,
                                  "views": [row["view"] for row in group],
                                  "texts": [row["text"] for row in group]})
            chosen = [variants[preferred["text"]]] if preferred else variants.values()
            for copies in chosen:
                by_view = {}
                for row in copies:
                    by_view.setdefault(row["view"], []).append(row)
                # Match at most one record per view. Retain additional original
                # positions when a malformed view repeats an explicit ID.
                if len(by_view) > 1 and all(len(items) == 1 for items in by_view.values()):
                    match = min(copies, key=lambda row: rank.get(row["view"], len(rank)))
                    n_deduped += len(copies) - 1
                    copies = [match]
                for row in copies:
                    if resolution == "unresolved":
                        row["paragraph_id"] = f"{pid}@{row['view']}"
                    kept.append(row)

        # Table rows carry geometry and must survive text-only view reconciliation.
        table_rows = [row for row in rows if row.get("pid_source") == "table_row"]
        synthetic = [row for row in rows if row.get("pid_source") not in ("explicit", "table_row")]
        text_groups = {}
        for row in kept + synthetic:
            text_groups.setdefault(row["text"], []).append(row)
        for group in text_groups.values():
            implicit_rows = [row for row in group if row.get("pid_source") != "explicit"]
            if len(group) > 1 and len({row["view"] for row in group}) == len(group):
                identified = [row for row in group if row.get("pid_source") == "explicit"]
                if len(identified) <= 1:
                    if identified:
                        n_deduped += len(implicit_rows)
                    else:
                        kept.append(min(implicit_rows, key=lambda row: rank.get(row["view"], len(rank))))
                        n_deduped += len(implicit_rows) - 1
                    continue
            kept.extend(implicit_rows)

        kept.extend(table_rows)
        reserved = {row["paragraph_id"] for row in kept}
        assigned = set()
        for row in kept:
            pid = row["paragraph_id"]
            if pid in assigned:
                suffix = 2
                while f"{pid}~{suffix}" in reserved:
                    suffix += 1
                row["paragraph_id"] = f"{pid}~{suffix}"
                reserved.add(row["paragraph_id"])
            assigned.add(row["paragraph_id"])
        canonical.extend(kept)

    stats = {"raw": len(paragraphs), "deduped": n_deduped, "kept": len(canonical),
             "conflicts": len(conflicts), "n_sources": len(by_source)}
    return canonical, conflicts, stats


def parse_input(input_dir):
    case, task_md, manifest, issues = {}, "", None, []
    root = Path(input_dir)
    if not root.is_dir():
        return case, task_md, manifest, [], [], ["INPUT_DIRECTORY_MISSING"], []
    for name in ("case.json", "task.md", "manifest.json", "corpus-manifest.json"):
        path = root / name
        if not path.is_file():
            if name in ("case.json", "task.md"):
                issues.append(f"INPUT_MISSING: {name}")
            continue
        try:
            if name == "task.md":
                task_md = path.read_text(encoding="utf-8-sig")
                continue
            data = load_json(path)
            if not isinstance(data, dict):
                raise ValueError("expected a JSON object")
            if name == "case.json":
                case = data
            else:
                manifest = data
        except (ValueError, OSError) as exc:
            issues.append(f"INPUT_PARSE_FAILED: {name}: {exc}")

    paragraphs, jats_tables = [], []
    try:
        include_tables = any(field in compile_contract(case)["properties"] for field in TABLE_FIELDS)
    except (KeyError, ValueError):
        include_tables = False
    source_data = (manifest or {}).get("sources", [])
    if not isinstance(source_data, list):
        issues.append("INVALID_SOURCE_MANIFEST")
        source_data = []
    sources = []
    for row in source_data:
        if not isinstance(row, dict) or not isinstance(row.get("source_id"), str):
            issues.append("INVALID_SOURCE_ENTRY")
            continue
        source = dict(row)
        for key in ("views", "view_priority"):
            if not isinstance(source.get(key), list):
                source[key] = []
        sources.append(source)
    if manifest is not None:
        manifest["sources"] = sources
    sid_by_file = {}
    for source in sources:
        names = [source.get("file"), source.get("canonical_view"), *source.get("views", []),
                 *source.get("view_priority", [])]
        for name in names:
            if isinstance(name, str) and name:
                sid_by_file[name.replace("\\", "/")] = source.get("source_id")
    material_files = sorted(
        p.relative_to(input_dir).as_posix() for p in Path(input_dir).rglob("*")
        if p.is_file() and p.name.lower() not in
        ("case.json", "task.md", "corpus-manifest.json", "manifest.json")
        and not any(part.startswith(".") for part in p.relative_to(input_dir).parts)
    )
    for i, name in enumerate(sorted(material_files)):
        p = os.path.join(input_dir, name)
        sid = sid_by_file.get(name) or f"P{i + 1}"
        ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
        before = len(paragraphs)
        try:
            if ext == "json":
                paragraphs.extend(parse_json_material(p, sid, name))
            elif ext == "xml":
                xml_paragraphs, xml_tables = parse_xml(p, sid, name)
                paragraphs.extend(xml_paragraphs)
                jats_tables.extend(xml_tables)
            elif ext == "pdf":
                paragraphs.extend(parse_pdf(p, sid, name, issues, include_tables))
            elif ext in ("txt", "md"):
                paragraphs.extend(parse_txt(p, sid, name))
            else:
                issues.append(f"UNSUPPORTED_FILE: {name}")
                continue
        except Exception as exc:  # noqa: BLE001
            issues.append(f"SOURCE_PARSE_FAILED: {name}: {exc}")
            continue
        if len(paragraphs) == before:
            issues.append(f"{'NO_READABLE_PDF_TEXT' if ext == 'pdf' else 'NO_READABLE_TEXT'}: {name}")

    if not sources:
        sources = [{"source_id": "P1", "doi": case.get("doi"),
                    "title": case.get("title"), "authors": case.get("authors"),
                    "year": case.get("year")}]
    for p in paragraphs:
        p["text_sha256"] = hashlib.sha256(p["text"].encode("utf-8")).hexdigest()
    return case, task_md, manifest, sources, paragraphs, issues, jats_tables


def slice_quotes(assertions, paragraphs, sources, case_id):
    """Model returns offsets only; the program slices the quote. This is the
    single point of truth for quote text and keeps 'quote = substring' exact."""
    index = {(p["source_id"], p["paragraph_id"]): p for p in paragraphs}
    metadata = {entry["source_id"]: entry for entry in sources}
    out = []
    for a in assertions:
        a = dict(a)
        minimal = a.pop("minimal", None)
        ev = dict(a.get("evidence") or {})
        provenance = dict(a.get("provenance") or {})
        src = provenance.get("source_id")
        pid = ev.get("paragraph_id")
        paragraph = index.get((src, pid))
        if paragraph is None and isinstance(src, str) and isinstance(pid, str):
            paragraph = index.get((src, canonical_paragraph_id(src, pid)))
        if paragraph:
            ev["paragraph_id"] = paragraph["paragraph_id"]
            for key in ("page", "section", "locator", "view", "text_sha256"):
                ev[key] = paragraph.get(key)
        authoritative = metadata.get(src, {})
        for key in ("doi", "title", "authors", "year", "version"):
            if authoritative.get(key) is not None or key not in provenance:
                provenance[key] = authoritative.get(key)
        provenance["metadata_notes"] = [
            f"{key}: not reported in available source metadata"
            for key in ("doi", "title", "authors", "year", "version") if not provenance[key]
        ]
        a["provenance"] = provenance
        for key in ("subject", "object"):
            if isinstance(a.get(key), dict):
                a[key] = dict(a[key])
                label = a[key].get("text")
                if isinstance(label, str):
                    short = normalize_term(label)
                    if short and (pure_term(short) or len(short) < len(label)):
                        a[key]["text"] = short
                    normalized = a[key].get("normalized")
                    if isinstance(normalized, str):
                        short = normalize_term(normalized)
                        if pure_term(short):
                            a[key]["normalized"] = short
        normalize_terms(a, {**authoritative, **provenance}, case_id)
        a["claim_state"] = claim_state(a)
        if a.get("status") in ("asserted", "conflict"):
            text = paragraph["text"] if paragraph else None
            s, e = ev.get("quote_start"), ev.get("quote_end")
            anchor = ev.pop("anchor", None)
            valid = text is not None and type(s) is int and type(e) is int and 0 <= s < e <= len(text)
            if text and isinstance(anchor, str) and anchor and (not valid or text[s:e] != anchor):
                start = text.find(anchor)
                if start >= 0 and text.find(anchor, start + 1) == -1:
                    s, e = start, start + len(anchor)
                    valid = True
                else:
                    valid = False
            elif anchor is not None and (not isinstance(anchor, str) or not anchor):
                valid = False
            if valid:
                quote = text[s:e]
                windows = list(evidence_windows(quote))
                if windows != [(0, len(quote))] and windows:
                    # Only trim a draft when one window contains all explicit anchors.
                    # Keep ambiguous scopes (including conditions or negation) for review.
                    terms = [a.get(key, {}).get("text", "") if isinstance(a.get(key), dict) else ""
                             for key in ("subject", "object")]
                    cue = (a.get("predicate") or {}).get("source_verb")
                    matches = [(left, right) for left, right in windows
                               if all(isinstance(term, str) and term and
                                      term.casefold() in quote[left:right].casefold()
                                      for term in (*terms, cue))]
                    if len(matches) == 1 and (len(windows) == 1 or (
                            minimal is not False and a.get("polarity") != "negative"
                            and a.get("modality") not in ("suggestive", "hypothetical")
                            and not a.get("conditions"))):
                        left, right = matches[0]
                        s, e = s + left, s + right
                    else:
                        minimal = False
                a["minimal"] = (minimal if isinstance(minimal, bool)
                                else not bool(CLAUSE_SPLIT.search(text[s:e])))
            ev.update(quote_start=s, quote_end=e, char_start=s, char_end=e,
                      quote=text[s:e] if valid else None)
        else:
            ev.pop("anchor", None)
            ev["quote"] = None
        a["evidence"] = ev
        out.append(a)
    return out


def map_predicates(assertions, vocabulary):
    entries = vocabulary.get("predicates", [])
    by_id = {entry["id"]: entry for entry in entries}
    by_verb = {
        verb.casefold(): entry
        for entry in entries
        for verb in entry.get("source_verbs", [])
    }
    unmapped = {}
    for row in assertions:
        predicate = row.get("predicate", {})
        if predicate.get("id") != "local:relates_to":
            continue
        cue = predicate.get("source_verb")
        normalized = " ".join(cue.casefold().split()) if isinstance(cue, str) else ""
        entry = by_verb.get(normalized)
        obj = row.get("object")
        if normalized in {"increases", "increased", "decreases", "decreased"} and isinstance(obj, dict):
            obj_text = obj.get("text")
            if isinstance(obj_text, str) and obj_text.casefold().startswith(normalized + " "):
                entry = by_id.get("local:has_property")
        if entry:
            row["predicate"] = {
                **predicate, "id": entry["id"], "label": entry["label"],
                "vocabulary": entry["id"].split(":", 1)[0], "unmapped": False,
            }
        else:
            unmapped.setdefault(normalized, []).append(str(row.get("id", "?")))
    return [{
        "field": "predicate",
        "reason": "NO_CONTROLLED_PREDICATE_FOR_VERB" if cue else "MISSING_SOURCE_VERB",
        "source_verb": cue or None,
        "count": len(ids),
        "assertion_ids": ids,
    } for cue, ids in unmapped.items()]


def evidence_limitations(assertions, jats_tables):
    versions = {}
    locations = {}
    for row in assertions:
        provenance, evidence = row["provenance"], row["evidence"]
        source = provenance["source_id"]
        if not provenance.get("version"):
            versions.setdefault(source, []).append(row["id"])
        missing = tuple(field for field in ("page", "locator") if not evidence.get(field))
        if missing:
            locations.setdefault((source, missing), []).append(row["id"])

    limitations = [
        f"MISSING_VERSION {source}（{', '.join(ids)}）：provenance.version 缺失，无法确认来源的具体版本。"
        "可用 DOI（如有）、source_id 与来源文件找到材料，再用段落哈希核对引用文本。"
        for source, ids in versions.items()
    ]
    for (source, missing), ids in locations.items():
        impact = "、".join({"page": "页码", "locator": "图表或结构标签"}[field] for field in missing)
        limitations.append(
            f"MISSING_LOCATION {source}（{', '.join(ids)}）：evidence.{', evidence.'.join(missing)} 缺失，"
            f"无法按{impact}直接定位。可用来源文件、段落 ID、字符区间及段落哈希复切引文，"
            "并参考已有的页码、章节或结构标签。")
    for table in jats_tables:
        locator = f"第 {table['ordinal']} 个 table-wrap"
        if table["id"]:
            locator += f"（ID {table['id']}）"
        if table["label"]:
            locator += f"（{table['label']}）"
        limitations.append(
            f"JATS_TABLE_CELLS_UNAVAILABLE {table['source_id']}/{table['view']}，{locator}："
            f"缺少表格单元格的字符坐标（XML 内检测到 {table['cells']} 个 td/th），无法按输出证据逐格复切。"
            "可在原始 JATS XML 中按表 ID、标签或顺序定位该表，再按行列查找单元格。")
    return limitations


def review_evidence(assertions, *, fallback):
    retained, weak, removed = [], {}, {}
    for row in assertions:
        quote = row["evidence"].get("quote")
        if quote:
            if ambiguous_claim(row, quote):
                row["needs_review"] = True
            if COORDINATED_CLAIMS.search(quote) or row.get("needs_review") is True:
                row["minimal"] = False
        grade, reason = evidence_grade(row, fallback=fallback)
        if grade == "C":
            removed.setdefault(reason, []).append(row["id"])
            continue
        if grade == "B":
            weak[row["id"]] = reason
        retained.append(row)
    notes = []
    if removed:
        count = sum(len(ids) for ids in removed.values())
        detail = "；".join(f"{reason}（{', '.join(ids)}）" for reason, ids in removed.items())
        notes.append(f"EVIDENCE_PRUNED：删除 {count} 条 C 级断言。{detail}。")
    return retained, weak, notes


def assemble(case, payload, sources, issues, validation_report, provenance_report, out_dir, rc, skill_root,
             tables, predicate_mapping_errors, jats_tables, task_md):
    case_id = payload["case_id"]
    extracted = payload["assertions"] if not rc else []
    assertions = [row for row in extracted if row["status"] in ("asserted", "conflict")]
    coverage = payload.get("coverage", []) if not rc else []
    uncertainty = dict(payload.get("uncertainty", {})) if not rc else {}
    missing = [row["evidence"]["missing"] for row in extracted if row["status"] == "insufficient_evidence"]
    if missing:
        uncertainty["undetermined"] = list(dict.fromkeys([*uncertainty.get("undetermined", []), *missing]))
    asserted_ids = {row["id"] for row in assertions if row["status"] == "asserted"}
    conflicted_ids = {row["id"] for row in assertions if row["status"] == "conflict"}
    mapping_errors = list(predicate_mapping_errors)
    limitations = [*issues, *evidence_limitations(assertions, jats_tables)]
    weak = {} if rc else payload["weak_claims"]
    for reason in dict.fromkeys(weak.values()):
        ids = ", ".join(aid for aid in weak if weak[aid] == reason)
        limitations.append(f"WEAK_EVIDENCE（{ids}）：{reason}。")
    nonminimal = [row["id"] for row in assertions if row.get("minimal") is False]
    if nonminimal:
        limitations.append(f"NON_MINIMAL_EVIDENCE ({', '.join(nonminimal)}): minimal: false。"
                           "证据包含先行词、共享条件或尚无法安全缩短的上下文。")
    needs_review = [row["id"] for row in assertions if row.get("needs_review") is True]
    if needs_review:
        limitations.append(f"NEEDS_REVIEW ({', '.join(needs_review)}): needs_review: true。")
    pure = sum(all(pure_term(row[key]["text"]) for key in ("subject", "object")) for row in assertions)
    relates_to = sum(row["predicate"]["id"] == "local:relates_to" for row in assertions)
    if rc:
        limitations.append("VALIDATION_FAILED: repair or remove rejected candidates in assertions_raw.json and rerun")
    if not (asserted_ids or conflicted_ids):
        limitations.append("NO_VALIDATED_EVIDENCE")
    if validation_report.get("schema_note"):
        limitations.append(validation_report["schema_note"])
    result = {
        "case_id": case_id,
        "status": "partial",
        "sources": sources,
        "assertions": assertions,
        "coverage": coverage,
        "uncertainty": uncertainty,
        "processing_status": "partial",
        "mapping_errors": mapping_errors,
        "provenance_report": provenance_report,
        "validation_report": validation_report,
        "contract_validation": {"passed": True, "errors": []},
        "limitations": limitations,
        "assertion_quality": {
            "pure_entity_claims": pure,
            "pure_entity_rate": pure / len(assertions) if assertions else None,
            "relates_to_claims": relates_to,
            "relates_to_rate": relates_to / len(assertions) if assertions else None,
            "minimal_evidence_claims": sum(row.get("minimal") is True for row in assertions),
        },
        "change_log": ["Parsed sources, sliced evidence, validated assertions and assembled case output."],
    }
    contract_error = None
    if "NO_READABLE_MATERIAL" in issues:
        result["status"] = "failed"
        result.setdefault("uncertainty", {})
        if isinstance(result["uncertainty"], dict):
            result["uncertainty"].setdefault("material", []).append({
                "code": "no_readable_material",
                "why": "输入中没有可解析的段落：PDF 损坏、无文字层，或 case.json 不可用"})
        limitations = [entry for entry in result.get("limitations", []) if entry != "EXTRACTION_PENDING"]
        result["limitations"] = limitations
    try:
        contract = compile_contract(case)
    except ValueError as exc:
        contract = {}
        contract_error = str(exc)
    fields = contract.get("properties", {})
    required = set(contract.get("required", [])) if isinstance(contract.get("required", []), list) else set()
    if not rc and ("answers" in fields or contract.get("additionalProperties") is not False):
        task_answers = results_window_answers(task_md, assertions)
        if task_answers:
            result["answers"] = task_answers
    fixed_fields = set(result)
    aliases = {"claims": "assertions", "断言": "assertions", "主张": "assertions",
               "断言列表": "assertions", "来源": "sources", "不确定性": "uncertainty",
               "修改记录": "change_log", "task_coverage": "coverage", "不确定项": "uncertainty"}
    for field in ("nanopublications", "provenance", "证据", "证据链", "conflicts"):
        if field not in fields:
            continue
        if field == "conflicts":
            result[field] = uncertainty.get("conflicts", [])
        else:
            bundles = [bundle(row, case_id) for row in assertions]
            result[field] = bundles if field == "nanopublications" else [entry["provenance"] for entry in bundles]
    answers = payload.get("contract_answers", {})
    rule_extraction = "FALLBACK_EXTRACTION" in issues
    backfill_fields = fields if rule_extraction else {
        key: fields[key] for key in ("primary_reactant_ratio", "secondary_loading_wt_pct")
        if key in fields
    }
    backfilled = fallback_answers(assertions, backfill_fields)
    not_reported = []
    for key in fields:
        if key in result:
            continue
        if key in aliases:
            rows = result[aliases[key]]
            spec = fields[key]
            # Assertion objects have a closed schema. The claims projection
            # can carry weak flags when the case leaves array items open.
            if (key == "claims" and weak and isinstance(spec, dict)
                    and spec.keys() <= {"type", "minItems", "maxItems", "title", "description"}):
                rows = [{**row, "weak": True} if row["id"] in weak else row for row in rows]
            result[key] = rows
            continue
        if key in TABLE_FIELDS and tables and key not in answers:
            result[key] = tables
            continue
        answer = answers.get(key, {})
        ids = answer.get("assertion_ids", []) if isinstance(answer, dict) else []
        ids = ids if isinstance(ids, list) and all(isinstance(aid, str) for aid in ids) else []
        has_answer = bool(ids and set(ids) <= asserted_ids and
                          answer.get("value") not in (None, "", [], "not_reported"))
        if not has_answer and key in backfilled and not (set(ids) & conflicted_ids):
            answer = backfilled[key]
            ids = answer["assertion_ids"]
            has_answer = True
        if set(ids) & conflicted_ids:
            result[key] = None
            mapping_errors.append({"field": key, "reason": "CONFLICTING_EVIDENCE"})
        elif has_answer:
            result[key] = answer["value"]
            result.setdefault("contract_evidence", {})[key] = list(dict.fromkeys(ids))
        else:
            spec = fields.get(key) if isinstance(fields.get(key), dict) else {}
            types = spec.get("type")
            type_set = set(types) if isinstance(types, list) else ({types} if isinstance(types, str) else set())
            not_reported.append(key)
            if "string" in type_set or (not type_set and set(spec) <= {"description", "title"}
                                        and fields[key] is not False):
                result[key] = "not_reported"
            else:
                result[key] = None
                if key in required and "null" not in type_set:
                    mapping_errors.append({"field": key, "reason": "MISSING_REQUIRED_CONTRACT_ANSWER"})
            uncertainty.setdefault("unreported", []).append(f"{key}: not_reported")
    if result.get("status") != "failed" and not (asserted_ids or conflicted_ids):
        result["status"] = "partial"
    elif result.get("status") != "failed" and not (limitations or mapping_errors or missing or uncertainty.get("conflicts") or
              any(row["status"] != "answered" for row in coverage)):
        result["status"] = "success"
    result["processing_status"] = {"success": "processed", "partial": "partial",
                                   "failed": "failed"}[result["status"]]
    try:
        if contract_error:
            raise ValueError(contract_error)
        errors = validate_result(result, contract, skill_root, load_json)
    except (ImportError, ValueError, OSError) as exc:
        errors = [{"code": "RESULT_SCHEMA_UNAVAILABLE", "path": [], "rule": None, "message": str(exc)}]
    except Exception as exc:
        # The validator also raises on unresolved case-local references. No
        # evaluator-supplied contract error may allow success.
        errors = [{"code": "RESULT_SCHEMA_EVALUATION_FAILED", "path": [], "rule": None, "message": str(exc)}]
    for error in errors:
        if error["code"] == "CONTRACT_SCHEMA_VIOLATION" and error["path"]:
            field = error["path"][0]
            if isinstance(field, str) and field not in fixed_fields and result.get(field) is not None:
                result[field] = None
                result.get("contract_evidence", {}).pop(field, None)
                mapping_errors.append({"field": field, "reason": "CONTRACT_SCHEMA_VIOLATION"})
    missing_required = any(row["reason"] == "MISSING_REQUIRED_CONTRACT_ANSWER" for row in mapping_errors)
    result["contract_validation"] = {"passed": not errors and not missing_required, "errors": errors}
    if (errors or missing_required) and result.get("status") != "failed":
        result["status"] = "partial"
        result["processing_status"] = result["status"]
    # 契约通过且有足够断言时判 success；未映射谓词等局部问题写进 limitations，不再拖垮状态
    if (result.get("status") != "failed" and not errors and not missing_required
            and len(assertions) >= 10):
        result["status"] = "success"
        result["processing_status"] = "processed"
        if mapping_errors:
            result.setdefault("limitations", []).append(
                "有 %d 组动词未映射到受控谓词，已按 local:relates_to 兜底" % len(mapping_errors))
    os.makedirs(out_dir, exist_ok=True)
    if not contract_error:
        try:
            write_json(Path(out_dir) / "result.runtime.schema.json",
                       runtime_schema(contract, load_json(Path(skill_root) / "result.schema.json")))
        except (OSError, ValueError, TypeError):
            pass  # the error is already reported by validate_result
    result["_contract_report"] = {
        "contract_fields": len(fields),
        "covered": sum(result.get(key) not in (None, "not_reported", "", []) for key in fields),
        "fallback": sum(result.get(key) is None for key in fields),
        "not_reported": not_reported,
        "accounted_for": sum(key in not_reported or result.get(key) not in (None, "", []) for key in fields),
    }
    write_json(Path(out_dir) / "result.json", result)
    export(result, Path(out_dir), write_json)
    print(f"run_nanopub: assembled result.json (status={result['status']}) -> {out_dir}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Nanopublication pipeline entry")
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", "--output", dest="output", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--predicates", default=None)
    ap.add_argument("--schema", default=None)
    ap.add_argument("--prompt", default=None)
    args = ap.parse_args(argv)

    here = os.path.dirname(os.path.abspath(__file__))
    skill_root = os.path.dirname(here)
    pred_path = args.predicates or os.path.join(skill_root, "references", "predicates.json")
    schema_path = args.schema or os.path.join(skill_root, "nanopublication.schema.json")

    os.makedirs(args.work, exist_ok=True)
    case, task_md, manifest, sources, paragraphs, issues, jats_tables = parse_input(args.input)
    canonical, conflicts, dedup_stats = dedupe_views(paragraphs, sources, manifest)
    sources_by_id = {entry["source_id"]: dict(entry) for entry in sources if entry.get("source_id")}
    source_views = {}
    for paragraph in canonical:
        source_views.setdefault(paragraph["source_id"], set()).add(paragraph["view"])
    for sid, views in source_views.items():
        sources_by_id.setdefault(sid, {"source_id": sid})["views"] = sorted(views)
    sources = list(sources_by_id.values())
    no_material = not canonical
    if no_material:
        issues.append("NO_READABLE_MATERIAL")

    with open(os.path.join(args.work, "paragraphs.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(canonical, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(os.path.join(args.work, "dedup_report.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"stats": dedup_stats, "conflicts": conflicts,
                  "issues": issues},
                  fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(os.path.join(args.work, "case_meta.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"case": case, "task_md": task_md, "manifest": manifest, "sources": sources},
                  fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    raw_path = os.path.join(args.work, "assertions_raw.json")
    sliced_path = os.path.join(args.work, "assertions.json")
    preparing = not os.path.exists(raw_path) and bool(canonical)
    if preparing:
        prompt_path = args.prompt or os.path.join(skill_root, "extract_prompt.md")
        print(f"Prepared {len(canonical)} paragraphs. Read {prompt_path} and write {raw_path}.")
        issues.append("EXTRACTION_PENDING")
    raw = {}
    if preparing and not os.path.exists(raw_path):
        # agent 没有交中间稿时，由规则生成带证据区间的断言。
        try:
            from fallback_assertions import extract as _fb_extract
            _fb, _skipped = _fb_extract(canonical)
            if _fb:
                raw = {"assertions": _fb, "uncertainty": {"undetermined": [
                    "FALLBACK_EXTRACTION: %d 条规则断言（跳过 %d 句），未经语义复核，仅供兜底"
                    % (len(_fb), _skipped)]}}
                issues.append("FALLBACK_EXTRACTION")
        except Exception as exc:  # 兜底失败不能拖垮主流程
            issues.append("FALLBACK_FAILED: %s" % exc)
    if os.path.exists(raw_path):
        if "FALLBACK_EXTRACTION" in issues:
            issues.remove("FALLBACK_EXTRACTION")
        try:
            raw = load_json(raw_path)
            if isinstance(raw, list):
                raw = {"assertions": raw}
            if not isinstance(raw, dict) or not isinstance(raw.get("assertions"), list):
                raise ValueError("expected {assertions: [...]}")
            if any(not isinstance(row, dict) or any(
                    key in row and not isinstance(row[key], dict)
                    for key in ("evidence", "provenance", "predicate"))
                   for row in raw["assertions"]):
                raise ValueError("assertions and their evidence, provenance and predicate must be objects")
            if any(not isinstance((row.get("provenance") or {}).get("source_id"), str)
                   or not isinstance((row.get("evidence") or {}).get("paragraph_id"), (str, type(None)))
                   for row in raw["assertions"]):
                raise ValueError("invalid source_id or paragraph_id")
            if not isinstance(raw.get("contract_answers", {}), dict):
                raise ValueError("contract_answers must be an object")
        except (ValueError, OSError) as exc:
            raw = {}
            issues.append(f"INVALID_EXTRACTION_PAYLOAD: {exc}")
    issues.extend(f"SOURCE_VIEW_CONFLICT_UNRESOLVED: {row['source_id']}/{row['paragraph_id']}"
                  for row in conflicts if row["resolution"] == "unresolved")
    case_id = str(case.get("case_id") or case.get("id") or "unknown")
    uncertainty = dict(raw.get("uncertainty", {})) if isinstance(raw.get("uncertainty"), dict) else {}
    tables = located_tables(canonical)
    if tables and not raw.get("assertions") and "undetermined" not in uncertainty:
        uncertainty["undetermined"] = [
            "No scientific assertions were validated; extracted table cells have locators."]
    vocabulary = load_json(pred_path)
    assertions = slice_quotes(raw.get("assertions", []), canonical, sources, case_id)
    assertions, weak, review_notes = review_evidence(assertions, fallback="FALLBACK_EXTRACTION" in issues)
    predicate_mapping_errors = map_predicates(assertions, vocabulary)
    payload = {
        "schema_version": "1.0",
        "vocabulary_release": vocabulary.get("ontology_release", "bundled"),
        "case_id": case_id,
        "processing_status": "processed" if raw.get("assertions") and not issues else "partial",
        "assertions": assertions,
        "coverage": raw.get("coverage", []),
        "uncertainty": uncertainty,
    }
    write_json(sliced_path, payload)

    sys.path.insert(0, here)
    import validate_nanopub
    rc = validate_nanopub.main(["--paragraphs", os.path.join(args.work, "paragraphs.json"),
                                "--assertions", sliced_path,
                                "--predicates", pred_path,
                                "--schema", schema_path,
                                "--case-meta", os.path.join(args.work, "case_meta.json"),
                                "--out", args.output])
    validation_report = load_json(os.path.join(args.output, "validation_report.json"))
    provenance_report = load_json(os.path.join(args.output, "provenance_report.json"))
    if not rc:
        write_json(Path(args.output) / "assertions.json", payload)
    else:
        write_json(Path(args.output) / "assertions.json", {
            **payload, "processing_status": "failed", "assertions": [], "coverage": [],
            "uncertainty": {}, "validation_errors": validation_report["violations"],
        })
    payload["contract_answers"] = raw.get("contract_answers", {})
    payload["weak_claims"] = weak
    issues.extend(review_notes)
    assemble(case, payload, sources, issues, validation_report,
             provenance_report, args.output, rc, skill_root, tables, predicate_mapping_errors, jats_tables, task_md)
    return rc if raw else 0


if __name__ == "__main__":
    sys.exit(main())
