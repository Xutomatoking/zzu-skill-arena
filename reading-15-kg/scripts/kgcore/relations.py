"""Relation extraction: pair-based with type constraints and subject preference.

For each sentence we consider entity pairs whose in-between text contains a
directional cue. Type compatibility decides direction, and a preference order
(Sample before Material before Task) stops a generic noun such as "carbon" from
stealing the subject role from the actual sample.

Precision guards kept from the stricter experiment:
* no cue between the arguments -> no edge;
* same-sentence requirement is absolute;
* a "has_metric" edge needs a reported number in the sentence;
* ``supports`` is emitted once per claim, from the metric/method in that sentence.
"""

from __future__ import annotations

import os
import re

from .extract import attribute_sentence, citation_counts, is_review_document
from .util import UNIT_FAMILIES, norm_space, split_sentences

# 诊断开关：KG_DEBUG_REL=1 时记录每个被丢弃的候选及具体原因（默认关闭，零开销）。
DEBUG_REL = os.environ.get("KG_DEBUG_REL") == "1"
SKIP_LOG = []


def _log_skip(reason, rel, a, b, ctx):
    if not DEBUG_REL:
        return
    SKIP_LOG.append({
        "reason": reason, "rel": rel,
        "subject": a.get("surface"), "subject_type": a.get("type"),
        "object": b.get("surface") if b else None,
        "object_type": b.get("type") if b else None,
        "paragraph": ctx["para"].get("paragraph_id"),
        "source": ctx["doc"].get("source_id"),
        "sentence": ctx["sentence"][:180],
    })

REL_TYPES = {
    # 过程/方法可以作为 uses 的主体（"microwave digestion procedure --uses--> rotor"）；
    # 设备与试剂只作为客体。
    "uses": {"zh": "使用", "subject": ("Paper", "Sample", "Material", "Task", "Method"),
             "object": ("Method", "Equipment", "Material"), "symmetric": False},
    "has_metric": {"zh": "指标取值", "subject": ("Sample", "Material", "Task", "Method"),
                   "object": ("Metric",), "symmetric": False},
    "outperforms": {"zh": "优于", "subject": ("Sample", "Material", "Method"),
                    "object": ("Sample", "Material", "Method"), "symmetric": False},
    "compares_with": {"zh": "比较", "subject": ("Sample", "Material", "Method", "Metric"),
                      "object": ("Sample", "Material", "Method", "Metric"), "symmetric": True},
    "supports": {"zh": "支持", "subject": ("Metric", "Method", "Task"), "object": ("Claim",), "symmetric": False},
    "contradicts": {"zh": "矛盾", "subject": ("Claim",), "object": ("Claim",), "symmetric": True},
    "instance_of": {"zh": "实例属于", "subject": ("Sample",), "object": ("Material",), "symmetric": False},
    "reports_dataset": {"zh": "报告数据", "subject": ("Paper",), "object": ("Dataset",), "symmetric": False},
    "reports_condition": {"zh": "报告条件", "subject": ("Paper", "Dataset"), "object": ("Condition",), "symmetric": False},
    # domain packs (biomedical); same evidence rules, different cue vocabulary
    # associated_with also covers instrument-to-instrument association (EDS
    # attached to SEM); a dedicated attached_to would be more precise and is
    # recorded as a known gap rather than silently renamed.
    "associated_with": {"zh": "相关", "subject": ("Sample", "Material", "Metric", "Task", "Method", "Equipment"),
                        "object": ("Sample", "Material", "Metric", "Task", "Method", "Equipment"), "symmetric": True},
    "regulates": {"zh": "调控", "subject": ("Sample", "Material", "Method", "Metric"),
                  "object": ("Sample", "Material", "Metric"), "symmetric": False},
    "interacts_with": {"zh": "相互作用", "subject": ("Sample", "Material"),
                       "object": ("Sample", "Material"), "symmetric": True},
}

COMPARISON_CUE = re.compile(
    r"\b(?:than|versus|vs\.?|compared?\s+(?:with|to)|in comparison\s+(?:with|to))(?!\w)"
    r"|高于|低于|相比", re.I)
_VALUE_NUMBER = r"[+−-]?\d+(?:\.\d+)?(?:[eE][+−-]?\d+)?"
_VALUE_UNIT = (
    r"wt\s*%|at\s*%|mol\s*%|%|(?:mAh|mA|A)\s*(?:/\s*g|g\s*[−-]1)|"
    r"(?:[µμm]?S)\s*(?:/\s*cm|cm\s*[−-]1)|g\s*(?:/\s*cm[³3]|cm\s*[−-]3)|"
    r"mAh|mV|V|°C|℃|K|GPa|MPa|kPa|Pa|nm|[µμ]m|mm|cm|mg|g|ppm|eV|cycles?|hours?|h"
)
_QUANTITY = (
    r"(?<![A-Za-z0-9_.+−–-])(?P<number>" + _VALUE_NUMBER + r")(?![\d+−–-]|\.\d)"
    r"(?:\s*(?P<unit>" + _VALUE_UNIT + r")(?![A-Za-z0-9²³/]|[+−-]\d))?"
)
_COMPARISON_VALUE = re.compile(
    _QUANTITY + r"(?(unit)|(?!\s*(?!(?:vs\.?|versus|than|compared|higher|lower|greater|less)\b)"
    r"[A-Za-zµμ°℃%²³]))")
_REPORTED_FOR = re.compile(
    _QUANTITY + r"\s+for\s+(?:the\s+)?$")
_SHARED_MEASURE = re.compile(
    r"\b(?:carbon (?:loading|content)|ID\s*/\s*IG(?: ratios?)?|"
    r"(?:initial|specific|discharge|charge|ionic|electronic|electrical|coulombic|"
    r"tensile|tap|energy|power)\s+(?:capacity|conductivity|retention|efficiency|density|strength)|"
    r"capacity|conductivity|retention|efficiency|density|stability|yield|conversion|"
    r"purity|error|ratio|hardness|strength)\b|容量|电导率|效率|产率|强度", re.I)
