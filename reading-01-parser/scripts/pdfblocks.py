#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdfblocks.py — 把 PDF 变成"按阅读顺序排列的区块索引"，供 Agent 只读不猜。

与 kgcore.discovery 的分工（不要在这里重写已经有的东西）：
* 调 pdftotext 的二进制定位、file-not-pipe 规则、降级策略 —— 复用
  `kgcore.discovery.pdftotext_bin / run_pdftotext`，本文件不再自带一份；
* 分段落 —— **不复用** `discovery._doc_from_pdf`。它按空行切块、丢弃 <40 字符的块、
  不保留页边界，正好是"核得回"需要的三样东西；这里需要的是几何区块（页 + 栏 + bbox），
  两种分段的服务对象不同，已在 discovery 的 docstring 里注明。

用法：
    python3 pdfblocks.py --pdf paper.pdf --out outdir [--max-pages N]

产出：blocks.json / blocks.jsonl / pages/Pxxx.txt / layout_report.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import unicodedata
from collections import Counter
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kgcore import discovery                                    # noqa: E402
from kgcore.util import norm_space                              # noqa: E402

FULL_WIDTH_RATIO = 0.72   # 行宽超过页宽的该比例，视为跨栏行
SUSPICIOUS_FULL_WIDTH_RATIO = 0.55
GUTTER_MIN, GUTTER_MAX = 0.35, 0.66
HEADER_ZONE, FOOTER_ZONE = 0.065, 0.935
MIN_BLOCK_CHARS = 2       # 只丢纯噪声块；短标题、短题注必须保留

CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u3040-\u30ff]")
PAGE_NO = re.compile(r"^(?:page\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?$", re.I)
CAPTION = re.compile(r"^\s*(?:fig(?:ure)?\.?|table|scheme|algorithm|supplementary\s+fig)"
                     r"\s*(?:S?\d+[A-Za-z]?)\b", re.I)
CAPTION_PREFIX = re.compile(
    r"^\s*(?:(?:supplement(?:ary|al)\s+)?(?:fig(?:ure)?\b\.?|table\b)|"
    r"(?:补充)?[图表])", re.I,
)
FIGURE_CAPTION = re.compile(
    r"^\s*(?:fig(?:ure)?\.?\s*(?P<latin>S?\d+[A-Za-z]?)\b|"
    r"图\s*(?P<cjk>[Ss]?\d+[A-Za-z]?)(?!\d))", re.I,
)
FORMULA_NO = re.compile(r"\(\s*[A-Z]?\d{1,3}[a-z]?\s*\)\s*$")
HEADING = re.compile(
    r"^\s*(?:(?:\d+(?:\.\d+)*)\.?\s+[A-Z\u4e00-\u9fff]"
    r"|(?:abstract|introduction|related work|background|methods?|materials and methods"
    r"|results?(?: and discussion)?|discussion|conclusions?|experimental(?: section)?"
    r"|acknowledge?ments?|references|bibliography|appendix|摘要|引言|前言|方法|实验"
    r"|结果(?:与讨论)?|讨论|结论|致谢|参考文献)\s*$)", re.I)
REF_ENTRY = re.compile(r"^\s*(?:\[\d{1,3}\]|\d{1,3}\.\s+[A-Z][a-z]+,\s)")


def in_graphic(block, page):
    """用块在图形区域内的覆盖面积识别图内文字。"""
    if not page or not block.get("bbox"):
        return False
    x0, y0, x1, y1 = block["bbox"]
    area = (x1 - x0) * (y1 - y0)
    # 刻度与轴名常位于绘图边框外，普通段落与带编号的等式仍用原始边框。
    label = block.get("kind_guess") == "label_guess" or re.fullmatch(r"[\d.+−\s-]+", block["text"])
    font_size = (page.get("body_size") or 10) if label else 0
    horizontal_pad, vertical_pad = 5 * font_size, 3 * font_size
    return area > 0 and any(
        max(0, min(x1, r + horizontal_pad) - max(x0, l - horizontal_pad))
        * max(0, min(y1, b + vertical_pad) - max(y0, t - vertical_pad)) >= 0.8 * area
        for l, t, r, b in page.get("graphics", ())
    )


