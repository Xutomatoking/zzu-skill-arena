"""从已切好的块索引推导三个语义字段：章节 / 表格 / 公式。

设计原则（对应 01 审阅单的三条必改）：
  1. 默认就要有值——不能把"写 answers.json"的责任全推给 agent（评测只有 64 次调用）；
  2. 一切推断都带 `inferred: true` 与 `basis`，不假装人工确认；
  3. 结构不确定时输出"位置 + 原文切片"这种可核验的最小结构，而不是 null。

输出结构对齐 `schema/result.schema.json`：
  - 章节 items 需要 `heading` + `paragraphs`（textRecord：anchor + text）；
  - anchor 需要 `page_index / block_id / quote / char_start / char_end`。
"""
from __future__ import annotations

import re
from collections import defaultdict
from statistics import median

from derive_math import equation_candidates, inline_candidates
from pdfblocks import CAPTION_PREFIX, FIGURE_CAPTION, in_graphic

LEVEL1_PAT = re.compile(
    r"(?:abstract|introduction|background|related work|methods?|materials? and methods?|"
    r"experimental(?: section| (?:methods|procedures|results))?|"
    r"(?:computational|numerical|research) methods?|methodology|"
    r"results?(?: and discussion)?|discussion|conclusions?|"
    r"acknowledg(?:e)?ments?|references?|bibliography|appendix(?: [A-Z])?|"
    r"supplement(?:al|ary) (?:materials?|information)|data availability|author contributions|"
    r"conflict of interest|funding)[：:]?",
    re.I,
)
CN_LEVEL1_PAT = re.compile(r"^\s*(摘要|引言|前言|背景|相关工作|方法|材料与方法|实验|结果|"
                           r"结果与讨论|讨论|结论|致谢|参考文献|附录)\s*[：:、.．]?\s*$")
NUM_PAT = re.compile(r"(\d{1,2}(?:\.\d{1,2}){0,3})([.．、)]?)\s+(.+)")
HEADING_PUNCT = re.compile(r"[.。!！?？;；]")
HEADING_WORD = re.compile(r"[^\W\d_]+(?:[-–][^\W\d_]+)*", re.UNICODE)
NUMBERED_PROSE = re.compile(
    r"^(?:and|or|of|at|in|on|for|to|from|is|are|was|were|can|could|"
    r"we|our|this|these|thus|there|shows?|reveals?)\b", re.I)
BODY_CLAUSE = re.compile(
    r"\b(?:is|are|was|were|can|could|will|would|shows?|reveals?|indicates?|"
    r"suggests?|demonstrates?)\s+[a-z]")
TITLE_CONNECTIVES = {"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to", "with"}
LETTER_PAT = re.compile(r"([A-Z])[.．]\s+(.+)")
RUN_IN = re.compile(r"(?:^|(?<=[.!?。]) )([A-Z][\w–-]*(?: [\w–-]+){0,9})\.\s*[—–]\s*")
SUPPLEMENT = re.compile(r"supplement(?:al|ary) (?:materials?|information)", re.I)

MAX_PARAS_PER_SECTION = 80

REFERENCE_HEADING = re.compile(
    r"(?:\d+(?:\.\d+)*[.、]?\s*)?"
    r"(?:references(?: and notes)?|bibliography|works cited|参考文献|引用文献)[：:.．]?",
    re.I,
)
REFERENCE_MARKER = re.compile(
    r"(?<!\S)(?:\[(?P<bracket>\d+)\]|(?P<dot>\d+)\.)\s+"
    r"(?=[A-Z\u3400-\u9fff])"
)
AUTHOR_YEAR_REFERENCE = re.compile(
    r"^(?:[A-Z][^\d]{0,60}?[,.]\s|[\u3400-\u9fff]{2,10}[，、.．])"
    r".*?\b(?:18|19|20)\d{2}\b"
)
AUTHOR_FOOTNOTE = re.compile(r"^\s*[*∗†‡]")
PANEL_LABEL = re.compile(r"^\([a-z]\)(?:\s|$)", re.I)
REFERENCE_END = re.compile(r"(?:\b(?:18|19|20)\d{2}[)\]]?|arXiv:\d{4}\.\d+(?:v\d+)?|\])\.?$", re.I)


def _non_prose(block, page):
    text = _text(block)
    return (AUTHOR_FOOTNOTE.match(text) or PANEL_LABEL.match(text) or in_graphic(block, page))


