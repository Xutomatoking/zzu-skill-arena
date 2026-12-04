"""从带字符偏移的词框推导表格及跨页行，不修改阅读顺序。"""
from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from itertools import islice
import re
from statistics import median

from derive_semantics import _anchor, heading_level


CAPTION = re.compile(
    r"^(?:((?:supplementary\s+)?table)\s+([sS]?\d+[a-z]?|[ivxlcdm]+)\b"
    r"|((?:附)?表)\s*(\d+|[一二三四五六七八九十]+))", re.I)
CONTINUED = re.compile(r"\b(?:cont\.?|continued)\b|续表|（续）", re.I)
NUMBER = re.compile(r"[+−-]?(?:\d+(?:[.,]\d+)*|\.\d+)(?:[eE][+−-]?\d+)?(?:\(\d+\)|[%°◦])?")
BASIS = "bbox_x_projection+bbox_y_projection"
UNCAPTIONED_BASIS = BASIS + "+uncaptioned_grid"


def table_number(block):
    match = CAPTION.match(block["text"])
    if match:
        en, number, zh, cn_number = match.groups()
        tail = block["text"][match.end():].strip()
        if (not tail or tail[0] in ".．:：—–-(" or tail[0].isupper()
                or CONTINUED.match(tail) or zh):
            return (en or zh).lower().split()[0], (number or cn_number).lower()
    return None


def word_lines(blocks, left=0, right=float("inf")):
    """按词框的 y 中心聚行，并保留词的区块与字符区间。"""
    words = []
    for block in blocks:
        if block.get("kind_guess") == "caption_guess" or table_number(block):
            continue
        # 兼容旧索引：没有词框时，独立小块仍可作为一个候选格。
        spans = block.get("word_spans")
        if spans is None and block.get("n_lines", 1) == 1:
            spans = [[0, len(block["text"]), *block["bbox"]]]
        words.extend((block, *span) for span in spans or []
                     if left <= (span[2] + span[4]) / 2 <= right)
    groups = []
    center = height = 0
    for word in sorted(words, key=lambda w: (w[4] + w[6], w[3])):
        y = (word[4] + word[6]) / 2
        h = word[6] - word[4]
        if not groups or abs(y - center) > max(2.0, min(h, height) * 0.45):
            groups.append([])
            center, height = y, h
        groups[-1].append(word)
    for line in groups:
        yield (median(w[4] for w in line), median(w[6] for w in line),
               sorted(line, key=lambda w: w[3]))


def anchored_cells(groups):
    cells = []
    for group in groups:
        block, start, end, x0, _, x1, _ = group[0]
        for following in group[1:]:
            if (following[0] is not block or following[1] < end
                    or block["text"][end:following[1]].strip()):
                return []
            end = following[2]
            x1 = max(x1, following[5])
        value = block["text"][start:end]
        anchor = _anchor(block)
        anchor.update(text=value, quote=value, char_start=block["char_start"] + start,
                      char_end=block["char_start"] + end)
        cells.append((x0, x1, anchor))
    return cells


def projected_lines(lines):
    """以每行 x 投影中的空隙切格。"""
    rows = []
    for y0, y1, line in lines:
        height = median(w[6] - w[4] for w in line)
        groups_x = []
        last = None
        for word in line:
            gap = word[3] - last[5] if last is not None else float("inf")
            if (gap >= max(7, height * 0.85)
                    or (gap >= height * 0.45 and last is not None
                        and all(NUMBER.fullmatch(w[0]["text"][w[1]:w[2]]) for w in (last, word)))):
                groups_x.append([])
            groups_x[-1].append(word)
            last = word
        rows.append((y0, y1, anchored_cells(groups_x)))
    return sorted(rows, key=lambda row: row[0])


def aligned(left, right):
    return len(left) == len(right) and all(
        min(abs(a[0] - b[0]), abs(a[1] - b[1]),
            abs(a[0] + a[1] - b[0] - b[1]) / 2) <= 8 for a, b in zip(left, right))


def grid(lines, boundary, direction=1, max_gap=52, minimum=2):
    """从题注或页首向表内扩展，遇到行距跳变或列不匹配即结束。"""
    ordered = lines if direction == 1 else reversed(lines)
    selected = []
    for row in ordered:
        y0, y1, cells = row
        gap = (y0 - boundary) if direction == 1 else (boundary - y1)
        if gap < (-5 if selected else -4):
            continue
        if (gap > (max_gap if not selected else max(14, (y1 - y0) * 1.7))
                or len(cells) < 2 or (selected and not aligned(selected[0][2], cells))
                or any(len(cell[2]["text"].split()) >= 3 and
                       all(NUMBER.fullmatch(token) for token in cell[2]["text"].split())
                       for cell in cells)):
            break
        selected.append(row)
        boundary = y1 if direction == 1 else y0
    if len(selected) < minimum:
        return []
    return sorted(selected, key=lambda row: row[0])


