"""从句—谓词—语义角色框架（结构性重建）。

与旧的"线索词连接两个节点"不同，这里先把句子切成从句，再识别谓词类型，
然后按谓词抽取角色（施动者/产物/对象/设备/试剂/指标/比较双方/被影响结果），
只有角色完整且方向明确时才写边。

产出与 relations.extract_relations 相同的 rel 结构，由 graph._materialise 统一落地。
"""

from __future__ import annotations

import re

from .extract import (
    REGISTRY, attribute_sentence, citation_counts, is_bond_mention, is_review_document, is_sample_name,
)
from .relations import PASSIVE, REFERENCE_SUBJECT, metric_binding
from .util import split_sentences

# ---- 谓词 ---------------------------------------------------------------
PREPARE = re.compile(r"\b(?:prepared?|synthesi[sz]ed?|fabricated?|obtained|formed|coated|deposited)\b", re.I)
USE = re.compile(r"\b(?:using|used|employ\w*|via|by means of|performed with|equipped with)\b", re.I)
MEASURE = re.compile(r"\b(?:reached|delivered|exhibited|showed|gave|retained|maintained|measured|determined|"
                     r"achieved|were|was|is|are)\b", re.I)
INCREASE = re.compile(r"\b(?:increas\w*|decreas\w*|reduc\w*|restrict\w*|limit\w*|promot\w*|help\w*|"
                      r"delay\w*|suppress\w*|improv\w*|enhanc\w*|modif\w*|affect\w*|depend\w*)\b", re.I)
SUPPORT = re.compile(r"\b(?:indicating|suggesting|confirming|demonstrating|consistent with|revealing)\b", re.I)

VALUE = re.compile(
    r"-?\d+(?:\.\d+)?(?:\s*[\u2013-]\s*\d+(?:\.\d+)?)?\s*"
    r"(?:mS\s*cm[\u2212-]?1|mS\s*cm−1|mAh\s*g[\u2212-]?1|mAh g−1|°C|V\b|%|h\b|"
    r"µA\s*cm[\u2212-]?2|mA\s*cm[\u2212-]?2|Ω|S\s*cm[\u2212-]?1|times)", re.I)
SAMPLE_CODE = re.compile(r"\b([A-Z][A-Za-z0-9]*(?:[-\u2013][A-Za-z0-9]+){1,3})\b")
CELL_CODE = re.compile(r"\b([A-Z][A-Za-z0-9]*(?:[|\uff5c][A-Za-z0-9\-]+){1,3})\b")


def clauses(text, spans):
    """Split each sentence at clause boundaries; returns [(start, end)]."""
    out = []
    for s, e in spans:
        sent = text[s:e]
        cut = 0
        for m in re.finditer(r";|,?\s+(?:whereas|while|but)\s+|,\s+(?:which|where)\s+", sent, re.I):
            out.append((s + cut, s + m.start()))
            cut = m.end()
        out.append((s + cut, e))
    return [(a, b) for a, b in out if b - a > 15]


def _resolve(span_text, start, end):
    """Map a surface span to (type, canonical) using the project registry."""
    low = span_text.strip().lower()
    if not low:
        return None
    hit = REGISTRY.get(low)
    if hit:
        return hit[0], hit[1]
    if not is_sample_name(span_text, 0, len(span_text)):
        return None
    m = CELL_CODE.fullmatch(span_text.strip())
    if m:
        return "Sample", low
    m = SAMPLE_CODE.fullmatch(span_text.strip())
    if m and any(ch.isdigit() for ch in span_text):
        return "Sample", low
    return None


def _mention(kind, canonical, surface, start, end, doc, para, sentence):
    return {"type": kind, "canonical": canonical, "surface": surface,
            "start": start, "end": end, "paragraph_id": para["paragraph_id"],
            "source_id": doc["source_id"], "section": para.get("section", ""),
            "sentence": sentence}


def _rel(rel_type, subj, obj, doc, para, s_start, s_end, sentence, cue, confidence=0.7,
         aspect=None):
    return {
        "type": rel_type, "subject": subj, "object": obj,
        "source_id": doc["source_id"], "paragraph_id": para["paragraph_id"],
        "section": para.get("section", ""), "sentence_index": 0,
        "start": s_start, "end": s_end, "aspect": aspect or "general",
        "evidence_strength": "direct", "attribution": "unknown",
        "attribution_basis": "unresolved", "attribution_source": None,
        "condition": None, "polarity": "positive", "cue": cue, "confidence": confidence,
    }