def _text(b):
    return (b.get("text") or "").strip()


def _anchor(b, span=None):
    start = b.get("char_start")
    start = 0 if start is None else int(start)
    end = b.get("char_end")
    end = max(start + 1, int(end)) if end is not None else start + max(1, len(_text(b)))
    text = _text(b)
    if span is not None:
        left, right = span
        start, end, text = start + left, start + right, text[left:right]
    return {
        "page_index": int(b.get("page") or 1),
        "block_id": f"{b['source']}:{b['block_id']}" if b.get("source") else b["block_id"],
        "quote": text,
        "char_start": start,
        "char_end": end,
    }


NOT_REPORTED = "not_reported"
ABSTRACT_LABEL = re.compile(r"^(?:abstract\b|摘\s*要)(?:\s*[:：.．—–-]\s*|\s+|$)", re.I)
ABSTRACT_END = re.compile(
    r"^(?:keywords?\b|index terms\b|关键词|PACS\b|(?:1[. ]+|I\.\s*)?"
    r"(?:introduction\b|引言|绪论|前言)|\(\s*dated:)", re.I)
AFFILIATION = re.compile(
    r"\b(?:universit\w*|institute|department|school|college|laborator\w*|centre|center|academy|hochschule)\b"
    r"|大学|学院|研究[所院]|实验室|研究中心", re.I)
AFFILIATION_MARK = re.compile(r"(?<!\S)\[?(\d{1,2})\]?\s*(?=[A-Z\u3400-\u9fff])")
AUTHOR_MARK = re.compile(r"(?:,\s*)?\[?(\d{1,2}(?:\s*,\s*\d{1,2})*)\]?")
AUTHOR_LABEL = re.compile(r"^(?:authors?|作\s*者)\s*[:：]\s*", re.I)
AUTHOR_SEPARATOR = re.compile(r"[,，、;；]|\s+(?:and|&)\s+|和(?=[\u3400-\u9fff])", re.I)
SUPERSCRIPTS = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
NAME_WORD = r"[^\W\d_]+(?:[-’'][^\W\d_]+)*\.?"
PERSON_NAME = re.compile(
    rf"(?:{NAME_WORD}(?:\s+{NAME_WORD}){{1,5}}|[\u3400-\u9fff]{{2,4}})")


def _block_range(blocks, start, end):
    """把拼接后的文本范围切回原始区块锚点。"""
    anchors = []
    offset = 0
    for block in blocks:
        size = len(_text(block))
        left, right = max(0, start - offset), min(size, end - offset)
        if left < right:
            anchors.append(_anchor(block, (left, right)))
        offset += size + 1
    return anchors


def _authors(blocks, affiliations, shared):
    text = " ".join(_text(block) for block in blocks)
    candidates = []
    label = AUTHOR_LABEL.match(text)
    start = label.end() if label else 0
    for mark in AUTHOR_MARK.finditer(text.translate(SUPERSCRIPTS), start):
        keys = re.findall(r"\d+", mark[1])
        units = [affiliations[key] for key in keys] if all(key in affiliations for key in keys) else []
        candidates.append((start, mark.start(), units))
        start = mark.end()
    for separator in AUTHOR_SEPARATOR.finditer(text, start):
        candidates.append((start, separator.start(), shared))
        start = separator.end()
    candidates.append((start, len(text), shared))

    people = []
    for start, end, units in candidates:
        raw = text[start:end]
        prefix = re.match(r"(?:[\s,，、;；*∗†‡]+|\band\b\s*|和(?=[\u3400-\u9fff]))*", raw, re.I)
        name = raw[prefix.end():].rstrip(" *∗†‡")
        if not name:
            continue
        words = name.split()
        if (not PERSON_NAME.fullmatch(name) or AFFILIATION.search(name)
                or (len(words) > 1 and any(
                    not word[0].isupper() and word not in {"de", "del", "da", "van", "von", "der", "al"}
                    for word in words))):
            return []
        left = start + prefix.end()
        people.append((_block_range(blocks, left, left + len(name)),
                       [anchor for unit in units for anchor in unit]))
    return people


