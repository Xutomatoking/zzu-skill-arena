"""Select verbatim note excerpts from a prepared paper when no draft exists."""

import re

from fallback_notes import build_chapters, is_heading_row, sentence_spans
from note_fields import FIELDS


RULES = {
    "问题": (r"\b(?:research question|(?:the |our )?(?:aim|objective|purpose) of (?:this|the) study|"
             r"(?:our|the) (?:aim|objective|purpose) (?:was|is) to|"
             r"we (?:aim(?:ed)? to|sought to|propos(?:e|ed)|investigat(?:e|ed)|examin(?:e|ed)|ask(?:ed) whether))\b|[?？]|"
             r"(?:本文|本研究|我们)(?:的目的|的目标|旨在|拟探讨|探讨了|研究了|考察了|检验了)"),
    "方法": (r"\b(?:we (?:used|prepared|measured|trained|applied|employed|conducted|performed|adopted)|"
             r"(?:was|were) (?:measured|analy[sz]ed|conducted|prepared|synthesi[sz]ed|evaluated) (?:with|using|via|by)|"
             r"this study (?:used|employed|follows))\b|"
             r"(?:本文|本研究|我们)(?:采用|使用|实施)|采用.{1,40}(?:方法|模型|算法|设计)"),
    "数据": (r"\b(?:(?:data|samples|participants|records) (?:were|was) (?:collected|obtained|recruited|drawn|sourced)|"
             r"(?:dataset|sample) (?:consist(?:s|ed) of|included|comprised)|sample size (?:was|of)|"
             r"(?:included|enrolled|recruited) \d[\d,]* (?:samples|participants|patients|subjects)|"
             r"(?:tests?|measurements?|experiments?)\b.{0,65}\b(?:repeated|replicates?))\b|"
             r"\b(?:datasets?|samples)\b|\bn\s*=\s*\d|"
             r"(?:数据|样本)(?:集)?(?:来自|来源于|取自|包括|包含)|样本量(?:为|是|\s*[：:])|"
             r"(?:纳入|招募|记录|采集|收集)了?\s*[\d一二三四五六七八九十百千]+\s*(?:名|例|次测量|条|份|个样本)"),
    "结论": (r"\b(?:(?:our|these|the) (?:results|findings) (?:show(?:ed)?|suggest(?:ed)?|demonstrat(?:e|ed)|indicat(?:e|ed))|"
             r"in conclusion|we conclude(?:d)? that|this study (?:shows|demonstrates))\b|"
             r"(?:结果|研究|实验)(?:均)?(?:表明|显示|发现)|(?:综上所述|我们得出|本研究发现)"),
    "局限": (r"\b(?:(?:this|our|the) study (?:is|was) limited (?:by|to)|"
             r"(?:this|our|the) study (?:did not|does not|could not) (?:assess|evaluate|examine|include|measure|address)|"
             r"limitations? of (?:this|our) (?:study|work|analysis)|(?:main|major|key) limitation (?:is|was)|cannot be generali[sz]ed|"
             r"(?:the|our) (?:analysis|estimation) (?:is|was) (?:completely |solely )?based on\b.{0,120}\bassumes?|"
             r"(?:has|have) not been fully (?:incorporated|accounted for)|"
             r"(?:industrial-scale|external|independent) validation is (?:necessary|required)|"
             r"(?:this|our|the) (?:study|analysis|work) (?:has|had|faces?) (?:\w+ )?limitations?|"
             r"future work|(?:we|this study) only|only (?:one|a single|\d+ [a-z]+)\b.{0,70}\b(?:included|tested|studied|available))\b|"
             r"(?:本文|本研究|我们)(?:的局限|.{0,8}受限于|未能|尚未)|"
             r"(?:主要局限|研究局限|局限性)(?:在于|是)|(?:无法|不能)推广"),
    "可复用点": (r"\b(?:(?:code|data(?:set)?|protocol|scripts?|implementation) (?:is|are|was|were) "
                r"(?:publicly |freely )?available (?:at|from|in|on|upon request)|"
                r"(?:was|were)\b.{0,35}\b(?:incubated|heated|calcined|centrifuged|trained|dried) at \d)|"
                r"(?:代码|数据集?|脚本|实验方案)(?:可在|可从|公开于|已公开|可供下载|可按需获取)|"
                r"在\s*\d+\s*(?:℃|°C|rpm).{0,20}(?:处理|加热|培养|干燥|离心)"),
    "主要发现": (r"\b(?:results? (?:show\w*|indicate\w*|demonstrat\w*)|we (?:find|found)|"
                 r"increas(?:e[ds]?|ing)|decreas(?:e[ds]?|ing))\b|(?:结果|实验)(?:表明|显示|发现)|"
                 r"(?:提高|增加|降低|减少)了?\s*\d"),
    "数据来源": (r"\b(?:datasets?|n\s*=\s*\d|samples? (?:were|was) (?:collected|obtained|drawn|sourced)|"
                 r"\d+\s+samples\b|(?:two|three|four|five|six|seven|eight|nine|ten) (?:\w+ )?samples)\b|"
                 r"数据集|样本(?:量|来源|来自|取自|共|包括|包含)"),
}
RULES = {
    field: re.compile(rf"^(?:研究)?{field}(?:性)?\s*[：:]\s*\S|{pattern}", re.IGNORECASE)
    for field, pattern in RULES.items()
}

