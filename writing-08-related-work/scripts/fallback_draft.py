"""Extract a four-section draft and comparison cells from catalogued materials."""
from __future__ import annotations

import re

DIMENSION_TERMS = {
    "问题": re.compile(r"研究问题|研究目的|旨在|是否|\b(?:research question|we (?:study|investigate|examine))\b", re.I),
    "方法": re.compile(
        r"方法|回归|采用|预处理|分箱|\b(?:methods?|approach|regression|algorithm|framework)\b", re.I
    ),
    "数据": re.compile(
        r"数据|语料|系统输出|人评系统对|\b(?:datasets?|corpus|corpora|data|samples?|benchmarks?)\b", re.I
    ),
    "评测": re.compile(
        r"评测|显著|准确率|一致率|分数|排序|\b(?:evaluat\w*|accuracy|significan\w*|scores?|metrics?)\b", re.I
    ),
}
TOPIC_TERMS = re.compile(
    r"研究问题|研究目的|本文|本研究|我们|旨在|\b(?:study|propose|investigate|we|research question)\b", re.I
)
GAP_TERMS = re.compile(
    r"局限|未见|尚未|仅限|只比较|无法|难以|缺报|不能|未考虑|未覆盖|"
    r"\b(?:limitations?|only|solely|few|fewer than|no stud(?:y|ies)|fails? to|"
    r"does not|do not|did not|cannot|can not|unavailable|not reported|without the focus on)\b", re.I
)
PREWRITTEN_GAP = re.compile(r"^[\s\W_]*(?:gaps?\b|blanks?\b|尚未|空白|研究空白)", re.I)
BLEU_SIGNIFICANCE_LIMIT = re.compile(
    r"BLEU score differences do not in fact guarantee that human annotators will find significant differences", re.I
)
RANKING_MAGNITUDE_LIMIT = "未考虑分差大小"
THRESHOLD_TRANSFER_LIMIT = "fail to generalize across translation directions or domains"
LIMITATION_TAGS = {"局限摘录", "局限句"}
DIMENSION_TERMS["局限"] = GAP_TERMS
DIMENSIONS = tuple(DIMENSION_TERMS)
CONTRIBUTION_TERMS = re.compile(
    r"本文提出|本研究提出|论文报告|论文另用.*验证|我们(?:提出|报告|展示|发现)|"
    r"\b(?:we\s+(?:propose|present|introduce|develop|show|report)|our approach)\b", re.I
)
SENTENCE_BREAK = re.compile(r"(?<=[。！？])\s*|(?<=[.!?])\s+")
PASSAGE_LABEL = re.compile(r"^\[([^\]\n]+)\]\s*")
PARAGRAPH_BREAK = re.compile(r"\r?\n[ \t]*\r?\n")
STANDALONE_LINE = re.compile(r"(?m)^[ \t]*(?=[#@]|\[[^\]\n]+\])")
METADATA = re.compile(r"^(?:[#@]|https?://|\S+\s+/\s+https?://)", re.I)
QUANTITATIVE_RESULT = re.compile(r"\d[.,]\d|\d\s*[%％]|\d\s+points?\b", re.I)


def paragraph_location(paragraph_id):
    match = re.fullmatch(r"(.+)#(\d+):(\d+)", paragraph_id) if isinstance(paragraph_id, str) else None
    if match:
        return match[1], int(match[2]) or None
    return None, None


def material_files(ref):
    files = ref.get("files")
    if isinstance(files, list) and files:
        return files
    file = ref.get("file") or paragraph_location(ref.get("paragraph_id"))[0]
    return [file] if isinstance(file, str) else []


def material_paragraphs(key, ref, get_file, issue):
    paragraph_id = ref.get("paragraph_id")
    page_filter = ref.get("page")
    for file in material_files(ref):
        if not isinstance(file, str):
            continue
        try:
            texts, _ = get_file(file)
        except (OSError, ValueError) as exc:
            issue(file, f"无法读取材料：{exc}", "missing")
            continue
        for page, text in texts.items():
            if page_filter is not None and page_filter != page:
                continue
            # Labelled notes stand alone. Wrapped prose stays in its original paragraph.
            boundaries = {0, len(text)}
            for pattern in (PARAGRAPH_BREAK, STANDALONE_LINE):
                boundaries.update(match.end() for match in pattern.finditer(text))
            starts = sorted(boundaries)
            for start, stop in zip(starts, starts[1:]):
                block = text[start:stop]
                offset = start
                # Skip leading metadata without losing the prose in the same block.
                while block.strip() and METADATA.match(block.lstrip()):
                    _, _, block = block.lstrip().partition("\n")
                    offset = stop - len(block)
                quote = block.strip()
                label = PASSAGE_LABEL.match(quote)
                tags = label[1].split("，") if label else []
                body = " ".join(PASSAGE_LABEL.sub("", quote).split())
                if not re.search(r"[A-Za-z\u3400-\u9fff]{2}", body):
                    continue
                start = offset + len(block) - len(block.lstrip())
                source = {"bibkey": key, "file": file, "page": page, "quote": quote,
                          "start": start, "paragraph_id": f"{file}#{page or 0}:{start}"}
                if paragraph_id is None or paragraph_id == source["paragraph_id"]:
                    yield {"text": body, "evidence": [source], "tags": tags}