def _front_matter(blocks, page):
    width, height = page.get("width", 0), page.get("height", 0)
    front = [block for block in blocks if block.get("bbox")
             and block["bbox"][1] <= height * 0.55]
    if not front:
        return [], [], []
    boundary = next((i for i, b in enumerate(front) if ABSTRACT_LABEL.match(_text(b))
                     or ABSTRACT_END.match(_text(b))), len(front))
    preamble = front[:boundary]
    # 单栏版式也可用首页位置识别。双栏时用 head 区排除分栏正文。
    if page.get("n_columns", 1) > 1:
        preamble = [b for b in preamble if b.get("region") == "head"]
    first = preamble[0] if preamble else None
    has_title = (first is not None and first["bbox"][1] <= height * 0.28
                 and first.get("n_lines", 1) <= 3 and len(_text(first)) <= 240
                 and not re.search(r"[。.!?！？]$", _text(first))
                 and not AUTHOR_LABEL.match(_text(first))
                 and not (AFFILIATION.search(_text(first)) and len(preamble) == 1)
                 and first.get("kind_guess") not in {"caption_guess", "formula_guess", "reference_guess"})

    first_unit = 2 if has_title else 1
    units_start = next((i for i, block in enumerate(preamble[first_unit:], first_unit)
                        if AFFILIATION.search(_text(block)) and
                        (AFFILIATION_MARK.match(_text(block)) or block.get("n_lines", 1) <= 3)),
                       len(preamble))
    units_end = units_start
    numbered, shared = {}, []
    for block in preamble[units_start:]:
        text = _text(block)
        if not AFFILIATION.search(text):
            break
        marks = list(AFFILIATION_MARK.finditer(text.translate(SUPERSCRIPTS)))
        if marks and marks[0].start() == 0:
            for j, mark in enumerate(marks):
                end = marks[j + 1].start() if j + 1 < len(marks) else len(text)
                if AFFILIATION.search(text[mark.end():end]):
                    numbered[mark[1]] = [_anchor(block, (mark.end(), len(text[:end].rstrip())))]
        elif not numbered and not shared and block.get("n_lines", 1) <= 3:
            shared = [[_anchor(block)]]
        elif shared and block.get("n_lines", 1) <= 3:
            # 相邻多条无标记单位无法可靠地逐作者分配。
            shared.append([_anchor(block)])
        else:
            break
        units_end += 1

    title = [first] if has_title else []
    if has_title and len(preamble) >= 3 and units_start > 2:
        next_block = preamble[1]
        a, b = first["bbox"], next_block["bbox"]
        if (0 <= b[1] - a[3] <= 5 and abs((a[3] - a[1]) - (b[3] - b[1])) <= 2
                and abs((a[0] + a[2]) - (b[0] + b[2])) < width * 0.12
                and not _authors([next_block], numbered, shared)):
            title.append(next_block)
    author_blocks = preamble[len(title):units_start]
    label = ABSTRACT_LABEL.match(_text(front[boundary])) if boundary < len(front) else None
    people = _authors(author_blocks, numbered, shared if len(shared) == 1 else []) if (
        units_start < len(preamble) or label or
        author_blocks and AUTHOR_LABEL.match(_text(author_blocks[0]))) else []

    abstract = []
    if label:
        block = front[boundary]
        if label.end() < len(_text(block)):
            abstract.append(_anchor(block, (label.end(), len(_text(block)))))
        for block in blocks[blocks.index(block) + 1:]:
            if (ABSTRACT_END.match(_text(block)) or heading_level(block)[0]
                    or block.get("kind_guess") in {"caption_guess", "reference_guess"}
                    or abstract and page.get("n_columns", 1) > 1 and block.get("region") == "flow"):
                break
            abstract.append(_anchor(block))
    elif people and units_end > units_start:
        prose = []
        for block in preamble[units_end:]:
            if ABSTRACT_END.match(_text(block)):
                break
            prose.append(block)
        if (prose and sum(b.get("n_lines", 1) for b in prose) >= 2
                and len(_text(prose[0])) >= 100):
            abstract = [_anchor(block) for block in prose]
    return [_anchor(block) for block in title], people, abstract


