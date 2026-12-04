"""Paragraph extraction for PDFs, adapted from Reading 01 pdfblocks.py."""
from __future__ import annotations

import os
import re
import subprocess

from html.parser import HTMLParser


def norm_space(text):
    return " ".join(text.split())


FULL_WIDTH_RATIO = 0.72   # 行宽超过页宽的该比例，视为跨栏行
GUTTER_MIN, GUTTER_MAX = 0.35, 0.66
HEADER_ZONE, FOOTER_ZONE = 0.065, 0.935
MIN_BLOCK_CHARS = 2       # 只丢纯噪声块；短标题、短题注必须保留

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff]")
PAGE_NO = re.compile(r"^(?:page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?$", re.I)
CAPTION = re.compile(r"^\s*(?:fig(?:ure)?\.?|table|scheme|algorithm|supplementary\s+fig)"
                     r"\s*(?:S?\d+[A-Za-z]?)\b", re.I)
FORMULA_NO = re.compile(r"\(\s*[A-Z]?\d{1,3}[a-z]?\s*\)\s*$")
HEADING = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+)*)\.?\s+[A-Z\u4e00-\u9fff]"
    r"|(?:abstract|introduction|related work|background|methods?|materials and methods"
    r"|results?(?: and discussion)?|discussion|conclusions?|experimental(?: section)?"
    r"|acknowledge?ments?|references|bibliography|appendix|摘要|引言|前言|方法|实验"
    r"|结果(?:与讨论)?|讨论|结论|致谢|参考文献)\s*$)", re.I)
REF_ENTRY = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.\s+[A-Z][a-z]+,\s)")


def parse_xhtml(xhtml):
    """-> [(page_no, width, height, [block{bbox, lines}])]。"""
    class P(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.pages, self.page, self.block, self.line, self.word = [], None, None, None, None

        def _box(self, a):
            try:
                return [float(a.get("xmin")), float(a.get("ymin")),
                        float(a.get("xmax")), float(a.get("ymax"))]
            except (TypeError, ValueError):
                return None

        def handle_starttag(self, tag, attrs):
            a = {k.lower(): v for k, v in attrs}
            if tag == "page":
                try:
                    self.page = {"w": float(a.get("width")), "h": float(a.get("height")),
                                 "blocks": []}
                except (TypeError, ValueError):
                    self.page = None
            elif tag == "block" and self.page is not None:
                box = self._box(a)
                self.block = {"b": box, "lines": []} if box else None
            elif tag == "line" and self.page is not None:
                box = self._box(a)
                if box:
                    self.line = {"b": box, "words": []}
                    if self.block is None:      # -bbox 输出没有 block 包裹
                        self.page["blocks"].append({"b": box, "lines": [self.line]})
            elif tag == "word" and self.line is not None:
                box = self._box(a)
                if box:
                    self.word = {"t": "", "b": box}

        def handle_startendtag(self, tag, attrs):
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)

        def handle_data(self, data):
            if self.word is not None:
                self.word["t"] += data

        def handle_endtag(self, tag):
            if tag == "word":
                if self.word is not None and self.word["t"].strip():
                    self.line["words"].append(self.word)
                self.word = None
            elif tag == "line":
                if self.line is not None and self.line["words"] and self.block is not None:
                    self.block["lines"].append(self.line)
                self.line = None
            elif tag == "block":
                if self.block is not None and self.block["lines"]:
                    self.page["blocks"].append(self.block)
                self.block = None
            elif tag == "page":
                if self.page is not None:
                    self.pages.append((len(self.pages) + 1, self.page["w"],
                                       self.page["h"], self.page["blocks"]))
                self.page = None

    parser = P()
    parser.feed(xhtml)
    parser.close()
    return parser.pages

def join_words(words):
    """英文按空格拼接；CJK 之间不加空格；标点前不留空格。"""
    out = ""
    for wd in words:
        t = wd["t"]
        if not out:
            out = t
            continue
        prev = out[-1]
        if CJK.match(t[0]) and (CJK.match(prev) or prev in "，。、；：）」』】"):
            out += t
        elif t[0] in ",.;:!?%)]}，。、；：！？）】》":
            out += t
        else:
            out += " " + t
    return out

def block_text(lines):
    """行内拼接 + 行末连字符合并（并记录是否合并过）。"""
    parts, merged = [], 0
    for line in lines:
        cur = join_words(line["words"]).strip()
        if not cur:
            continue
        if parts and parts[-1].endswith("-") and len(parts[-1]) > 2 \
                and cur[:1].islower() and not parts[-1].endswith("--"):
            parts[-1] = parts[-1][:-1] + cur
            merged += 1
        else:
            parts.append(cur)
    return norm_space(" ".join(parts)), merged

