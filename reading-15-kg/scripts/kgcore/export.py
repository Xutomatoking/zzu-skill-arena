"""Export the graph in formats a human or another tool can actually open."""

from __future__ import annotations

import csv
import io
import os
import xml.etree.ElementTree as ET

from .util import md_escape, truncate, write_json, write_jsonl
from .relations import is_direct


def export_all(graph, out_dir, queries=None, report=None):
    os.makedirs(out_dir, exist_ok=True)
    write_json(os.path.join(out_dir, "graph.json"), graph)
    write_jsonl(os.path.join(out_dir, "nodes.jsonl"), graph["nodes"])
    write_jsonl(os.path.join(out_dir, "edges.jsonl"), graph["edges"])
    _write_csv(os.path.join(out_dir, "edges.csv"), graph["edges"])
    _write_graphml(os.path.join(out_dir, "graph.graphml"), graph)
    _write_markdown(os.path.join(out_dir, "graph.md"), graph, queries, report)
    if queries is not None:
        write_json(os.path.join(out_dir, "queries.json"), queries)
    if report is not None:
        write_json(os.path.join(out_dir, "provenance_report.json"), report)
    return sorted(os.listdir(out_dir))


def _write_csv(path, edges):
    cols = ["id", "type", "subject_id", "subject_label", "object_id", "object_label",
            "source_id", "paragraph_id", "char_start", "char_end", "evidence_strength", "weak",
            "attribution", "attribution_basis", "condition",
            "polarity", "confidence", "quote"]
    with open(path, "w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, extrasaction="ignore")
        writer.writeheader()
        for edge in edges:
            writer.writerow({k: edge.get(k, "") for k in cols})


def _write_graphml(path, graph):
    ns = "http://graphml.graphdrawing.org/xmlns"
    ET.register_namespace("", ns)
    root = ET.Element("{%s}graphml" % ns)
    for key_id, attr, typ in (("d_type", "type", "string"), ("d_canon", "canonical", "string"),
                              ("d_scope", "scope", "string"), ("d_src", "source_ids", "string")):
        ET.SubElement(root, "{%s}key" % ns, {"id": key_id, "for": "node", "attr.name": attr, "attr.type": typ})
    edge_fields = (("e_type", "type"), ("e_src", "source_id"), ("e_pid", "paragraph_id"),
                   ("e_strength", "evidence_strength"), ("e_weak", "weak"), ("e_basis", "attribution_basis"),
                   ("e_start", "char_start"), ("e_end", "char_end"), ("e_quote", "quote"))
    for key_id, attr in edge_fields:
        ET.SubElement(root, "{%s}key" % ns, {"id": key_id, "for": "edge", "attr.name": attr, "attr.type": "string"})
    g = ET.SubElement(root, "{%s}graph" % ns, {"id": "kg", "edgedefault": "directed"})
    for node in graph["nodes"]:
        el = ET.SubElement(g, "{%s}node" % ns, {"id": node["id"]})
        for key_id, value in (("d_type", node["type"]), ("d_canon", node["canonical"]),
                              ("d_scope", node["scope"]), ("d_src", ",".join(node["source_ids"]))):
            ET.SubElement(el, "{%s}data" % ns, {"key": key_id}).text = str(value)
    for edge in graph["edges"]:
        el = ET.SubElement(g, "{%s}edge" % ns, {"id": edge["id"], "source": edge["subject_id"], "target": edge["object_id"]})
        for key_id, attr in edge_fields:
            value = edge.get(attr, "")
            ET.SubElement(el, "{%s}data" % ns, {"key": key_id}).text = (
                str(value).lower() if isinstance(value, bool) else str(value))
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def _write_markdown(path, graph, queries=None, report=None):
    stats = graph["stats"]
    documents = graph["documents"]
    lines = [
        "# Literature knowledge graph",
        "",
        "**%s** · %d sources · %d nodes · %d edges" % (
            md_escape(truncate(graph.get("case_id") or "n/a", 80)),
            len(documents), stats["n_nodes"], stats["n_edges"]),
        "",
        "**direct: %d** · **weak: %d**" % (
            sum(is_direct(e) for e in graph["edges"]),
            sum(e.get("weak") or e.get("evidence_strength") == "supported" for e in graph["edges"])),
        "",
        "Direct edges have explicit evidence in one sentence, a caption label or a metadata field. "
        'Inferred edges carry `weak: true`. Default queries use direct edges only.',
        "",
        "%d merges · %d identity decisions kept separate" % (
            len(graph["merges"]), len(graph["kept_separate"])),
        "",
    ]
    checks = []
    if queries is not None:
        checks.append("%d/%d queries executed" % (
            sum(bool(q.get("executed")) for q in queries), len(queries)))
    if report is not None:
        quotes = report["quotes"]
        checks.append("%d/%d graph quotes verified" % (quotes["verified"], quotes["checked"]))
    if checks:
        lines.extend([" · ".join(checks), ""])

    if documents:
        lines.extend(["## Sources", ""])
        for doc in documents[:3]:
            title = md_escape(truncate(doc.get("title") or doc["source_id"], 70))
            doi = " · %s" % md_escape(doc["doi"]) if doc.get("doi") else ""
            lines.append("- %s · %s%s" % (md_escape(doc["source_id"]), title, doi))
        if len(documents) > 3:
            lines.append("- %d more sources in the full graph." % (len(documents) - 3))
        lines.append("")

    examples = _example_edges(graph["edges"])
    lines.extend(["## Example relations", ""])
    if examples:
        lines.extend(["| Subject | Relation | Object | Evidence |", "|---|---|---|---|"])
        for edge in examples:
            lines.append("| %s | %s | %s | %s · %s/%s |" % tuple(map(md_escape, (
                truncate(edge["subject_label"], 40), edge["type"], truncate(edge["object_label"], 40),
                "weak" if edge.get("weak") else edge["evidence_strength"],
                edge["source_id"], edge["paragraph_id"]))))
    else:
        lines.append("_No relations were extracted._")

    links = ["[Full graph and merge decisions](graph.json)", "[All relations and quotes](edges.csv)"]
    if queries is not None:
        links.append("[Query results](queries.json)")
    if report is not None:
        links.append("[Provenance report](provenance_report.json)")
    lines.extend(["", " · ".join(links), ""])
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def _example_edges(edges):
    ranked = sorted(edges, key=lambda edge: (
        not is_direct(edge), edge["paragraph_id"] == "__metadata__"))
    examples = []
    seen = set()
    for edge in ranked:
        source_and_type = (edge["source_id"], edge["type"])
        if source_and_type in seen:
            continue
        seen.add(source_and_type)
        examples.append(edge)
        if len(examples) == 4:
            break
    return examples
