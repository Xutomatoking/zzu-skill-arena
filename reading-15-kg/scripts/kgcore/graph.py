"""Graph assembly: mentions -> nodes -> edges, with provenance computed by slicing.

The builder is byte-deterministic: no timestamps, no randomness, sorted
iteration everywhere. Two runs over the same input produce identical files,
which is what makes the "rerun and compare" claim in the report honest.
"""

from __future__ import annotations

import re

from . import domains, extract, frames, relations
from .align import align_key, build_nodes
from .extract import ENTITY_TYPES
from .util import find_spans, make_id, norm_space, short_hash, value_near

EXTRA_TYPES = {}  # Paper lives in the shared registry (extract.ENTITY_TYPES)

AUTHORED_BY = {"zh": "撰写", "subject": ("Researcher",), "object": ("Paper",)}


def build(corpus: dict, options: dict) -> dict:
    docs = corpus["documents"]
    warnings = list(corpus.get("warnings") or [])
    options = options or {}

    domain = domains.detect_domain(corpus)
    extra_cues = domains.cues_for(domain["name"])

    mentions = []
    identifiers = extract.collect_identifiers(docs)
    frame_rels = {}
    for doc in docs:
        _ensure_metadata_paragraph(doc)
        doc_mentions = extract.extract_document(doc, identifiers)
        doc_mentions.extend(_paper_mention(doc))
        extra, rels = frames.extract(doc, [], doc_mentions)
        doc_mentions.extend(extra)
        frame_rels[doc["source_id"]] = rels
        mentions.extend(doc_mentions)

    nodes, merges, kept = build_nodes(mentions, docs)
    _add_paper_nodes(nodes, docs)

    index = {}
    for nid, node in nodes.items():
        source = node["source_ids"][0] if node["scope"] == "instance" else None
        canonical = align_key(node["type"], node["canonical"])
        index[(node["type"], canonical, source)] = nid

    edges = []
    for doc in docs:
        doc_mentions = [m for m in mentions if m["source_id"] == doc["source_id"]]
        rels = relations.extract_relations(doc, doc_mentions, extra_cues)
        rels = rels + frame_rels.get(doc["source_id"], [])
        edges.extend(_materialise(rels, index, nodes, doc))
        edges.extend(_authored_edges(doc, nodes, index))
        edges.extend(_instance_edges(doc, doc_mentions, index, nodes))

    edges = _dedupe_edges(edges)

    graph = {
        "schema_version": "kg-1.0",
        "case_id": corpus.get("case_id") or "",
        "documents": [_doc_summary(d) for d in docs],
        "nodes": [nodes[k] for k in sorted(nodes)],
        "edges": sorted(edges, key=lambda e: (e["type"], e["subject_id"], e["object_id"], e["paragraph_id"])),
        "merges": merges,
        "kept_separate": kept,
        "merge_decisions": merges + kept,
        "domain": domain,
        "stats": {},
        "warnings": warnings,
        "policy": {
            "merge_scope": "concept types merge across sources with recorded basis; instance types never merge",
            "edge_assertion": "direct local evidence or explicit metadata and caption labels; inferred edges are marked weak",
            "evidence": "quote sliced from paragraph text; offsets machine-verified",
            "attribution": "cited_claim marks statements attributed to other work",
        },
    }

    conflicts = _conflict_edges(graph, nodes)
    if conflicts:
        graph["edges"] = sorted(edges + conflicts,
                                key=lambda e: (e["type"], e["subject_id"], e["object_id"], e["paragraph_id"]))
    graph["stats"] = _stats(nodes, graph["edges"], docs)
    graph["comparisons"] = _comparisons(graph)
    return graph