def derive_metadata(index):
    """按输入顺序从首篇首页提取题名、作者和摘要，并保留各页页眉页脚。"""
    sid = next(iter(index["sources"]), None)
    source = index["sources"].get(sid, {})
    page = next((p for p in source.get("pages", []) if p["page"] == 1), {})
    first = [b for b in index["blocks"] if b["source"] == sid and b["page"] == 1]
    title, people, abstract = _front_matter(first, page) if (
        source.get("geometry") and page.get("usable_for_sequencing", True)) else ([], [], [])
    content = {}
    evidence = []

    def literal(path, anchors):
        evidence.extend({**anchor, "supports": path} for anchor in anchors)
        return "\n".join(anchor["quote"] for anchor in anchors) or NOT_REPORTED

    content["title"] = literal("content.title", title)
    content["abstract"] = literal("content.abstract", abstract)
    content["authors"] = [
        {"name": literal(f"content.authors[{i}].name", name),
         "affiliation": literal(f"content.authors[{i}].affiliation", units)}
        for i, (name, units) in enumerate(people)
    ] or NOT_REPORTED
    content["running_heads"] = [
        {"text": _text(block), **_anchor(block)} for block in index["auxiliary_blocks"]
        if block.get("zone") in {"header", "footer"} and _text(block)
    ] or NOT_REPORTED
    return content, evidence


def heading_level(b, font_size=0, body_size=0, largest=0, bold=False):
    """返回 (level, basis)；0 表示不是标题。"""
    t = _text(b)
    if not t or len(t) > 120 or b.get("kind_guess") in {
            "caption_guess", "formula_guess", "reference_guess"} or b.get("zone", "body") != "body":
        return 0, None
    m = NUM_PAT.fullmatch(t)
    if m:
        number, marker, title = m.groups()
        words = title.split()
        keyword = LEVEL1_PAT.fullmatch(title) or CN_LEVEL1_PAT.fullmatch(title)
        chinese = "\u3400" <= title[0] <= "\u9fff"
        title_case = all(w[0].isupper() or w in TITLE_CONNECTIVES for w in words)
        named_title = (title[0].isupper() and (len(words[0]) > 1 or words[0] in {"A", "I"}))
        if (int(number.split(".")[0]) and 1 <= len(words) <= 12
                and not HEADING_PUNCT.search(title)
                and not NUMBERED_PROSE.match(title)
                and not BODY_CLAUSE.search(title)
                and (keyword or ((named_title or chinese) and
                                 (marker or "." in number or title_case or chinese)
                                 and all(HEADING_WORD.fullmatch(w) for w in words)
                                 and len(title) >= 4))):
            return number.count(".") + 1, "numbered"
        return 0, None
    if LEVEL1_PAT.fullmatch(t.strip("–—- ")):
        return 1, "keyword"
    if CN_LEVEL1_PAT.match(t):
        return 1, "keyword_zh"
    words = t.split()
    if (t.isupper() and 2 <= len(words) <= 12
            and sum(len(w) >= 3 for w in words) >= 2
            and all(HEADING_WORD.fullmatch(w) for w in words)):
        return 1, "uppercase"
    if (body_size and font_size >= 1.15 * body_size and font_size >= 0.95 * largest
            and (bold or font_size >= 1.30 * body_size)
            and _short_title(t)):
        return 1, "font_size"
    return 0, None


def _short_title(text):
    return (2 <= len(text.split()) <= 12 and text[0].isupper()
            and not BODY_CLAUSE.search(text) and not HEADING_PUNCT.search(text)
            and all(HEADING_WORD.fullmatch(w) for w in text.split()))


def _font_info(b, page):
    box = b.get("bbox")
    if not page or not box or box[3] - box[1] > 30:
        return 0, False
    spans = [s for line in page["lines"] for s in line if s["text"].strip() and _inside(s, box)]
    if not spans:
        return 0, False
    lengths = [(len(s["text"].strip()), s["flags"]) for s in spans]
    bold = sum(n for n, flags in lengths if flags & 16) >= 0.8 * sum(n for n, _ in lengths)
    return max(s["size"] for s in spans), bold


def _inside(span, box):
    x0, y0, x1, y1 = span["bbox"]
    return (box[0] - 1 <= x0 and x1 <= box[2] + 1
            and box[1] - 2 <= (y0 + y1) / 2 <= box[3] + 2)