SECTION_RULES = {
    "问题": (r"^(?:abstract|introduction|objectives?|research questions?|摘要|引言|绪论|研究目的|研究问题)\b",
             r"\b(?:this study|in this work|herein)\b.{0,120}\b(?:present|explore|investigate|examine|evaluat|demonstrat)"),
    "方法": (r"^(?:materials and methods|methods?|methodology|experimental|实验|材料与方法|研究方法)",
             r"\b(?:was|were) (?:used|added|mixed|set|controlled|collected|dried|treated|recorded)\b|"
             r"采用|使用|测量|控制|制备|处理|记录"),
    "数据": (r"^(?:data(?:set)?s?|sample|participants|materials|experimental|数据|样本|受试者|实验|材料)",
             r"\b(?:data(?:set)?s?|samples?|participants)\b.{0,100}\b(?:collected|obtained|included|comprised|recruited|"
             r"n\s*=\s*\d)|(?:数据|样本|受试者).{0,30}(?:共|选自|取自|采集|收集|记录)"),
    "结论": (r"^(?:conclusions?|结论|总结)$",
             r"\b(?:show\w*|demonstrat\w*|achiev\w*|indicat\w*|suggest\w*|result\w* in|"
             r"improv\w*|provid\w*|exhibit\w*|offer\w*)\b|表明|显示|达到|实现|提高|降低|发现"),
    "局限": (r"^(?:(?:study )?limitations?|(?:研究)?局限(?:性)?)(?:$|\b|与)",
             r"\b(?:limited|small|could not|did not|cannot|may not|restricted|only|bias)\b|"
             r"受限|不足|仅|偏倚|未能|无法|尚未|限制"),
    "可复用点": (r"^(?:materials and methods|methods?|methodology|experimental|实验|材料与方法|研究方法)",
                r"\b(?:was|were)\b.{0,110}(?:\d\s*(?:°\s*[CF]|h(?:ours?)?|min(?:utes?)?|mg|mL|rpm)\b|\d\s*%|"
                r"\b(?:ratio|pH)\s+(?:of\s+)?\d)|(?:温度|转速|时长|pH|质量比|浓度)(?:为|设为|控制在)\s*\d"),
    "主要发现": (r"^(?:results?|discussion|conclusions?|结果|讨论|结论)", r"(?!)"),
    "数据来源": (r"^(?:data(?:set)?s?|sample|participants|methods?|数据|样本|方法)", r"(?!)"),
}
SECTION_RULES = {
    field: (re.compile(section, re.IGNORECASE), re.compile(body, re.IGNORECASE))
    for field, (section, body) in SECTION_RULES.items()
}

HEADING_PREFIX = re.compile(r"^(?:#+\s*|\d+(?:\.\d+)*(?:[.、)]?\s+|[、)]))")
BACK_MATTER = re.compile(
    r"^(?:references?|bibliography|acknowledgements?|acknowledgments?|conflicts? of interest|author contributions?|"
    r"supplementary materials?)\b|^(?:参考文献|致谢|利益冲突|作者贡献)", re.IGNORECASE
)
LIMITATION_HINT = re.compile(r"\b(?:limitations?|only)\b|局限(?:性)?|仅限", re.IGNORECASE)
GROUP_PATTERNS = (
    re.compile(r"\b(?:control|placebo|treatment|intervention|experimental|untreated|treated|sham) (?:group|arm)\b|"
               r"\b(?:group|arm) [A-D1-9]\b|对照组|控制组|安慰剂组|治疗组|干预组|实验组|试验组|[甲乙丙丁ABCD]组",
               re.IGNORECASE),
    re.compile(r"\bpH\s*\d+(?:\.\d+)?(?:,\s*\d+(?:\.\d+)?)*(?:,?\s+and\s+\d+(?:\.\d+)?)?",
               re.IGNORECASE),
)
GROUP_RESULT = re.compile(
    r"\b(?:show\w*|exhibit\w*|deliver\w*|reach\w*|outperform\w*|higher|lower|difference|"
    r"increas\w*|decreas\w*)\b|高于|低于|优于|达到|显示|提高|降低|差异", re.IGNORECASE
)
GROUP_METRIC = re.compile(
    r"\d\s*(?:%|mAh|nm|mg|ml|mmHg|kg|ms|秒|分|例|人)|\bp\s*[=<]\s*0?\.\d+",
    re.IGNORECASE
)
GROUP_CONTRAST = re.compile(r"\b(?:highest|lowest|higher|lower|versus|outperform\w*)\b|高于|低于|优于",
                            re.IGNORECASE)