def _comparisons(graph):
    """One verdict per metric reported by both papers.

    Across two independent papers the samples and conditions differ, so the
    default is ``incomparable`` with the reason named. Values are never pooled,
    and a differing number alone is never called a contradiction.
    """
    metrics = {n["id"]: n for n in graph["nodes"] if n["type"] == "Metric"}
    per_metric = {}
    for edge in graph["edges"]:
        if (not relations.is_direct(edge) or edge["type"] != "has_metric"
                or edge.get("attribution") != "authors_own"):
            continue
        per_metric.setdefault(edge["object_id"], {}).setdefault(edge["source_id"], []).append(edge)

    out = []
    for metric_id, by_source in sorted(per_metric.items()):
        if len(by_source) < 2:
            continue
        rows = []
        for source_id, edges in sorted(by_source.items()):
            best = max(edges, key=lambda e: e["confidence"])
            rows.append({
                "source_id": source_id,
                "paragraph_id": best["paragraph_id"],
                "char_start": best["char_start"],
                "char_end": best["char_end"],
                "quote": best["quote"],
                "condition": best["condition"],
                "value_text": value_near(best["quote"], metrics[metric_id]["canonical"]),
            })
        conditions = {r["condition"] for r in rows if r["condition"]}
        if len(conditions) > 1:
            verdict, reason = "incomparable", "different stated test conditions across papers"
        else:
            verdict, reason = "incomparable", "sample and complete protocol equivalence is unestablished"
        out.append({
            "metric": metrics[metric_id]["canonical"],
            "per_paper": rows,
            "verdict": verdict,
            "reason": reason,
        })
    return out


def _ensure_metadata_paragraph(doc):
    if any(p["paragraph_id"] == "__metadata__" for p in doc["paragraphs"]):
        return
    title = norm_space(doc.get("title") or "")
    authors = doc.get("authors") or []
    text = norm_space(" ".join(x for x in [title] if x))
    if authors:
        text = norm_space(text + " " + "; ".join(authors))
    if not text:
        return
    doc["paragraphs"].insert(0, {
        "paragraph_id": "__metadata__",
        "section": "document metadata",
        "order": 0,
        "text": text,
        "kind": "metadata",
        "pid_source": "derived",
    })
    doc["n_paragraphs"] = len(doc["paragraphs"])


def _paper_mention(doc):
    para = next((p for p in doc["paragraphs"] if p["paragraph_id"] == "__metadata__"), None)
    if not para:
        return []
    title = norm_space(doc.get("title") or "")
    if not title:
        title = doc["source_id"]
    span = find_spans(para["text"], title)
    start, end = span[0] if span else (0, min(len(para["text"]), len(title)))
    return [{
        "type": "Paper",
        "surface": para["text"][start:end],
        "canonical": doc["source_id"],
        "source_id": doc["source_id"],
        "paragraph_id": "__metadata__",
        "section": "document metadata",
        "start": start,
        "end": end,
        "sentence": 0,
    }]


def _add_paper_nodes(nodes, docs):
    for doc in docs:
        nid = make_id("PAPER", doc["source_id"])
        para = next((p for p in doc["paragraphs"] if p["paragraph_id"] == "__metadata__"), None)
        title = norm_space(doc.get("title") or "") or doc["source_id"]
        sources = []
        if para:
            span = find_spans(para["text"], title)
            start, end = span[0] if span else (0, min(len(para["text"]), len(title)))
            sources.append({
                "source_id": doc["source_id"],
                "paragraph_id": "__metadata__",
                "section": "document metadata",
                "char_start": start,
                "char_end": end,
                "quote": para["text"][start:end],
            })
        nodes[nid] = {
            "id": nid,
            "type": "Paper",
            "canonical": doc["source_id"],
            "scope": "concept",
            "surface_forms": [title],
            "source_ids": [doc["source_id"]],
            "n_mentions": 1,
            "title": title,
            "doi": doc.get("doi"),
            "authors": doc.get("authors") or [],
            "year": doc.get("year"),
            "license": doc.get("license") or "",
            "sources": sources,
        }