def find_gutter(lines, width, height):
    """在 [GUTTER_MIN, GUTTER_MAX] 里找一条"很少有人穿过"的竖线。

    两级判定：
    * strict —— 穿越行 ≤35%，两侧各 ≥10% 行：几何上干净的双栏；
    * clustered —— strict 失败时（通栏表格/公式让很多行穿过中线），按"窄行左端 x0"
      做两簇聚类，取两簇中心的中点作装订线。能救回 p11 这类页面，但可信度低于 strict，
      所以 mode 会被记进 layout_report，agent 据此决定是否采信。
    """
    if not lines:
        return None, 0, None
    narrow = [ln for ln in lines if (ln["b"][2] - ln["b"][0]) / width < FULL_WIDTH_RATIO]
    if len(narrow) < 6:
        return None, 0, None
    best, best_cross, best_side = None, None, 0
    step = max(1.0, width / 400.0)
    g = width * GUTTER_MIN
    while g <= width * GUTTER_MAX:
        left = sum(1 for ln in narrow if ln["b"][2] <= g)
        right = sum(1 for ln in narrow if ln["b"][0] >= g)
        cross = len(narrow) - left - right
        if left >= 0.10 * len(narrow) and right >= 0.10 * len(narrow):
            if best_cross is None or (cross, -min(left, right)) < (best_cross, -best_side):
                best, best_cross, best_side = g, cross, min(left, right)
        g += step
    if best is not None and best_cross <= 0.35 * len(narrow):
        return best, best_cross, "strict"
    # 不做"聚类硬凑两栏"：补充材料页的表格行同样是窄行，却挤在 15 个列位上，
    # 聚类一定会把它们劈成"两栏"——那是制造错误，不是还原版面。
    return None, best_cross or 0, "none"

def build_page_blocks(page_no, width, height, raw_blocks, min_gutter_line=0):
    """判栏、排阅读顺序、标页眉页脚/页边水印。"""
    lines = [ln for rb in raw_blocks for ln in rb["lines"]]
    gutter_lines = [line for line in lines if line["b"][2] - line["b"][0] >= min_gutter_line]
    gutter, cross, mode = find_gutter(gutter_lines, width, height)

    blocks = []
    for rb in raw_blocks:
        x0 = min(l["b"][0] for l in rb["lines"])
        y0 = min(l["b"][1] for l in rb["lines"])
        x1 = max(l["b"][2] for l in rb["lines"])
        y1 = max(l["b"][3] for l in rb["lines"])
        text, merged = block_text(rb["lines"])
        if not text.strip():
            continue
        if (x1 - x0) / width >= FULL_WIDTH_RATIO:
            col = -1
        elif gutter is None:
            col = 0
        else:
            col = 0 if (x0 + x1) / 2.0 < gutter else 1
        blocks.append({"bbox": [round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1)],
                       "column": col, "text": text, "dehyphenated": merged,
                       "n_lines": len(rb["lines"]),
                       "_margin": (x1 - x0) / width < 0.14 and (y1 - y0) / height > 0.12})

    # 首屏通栏头（标题/作者/摘要）与双栏正文的分界：最早一处左右两栏同带并存处。
    # 只用"像段落"的块定界，孤立的上标数字/符号不能决定版面。
    y_split = None
    solid = [b for b in blocks if not b["_margin"]
             and (b["n_lines"] >= 2 or len(b["text"]) >= 40)]
    for a in [b for b in solid if b["column"] == 0]:
        for c in [b for b in solid if b["column"] == 1]:
            if min(a["bbox"][3], c["bbox"][3]) - max(a["bbox"][1], c["bbox"][1]) > 0:
                y = min(a["bbox"][1], c["bbox"][1])
                y_split = y if y_split is None else min(y_split, y)

    for b in blocks:
        b["region"] = "head" if (y_split is not None
                                 and b["bbox"][3] <= y_split + 2.0) else "flow"

    head = sorted([b for b in blocks if b["region"] == "head"],
                  key=lambda b: (b["bbox"][1], b["bbox"][0]))
    tail = sorted([b for b in blocks if b["region"] == "flow"], key=lambda b: b["bbox"][1])

    ordered, band = [], 0
    for b in head:
        b["band"] = band
        ordered.append(b)
    if head:
        band += 1
    i = 0
    while i < len(tail):
        if tail[i]["column"] == -1:                 # 通栏块自成一带
            tail[i]["band"] = band
            ordered.append(tail[i])
            i += 1
            band += 1
            continue
        j = i
        while j < len(tail) and tail[j]["column"] != -1:
            j += 1
        for b in sorted(tail[i:j], key=lambda b: (b["column"], b["bbox"][1])):
            b["band"] = band
            ordered.append(b)
        band += 1
        i = j

    for order, b in enumerate(ordered, 1):
        b["order"] = order
        x0, y0, x1, y1 = b["bbox"]
        zone = ("header" if y1 / height <= HEADER_ZONE
                else "footer" if y0 / height >= FOOTER_ZONE else "body")
        if b["_margin"]:                            # 侧边竖排 arXiv 戳之类
            zone = "margin"
            b["region"] = "margin"
        b["zone"] = zone
        b["kind_guess"], b["kind_basis"] = guess_kind(b["text"], zone)

    return ordered, gutter, cross, y_split, mode