RESULT_CUE = re.compile(
    r"\b(?:results?\s+(?:show\w*|indicat\w*|demonstrat\w*)|we\s+(?:find|found)|"
    r"observed|increas\w*|decreas\w*|improved|achieved|"
    r"(?:exhibits?|delivers?)\s+(?:the\s+)?(?:highest|lowest|\w+\s+(?:higher|lower)))\b|"
    r"表明|结果显示|提高|降低",
    re.IGNORECASE,
)
BACKGROUND_SECTION = re.compile(
    r"^(?:abstract|introduction|background|related work|literature review)\b|^(?:摘要|引言|绪论|背景|相关工作)",
    re.IGNORECASE,
)


def body_sentences(index):
    for ordinal, row in enumerate(index["paragraphs"]):
        text = row["canonical_text"]
        lineage = row["section"].split(" / ")
        titles = [HEADING_PREFIX.sub("", heading).strip(" .:：") for heading in lineage]
        if (is_heading_row(row) or row.get("locator") or any(BACK_MATTER.match(title) for title in titles)
                or text.startswith(("#", "```")) or text.strip(" .:：") in {lineage[-1].strip(" .:："), titles[-1]}):
            continue
        for start, end, quote in sentence_spans(text):
            yield ordinal, row, titles, start, end, quote


def extract_notes(index):
    """Return up to three distinct slices per field, strongest match first."""
    candidates = {field: [] for field in RULES}
    for ordinal, _, titles, start, end, quote in body_sentences(index):
        for field in candidates:
            section_rule, body_rule = SECTION_RULES[field]
            in_section = any(section_rule.search(title) for title in titles)
            if RULES[field].search(quote):
                rank = 3 + in_section
            elif in_section and body_rule.search(quote):
                rank = 2
            elif field == "局限" and LIMITATION_HINT.search(quote):
                rank = 1
            else:
                continue
            candidates[field].append((rank, ordinal, start, end, quote))

    notes = {}
    for field, matches in candidates.items():
        selected = {}
        for match in sorted(matches, key=lambda m: (-m[0], m[1], m[2])):
            selected.setdefault(match[-1], match)
            if len(selected) == 3:
                break
        notes[field] = [
            (index["paragraphs"][ordinal], start, end, quote)
            for _, ordinal, start, end, quote in selected.values()
        ]
    return notes


def add_main_results(result, index, cite):
    candidates = {}
    for _, row, titles, start, end, quote in body_sentences(index):
        if any(BACKGROUND_SECTION.match(title) for title in titles) or not RESULT_CUE.search(quote):
            continue
        candidates.setdefault(quote, (row, start, end, quote))

    excerpts = []
    ranked = sorted(candidates.values(), key=lambda span: bool(GROUP_METRIC.search(span[-1])), reverse=True)
    for row, start, end, quote in ranked[:2]:
        evidence_id = cite(row, start, end, quote)["evidence_ids"][0]
        excerpts.append({
            "evidence_id": evidence_id, "paragraph_id": row["paragraph_id"],
            "char_start": start, "char_end": end, "quote": quote,
        })
    result["card"]["main_results"] = excerpts or "not_reported"
    result["coverage"]["elements"]["main_results"] = "covered" if excerpts else "missing"


def make_citer(evidence, discovery, source):
    by_span = {(anchor["paragraph_id"], anchor["char_start"], anchor["char_end"]): anchor
               for anchor in evidence if anchor.get("locator_type") == "paragraph"
               and anchor.get("source_id") == source}
    existing_ids = {anchor["evidence_id"] for anchor in evidence}
    serial = len(evidence) + 1

    def cite(row, start, end, quote):
        nonlocal serial
        pid = row["paragraph_id"]
        key = (pid, start, end)
        anchor = by_span.get(key)
        if anchor is None:
            while f"{source}:E{serial}" in existing_ids:
                serial += 1
            anchor = {
                "evidence_id": f"{source}:E{serial}", "source_sha256": discovery["source_sha256"],
                "source_id": source, "locator_type": "paragraph", "pdf_page_index": row["pdf_page_index"],
                "paragraph_id": pid, "char_start": start, "char_end": end, "quote": quote,
            }
            evidence.append(anchor)
            by_span[key] = anchor
            serial += 1
        return {"text": quote, "evidence_ids": [anchor["evidence_id"]]}

    return cite


