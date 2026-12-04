"""混合复核的机器验收层：应用 Agent 的修改建议，但只接受能被原文证明的那些。

设计原则（见 docs/EVIDENCE.md）：
  - Agent 只能改图中已存在的边，不能新增节点或凭空造边；
  - 每条修改必须带 source_id / paragraph_id / quote，且引文要能在该段逐字重切；
  - 修改类型限定在白名单内；
  - 被拒绝的修改不改变图，只在报告里留痕。
"""

ALLOWED_ACTIONS = {"drop", "retype", "swap", "keep", "add", "attribute"}
ATTRIBUTIONS = {"authors_own", "cited_other", "unknown", "metadata"}
SWAPPABLE = {"uses", "compares_with", "outperforms", "supports", "contradicts",
             "associated_with", "regulates", "interacts_with"}


def _paragraphs(corpus):
    """Paragraph text by (source_id, paragraph_id), including the synthetic
    __metadata__ paragraph that graph building creates for authors/DOI rows."""
    from . import graph as graphmod

    out = {}
    for doc in corpus.get("documents", []):
        graphmod._ensure_metadata_paragraph(doc)
        for para in doc.get("paragraphs", []):
            out[(doc["source_id"], para["paragraph_id"])] = para["text"]
    return out


def _find_occurrences(text, surface):
    import re as _re
    return [m.start() for m in _re.finditer(_re.escape(surface), text, _re.IGNORECASE)]


def _sentence_at(text, pos):
    from .util import split_sentences
    for a, b in split_sentences(text):
        if a <= pos < b:
            return a, b
    return 0, len(text)