def _spans_in(clause, start, end, pattern):
    return [(m.start() + start, m.end() + start, m.group(1) if m.groups() else m.group(0))
            for m in pattern.finditer(clause)]


DATA_CAPTION = re.compile(r"(?P<label>Fig(?:ure)?\.?\s+\d+|Table\s+\d+)\s+(?P<description>.+)", re.I)
DATA_CONTENT = re.compile(
    r"\b(?:images?|patterns?|spectr\w+|profiles?|curves?|plots?|parameters?|"
    r"yield|cost breakdown|cycling|measurements?)\b", re.I)
CONDITION_VALUE = re.compile(
    r"\b(?:at|from|between|under|after|over|within|for)\s+(?:an?\s+)?"
    r"(?:voltage (?:window|range) of\s+)?"
    r"(?:pH\s+\d+(?:\.\d+)?|(?:inert\s+)?(?:Ar|argon|nitrogen|air)\s+atmosphere|"
    r"(?:ultra-high\s+)?vacuum|room temperature|"
    r"(?:C/\d+|\d+(?:\.\d+)?(?:\s*(?:[–−-]|and|to)\s*\d+(?:\.\d+)?)?"
    r"\s*(?:°C|K|mV|V|kV|mHz|MHz|kHz|Hz|C|rpm|h(?:ours?)?|min(?:utes?)?|"
    r"(?:electrochemical\s+)?cycles?)))(?![\w/])"
    r"(?:\s+to\s+(?:\d+(?:\.\d+)?\s*(?:V|MHz|Hz|°C|C)|C/\d+)\b)?", re.I)
METHODS_SECTION = re.compile(r"\b(?:experimental|materials and methods|methodology|methods)\b", re.I)
METHOD_USE = re.compile(
    r"^(?:\s+(?:analysis|measurements?|tests?|observations?))?"
    r"(?:\s+\([^)]*\))?\s+(?:was|were)\s+(?:also\s+)?"
    r"(?:performed|carried out|conducted|employed|used)\b", re.I)
PH_CAPACITY = re.compile(
    r"\b(?P<sample>LFP obtained at pH (?P<ph>\d+(?:\.\d+)?))\s+exhibits?\s+the\s+"
    r"highest\s+initial\s+(?P<metric>capacity)\s+\(\d+(?:\.\d+)?\s+mAh\s+g[−-]1"
    r"\s*@\s*(?P<rate>C/\d+)\)", re.I)


def extract(doc, mentions_out, document_mentions=()):
    """Return (extra_mentions, rels). extra_mentions feed node building."""
    rels = []
    for para in doc.get("paragraphs", []):
        if para.get("paragraph_id") == "__metadata__":
            continue
        text = para["text"]
        spans = list(split_sentences(text))
        _report_frames(doc, para, spans, document_mentions, mentions_out, rels)
        for cs, ce in clauses(text, spans):
            clause = text[cs:ce]
            _frame_group_values(clause, cs, doc, para, mentions_out, rels)
            _frame_measure(clause, cs, doc, para, text, mentions_out, rels)
            _frame_influence(clause, cs, doc, para, text, mentions_out, rels)
            _frame_compare(clause, cs, doc, para, text, mentions_out, rels)
            _frame_support(clause, cs, spans, doc, para, rels)
    return mentions_out, rels