def guess_kind(text, zone):
    """只给线索，不下结论；kind_basis 说明依据，供 agent 复核。"""
    t = text.strip()
    if zone == "margin":
        return "margin_stamp", "narrow and tall block (vertical stamp)"
    if zone != "body":
        if PAGE_NO.match(t):
            return "page_number", "zone + page-number pattern"
        return ("running_head" if zone == "header" else "footer_text"), "zone only"
    if CAPTION.match(t):
        return "caption_guess", "caption prefix (Fig./Table N)"
    if HEADING.match(t) and len(t) <= 90:
        return "heading_guess", "numbered/enumerated heading pattern"
    if REF_ENTRY.match(t):
        return "reference_guess", "reference list pattern"
    if FORMULA_NO.search(t) and len(t) <= 120:
        return "formula_guess", "equation number at line end"
    if len(t) <= 30 and not re.search(r"[.。!?;；]", t):
        return "label_guess", "short non-sentence block (axis label / table cell)"
    return "body", "default"

def sniff_pdf(path):
    try:
        with open(path, "rb") as handle:
            head = handle.read(2048)
            size = handle.seek(0, os.SEEK_END)
            handle.seek(max(0, size - 4096))
            return head, handle.read()
    except OSError:
        return b"", b""


def read_mupdf(pdf_path):
    """Optional word-box backend when Poppler is absent."""
    try:
        import pymupdf
    except ImportError:
        return [], "pdftotext not found; PyMuPDF not found"
    head, tail = sniff_pdf(pdf_path)
    if b"%PDF" not in head or b"%%EOF" not in tail:
        return [], "missing PDF header or trailer"

    def box_union(boxes):
        return [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)]

    try:
        with pymupdf.open(pdf_path) as doc:
            if doc.needs_pass:
                return [], "password_required"
            pages = []
            for page in doc:
                groups = {}
                for x0, y0, x1, y1, value, block, line, _ in page.get_text("words"):
                    groups.setdefault(block, {}).setdefault(line, []).append(
                        {"t": value, "b": [x0, y0, x1, y1]})
                raw = []
                for group in groups.values():
                    lines = [{"b": box_union([word["b"] for word in words]), "words": words}
                             for words in group.values()]
                    raw.append({"b": box_union([line["b"] for line in lines]), "lines": lines})
                pages.append((page.number + 1, page.rect.width, page.rect.height, raw))
            return pages, ""
    except (RuntimeError, ValueError, OSError) as exc:
        return [], "PyMuPDF: " + type(exc).__name__


BLOCK_BREAK = re.compile(r"\n[^\S\n]*\n")


def pdf_tables(path):
    """Read ruled table geometry, then read cell text from the PDF text layer."""
    import pymupdf

    with pymupdf.open(path) as doc:
        for page in doc:
            for table in page.find_tables(strategy="lines_strict").tables:
                rows = [
                    [" ".join(page.get_textbox(box).split()) if box else None for box in row.cells]
                    for row in table.rows
                ]
                if any(any(row) for row in rows):
                    yield page.number + 1, table.col_count, rows


def paragraph_text(text):
    return [block.strip() for block in BLOCK_BREAK.split(text) if block.strip()]


def pdf_paragraphs(path):
    try:
        xhtml = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", "-bbox-layout", path, "-"],
            capture_output=True, text=True, encoding="utf-8", check=True, timeout=45,
        ).stdout
        page_lines = parse_xhtml(xhtml)
    except (OSError, UnicodeError, subprocess.SubprocessError):
        page_lines, _ = read_mupdf(path)
    if page_lines:
        blocks, empty_pages = [], []
        for page, width, height, raw_blocks in page_lines:
            ordered, *_ = build_page_blocks(page, width, height, raw_blocks)
            body = [block["text"] for block in ordered
                    if block["zone"] == "body" or block["kind_guess"] == "caption_guess"]
            if not body:
                empty_pages.append(page)
            blocks.extend((page, text) for text in body)
        if blocks:
            return blocks, empty_pages
    try:
        output = subprocess.run(
            ["pdftotext", "-enc", "UTF-8", "-layout", path, "-"],
            capture_output=True, encoding="utf-8", check=True, timeout=45,
        ).stdout
        pages = output.removesuffix("\f").split("\f")
    except (OSError, UnicodeError, subprocess.SubprocessError):
        pages = []
    if not any(page.strip() for page in pages):
        try:
            from pypdf import PdfReader
        except ImportError:
            if pages:
                return [], list(range(1, len(pages) + 1))
            raise ValueError("PDF extraction requires pdftotext or pypdf") from None
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("PDF is encrypted")
        pages = [page.extract_text() or "" for page in reader.pages]
    blocks, empty_pages = [], []
    for number, page in enumerate(pages, 1):
        paragraphs = paragraph_text(page)
        if not paragraphs:
            empty_pages.append(number)
        blocks.extend((number, paragraph) for paragraph in paragraphs)
    return blocks, empty_pages