def _apply_add(item, cues, edges, paragraphs, nodes_by_id, nodes_by_form):
    """Add one edge between existing nodes, with a program-sliced quote.

    The reviewer supplies only: relation type, the two nodes, and the paragraph.
    Offsets are optional; without them the occurrence must be unique.
    """
    from .relations import REL_TYPES, proposed_pair_strength

    def reject(code, detail=""):
        return {"status": "rejected", "code": code, "detail": detail}

    rel = item.get("edge_type") or item.get("type")
    if rel not in REL_TYPES:
        return reject("type_incompatible", "unknown relation type: %s" % rel)

    source_id = item.get("source_id")
    paragraph_id = item.get("paragraph_id")
    text = paragraphs.get((source_id, paragraph_id))
    if text is None:
        return reject("source_not_found", "%s/%s" % (source_id, paragraph_id))

    def resolve(key_id, key_form):
        node_id = item.get(key_id)
        if node_id:
            return nodes_by_id.get(node_id)
        form = (item.get(key_form) or "").strip().lower()
        hits = nodes_by_form.get(form) or []
        return hits[0] if len(hits) == 1 else None

    subject = resolve("subject_id", "subject")
    obj = resolve("object_id", "object")
    if subject is None:
        return reject("subject_not_found")
    if obj is None:
        return reject("object_not_found")
    if subject["id"] == obj["id"]:
        return reject("self_loop")

    allowed = REL_TYPES[rel]
    if subject["type"] not in allowed["subject"]:
        return reject("type_incompatible", "subject %s" % subject["type"])
    if obj["type"] not in allowed["object"]:
        return reject("type_incompatible", "object %s" % obj["type"])

    # An optional hint narrows the search to one verifiable sentence. The hint
    # itself must appear verbatim in the paragraph, so it disambiguates without
    # letting the reviewer hand-write the evidence.
    window_start, window_end = 0, len(text)
    hint = item.get("hint")
    if hint:
        at = text.find(hint)
        if at < 0:
            return reject("source_not_found", "hint is not an exact substring")
        window_start, window_end = at, at + len(hint)

    spans = {}
    for role, node, start_key in (("subject", subject, "subject_start"),
                                  ("object", obj, "object_start")):
        # The machine picks the surface: the caller may know the node by its
        # canonical name while the sentence uses an abbreviation (EDS for
        # "energy-dispersive X-ray spectroscopy"). Only forms that occur exactly
        # once inside the window qualify; anything else is ambiguous.
        explicit_surface = item.get("%s_surface" % role)
        forms = [explicit_surface] if explicit_surface else (
            [node["canonical"]] + list(node.get("surface_forms") or []))
        chosen, occurrences = None, []
        for form in forms:
            if not form:
                continue
            hits = [p for p in _find_occurrences(text, form)
                    if window_start <= p and p + len(form) <= window_end]
            if len(hits) == 1:
                chosen, occurrences = form, hits
                break
            if hits and chosen is None:
                chosen, occurrences = form, hits
        if not occurrences:
            return reject("%s_not_found" % role,
                          "none of %s appears in the paragraph" % forms[:3])
        surface = chosen
        explicit = item.get(start_key)
        if explicit is not None:
            idx = int(explicit)
            if not text.startswith(surface, idx) and not text.lower().startswith(surface.lower(), idx):
                return reject("%s_not_found" % role, "offset does not match surface")
            pos = idx
        elif len(occurrences) > 1:
            return reject("ambiguous_span", "%r occurs %d times" % (surface, len(occurrences)))
        else:
            pos = occurrences[0]
        spans[role] = (pos, pos + len(surface))

    s_a, s_b = _sentence_at(text, spans["subject"][0])
    o_a, o_b = _sentence_at(text, spans["object"][0])
    if (s_a, s_b) != (o_a, o_b):
        return reject("cross_sentence", "subject and object are in different sentences")

    for edge in edges:
        if (edge["type"] == rel and edge["subject_id"] == subject["id"]
                and edge["object_id"] == obj["id"]):
            return reject("duplicate_edge", edge["id"])

    quote = text[s_a:s_b]
    strength = proposed_pair_strength(quote, rel, subject, obj, cues)
    if strength is None:
        return reject("relation_not_licensed_by_quote")
    from .util import short_hash
    edge = {
        "id": "E:%s:%s" % (rel, short_hash("%s|%s|%s|%s" % (subject["id"], obj["id"], paragraph_id, rel))),
        "type": rel,
        "subject_id": subject["id"],
        "object_id": obj["id"],
        "subject_label": subject["canonical"],
        "object_label": obj["canonical"],
        "source_id": source_id,
        "paragraph_id": paragraph_id,
        "section": "",
        "char_start": s_a,
        "char_end": s_b,
        "quote": quote,
        "evidence_strength": strength,
        "weak": strength != "direct",
        "attribution": "unknown",
        "attribution_basis": "unresolved",
        "condition": None,
        "polarity": "positive",
        "cue": "",
        "confidence": 0.6,
        "origin": "agent_add",
        "review": {"action": "add", "reason": item.get("reason") or "", "reviewer": "agent"},
    }
    edges.append(edge)
    return {"status": "applied", "edge_id": edge["id"], "quote": quote}



