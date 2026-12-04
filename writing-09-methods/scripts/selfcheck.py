"""Check public-source reproduction and targeted failure modes."""
import argparse
import copy
import json
from pathlib import Path
import shutil
import sys

sys.dont_write_bytecode = True
from verify_quotes import verify
from reproduce import run, write_json


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    root = args.out.resolve()
    example = Path(__file__).resolve().parents[1] / "examples" / "digits"
    run(example, root / "public")
    result = load(root / "public" / "result.json")
    quotes, values = verify(example, result)
    assert quotes > 0 and values > 0 and result["status"] == "partial"
    assert result["对照模型版本"] is None and result["_contract_report"]["covered"] == 6

    eddy = example.with_name("eddy-probe")
    run(eddy, root / "eddy-fallback", work=root / "eddy-work")
    fallback = load(root / "eddy-fallback" / "result.json")
    assert fallback["status"] == "partial" and fallback["chapter_audit"]["path"] == "fallback"
    assert verify(eddy, fallback)[1] > 0

    altered = root / "altered-input"
    shutil.copytree(example, altered, dirs_exist_ok=True)
    ledger = load(altered / "evidence.json")
    altered_quote = "audit log: gamma=0.002"
    (altered / "audit.txt").write_text(altered_quote, encoding="utf-8")
    variant = copy.deepcopy(ledger["records"][2])
    variant.update(text="审计日志记载 gamma=0.002。", value="0.002", evidence=[
        {"file": "audit.txt", "locator": "审计日志／gamma", "lines": [1, 1], "quote": altered_quote}])
    unsourced = copy.deepcopy(variant)
    unsourced.update(text="审计日志记载 gamma=0.003。", value="0.003")
    invalid = copy.deepcopy(variant)
    invalid["evidence"][0]["quote"] = "changed"
    ledger["records"].extend([variant, unsourced, invalid, {"element": "dataset"}])
    write_json(altered / "evidence.json", ledger)
    run(altered, root / "altered")
    conflicted = load(root / "altered" / "result.json")
    verify(altered, conflicted)
    assert conflicted["conflicts"][0]["conflict"]
    assert {x["value"] for x in conflicted["conflicts"][0]["options"]} == {"0.001", "0.002"}
    assert "0.003" not in conflicted["chapter"]
    assert next(c for c in conflicted["reproducibility_checklist"] if c["item"] == "超参")[
        "status"] == "待确认"

    broken = root / "broken-input"
    broken.mkdir(parents=True, exist_ok=True)
    (broken / "case.json").write_bytes(b"{\xff")
    (broken / "evidence.json").write_text("[", encoding="utf-8")
    run(broken, root / "broken")
    partial = load(root / "broken" / "result.json")
    assert partial["status"] == "partial" and not partial["facts"]
    verify(broken, partial)

    nested = root / "nested-input"
    shutil.copytree(example, nested, dirs_exist_ok=True)
    write_json(nested / "case.json", {"case_id": "nested", "output_contract": {
        "type": "object", "properties": {"稿件包": {"type": "object", "properties": {
            "方法章节": {"type": "string"}, "未声明字段": {"type": "object"}}}}}})
    run(nested, root / "nested")
    data = load(root / "nested" / "result.json")
    assert data["稿件包"]["方法章节"] == data["方法章节"] == data["methods"]
    assert data["稿件包"]["未声明字段"] is None
    print("通过：公开材料、冲突与坏证据、坏编码与缺文件、嵌套契约")


if __name__ == "__main__":
    main()