_COMPARE_PREPARATION = re.compile(
    r"(?<!as-)\b(?:prepar(?:e[ds]?|ing|ation)|synthesi[sz](?:e[ds]?|ing)|synthesis|"
    r"fabricat(?:e[ds]?|ing|ion)|anneal(?:ed|ing)|calcin(?:ed|ation))\b|制备|合成", re.I)

CUES = [
    (re.compile(r"\b(?:outperform\w*|better than|higher than|greater than|superior(?: to)?|"
                r"exceed\w*|surpass\w*|\bbest\b)\b", re.I),
     "outperforms", 0.9),
    # "a higher carbon loading than LFP-20": comparative separated from "than"
    (re.compile(r"\b(?:higher|greater|better|superior|lower|less|worse)\b[^.;]{0,40}?\bthan\b", re.I),
     "outperforms", 0.85),
    (re.compile(r"\b(?:lower than|less than|worse than|inferior to)\b", re.I), "outperforms", 0.7),
    (COMPARISON_CUE, "compares_with", 0.85),
    (re.compile(r"\b(?:uses?|using|used|via|employ\w*|adopt\w*|prepared (?:by|via)|characteri[sz]ed by|analy[sz]ed by|measured by|based on|through)\b", re.I),
     "uses", 0.8),
    (re.compile(r"\b(?:has|had|exhibits?|exhibited|shows?|showed|delivers?|delivered|achieved|reached|retained|maintained|measured|determined|obtained|yielded)\b", re.I),
     "has_metric", 0.75),
    # 过程/设备："digestion was performed with an ETHOS EASY system"
    (re.compile(r"\b(?:performed with|equipped with|operated with|carried out with)\b", re.I),
     "uses", 0.8),
    (re.compile(r"\b(?:supports?|confirms?|demonstrates?|substantiates?)\b", re.I),
     "supports", 0.8),
    # 调控/影响："increasing S/L ratio ... decline in extraction ... dominant effect"
    (re.compile(r"\b(?:regulat\w*|modulat\w*|govern\w*|dominant|mitigat\w*|hinder\w*|"
                r"promot\w*|suppress\w*|enhanc\w*|increas\w*|decreas\w*|declin\w*|reduc\w*)\b", re.I),
     "regulates", 0.7),
]

NEGATIVE = re.compile(r"\b(?:lower than|less than|worse than|inferior to|decreas\w*|reduc\w*|suppress\w*)\b", re.I)
POSITIVE = re.compile(r"\b(?:higher|increas\w*|enhanc\w*|improv\w*|promising|superior|boost\w*|facilitat\w*)\b", re.I)
CONTRAST_CUE = re.compile(r"\b(?:in contrast|contrary to|whereas|unlike|however|conflict\w*|inconsistent with|contradict\w*)\b", re.I)
CONDITION = re.compile(
    r"(?:\bat\b|\bunder\b|\bfrom\b|\bbetween\b)\s+"
    r"(?:-?\d+(?:\.\d+)?\s*(?:\u00b0C|\u2103|C\b|K\b|V\b|MPa|bar|mA|A\s*g|mAh|h\b|cycles?|%))",
    re.I)

MAX_GAP = 170
PREFERENCE = {"Sample": 0, "Material": 1, "Task": 2, "Method": 3, "Metric": 4}

# 从句边界：触发词只能连接同一从句内的主客体。分号、以及
# "and/but + 主语/助动词"、", which/whereas/while/but" 都算换从句。
# 列表中的 "and H2O2" 前面是名词、不是主语，因此不算换句。
CLAUSE_BREAK = re.compile(
    r"(?:;|\b(?:and|but)\s+(?:the|this|that|these|those|it|its|they|their|we|our|"
    r"was|were|is|are|has|have|can|may)\b|,\s*(?:which|whereas|while|but)\b)", re.I)

# regulates 的客体必须是**被影响的结果**（提取率、回收率、容量、性能、反应过程…），
# 不能是酸浓度、S/L 比这类影响因素，也不能是普通材料。
FACTOR_LIKE = re.compile(r"(concentration|ratio|temperature|\btime\b|\bph\b|loading|"
                         r"content|amount|flow rate|stirring)", re.I)
RESULT_OBJECTS = ("extraction", "recovery", "capacity", "efficiency", "selectivity",
                  "performance", "stability", "yield", "purity", "dissolution",
                  "crystallization", "precipitation", "leaching", "reaction", "kinetics")

# 只有这些才配得上"过程使用的试剂"；carbon / phosphate 这类普通材料不算。
REAGENT_OBJECT = re.compile(
    r"(acid|hcl|hno3|h2o2|peroxide|solvent|ethanol|isopropanol|methanol|naoh|koh|"
    r"sulfuric|nitric|hydrochloric|oxalic|succinic|citric|ammonia|edta)", re.I)

# 被动表征句式："X was analyzed/characterized/measured by <仪器>"。
# 这种句子里 X 是被表征对象；只有表征类方法本身才能"使用"仪器。
CHARACTERIZATION_CUE = re.compile(
    r"\b(?:analy[sz]ed|characteri[sz]ed|measured|examined|investigated|recorded|collected|"
    r"performed|carried out)\s+by\b", re.I)
PREP_CUE = re.compile(r"^(with|using|via|in|containing|from|by)", re.I)
CHARACTERIZATION_SUBJECT = re.compile(
    r"(x-?ray|xrd|sem|tem|stem|icp|spectro|diffract|chromat|microscop|"
    r"analysis|characteri[sz]ation|measurement)", re.I)

# "replacing A with B" / "substituting A with B" / "instead of A"：
# A 与 B 是替代方案，不是调控因素；这类句子里的方向通常是条件式（could/may）。
REPLACEMENT = re.compile(r"\b(?:replac\w+|substitut\w+|instead of)\b", re.I)