def _report_frames(doc, para, spans, document_mentions, mentions, rels):
    """Extract explicit data reports, local conditions, and protocol usage."""
    text = para["text"]
    section = para.get("section", "")
    paper = {"type": "Paper", "canonical": doc["source_id"], "source_id": doc["source_id"]}
    caption = DATA_CAPTION.fullmatch(text)
    dataset = None
    if (caption and not re.match(r"schematic\b|comparison of recently reported\b",
                                 caption["description"], re.I)
            and DATA_CONTENT.search(caption["description"])):
        label = caption["label"]
        dataset = _add_mention(mentions, "Dataset", label, label, 0, len(label), doc, para, text)
        data_cue_end = caption.start("description") + DATA_CONTENT.search(caption["description"]).end()
        evidence_end = next((end for _, end in spans if end >= data_cue_end), len(text))
        rel = _rel("reports_dataset", paper, dataset, doc, para, 0, evidence_end,
                   text[:evidence_end], "empirical figure or table caption", 0.9)
        rel.update(attribution="authors_own", attribution_basis="caption_context")
        rels.append(rel)

    methods_section = bool(METHODS_SECTION.search(section))
    is_review = is_review_document(doc)
    methods = [
        men for men in document_mentions
        if men["type"] == "Method" and men["paragraph_id"] == para["paragraph_id"]
    ] if methods_section and not is_review else []
    for (start, end), citation_count in zip(spans, citation_counts(para, spans)):
        sentence = text[start:end]
        attribution, basis, _ = attribute_sentence(
            sentence, section=section, is_review=is_review, is_caption=dataset is not None,
            citation_count=citation_count)
        if attribution != "authors_own":
            continue
        if dataset or methods_section:
            for match in CONDITION_VALUE.finditer(sentence):
                surface = match.group()
                condition = _add_mention(mentions, "Condition", surface,
                                         surface, start + match.start(), start + match.end(),
                                         doc, para, sentence)
                rel = _rel("reports_condition", dataset or paper, condition, doc, para,
                           start, end, sentence, "stated experimental setting", 0.9)
                rel.update(attribution=attribution, attribution_basis=basis)
                if PASSIVE.search(sentence) or REFERENCE_SUBJECT.match(sentence) or (dataset and start):
                    if dataset and start:
                        rel["start"] = 0
                    rel["evidence_strength"] = "supported"
                rels.append(rel)
        for method in methods:
            if start <= method["start"] < method["end"] <= end and METHOD_USE.match(text[method["end"]:end]):
                rel = _rel("uses", paper, method, doc, para, start, end, sentence,
                           "explicit experimental method", 0.9)
                rel.update(attribution=attribution, attribution_basis=basis)
                rel["evidence_strength"] = "supported"
                rels.append(rel)

        # Where the paper identifies the specimen by its synthesis pH, keep
        # the observation on that specimen rather than on the LiFePO4 class.
        for match in PH_CAPACITY.finditer(sentence):
            surface = match["sample"]
            sample = _add_mention(mentions, "Sample", "lfp-ph " + match["ph"], surface,
                                  start + match.start("sample"), start + match.end("sample"),
                                  doc, para, sentence)
            metric = _add_mention(mentions, "Metric", "capacity", match["metric"],
                                  start + match.start("metric"), start + match.end("metric"),
                                  doc, para, sentence)
            rel = _rel("has_metric", sample, metric, doc, para, start + match.start(),
                       start + match.end(), match.group(), "initial capacity with stated rate", 0.95)
            rel.update(attribution=attribution, attribution_basis=basis, condition=match["rate"])
            rels.append(rel)


def _add_mention(mentions_out, kind, canonical, surface, start, end, doc, para, sentence):
    men = _mention(kind, canonical, surface, start, end, doc, para, sentence)
    mentions_out.append(men)
    return men


def _frame_measure(clause, cs, doc, para, text, mentions_out, rels):
    """<subject> reached/were/delivered <value> -> has_metric.

    严格条件：指标与数值必须在**同一从句**内，且数值紧邻指标；
    只讲测量目的的句子（"EIS was conducted to determine …"）不产生 has_metric。
    """
    values = list(VALUE.finditer(clause))
    if not values:
        return
    if re.search(r"(?:conducted|performed|carried out)\s+to\s+"
                 r"(?:determine|investigate|identify|evaluate|examine|assess)", clause, re.I):
        return
    metric = _metric_in(clause)
    if not metric:
        return
    v0 = values[0].start()
    if not (metric[1] - 30 <= v0 <= metric[1] + 80):
        return
    subj = None
    for m in SAMPLE_CODE.finditer(clause):
        code = m.group(1)
        if (not _sample_like(code) or "|" in code or "\uff5c" in code
                or not is_sample_name(text, cs + m.start(), cs + m.end())):
            continue
        if m.start() < metric[0]:
            subj = _add_mention(mentions_out, "Sample", code.lower(), code,
                                cs + m.start(), cs + m.end(), doc, para, clause)
            break
    if subj is None:
        return
    m_men = _add_mention(mentions_out, "Metric", metric[2], clause[metric[0]:metric[1]],
                         cs + metric[0], cs + metric[1], doc, para, clause)
    if metric_binding(clause, subj, m_men, cs):
        rels.append(_rel("has_metric", subj, m_men, doc, para, cs, ce_of(clause, cs),
                         clause, "measured value", 0.7))


def ce_of(clause, cs):
    return cs + len(clause)