def column_boxes(rows):
    """把对齐行中同一列的起点、终点分别聚为中位数。"""
    return [(median(cell[0] for cell in column), median(cell[1] for cell in column))
            for column in zip(*(row[2] for row in rows))]


def table_record(table_id, caption, projected, page, *, image=None, columns=None):
    record = {"table_id": table_id, "page_index": page, "inferred": True}
    if caption is not None:
        anchor = _anchor(caption)
        record.update(caption=caption["text"], caption_block=anchor["block_id"], **anchor)
    if image is not None:
        record.update(structure="image_only", image_bbox=image)
    if projected:
        columns = column_boxes(projected) if columns is None else columns
        record.update(
            n_rows=len(projected), n_cols=len(columns), page_end=page,
            rows=[{"row": i, "cells": [dict(cell, col=cell.get("col", j))
                                       for j, (_, _, cell) in enumerate(row)]}
                  for i, (_, _, row) in enumerate(projected)],
            structure_evidence={
                "column_x": [round(left, 1) for left, _ in columns],
                "row_y": [row[0] for row in projected], "page_index": page,
                "basis": UNCAPTIONED_BASIS if caption is None else BASIS,
            },
        )
    return record


def image_boxes(pdf):
    """读取实际显示的栅格范围。这个可选步骤与文字后端独立。"""
    try:
        import pymupdf
        with pymupdf.open(pdf) as doc:
            if not doc.needs_pass:
                return {p.number + 1: [item["bbox"] for item in p.get_image_info()]
                        for p in doc}
    except (ImportError, OSError, ValueError, RuntimeError):
        pass
    return {}


def nearby_image(caption, boxes):
    x0, y0, x1, y1 = caption["bbox"]
    candidates = [(max(top - y1, y0 - bottom), (left, top, right, bottom))
                  for left, top, right, bottom in boxes
                  if right - left >= 65 and bottom - top >= 22
                  and min(x1, right) > max(x0, left)
                  and -3 <= max(top - y1, y0 - bottom) <= 55]
    return min(candidates)[1] if candidates else None


def number_profile(rows):
    if not rows:
        return set()
    return set.intersection(*(
        {cell.get("col", i) for i, cell in enumerate(row) if NUMBER.fullmatch(cell["text"])}
        for row in rows
    ))


def cell_keys(row):
    return {(c["block_id"], c["char_start"], c["char_end"]) for _, _, c in row[2]}


def column_cuts(columns):
    centers = [(left + right) / 2 for left, right in columns]
    return [(left + right) / 2 for left, right in zip(centers, centers[1:])]


def cut_by_columns(row, words, cuts):
    groups = defaultdict(list)
    for word in words[row[:2]]:
        groups[bisect_right(cuts, (word[3] + word[5]) / 2)].append(word)
    cells = anchored_cells(groups.values())
    return (*row[:2], [(left, right, dict(cell, col=col))
                       for col, (left, right, cell) in zip(groups, cells)])


def numeric_columns(row):
    return {i for i, (_, _, cell) in enumerate(row[2]) if NUMBER.fullmatch(cell["text"])}