# 测量目的句："EIS measurements were conducted to determine …" 没有给任何样品绑定数值
PURPOSE = re.compile(r"(?:conducted|performed|carried out)\s+to\s+"
                     r"(?:determine|investigate|identify|evaluate|examine|assess)", re.I)

# 测试电池构型（SS|GPE|Li、LFP|ZF-GPE-V5|Li）是表征/测试装置，不是比较对象或调控因素。
CELL_CONFIG = re.compile(r"[|\uff5c]")

# 统计量：值常常没有单位（"RMSE = 3.27"、"R2 = 0.95"），按指标名 + 数字即可绑定。
STAT_METRICS = {"RMSE", "R\u00b2", "adjusted R\u00b2", "MAE", "RSD", "z-score",
                "recovery", "uncertainty", "expanded uncertainty", "F1 score", "AUC"}

# metrics where "higher than" is a performance claim rather than a property comparison
PERFORMANCE = {
    "capacity", "discharge capacity", "charge capacity", "specific capacity",
    "rate capability", "capacity retention", "cycling stability",
    "coulombic efficiency", "initial coulombic efficiency",
    "ionic conductivity", "electronic conductivity", "energy density", "power density",
    "energy efficiency", "capacity fade",
}

# outcomes of a production step; they belong to the process, not to a material
PROCESS_METRICS = {"yield", "conversion", "selectivity", "purity"}

# 方向已知的指标：只有这些才允许把 "higher/lower than" 翻成 outperforms。
# 未知方向的指标只陈述差异（compares_with），不猜优劣。
DIRECTION = {
    "rmse": "lower", "mae": "lower", "rsd": "lower", "error": "lower",
    "r\u00b2": "higher", "adjusted r\u00b2": "higher",
    "recovery": "higher", "capacity": "higher", "specific capacity": "higher",
    "capacity retention": "higher", "coulombic efficiency": "higher",
    "efficiency": "higher", "selectivity": "higher", "purity": "higher",
    "yield": "higher",
}
EXPLICIT_BETTER = re.compile(
    r"\b(?:superior|best|better|outperform\w*|surpass\w*|exceed\w*)\b", re.I)
EXTENDED_PERFORMANCE = PERFORMANCE | set(DIRECTION)

# Instruments are characterized-object tools, not things a sample "uses" in passive
# voice ("X was analysed by SEM"). See role_guard in _pairs.
INSTRUMENTS = re.compile(
    r"(scanning electron microscop|transmission electron microscop|x-ray diffract|"
    r"x-ray photoelectron|atomic force microscop|raman|nuclear magnetic resonance|"
    r"electrochemical impedance|cyclic voltammetr|\bsem\b|\btem\b|\bstem\b|\bxrd\b|"
    r"\bxps\b|\bafm\b|\bftir\b|\beis\b|\bcv\b|\bbet\b|\btga\b|\bdsc\b|rietveld|diffractometer|spectrometer)", re.I)

# Ingredients named in a process sentence perform nothing: "synthesized with
# carbon precursors, employing spray drying" is not "carbon uses spray drying".
REAGENT = re.compile(
    r"\b(carbon|citric acid|sugar|isopropanol|ethanol|solvent|binder|precursor|"
    r"carbon source|carbon precursor|additive|reagent|surfactant|chelating agent)\b", re.I)

PASSIVE = re.compile(
    r"\b(?:am|is|are|was|were|be|been|being|get|gets|got)\s+"
    r"(?:\w+ly\s+|also\s+|then\s+|not\s+)*"
    r"(?:[a-z][a-z-]*ed|done|made|shown|found|given|held|seen|run|set|built|"
    r"taken|grown|bound|kept|carried out|subjected)\b", re.I)
UNASSERTED = re.compile(r"\b(?:no|not|never|cannot|could|might|whether|without|failed to)\b", re.I)
REFERENCE_SUBJECT = re.compile(r"^\s*(?:it|they|this|these|those|the same)\b", re.I)
METRIC_PREDICATE = re.compile(
    r"^\s*(?:(?:both|also|initially)\s+)?"
    r"(?:has|have|had|exhibits?|exhibited|shows?|showed|delivers?|delivered|"
    r"achieves?|achieved|reaches?|reached|retains?|retained|maintains?|maintained|"
    r"yields?|yielded|gave)\b[^,;:!?]{0,45}$", re.I)
METRIC_VALUE = re.compile(
    r"^\s*(?:(?:[()=:~∼≈]|of\b|was\b|were\b|is\b|reached\b|"
    r"approximately\b|about\b|over\b|greater than\b|up to\b|to be\b)\s*)*"
    r"[+−-]?\d+(?:\.\d+)?\s*", re.I)


def _has_adjacent_value(text, metric):
    """Check that the adjacent number has a unit compatible with the metric."""
    match = METRIC_VALUE.match(text)
    if not match:
        return False
    unit_tail = text[match.end():]
    family = UNIT_FAMILIES.get(metric.lower())
    if family:
        valid = any(unit_tail.lower().startswith(unit.lower()) for unit in family)
    elif metric in STAT_METRICS:
        valid = not unit_tail or unit_tail[0] in ".,;:)]%"
    else:
        valid = bool(re.match(r"(?:%|mAh\b|mA\b|[mµ]?S\s*cm|S/cm|nm\b|mV\b|V\b|°C|K\b|MPa\b|ppm\b|mol\b)", unit_tail, re.I))
    return valid


