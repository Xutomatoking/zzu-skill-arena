#!/usr/bin/env python3
"""Compute the six adjudication metrics from a human-judged table.

Inputs:
  --adjudication  CSV with columns:
      assertion_id, atomic_pass, evidence_sufficient, offset_pass,
      predicate_pass, provenance_pass, human_verdict, defect_reason
  --assertions    assertions.json (for the insufficient_evidence count)
  --report        validation_report.json (for the mechanical quote re-slice rate)

Output: metrics.json with semantic adjudication, mechanical replay and coverage
metrics. The review must cover the entire evaluated assertion set.
"""
import argparse
import csv
import json
from pathlib import Path


def _bool(v):
    s = str(v).strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    raise ValueError(f"expected explicit true/false verdict, got {v!r}")


def unique_by_id(rows, key):
    indexed = {}
    for row in rows:
        identifier = row.get(key)
        if not isinstance(identifier, str) or not identifier.strip() or identifier in indexed:
            raise ValueError(f"missing or duplicate {key}: {identifier!r}")
        indexed[identifier] = row
    return indexed


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--adjudication", required=True)
    ap.add_argument("--assertions", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--task-ids", help="JSON array of task IDs recorded before the run")
    ap.add_argument("--out", default=".")
    args = ap.parse_args(argv)

    with open(args.adjudication, encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    payload = json.loads(Path(args.assertions).read_text(encoding="utf-8"))
    assertions = payload if isinstance(payload, list) else payload["assertions"]
    columns = ["atomic_pass", "evidence_sufficient", "offset_pass", "predicate_pass", "provenance_pass"]
    try:
        adjudicated = unique_by_id(rows, "assertion_id")
        output = unique_by_id(assertions, "id")
        if adjudicated.keys() != output.keys():
            raise ValueError(f"adjudication IDs differ from output: "
                             f"missing={sorted(output.keys() - adjudicated.keys())}; "
                             f"unexpected={sorted(adjudicated.keys() - output.keys())}")
        for row in rows:
            verdict = (row.get("human_verdict") or "").strip().lower()
            if verdict not in ("accept", "reject", "revise"):
                raise ValueError(f"invalid verdict for {row['assertion_id']}: {verdict!r}")
            if verdict != "accept" and not (row.get("defect_reason") or "").strip():
                raise ValueError(f"defect_reason required for {row['assertion_id']}")
            for key in columns:
                _bool(row.get(key))
        task_ids = json.loads(Path(args.task_ids).read_text(encoding="utf-8")) if args.task_ids else []
        if not isinstance(task_ids, list) or not all(isinstance(item, str) and item for item in task_ids):
            raise ValueError("task IDs must be a JSON array of nonempty strings")
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("task IDs must be unique")
        coverage = unique_by_id(payload.get("coverage", []) if isinstance(payload, dict) else [], "question_id")
    except ValueError as exc:
        ap.error(str(exc))
    n = len(rows)
    metrics = {
        "n_adjudicated": n,
        "atomic_pass_rate": None,
        "evidence_sufficient_rate": None,
        "predicate_pass_rate": None,
        "provenance_pass_rate": None,
        "insufficient_evidence_count": 0,
        "quote_reslice_pass_rate": None,
        "accepted": 0,
        "rejected": 0,
        "revised": 0,
        "per_row": [],
    }
    if n:
        for key in columns:
            metrics[key + "_rate"] = round(100.0 * sum(_bool(r.get(key)) for r in rows) / n, 1)
        for r in rows:
            verdict = str(r.get("human_verdict", "")).strip().lower()
            if verdict == "accept":
                metrics["accepted"] += 1
            elif verdict == "reject":
                metrics["rejected"] += 1
            elif verdict == "revise":
                metrics["revised"] += 1
            metrics["per_row"].append({
                "assertion_id": r.get("assertion_id"),
                "human_verdict": r.get("human_verdict"),
                "defect_reason": r.get("defect_reason"),
            })

    metrics["insufficient_evidence_count"] = sum(
        1 for a in assertions if a.get("status") == "insufficient_evidence")
    asserted = [aid for aid, row in output.items() if row.get("status") in ("asserted", "conflict")]
    unsupported = sum(not _bool(adjudicated[aid]["evidence_sufficient"]) for aid in asserted)
    metrics["asserted_count"] = len(asserted)
    metrics["unsupported_asserted_count"] = unsupported
    metrics["unsupported_asserted_rate"] = round(100 * unsupported / len(asserted), 1) if asserted else None
    metrics["coverage_items"] = len(coverage)
    metrics["coverage_completeness_pct"] = (
        round(100 * len(set(task_ids) & coverage.keys()) / len(task_ids), 1) if task_ids else None)

    rep = json.load(open(args.report, encoding="utf-8"))
    metrics["quote_reslice_pass_rate"] = rep.get("verified_pct")

    Path(args.out).mkdir(parents=True, exist_ok=True)
    with (Path(args.out) / "metrics.json").open("w", encoding="utf-8", newline="\n") as fh:
        json.dump(metrics, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