def recover_panel(lines, words, start):
    """由连续数据行学习列位，再用列位切开紧排表头和距离行。"""
    for header_i in range(start, min(start + 2, len(lines) - 3)):
        header = lines[header_i]
        first = lines[header_i + 1]
        width = len(first[2])
        minimum_numeric = max(2, (width + 1) // 2)
        numeric = numeric_columns(first)
        if len(numeric) < minimum_numeric or not -4 <= first[0] - header[1] <= 14:
            continue
        body = [first]
        for row in islice(lines, header_i + 2, None):
            common = numeric & numeric_columns(row)
            if (not -4 <= row[0] - body[-1][1] <= 14
                    or len(common) < minimum_numeric or not aligned(first[2], row[2])):
                break
            numeric = common
            body.append(row)
        if len(body) < 3:
            continue
        columns = column_boxes(body)
        cuts = column_cuts(columns)
        header = cut_by_columns(header, words, cuts)
        if len(header[2]) != width or any(
                len(cell["text"].split()) > 6 or not any(ch.isalpha() for ch in cell["text"])
                for _, _, cell in header[2]):
            continue
        panel = [header, *body]
        if header_i > start:
            y0, y1, groups = lines[start]
            if (not 0 < len(groups) < width or not -4 <= header[0] - y1 <= 14
                    or not all(any(ch.isalpha() for ch in cell["text"]) for _, _, cell in groups)
                    or groups[0][0] < columns[0][0] - 8 or groups[-1][1] > columns[-1][1] + 8):
                continue
            # 组标题覆盖相邻列时，保留同一可重切的字符区间。
            group_cells = []
            next_col = 0
            for left, right, cell in groups:
                col = bisect_right(cuts, left)
                end_col = bisect_right(cuts, right)
                if col < next_col:
                    break
                next_col = end_col + 1
                anchor = dict(cell, col=col)
                if end_col > col:
                    anchor["colspan"] = end_col - col + 1
                group_cells.append((left, right, anchor))
            else:
                panel.insert(0, (y0, y1, group_cells))
            if len(group_cells) != len(groups):
                continue
        end = header_i + len(body) + 1
        if end < len(lines) and -4 <= lines[end][0] - body[-1][1] <= 14:
            tail = cut_by_columns(lines[end], words, cuts)
            cells = [c for _, _, c in tail[2]]
            if (width - 1 <= len(cells) <= width and cells[0]["col"] == 0
                    and any(ch.isalpha() for ch in cells[0]["text"])
                    and all(NUMBER.fullmatch(c["text"]) for c in cells[1:])):
                panel.append(tail)
                end += 1
        return panel, columns, end
    return None


def recover_panels(lines, word_rows, bottom):
    """同一题注下相邻的独立列网格各保留各自的投影。"""
    words = {(top, end): line for top, end, line in word_rows}
    start = 0
    gap = 52
    while start < len(lines) and -4 <= lines[start][0] - bottom <= gap:
        found = recover_panel(lines, words, start)
        if found is None:
            break
        panel, columns, start = found
        yield panel, columns
        bottom = panel[-1][1]
        gap = 18


def uncaptioned_grids(lines, used):
    """无题注时要求简短文字表头和稳定的数值列作为补充证据。"""
    lines = [row for row in lines if not used.intersection(cell_keys(row))]
    end = 0
    for i, (y, _, header) in enumerate(lines):
        if (i < end or len(header) < 2
                or any(len(cell["text"].split()) > 6 or
                       not any(ch.isalpha() for ch in cell["text"]) for _, _, cell in header)):
            continue
        rows = grid(islice(lines, i, None), y, max_gap=1)
        minimum = 4 if len(header) == 2 else 3
        if len(rows) >= minimum and number_profile(
                [[cell for _, _, cell in row[2]] for row in rows[1:]]):
            end = i + len(rows)
            yield rows


def merge_segment(table, segment, proof):
    page = segment["structure_evidence"]["page_index"]
    table.setdefault("continuations", []).append({
        "segment_id": segment["table_id"], "continues_from": (
            table["continuations"][-1]["segment_id"] if table.get("continuations")
            else table["table_id"]),
        "continuation_evidence": proof, "page_index": page,
        "first_row": len(table["rows"]), "structure_evidence": segment["structure_evidence"],
    })
    offset = len(table["rows"])
    table["rows"].extend(dict(row, row=offset + i) for i, row in enumerate(segment["rows"]))
    table["n_rows"] = len(table["rows"])
    table["page_end"] = page


def derive_tables(index, pdfs):
    tables, fragments, issues = [], [], []
    next_table = 1
    by_source = defaultdict(lambda: defaultdict(list))
    for b in index["blocks"] + index.get("table_blocks", []):
        by_source[b["source"]][b["page"]].append(b)

    for (source, info), pdf in zip(index["sources"].items(), pdfs):
        if not info["geometry"]:
            continue
        images = image_boxes(pdf)
        previous = None
        for meta in info["pages"]:
            page = meta["page"]
            blocks = by_source[source][page]
            captions = sorted((b for b in blocks if table_number(b)), key=lambda b: b["bbox"][1])
            words = list(word_lines(blocks))
            lines = projected_lines(words)
            gutter = meta.get("gutter_x")
            used = set()
            last = None
            # 无题注的次页仅在前表结束于上一页且本页从表格行开始时参与判定。
            candidates = list(captions)
            if previous and page == previous[0] + 1:
                at_end = previous[4]
                first_boundary = min((b["bbox"][1] for b in blocks), default=0)
                starts_near_top = first_boundary <= meta.get("height", 800) * 0.3
                if (at_end and lines and lines[0][0] <= first_boundary + 2
                        and starts_near_top):
                    candidates.insert(0, None)
            for caption in candidates:
                explicit = caption is not None
                repeated = previous and page == previous[0] + 1 and (
                    not explicit or table_number(caption) == table_number(previous[1]))
                cap = caption if explicit else previous[1]
                table_id = f"{source}:T{next_table}:p{page}:{cap['order']}"
                available = [r for r in lines if not used.intersection(cell_keys(r))]
                recovered = []
                columns = None
                if explicit:
                    y0, y1 = caption["bbox"][1::2]
                    before = max((c["bbox"][3] for c in captions if c["bbox"][3] <= y0),
                                 default=0)
                    after = min((c["bbox"][1] for c in captions if c["bbox"][1] >= y1),
                                default=float("inf"))
                    possible = [(available, words)]
                    if gutter and (cap["bbox"][2] <= gutter or cap["bbox"][0] >= gutter):
                        left, right = ((0, gutter) if cap["bbox"][2] <= gutter
                                       else (gutter, float("inf")))
                        local_words = list(word_lines(blocks, left, right))
                        possible.append(([r for r in projected_lines(local_words)
                                          if not used.intersection(cell_keys(r))], local_words))
                    minimum = 1 if repeated else 2
                    projected = max(
                        (grid([r for r in option if r[1] <= after], y1, minimum=minimum)
                         or grid([r for r in option if r[0] >= before], y0, -1, minimum=minimum)
                         for option, _ in possible), key=len)
                    if not repeated:
                        recovered = max(
                            (list(recover_panels(
                                [row for row in option if row[0] >= y1 - 4 and row[1] <= after],
                                option_words, y1))
                             for option, option_words in possible),
                            key=lambda panels: sum(len(panel) for panel, _ in panels))
                        if sum(len(panel) for panel, _ in recovered) <= len(projected):
                            recovered = []
                        elif len(recovered) == 1:
                            projected, columns = recovered[0]
                else:
                    projected = grid(available, first_boundary, minimum=1)
                    if not projected:
                        continue
                    first_text = " ".join(cell["text"] for _, _, cell in projected[0][2])
                    if heading_level({"text": first_text})[1] == "numbered":
                        continue
                label = f"{source} 第 {page} 页 {cap['text']}"
                if len(recovered) > 1:
                    for i, (panel, panel_columns) in enumerate(recovered, 1):
                        tables.append(table_record(f"{table_id}:panel{i}", cap, panel, page,
                                                   columns=panel_columns))
                        for row in panel:
                            used.update(cell_keys(row))
                    next_table += 1
                    if CONTINUED.search(cap["text"]):
                        issues.append({"item": label, "code": "table_continuation_unverified",
                                       "why": "题注下存在多组独立列位，无法确认续接关系"})
                    continue
                image = nearby_image(cap, images.get(page, [])) if explicit and not projected else None
                segment = table_record(table_id, cap, projected, page, image=image, columns=columns)
                if not projected:
                    fragments.append(segment)
                    next_table += 1
                    code = "no_text_layer" if image else "table_structure_unclear"
                    issues.append({"item": label, "code": code,
                                   "why": ("image_only：题注附近的栅格区域无可重切表格行"
                                           if image else "题注附近未找到可重切且重复对齐的列起点，"
                                                         "无法确认行列对应关系")})
                elif repeated:
                    old_rows, old_table = previous[2:4]
                    old_header = [c["text"].casefold() for c in old_table["rows"][0]["cells"]]
                    new_first = [c[2]["text"].casefold() for c in projected[0][2]]
                    profile = number_profile([r["cells"] for r in old_table["rows"][1:]])
                    next_profile = number_profile([[c[2] for c in r[2]] for r in projected])
                    no_header = (old_header != new_first and bool(profile)
                                 and profile <= next_profile)
                    segment_top = min(cap["bbox"][1], projected[0][0]) if explicit else projected[0][0]
                    at_start = starts_near_top and segment_top <= first_boundary + 2
                    if at_start and no_header and aligned(old_rows[-1][2], projected[0][2]):
                        proof = _anchor(cap) if explicit else projected[0][2][0][2]
                        merge_segment(old_table, segment, proof)
                        segment = old_table
                    else:
                        tables.append(segment)
                        next_table += 1
                        issues.append({"item": label, "code": "table_continuation_unverified",
                                       "why": "次页起始位置、列位或首行类型未能确认，保留两段"})
                else:
                    tables.append(segment)
                    next_table += 1
                if repeated and not projected:
                    issues.append({"item": label, "code": "table_continuation_unverified",
                                   "why": "续表片段缺少可核验的行列，保留题注"})
                elif not repeated and explicit and CONTINUED.search(cap["text"]):
                    issues.append({"item": label, "code": "table_continuation_unverified",
                                   "why": "未找到可关联的上一页同号表"})
                if projected:
                    for row in projected:
                        used.update(cell_keys(row))
                    if last is None or projected[-1][1] >= last[2][-1][1]:
                        last = (page, cap, projected, segment,
                                not any(r[0] > projected[-1][1] + 2 for r in lines))
            if not captions:
                for projected in uncaptioned_grids(lines, used):
                    table_id = f"{source}:T{next_table}:p{page}"
                    tables.append(table_record(table_id, None, projected, page))
                    next_table += 1
            previous = last
    return tables, fragments, issues