def metric_binding(sentence, subj, metric, start):
    """License an active measurement or a metric explicitly possessed by its subject."""
    left = subj["start"] - start
    subj_end = subj["end"] - start
    metric_start = metric["start"] - start
    metric_end = metric["end"] - start
    tail = sentence[metric_end:]
    if left > 0 and sentence[left - 1] in "@-–":
        return False
    if re.match(r"[-–][A-Za-z0-9]|@\w|\w", sentence[subj_end:]):
        return False
    if re.search(r"\b(?:theoretical|nominal|reference)\s+(?:[\w-]+\s+){0,2}$",
                 sentence[max(0, metric_start - 40):metric_start], re.I):
        return False
    if subj_end <= metric_start:
        gap = sentence[subj_end:metric_start]
        if not (METRIC_PREDICATE.fullmatch(gap) or re.fullmatch(r"[’']s\s+", gap)):
            return False
    elif metric_end <= left:
        gap = sentence[metric_end:left]
        if not re.fullmatch(r"\s+(?:of|in|for)\s+(?:the\s+)?", gap, re.I):
            return False
        tail = sentence[subj_end:]
        tail = re.sub(r"^\s+(?:(?:was|were|is|are)\s+(?:measured|determined)\s+)", "", tail, flags=re.I)
    else:
        return False
    return not UNASSERTED.search(gap) and _has_adjacent_value(tail, metric["canonical"])


def is_direct(edge):
    return edge.get("evidence_strength") == "direct" and not edge.get("weak")


def proposed_pair_strength(text, relation, subject, obj, extra_cues=()):
    """Check a proposed pair against the same predicates used by extraction."""
    def mentions(node, start, end):
        sentence = text[start:end]
        found = {}
        for form in [node["canonical"], *node.get("surface_forms", [])]:
            if not form:
                continue
            word = r"[A-Za-z0-9_]" if form.isascii() else r"\w"
            for match in re.finditer(rf"(?<!{word}){re.escape(form)}(?!{word})", sentence, re.I):
                a, b = start + match.start(), start + match.end()
                found[a, b] = {"type": node["type"], "canonical": node["canonical"],
                               "surface": match.group(), "start": a, "end": b}
        return list(found.values())

    for start, end in split_sentences(text):
        ctx = {"sentence": text[start:end], "s_start": start, "s_end": end, "s_idx": 0,
               "doc": {"source_id": ""}, "para": {"paragraph_id": "", "text": text},
               "attribution": "unknown", "attribution_basis": "unresolved",
               "attribution_source": None, "condition": None}
        for s in mentions(subject, start, end):
            for o in mentions(obj, start, end):
                pair = sorted((s, o), key=lambda mention: mention["start"])
                for edge in _pairs(pair, ctx, [*CUES, *extra_cues]):
                    if edge["type"] == relation and (
                            edge["subject"] is s and edge["object"] is o
                            or relation == "compares_with" and edge["subject"] is o and edge["object"] is s):
                        return edge["evidence_strength"]
    return None


def extract_relations(doc: dict, mentions: list, extra_cues=None) -> list:
    cue_list = list(CUES) + list(extra_cues or [])
    edges = []
    by_para = {}
    for men in mentions:
        by_para.setdefault(men["paragraph_id"], []).append(men)

    for para in doc.get("paragraphs", []):
        # metadata_paragraph_guard: the synthesised author/DOI paragraph
        # supports authored_by only. A "uses" edge from a title line is
        # an attribution error, not a relation in the paper.
        if para.get("paragraph_id") == "__metadata__":
            continue
        local_all = sorted(by_para.get(para["paragraph_id"], []), key=lambda m: (m["start"], m["end"]))
        if len(local_all) < 2:
            continue
        text = para["text"]
        previous = None
        own_seen = False
        cited_seen = False
        review = is_review_document(doc)
        spans = list(split_sentences(text))
        counts = citation_counts(para, spans)
        for s_idx, (s_start, s_end) in enumerate(spans):
            sentence = text[s_start:s_end]
            # attribution is computed for every sentence, including those with a
            # single mention: the next sentence may inherit from it.
            cites = counts[s_idx] if s_idx < len(counts) else 0
            att, basis, inherited = attribute_sentence(
                sentence, previous, para.get("section", ""), own_seen, review,
                cites, cited_seen, para.get("kind") in ("figure", "table"))
            if cites:
                cited_seen = True
            if att == "authors_own" and basis == "explicit_own":
                own_seen = True
            previous = {"attribution": att,
                        "evidence": {"source_id": doc["source_id"],
                                     "paragraph_id": para["paragraph_id"],
                                     "quote": sentence}}
            local = [m for m in local_all if s_start <= m["start"] and m["end"] <= s_end]
            if len(local) < 2:
                continue
            ctx = {
                "doc": doc, "para": para, "s_start": s_start, "s_end": s_end,
                "s_idx": s_idx, "sentence": sentence,
                "attribution": att,
                "attribution_basis": basis,
                "attribution_source": inherited,
                "condition": _condition(sentence),
            }
            edges.extend(_pairs(local, ctx, cue_list))
            edges.extend(_supports(local, ctx))
    return _prefer_subjects(_dedupe(edges))


