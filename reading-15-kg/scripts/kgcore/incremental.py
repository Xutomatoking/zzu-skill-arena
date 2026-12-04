"""Incremental-update bookkeeping.

Node ids are content-addressed (``PREFIX:slug``), so adding a paper cannot
renumber an existing node. ``diff`` proves it on real files instead of claiming
it in prose: it reports the ids that survived, the nodes that arrived, and any id
whose canonical name changed (which would be a renumbering bug).
"""

from __future__ import annotations


def diff(before: dict, after: dict) -> dict:
    b_nodes = {n["id"]: n for n in before.get("nodes", [])}
    a_nodes = {n["id"]: n for n in after.get("nodes", [])}
    b_edges = {e["id"]: e for e in before.get("edges", [])}
    a_edges = {e["id"]: e for e in after.get("edges", [])}

    stable = sorted(set(b_nodes) & set(a_nodes))
    added_nodes = sorted(set(a_nodes) - set(b_nodes))
    removed_nodes = sorted(set(b_nodes) - set(a_nodes))

    renumbered = []
    for nid in stable:
        if b_nodes[nid].get("canonical") != a_nodes[nid].get("canonical"):
            renumbered.append({
                "node_id": nid,
                "before": b_nodes[nid].get("canonical"),
                "after": a_nodes[nid].get("canonical"),
            })

    new_sources = sorted({n["source_ids"][0] for nid, n in a_nodes.items()
                          if nid in added_nodes and n.get("source_ids")}) if added_nodes else []
    merges_before = {(m.get("node_id") or m.get("surface")) for m in before.get("merges", [])}
    merges_after = {(m.get("node_id") or m.get("surface")) for m in after.get("merges", [])}

    return {
        "summary": {
            "nodes_before": len(b_nodes),
            "nodes_after": len(a_nodes),
            "nodes_stable": len(stable),
            "nodes_added": len(added_nodes),
            "nodes_removed": len(removed_nodes),
            "edges_before": len(b_edges),
            "edges_after": len(a_edges),
            "edges_added": len(set(a_edges) - set(b_edges)),
            "renumbered": len(renumbered),
        },
        "policy": {
            "id_scheme": "content-addressed PREFIX:slug",
            "renumbering": "forbidden; a changed canonical under an existing id is reported as a bug",
            "new_paper_handling": "new nodes appended; existing ids untouched; merges recomputed only for the new source",
        },
        "stable_node_ids": stable[:40],
        "added_node_ids": added_nodes[:40],
        "added_sources": new_sources,
        "renumbered": renumbered,
        "merges": {
            "before": len(merges_before),
            "after": len(merges_after),
            "new_merges": sorted(merges_after - merges_before)[:20],
        },
        "ok": not renumbered and not removed_nodes,
    }