def _materialise(rels, index, nodes, doc):
    out = []
    for rel in rels:
        subj = _lookup(rel["subject"], index, nodes)
        obj = _lookup(rel["object"], index, nodes)
        if not subj or not obj or subj == obj:
            continue
        para = next(p for p in doc["paragraphs"] if p["paragraph_id"] == rel["paragraph_id"])
        start, end = rel["start"], rel["end"]
        weak = rel["evidence_strength"] != "direct"
        edge = {
            "id": "E:%s:%s" % (rel["type"], short_hash("%s|%s|%s|%s|%s" % (
                rel["type"], subj, obj, rel["source_id"], rel["paragraph_id"]))),
            "type": rel["type"],
            "subject_id": subj,
            "object_id": obj,
            "subject_label": nodes[subj]["canonical"] if subj in nodes else "",
            "object_label": nodes[obj]["canonical"] if obj in nodes else "",
            "source_id": rel["source_id"],
            "paragraph_id": rel["paragraph_id"],
            "section": rel.get("section", ""),
            "aspect": rel.get("aspect", "general"),
            "char_start": start,
            "char_end": end,
            "quote": para["text"][start:end],
            "evidence_strength": rel["evidence_strength"],
            "weak": weak,
            "attribution": rel["attribution"],
            "attribution_basis": rel.get("attribution_basis") or "unresolved",
            "attribution_source": rel.get("attribution_source"),
            "condition": rel.get("condition"),
            "polarity": rel.get("polarity", "positive"),
            "cue": rel.get("cue", "").strip(),
            "confidence": rel["confidence"],
        }
        out.append(edge)
    return out


def _safe_cut(text, pos):
    """True when cutting before ``pos`` does not split a word, number or formula."""
    if pos <= 0 or pos >= len(text):
        return True
    prev, cur = text[pos - 1], text[pos]
    if cur in " \t\n":
        return True
    if prev.isdigit():
        return False  # "3" + ".4" or "2" + "0" would split a number
    if cur in ".,;:)]":
        return True
    return False


def _slim(edge, text=None):
    """Keep the quote an exact substring, and never cut inside a token.

    A hard ``[:300]`` cut used to land inside numbers ("3.4 V" -> "3.") and
    formulas; the boundary now moves to the next safe position (or back to a
    space) so the quote stays verbatim *and* ends on a semantic boundary.
    """
    span = edge["char_end"] - edge["char_start"]
    if span <= 300:
        return edge
    if text is None:
        edge["char_end"] = edge["char_start"] + 300
        edge["quote"] = edge["quote"][:300]
        return edge
    start = edge["char_start"]
    limit = min(len(text), start + 300)
    pos = limit
    while pos < min(len(text), limit + 120) and not _safe_cut(text, pos):
        pos += 1
    if not _safe_cut(text, pos):
        pos = limit
        while pos > start + 120 and not _safe_cut(text, pos):
            pos -= 1
    edge["char_end"] = pos
    edge["quote"] = text[start:pos]
    return edge


def _conflict_edges(graph, nodes):
    """Materialise cross-paper contradictions with evidence from both papers."""
    conflicts = relations.find_cross_paper_conflicts(graph, nodes)
    out = []
    for item in conflicts:
        a, b = item["subject"], item["object"]
        if a["id"] not in nodes or b["id"] not in nodes:
            continue
        first = (a.get("sources") or [None])[0]
        second = (b.get("sources") or [None])[0]
        if not first or not second:
            continue
        edge = {
            "id": "E:contradicts:%s" % short_hash("%s|%s" % (a["id"], b["id"])),
            "type": "contradicts",
            "subject_id": a["id"],
            "object_id": b["id"],
            "subject_label": nodes[a["id"]]["canonical"][:120],
            "object_label": nodes[b["id"]]["canonical"][:120],
            "source_id": first["source_id"],
            "paragraph_id": first["paragraph_id"],
            "section": first.get("section", ""),
            "char_start": first["char_start"],
            "char_end": first["char_end"],
            "quote": first["quote"],
            "evidence_strength": item["evidence_strength"],
            "weak": True,
            "attribution": "unknown",
            "attribution_basis": "unresolved",
            "condition": None,
            "polarity": "negative",
            "cue": item.get("contrast_cue", ""),
            "confidence": item["confidence"],
            "derivation": item["derivation"],
            "metric": item.get("metric"),
            "counter_evidence": {
                "source_id": second["source_id"],
                "paragraph_id": second["paragraph_id"],
                "char_start": second["char_start"],
                "char_end": second["char_end"],
                "quote": second["quote"],
            },
        }
        out.append(edge)
    return out


