"""Entity alignment: concept-level merge, instance-level isolation.

Two rules make "对得齐" checkable:

1. Only *concept* types (Method, Metric, Material, Task) may be merged across
   papers, and only with a recorded basis (acronym definition, formula identity,
   or an exact gazetteer canonical).
2. *Instance* types (Sample, Claim, Dataset, Condition) are always paper-scoped. Two papers
   both saying "sample S1" or both reporting 150 mAh g-1 do NOT describe the same
   object, so they never collapse into one node.
"""

from __future__ import annotations

from .extract import ENTITY_TYPES
from .util import make_id, short_hash


def align_key(etype, canonical):
    # Registry and formula extraction sometimes differ only in case.
    return canonical.strip().casefold() if etype == "Material" else canonical


def build_nodes(mentions, documents):
    """Group mentions into nodes and record every merge decision."""
    by_key = {}
    for men in mentions:
        etype = men["type"]
        scope = ENTITY_TYPES[etype]["scope"]
        canonical = align_key(etype, men["canonical"])
        if scope == "instance":
            key = (men["type"], canonical, men["source_id"])
        else:
            key = (etype, canonical)
        by_key.setdefault(key, []).append(men)

    nodes = {}
    used_ids = {}
    for (etype, _key, *rest), group in sorted(by_key.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        # Display form: the spelling the corpus actually used most often; ties
        # break by sort so the choice never depends on set/dict order.
        freq = {}
        for men in group:
            freq[men["canonical"]] = freq.get(men["canonical"], 0) + 1
        canonical = max(sorted(freq), key=freq.get)
        prefix = ENTITY_TYPES[etype]["prefix"]
        nid = make_id(prefix, canonical)
        if nid in used_ids and used_ids[nid] != (etype, canonical, tuple(rest)):
            nid = "%s-%s" % (nid, short_hash(canonical + str(rest)))
        used_ids[nid] = (etype, canonical, tuple(rest))

        sources = []
        seen_src = set()
        per_source = {}
        for men in group:
            doc = next(d for d in documents if d["source_id"] == men["source_id"])
            para = next(p for p in doc["paragraphs"] if p["paragraph_id"] == men["paragraph_id"])
            key = (men["source_id"], men["paragraph_id"], men["start"])
            if key in seen_src:
                continue
            seen_src.add(key)
            bucket = per_source.setdefault(men["source_id"], [])
            if len(bucket) >= 4:
                continue
            bucket.append({
                "source_id": men["source_id"],
                "paragraph_id": men["paragraph_id"],
                "section": men.get("section", ""),
                "char_start": men["start"],
                "char_end": men["end"],
                "quote": para["text"][men["start"]:men["end"]],
            })
        for sid in sorted(per_source):
            sources.extend(per_source[sid])

        surfaces = []
        for men in group:
            if men["surface"] not in surfaces:
                surfaces.append(men["surface"])

        nodes[nid] = {
            "id": nid,
            "type": etype,
            "canonical": canonical,
            "scope": ENTITY_TYPES[etype]["scope"],
            "surface_forms": surfaces,
            "source_ids": sorted({m["source_id"] for m in group}),
            "n_mentions": len(group),
            "sources": sources,
        }
        if etype == "Claim":
            voices = [m.get("voice") for m in group if m.get("voice")]
            if voices:
                # sorted() before max() so a tie breaks alphabetically instead of
                # by set iteration order (which changes with PYTHONHASHSEED)
                nodes[nid]["voice"] = max(sorted(set(voices)), key=voices.count)

    merges, kept_separate = merge_ledger(nodes, mentions, documents)
    return nodes, merges, kept_separate


def merge_ledger(nodes, mentions, documents):
    """Explain every cross-paper identity decision, in both directions."""
    merges = []
    kept = []

    # Merged: one concept node fed by more than one source.
    for nid, node in sorted(nodes.items()):
        if node["scope"] != "concept":
            continue
        if len(node["source_ids"]) < 2:
            continue
        basis, detail = _merge_basis(node)
        merges.append({
            "action": "merged",
            "node_id": nid,
            "type": node["type"],
            "canonical": node["canonical"],
            "surface_forms": node["surface_forms"],
            "source_ids": node["source_ids"],
            "basis": basis,
            "basis_detail": detail,
            "evidence": [next(ev for ev in node["sources"] if ev["source_id"] == sid)
                         for sid in node["source_ids"]],
        })

    # Not merged: identical surface form, instance scope, different papers.
    surface_index = {}
    for node in nodes.values():
        if node["scope"] == "instance":
            key = (node["type"], node["canonical"].casefold())
            surface_index.setdefault(key, []).append(node)
    for (etype, _), group in sorted(surface_index.items()):
        sources = sorted({n["source_ids"][0] for n in group})
        if len(sources) < 2:
            continue
        kept.append({
            "action": "kept_separate",
            "type": etype,
            "surface": group[0]["canonical"],
            "source_ids": sources,
            "node_ids": [n["id"] for n in group],
            "evidence": [n["sources"][0] for n in group],
            "reason": "instance scope: same wording, different physical object/dataset/condition",
            "rule": "INSTANCE_ISOLATION",
            "impact": "measurements attach to per-paper instances; no cross-paper value fusion",
        })

    # Not merged: same acronym, different expansion (name collision).
    acronym_map = {}
    for nid, node in nodes.items():
        if node["type"] not in ("Method", "Material"):
            continue
        for surface in node["surface_forms"]:
            if surface.isupper() and 2 <= len(surface) <= 8:
                acronym_map.setdefault(surface, []).append(node)
    for surface, group in sorted(acronym_map.items()):
        if len(group) < 2:
            continue
        kept.append({
            "action": "kept_separate",
            "type": "acronym_collision",
            "surface": surface,
            "node_ids": [n["id"] for n in group],
            "canonicals": [n["canonical"] for n in group],
            "reason": "same abbreviation expands to different concepts; merging would be an error",
            "rule": "ACRONYM_COLLISION",
        })

    # Shared class, per-paper instances: the class merges, the instances never do.
    for node in sorted(nodes.values(), key=lambda n: n["id"]):
        if node["type"] != "Material" or len(node["source_ids"]) < 2:
            continue
        forms = [f.lower() for f in node["surface_forms"] if len(f) >= 2]
        per_source = {}
        for men in mentions:
            if men["type"] != "Sample":
                continue
            surface = men["surface"].lower()
            if any(form in surface for form in forms):
                per_source.setdefault(men["source_id"], []).append(men["surface"])
        if len(per_source) < 2:
            continue
        kept.append({
            "action": "kept_separate",
            "type": "class_vs_instance",
            "surface": node["canonical"],
            "node_id": node["id"],
            "per_paper_instances": {k: sorted(set(v)) for k, v in per_source.items()},
            "reason": ("the material class is shared, but each paper's sample codes describe different "
                       "physical specimens; measurements and conditions stay per paper"),
            "rule": "CLASS_VS_INSTANCE",
            "impact": "no cross-paper pooling of values that belong to different specimens",
        })

    return merges, kept


def _merge_basis(node):
    forms = node["surface_forms"]
    if node["type"] in ("Method", "Metric", "Task"):
        return "controlled_vocabulary", "surface forms resolve to canonical concept '%s'" % node["canonical"]
    has_short = any(f.isupper() and 2 <= len(f) <= 8 for f in forms)
    has_long = any(len(f) > 8 for f in forms)
    if has_short and has_long:
        return "acronym_expansion", "short and long form co-occur: %s" % ", ".join(forms[:4])
    if node["type"] == "Material" and any(any(ch.isdigit() for ch in f) for f in forms):
        return "formula_identity", "same chemical formula after normalisation: %s" % ", ".join(forms[:4])
    return "exact_match", "identical canonical string across sources"
