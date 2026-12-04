"""复跑公开材料案例、三种稿件格式和退化样例。"""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from xml.sax.saxutils import escape
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "examples/nist-si"
sys.path.insert(0, str(ROOT / "src"))
from manuscript import Manuscript
from preservation import edit_rate, mechanical_candidate, violations
from reproduce import COLUMNS, span_rows


def call(*args):
    return subprocess.run([sys.executable, "-B", *map(str, args)], check=True)


def reproducible(base, source, label, *extra):
    out = base / (label + "-out")
    call(ROOT / "src/reproduce.py", "--input", source, "--out", out, "--work", base / label, *extra)
    result = json.loads((out / "result.json").read_text(encoding="utf-8"))
    assert result["preservation"]["preservation_violations"] == 0
    return result, out


def fixture_dir(root):
    root.mkdir(parents=True, exist_ok=True)
    case = json.loads((FIXTURE / "case.json").read_text(encoding="utf-8"))
    case.pop("manuscripts")
    case.pop("abbreviation_expansions", None)
    (root / "case.json").write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    return root


def docx(path, paragraphs):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    with ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            '</Types>')
        z.writestr("_rels/.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
                   '</Relationships>')
        ps = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'
                     for text in paragraphs)
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{ps}'
                   '<w:sectPr><w:pgSz w:w="12240" w:h="15840"/>'
                   '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/>'
                   '</w:sectPr></w:body></w:document>')


def check_round_trip(source, output, changes):
    assert source.suffix == output.suffix
    original, new = Manuscript(source), Manuscript(output)
    modified = {row["paragraph"] for row in changes}
    assert len(original.blocks) == len(new.blocks)
    checked = 0
    for index, (left, right) in enumerate(zip(original.blocks, new.blocks), 1):
        if index not in modified:
            assert original.body[left.start:left.end] == new.body[right.start:right.end]
            assert left.text == right.text
            checked += 1
    return checked


def format_evidence(source, out, result):
    output = out / result["manuscripts"][0]["path"]
    checked = check_round_trip(source, output, result["changes"])
    assert checked > 0
    assert result["preservation"]["unchanged_bytes_verified"]
    with (out / "sentence_diff.csv").open(encoding="utf-8-sig", newline="") as file:
        rows = csv.DictReader(file)
        assert tuple(rows.fieldnames) == COLUMNS
        assert list(rows) == [
            {column: "、".join(edit[column]) if column == "change_type" else edit[column]
             for column in COLUMNS} for edit in result["changes"]
        ]
    call(ROOT / "scripts/verify_quotes.py", "--input", source.parent, "--result", out / "result.json")
    return {
        "status": result["status"],
        "unchanged_blocks_equal": checked,
        "unchanged_blocks_total": len(Manuscript(source).blocks) -
        len({row["paragraph"] for row in result["changes"]}),
        "preservation_alerts": result["preservation"]["rolled_back"],
        "preservation_violations": result["preservation"]["preservation_violations"],
        "edited_sentences": len(result["changes"]),
        "sentence_count": result["sentence_count"],
        "contract_covered": result["_contract_report"]["covered"],
        "contract_fields": result["_contract_report"]["contract_fields"],
        "evidence_checked": len(result["sources"]) + len(result["citation_evidence"]),
        "elapsed_seconds": result["budget"]["elapsed_seconds"],
    }


