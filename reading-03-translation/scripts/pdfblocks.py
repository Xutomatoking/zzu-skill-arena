#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""pdfblocks.py — 把 PDF 变成"按阅读顺序排列的区块索引"，供 Agent 只读不猜。

与 kgcore.discovery 的分工（不要在这里重写已经有的东西）：
* 复用 `kgcore.discovery` 的 pdftotext 调用和 Python PDF 后端；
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
from html.parser import HTMLParser

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from kgcore import discovery                                    # noqa: E402
from kgcore.util import norm_space                              # noqa: E402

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


# --------------------------------------------------------------------------
# 版面：栏、带、阅读顺序
# --------------------------------------------------------------------------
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
        # 居中的独立页码可能跨过页脚分界，即使整个区块并未落在页脚内。
        centered_page_number = (x0 <= width / 2 <= x1 and y1 / height >= FOOTER_ZONE
                                and PAGE_NO.fullmatch(b["text"]))
        zone = ("header" if y1 / height <= HEADER_ZONE
                else "footer" if y0 / height >= FOOTER_ZONE or centered_page_number else "body")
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
    """Extract per-page word boxes with PyMuPDF."""
    head, tail = _sniff(pdf_path)
    if b"%PDF" not in head or b"%%EOF" not in tail:
        return [], "PyMuPDF: missing PDF header or trailer"

    def box_union(boxes):
        return [min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes)]

    try:
        with discovery.open_mupdf(pdf_path) as doc:
            if doc.needs_pass:
                return [], "PyMuPDF: password required"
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
            if any(raw for _, _, _, raw in pages):
                return pages, ""
            return [], "PyMuPDF: no extractable text"
    except Exception as exc:  # 可选后端的加载或抽取失败均可降级
        return [], "PyMuPDF: %s" % exc


def read_pypdf(pdf_path):
    """Index plain-text lines using page-relative ordering placeholders."""
    try:
        texts = discovery.read_pypdf_pages(pdf_path)
    except Exception as exc:  # 可选后端的加载或抽取失败均可报告
        return [], "pypdf: %s" % exc
    if not any(text.strip() for text in texts):
        return [], "pypdf: no extractable text"

    pages = []
    for page_no, text in enumerate(texts, 1):
        lines = [line for line in text.splitlines() if line.strip()]
        raw = []
        height = max(792.0, len(lines) * 18.0)
        for i, line in enumerate(lines):
            y = height * (0.08 + 0.84 * i / len(lines))
            box = [0.0, y, 612.0, y + 12.0]
            raw.append({"b": box, "lines": [{"b": box, "words": [{"t": line, "b": box}]}]})
        pages.append((page_no, 612.0, height, raw))
    return pages, ""


def build(pdf_path, outdir, max_pages=0):
    os.makedirs(outdir, exist_ok=True)
    work = os.path.join(outdir, "_raw")
    os.makedirs(work, exist_ok=True)
    pages_dir = os.path.join(outdir, "pages")
    os.makedirs(pages_dir, exist_ok=True)
    warnings = []

    xhtml = os.path.join(work, "bbox.xhtml")
    ok, why = discovery.run_pdftotext(pdf_path, xhtml, mode="bbox_layout")
    page_lines = []
    if ok:
        try:
            page_lines = parse_xhtml(xhtml)
            if not all(w > 0 and h > 0 for _, w, h, _ in page_lines) or not any(
                    raw for _, _, _, raw in page_lines):
                page_lines, why = [], "pdftotext: no usable text boxes"
        except (OSError, ValueError, AssertionError) as exc:
            why = "pdftotext: %s" % exc
    backend = "poppler"
    reasons = []
    if not page_lines:
        reasons.append(why)
        page_lines, why = read_mupdf(pdf_path)
        backend = "pymupdf"
    if not page_lines:
        reasons.append(why)
        page_lines, why = read_pypdf(pdf_path)
        backend = "pypdf"
    if not page_lines:
        message = "；".join([*reasons, why])
        return {"status": "failed", "pdf": os.path.basename(pdf_path),
                "error": {"code": "no_pdf_backend", "stage": "extract_text", "page": None,
                          "message": message},
                "geometry": False, "n_pages": 0, "n_blocks_body": 0,
                "pages": [], "blocks": [], "warnings": ["no_pdf_backend: " + message]}

    geometry = backend != "pypdf"
    if not geometry:
        warnings.append("geometry unavailable: pypdf text (column order unverified)")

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
        blocks, gutter, cross, y_split, mode = build_page_blocks(
            page_no, w, h, raw, min_gutter_line)
        for b in blocks:
            b["page"] = page_no
            b["block_id"] = "p%03db%03d" % (page_no, b["order"])
        all_blocks.extend(blocks)
        all_lines = [ln for rb in raw for ln in rb["lines"]]
        narrow = [ln for ln in all_lines
                  if (ln["b"][2] - ln["b"][0]) / w < FULL_WIDTH_RATIO]
        share = len(narrow) / len(all_lines) if all_lines else 0.0
        # 找不到装订线时：几乎全是窄行（密集正文）才说明"可能漏判双栏"，隔离它；
        # 窄行只占六成、其余是通栏表格/公式的页面，就是单栏，不标记。
        suspicious = bool(gutter is None and share >= 0.80 and cross > 0)
        ambiguous = suspicious or not geometry
        mode = mode if gutter else ("suspicious" if suspicious else None)
        pages_meta.append({
            "page": page_no, "width": round(w, 1), "height": round(h, 1),
            "n_columns": 2 if gutter else 1, "gutter_x": round(gutter, 1) if gutter else None,
            "gutter_mode": mode,
            "flow_start_y": round(y_split, 1) if y_split else None,
            "crossing_lines": cross,
            "narrow_lines": len(narrow),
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
        "backend": backend,
        "n_pages": len(pages_meta),
        "n_blocks_total": len(all_blocks),
        "n_blocks_body": len(kept),
        "n_dropped_noise": len(dropped),
        "n_header_footer": len(all_blocks) - len(kept) - len(dropped),
        "auxiliary_blocks": [{k: v for k, v in b.items() if not k.startswith("_")}
                             for b in all_blocks if b["zone"] != "body"],
        "two_column_pages": sum(1 for p in pages_meta if p.get("n_columns") == 2),
        "pages": pages_meta,
        "blocks": [
            dict({k: b[k] for k in ("block_id", "page", "order", "band", "region", "column",
                                    "zone", "bbox", "kind_guess", "kind_basis", "n_lines",
                                    "dehyphenated", "text") if k in b},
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