def _run_in_headings(b, page):
    text = _text(b)
    if b.get("kind_guess") not in {"body", "heading_guess"}:
        return
    italic_prefixes = set()
    if page and b.get("bbox"):
        for line in page["lines"]:
            italic = []
            for span in line:
                if span["flags"] & 2 and _inside(span, b["bbox"]):
                    italic.append(span["text"])
                elif italic:
                    italic_prefixes.add("".join(italic).strip().rstrip("."))
                    italic.clear()
    for m in RUN_IN.finditer(text):
        title = m[1]
        if LEVEL1_PAT.fullmatch(title) or (title in italic_prefixes and _short_title(title)):
            yield m.start(1), m.end(1), m.end()


def derive_sections(blocks, pages=None):
    """标题块 + 其后的正文块 → 章节；结构与字段对齐 schema。"""
    sections = []
    cur = None
    pages = pages or {}
    fonts = [_font_info(b, pages.get((b.get("source"), b.get("page")))) for b in blocks]
    largest = defaultdict(float)
    # 文献首块通常是文献题名。先排除它，再比较独立短块的字号。
    titles = {}
    for b, (size, _) in zip(blocks, fonts):
        sid = b.get("source")
        text = _text(b)
        title = titles.setdefault(sid, text)
        if text != title and size and _short_title(text):
            largest[sid] = max(largest[sid], size)
    source = None
    in_supplement = False
    numbered_level = 0
    next_letter = "A"
    for b, (size, bold) in zip(blocks, fonts):
        if b.get("source") != source:
            cur, source = None, b.get("source")
            in_supplement, numbered_level, next_letter = False, 0, "A"
        page = pages.get((source, b.get("page")))
        txt = _text(b)
        if _non_prose(b, page) or CAPTION_PREFIX.match(txt):
            continue
        body_size = page["body_size"] if page else 0
        lvl, basis = heading_level(b, size if txt != titles[source] else 0,
                                   body_size, largest[source], bold)
        letter = LETTER_PAT.fullmatch(txt)
        if letter and numbered_level and bold and letter[1] == next_letter:
            lvl, basis = numbered_level + 1, "lettered"
            next_letter = chr(ord(next_letter) + 1)
        if lvl and SUPPLEMENT.fullmatch(txt.strip("–—- ")):
            in_supplement, numbered_level = True, 0
        elif basis == "numbered":
            if in_supplement:
                lvl += 1
            numbered_level, next_letter = lvl, "A"
        elif in_supplement and lvl == 1:
            lvl += 1
        if lvl:
            cur = {
                "heading": _text(b),
                "level": lvl,
                "inferred": True,
                "basis": basis,
                **_anchor(b),
                "paragraphs": [],
            }
            if basis == "numbered":
                _, marker, _ = NUM_PAT.fullmatch(_text(b)).groups()
                cur["confidence"] = 0.9 if marker else 0.8
            sections.append(cur)
            continue

        def append_paragraph(start, end):
            if cur is None or len(cur["paragraphs"]) >= MAX_PARAS_PER_SECTION:
                return
            phrase = txt[start:end]
            left, right = start + len(phrase) - len(phrase.lstrip()), start + len(phrase.rstrip())
            if left < right:
                anchor = _anchor(b, (left, right))
                cur["paragraphs"].append({"text": anchor["quote"], **anchor})

        offset = 0
        for start, end, following in _run_in_headings(b, page):
            append_paragraph(offset, start)
            anchor = _anchor(b, (start, end))
            cur = {"heading": anchor["quote"], "level": 2 if in_supplement else 1,
                   "inferred": True, "basis": "run_in", **anchor, "paragraphs": []}
            sections.append(cur)
            offset = following
        if cur is not None and b.get("kind_guess") in (
                "body", "label_guess", "reference_guess", "heading_guess"):
            append_paragraph(offset, len(txt))
    if not sections:
        body = [b for b in blocks if b.get("kind_guess") == "body"
                and not _non_prose(b, pages.get((b.get("source"), b.get("page"))))
                and not CAPTION_PREFIX.match(_text(b))][:MAX_PARAS_PER_SECTION]
        if body:
            sections.append({
                "heading": "（未检出标题）",
                "level": 1,
                "inferred": True,
                "basis": "no_heading_found",
                "text": _text(body[0]),
                **_anchor(body[0]),
                "paragraphs": [{"text": _text(b), **_anchor(b)} for b in body],
            })
    return _merge_subheadings(sections)