def apply_corrections(corpus, graph, corrections):
    """Return (reviewed_graph, report). Never raises on bad input."""
    from . import domains, graph as graphmod
    from .relations import proposed_pair_strength

    paragraphs = _paragraphs(corpus)
    cues = domains.cues_for(domains.detect_domain(corpus)["name"])
    nodes_by_id = {n["id"]: n for n in graph.get("nodes", [])}
    nodes_by_form = {}
    for _node in graph.get("nodes", []):
        for _form in [_node["canonical"]] + list(_node.get("surface_forms") or []):
            nodes_by_form.setdefault(_form.strip().lower(), []).append(_node)
    edges = [dict(e) for e in graph.get("edges", [])]
    by_id = {e["id"]: e for e in edges}

    decisions = (corrections or {}).get("decisions") or []
    rows = []
    applied = rejected = 0

    for item in decisions:
        edge_id = item.get("edge_id")
        action = item.get("action")
        source_id = item.get("source_id")
        paragraph_id = item.get("paragraph_id")
        quote = item.get("quote") or ""
        reason = item.get("reason") or ""

        row = {"edge_id": edge_id, "action": action, "reason": reason}
        if action == "add":
            outcome = _apply_add(item, cues, edges, paragraphs, nodes_by_id, nodes_by_form)
            row.update(outcome)
            if outcome.get("status") == "applied":
                applied += 1
            else:
                rejected += 1
            rows.append(row)
            continue
        edge = by_id.get(edge_id)
        if edge is None:
            row.update(status="rejected", code="edge_not_found")
            rejected += 1
            rows.append(row)
            continue
        if action not in ALLOWED_ACTIONS:
            row.update(status="rejected", code="action_unknown")
            rejected += 1
            rows.append(row)
            continue

        text = paragraphs.get((source_id, paragraph_id))
        if text is None or not quote or quote not in text:
            row.update(status="rejected", code="quote_not_found")
            rejected += 1
            rows.append(row)
            continue


        if action == "attribute":
            new_attr = item.get("new_attribution")
            if new_attr not in ATTRIBUTIONS:
                row.update(status="rejected", code="attribution_not_allowed")
                rejected += 1
                rows.append(row)
                continue
            edge["attribution"] = new_attr
            edge["attribution_basis"] = "unresolved" if new_attr == "unknown" else "reviewed_quote"
            start = text.index(quote)
            edge["attribution_source"] = {"source_id": source_id, "paragraph_id": paragraph_id,
                                          "char_start": start, "char_end": start + len(quote),
                                          "quote": quote}
            edge["review"] = {"action": action, "reason": reason, "quote": quote}
            row.update(status="applied", attribution=new_attr)
            applied += 1
            rows.append(row)
            continue

        if action in ("retype", "swap"):
            new_type = item.get("new_type") if action == "retype" else edge["type"]
            subject_id, object_id = edge["subject_id"], edge["object_id"]
            if action == "swap":
                subject_id, object_id = object_id, subject_id
            if not new_type or (action == "swap" and new_type not in SWAPPABLE):
                row.update(status="rejected", code="type_not_allowed")
                rejected += 1
                rows.append(row)
                continue
            subject, obj = nodes_by_id[subject_id], nodes_by_id[object_id]
            strength = proposed_pair_strength(quote, new_type, subject, obj, cues)
            if strength is None:
                row.update(status="rejected", code="relation_not_licensed_by_quote")
                rejected += 1
                rows.append(row)
                continue
            start = text.index(quote)
            edge.update(type=new_type, subject_id=subject_id, object_id=object_id,
                        subject_label=subject["canonical"], object_label=obj["canonical"],
                        source_id=source_id, paragraph_id=paragraph_id, quote=quote,
                        char_start=start, char_end=start + len(quote),
                        evidence_strength=strength, weak=strength != "direct")
            edge["review"] = {"action": action, "reason": reason, "quote": quote}
            row.update(status="applied")
            applied += 1
            rows.append(row)
            continue

        if action == "drop":
            edge["_dropped"] = True
            row.update(status="applied")
            applied += 1
            rows.append(row)
            continue

        row.update(status="applied")  # keep
        edge["review"] = {"action": "keep", "reason": reason, "quote": quote}
        applied += 1
        rows.append(row)

    kept = [e for e in edges if not e.get("_dropped")]
    for e in kept:
        e.pop("_dropped", None)

    reviewed = dict(graph)
    reviewed["edges"] = kept
    reviewed["stats"] = graphmod._stats(nodes_by_id, kept, graph.get("documents", []))
    reviewed["comparisons"] = graphmod._comparisons(reviewed)
    reviewed["review"] = {
        "n_decisions": len(decisions),
        "applied": applied,
        "rejected": rejected,
    }

    report = {
        "case_id": graph.get("case_id"),
        "n_decisions": len(decisions),
        "applied": applied,
        "rejected": rejected,
        "decisions": rows,
        "graph_before": {"nodes": len(graph.get("nodes", [])), "edges": len(graph.get("edges", []))},
        "graph_after": {"nodes": len(reviewed.get("nodes", [])), "edges": len(kept)},
    }
    return reviewed, report