def internal_groups(index, cite):
    families = [{} for _ in GROUP_PATTERNS]
    comparable_passages = []
    for row in index["paragraphs"]:
        if is_heading_row(row) or row.get("locator") or BACK_MATTER.match(row["section"]):
            continue
        local = [{} for _ in GROUP_PATTERNS]
        for start, end, quote in sentence_spans(row["canonical_text"]):
            span = (row, start, end, quote)
            for pattern, family, passage in zip(GROUP_PATTERNS, families, local):
                for group in dict.fromkeys(match.group() for match in pattern.finditer(quote)):
                    key = group.casefold()
                    record = family.setdefault(key, {"label": group, "identity": span})
                    if RULES["问题"].search(quote):
                        record.setdefault("研究问题", span)
                    for field, output in (("方法", "方法"), ("数据", "数据"), ("局限", "局限")):
                        if RULES[field].search(quote):
                            record.setdefault(output, span)
                    if GROUP_RESULT.search(quote):
                        for matches in (record, passage.setdefault(key, {})):
                            previous = matches.get("主要发现")
                            if previous is None or (GROUP_METRIC.search(quote) and not GROUP_METRIC.search(previous[-1])):
                                matches["主要发现"] = span
        for family, passage in zip(families, local):
            if len(passage) >= 2:
                comparable_passages.append([{**family[key], **item} for key, item in passage.items()])
    if comparable_passages:
        groups = max(comparable_passages, key=lambda records: (
            len(records),
            sum(bool(GROUP_METRIC.search(item["主要发现"][-1])) for item in records),
            sum(bool(GROUP_CONTRAST.search(item["主要发现"][-1])) for item in records),
        ))
    else:
        valid = [[record for record in family.values() if "主要发现" in record] for family in families]
        groups = max(valid, key=len)
    if len(groups) < 2:
        groups = max((list(family.values()) for family in families), key=len)
    if len(groups) < 2:
        return []
    return [
        {"label": group["label"], **{
            key: cite(*span) for key, span in group.items() if key != "label"
        }}
        for group in groups
    ]


def build_rule_draft(case_id, index, discovery, toc, source, title=None):
    excerpts = extract_notes(index)
    evidence = []
    cite = make_citer(evidence, discovery, source)
    toc, sections = build_chapters(index, toc, cite, source)
    entries = {field: [cite(*span) for span in matches] for field, matches in excerpts.items()}

    def missing(field):
        return {"status": "not_reported", "reason": f"规则未抽取到{field}的明确表述。",
                "search_scope": "已解析材料的正文句子"}

    def first_assertion(field):
        if entries[field]:
            return {**entries[field][0], "status": "reported"}
        return {"text": None, **missing(field)}

    methods = [{"item_id": f"M{i}", **entry, "status": "reported"}
               for i, entry in enumerate(entries["方法"], 1)]
    methods_status = {"status": "reported"} if methods else missing("方法")
    main_findings = [{**entry, "status": "reported"} for entry in entries["主要发现"]]
    article = discovery.get("article") or {}
    result = {
        "case_id": case_id, "status": "partial",
        "paper": {"title": article.get("title") or title or discovery["selected_file"],
                  "source_sha256": discovery["source_sha256"]},
        "text_processing": discovery["text_processing"],
        "toc": toc, "sections": sections, "conditions": [], "evidence": evidence,
        "card": {
            "research_question": first_assertion("问题"), "methods": {"items": methods, **methods_status},
            "external_dataset": first_assertion("数据来源"),
            "main_findings": main_findings or [{"text": None, **missing("主要发现")}],
            "findings": [], "conclusions": first_assertion("结论"), "limitations": first_assertion("局限"),
        },
        "study": {"study_id": source}, "comparisons": [],
        "coverage": {"elements": {
            "research_question": "covered" if entries["问题"] else "not_reported",
            "main_methods": "covered" if methods else "not_reported",
            "main_results": "covered" if main_findings else "not_reported",
            "conclusions": "covered" if entries["结论"] else "not_reported",
            "author_limitations": "covered" if entries["局限"] else "not_reported",
        }},
        "uncertainty": {},
        "note_fields": {source: {field: entries[field] for field in FIELDS}},
    }
    try:
        add_main_results(result, index, cite)
    except Exception:
        pass
    return result