# --------------------------------------------------------------------------
# 解析 pdftotext -bbox-layout 的 xhtml（容错，ElementTree 会因控制字符失败）
# --------------------------------------------------------------------------
def parse_xhtml(path):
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
    with open(path, encoding="utf-8", errors="replace") as fh:
        parser.feed(fh.read())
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


def word_spans(lines, text):
    """在已索引的规范化块文本中定位词框，不改变原文或偏移。"""
    spans, cursor = [], 0
    for line in lines:
        for word in line["words"]:
            token = norm_space(word["t"])
            start = text.find(token, cursor) if token else -1
            if start < 0:
                # 连字符折行等变换使逐词投影不再可靠。
                return []
            cursor = start + len(token)
            spans.append([start, cursor, *[round(v, 1) for v in word["b"]]])
    return spans


# --------------------------------------------------------------------------
# 版面：栏、带、阅读顺序
# --------------------------------------------------------------------------
def find_gutter(lines, width, height):
    """在 [GUTTER_MIN, GUTTER_MAX] 里找一条"很少有人穿过"的竖线。

    strict 要求穿越行 ≤35%，两侧各 ≥10% 行。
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


def histogram_gutter(blocks, width):
    """以整页块 bbox 的 x 中点做直方图，取两个显著峰间的窄谷。"""
    bin_width = 2.0
    counts = Counter(int(((x0 + x1) / 2) // bin_width)
                     for x0, _, x1, _ in (b["bbox"] for b in blocks))
    peak_min = max(2, len(blocks) * 0.10)
    peak_bins = sorted(i for i, count in counts.items() if count >= peak_min)
    gaps = [(left, right) for left, right in zip(peak_bins, peak_bins[1:])
            if right - left > 1]
    if len(gaps) != 1:
        return None
    left, right = gaps[0]
    if (right - left - 1) * bin_width >= 8:
        return None
    valley = min(counts[i] for i in range(left + 1, right))
    if valley * 2 > min(counts[left], counts[right]):
        return None
    gutter = (left + 1 + right) * bin_width / 2
    return gutter if width * GUTTER_MIN <= gutter <= width * GUTTER_MAX else None


def build_page_blocks(page_no, width, height, raw_blocks, min_gutter_line=0):
    """判栏、排阅读顺序、标页眉页脚/页边水印。"""
    lines = [ln for rb in raw_blocks for ln in rb["lines"]]
    gutter_lines = [line for line in lines if line["b"][2] - line["b"][0] >= min_gutter_line]
    gutter, cross, mode = find_gutter(gutter_lines, width, height)
    narrow = sum(ln["b"][2] - ln["b"][0] < FULL_WIDTH_RATIO * width for ln in lines)
    if gutter is None:
        mode = "suspicious" if cross > 0 and narrow >= 0.80 * len(lines) else None

    blocks = []
    for rb in raw_blocks:
        x0 = min(l["b"][0] for l in rb["lines"])
        y0 = min(l["b"][1] for l in rb["lines"])
        x1 = max(l["b"][2] for l in rb["lines"])
        y1 = max(l["b"][3] for l in rb["lines"])
        text, merged = block_text(rb["lines"])
        if not text.strip():
            continue
        blocks.append({"bbox": [x0, y0, x1, y1],
                       "text": text, "dehyphenated": merged,
                       "word_spans": word_spans(rb["lines"], text) if not merged else [],
                       "n_lines": len(rb["lines"]),
                       "_margin": (x1 - x0) / width < 0.14 and (y1 - y0) / height > 0.12})

    if mode == "suspicious":
        gutter = histogram_gutter(blocks, width)
        if gutter is not None:
            mode = "block_histogram"
        elif any(b["bbox"][2] - b["bbox"][0] > SUSPICIOUS_FULL_WIDTH_RATIO * width
                 for b in blocks):
            mode = "full_width_blocks"

    for b in blocks:
        x0, _, x1, _ = b["bbox"]
        block_width = x1 - x0
        if (block_width >= FULL_WIDTH_RATIO * width
                or (mode == "full_width_blocks" and block_width > SUSPICIOUS_FULL_WIDTH_RATIO * width)):
            b["column"] = -1
        else:
            b["column"] = int(gutter is not None and (x0 + x1) / 2 >= gutter)
        b["bbox"] = [round(coordinate, 1) for coordinate in b["bbox"]]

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

    return ordered, gutter, cross, y_split, mode, narrow


def guess_kind(text, zone):
    """只给线索，不下结论；kind_basis 说明依据，供 agent 复核。"""
    t = text.strip()
    if zone == "margin":
        return "margin_stamp", "narrow and tall block (vertical stamp)"
    if zone != "body":
        if PAGE_NO.match(t):
            return "page_number", "zone + page-number pattern"
        return ("running_head" if zone == "header" else "footer_text"), "zone only"
    if CAPTION.match(t) or FIGURE_CAPTION.match(t):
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


def mask(text):
    return re.sub(r"\d+", "#", unicodedata.normalize("NFKC", text).strip().lower())


def confirm_headers(pages_blocks):
    """跨页重复才算 running head；只出现一次的头尾块退回正文。"""
    seen = {}
    for blk in pages_blocks:
        if blk["zone"] in ("header", "footer"):
            seen.setdefault(mask(blk["text"]), set()).add(blk["page"])
    n_pages = len({b["page"] for b in pages_blocks})
    for blk in pages_blocks:
        if blk["zone"] not in ("header", "footer"):
            continue
        repeats = len(seen.get(mask(blk["text"]), ()))
        blk["repeats_on_pages"] = repeats
        if n_pages >= 3 and repeats < 2 and not PAGE_NO.match(blk["text"].strip()):
            blk["zone"] = "body"
            blk["kind_guess"], blk["kind_basis"] = guess_kind(blk["text"], "body")


# --------------------------------------------------------------------------
# 失败分类：错误码必须是稳定的字符串，不是异常文本
# --------------------------------------------------------------------------
ERROR_CODES = ("dependency_missing", "timeout", "password_required", "malformed_pdf",
               "no_text_layer", "font_mapping_suspect", "column_order_unverified")


def _sniff(pdf_path):
    try:
        with open(pdf_path, "rb") as fh:
            head = fh.read(2048)
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - 4096))
            tail = fh.read()
        return head, tail
    except OSError:
        return b"", b""


def classify_failure(pdf_path, why):
    """把 pdftotext 的失败翻成稳定错误码。宁可报"加密/损坏"，也不冒充"无文字层"。"""
    head, tail = _sniff(pdf_path)
    blob = head + tail
    if "not found" in why:
        return "dependency_missing", "未找到 pdftotext；请安装 poppler-utils 或指定 PDFTOTEXT"
    if "timed out" in why.lower() or "TimeoutExpired" in why:
        return "timeout", "解析超时（已终止子进程）"
    if b"/Encrypt" in blob or why == "password_required":
        return "password_required", "PDF 有 /Encrypt：需要口令，或仅允许受限访问"
    if b"%PDF" not in head:
        return "malformed_pdf", "文件头不是 %PDF"
    if b"%%EOF" not in tail:
        return "malformed_pdf", "文件尾缺少 %%EOF（可能被截断）"
    return "malformed_pdf", why


def garbage_ratio(text):
    """私有区字符、替换符、控制字符的占比：ToUnicode 映射坏掉时的典型特征。"""
    if len(text) < 50:
        return 0.0
    bad = 0
    for ch in text:
        o = ord(ch)
        if ch == "\ufffd" or 0xE000 <= o <= 0xF8FF or (o < 32 and ch not in "\n\t"):
            bad += 1
    return bad / len(text)


def read_mupdf(pdf_path):
    """Optional word-box backend when Poppler is absent."""
    try:
        import pymupdf
    except ImportError:
        return [], "pdftotext not found; PyMuPDF not found"
    head, tail = _sniff(pdf_path)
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


def build(pdf_path, outdir, max_pages=0):
    os.makedirs(outdir, exist_ok=True)
    work = os.path.join(outdir, "_raw")
    os.makedirs(work, exist_ok=True)
    pages_dir = os.path.join(outdir, "pages")
    os.makedirs(pages_dir, exist_ok=True)
    warnings = []

    xhtml = os.path.join(work, "bbox.xhtml")
    geometry, why = discovery.run_pdftotext(pdf_path, xhtml, mode="bbox_layout")
    page_lines = parse_xhtml(xhtml) if geometry else []
    backend = "poppler"
    if not geometry and why == "pdftotext not found":
        page_lines, why = read_mupdf(pdf_path)
        geometry = bool(page_lines)
        backend = "pymupdf"
    if geometry and not page_lines:
        geometry, why = False, "bbox parse produced 0 pages"

    if not geometry:
        # 先判"是不是打不开"，再谈几何缺失：加密/损坏不能被当成无文字层
        code, msg = classify_failure(pdf_path, why)
        if code in ("dependency_missing", "timeout", "password_required", "malformed_pdf"):
            warnings.append("%s: %s" % (code, msg))
            return {"status": "failed", "pdf": os.path.basename(pdf_path),
                    "error": {"code": code, "stage": "extract_text", "page": None,
                              "message": msg},
                    "geometry": False, "n_pages": 0, "n_blocks_body": 0,
                    "pages": [], "blocks": [], "warnings": warnings}
        warnings.append("%s: %s" % (why, "geometry unavailable"))
        page_lines = []
        n = 1
        while not max_pages or n <= max_pages:
            out = os.path.join(work, "plain_%04d.txt" % n)
            ok, why2 = discovery.run_pdftotext(pdf_path, out, first=n, last=n, mode="layout")
            if not ok:
                if n == 1:
                    warnings.append("%s: %s" % (classify_failure(pdf_path, why2)[0],
                                                "no text layer (scanned image?)"))
                break
            with open(out, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
            if not text.strip():
                break
            lines = []
            for i, ln in enumerate(t for t in text.split("\n") if t.strip()):
                box = [0.0, float(i) * 14.0, 612.0, float(i) * 14.0 + 12.0]
                lines.append({"b": box, "lines": [{"b": box, "words": [{"t": ln, "b": box}]}]})
            page_lines.append((n, 612.0, 792.0, lines))
            n += 1
        if not page_lines:
            code, msg = classify_failure(pdf_path, why)
            if code == "malformed_pdf" and "%%EOF" in msg:
                code, msg = "no_text_layer", "无可抽文字层（扫描件？OCR 不可用）"
            warnings.append("%s: %s" % (code, msg))
            return {"status": "failed", "pdf": os.path.basename(pdf_path),
                    "error": {"code": code, "stage": "extract_text", "page": 1,
                              "message": msg},
                    "geometry": False, "n_pages": 0, "n_blocks_body": 0,
                    "pages": [], "blocks": [], "warnings": warnings}
        warnings.append("geometry unavailable: -layout fallback (column order unverified)")

    if max_pages:
        page_lines = page_lines[:max_pages]

    all_blocks, pages_meta = [], []
    for page_no, w, h, raw in page_lines:
        if not raw:
            pages_meta.append({"page": page_no, "n_blocks": 0, "n_columns": 0,
                               "gutter_mode": None, "column_ambiguous": False,
                               "usable_for_sequencing": False,
                               "warning": "no text on page (scanned image?)"})
            continue
        # MuPDF can split dense table rows into cell-sized lines. These short
        # fragments are still indexed, but cannot vote for a prose column.
        min_gutter_line = 0.22 * w if backend == "pymupdf" else 0
        blocks, gutter, cross, y_split, mode, narrow = build_page_blocks(
            page_no, w, h, raw, min_gutter_line)
        for b in blocks:
            b["page"] = page_no
            b["block_id"] = "p%03db%03d" % (page_no, b["order"])
        all_blocks.extend(blocks)
        ambiguous = mode == "suspicious"
        pages_meta.append({
            "page": page_no, "width": round(w, 1), "height": round(h, 1),
            "n_columns": 2 if gutter else 1, "gutter_x": round(gutter, 1) if gutter else None,
            "gutter_mode": mode,
            "flow_start_y": round(y_split, 1) if y_split else None,
            "crossing_lines": cross,
            "narrow_lines": narrow,
            "column_ambiguous": ambiguous,
            "usable_for_sequencing": not ambiguous,
            "n_blocks": len(blocks),
            "n_header": sum(1 for b in blocks if b["zone"] == "header"),
            "n_footer": sum(1 for b in blocks if b["zone"] == "footer"),
        })

    confirm_headers(all_blocks)

    by_page = {}
    for b in all_blocks:
        by_page.setdefault(b["page"], []).append(b)
    for page_no, blocks in by_page.items():
        blocks.sort(key=lambda b: b["order"])
        body = [b for b in blocks if b["zone"] == "body"]
        auxiliary = [b for b in blocks if b["zone"] != "body"]
        for directory, selected in ((pages_dir, body), (os.path.join(outdir, "aux_pages"), auxiliary)):
            if not selected:
                continue
            os.makedirs(directory, exist_ok=True)
            buf, pos = [], 0
            for b in selected:
                b["char_start"] = pos
                b["char_end"] = pos + len(b["text"])
                pos = b["char_end"] + 2
                buf.append(b["text"])
            with open(os.path.join(directory, "P%03d.txt" % page_no), "w", encoding="utf-8") as fh:
                fh.write("\n\n".join(buf))

    kept = [b for b in all_blocks if b["zone"] == "body" and len(b["text"]) >= MIN_BLOCK_CHARS]
    dropped = [b for b in all_blocks if b["zone"] == "body" and len(b["text"]) < MIN_BLOCK_CHARS]

    # 乱码字体：文本层存在、偏移也能对齐，但字符不可读。必须按页标出，不得"猜改"。
    for meta in pages_meta:
        p = os.path.join(pages_dir, "P%03d.txt" % meta["page"])
        txt = ""
        if os.path.isfile(p):
            with open(p, encoding="utf-8", errors="replace") as fh:
                txt = fh.read()
        ratio = garbage_ratio(txt)
        meta["garbage_ratio"] = round(ratio, 4)
        meta["font_mapping_suspect"] = bool(ratio > 0.02)
        if meta["font_mapping_suspect"]:
            meta["usable_for_sequencing"] = False
    result = {
        "status": "success" if kept else "failed",
        "error": None if kept else {
            "code": "no_text_layer", "stage": "extract_text",
            "page": pages_meta[0]["page"] if pages_meta else None,
            "message": "页面存在但抽不出正文块（扫描件或纯图形页）"},
        "ocr_available": False,
        "pdf": os.path.basename(pdf_path),
        "geometry": bool(geometry),
        "backend": backend if geometry else "layout",
        "n_pages": len(pages_meta),
        "n_blocks_total": len(all_blocks),
        "n_blocks_body": len(kept),
        "n_dropped_noise": len(dropped),
        "n_header_footer": len(all_blocks) - len(kept) - len(dropped),
        "auxiliary_blocks": [{k: v for k, v in b.items() if not k.startswith("_")}
                             for b in all_blocks if b["zone"] != "body"],
        "table_blocks": dropped,
        "two_column_pages": sum(1 for p in pages_meta if p.get("n_columns") == 2),
        "pages": pages_meta,
        "blocks": [
            dict({k: b[k] for k in ("block_id", "page", "order", "band", "region", "column",
                                    "zone", "bbox", "kind_guess", "kind_basis", "n_lines",
                                    "dehyphenated", "word_spans", "text") if k in b},
                 **({"char_start": b["char_start"], "char_end": b["char_end"]}
                    if "char_start" in b else {}))
            for b in kept
        ],
        "warnings": warnings,
    }
    with open(os.path.join(outdir, "blocks.json"), "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(outdir, "blocks.jsonl"), "w", encoding="utf-8") as fh:
        for b in result["blocks"]:
            fh.write(json.dumps(b, ensure_ascii=False) + "\n")
    with open(os.path.join(outdir, "layout_report.json"), "w", encoding="utf-8") as fh:
        json.dump({"pdf": result["pdf"], "geometry": result["geometry"],
                   "pages": pages_meta, "warnings": warnings}, fh, ensure_ascii=False, indent=1)
    return result


def main(argv=None):
    ap = argparse.ArgumentParser(description="PDF -> ordered blocks with page/bbox/column")
    ap.add_argument("--pdf", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-pages", type=int, default=0)
    args = ap.parse_args(argv)
    if not os.path.isfile(args.pdf):
        print(json.dumps({"status": "failed", "reason": "pdf not found"}, ensure_ascii=False))
        return 2
    res = build(args.pdf, args.out, args.max_pages)
    print(json.dumps({k: res[k] for k in ("status", "n_pages", "n_blocks_body",
                                          "two_column_pages", "geometry", "warnings")
                      if k in res}, ensure_ascii=False))
    return 0 if res.get("status") == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