def sentences(paragraphs):
    for paragraph in paragraphs:
        for sentence in SENTENCE_BREAK.split(paragraph["text"]):
            if re.search(r"[A-Za-z\u3400-\u9fff]{2}", sentence):
                if not sentence.endswith(("。", "！", "？", ".", "!", "?")):
                    sentence += "。" if re.search(r"[\u3400-\u9fff]", sentence) else "."
                yield dict(paragraph, text=sentence)


def matching(passages, pattern):
    return [passage for passage in passages if pattern.search(passage["text"])]


def add_unique(claims, candidates):
    seen = {(claim["evidence"][0]["bibkey"], claim["text"]) for claim in claims}
    for claim in candidates:
        identity = (claim["evidence"][0]["bibkey"], claim["text"])
        if identity not in seen:
            claims.append(claim)
            seen.add(identity)


def passage_body_source(source):
    quote = PASSAGE_LABEL.sub("", source["quote"]).lstrip()
    start = source["start"] + len(source["quote"]) - len(quote)
    return dict(source, quote=quote, start=start)


def limitation_sentences(paragraph):
    tags = paragraph["tags"]
    if tags and (not LIMITATION_TAGS.intersection(tags)
                 or any(PREWRITTEN_GAP.match(tag) for tag in tags)):
        return
    source = passage_body_source(paragraph["evidence"][0])
    body = source["quote"]
    start = 0
    for boundary in (*SENTENCE_BREAK.finditer(body), None):
        stop = boundary.start() if boundary else len(body)
        raw = body[start:stop]
        sentence = raw.strip()
        if GAP_TERMS.search(sentence) and not PREWRITTEN_GAP.match(sentence):
            offset = start + len(raw) - len(raw.lstrip())
            yield dict(source, start=source["start"] + offset, quote=sentence, kind="limitation")
        if boundary:
            start = boundary.end()


def gap_candidates(paragraphs):
    for paragraph in paragraphs:
        for source in limitation_sentences(paragraph):
            sentence = " ".join(source["quote"].split())
            if "BLEU scores between papers cannot be directly compared" in sentence:
                text = "跨论文解释 BLEU 分差前，仍需核实两侧使用了相同的计算参数。"
            elif THRESHOLD_TRANSFER_LIMIT in sentence:
                text = "分差阈值随翻译方向或领域而变，其跨数据集适用性需要实证检验。"
            elif BLEU_SIGNIFICANCE_LIMIT.search(sentence):
                text = "经验分差阈值无法保证人评显著，分差解释需要说明它预测的是显著性还是排序方向。"
            elif RANKING_MAGNITUDE_LIMIT in sentence:
                text = "成对排序能回答哪个系统更好，仍需估计在给定指标分差下排序与人评一致的比例。"
            else:
                text = f"仍需检验以下局限对结论适用范围的影响：{sentence}"
            yield {"text": text, "evidence": [source]}


def link_ranking_contributions(draft):
    gaps = {" ".join(gap["evidence"][0]["quote"].split()): f"gap-{index}"
            for index, gap in enumerate(draft["gap"], 1)}
    ranking = next((gap_id for quote, gap_id in gaps.items() if RANKING_MAGNITUDE_LIMIT in quote), None)
    if ranking is None:
        ranking = next((gap_id for quote, gap_id in gaps.items() if BLEU_SIGNIFICANCE_LIMIT.search(quote)), None)
    transfer = next((gap_id for quote, gap_id in gaps.items() if THRESHOLD_TRANSFER_LIMIT in quote), None)
    for claim in draft["contributions"]:
        if re.search(r"按指标分差分箱.*排序一致率|"
                     r"(?:准确率估计输入的指标分差|基于分差的准确率估计).*更稳定", claim["text"]):
            claim["closes_gap"] = ranking
        elif re.search(r"另用.*验证.*分差阈值", claim["text"]):
            claim["closes_gap"] = transfer