def check_injections(root):
    examples = (
        ("may", "will", "The sensor may drift during calibration.", "hedges"),
        ("0.5", "0.50", "The mean deviation was 0.5.", "numbers"),
        ("Fig. 2", "Fig. 3", "The calibration curve is shown in Fig. 2.", "references"),
        ("[12]", "[13]", "The protocol follows the published method [12].", "citations"),
        ("significant", "substantial", "The observed difference was significant.", "hedges"),
        ("mg", "g", "The sample mass was 5 mg.", "units"),
        (" not", "", "The sample did not contain copper.", "negation"),
        ("all", "some", "The analysis included all samples.", "quantifiers"),
    )
    source = fixture_dir(root / "injection-input")
    draft = source / "draft.md"
    draft.write_bytes(("\n\n".join(row[2] for row in examples) + "\n").encode("utf-8"))
    proposals, expected_fields = {}, {}
    for paragraph, (before, after, original, field) in enumerate(examples, 1):
        revised = original.replace(before, after, 1)
        assert original.count(before) == 1 and 0 < edit_rate(original, revised) <= .35
        anchor = f"draft.md#p{paragraph}:s1"
        proposals[anchor] = {"original": original, "revised": revised,
                             "change_type": ["搭配"], "reason": "注入保真反例。", "risk": "low"}
        expected_fields[anchor] = field
    proposal_path = root / "injections.json"
    proposal_path.write_text(json.dumps(proposals, ensure_ascii=False, indent=2), encoding="utf-8")
    result, out = reproducible(root, source, "injections", "--proposals", proposal_path)
    assert result["preservation"]["rolled_back"] == len(examples) and not result["changes"]
    output = out / "manuscripts/draft.md"
    assert output.read_bytes() == draft.read_bytes()
    actual = {row["id"]: row["original"]
              for _, row in span_rows(Manuscript(output), "draft.md")}
    assert len(result["audit"]) == len(examples)
    assert {row["id"] for row in result["audit"]} == proposals.keys()
    records = []
    for row in result["audit"]:
        anchor = row["id"]
        assert row["decision"] == "rolled_back" and expected_fields[anchor] in row["fields"]
        assert row["proposed"] == proposals[anchor]["revised"]
        assert actual[anchor] == proposals[anchor]["original"]
        records.append({**row, "output_text": actual[anchor]})
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_root", nargs="?", type=Path, default=Path("work/selfcheck"))
    parser.add_argument("--work", type=Path)
    args = parser.parse_args()
    root = args.work / "selfcheck" if args.work else args.legacy_root
    root.mkdir(parents=True, exist_ok=True)
    draft = FIXTURE / "draft.md"
    source_text = draft.read_text(encoding="utf-8")
    clean_text = (source_text.replace("in order to describe the current  SI ，", "In order to describe the current SI,", 1)
                  .replace("in in vacuum", "in vacuum", 1)
                  .replace("the metre .", "the metre.", 1))
    fallback_text = (clean_text.replace("In order to describe", "To describe", 1)
                     .replace("discuss about practical", "discuss practical", 1))
    expanded = fallback_text.replace("current SI,", "current International System of Units (SI),", 1)
    prose = source_text.split("\n\n")[1:4]
    checks, formats = [], {}
    wall = perf_counter()
    clean_input = fixture_dir(root / "clean-input")
    pristine = clean_input / "draft.md"
    pristine.write_bytes(fallback_text.encode())
    result, out = reproducible(root, clean_input, "clean")
    assert result["status"] == "partial" and not result["changes"] and not result["change_log"]
    assert any(item["item"] == "changes" for item in result["limitations"])
    assert (out / "manuscripts/draft.md").read_bytes() == pristine.read_bytes()
    pristine.write_bytes(clean_text.encode())

    result, out = reproducible(root, FIXTURE, "md")
    assert result["status"] == "success" and len(result["changes"]) == 4
    assert (out / "manuscripts/draft.md").read_bytes() == expanded.encode()
    assert len(result["change_log"]) == 8
    types = {"语法", "搭配", "冗余", "语序", "衔接", "术语"}
    assert all(row["mechanical"] is True and row["type"] in types and 0 < len(row["reason"]) <= 30
               for row in result["change_log"])
    assert all(item["value_present"] for item in result["_contract_report"]["items"])
    formats["md"] = format_evidence(draft, out, result)
    checks.append("Markdown 机械修订兜底、逐处日志、契约、引文与未改段字节")

    punctuation_input = fixture_dir(root / "punctuation-input")
    draft = punctuation_input / "draft.md"
    protected = "The sample had had no contact with copper.\n\nThe raw token was \x60the  the\x60.\n"
    draft.write_bytes(("Smith et al . (2020) reported the result.\n\n"
                       "结果一致,但仍需复核。\n\n" + protected).encode())
    result, out = reproducible(root, punctuation_input, "punctuation")
    assert result["status"] == "success" and len(result["change_log"]) == 2
    assert (out / "manuscripts/draft.md").read_bytes() == (
        "Smith et al. (2020) reported the result.\n\n结果一致，但仍需复核。\n\n" + protected
    ).encode()
    expansions = {"SI": "International System of Units"}
    assert mechanical_candidate("The the system is stable！", [])[
        "revised"] == "The system is stable!"
    assert mechanical_candidate("The International System of Units (SI) is described.", [], expansions) is None
    assert mechanical_candidate("The SI-based estimate is reported.", [], expansions) is None
    assert mechanical_candidate("mRNA was measured.", []) is None
    assert mechanical_candidate("numpy was used.", ["numpy"]) is None
    assert mechanical_candidate("results were unchanged.", [], sentence_start=False) is None
    checks.append("缩写和中文标点机械修订，引语、代码和有语法功能的重复保留")

    batch_work = root / "batch"
    call(ROOT / "src/reproduce.py", "--input", clean_input, "--out", root / "batch-out",
         "--work", batch_work, "--prepare")
    plan = (batch_work / "sentences.json").read_bytes()
    targets = {
        "In order to describe": ("To describe", "冗余", "精简目的表达。"),
        "discuss about practical": ("discuss practical", "搭配", "discuss 直接接宾语。"),
    }
    proposals = {}
    for row in json.loads(plan):
        assert row["sentence_id"] == row["id"] and isinstance(row["hints"], list)
        for before, (after, kind, reason) in targets.items():
            if before in row["original"]:
                assert row["hints"]
                proposals[row["sentence_id"]] = {"revised": row["original"].replace(before, after),
                                        "type": kind, "reason": reason}
    assert len(proposals) == 2
    wrapper = {"plan_sha256": sha256(plan).hexdigest(), "proposals": proposals}
    proposal_path = batch_work / "proposals.json"
    proposal_path.write_text(json.dumps(wrapper, ensure_ascii=False), encoding="utf-8")
    result, _ = reproducible(root, clean_input, "batch")
    assert result["status"] == "success"
    assert all(row["type"] == proposals[row["sentence_id"]]["type"] and row["reason"]
               for row in result["changes"])
    assert {row["id"]: row["revised"] for row in result["changes"]} == {
        anchor: entry["revised"] for anchor, entry in proposals.items()
    }
    wrapper["plan_sha256"] = "0" * 64
    proposal_path.write_text(json.dumps(wrapper, ensure_ascii=False), encoding="utf-8")
    result, _ = reproducible(root, clean_input, "batch")
    assert not result["changes"] and any("plan_sha256" in row["reason"] for row in result["uncertainty"])
    checks.append("批量提案自动加载、哈希绑定与过期提案拦截")

    tex_input = fixture_dir(root / "tex-input")
    tex = tex_input / "draft.tex"
    tex_text = ("\ufeff\\documentclass{article}\n\\begin{document}\n"
                "\\section{SI}\n\n" + "\n\n".join(prose) +
                "\n\n\\begin{equation}\nIn order to\n\\end{equation}\n\\end{document}\n")
    tex.write_bytes(tex_text.replace("\n", "\r\n").encode())
    result, out = reproducible(root, tex_input, "tex")
    revised = out / "manuscripts/draft.tex"
    assert len(result["changes"]) == 4 and len(result["change_log"]) == 7
    assert revised.read_bytes().startswith(b"\xef\xbb\xbf")
    assert revised.read_bytes().count(b"\r\n") == tex.read_bytes().count(b"\r\n")
    assert b"\\begin{equation}\r\nIn order to\r\n\\end{equation}" in revised.read_bytes()
    formats["tex"] = format_evidence(tex, out, result)
    checks.append("LaTeX 公式、BOM、CRLF 与未改段字节")

    word_input = fixture_dir(root / "docx-input")
    word = word_input / "draft.docx"
    docx(word, prose)
    result, out = reproducible(root, word_input, "docx", "--preview")
    revised = out / "manuscripts/draft.docx"
    assert len(result["changes"]) == 4 and len(result["change_log"]) == 7
    formats["docx"] = format_evidence(word, out, result)
    with ZipFile(word) as before, ZipFile(revised) as after:
        assert before.namelist() == after.namelist()
        assert all(before.read(name) == after.read(name) for name in before.namelist()
                   if name != "word/document.xml")
    checks.append("DOCX 可编辑正文、未改段字节与其他 OOXML 部件")

    # 一条提案替换两个定义值中的一个，验证真实回滚路径。
    proposal = root / "reject.json"
    original = "The numerical value assigned to the speed of light in vacuum is exactly 299 792 458 m/s [1]."
    proposal.write_text(json.dumps({"draft.md#p1:s2": {
        "original": original, "revised": original.replace("458", "459"),
        "change_type": ["语法"], "reason": "用于触发数字回滚。", "risk": "low"},
        "draft.md#p1:s3": {
            "original": "The unit of length is the metre.",
            "revised": "The metre is the unit of length.",
            "change_type": ["语序"], "reason": "用于触发 35% 阈值。", "risk": "low"}}),
        encoding="utf-8")
    result, _ = reproducible(root, clean_input, "reject", "--proposals", proposal)
    assert result["preservation"]["rolled_back"] == 1 and not result["changes"]
    assert any(item["decision"] == "suggestion" and item["edit_rate"] > .35
               for item in result["audit"])
    for revised_text in (
        "NIST might report all 12 kg in Table 1 [2].",
        "NIST may report all 12 mg in Table 1 [2].",
        "NIST may report 12 kg in Table 1 [2].",
        "NIST may not report all 12 kg in Table 1 [3].",
        "NIST may not report all 12 kg in Table 2 [2].",
        "CODATA may not report all 12 kg in Table 1 [2].",
    ):
        assert violations("NIST may not report all 12 kg in Table 1 [2].", revised_text)
    checks.append("数字回滚、超阈值降级与六类不变量的反例")
    injections = check_injections(root)
    checks.append("八类独立注入逐句拦截，成品回写与原稿逐字节相等")

    broken = fixture_dir(root / "broken-input")
    (broken / "case.json").write_text("[]", encoding="utf-8")
    (broken / "corrupt.docx").write_bytes(b"broken")
    (broken / "invalid.md").write_bytes(b"\xff")
    result, _ = reproducible(root, broken, "broken")
    assert result["status"] == "failed" and len(result["uncertainty"]) >= 3
    checks.append("坏契约、坏 DOCX、坏编码组合退化")
    report = {"checks": checks, "formats": formats, "injections": injections,
              "wall_seconds": round(perf_counter() - wall, 3)}
    (root / "evidence.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"checks": checks, "wall_seconds": report["wall_seconds"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