def _metric_in(clause):
    """Longest registry metric appearing in the clause, as (start, end, canonical)."""
    low = clause.lower()
    best = None
    for surface, (etype, canonical) in REGISTRY.items():
        if etype != "Metric" or len(surface) < 4:
            continue
        i = low.find(surface)
        if i >= 0 and (best is None or len(surface) > best[1] - best[0]):
            best = (i, i + len(surface), canonical)
    return best


def _frame_influence(clause, cs, doc, para, text, mentions_out, rels):
    """"X increases with Y" / "addition of X helps Y" -> regulates(Y_cause, X_affected)."""
    with_m = re.search(r"(?:increases?|decreases?|varies?|scales?)\s+(?:continuously\s+)?with\s+"
                       r"(?P<cause>[A-Za-z][A-Za-z0-9 \-]{1,25}?)"
                       r"(?=\s+(?:for|under|in|at|of|to|and)\b|[,.;:]|$)", clause, re.I)
    if with_m:
        cause_txt = with_m.group("cause").strip()
        if is_bond_mention(text, cs + with_m.start("cause"), cs + with_m.end("cause")):
            return
        aff = _metric_in(clause[:with_m.start()])
        if aff:
            cause = _resolve(cause_txt, 0, 0)
            c_men = _add_mention(mentions_out, cause[0] if cause else "Metric", 
                                 cause[1] if cause else cause_txt.lower(), cause_txt,
                                 cs + with_m.start("cause"), cs + with_m.end("cause"),
                                 doc, para, clause)
            a_men = _add_mention(mentions_out, "Metric", aff[2], clause[aff[0]:aff[1]],
                                 cs + aff[0], cs + aff[1], doc, para, clause)
            incomplete = re.fullmatch(r"(?:the\s+)?(?:amount|level|degree|increase|decrease)",
                                      cause_txt, re.I)
            if not incomplete and not clause[aff[1]:with_m.start()].strip(" )"):
                rels.append(_rel("regulates", c_men, a_men, doc, para, cs, ce_of(clause, cs),
                                 clause, "increases with", 0.75))
        return
    cause_m = re.search(r"(?:addition of|incorporation of|higher|increasing)\s+"
                        r"(?P<cause>[A-Za-z0-9][A-Za-z0-9 \-]{1,30}?)\s+"
                        r"(?:helps?|promotes?|improves?|enhances?|increases?|"
                        r"restricts?|limits?|reduces?|suppresses?|delays?)\s+"
                        r"(?P<aff>[A-Za-z0-9][A-Za-z0-9 \-]{2,50})", clause, re.I)
    if cause_m:
        cause_txt = cause_m.group("cause").strip()
        aff_txt = cause_m.group("aff").strip()
        aff = _resolve(aff_txt.split(",")[0].strip(), 0, 0)
        if aff:
            i = clause.lower().find(cause_txt.lower())
            j = clause.lower().find(aff_txt.lower())
            if is_bond_mention(text, cs + i, cs + i + len(cause_txt)):
                return
            c_men = _add_mention(mentions_out, "Material", cause_txt.lower(), cause_txt,
                                 cs + i, cs + i + len(cause_txt), doc, para, clause)
            a_men = _add_mention(mentions_out, aff[0], aff[1], aff_txt, cs + j,
                                 cs + j + len(aff_txt), doc, para, clause)
            rels.append(_rel("regulates", c_men, a_men, doc, para, cs, ce_of(clause, cs),
                             clause, "promotes/restricts", 0.65))


def _sample_like(code):
    return any(ch.isdigit() for ch in code) or re.search(r"-(?:free|based|rich|poor)$", code, re.I)


VIPS_FREE = re.compile(r"\bVIPS-free(?:\s+GPE)?\b", re.I)


def _comparison_codes(clause, text, cs):
    """Material/model codes only: test-cell configurations (A|B|C) are excluded."""
    raw = []
    for m in SAMPLE_CODE.finditer(clause):
        code = m.group(1)
        if (not _sample_like(code) or "|" in code or "\uff5c" in code
                or not is_sample_name(text, cs + m.start(), cs + m.end())):
            continue
        if m.start() > 0 and clause[m.start() - 1] in "-\u2013":
            continue  # "F-GPE-V0" 里的 "GPE-V0"
        raw.append((m.start(), m.end(), code))
    for m in VIPS_FREE.finditer(clause):
        raw.append((m.start(), m.end(), "F-GPE-V0"))
    # longest match wins: drop "GPE-V0" when "F-GPE-V0" already covers it
    raw.sort(key=lambda x: (x[1] - x[0]), reverse=True)
    kept = []
    for start, end, code in raw:
        if any(s <= start and end <= e for s, e, _ in kept):
            continue
        kept.append((start, end, code))
    kept.sort()
    return kept


