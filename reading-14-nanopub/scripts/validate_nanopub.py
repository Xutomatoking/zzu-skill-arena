#!/usr/bin/env python3
"""Validate nanopublication assertions.

Checks, in order of precedence:
  1. status rules (asserted/conflict require non-null quote+offsets;
     insufficient_evidence requires null quote/offsets + reason_code + missing);
  2. quote re-slicing: paragraph.text[quote_start:quote_end] == quote, over
     Unicode code points, 0-based, left-closed/right-open;
  3. predicate triple: id in the fixed controlled vocabulary AND label matches
     AND vocabulary matches the id namespace; local:* requires unmapped=true and
     source_verb;
  4. required validation when a JSON Schema is requested.

Exit code is 0 only when every checked assertion passes; any violation is
non-zero. This is the machine '可核验' evidence, not a text claim.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from result_contract import compile_contract, validate_result
from verify_quotes import exact_slice


def load_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def check_result_file(path, paragraphs_path, case_meta_path):
    skill_root = Path(__file__).resolve().parents[1]
    try:
        result = load_json(path)
        if case_meta_path:
            contract = compile_contract(load_json(case_meta_path)["case"])
        else:
            contract = load_json(Path(path).with_name("result.runtime.schema.json"))
            # The exported runtime schema already references the core schema.
            # validate_result adds that reference and resolves it locally.
            contract["allOf"].pop()
        errors = validate_result(result, contract, skill_root, load_json)
        if not errors and paragraphs_path:
            paragraphs = build_para_index(load_json(paragraphs_path))
            for assertion in result["assertions"]:
                status, code, message = check_quote(assertion, paragraphs)
                if status != "ok":
                    errors.append({"code": code, "message": message})
            for field in ("tables", "表格"):
                for table in result.get(field) or []:
                    for row in table["rows"]:
                        if len(row["cells"]) != table["cols"]:
                            errors.append({"code": "TABLE_COLUMN_MISMATCH", "message": table["id"]})
                        for cell in row["cells"]:
                            evidence = cell["evidence"]
                            if not cell["text"] and evidence is None:
                                continue
                            if not evidence or cell["text"] != evidence["quote"] or not exact_slice(
                                    paragraphs.get((evidence["source_id"], evidence["paragraph_id"]), ""),
                                    evidence["char_start"], evidence["char_end"], evidence["quote"]):
                                errors.append({"code": "TABLE_CELL_OFFSET_MISMATCH", "message": table["id"]})
    except (ImportError, OSError, ValueError, KeyError, IndexError, AttributeError, TypeError) as exc:
        errors = [{"code": "RESULT_VALIDATION_FAILED", "message": str(exc)}]
    for error in errors:
        print(f"  [{error['code']}] {error['message']}")
    print(f"validate_nanopub: {'FAIL' if errors else 'OK'}  result contract"
          + (" and evidence offsets" if paragraphs_path else ""))
    return bool(errors)


def namespace_of(pred_id: str) -> str:
    # CURIE prefixes are case-sensitive: "RO" / "BFO" / "GO" / "SIO" are
    # uppercase, the controlled fallback is lowercase "local".
    return pred_id.split(":", 1)[0]


def load_predicates(path):
    data = load_json(path)
    by_id = {p["id"]: p for p in data.get("predicates", [])}
    return data, by_id


def build_para_index(paragraphs):
    idx = {}
    for p in paragraphs:
        key = (p.get("source_id"), p.get("paragraph_id"))
        idx[key] = p.get("text", "")
    return idx


def check_status(assertion):
    status = assertion.get("status")
    ev = assertion.get("evidence") or {}
    if status == "insufficient_evidence":
        if ev.get("quote") is not None or ev.get("quote_start") is not None or ev.get("quote_end") is not None:
            return ("error", "STATUS_VIOLATION", "insufficient_evidence must carry null quote/quote_start/quote_end")
        if not ev.get("missing") or not ev.get("reason_code"):
            return ("error", "STATUS_VIOLATION", "insufficient_evidence requires evidence.missing and evidence.reason_code")
        return ("ok", None, None)
    if status in ("asserted", "conflict"):
        if not isinstance(ev.get("quote"), str) or not ev["quote"]:
            return ("error", "STATUS_VIOLATION", f"status {status!r} requires a non-empty evidence.quote")
        if type(ev.get("quote_start")) is not int or type(ev.get("quote_end")) is not int:
            return ("error", "STATUS_VIOLATION", f"status {status!r} requires integer quote_start/quote_end")
        if not ev.get("paragraph_id"):
            return ("error", "STATUS_VIOLATION", f"status {status!r} requires evidence.paragraph_id")
        return ("ok", None, None)
    return ("error", "STATUS_VIOLATION", f"unknown assertion status {status!r}")


def check_quote(assertion, para_index):
    status = assertion.get("status")
    if status == "insufficient_evidence":
        return ("ok", None, None)  # no quote to re-slice; status check already passed
    ev = assertion.get("evidence") or {}
    src = (assertion.get("provenance") or {}).get("source_id")
    pid = ev.get("paragraph_id")
    text = para_index.get((src, pid))
    if text is None:
        return ("error", "OFFSET_MISMATCH", f"paragraph not found: source={src} paragraph={pid}")
    start, end = ev.get("quote_start"), ev.get("quote_end")
    if not exact_slice(text, start, end, ev.get("quote")):
        return ("error", "OFFSET_MISMATCH", f"re-slice mismatch for {src}/{pid} [{start}:{end}]")
    if ev.get("char_start", start) != start or ev.get("char_end", end) != end:
        return ("error", "OFFSET_MISMATCH", f"offset aliases disagree for {src}/{pid}")
    return ("ok", None, None)


def check_predicate(pred, by_id):
    pid = pred.get("id")
    if not isinstance(pid, str) or not pid:
        return ("error", "PREDICATE_VIOLATION", "predicate.id missing")
    entry = by_id.get(pid)
    if entry is None:
        return ("error", "PREDICATE_VIOLATION", f"predicate {pid!r} not in the fixed controlled vocabulary")
    if pred.get("label") != entry["label"]:
        return ("error", "PREDICATE_VIOLATION",
                f"{pid} label {pred.get('label')!r} != controlled label {entry['label']!r}")
    ns = namespace_of(pid)
    if pred.get("vocabulary") != ns:
        return ("error", "PREDICATE_VIOLATION",
                f"{pid} vocabulary {pred.get('vocabulary')!r} != id namespace {ns!r}")
    if entry.get("fallback") or pid == "local:relates_to":
        cue = pred.get("source_verb")
        if pred.get("unmapped") is not True or not isinstance(cue, str) or not cue.strip():
            return ("error", "PREDICATE_VIOLATION",
                    "fallback predicate requires unmapped=true and a non-empty source_verb")
    elif pred.get("unmapped") is True:
        return ("error", "PREDICATE_VIOLATION", "controlled predicate cannot be marked unmapped")
    return ("ok", None, None)


def check_links(payload, assertions):
    errors = []
    status_by_id = {}
    for assertion in assertions:
        aid = assertion.get("id")
        if not isinstance(aid, str) or aid in status_by_id:
            errors.append({"code": "INVALID_ASSERTION_ID", "message": f"Missing or duplicate ID: {aid!r}"})
        else:
            status_by_id[aid] = assertion.get("status")
    coverage = payload.get("coverage", [])
    uncertainty = payload.get("uncertainty", {})
    conflicts = uncertainty.get("conflicts", []) if isinstance(uncertainty, dict) else None
    linked_conflicts = set()
    question_ids = set()
    for kind, rows in (("coverage", coverage), ("conflict", conflicts)):
        if not isinstance(rows, list):
            errors.append({"code": "INVALID_LINKS", "message": f"{kind} must be a list"})
            continue
        for row in rows:
            row = row if isinstance(row, dict) else {}
            if kind == "coverage":
                question_id = row.get("question_id")
                if not isinstance(question_id, str) or not question_id or question_id in question_ids:
                    errors.append({"code": "INVALID_QUESTION_ID",
                                   "message": f"Missing or duplicate question ID: {question_id!r}"})
                else:
                    question_ids.add(question_id)
            ids = row.get("assertion_ids", [])
            expected = "conflict" if kind == "conflict" or row.get("status") == "conflict" else "asserted"
            valid = isinstance(ids, list) and all(
                isinstance(aid, str) and status_by_id.get(aid) == expected for aid in ids)
            if kind == "conflict":
                valid = valid and len(set(ids)) >= 2 and row.get("conditions_comparable") is True
                if valid:
                    linked_conflicts.update(ids)
            elif row.get("status") in ("answered", "conflict"):
                valid = valid and len(ids) >= (2 if expected == "conflict" else 1)
            else:
                valid = valid and bool(row.get("reason_code"))
            if not valid:
                errors.append({"code": "INVALID_LINKS", "message": f"Invalid {kind} links: {ids!r}"})
    for aid, status in status_by_id.items():
        if status == "conflict" and aid not in linked_conflicts:
            errors.append({"code": "UNPAIRED_CONFLICT", "assertion_id": aid,
                           "message": "Conflict requires a comparable, evidence-bound pair."})
    return errors


def schema_errors(assertions, schema_path):
    if not os.path.exists(schema_path):
        return None, "schema file not found"
    try:
        import jsonschema as js
    except ImportError as exc:
        return None, f"jsonschema unavailable ({exc})"
    try:
        schema = load_json(schema_path)
        js.Draft7Validator.check_schema(schema)
        validator = js.Draft7Validator(schema)
        errs = sorted(validator.iter_errors(assertions), key=lambda e: tuple(map(str, e.path)))
    except (ValueError, OSError, js.SchemaError) as exc:
        return None, f"schema unavailable ({exc})"
    return errs, None


def normalize_doi(value):
    if not isinstance(value, str):
        return ""
    value = value.strip().casefold()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if value.startswith(prefix):
            return value[len(prefix):].strip()
    return value


def check_source_metadata(assertions, meta):
    sources = {row["source_id"]: row for row in meta.get("sources", [])}
    root_doi = normalize_doi(meta.get("case", {}).get("doi"))
    errors = []
    for assertion in assertions:
        provenance = assertion.get("provenance") or {}
        sid = provenance.get("source_id")
        actual = normalize_doi(provenance.get("doi"))
        declared = normalize_doi(sources.get(sid, {}).get("doi"))
        if sid != "P1" and root_doi and actual == root_doi and declared != root_doi:
            errors.append({"code": "ROOT_METADATA_LEAK", "assertion_id": assertion.get("id", "?"),
                           "message": "Non-primary DOI repeats the case root without source confirmation."})
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser(description="Validate nanopublication assertions")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--result", help="result.json, with its runtime schema or --case-meta")
    mode.add_argument("--assertions", help="assertions JSON (array or {assertions:[...]})")
    ap.add_argument("--paragraphs", help="parsed paragraphs JSON for checking evidence offsets")
    ap.add_argument("--predicates", help="controlled vocabulary JSON (references/predicates.json)")
    ap.add_argument("--schema", default=None, help="optional assertion-set JSON Schema")
    ap.add_argument("--case-meta", help="case and manifest metadata produced by run_nanopub.py")
    ap.add_argument("--out", default=".", help="output directory for reports")
    args = ap.parse_args(argv)
    if args.result:
        return check_result_file(args.result, args.paragraphs, args.case_meta)
    if not args.paragraphs or not args.predicates:
        ap.error("--assertions requires --paragraphs and --predicates")

    paragraphs = load_json(args.paragraphs)
    if isinstance(paragraphs, dict):
        paragraphs = paragraphs.get("paragraphs", [])
    payload = load_json(args.assertions)
    if isinstance(payload, dict):
        assertions = payload.get("assertions", [])
        case_id = payload.get("case_id", "")
    else:
        assertions = payload
        case_id = ""

    _pred_meta, by_id = load_predicates(args.predicates)
    para_index = build_para_index(paragraphs)

    violations = []
    n_quotes = n_offset = n_predicate = n_status = 0
    for a in assertions:
        aid = a.get("id", "?")
        res, code, msg = check_status(a)
        if res != "ok":
            violations.append({"code": code, "assertion_id": aid, "message": msg})
            n_status += 1
        if a.get("status") in ("asserted", "conflict"):
            if res == "ok":
                res, code, msg = check_quote(a, para_index)
                if res != "ok":
                    violations.append({"code": code, "assertion_id": aid, "message": msg})
            if res != "ok":
                n_offset += 1
            else:
                n_quotes += 1
        res, code, msg = check_predicate(a.get("predicate") or {}, by_id)
        if res != "ok":
            violations.append({"code": code, "assertion_id": aid, "message": msg})
            n_predicate += 1
        elif (a.get("status") in ("asserted", "conflict") and a["predicate"]["vocabulary"] == "local"
              and a["predicate"].get("source_verb") is not None):
            cue = a["predicate"].get("source_verb")
            quote = (a.get("evidence") or {}).get("quote")
            normalized_cue = " ".join(cue.casefold().split()) if isinstance(cue, str) else ""
            if isinstance(quote, str) and (not normalized_cue or
                    normalized_cue not in " ".join(quote.casefold().split())):
                violations.append({"code": "SOURCE_VERB_NOT_IN_QUOTE", "assertion_id": aid,
                                   "message": "The local relation cue must occur in its evidence quote."})
                n_predicate += 1

    if isinstance(payload, dict):
        violations.extend(check_links(payload, assertions))
    if args.case_meta:
        violations.extend(check_source_metadata(assertions, load_json(args.case_meta)))

    schema_errs, schema_note = schema_errors(payload if isinstance(payload, dict) else {"assertions": assertions},
                                             args.schema) if args.schema else (None, "schema not requested")

    schema_violations = 0
    if args.schema and schema_note:
        schema_violations = 1
        violations.append({"code": "SCHEMA_UNAVAILABLE", "message": schema_note})
    if schema_errs is not None:
        schema_violations = len(schema_errs)
        for e in schema_errs[:20]:
            violations.append({"code": "SCHEMA_VIOLATION", "message": e.message, "detail": str(list(e.path))})

    os.makedirs(args.out, exist_ok=True)
    checked = sum(1 for a in assertions if a.get("status") in ("asserted", "conflict"))
    report = {
        "quotes_checked": checked,
        "quotes_verified": n_quotes,
        "quotes_failed": n_offset,
        "verified_pct": round(100.0 * n_quotes / checked, 2) if checked else None,
        "method": "paragraph.text[quote_start:quote_end] == quote (Unicode code points)",
        "predicate_violations": n_predicate,
        "status_violations": n_status,
        "schema_violations": schema_violations,
        "schema_note": schema_note,
        "violations": violations,
    }
    with open(os.path.join(args.out, "validation_report.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    with open(os.path.join(args.out, "provenance_report.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({
            "quotes_checked": checked,
            "quotes_verified": n_quotes,
            "quotes_failed": n_offset,
            "verified_pct": report["verified_pct"],
            "method": report["method"],
        }, fh, ensure_ascii=False, indent=1)
        fh.write("\n")

    if violations:
        print(f"validate_nanopub: FAIL  {len(violations)} violation(s); "
              f"quotes {n_quotes}/{checked} verified; predicates {n_predicate}; "
              f"status {n_status}; schema {schema_violations}")
        for v in violations[:10]:
            print(f"  [{v['code']}] {v.get('assertion_id','')} {v['message']}")
        return 1
    print(f"validate_nanopub: OK  quotes {n_quotes}/{checked} verified; "
          f"predicate violations {n_predicate}; schema violations {schema_violations}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
