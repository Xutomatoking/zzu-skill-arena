"""Validation: turn "traceable" from a claim into a measurement.

The central check re-slices every quote from the paragraph it cites and compares
byte for byte. A model cannot talk its way past it.
"""

from __future__ import annotations

import hashlib
import os

from .extract import ENTITY_TYPES
from .relations import REL_TYPES

REQUIRED_NODE_TYPES = ("Researcher", "Material", "Method", "Task", "Metric", "Claim")
REQUIRED_EDGE_TYPES = ("uses", "compares_with", "outperforms", "supports", "contradicts")


def validate(graph, corpus=None, queries=None, tasks=None):
    docs = {}
    if corpus:
        from . import graph as _graphmod
        for doc in corpus.get("documents", []):
            # build-time synthesises this paragraph; validation must see the
            # same paragraph space whether it is called from the CLI or directly
            _graphmod._ensure_metadata_paragraph(doc)
            docs[doc["source_id"]] = doc
    else:
        for doc in graph.get("documents", []):
            docs[doc["source_id"]] = doc

    failures = []
    limitations = []
    verified = 0
    checked = 0

    node_ids = set()
    for node in graph["nodes"]:
        if node["id"] in node_ids:
            failures.append({"check": "unique_node_id", "id": node["id"]})
        node_ids.add(node["id"])
        if node["scope"] == "instance" and len(node["source_ids"]) != 1:
            failures.append({
                "check": "instance_isolation", "node_id": node["id"],
                "detail": "instance node spans %d sources" % len(node["source_ids"]),
            })

    edge_ids = set()
    for edge in graph["edges"]:
        if not (edge.get("attribution_basis") or "").strip():
            failures.append({"check": "attribution_basis", "edge_id": edge["id"]})
        if edge["id"] in edge_ids:
            failures.append({"check": "unique_edge_id", "id": edge["id"]})
        edge_ids.add(edge["id"])
        if edge["subject_id"] not in node_ids or edge["object_id"] not in node_ids:
            failures.append({
                "check": "dangling_edge", "edge_id": edge["id"],
                "detail": "endpoint node missing",
            })

    # Quote verification for nodes and edges.
    for node in graph["nodes"]:
        for src in node.get("sources") or []:
            checked += 1
            ok, why = _verify_quote(docs, src)
            if ok:
                verified += 1
            else:
                failures.append({"check": "node_quote", "node_id": node["id"],
                                 "source_id": src.get("source_id"),
                                 "paragraph_id": src.get("paragraph_id"), "detail": why})
    for edge in graph["edges"]:
        checked += 1
        ok, why = _verify_quote(docs, edge, require_offsets=True)
        if ok:
            verified += 1
        else:
            failures.append({"check": "edge_quote", "edge_id": edge["id"],
                             "source_id": edge.get("source_id"),
                             "paragraph_id": edge.get("paragraph_id"), "detail": why})
        counter = edge.get("counter_evidence")
        if counter:
            checked += 1
            ok2, why2 = _verify_quote(docs, counter, require_offsets=True)
            if ok2:
                verified += 1
            else:
                failures.append({"check": "counter_evidence_quote", "edge_id": edge["id"],
                                 "source_id": counter.get("source_id"),
                                 "paragraph_id": counter.get("paragraph_id"), "detail": why2})

    # Identical titles alone are inconclusive about metadata leakage.
    titles = [d.get("title") for d in graph.get("documents", []) if d.get("title")]
    if len(titles) >= 2 and len(set(titles)) < len(titles):
        limitations.append("two sources share an identical title; verify their identities separately")

    # Query evidence must be locatable too: a query that cites another paper's
    # paragraph is worse than a missing answer.
    query_checked = 0
    query_failed = 0
    if queries:
        for query in queries:
            for ev in query.get("evidence") or []:
                if ev.get("missing"):
                    limitations.append("query %s: no evidence found for source %s" %
                                       (query.get("query_id"), ev.get("source_id")))
                    continue
                query_checked += 1
                ok, why = _verify_quote(docs, ev)
                if not ok:
                    query_failed += 1
                    failures.append({"check": "query_evidence", "query_id": query.get("query_id"),
                                     "source_id": ev.get("source_id"),
                                     "paragraph_id": ev.get("paragraph_id"), "detail": why})


    # ---- per-artifact audit: every quoted row must re-slice from its own paper
    def _audit(rows, label, *, require_offsets=False):
        checked_n = failed_n = 0
        for ev in rows:
            if not ev:
                continue
            if ev.get("missing"):
                limitations.append("%s: no evidence found for source %s" % (label, ev.get("source_id")))
                continue
            checked_n += 1
            good, why = _verify_quote(docs, ev, require_offsets=require_offsets)
            if not good:
                failed_n += 1
                failures.append({"check": label, "source_id": ev.get("source_id"),
                                 "paragraph_id": ev.get("paragraph_id"), "detail": why})
        return checked_n, failed_n

    node_checked, node_failed = _audit(
        [{"source_id": s["source_id"], "paragraph_id": s["paragraph_id"],
          "char_start": s.get("char_start"), "char_end": s.get("char_end"),
          "quote": s["quote"]} for n in graph["nodes"] for s in (n.get("sources") or [])],
        "node_evidence")
    edge_checked, edge_failed = _audit(graph["edges"], "edge_evidence", require_offsets=True)
    cmp_checked, cmp_failed = _audit(
        [row for c in (graph.get("comparisons") or []) for row in (c.get("per_paper") or [])],
        "comparison_evidence")
    merge_checked, merge_failed = _audit(
        [ev for m in graph.get("merge_decisions", graph.get("merges") or [])
         for ev in (m.get("evidence") or [])],
        "merge_evidence")

    # tasks: own evidence plus per-item cross-paper coverage
    task_answers = list(tasks or [])
    if not task_answers and corpus:
        from . import contract as _contract
        task_answers = _contract._task_answers(corpus, graph, queries)
    task_checked, task_failed = _audit(
        [ev for task in task_answers for ev in (task.get("evidence") or [])], "task_evidence")

    item_checked = item_failed = 0
    for task in task_answers:
        for item in task.get("items") or []:
            if not item.get("confirmed"):
                continue
            item_checked += 1
            sources = set()
            item_evidence = item.get("evidence") or [
                {**row, "source_id": sid} for sid, row in (item.get("per_paper") or {}).items()
            ]
            for ev in item_evidence:
                if ev.get("missing"):
                    continue
                good, why = _verify_quote(docs, ev)
                if good:
                    sources.add(ev["source_id"])
                else:
                    failures.append({"check": "task_item_quote", "task_id": task.get("task_id"),
                                     "source_id": ev.get("source_id"), "detail": why})
            if len(sources) < 2:
                item_failed += 1
                failures.append({"check": "task_item_cross_paper", "task_id": task.get("task_id"),
                                 "item": item.get("canonical"), "sources": sorted(sources)})

    artifacts = {
        "graph_nodes": {"checked": node_checked, "verified": node_checked - node_failed,
                        "failed": node_failed},
        "graph_edges": {"checked": edge_checked, "verified": edge_checked - edge_failed,
                        "failed": edge_failed},
        "queries": {"checked": query_checked, "verified": query_checked - query_failed,
                    "failed": query_failed},
        "tasks": {"checked": task_checked, "verified": task_checked - task_failed,
                  "failed": task_failed},
        "task_items": {"checked": item_checked, "verified": item_checked - item_failed,
                       "failed": item_failed,
                       "rule": "a confirmed item needs a verifiable quote from each paper"},
        "comparisons": {"checked": cmp_checked, "verified": cmp_checked - cmp_failed,
                        "failed": cmp_failed},
        "merges": {"checked": merge_checked, "verified": merge_checked - merge_failed,
                   "failed": merge_failed},
    }

    edges_by_type = {}
    for edge in graph["edges"]:
        edges_by_type[edge["type"]] = edges_by_type.get(edge["type"], 0) + 1
    nodes_by_type = {}
    for node in graph["nodes"]:
        nodes_by_type[node["type"]] = nodes_by_type.get(node["type"], 0) + 1

    coverage = {
        "node_types_present": {t: nodes_by_type.get(t, 0) for t in REQUIRED_NODE_TYPES},
        "node_types_missing": [t for t in REQUIRED_NODE_TYPES if not nodes_by_type.get(t)],
        "edge_types_present": {t: edges_by_type.get(t, 0) for t in REQUIRED_EDGE_TYPES},
        "edge_types_missing": [t for t in REQUIRED_EDGE_TYPES if not edges_by_type.get(t)],
        "evidence_strength": graph["stats"]["edges_by_strength"],
        "per_source": graph["stats"]["per_source"],
    }

    report = {
        "ok": not failures,
        "quotes": {
            "checked": checked,
            "verified": verified,
            "failed": checked - verified,
            "verified_pct": round(100.0 * verified / checked, 2) if checked else 0.0,
            "method": "paragraph_text[char_start:char_end] == quote",
        },
        "artifacts": artifacts,
        "counts": {
            "nodes": len(graph["nodes"]),
            "edges": len(graph["edges"]),
            "merges": len(graph.get("merges") or []),
            "kept_separate": len(graph.get("kept_separate") or []),
        },
        "query_evidence": {"checked": query_checked, "failed": query_failed},
        "coverage": coverage,
        "failures": failures[:50],
        "n_failures": len(failures),
        "limitations": list(dict.fromkeys(limitations)),
    }
    return report


def _verify_quote(docs, ref, *, require_offsets=False):
    sid = ref.get("source_id")
    pid = ref.get("paragraph_id")
    quote = ref.get("quote") or ""
    start = ref.get("char_start")
    end = ref.get("char_end")
    doc = docs.get(sid)
    if doc is None:
        return False, "unknown source_id"
    para = next((p for p in doc.get("paragraphs", []) if p["paragraph_id"] == pid), None)
    if para is None:
        return False, "unknown paragraph_id"
    if not quote:
        return False, "empty quote"
    if require_offsets or start is not None or end is not None:
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(para["text"]):
            return False, "offsets must identify a non-empty span inside the paragraph"
        if para["text"][start:end] == quote:
            return True, ""
        return False, "offset slice does not equal quote"
    if quote in para["text"]:
        return True, ""
    return False, "quote not found in paragraph"


def hash_artifacts(out_dir, names):
    out = {}
    for name in names:
        path = os.path.join(out_dir, name)
        if not os.path.isfile(path):
            continue
        with open(path, "rb") as fh:
            out[name] = hashlib.sha256(fh.read()).hexdigest()[:16]
    return out