def _authored_edges(doc, nodes, index):
    out = []
    paper_id = make_id("PAPER", doc["source_id"])
    para = next((p for p in doc["paragraphs"] if p["paragraph_id"] == "__metadata__"), None)
    if not para or paper_id not in nodes:
        return out
    for author in doc.get("authors") or []:
        spans = find_spans(para["text"], author)
        if not spans:
            continue
        rid = index.get(("Researcher", author.lower(), None))
        if not rid:
            continue
        start, end = spans[0]
        out.append(_slim({
            "id": "E:authored_by:%s" % short_hash("%s|%s" % (rid, paper_id)),
            "type": "authored_by",
            "subject_id": rid,
            "object_id": paper_id,
            "subject_label": nodes[rid]["canonical"],
            "object_label": doc["source_id"],
            "source_id": doc["source_id"],
            "paragraph_id": "__metadata__",
            "section": "document metadata",
            "char_start": start,
            "char_end": end,
            "quote": para["text"][start:end],
            "evidence_strength": "direct",
            "weak": False,
            "attribution": "metadata",
            "attribution_basis": "metadata",
            "attribution_source": None,
            "condition": None,
            "polarity": "positive",
            "cue": "",
            "confidence": 0.99,
        }, para["text"]))
    return out


def _instance_edges(doc, mentions, index, nodes):
    """Sample -> Material when the sample's head noun names a material class.

    The class may not be mentioned in the same sentence ("[BMIM][PF6]-modified
    LiFePO4" is one sample phrase), so the head token is matched against every
    material surface in the graph, on token boundaries and longest-first.
    """
    out = []
    materials = [(nid, node) for nid, node in nodes.items()
                 if node["type"] == "Material" and doc["source_id"] in node["source_ids"]]
    forms = []
    for nid, node in materials:
        for surface in (node.get("surface_forms") or []) + [node["canonical"]]:
            low = surface.lower().strip()
            if len(low) >= 2:
                forms.append((len(low), low, nid))
    forms.sort(reverse=True)

    for para in doc.get("paragraphs", []):
        if para.get("paragraph_id") == "__metadata__":
            continue  # metadata yields authored_by only
        local = sorted([m for m in mentions if m["paragraph_id"] == para["paragraph_id"]],
                       key=lambda m: m["start"])
        for sample in [m for m in local if m["type"] == "Sample"]:
            surface = sample["surface"].lower().split(" obtained at ph ", 1)[0]
            surface = surface.rstrip(".,;:)")
            if not surface or "@" in surface or "|" in surface or "｜" in surface:
                continue
            target = None
            weak = False
            for _length, low, nid in forms:
                if surface == low or surface.endswith(" " + low):
                    target = nid
                    break
                if re.fullmatch(re.escape(low) + r"[-–](?:[0-9]+[a-z]?|[a-z](?:[0-9]+)?|ph(?:\s+[+−-]?\d+(?:\.\d+)?)?)", surface):
                    target, weak = nid, True
                    break
            # generic_class_guard: an electrode ("LFP-10 cathode") is a
            # device part, not an instance of the generic class "cathode
            # material"; composition would need a different relation.
            target_label = nodes[target]["canonical"].lower() if target else ""
            surface_low = sample["surface"].lower()
            if target_label in ("cathode material", "anode material", "electrode material"):
                if any(k in surface_low for k in ("cathode", "anode", "electrode")):
                    continue
            sid = index.get(("Sample", sample["canonical"], sample["source_id"]))
            if not sid or not target:
                continue
            # attribution belongs to the sentence that states the instance,
            # not to the graph as a whole (A8 is a quoted result from Zhao et al.)
            from .extract import attribute_sentence, citation_counts, is_review_document, OWN_CUES
            from .util import split_sentences
            sent_text, sent_attr, sent_basis = "", "unknown", "unresolved"
            review = is_review_document(doc)
            own_seen = False
            cited_seen = False
            spans = list(split_sentences(para["text"]))
            counts = citation_counts(para, spans)
            for idx, (a, b) in enumerate(spans):
                if a <= sample["start"] < b:
                    sent_text = para["text"][a:b]
                    sent_attr, sent_basis, _ = attribute_sentence(
                        sent_text, None, para.get("section", ""), own_seen, review,
                        counts[idx] if idx < len(counts) else 0, cited_seen,
                        para.get("kind") in ("figure", "table"))
                    break
                # 目标句之前若已出现"In this work"这类本文语境，目标句继承它
                if OWN_CUES.search(para["text"][a:b]):
                    own_seen = True
                if counts[idx]:
                    cited_seen = True
            out.append({
                "id": "E:instance_of:%s" % short_hash("%s|%s|%s" % (sid, target, para["paragraph_id"])),
                "type": "instance_of",
                "subject_id": sid,
                "object_id": target,
                "subject_label": nodes[sid]["canonical"],
                "object_label": nodes[target]["canonical"],
                "source_id": doc["source_id"],
                "paragraph_id": para["paragraph_id"],
                "section": para.get("section", ""),
                "char_start": sample["start"],
                "char_end": sample["end"],
                "quote": para["text"][sample["start"]:sample["end"]],
                "evidence_strength": "supported" if weak else "direct",
                "weak": weak,
                "attribution": sent_attr,
                "attribution_basis": sent_basis,
                "attribution_source": None,
                "condition": None,
                "polarity": "positive",
                "cue": "sample code with material prefix" if weak else "material head noun",
                "confidence": 0.7,
            })
    return out