def _pairs(local, ctx, cue_list):
    out = []
    sentence = ctx["sentence"]
    for i in range(len(local)):
        for j in range(i + 1, len(local)):
            a, b = local[i], local[j]
            gap = _gap(sentence, a, b, ctx["s_start"])
            if len(gap) > MAX_GAP:
                continue
            if CLAUSE_BREAK.search(gap):
                _log_skip("cross_clause", "?", a, b, ctx)
                continue
            for subject, metric in _resolve("has_metric", a, b):
                if metric["canonical"] in PROCESS_METRICS and subject["type"] not in ("Task", "Method"):
                    continue
                if not PURPOSE.search(sentence) and metric_binding(sentence, subject, metric, ctx["s_start"]):
                    out.append(_edge("has_metric", subject, metric, ctx, gap, 0.75))
            cue = _best_cue(gap, cue_list)
            if cue is None:
                continue
            rel, weight, cue_start, cue_text = cue
            if rel == "has_metric":
                continue
            if UNASSERTED.search(gap):
                continue
            if rel == "outperforms":
                # 只有两种情况允许"优于"：明确的优劣词，或方向已知的指标。
                # 未知方向的指标把比较降级为 compares_with，不猜方向。
                explicit = bool(EXPLICIT_BETTER.search(gap))
                directional = any(m["type"] == "Metric" and (m["canonical"] or "").lower() in DIRECTION for m in local)
                if not explicit and not directional:
                    rel = "compares_with"
                    weight = 0.6
                if not _comparable(a, b):
                    _log_skip("outperforms_not_comparable", rel, a, b, ctx)
                    continue
            comparison, previous = None, None
            if rel == "compares_with":
                prior = ctx["para"].get("text", "")[:ctx["s_start"]]
                comparison, previous = _value_comparison(sentence, a, b, ctx["s_start"], prior)
                if comparison is None:
                    _log_skip("compares_with_not_comparable", rel, a, b, ctx)
                    continue
                cue_start = comparison.start()
                cue_text = comparison.group()
            resolved = _resolve(rel, a, b)
            if not resolved:
                _log_skip("type_incompatible", rel, a, b, ctx)
            for subj, obj in resolved:
                before_cue = gap[:cue_start]
                after_cue = gap[cue_start + len(cue_text):]
                if rel in ("uses", "regulates", "interacts_with", "associated_with", "supports"):
                    coordinated = rel == "regulates" and re.fullmatch(
                        r"\s+(?:enhances?|increases?|reduces?|improves?)\s+(?:[\w-]+\s+){0,3}[\w-]+,\s*",
                        before_cue, re.I)
                    if subj is not a or not _predicate_bridge("" if coordinated else before_cue, after_cue):
                        continue
                if rel == "outperforms":
                    if not re.fullmatch(r"\s*(?:the\s+)?", after_cue, re.I):
                        continue
                    if rel == "outperforms" and not _predicate_bridge(before_cue, after_cue):
                        continue
                if rel in ("compares_with", "outperforms", "regulates") and (
                        CELL_CONFIG.search(str(subj.get("canonical") or ""))
                        or CELL_CONFIG.search(str(obj.get("canonical") or ""))):
                    _log_skip("cell_config_not_comparable", rel, subj, obj, ctx)
                    continue
                if rel == "regulates" and not _regulates_subject_ok(subj):
                    _log_skip("regulates_subject_not_factor", rel, subj, obj, ctx)
                    continue
                # regulates 只能指向被影响的结果，不能把影响因素或普通材料当客体
                if rel == "regulates" and not _regulates_object_ok(obj, subj):
                    _log_skip("regulates_object_not_result", rel, subj, obj, ctx)
                    continue
                # "Replacing graphite with lithium metal could increase energy density"：
                # 替换对象不是调控因素，且 modal "could" 表示方向未定，不建 regulates。
                if (rel == "regulates" and obj.get("type") == "Metric"
                        and REPLACEMENT.search(ctx["sentence"])):
                    _log_skip("replacement_not_regulation", rel, subj, obj, ctx)
                    continue
                # uses 的主体必须是**过程/方法**；材料、样品、试剂、设备都不"使用"东西。
                if rel == "uses":
                    if subj.get("type") not in ("Method", "Paper", "Task"):
                        _log_skip("uses_subject_not_process", rel, subj, obj, ctx)
                        continue
                    if obj.get("type") not in ("Method", "Equipment", "Material"):
                        _log_skip("uses_object_role", rel, subj, obj, ctx)
                        continue
                    # Material 客体：必须是介词宾语（紧跟 with/using/via 之后）。
                    # 碳源、还原剂、沉淀剂、催化剂、耗材都合法；但不接受句中更远处
                    # 被别的动词支配的材料/产物。
                    if obj.get("type") == "Material":
                        if not (PREP_CUE.match(cue_text) or re.fullmatch(r"uses?|used|employ\w*", cue_text, re.I)):
                            _log_skip("material_object_needs_preposition", rel, subj, obj, ctx)
                            continue
                        after = obj["start"] - (ctx["s_start"] + cue_start + len(cue_text))
                        if not (0 <= after <= 60):
                            _log_skip("uses_object_not_governed_by_cue", rel, subj, obj, ctx)
                            continue
                    # 设备客体：方法使用仪器合法（XRD characterization → diffractometer）；
                    # 但"X was analyzed by diffractometer"里的 X 是被表征对象，
                    # 只有表征类方法本身才能作为仪器使用的主体。
                    if (obj.get("type") == "Equipment"
                            and CHARACTERIZATION_CUE.search(gap)
                            and not CHARACTERIZATION_SUBJECT.search(
                                str(subj.get("canonical") or ""))):
                        _log_skip("passive_characterization_instrument", rel, subj, obj, ctx)
                        continue
                # role_guard: a method cannot use another method (model application is
                # reported as supports/compares_with, not as `uses`).
                if (rel == "uses" and obj.get("type") == "Method"
                        and not re.fullmatch(r"uses?|used|employ\w*", cue_text, re.I)):
                    _log_skip("method_uses_method", rel, subj, obj, ctx)
                    continue
                # circular_support_guard: reject only when the conclusion adds
                # nothing beyond restating the technique ("... consistent with the
                # AFM observations", "Raman spectroscopy supports these findings").
                # A method name inside an independent conclusion is fine.
                if rel == "supports" and obj["type"] == "Claim":
                    claim_text = (obj.get("canonical") or "").lower()
                    # 指标自述自己不是证据："greater surface area ... indicating ...
                    # surface area increased"。这与"方法名出现在结论里"是两回事，
                    # 指标规则保留，方法名规则只拒真正复述。
                    if (subj.get("type") == "Metric"
                            and (subj.get("surface") or "").lower() in claim_text):
                        _log_skip("metric_self_support", rel, subj, obj, ctx)
                        continue
                    if _circular_support(obj.get("canonical") or "",
                                         str(subj.get("canonical") or ""),
                                         str(subj.get("surface") or "")):
                        _log_skip("circular_support", rel, subj, obj, ctx)
                        continue
                if rel == "outperforms" and not EXPLICIT_BETTER.search(gap):
                    # Direction comes from the metric, not from the word "higher":
                    # "higher RMSE" is worse, "higher capacity" is better.
                    metric = next((m for m in local if m["type"] == "Metric"
                                   and (m["canonical"] or "").lower() in DIRECTION), None)
                    if metric:
                        better = DIRECTION[(metric["canonical"] or "").lower()]
                        says_higher = bool(re.search(r"\b(?:higher|greater|increas\w*)\b", gap, re.I))
                        worse = ((better == "lower" and says_higher)
                                 or (better == "higher" and not says_higher))
                        if worse:
                            subj, obj = obj, subj
                edge = _edge(rel, subj, obj, ctx, gap, weight)
                if comparison is not None:
                    edge["cue"] = cue_text
                    if previous is not None:
                        edge["start"] = previous
                    if previous is not None or not _predicate_bridge(before_cue, after_cue):
                        edge["evidence_strength"] = "supported"
                out.append(edge)
    return out