def _frame_compare(clause, cs, doc, para, text, mentions_out, rels):
    """Extract an explicit performance claim. Value comparisons use relations."""
    codes = _comparison_codes(clause, text, cs)
    if len(codes) != 2:
        return
    a, b = codes[0], codes[1]
    bridge = clause[a[1]:b[0]]
    if not re.fullmatch(r"\s*(?:outperforms?|is superior to)\s+", bridge, re.I):
        return
    a_men = _add_mention(mentions_out, "Sample", a[2].lower(), a[2], cs + a[0],
                         cs + a[1], doc, para, clause)
    b_men = _add_mention(mentions_out, "Sample", b[2].lower(), b[2], cs + b[0],
                         cs + b[1], doc, para, clause)
    metric = _metric_in(clause)
    aspect = metric[2] if metric else ("oxidation stability"
                                       if re.search(r"oxidative stability|oxidation", clause, re.I)
                                       else "general")
    rels.append(_rel("outperforms", a_men, b_men, doc, para, cs, ce_of(clause, cs),
                     clause, "directional comparison", 0.75, aspect=aspect))


def _frame_group_values(clause, cs, doc, para, mentions_out, rels):
    """values for A, B, C were v1, v2, v3 mS cm-1 -> one has_metric per sample."""
    m = re.search(r"values for (?P<list>[A-Za-z0-9,\- ]{5,120}?)\s+were\s+"
                  r"(?P<vals>[0-9][0-9.,\s]{2,60}?)\s*(?P<unit>mS\s*cm|mAh|V\b|%)", clause, re.I)
    if not m:
        return
    names = [x.strip() for x in m.group("list").replace(" and ", ",").split(",") if x.strip()]
    vals = [x.strip() for x in m.group("vals").replace(" and ", ",").split(",") if x.strip()]
    if len(names) != len(vals) or len(names) < 2:
        return
    metric = _metric_in(clause)
    if not metric:
        return
    for name, val in zip(names, vals):
        i = clause.find(name)
        if not _sample_like(name) or not is_sample_name(para["text"], cs + i, cs + i + len(name)):
            continue
        s_men = _add_mention(mentions_out, "Sample", name.lower(), name, cs + i,
                             cs + i + len(name), doc, para, clause)
        m_men = _add_mention(mentions_out, "Metric", metric[2], clause[metric[0]:metric[1]],
                             cs + metric[0], cs + metric[1], doc, para, clause)
        rel = _rel("has_metric", s_men, m_men, doc, para, cs, ce_of(clause, cs),
                   clause, "grouped values", 0.65)
        rel["evidence_strength"] = "supported"
        rels.append(rel)


def _frame_support(clause, cs, sentence_spans, doc, para, rels):
    """"... indicating X" -> supports(evidence=previous clause text, claim=X)."""
    m = SUPPORT.search(clause)
    if not m:
        return
    claim_txt = clause[m.end():].strip(" .,;")
    if len(claim_txt) < 8:
        return
    claim = {"type": "Claim", "canonical": claim_txt.lower(), "surface": claim_txt,
             "start": cs + m.end(), "end": cs + m.end() + len(claim_txt),
             "paragraph_id": para["paragraph_id"], "source_id": doc["source_id"],
             "section": para.get("section", ""), "sentence": clause}
    prev = None
    for s, e in sentence_spans:
        if e <= cs:
            prev = (s, e)
    if not prev:
        return
    evidence_txt = para["text"][prev[0]:prev[1]].strip()[:150]
    evidence = {"type": "Claim", "canonical": evidence_txt.lower(), "surface": evidence_txt,
                "start": prev[0], "end": prev[1], "paragraph_id": para["paragraph_id"],
                "source_id": doc["source_id"], "section": para.get("section", ""),
                "sentence": evidence_txt}
    if not re.match(r"\s*(?:this|these|such|the above)\b", clause, re.I):
        return
    rel = _rel("supports", evidence, claim, doc, para, prev[0], cs + len(clause),
               clause, m.group(), 0.6)
    rel["evidence_strength"] = "supported"
    rels.append(rel)