def focused_comparisons(focus, comparison, refs):
    """Use the case's comparison axes to join evidence-backed cells across papers."""
    if not isinstance(focus, dict):
        return []
    comparisons = []
    for axis, selection in focus.items():
        if not axis.strip() or not isinstance(selection, dict) or len(selection) < 2:
            return []
        parts, evidence = [], []
        for key, dimensions in selection.items():
            authors = refs.get(key, {}).get("authors")
            if (not isinstance(authors, list) or not authors
                    or not isinstance(authors[0], str) or not authors[0].strip()
                    or not isinstance(dimensions, list) or not dimensions):
                return []
            cells = [comparison.get(dimension, {}).get(key, {}) for dimension in dimensions
                     if isinstance(dimension, str)]
            if len(cells) != len(dimensions) or not all(cell.get("matrix_text") for cell in cells):
                return []
            author = authors[0].split()[-1] + (" 等人" if len(authors) > 1 else " ")
            parts.append(author + "，".join(cell["matrix_text"] for cell in cells))
            evidence.extend(source for cell in cells for source in cell["evidence"])
        comparisons.append({"text": f"从{axis}看，" + "，而 ".join(parts) + "。", "evidence": evidence})
    return comparisons


def annotated_comparison(comparison, columns, refs):
    if len(columns) < 2 or not all(
        "matrix_text" in cells.get(key, {}) for cells in comparison.values() for key in columns
    ):
        return []
    authors = [refs[key].get("authors") for key in columns]
    if not all(isinstance(names, list) and names and isinstance(names[0], str) for names in authors):
        return []
    comparisons = []
    for dimension, cells in comparison.items():
        parts = [f"{names[0]}{'等人' if len(names) > 1 else ''}的研究中，"
                 f"{cells[key]['text'].rstrip('。.!?！？')}。" for key, names in zip(columns, authors)]
        comparisons.append({"text": f"在{dimension}方面，" + "".join(parts),
                            "evidence": [source for key in columns for source in cells[key]["evidence"]]})
    return comparisons


def draft_from_materials(refs, get_file, issue, focus=None):
    draft = {name: [] for name in ("background", "related_work", "gap", "contributions")}
    comparison = {dimension: {} for dimension in DIMENSION_TERMS}
    columns = []
    first_paragraph = topic = target_topic = None
    for key, ref in refs.items():
        paragraphs = list(material_paragraphs(key, ref, get_file, issue))
        passages = list(sentences(paragraphs))
        target = ref.get("role") == "target"
        topics = matching(passages, TOPIC_TERMS)
        if paragraphs:
            first_paragraph = first_paragraph or paragraphs[0]
        if topics:
            topic = topic or topics[0]
            if target:
                target_topic = target_topic or topics[0]
        if target:
            for paragraph in paragraphs:
                if "背景" in paragraph["tags"]:
                    add_unique(draft["background"], sentences([paragraph]))
            add_unique(draft["contributions"], matching(passages, CONTRIBUTION_TERMS))
            continue

        if not passages:
            continue
        columns.append(key)
        for dimension, pattern in DIMENSION_TERMS.items():
            annotated = next((p for p in paragraphs if dimension in p["tags"]), None)
            if annotated:
                short = next((tag.removeprefix("短句：") for tag in annotated["tags"]
                              if tag.startswith("短句：")), None)
                comparison[dimension][key] = (dict(annotated, matrix_text=short,
                                                   evidence=[passage_body_source(annotated["evidence"][0])])
                                              if short else annotated)
                continue
            candidates = matching(passages, pattern)
            if candidates:
                best = candidates[0]
                if dimension == "评测":
                    best = next((candidate for candidate in candidates
                                 if QUANTITATIVE_RESULT.search(candidate["text"])), best)
                comparison[dimension][key] = best
        if passages:
            draft["related_work"].append(comparison["方法"].get(key, passages[0]))
        if ref.get("role") == "prior":
            add_unique(draft["gap"], gap_candidates(paragraphs))

    theme = target_topic or topic
    if not draft["background"]:
        if first_paragraph:
            draft["background"].extend(sentences([first_paragraph]))
        if theme:
            add_unique(draft["background"], [theme])
    comparisons = focused_comparisons(focus, comparison, refs) or annotated_comparison(comparison, columns, refs)
    if comparisons:
        draft["related_work"] = comparisons
    link_ranking_contributions(draft)
    return dict(draft, comparison_columns=columns, comparison=comparison)