def _merge_subheadings(sections):
    """沿用章节与段落结构，将编号子标题及其段落归入父节。"""
    result, ancestors = [], []
    source = None
    for section in sections:
        section_source = section["block_id"].rpartition(":")[0]
        if section_source != source:
            ancestors.clear()
            source = section_source
        while ancestors and ancestors[-1][0] >= section["level"]:
            ancestors.pop()

        basis = section["basis"]
        number = NUM_PAT.fullmatch(section["heading"])[1] if basis == "numbered" else ""
        parent = None
        if basis == "lettered" and ancestors:
            parent = ancestors[-1][2]
        elif "." in number:
            for _, prefix, ancestor in reversed(ancestors):
                if number.startswith(prefix + "."):
                    parent = ancestor
                    break
            if parent is None and ancestors and not ancestors[-1][1]:
                parent = ancestors[-1][2]

        if parent is None:
            result.append(section)
            parent = section
        else:
            title = {key: section[key] for key in
                     ("page_index", "block_id", "quote", "char_start", "char_end")}
            parent["paragraphs"].append({"text": section["heading"], **title})
            parent["paragraphs"].extend(section["paragraphs"])
        ancestors.append((section["level"], number, parent))
    return result


def _read_typography(pdfs, sources):
    """Poppler 的词框没有字号，按页补充可选的字形信息。"""
    try:
        import pymupdf
    except ImportError:
        return {}
    pages = {}
    for i, path in enumerate(pdfs, 1):
        sid = f"P{i}"
        source = sources.get(sid, {})
        if not source.get("geometry"):
            continue
        try:
            with pymupdf.open(path) as doc:
                for meta in source["pages"]:
                    number = meta["page"]
                    page = doc[number - 1]
                    data = page.get_text("dict", flags=pymupdf.TEXTFLAGS_TEXT)
                    lines = [line["spans"] for block in data["blocks"] for line in block["lines"]
                             if line["dir"][0] > 0.99]
                    sizes = [s["size"] for line in lines for s in line
                             if len(s["text"].strip()) >= 4 and s["text"].strip().isalpha()]
                    bars = [tuple(path["rect"]) for path in page.get_drawings()
                            if path["rect"].height <= 0.8 and path["rect"].width >= 3]
                    graphics = [tuple(image["bbox"]) for image in page.get_image_info()]
                    graphics += [tuple(box) for box in getattr(page, "cluster_drawings", lambda: ())()
                                 if 15 < box.width < 0.95 * page.rect.width
                                 and 15 < box.height < 0.9 * page.rect.height]
                    pages[sid, number] = {"lines": lines, "body_size": median(sizes) if sizes else 0,
                                          "bars": bars, "gutter": meta.get("gutter_x"),
                                          "graphics": graphics, "height": page.rect.height}
        except (RuntimeError, ValueError, OSError):
            # 保留已读页，其余页沿用纯文本规则。
            continue
    return pages


def _reference_near(previous, current, pages, next_number):
    if not previous.get("bbox") or not current.get("bbox"):
        return False
    ax, ay, ar, ab = previous["bbox"]
    bx, by, br, _ = current["bbox"]
    line = (ab - ay) / max(1, previous.get("n_lines", 1))
    if current["page"] == previous["page"]:
        if min(ar, br) > max(ax, bx) and by >= ay:
            return -line <= by - ab <= max(4, 1.6 * line)
        return bool(next_number and bx > ax and by < ay
                    and current.get("column") == 1 and previous.get("column") == 0)
    before = pages.get((previous.get("source"), previous["page"]), {})
    after = pages.get((current.get("source"), current["page"]), {})
    return bool(next_number and current["page"] == previous["page"] + 1
                and before.get("height") and after.get("height")
                and ab >= 0.75 * before["height"] and by <= 0.25 * after["height"])


