"""用阅读01的校验器重切引文，并检查双语段落的一对一对齐。"""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from verify_quotes import load, verify


def check(result, index, blocks_dir, target):
    paragraphs = result["paragraphs"]
    source_blocks = {b["block_id"]: b for b in index["blocks"]}
    body = []
    translated = []
    translated_ids = []
    missing = {item["item"] for item in result["uncertainty"]
               if item["reason"] == "missing_translation"}
    missing.update(item.split("：", 1)[0] for item in result.get("limitations", [])
                   if item.endswith("：missing_translation"))
    ids, anchors_seen = set(), set()
    offset = 0
    failures = []
    for row in paragraphs:
        pid = row["paragraph_id"]
        anchors = row["source_ranges"]
        if (pid in ids or not anchors or pid != "+".join(a["block_id"] for a in anchors)
                or row["source_text"] != "\n".join(a["quote"] for a in anchors)):
            failures.append(f"{pid}: 源段落标识或内容不一致")
        ids.add(pid)
        for a in anchors:
            bid = a["block_id"]
            block = source_blocks.get(bid, {})
            if (bid in anchors_seen or a["char_start"] != block.get("char_start")
                    or a["char_end"] != block.get("char_end")):
                failures.append(f"{bid}: 源区块重复或未完整引用")
            anchors_seen.add(bid)
            body.append({k: a[k] for k in ("page_index", "block_id", "char_start", "char_end", "quote")} |
                        {"text": a["quote"],
                         **{k: block.get(k) for k in ("source", "order", "bbox", "kind_guess")}})
        text = row["target_text"]
        untranslated = row.get("untranslated") is True
        if untranslated and "term_notes" in row:
            notes = row["term_notes"]
            expected = row["source_text"] + ("\n术语注释：" + notes if isinstance(notes, str) and notes else "")
            if text != expected or not isinstance(notes, str) or pid not in missing:
                failures.append(f"{pid}: 兜底原文、术语注释或未译原因错误")
        elif untranslated:
            if text != "" or pid not in missing:
                failures.append(f"{pid}: 未译段的译文或原因错误")
            text = None
        if text is None:
            if row["target_char_range"] is not None or row["translated_id"] is not None:
                failures.append(f"{pid}: 未译段仍声明译文定位")
            continue
        end = offset + len(text)
        if (row["translated_id"] != f"zh:{pid}" or row["target_char_range"] != [offset, end]
                or target[offset:end] != text):
            failures.append(f"{pid}: 译段标识或字符区间错误")
        translated.append(text)
        if not untranslated:
            translated_ids.append(pid)
        offset = end + 2

    alignment_keys = ("paragraph_id", "translated_id", "source_ranges", "target_char_range")
    if (target != "\n\n".join(translated)
            or result["alignment"] != [{k: p[k] for k in alignment_keys} for p in paragraphs]
            or [r["paragraph_id"] for r in result["rationale"]] !=
            translated_ids):
        failures.append("译文、对齐矩阵或译法依据未逐段对应")

    rows_by_id = {p["paragraph_id"]: p for p in paragraphs}
    sentences, evidence = [], []
    for i, a in enumerate(result["sources"]):
        row = rows_by_id.get(a["paragraph_id"], {})
        if not any(b["block_id"] == a["block_id"] and
                   b["char_start"] <= a["char_start"] < a["char_end"] <= b["char_end"]
                   for b in row.get("source_ranges", [])):
            failures.append(f"sentences[{i}]: 引文未落入所属段落")
        sentences.append(a["quote"])
        evidence.append({**a, "supports": f"content.sentences[{i}]"})
    tables = []
    for i, table in enumerate(result.get("tables", [])):
        cols, rows = table["cols"], table["rows"]
        if (type(cols) is not int or cols < 2 or cols != table["n_cols"]
                or len(rows) != table["n_rows"]
                or [r["row"] for r in rows] != list(range(len(rows)))
                or any([c["col"] for c in r["cells"]] != list(range(cols)) for r in rows)):
            failures.append(f"tables[{i}]: 行列数、行号或列号不一致")
        cells = [c for row in rows for c in row["cells"]]
        ranges = {(c["block_id"], c["char_start"], c["char_end"]) for c in cells}
        if len(ranges) != len(cells) or any(c["page_index"] != table["page_index"] for c in cells):
            failures.append(f"tables[{i}]: 单元格锚点重复或不在表格所在页")
        caption = source_blocks.get(table["caption_block"])
        if caption:
            evidence.append({"block_id": caption["block_id"], "page_index": caption["page"],
                             "char_start": caption["char_start"], "char_end": caption["char_end"],
                             "quote": caption["text"], "supports": f"content.tables[{i}].caption"})
        tables.append({k: v for k, v in table.items() if k not in {"cols", "n_cols", "n_rows"}})
    content = {"body": body, "sentences": sentences}
    if tables:
        content["tables"] = tables
        for key in ("tables", "表格"):
            if key in result["contract"] and result["contract"][key] != result["tables"]:
                failures.append(f"contract.{key}: 表格与已核验的顶层结果不一致")
            if key in result and result[key] != result["tables"]:
                failures.append(f"{key}: 表格镜像与已核验的顶层结果不一致")
    report = verify(index, {"case_id": result["case_id"], "status": "success",
                            "content": content,
                            "evidence": evidence, "undetermined": []}, blocks_dir)
    report["failures"].extend(failures)
    report["ok"] = not report["failures"]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    blocks_dir = args.work / "blocks"
    result = load(args.result)
    index = load(blocks_dir / "index.json")
    target = args.result.with_name("translation.txt").read_bytes().decode("utf-8")
    report = check(result, index, blocks_dir, target)
    expected = [u["paragraph_id"] for u in load(args.work / "batch.json")["units"]]
    if expected != [p["paragraph_id"] for p in result["paragraphs"]]:
        report["ok"] = False
        report["failures"].append("结果的源段落及顺序与翻译计划不一致")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    sys.exit(0 if report["ok"] else 1)


if __name__ == "__main__":
    main()
