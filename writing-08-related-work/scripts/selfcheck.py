#!/usr/bin/env python3
"""Check CLI degradation and the evidence gates in an isolated temporary directory."""
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ENTRY = Path(__file__).resolve().parents[1] / "src" / "reproduce.py"
EXAMPLE = ENTRY.parents[1] / "examples" / "mt-metric-deltas-public-papers"
DIMENSIONS = ("问题", "方法", "数据", "评测", "局限")


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def main():
    with TemporaryDirectory(prefix="related-work-selfcheck-") as temporary:
        root = Path(temporary)
        case = root / "case.json"
        work = root / "work"
        out = root / "out"
        work.mkdir()

        def run(input_path=case):
            subprocess.run([sys.executable, "-B", str(ENTRY), "--input", str(input_path),
                            "--out", str(out), "--work", str(work)], check=True, capture_output=True)
            return json.loads((out / "result.json").read_text(encoding="utf-8"))

        case.write_text("{]", encoding="utf-8")
        assert run()["status"] == "failed"
        write_json(case, {"case_id": "check"})
        assert run()["status"] == "partial"
        assert not run()["claim_citations"]

        quote = "This evaluation reports 2 points."
        note = "缺少人工排序对照。"
        (root / "excerpt.txt").write_text(f"{quote}\n[摘要，资料笔记] {note}", encoding="utf-8")
        write_json(case, {"case_id": "check", "bibliography": {
            "existing": {"files": ["excerpt.txt"], "role": "prior"}},
            "output_contract": {"properties": {"正文": {"type": "object", "properties": {
                "背景": {"type": "string"}, "研究空白": {"type": "array"}}}}}})
        source = {"bibkey": "existing", "file": "excerpt.txt", "quote": quote}
        write_json(work / "draft.json", {"case_id": "check", "background": [
            {"text": "报告了 2 points。", "evidence": [source]},
            {"text": "报告了 3 points。", "evidence": [source]},
            {"text": "另有一项结果。", "evidence": [dict(source, bibkey="invented")]},
            {"text": "这是被改动的引文。", "evidence": [dict(source, quote=quote + "?")]},
        ], "gap": [{"text": "缺少直接比较。", "evidence": [source]},
                    {"text": note, "evidence": [dict(source, quote=note, kind="limitation")]}]})
        result = run()
        assert result["status"] == "partial"
        assert [claim["id"] for claim in result["background"]] == ["background-1"]
        assert len(result["sources"]) == 1
        assert result["正文"]["背景"] == result["背景"]
        assert result["正文"]["研究空白"] == []
        assert {item.split("：", 1)[0] for item in result["limitations"]}.issuperset(
            {"background-2", "background-3", "background-4", "gap-1", "gap-2"})

        (root / "excerpt.txt").write_bytes(
            b"Metrics are commonly used.\r\n"
            b"Few studies compare metrics across languages.\r\n\r\n"
            b"The method uses pairwise ranking. It evaluates accuracy.\r\n\r\n"
            b"Gap: This measure only covers one assumption.\r\n"
            + "[§3，研究空白，局限摘录] This approach only uses one task.".encode("utf-8")
        )
        (root / "target.txt").write_text(
            "# Abstract\nWe investigate metric rankings.\n\nWe present a comparison.", encoding="utf-8"
        )
        write_json(case, {"case_id": "check", "bibliography": {
            "existing": {"files": ["excerpt.txt"], "role": "prior"},
            "target": {"files": ["target.txt"], "role": "target"},
        }, "output_contract": {"claims_with_citation": "array",
                               "references": "array", "comparison_table": "array"}})
        (work / "draft.json").unlink()
        result = run()
        assert result["status"] == "success"
        assert all(result[field] for field in ("background", "related_work", "gap", "contributions"))
        assert [item["bibkey"] for item in result["references"]] == ["existing", "target"]
        assert result["claims_with_citation"] == result["claim_citations"]
        assert result["gap"][0]["limitations"][0]["bibkey"] == "existing"
        assert result["contributions"][0]["bibkeys"] == ["target"]
        assert result["contributions"][0]["closes_gap"] is None
        assert any(item.startswith("contributions-1：") for item in result["limitations"])
        assert [row["dimension"] for row in result["comparison_table"]] == ["问题", "方法", "数据", "评测", "局限"]
        assert result["comparison_table"][2]["cells"]["existing"] is None
        assert "| 文献 | 问题 | 方法 | 数据 | 评测 | 局限 |" in result["draft"]
        assert "| gap 句 | 依据文献 | 该文献的局限原文片段 | 段落定位 |" in result["draft"]
        assert "| existing | “Few studies compare metrics across languages.” | excerpt.txt#L2 |" in result["draft"]
        assert len(result["gap"]) == 1
        assert "not_reported" in result["draft"]
        assert any(item.startswith("comparison-数据-existing：") for item in result["limitations"])

        target = {"text": "We present a comparison.", "evidence": [
            {"bibkey": "target", "file": "target.txt", "quote": "We present a comparison."}]}
        limit = dict(source, quote="compare metrics across languages", kind="limitation")
        prewritten = dict(limit, quote="only covers one assumption")
        write_json(work / "draft.json", {"case_id": "check", "comparison": {"方法": {}},
                   "gap": [{"text": "多语种对比需要更多证据。", "evidence": [limit]},
                           {"text": "还有一项空白。", "evidence": [limit, prewritten]}],
                   "contributions": [dict(target, closes_gap="gap-1"), dict(target, closes_gap="gap-2")]})
        result = run()
        assert len(result["gaps"]) == 1
        assert result["gaps"][0]["evidence_quote"] == "compare metrics across languages"
        assert result["gaps"][0]["limitation_sentence"] == "Few studies compare metrics across languages."
        assert [claim["closes_gap"] for claim in result["contributions"]] == ["gap-1", None]
        assert any(item.startswith("contributions-2：") for item in result["limitations"])

        write_json(case, {"case_id": "check", "bibliography": {
            "target": {"files": ["target.txt"], "role": "target"},
        }})
        write_json(work / "draft.json", {"case_id": "check", "comparison": {"方法": {}},
                   "contributions": [target]})
        result = run()
        assert result["status"] == "partial"
        assert result["claims_with_citation"] and result["references"] and not result["comparison_table"]
        assert any(item.startswith("comparison_table：") for item in result["limitations"])

        (work / "draft.json").unlink()
        result = run(EXAMPLE)
        assert result["status"] == "success"
        assert len(result["draft"]) <= 1200
        for section in ("background", "related_work", "gap", "contributions"):
            sentences = [claim["text"] for claim in result[section]]
            assert len(sentences) == len(set(sentences)) >= 3
        matrix = result["related_work_matrix"]
        assert len({row["bibkey"] for row in matrix}) >= 6
        for row in matrix:
            assert set(row) == {"bibkey", *DIMENSIONS}
            for dimension in DIMENSIONS:
                cell = row[dimension]
                assert 1 <= len(cell["text"]) <= 25
                assert cell["evidence"] and all(
                    src["bibkey"] == row["bibkey"] and src["locator"] and src in result["sources"]
                    for src in cell["evidence"])
        assert len(result["gaps"]) == len(result["gap"]) >= 2
        for link, claim in zip(result["gaps"], result["gap"]):
            assert link["gap_id"] == claim["id"]
            assert link["gap"] == claim["text"]
            assert link["limitation_of"] in link["from_papers"]
            assert any(src["bibkey"] == link["limitation_of"] and src["kind"] == "limitation"
                       and set(src["paragraph_label"].split("，")) & {"局限摘录", "局限句"}
                       and src["quote"] == link["evidence_quote"]
                       and src["limitation_sentence"] == link["limitation_sentence"]
                       for src in claim["limitations"])
        gap_ids = {link["gap_id"] for link in result["gaps"]}
        contributions = result["contributions"]
        assert contributions and all(c["closes_gap"] in gap_ids for c in contributions)
        assert len(result["answers"]) == 8
    print("通过：证据核验、嵌套契约、缺项处理、五维矩阵及研究空白推导链")


if __name__ == "__main__":
    main()