def derive_captions_and_references(blocks, pages):
    """按编号和版面拼接文献，各片段保留可重切的原文锚点。"""
    figures, references = [], []
    entries = []

    def start_entry(block, start, end):
        anchor = _anchor(block, (start, end))
        entries.append((f"{anchor['block_id']}:{start}", [anchor]))

    source = last_block = last_number = last_style = None
    in_references = False
    for b in blocks:
        text, kind = _text(b), b.get("kind_guess")
        page = b["page"]
        if b.get("source") != source:
            source = b.get("source")
            last_block = last_number = last_style = None
            in_references = False
        if kind == "caption_guess":
            figure = FIGURE_CAPTION.match(text)
            if figure:
                figures.append({"figure_id": figure["latin"] or figure["cjk"],
                                "caption": text, **_anchor(b)})
            continue
        if (b.get("zone", "body") != "body" or CAPTION_PREFIX.match(text)
                or _non_prose(b, pages.get((source, page)))):
            continue
        if REFERENCE_HEADING.fullmatch(text):
            in_references = True
            last_block = last_number = last_style = None
            continue

        markers = [m for m in REFERENCE_MARKER.finditer(text)
                   if m.start() == 0 or text[:m.start()].rstrip().endswith((".", "。"))]
        starts_list = kind == "reference_guess" and markers and markers[0].start() == 0
        if not starts_list and kind == "heading_guess" and not markers:
            if heading_level(b)[0]:
                in_references = False
                last_block = last_number = last_style = None
        active = last_block is not None and page <= last_block["page"] + 1
        if not (in_references or starts_list or active):
            continue

        accepted = []
        number, style = last_number, last_style
        author_year = (in_references and not markers and AUTHOR_YEAR_REFERENCE.match(text)
                       and (not active or REFERENCE_END.search(entries[-1][1][-1]["quote"])))
        for match in markers:
            previous_number, previous_style = number, style
            style = match.lastgroup
            number = int(match[style])
            if not ((previous_style == style and number == previous_number + 1)
                    or (not accepted and (starts_list or (in_references and not active)))):
                number, style = previous_number, previous_style
                continue
            if (not accepted and active and match.start() and last_block.get("bbox") and b.get("bbox")
                    and not _reference_near(last_block, b, pages, True)):
                number, style = previous_number, previous_style
                continue
            accepted.append(match)
        first = accepted[0] if accepted else None
        consecutive = (first is not None and last_style == first.lastgroup
                       and int(first[last_style]) == last_number + 1)
        prefix_end = len(text[:first.start()].rstrip()) if first else len(text)
        if (active and prefix_end and not author_year and kind != "label_guess"
                and (consecutive or not REFERENCE_END.search(entries[-1][1][-1]["quote"]))
                and _reference_near(last_block, b, pages, consecutive)):
            entries[-1][1].append(_anchor(b, (0, prefix_end)))
            last_block = b

        if author_year:
            start_entry(b, 0, len(text))
            last_block, last_number, last_style = b, None, None
        for i, match in enumerate(accepted):
            end = accepted[i + 1].start() if i + 1 < len(accepted) else len(text)
            start_entry(b, match.start(), len(text[:end].rstrip()))
            last_block, last_number, last_style = b, int(match[match.lastgroup]), match.lastgroup

    evidence = []
    for ref_id, parts in entries:
        first = parts[0]
        raw = "\n".join(part["quote"] for part in parts)
        ref = {**first, "ref_id": ref_id, "raw_text": raw}
        if len(parts) > 1:
            evidence.extend({**part, "supports": f"content.references[{len(references)}].raw_text"}
                            for part in parts)
        else:
            ref.pop("quote")
        references.append(ref)
    return {"figures": figures, "references": references}, evidence


def derive(blocks, pdfs=(), sources=None, *, pages=None, non_formula_blocks=()):
    if pages is None:
        pages = _read_typography(pdfs, sources or {})

    def formula_record(block, latex, span=None):
        anchor = _anchor(block, span)
        return {**anchor, "text": anchor["quote"], "latex": latex, "inferred": True,
                "char_range": [anchor["char_start"], anchor["char_end"]]}

    math_blocks = [b for b in blocks if
                   (f"{b['source']}:{b['block_id']}" if b.get("source") else b["block_id"])
                   not in non_formula_blocks]
    equations = []
    display_blocks = set()
    for b, number, latex, fragments, basis in equation_candidates(math_blocks, pages):
        display_blocks.update(id(fragment) for fragment in fragments)
        display_blocks.add(id(b))
        equations.append({
            **formula_record(b, latex), "number": number, "basis": basis,
        })
        if fragments:
            equations[-1]["fragments"] = [{"text": _text(fragment), **_anchor(fragment)}
                                          for fragment in fragments]
    return {
        "sections": derive_sections(blocks, pages),
        "equations": equations,
        "inline_equations": [
            formula_record(b, latex, span) for b in math_blocks if id(b) not in display_blocks
            for span, latex in sorted(inline_candidates(b, pages.get((b.get("source"), b.get("page")))))
        ],
    }
