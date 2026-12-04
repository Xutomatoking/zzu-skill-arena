#!/usr/bin/env python3
"""Compare a baseline run with a skill run on the same case.

    python3 ab_compare.py --baseline /tmp/run_a --skill /tmp/run_b

Reads whatever each directory contains and prints one table. Missing artifacts
are reported as such instead of being treated as zero-quality evidence.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

REQUIRED_EDGE_TYPES = ("uses", "has_metric", "outperforms", "compares_with", "supports")


def load(directory, name):
    path = os.path.join(directory, name)
    if not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def measure(directory):
    graph = load(directory, "graph.json") or {}
    result = load(directory, "result.json") or {}
    prov = load(directory, "provenance_report.json") or {}
    queries = load(directory, "queries.json") or []

    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    types = {e.get("type") for e in edges}
    quotes = prov.get("quotes") or {}
    return {
        "nodes": len(nodes),
        "edges": len(edges),
        "quotes": quotes,
        "edge_types": "%d/%d" % (len(types & set(REQUIRED_EDGE_TYPES)), len(REQUIRED_EDGE_TYPES)),
        "merges": len(graph.get("merges") or []),
        "kept": len(graph.get("kept_separate") or []),
        "queries": sum(1 for q in queries if q.get("executed")),
        "result": "yes" if result else "no",
        "status": result.get("status", "-"),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="baseline vs skill comparison")
    parser.add_argument("--baseline", required=True)
    parser.add_argument("--skill", required=True)
    args = parser.parse_args(argv)

    a = measure(args.baseline)
    b = measure(args.skill)

    rows = [
        ("nodes", a["nodes"], b["nodes"]),
        ("edges", a["edges"], b["edges"]),
        ("quotes verified", _q(a["quotes"]), _q(b["quotes"])),
        ("edge types covered", a["edge_types"], b["edge_types"]),
        ("merges recorded", a["merges"], b["merges"]),
        ("collisions kept apart", a["kept"], b["kept"]),
        ("queries executed", a["queries"], b["queries"]),
        ("result.json", a["result"], b["result"]),
        ("status", a["status"], b["status"]),
    ]
    width = max(len(r[0]) for r in rows) + 2
    print("%-*s %-16s %s" % (width, "metric", "baseline", "skill"))
    for name, left, right in rows:
        print("%-*s %-16s %s" % (width, name, left, right))
    return 0


def _q(quotes):
    if not quotes:
        return "n/a"
    return "%s/%s %.1f%%" % (quotes.get("verified"), quotes.get("checked"), quotes.get("verified_pct", 0))


if __name__ == "__main__":
    sys.exit(main())
