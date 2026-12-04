"""验证原文声明与 PDF 锚点；推断只核对留痕。"""

from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys

CODES = {
    "no_text_layer", "garbled_text", "font_mapping_suspect", "password_required",
    "malformed_pdf", "dependency_missing", "timeout", "table_structure_unclear",
    "table_continuation_unverified", "equation_not_recoverable", "column_order_unverified",
    "page_label_unreadable", "not_in_document", "input_missing", "semantic_review_pending",
    "answers_invalid", "contract_field_missing",
}
ALIASES = {
    "正文": "body", "章节": "sections", "表格": "tables", "公式": "equations",
    "证据": "evidence", "不确定项": "undetermined", "题名": "title", "标题": "title",
    "作者": "authors", "摘要": "abstract", "图": "figures", "参考文献": "references",
    "页眉页脚": "headers_footers", "版面": "layout", "单位": "affiliations",
    "表格片段": "table_fragments",
}
ROOT_FIELDS = {
    "case_id", "status", "content", "evidence", "layout", "undetermined", "limitations",
    "error", "_mode", "contract",
}
STANDARD_FIELDS = {
    "title", "authors", "affiliations", "abstract", "sections", "body", "figures",
    "tables", "table_fragments", "headers_footers", "equations", "references",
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


def member(path, key):
    return (f"{path}.{key}" if key.isidentifier()
            else f"{path}[{json.dumps(key, ensure_ascii=False)}]")


def verify(index, result, base, *, candidate=False):
    failures = []
    checked = verified = 0
    by_id = defaultdict(list)
    for group in ("blocks", "auxiliary_blocks"):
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
                target = "caption" if "caption" in value else "text"
                if "quote" in value or "char_start" in value or "char_end" in value:
                    block = anchor(value, path)
                    if target not in value:
                        failures.append(f"{path}: 内联锚点必须对应 text 或 caption")
                    elif block is not None:
                        inline[member(path, target)].append((value, block))
            if field in STANDARD_FIELDS:
                fields |= metadata_fields(path, field, value, failures)
            for key, child in value.items():
                if key not in fields:
                    visit(child, member(path, key), field, value)
            return
        if value is not None:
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

    literal = derived = 0
    for path, (value, field, record) in atoms.items():
        references = linked[path]
        embedded = inline[path]
        if not references and not embedded:
            failures.append(f"{path}: 缺证据")
            continue
        if not locations_match(record, references + embedded, by_id, field):
            failures.append(f"{path}: 记录定位与证据不一致")
            continue
        rules = [ev.get("derivation") for ev, _ in references]
        if any(rule is not None for rule in rules):
            if (field in STANDARD_FIELDS or embedded or not rules
                    or not isinstance(rules[0], str) or rules[0] not in DERIVATIONS
                    or any(rule != rules[0] for rule in rules)):
                failures.append(f"{path}: 推断类型缺失、混用或用于标准原文字段")
            else:
                derived += 1
            continue
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        root_quotes = [ev["quote"] for ev, _ in references]
        if (any(ev["quote"] != text for ev, _ in embedded)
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
        meta |= {"level", "basis"}
        level = record.get("level")
        if level is not None and (type(level) is not int or level < 1):
            failures.append(f"{path}: level 必须为正整数或 null")
    if field in {"equations", "references", "figures"}:
        meta.add("index")
        if "index" in record and (type(record["index"]) is not int or record["index"] < 1):
            failures.append(f"{path}: index 必须为正整数")
    if field in {"tables", "table_fragments"}:
        meta |= {"table_id", "caption_block", "continues_from", "continuation_evidence",
                 "structure_evidence", "row", "col", "rowspan", "colspan", "confidence"}
        for key in ("row", "col", "rowspan", "colspan"):
            minimum = int(key.endswith("span"))
            if key in record and record[key] is not None and (
                    type(record[key]) is not int or record[key] < minimum):
                failures.append(f"{path}.{key}: 下标或跨度无效")
    return meta


def locations_match(record, references, by_id, field):
    for ev, block in references:
        if field == "headers_footers" and block.get("zone", "body") == "body":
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
    if value is None:
        return
    if field in {"title", "abstract"} and not isinstance(value, str):
        failures.append(f"{field}: 必须为原文字符串")
    if field not in STANDARD_FIELDS - {"title", "abstract"}:
        return
    if not isinstance(value, list):
        failures.append(f"{field}: 必须为数组")
        return
    if field in {"authors", "affiliations"}:
        if any(not nonblank(item) for item in value):
            failures.append(f"{field}: 必须为非空原文字符串数组")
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
        if field in {"body", "equations", "references", "headers_footers"} and (
                not ANCHOR <= record.keys() or not nonblank(record.get("text"))):
            failures.append(f"{path}: 需要原文及完整内联锚点")
        if field in {"figures", "tables", "table_fragments"} and (
                not nonblank(record.get("caption")) or type(record.get("page_index")) is not int):
            failures.append(f"{path}: 需要题注和物理页")
        if field in {"tables", "table_fragments"}:
            check_table(record, path, field == "table_fragments", failures)


def check_table(record, path, fragment, failures):
    if not nonblank(record.get("table_id")) or not nonblank(record.get("caption_block")):
        failures.append(f"{path}: 需要表标识和题注区块")
    if bool(record.get("continues_from")) != bool(record.get("continuation_evidence")):
        failures.append(f"{path}: 续表必须同时有前序表及续表锚点")
    if fragment:
        if "rows" in record or "structure_evidence" in record:
            failures.append(f"{path}: 题注片段不能声明表格结构")
        return
    structure = record.get("structure_evidence")
    if (not isinstance(structure, dict) or not nonblank(structure.get("basis"))
            or any(not isinstance(structure.get(key), list) or not structure[key]
                   or any(type(x) not in (int, float) or not math.isfinite(x) for x in structure[key])
                   for key in ("column_x", "row_y"))):
        failures.append(f"{path}: 需要有限的行列坐标和结构依据")
    rows = record.get("rows")
    if not isinstance(rows, list) or not rows:
        failures.append(f"{path}: 结构表至少包含一行")
        return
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


def check_result_state(result, content, failures):
    und = result.get("undetermined")
    if not isinstance(und, list) or any(
            not isinstance(u, dict) or not nonblank(u.get("item")) or
            not isinstance(u.get("code"), str) or u["code"] not in CODES for u in und):
        failures.append("undetermined 存在非法条目")
    unresolved = {u["item"] for u in und if isinstance(u, dict) and nonblank(u.get("item"))} \
        if isinstance(und, list) else set()
    status = result.get("status")
    if status not in ("success", "partial", "failed") or not nonblank(result.get("case_id")):
        failures.append("status 或 case_id 无效")
    if status == "success" and und:
        failures.append("存在未判定项时不能标 success")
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
                    else content.get(key, content.get(canonical)))
        if key not in result or value != expected or result[key] != value:
            failures.append(f"contract.{key}: 顶层值与已验证内容不一致")
        if (canonical not in {"undetermined", "limitations", "error"} and not present(value)
                and key not in unresolved):
            failures.append(f"contract.{key}: 空字段缺少对应未判定项")


def main(argv=None):
    ap = argparse.ArgumentParser(description="逐字证据覆盖与推断留痕校验")
    ap.add_argument("--blocks", type=Path, help="区块索引；翻译结果默认按 run.blocks_index 定位")
    ap.add_argument("--result", required=True)
    ap.add_argument("--out", default="")
    args = ap.parse_args(argv)
    try:
        result_path = Path(args.result)
        result = load(result_path)
        if "paragraphs" in result and "alignment" in result:
            sys.dont_write_bytecode = True
            from selfcheck import check

            index_path = args.blocks
            if index_path is None and result.get("run", {}).get("blocks_index"):
                index_path = result_path.parent / result["run"]["blocks_index"]
            if index_path is None:
                raise ValueError("请通过 --blocks 提供翻译结果的区块索引")
            target = result_path.with_name("translation.txt").read_bytes().decode("utf-8")
            report = check(result, load(index_path), index_path.resolve().parent, target)
        else:
            if args.blocks is None:
                raise ValueError("请通过 --blocks 提供区块索引")
            report = verify(load(args.blocks), result, args.blocks.resolve().parent)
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