def _comparable(a, b):
    """Same kind on both sides: specimen/specimen, material/material, model/model."""
    return a["type"] == b["type"] and a["type"] in ("Sample", "Material", "Method")


def _compatible_values(left, right, shared_measure):
    # Units within each listed family differ only by scale or notation.
    families = (
        {"mV", "V"}, {"nm", "µm", "mm", "cm"}, {"mg", "g"},
        {"Pa", "kPa", "MPa", "GPa"}, {"S/cm", "mS/cm", "µS/cm"},
        {"h", "hour", "hours"}, {"cycle", "cycles"},
    )

    def unit(value):
        return (re.sub(r"\s+", "", value["unit"] or "").replace("μ", "µ")
                .replace("℃", "°C").replace("−", "-").replace("g-1", "/g").replace("cm-1", "/cm"))

    if not left or not right:
        return False
    a, b = unit(left), unit(right)
    if not a or not b:
        return len(shared_measure) == 1
    return a == b or any({a, b} <= family for family in families)


def _measure_names(text):
    return {re.sub(r"\s+", "", m.group().lower()).removesuffix("ratios").removesuffix("ratio")
            or "ratio" for m in _SHARED_MEASURE.finditer(text)}


def _adjacent_comparison_value(text):
    """Find a measurement attached to the name, skipping labels and punctuation."""
    match = _COMPARISON_VALUE.search(text)
    if not match:
        return None
    prefix = text[:match.start()]
    if re.search(r"\b(?:at|after|under|using|in|during|pH|rate of)\b", prefix, re.I):
        return None
    if len(prefix) > 45 or re.search(r"[,;:!?]", prefix.strip(" \t:")):
        return None
    prefix = _SHARED_MEASURE.sub("", prefix)
    if not re.fullmatch(
            r"[\s(:：=~∼≈]*(?:(?:was|were|is|are|has|had|a|an|the|showed|reached|gave|exhibited|"
            r"delivered|measured|recorded|with|of|approximately|about)\s+|[的为约]\s*)*",
            prefix, re.I):
        return None
    return match


def _value_comparison(sentence, a, b, start, prior):
    """Require a comparison operator and measurements tied to both operands."""
    if not _comparable(a, b) or a["end"] > b["start"]:
        return None, None
    a_start, a_end = a["start"] - start, a["end"] - start
    b_start, b_end = b["start"] - start, b["end"] - start
    bridge = sentence[a_end:b_start]
    cue = COMPARISON_CUE.search(bridge)
    if not cue or _COMPARE_PREPARATION.search(bridge) or UNASSERTED.search(bridge):
        return None, None
    left_text = bridge[:cue.start()]
    right_bridge = bridge[cue.end():]
    right_text = sentence[b_end:]
    left = _adjacent_comparison_value(left_text)
    if left and not re.fullmatch(r"[\s),，]*(?:(?:higher|lower|greater|less)\s*)?",
                                 left_text[left.end():], re.I):
        left = None
    right = _adjacent_comparison_value(right_text)
    # A percentage in parentheses can be a recipe. A following production
    # predicate makes it a preparation clause even if it contains "vs".
    right_tail = right_text[right.end():] if right else right_text
    if _COMPARE_PREPARATION.match(re.sub(
            r"^[\s),，]*(?:(?:was|were|is|are|been|both|then|also)\s+)*", "", right_tail, flags=re.I)):
        return None, None
    left_measure = _measure_names(left_text[:left.start()] if left else left_text)
    right_measure = _measure_names(right_text[:right.start()]) if right else set()
    before_pair = re.split(r"[;。！？；]", sentence[:a_start])[-1]
    measure = _measure_names(before_pair)
    left_context_measure = left_measure or measure
    if left_context_measure and right_measure and left_context_measure.isdisjoint(right_measure):
        return None, None
    # A second value may precede its label ("vs 90% for B"). Require it
    # immediately after the operator so experimental settings cannot supply it.
    if right_bridge.strip() and not re.fullmatch(r"\s*(?:the\s+)?", right_bridge, re.I):
        reported = _REPORTED_FOR.fullmatch(right_bridge.lstrip())
        if not reported:
            return None, None
        right = reported
    if left or right:
        shared_measure = left_context_measure or right_measure
        # Unlabelled percentages may describe formulation rather than a measurement.
        if left and right and not shared_measure and left["unit"] == right["unit"] == "%":
            return None, None
        return (cue, None) if _compatible_values(left, right, shared_measure) else (None, None)

    # A following comparison can refer to the immediately preceding paired
    # measurement, provided its measure is named again in the comparison.
    if len(measure) != 1:
        return None, None
    spans = split_sentences(prior)
    if not spans:
        return None, None
    prev_start, prev_end = spans[-1]
    previous = prior[prev_start:prev_end]
    if _measure_names(previous) != measure or _COMPARE_PREPARATION.search(previous):
        return None, None
    values = []
    for form in (sentence[a_start:a_end], sentence[b_start:b_end]):
        word = r"[A-Za-z0-9_]" if form.isascii() else r"\w"
        names = list(re.finditer(rf"(?<!{word}){re.escape(form)}(?!{word})", previous, re.I))
        values.append(_REPORTED_FOR.search(previous[:names[0].start()]) if len(names) == 1 else None)
    return (cue, prev_start) if _compatible_values(*values, measure) else (None, None)


