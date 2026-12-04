"""验证原文声明与 PDF 锚点；推断只核对留痕。"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys

from derive_tables import UNCAPTIONED_BASIS, table_number

CODES = {
    "no_text_layer", "garbled_text", "font_mapping_suspect", "password_required",
    "malformed_pdf", "dependency_missing", "timeout", "table_structure_unclear",
    "table_continuation_unverified", "equation_not_recoverable", "column_order_unverified",
    "page_label_unreadable", "not_in_document", "input_missing", "semantic_review_pending",
    "answers_invalid", "contract_field_missing",
}
BLOCKING_CODES = {
    "input_missing", "no_text_layer", "encrypted", "corrupt", "pdf_unreadable",
    "password_required", "malformed_pdf", "dependency_missing", "timeout",
    "contract_field_missing",
}
ALIASES = {
    "正文": "body", "章节": "sections", "表格": "tables", "公式": "equations",
    "行内公式": "inline_equations",
    "证据": "evidence", "不确定项": "undetermined", "题名": "title", "标题": "title",
    "作者": "authors", "摘要": "abstract", "图": "figures", "参考文献": "references",
    "页眉页脚": "headers_footers", "版面": "layout", "单位": "affiliations",
    "表格片段": "table_fragments",
}
ROOT_FIELDS = {
    "case_id", "status", "content", "evidence", "layout", "undetermined", "limitations",
    "error", "_mode", "contract", "answers",
}
STANDARD_FIELDS = {
    "title", "authors", "affiliations", "abstract", "sections", "body", "figures",
    "tables", "table_fragments", "headers_footers", "running_heads", "equations", "inline_equations",
    "references",
}
ANCHOR = {"page_index", "block_id", "char_start", "char_end", "quote"}
DERIVATIONS = {"summary", "inference", "calculation", "normalization"}
BLOCK_ID = re.compile(r"(?:[A-Za-z0-9]+:)?p[0-9]{3,}b[0-9]{3,}")


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def present(value):
    return value is not None and (not isinstance(value, (str, dict, list))
                                  or bool(value.strip() if isinstance(value, str) else value))


def content_value(content, key):
    canonical = ALIASES.get(key, key)
    fallback = content.get("running_heads") if canonical == "headers_footers" else None
    return content.get(key, content.get(canonical, fallback))


def not_reported(field, value, path):
    if value != "not_reported":
        return False
    if field == "authors" and re.fullmatch(r"content\.\w+\[\d+\]\.affiliation", path):
        return True
    return field in {"title", "abstract", "authors", "running_heads"} and bool(
        re.fullmatch(r"content\.\w+", path))


def member(path, key):
    return (f"{path}.{key}" if key.isidentifier()
            else f"{path}[{json.dumps(key, ensure_ascii=False)}]")


def verify(index, result, base, *, candidate=False):
    failures = []
    checked = verified = 0
    by_id = defaultdict(list)
    for group in ("blocks", "auxiliary_blocks", "table_blocks"):
        for block in index.get(group, []):
            bid = block["block_id"]
            by_id[bid].append(block)
            if block.get("source"):
                by_id[f'{block["source"]}:{bid}'].append(block)
    cache = {}

    def anchor(ev, path):
        nonlocal checked, verified
        checked += 1
        if not isinstance(ev, dict) or not ANCHOR <= ev.keys():
            failures.append(f"{path}: 锚点字段不全")
            return None
        bid, page = ev["block_id"], ev["page_index"]
        start, end, quote = ev["char_start"], ev["char_end"], ev["quote"]
        hits = by_id.get(bid, []) if isinstance(bid, str) and BLOCK_ID.fullmatch(bid) else []
        if len(hits) != 1 or type(page) is not int or page < 1 or page != hits[0]["page"]:
            failures.append(f"{path}: 区块缺失、跨篇歧义或物理页不匹配")
            return None
        block = hits[0]
        if (type(start) is not int or type(end) is not int or not nonblank(quote)
                or not block.get("char_start", -1) <= start < end <= block.get("char_end", -1)):
            failures.append(f"{path}: 引文为空或偏移超出区块")
            return None
        sid = block.get("source")
        source = index.get("sources", {}).get(sid, {})
        if source and page > source.get("n_pages", 0):
            failures.append(f"{path}: 物理页超出来源范围")
            return None
        folder = "aux_pages" if block.get("zone", "body") != "body" else "pages"
        key = (sid, folder, page)
        if key not in cache:
            try:
                cache[key] = (Path(base) / source.get("dir", "") / folder /
                              f"P{page:03d}.txt").read_text(encoding="utf-8")
            except (OSError, UnicodeError):
                cache[key] = ""
        local = start - block["char_start"]
        if cache[key][start:end] != quote or block["text"][local:local + len(quote)] != quote:
            failures.append(f"{path}: 页文本或区块重切与 quote 不一致")
            return None
        verified += 1
        return block

    answer_traces = 0
    if isinstance(result, dict) and "answers" in result:
        answers = result["answers"]
        if not isinstance(answers, list) or not answers:
            failures.append("answers: 必须为非空数组")
        else:
            for i, entry in enumerate(answers):
                path = f"answers[{i}]"
                if (not isinstance(entry, dict) or set(entry) != {"question", "answer", "evidence"}
                        or not nonblank(entry["question"])
                        or not (nonblank(entry["answer"]) or type(entry["answer"]) is int)
                        or not isinstance(entry["evidence"], list) or not entry["evidence"]):
                    failures.append(f"{path}: 需要问题、答案和非空证据数组")
                    continue
                verified_before = verified
                for j, ev in enumerate(entry["evidence"]):
                    location = f"{path}.evidence[{j}]"
                    if (not isinstance(ev, dict) or set(ev) != {"page_index", "block_id", "quote"}
                            or not nonblank(ev["block_id"]) or not nonblank(ev["quote"])):
                        failures.append(f"{location}: 需要页码、区块和引文")
                        continue
                    hits = by_id.get(ev["block_id"], [])
                    offset = hits[0]["text"].find(ev["quote"]) if len(hits) == 1 else -1
                    if offset < 0:
                        failures.append(f"{location}: 引文未在唯一对应的区块中找到")
                        continue
                    start = hits[0]["char_start"] + offset
                    anchor({**ev, "char_start": start, "char_end": start + len(ev["quote"])}, location)
                if verified - verified_before == len(entry["evidence"]):
                    answer_traces += 1

    atoms = {}
    inline = defaultdict(list)
    containers = {}

    def visit(value, path, field, record=None):
        if isinstance(value, list):
            for i, item in enumerate(value):
                visit(item, f"{path}[{i}]", field, record)
            return
        if isinstance(value, dict):
            containers[path] = value
            fields = set()
            if field in STANDARD_FIELDS and ANCHOR & value.keys():
                fields |= ANCHOR | {"caption_block"}
                target = ("caption" if "caption" in value else "heading"
                          if "heading" in value and value.get("basis") != "no_heading_found"
                          else "raw_text" if field == "references" and "raw_text" in value
                          else "text")
                if "quote" in value or "char_start" in value or "char_end" in value:
                    ev = ({"quote": value["raw_text"], **value}
                          if target == "raw_text" else value)
                    block = anchor(ev, path)
                    if target not in value:
                        failures.append(f"{path}: 内联锚点缺少对应的原文字段")
                    elif block is not None:
                        inline[member(path, target)].append((ev, block))
            if field in STANDARD_FIELDS:
                fields |= metadata_fields(path, field, value, failures)
            for key, child in value.items():
                if key not in fields:
                    visit(child, member(path, key), field, value)
            return
        if value is not None:
            if not candidate and not_reported(field, value, path):
                return
            if not isinstance(value, (str, int, float, bool)) or not present(value):
                failures.append(f"{path}: 原子值为空或格式非法")
            elif isinstance(value, float) and not math.isfinite(value):
                failures.append(f"{path}: 数值必须有限")
            else:
                atoms[path] = (value, field, record)

    if not isinstance(result, dict):
        result = {}
        failures.append("结果必须是 JSON 对象")
    content = result.get("content")
    if not isinstance(content, dict):
        failures.append("content 必须是对象")
        content = {}
    elif "blocks_index" in content and content["blocks_index"] != "blocks/index.json":
        failures.append("content.blocks_index 无效")
    for key, value in content.items():
        if key == "blocks_index":
            continue
        field = ALIASES.get(key, key)
        if key in ALIASES and field in content:
            failures.append(f"content.{key}: 与规范字段 {field} 重复")
        check_field_shape(field, value, failures)
        if not present(value):
            if not candidate and result.get("status") == "success":
                failures.append(f"content.{key}: success 不能包含空字段")
            continue
        visit(value, member("content", key), field)
    for path, obj in containers.items():
        if "continuations" in obj:
            check_continuations(obj, path, anchor, by_id, failures)
        if obj.get("continuation_evidence") is not None:
            ev = obj["continuation_evidence"]
            block = anchor(ev, f"{path}.continuation_evidence")
            previous = [record for record in containers.values()
                        if record.get("table_id") == obj.get("continues_from")]
            caption_hits = by_id.get(obj.get("caption_block", ""), [])
            previous_hits = by_id.get(previous[0].get("caption_block", ""), []) if len(previous) == 1 else []
            if (block is not None and
                    (not re.search(r"continued|续表", ev["quote"], re.I)
                     or obj.get("page_index") != block["page"]
                     or len(previous) != 1 or previous[0] is obj
                     or type(previous[0].get("page_index")) is not int
                     or previous[0]["page_index"] >= block["page"]
                     or len(caption_hits) != 1 or len(previous_hits) != 1
                     or any(hits[0].get("source") != block.get("source")
                            for hits in (caption_hits, previous_hits)))):
                failures.append(f"{path}: 续表标记、物理页或前序表片段不匹配")

    roots = result.get("evidence")
    if not isinstance(roots, list):
        failures.append("evidence 必须是数组")
        roots = []
    linked = defaultdict(list)
    for i, ev in enumerate(roots):
        path = f"evidence[{i}]"
        block = anchor(ev, path)
        if block is None:
            continue
        target = ev.get("supports")
        if not isinstance(target, str) or target not in atoms:
            failures.append(f"{path}: supports 必须指向存在的原子字段")
            continue
        linked[target].append((ev, block))

    literal, derived = 0, answer_traces
    for path, (value, field, record) in atoms.items():
        references = linked[path]
        embedded = inline[path]
        if not references and not embedded:
            failures.append(f"{path}: 缺证据")
            continue
        merged_reference = (field == "references" and len(references) > 1 and len(embedded) == 1
                            and re.fullmatch(r"content\.(?:references|参考文献)\[\d+\]\.raw_text", path))
        if merged_reference:
            first, first_block = references[0]
            positions = [(ev["page_index"], block.get("order", 0), ev["char_start"])
                         for ev, block in references]
            if (any(first[key] != embedded[0][0][key] for key in ANCHOR)
                    or any(block.get("source") != first_block.get("source") for _, block in references)
                    or any(a >= b for a, b in zip(positions, positions[1:]))):
                failures.append(f"{path}: 参考文献片段的首锚点、来源或顺序不一致")
                continue
        location_evidence = references[:1] + embedded if merged_reference else references + embedded
        if not locations_match(record, location_evidence, by_id, field):
            failures.append(f"{path}: 记录定位与证据不一致")
            continue
        rules = [ev.get("derivation") for ev, _ in references]
        if any(rule is not None for rule in rules):
            equation_latex = (not candidate and field in {"equations", "inline_equations"} and record
                              and record.get("inferred") is True
                              and isinstance(value, str) and rules[0] == "normalization"
                              and re.fullmatch(r"content\.(?:equations|公式|inline_equations|行内公式)"
                                               r"\[\d+\]\.latex", path))
            if ((field in STANDARD_FIELDS and not equation_latex) or embedded
                    or not isinstance(rules[0], str) or rules[0] not in DERIVATIONS
                    or any(rule != rules[0] for rule in rules)):
                failures.append(f"{path}: 推断类型缺失、混用或用于标准原文字段")
            else:
                derived += 1
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        root_quotes = [ev["quote"] for ev, _ in references]
        if ((not merged_reference and any(ev["quote"] != text for ev, _ in embedded))
                or (root_quotes and "\n".join(root_quotes) != text)):
            failures.append(f"{path}: 字段值与绑定引文不一致")
        else:
            literal += 1

    check_result_state(result, content, failures)
    if checked == 0:
        failures.append("没有可校验的证据")
    if literal + derived == 0:
        failures.append("没有通过证据绑定的原子字段")
    return {"ok": not failures, "checked": checked, "verified": verified,
            "verified_pct": round(100 * verified / checked, 2) if checked else None,
            "literal_fields": literal, "derived_fields_trace_only": derived, "failures": failures}


def metadata_fields(path, field, record, failures):
    meta = set()
    if "page_index" in record:
        meta.add("page_index")
        if type(record["page_index"]) is not int or record["page_index"] < 1:
            failures.append(f"{path}: page_index 必须为正整数")
    if field == "body":
        meta |= {"source", "order", "bbox", "kind_guess"}
    if field == "sections":
        meta |= {"level", "basis", "inferred", "confidence"}
        if record.get("basis") == "no_heading_found" and record.get("heading") == "（未检出标题）":
            meta.add("heading")
        level = record.get("level")
        if level is not None and (type(level) is not int or level < 1):
            failures.append(f"{path}: level 必须为正整数或 null")
    if field in {"equations", "references", "figures"}:
        meta.add("index")
        if "index" in record and (type(record["index"]) is not int or record["index"] < 1):
            failures.append(f"{path}: index 必须为正整数")
    identifier = {"references": "ref_id", "figures": "figure_id"}.get(field)
    if identifier in record:
        meta.add(identifier)
        if not nonblank(record[identifier]):
            failures.append(f"{path}.{identifier}: 必须为非空字符串")
    if field in {"equations", "inline_equations"} and "char_range" in record:
        meta.add("char_range")
        char_range = record["char_range"]
        if (not isinstance(char_range, list) or len(char_range) != 2
                or any(type(offset) is not int for offset in char_range)
                or char_range != [record.get("char_start"), record.get("char_end")]):
            failures.append(f"{path}.char_range: 必须与字符锚点一致")
    if field in {"equations", "inline_equations"} and record.get("inferred") is True:
        meta |= {"inferred", "basis"}
    if field == "equations" and record.get("inferred") is True:
        number = record.get("number")
        if number is None or re.search(r"[(（]\s*" + re.escape(str(number)) + r"\s*[)）]\s*$",
                                      record.get("text", "")):
            meta.add("number")
    if field in {"tables", "table_fragments"}:
        meta |= {"table_id", "caption_block", "continues_from", "continuation_evidence",
                 "structure_evidence", "row", "col", "rowspan", "colspan", "confidence",
                 "n_rows", "n_cols", "page_end", "inferred", "structure", "image_bbox",
                 "continuations"}
        for key in ("row", "col", "rowspan", "colspan"):
            minimum = int(key.endswith("span"))
            if key in record and record[key] is not None and (
                    type(record[key]) is not int or record[key] < minimum):
                failures.append(f"{path}.{key}: 下标或跨度无效")
    return meta


def locations_match(record, references, by_id, field):
    for ev, block in references:
        if (field == "headers_footers" and block.get("zone", "body") == "body"
                or field == "running_heads" and block.get("zone") not in {"header", "footer"}):
            return False
        if not record or field not in STANDARD_FIELDS:
            continue
        bid = record.get("caption_block", record.get("block_id"))
        if bid is not None and (not isinstance(bid, str) or by_id.get(bid) != [block]):
            return False
        if "page_index" in record and record["page_index"] != ev["page_index"]:
            return False
        if field == "body" and any(record.get(key) != block.get(key)
                                   for key in ("source", "order", "bbox", "kind_guess")):
            return False
    return True


def check_field_shape(field, value, failures):
    if value is None or not_reported(field, value, f"content.{field}"):
        return
    if field in {"title", "abstract"} and not isinstance(value, str):
        failures.append(f"{field}: 必须为原文字符串")
    if field not in STANDARD_FIELDS - {"title", "abstract"}:
        return
    if not isinstance(value, list):
        failures.append(f"{field}: 必须为数组")
        return
    if field in {"authors", "affiliations"}:
        if any(not nonblank(item) and not (
                field == "authors" and isinstance(item, dict) and set(item) == {"name", "affiliation"}
                and all(nonblank(item[key]) for key in ("name", "affiliation"))) for item in value):
            failures.append(f"{field}: 需要原文字符串或带姓名和单位的作者记录")
        return
    for i, record in enumerate(value):
        path = f"content.{field}[{i}]"
        if not isinstance(record, dict):
            failures.append(f"{path}: 必须为记录对象")
            continue
        if field == "sections":
            paragraphs = record.get("paragraphs")
            if not nonblank(record.get("heading")) or not isinstance(paragraphs, list) or any(
                    not isinstance(p, dict) or not ANCHOR <= p.keys() or not nonblank(p.get("text"))
                    for p in paragraphs):
                failures.append(f"{path}: 需要标题和带内联锚点的段落数组")
        if field in {"body", "equations", "inline_equations", "references", "headers_footers", "running_heads"}:
            if field == "references" and "raw_text" in record:
                required = (ANCHOR - {"quote"}) | {"ref_id", "raw_text"}
                text = record["raw_text"]
            else:
                required = ANCHOR
                text = record.get("text")
            if not required <= record.keys() or not nonblank(text):
                failures.append(f"{path}: 需要原文及完整内联锚点")
        if field in {"figures", "table_fragments"} and (
                not nonblank(record.get("caption")) or type(record.get("page_index")) is not int):
            failures.append(f"{path}: 需要题注和物理页")
        if field in {"tables", "table_fragments"}:
            check_table(record, path, field == "table_fragments", failures)


def check_table(record, path, fragment, failures):
    structure = record.get("structure_evidence")
    uncaptioned = (not fragment and isinstance(structure, dict)
                   and structure.get("basis") == UNCAPTIONED_BASIS)
    if not nonblank(record.get("table_id")) or type(record.get("page_index")) is not int:
        failures.append(f"{path}: 需要表标识和物理页")
    if uncaptioned:
        if {"caption", "caption_block", "continuations"} & record.keys():
            failures.append(f"{path}: 无题注表的定位只使用表体中的单元格锚点")
    elif not nonblank(record.get("caption")) or not nonblank(record.get("caption_block")):
        failures.append(f"{path}: 需要题注和题注区块")
    if bool(record.get("continues_from")) != bool(record.get("continuation_evidence")):
        failures.append(f"{path}: 续表必须同时有前序表及续表锚点")
    if fragment:
        if "rows" in record or "structure_evidence" in record:
            failures.append(f"{path}: 题注片段不能声明表格结构")
        if record.get("structure") == "image_only":
            box = record.get("image_bbox")
            if (not isinstance(box, list) or len(box) != 4
                    or any(type(v) not in (int, float) or not math.isfinite(v) for v in box)
                    or box[0] >= box[2] or box[1] >= box[3]):
                failures.append(f"{path}: 位图表需要有效的矩形范围")
        return
    if (not isinstance(structure, dict) or not nonblank(structure.get("basis"))
            or any(not isinstance(structure.get(key), list) or not structure[key]
                   or any(type(x) not in (int, float) or not math.isfinite(x) for x in structure[key])
                   for key in ("column_x", "row_y"))):
        failures.append(f"{path}: 需要有限的行列坐标和结构依据")
    rows = record.get("rows")
    if not isinstance(rows, list) or not rows:
        failures.append(f"{path}: 结构表至少包含一行")
        return
    if "n_rows" in record and (type(record["n_rows"]) is not int or record["n_rows"] != len(rows)):
        failures.append(f"{path}: n_rows 与行数不符")
    columns = structure.get("column_x") if isinstance(structure, dict) else None
    if "n_cols" in record and (type(record["n_cols"]) is not int or record["n_cols"] < 1
                               or not isinstance(columns, list)
                               or len(columns) != record["n_cols"]):
        failures.append(f"{path}: n_cols 与列投影不符")
    row_indexes = set()
    for i, row in enumerate(rows):
        cells = row.get("cells") if isinstance(row, dict) else None
        row_id = row.get("row") if isinstance(row, dict) else None
        if type(row_id) is not int or row_id < 0 or row_id in row_indexes:
            failures.append(f"{path}.rows[{i}]: 行号缺失、非法或重复")
        else:
            row_indexes.add(row_id)
        if (not isinstance(cells, list) or not cells or any(
                not isinstance(cell, dict) or not ANCHOR <= cell.keys()
                or not nonblank(cell.get("text")) or type(cell.get("col")) is not int
                for cell in cells)):
            failures.append(f"{path}.rows[{i}]: 每格需要列下标、原文及完整锚点")
        elif len({cell["col"] for cell in cells}) != len(cells):
            failures.append(f"{path}.rows[{i}]: 同一行的列号重复")
        elif type(record.get("n_cols")) is int and any(
                c["col"] >= record["n_cols"] for c in cells):
            failures.append(f"{path}.rows[{i}]: 列号超出列数")


def check_continuations(record, path, anchor, by_id, failures):
    previous = record.get("table_id")
    structure = record.get("structure_evidence")
    page = structure.get("page_index") if isinstance(structure, dict) else None
    rows = record.get("rows", [])
    offset = 0
    chain = record["continuations"]
    if not isinstance(chain, list) or not chain:
        failures.append(f"{path}: 续表片段必须为非空数组")
        return
    bid = record.get("caption_block")
    caption = by_id.get(bid, []) if isinstance(bid, str) else []
    number = table_number(caption[0]) if len(caption) == 1 else None
    seen = {previous} if isinstance(previous, str) else set()
    for i, segment in enumerate(chain):
        location = f"{path}.continuations[{i}]"
        if not isinstance(segment, dict):
            failures.append(f"{location}: 续表片段格式无效")
            continue
        proof = segment.get("continuation_evidence")
        block = anchor(proof, f"{location}.continuation_evidence")
        first = segment.get("first_row")
        sid = segment.get("segment_id")
        next_page = segment.get("page_index")
        if (not nonblank(sid) or sid in seen or segment.get("continues_from") != previous
                or type(page) is not int or next_page != page + 1
                or not isinstance(rows, list) or type(first) is not int
                or not offset < first < len(rows) or not isinstance(rows[first], dict)
                or block is None or block["page"] != next_page or len(caption) != 1
                or block.get("source") != caption[0].get("source")):
            failures.append(f"{location}: 续表链、页码、首行或锚点不一致")
            continue
        cells = rows[first].get("cells")
        if not isinstance(cells, list) or not cells or any(
                not isinstance(cell, dict) or cell.get("page_index") != next_page for cell in cells):
            failures.append(f"{location}: 续表首行单元格或页码无效")
            continue
        first_cell = cells[0]
        if (not all(proof.get(key) == first_cell.get(key) for key in ANCHOR)
                and (number is None or table_number(block) != number)):
            failures.append(f"{location}: 续表锚点须对应本页题注或第一格")
        seen.add(sid)
        previous, page, offset = sid, next_page, first


def check_result_state(result, content, failures):
    und = result.get("undetermined")
    if not isinstance(und, list) or any(
            not isinstance(u, dict) or not nonblank(u.get("item")) or
            not isinstance(u.get("code"), str) or u["code"] not in CODES for u in und):
        failures.append("undetermined 存在非法条目")
    unresolved = {ALIASES.get(u["item"], u["item"]) for u in und
                  if isinstance(u, dict) and nonblank(u.get("item"))} \
        if isinstance(und, list) else set()
    status = result.get("status")
    if status not in ("success", "partial", "failed") or not nonblank(result.get("case_id")):
        failures.append("status 或 case_id 无效")
    if status == "success" and isinstance(und, list) and any(
            isinstance(u, dict) and u.get("code") in BLOCKING_CODES for u in und):
        failures.append("存在阻断性未判定项时不能标 success")
    if status in ("partial", "failed") and not und:
        failures.append(f"{status} 必须列出原因")
    contract = result.get("contract", {})
    if not isinstance(contract, dict):
        failures.append("contract 必须为对象")
        contract = {}
    for key in result.keys() - ROOT_FIELDS:
        if key not in contract:
            failures.append(f"{key}: 顶层内容必须来自已验证的契约镜像")
    for key, value in contract.items():
        canonical = ALIASES.get(key, key)
        expected = (result.get(canonical) if canonical in ROOT_FIELDS
                    else content_value(content, key))
        if key not in result or value != expected or result[key] != value:
            failures.append(f"contract.{key}: 顶层值与已验证内容不一致")
        if (canonical not in {"undetermined", "limitations", "error"} and not present(value)
                and canonical not in unresolved):
            failures.append(f"contract.{key}: 空字段缺少对应未判定项")


def main(argv=None):
    ap = argparse.ArgumentParser(description="逐字证据覆盖与推断留痕校验")
    ap.add_argument("--blocks", required=True)
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    try:
        report = verify(load(args.blocks), load(args.result), Path(args.blocks).resolve().parent)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        report = {"ok": False, "checked": 0, "verified": 0, "verified_pct": None,
                  "failures": [f"无法校验输入：{exc}"]}
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