def _lookup(men, index, nodes):
    scope = ENTITY_TYPES[men["type"]]["scope"]
    key = (men["type"], align_key(men["type"], men["canonical"]),
           men["source_id"] if scope == "instance" else None)
    return index.get(key)


def _dedupe_edges(edges):
    seen = {}
    for edge in edges:
        # instance links are a property of the pair, not of one paragraph:
        # keep a single edge even when the sample recurs across sections
        paragraph_key = "" if edge["type"] == "instance_of" else edge["paragraph_id"]
        key = (edge["type"], edge["subject_id"], edge["object_id"], edge["source_id"], paragraph_key)
        prev = seen.get(key)
        if prev is None or (relations.is_direct(edge), edge["confidence"]) > (
                relations.is_direct(prev), prev["confidence"]):
            seen[key] = edge
    # 比较边归一：键 = 归一化主体对 + 比较指标/方面 + 方向。
    # 只有同一指标已有 outperforms 时才删冗余 compares_with；不同指标必须保留。
    strong = {(tuple(sorted([e["subject_id"], e["object_id"]])),
               e.get("aspect", "general"), e["source_id"], e["paragraph_id"],
               e["subject_id"])
              for e in seen.values() if e["type"] == "outperforms" and relations.is_direct(e)}
    out, cmp_seen = [], set()
    for e in seen.values():
        if e["type"] == "compares_with":
            pair = tuple(sorted([e["subject_id"], e["object_id"]]))
            key = (pair, e.get("aspect", "general"), e["source_id"], e["paragraph_id"])
            if any((*key, side) in strong for side in pair):
                continue
            if key in cmp_seen:
                continue
            cmp_seen.add(key)
        out.append(e)
    return out


def _doc_summary(doc):
    return {
        "source_id": doc["source_id"],
        "title": doc.get("title") or "",
        "doi": doc.get("doi"),
        "authors": doc.get("authors") or [],
        "year": doc.get("year"),
        "license": doc.get("license") or "",
        "file": doc.get("file"),
        "format": doc.get("format"),
        "role": doc.get("role"),
        "n_paragraphs": doc.get("n_paragraphs"),
        "has_explicit_pids": doc.get("has_explicit_pids"),
    }


def _stats(nodes, edges, docs):
    by_type = {}
    for node in nodes.values():
        by_type[node["type"]] = by_type.get(node["type"], 0) + 1
    edge_by_type = {}
    for edge in edges:
        edge_by_type[edge["type"]] = edge_by_type.get(edge["type"], 0) + 1
    strength = {}
    for edge in edges:
        strength[edge["evidence_strength"]] = strength.get(edge["evidence_strength"], 0) + 1
    per_source = {}
    for doc in docs:
        sid = doc["source_id"]
        per_source[sid] = {
            "nodes": sum(1 for n in nodes.values() if sid in n["source_ids"]),
            "edges": sum(1 for e in edges if e["source_id"] == sid),
        }
    return {
        "n_documents": len(docs),
        "n_nodes": len(nodes),
        "n_edges": len(edges),
        "n_direct_edges": sum(relations.is_direct(e) for e in edges),
        "n_weak_edges": sum(bool(e.get("weak")) for e in edges),
        "nodes_by_type": dict(sorted(by_type.items())),
        "edges_by_type": dict(sorted(edge_by_type.items())),
        "edges_by_strength": dict(sorted(strength.items())),
        "per_source": per_source,
    }