def _predicate_bridge(before, after):
    """Allow grammatical modifiers without jumping over another argument."""
    left = re.fullmatch(
        r"\s*(?:\([^)]*\)\s*)?(?:(?:\w+ly|also|has|have|had|is|are|was|were|been)\s+)*",
        before, re.I)
    right = re.fullmatch(r"\s*(?:(?:the|a|an|its|their|intrinsic|initial|electronic|"
                         r"electrochemical|significantly|slightly)\s+)*", after, re.I)
    return bool(left and right)


def _regulates_subject_ok(subj):
    """The controlling factor of an influence predicate, not any nearby noun.

    "temperature", "VIPS content", "addition of VIPS", "increasing cross-link
    density" are factors; a coordinate result ("segmental motion") or a plain
    material ("polymer") is not.
    """
    name = (subj.get("canonical") or "").lower()
    if subj.get("type") == "Method":
        return True
    return bool(re.search(r"(content|concentration|temperature|ratio|ph\b|addition|"
                          r"incorporation|doping|coating|loading|density|composition)", name))


def _regulates_object_ok(obj, subj):
    """Regulated object must be an affected result; factor-vs-factor is the C1 error.

    A *process* may regulate pH/temperature (so factors are allowed as objects when
    the subject is a process), but two factors cannot regulate each other.
    """
    name = (obj.get("canonical") or "").lower()
    if obj["type"] == "Metric":
        if FACTOR_LIKE.search(name) and subj.get("type") == "Metric":
            return False
        return True
    return obj["type"] == "Method" or any(key in name for key in RESULT_OBJECTS)


def _best_cue(gap, cue_list):
    best = None
    for pattern, rel, weight in cue_list:
        for match in pattern.finditer(gap):
            score = (weight, match.start() if rel == "regulates" else -match.start())
            if best is None or score > best[0]:
                best = (score, rel, weight, match.start(), match.group(0))
    return (best[1], best[2], best[3], best[4]) if best else None


def _resolve(rel, a, b):
    spec = REL_TYPES[rel]
    subject_types, object_types = spec["subject"], spec["object"]

    def ok(subj, obj):
        return subj["type"] in subject_types and obj["type"] in object_types

    if ok(a, b) and a["canonical"] != b["canonical"]:
        return [(a, b)]
    if ok(b, a) and a["canonical"] != b["canonical"]:
        return [(b, a)]
    if rel == "has_metric":
        # "the discharge capacity of LFP reached 150 mAh/g"
        if a["type"] == "Metric" and b["type"] in subject_types:
            return [(b, a)]
        if b["type"] == "Metric" and a["type"] in subject_types:
            return [(a, b)]
    return []


def _supports(local, ctx):
    out = []
    claims = [m for m in local if m["type"] == "Claim"]
    if not claims:
        return out
    # "This work demonstrates ..." is the claim itself; nothing in that sentence
    # is evidence for the claim, so no support edge may be drawn from it
    if re.match(r"\s*(?:this|the present)\s+(?:work|study|paper|review)\b", ctx["sentence"], re.I):
        return out
    claim = claims[0]
    sentence, start = ctx["sentence"], ctx["s_start"]
    for chosen in local:
        if chosen["type"] not in ("Metric", "Method"):
            continue
        left = sentence[:chosen["start"] - start]
        right = sentence[chosen["end"] - start:]
        # The technique must be named as evidence for the conclusion, or
        # explicitly measure the preceding observation.
        corroborates = re.search(r"\bconsistent with\s+(?:the\s+)?$", left, re.I)
        measured = re.search(r"\b(?:measured|obtained|observed)\s+(?:with|by|using)\s+$", left, re.I)
        cue = re.match(r"\s*(?:\([^)]*\)\s*)?,\s*(?:suggesting|indicating|confirming)\b",
                       right, re.I)
        if not (corroborates or measured and cue):
            continue
        if chosen["type"] == "Metric" and chosen["surface"].lower() in claim["canonical"].lower():
            continue
        rel = _edge("supports", chosen, claim, ctx, (corroborates or cue).group(), 0.7)
        rel["evidence_strength"] = "supported"
        out.append(rel)
        break
    return out


SUPPORT_STOPWORDS = {
    "the", "and", "with", "were", "was", "are", "is", "that", "this", "these",
    "findings", "finding", "observations", "observation", "results", "result",
    "data", "supports", "support", "supported", "consistent", "using", "used",
    "for", "from", "their", "also", "such", "which", "have", "has", "been",
}


def _circular_support(claim_text, canonical, surface):
    """True only when the conclusion restates the technique instead of concluding.

    Legit:  "XRD reveals an olivine structure without detectable impurity phases."
    Circular: "... consistent with the AFM observations" / "Raman spectroscopy
    supports these findings" -- the claim carries no independent proposition.
    """
    text = (claim_text or "").lower()
    names = [n.lower() for n in (canonical, surface) if n]
    if not any(n in text for n in names):
        return False
    joined = "|".join(re.escape(n) for n in names)
    if re.search(r"consistent with\s+(the\s+)?(%s\s+)?(observations?|analyses|results|"
                 r"findings|data)" % joined, text):
        return True
    stripped = text
    for name in names:
        stripped = stripped.replace(name, " ")
    words = [w for w in re.findall(r"[a-z]{3,}", stripped) if w not in SUPPORT_STOPWORDS]
    return len(words) <= 3


def _acronym(label):
    """'atomic force microscopy' -> 'afm'; single-word labels have no acronym."""
    words = re.findall(r"[A-Za-z]+", label or "")
    if len(words) < 2:
        return ""
    return "".join(w[0] for w in words).lower()


PRODUCTION_VERB = re.compile(
    r"\b(?:was|were|is|are|has been|have been)?\s*"
    r"(prepared|synthesi[sz]ed|fabricated|produced|obtained|made|formed|deposited|grown|"
    r"applied|coated|annealed|calcined|treated|processed|manufactured|assembled|"
    r"sintered|ground|milled|dried|washed|mixed|dissolved|precipitated|spray-dried|"
    r"lithiated|carboni[sz]ed|preparation|synthesis|fabrication|production|deposition|"
    r"formation|calcination|purification)\b", re.I)


