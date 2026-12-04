"""Re-cut quotes and audit numeric and chapter alignment."""
import argparse
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from plant_anova import COMPARISON_LIMITATION, control_comparisons, read_groups
from reproduce import ELEMENTS, NOT_REPORTED, OUTPUT_ELEMENTS, evidence, numbers, one_line
from reproduce import MISSING_COMPARISON, unreported_comparisons


def verify(root, result):
    indexed = {}
    for entry in result["sources"]:
        located = evidence(root, entry)
        if "paragraph_id" not in entry:
            located.pop("paragraph_id")
        if located != entry:
            raise ValueError(f"证据字段与重切结果不同：{entry['locator']}")
        indexed.setdefault(entry["locator"], []).append(entry["quote"])
    seen, comparisons = [], []
    for fact in result["facts"]:
        origins = fact["source"]
        if (not origins or fact["quote"] != origins[0]["quote"]
                or any("paragraph_id" not in src or src not in result["sources"] for src in origins)):
            raise ValueError("事实缺少可定位来源")
        locators = [src["locator"] for src in origins]
        if fact.get("extracted"):
            if fact["text"] != fact["quote"]:
                raise ValueError("抽取事实与原文引文不一致")
        elif fact["text"] not in result[fact["section"]] or fact["text"] not in result["chapter"]:
            raise ValueError("事实与章节正文不一致")
        entries = fact["numeric"]
        if numbers(fact["text"]) != [entry["value"] for entry in entries]:
            raise ValueError("事实的数值清单不完整")
        for entry in entries:
            if not entry["source"] or any(src not in locators or
                    not any(entry["value"] in numbers(quote) for quote in indexed[src])
                    for src in entry["source"]):
                raise ValueError(f"无逐字数值证据：{entry['value']}")
        seen.extend(entries)
        if fact.get("comparison"):
            if fact["element"] != "controls" or not entries:
                raise ValueError("对照缺少可定位的数值证据")
            comparisons.append({"text": fact["text"], "source": locators, "numeric": entries})
    if seen != result["numeric_provenance"]:
        raise ValueError("顶层数值溯源与事实清单不一致")
    if comparisons != result.get("comparison_evidence", result.get("comparisons", [])):
        raise ValueError("顶层对照与已核验事实不一致")
    if "comparison_evidence" in result:
        expected = unreported_comparisons(comparisons)
        limitation = MISSING_COMPARISON
        if result["case_id"] == "public-plant-growth":
            try:
                expected = control_comparisons(*read_groups(root / "material.txt"))
            except (OSError, ValueError, ArithmeticError):
                pass
            else:
                limitation = COMPARISON_LIMITATION
        if result["comparisons"] != expected or limitation not in result["limitations"]:
            raise ValueError("结构化对照或检验限制与材料不一致")
    tables = result["six_elements"]
    section_tables = result.get("six_element_sections", tables)
    element_keys = {OUTPUT_ELEMENTS.get(key, key) for key in ELEMENTS}
    if "six_element_sections" in result and set(tables) != element_keys:
        raise ValueError("六要素的分类不完整或含额外字段")
    if any(key not in ("methods", "experiments") for key in tables):
        for key in ELEMENTS:
            rows = tables[OUTPUT_ELEMENTS.get(key, key)]
            if not isinstance(rows, list) or not rows or any(
                    row.get("status") == NOT_REPORTED and not one_line(row.get("reason"))
                    for row in rows):
                raise ValueError(f"{key} 要素缺少内容或缺项原因")
        params = [row for row in tables["parameters"] if row.get("status") != NOT_REPORTED]
        if params != result["parameters"]:
            raise ValueError("参数表与六要素中的参数项不一致")
        fields = ("file", "locator", "paragraph_id", "quote")
        origins = {tuple(entry[field] for field in fields) for entry in result["sources"]}
        for row in params:
            if not all(one_line(row.get(field)) for field in ("name", "subject", "value", "unit")):
                raise ValueError("参数缺少名称、作用对象、取值或单位")
            if not row["source"] or any(tuple(src[field] for field in fields) not in origins
                                        for src in row["source"]):
                raise ValueError("参数缺少已核验的段号和原文引文")
    for section in ("methods", "experiments"):
        rows = section_tables[section]
        if [row["element"] for row in rows] != [
                label for label, _, _ in ELEMENTS.values()]:
            raise ValueError(f"{section} 要素表不完整")
        if any(not row["note"].strip() for row in rows):
            raise ValueError(f"{section} 要素表存在空白依据")
    return len(result["sources"]), len(seen)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    try:
        data = json.loads(args.result.read_text(encoding="utf-8-sig"))
        quotes, values = verify(args.input.resolve(), data)
    except (OSError, UnicodeError, KeyError, TypeError, ValueError) as error:
        print(f"校验失败：{error}", file=sys.stderr)
        return 1
    print(f"通过：{quotes} 条原文切片，{values} 个数值出现位置，要素表完整")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
