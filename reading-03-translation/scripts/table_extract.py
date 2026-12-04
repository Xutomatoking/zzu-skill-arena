"""Recover ruled table cells with anchors in the existing PDF block index."""
import re


def cell_anchor(page, box, blocks):
    words = page.get_text("words", clip=box, sort=True)
    if not words:
        return None
    pattern = r"(?<!\S)" + r"\s+".join(re.escape(word[4]) for word in words) + r"(?!\S)"
    word_box = [min(w[0] for w in words), min(w[1] for w in words),
                max(w[2] for w in words), max(w[3] for w in words)]
    hits = []
    for block in blocks:
        x0, y0, x1, y1 = block["bbox"]
        if not (x0 - 3 <= word_box[0] and y0 - 3 <= word_box[1]
                and x1 + 3 >= word_box[2] and y1 + 3 >= word_box[3]):
            continue
        for match in re.finditer(pattern, block["text"]):
            start = block["char_start"] + match.start()
            hits.append({"page_index": block["page"], "block_id": block["block_id"],
                         "char_start": start, "char_end": start + len(match[0]),
                         "text": match[0], "quote": match[0]})
    return hits[0] if len(hits) == 1 else None


def extract_tables(pdf, index, uncertainty):
    try:
        import pymupdf
    except ImportError:
        uncertainty.append({"item": "tables", "reason": "带边框表格定位需要 PyMuPDF。"})
        return []

    tables = []
    blocks_by_page = {}
    for block in index["blocks"]:
        blocks_by_page.setdefault(block["page"], []).append(block)
    with pymupdf.open(pdf) as doc:
        for page in doc:
            if not hasattr(page, "find_tables"):
                uncertainty.append({"item": "tables", "reason": "当前 PyMuPDF 版本不支持表格定位。"})
                return []
            page_no = page.number + 1
            blocks = blocks_by_page.get(page_no, [])
            captions = [b for b in blocks if b["kind_guess"] == "caption_guess"
                        and re.match(r"table\s+(?:[A-Z]?\d+|[IVXLCDM]+)\b", b["text"], re.I)]
            try:
                detected = page.find_tables(strategy="lines").tables
            except (ValueError, RuntimeError) as exc:
                uncertainty.append({"item": "tables", "code": "table_structure_unclear",
                                    "page_index": page_no, "reason": f"表格定位失败：{exc}"})
                continue
            for table in detected:
                x0, y0, x1, _ = table.bbox
                nearby = [b for b in captions if 0 <= y0 - b["bbox"][3] <= 48
                          and b["bbox"][2] > x0 and b["bbox"][0] < x1]
                if not nearby or table.col_count < 2 or table.row_count < 2:
                    continue
                caption = max(nearby, key=lambda b: b["bbox"][3])
                captions.remove(caption)
                rows, seen = [], set()
                for row_no, row in enumerate(table.rows):
                    cells = []
                    for col, box in enumerate(row.cells):
                        anchor = cell_anchor(page, box, blocks) if box is not None else None
                        if anchor:
                            key = (anchor["block_id"], anchor["char_start"], anchor["char_end"])
                            if key in seen:
                                continue
                            seen.add(key)
                            cells.append({"col": col, **anchor})
                    rows.append({"row": row_no, "cells": cells})
                if any(len(row["cells"]) != table.col_count for row in rows):
                    uncertainty.append({"item": caption["block_id"], "code": "table_structure_unclear",
                                        "page_index": page_no, "reason": "至少一格无法唯一重切。"})
                    continue
                tables.append({"table_id": f"table:{caption['block_id']}", "page_index": page_no,
                               "caption_block": caption["block_id"], "caption": caption["text"],
                               "cols": table.col_count, "n_cols": table.col_count,
                               "n_rows": table.row_count, "rows": rows,
                               "structure_evidence": {"basis": "ruled_grid",
                                                      "column_x": [box[0] for box in table.rows[0].cells],
                                                      "row_y": [row.bbox[1] for row in table.rows]}})
            for caption in captions:
                uncertainty.append({"item": caption["block_id"], "code": "table_structure_unclear",
                                    "page_index": page_no, "reason": "未找到可核验的有框表格。"})
    if not tables and not any(u.get("code") == "table_structure_unclear" for u in uncertainty):
        uncertainty.append({"item": "tables", "code": "table_structure_unclear",
                            "reason": "没有定位到带题注与可重切单元格的有框表格。"})
    return tables