def _product_of_process(sentence, subject, obj, s_start):
    """True when the subject is what the process produced, not who performed it.

    Covers "X was prepared using M", "X is produced through M" and
    "X ... an ex situ coating is applied ... through M": the method sits after a
    production verb that takes X as its object.
    """
    a_end = subject["end"] - s_start
    b_start = obj["start"] - s_start
    if not (0 <= a_end < b_start <= len(sentence)):
        return False
    return bool(PRODUCTION_VERB.search(sentence[a_end:b_start]))


NOUN_PREP = re.compile(
    r"(preparation|synthesis|fabrication|production|deposition|formation|growth)\s+of\s+"
    r"(?:[\w\u2010-\u2015-]+\s+){0,3}$", re.I)


def _noun_phrase_product(sentence, subject, s_start):
    """'the preparation of iron phosphate via co-precipitation' -- product, not agent."""
    a = subject["start"] - s_start
    if a < 0:
        return False
    return bool(NOUN_PREP.search(sentence[max(0, a - 40):a]))


def _edge(rel, subj, obj, ctx, gap, weight):
    prefix_end = min(subj["start"], obj["start"]) - ctx["s_start"]
    prefix = ctx["sentence"][:prefix_end]
    weak = bool(PASSIVE.search(gap) or (
        REFERENCE_SUBJECT.match(ctx["sentence"]) and not re.search(r"\bthat\b", prefix, re.I)))
    if rel == "has_metric":
        # In possessive constructions the measurement predicate follows the sample.
        weak = weak or bool(PASSIVE.search(
            ctx["sentence"][max(subj["end"], obj["end"]) - ctx["s_start"]:].split(",", 1)[0]))
    strength = "supported" if weak else "direct"
    return {
        "type": rel,
        "subject": subj,
        "object": obj,
        "source_id": ctx["doc"]["source_id"],
        "paragraph_id": ctx["para"]["paragraph_id"],
        "section": ctx["para"].get("section", ""),
        "sentence_index": ctx["s_idx"],
        "start": ctx["s_start"],
        "end": ctx["s_end"],
        "evidence_strength": strength,
        "attribution": ctx["attribution"],
        "attribution_basis": ctx["attribution_basis"],
        "attribution_source": ctx["attribution_source"],
        "condition": ctx["condition"],
        "polarity": "negative" if NEGATIVE.search(gap) else "positive",
        "cue": gap[:60],
        "confidence": round(weight * (1.0 if strength == "direct" else 0.8), 2),
    }


def _gap(sentence, a, b, s_start):
    a0, a1 = a["start"] - s_start, a["end"] - s_start
    b0, b1 = b["start"] - s_start, b["end"] - s_start
    if a1 <= b0:
        return sentence[a1:b0]
    if b1 <= a0:
        return sentence[b1:a0]
    return ""


def _condition(sentence):
    match = CONDITION.search(sentence)
    return norm_space(match.group(0)) if match else None


def _dedupe(edges):
    seen = {}
    for edge in edges:
        key = (edge["type"], edge["subject"]["canonical"], edge["object"]["canonical"],
               edge["paragraph_id"])
        prev = seen.get(key)
        if prev is None or (is_direct(edge), edge["confidence"]) > (
                is_direct(prev), prev["confidence"]):
            seen[key] = edge
    return list(seen.values())


def _prefer_subjects(edges):
    """One subject per (relation, object, paragraph, subject type).

    The subject type is part of the key so that two specimens characterised by
    the same method both stay in the graph; only a generic Material loses to a
    Sample for the same object.
    """
    best = {}
    for edge in edges:
        key = (edge["type"], edge["object"]["canonical"], edge["paragraph_id"],
               edge["subject"]["type"])
        rank = (not is_direct(edge), PREFERENCE.get(edge["subject"]["type"], 9), -edge["confidence"])
        if key not in best or rank < best[key][0]:
            best[key] = (rank, edge)
    keep = {id(edge) for _rank, edge in best.values()}
    return [e for e in edges if id(e) in keep]


def polarity(text: str) -> int:
    pos = len(POSITIVE.findall(text))
    neg = len(NEGATIVE.findall(text))
    if pos > neg:
        return 1
    if neg > pos:
        return -1
    return 0


def find_cross_paper_conflicts(graph, claim_nodes):
    """Cross-paper contradictions: same metric, opposite direction, contrast cue."""
    out = []
    by_id = {n["id"]: n for n in graph["nodes"]}
    metrics = {n["id"]: n for n in graph["nodes"] if n["type"] == "Metric"}
    claims_by_metric = {}
    for edge in graph["edges"]:
        if edge["type"] != "supports" or not is_direct(edge):
            continue
        subj = by_id.get(edge["subject_id"])
        obj = by_id.get(edge["object_id"])
        if not subj or not obj or obj["type"] != "Claim" or subj["type"] != "Metric":
            continue
        claims_by_metric.setdefault(subj["id"], {}).setdefault(edge["source_id"], []).append(obj)

    for metric_id, per_source in claims_by_metric.items():
        if len(per_source) < 2:
            continue
        sources = sorted(per_source)[:2]
        for a in per_source[sources[0]]:
            for b in per_source[sources[1]]:
                pa, pb = polarity(a["canonical"]), polarity(b["canonical"])
                if pa == 0 or pb == 0 or pa == pb:
                    continue
                contrast = CONTRAST_CUE.search(a["canonical"]) or CONTRAST_CUE.search(b["canonical"])
                if not contrast:
                    continue
                out.append({
                    "type": "contradicts",
                    "subject": a,
                    "object": b,
                    "metric": metrics[metric_id]["canonical"],
                    "derivation": "cross_paper_polarity_conflict",
                    "evidence_strength": "supported",
                    "confidence": 0.6,
                    "contrast_cue": contrast.group(0),
                })
    return out




