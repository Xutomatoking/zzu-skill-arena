"""复跑复审的三个完整案例与八条回滚注入。"""
import argparse
from collections import Counter
import json
from pathlib import Path
from zipfile import ZipFile

from selfcheck import ROOT, FIXTURE, Manuscript, call, check_round_trip, reproducible


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path, content):
    path.write_text(json.dumps(content, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def case_input(folder, case_id, filename, terms):
    folder.mkdir(parents=True, exist_ok=True)
    contract = read_json(FIXTURE / "case.json")["output_contract"]
    write_json(folder / "case.json", {"case_id": case_id, "manuscripts": [filename],
                                     "protected_terms": terms, "output_contract": contract})
    return folder / filename


def write_docx(path, case):
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.shared import Inches, Pt, RGBColor

    doc = Document()
    for section in doc.sections:
        section.top_margin = section.bottom_margin = Inches(1)
        section.left_margin = section.right_margin = Inches(1)
    bibliography = doc.styles.add_style("BibliographyEntry", WD_STYLE_TYPE.PARAGRAPH)
    bibliography.base_style = doc.styles["Normal"]
    for style_name, size in (("Normal", 12), ("Title", 18), ("Heading 1", 12)):
        style = doc.styles[style_name]
        style.font.name = "Times New Roman"
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor(0, 0, 0)
        for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
            from docx.oxml.ns import qn
            style.element.rPr.rFonts.attrib.pop(qn("w:" + attribute), None)
    normal = doc.styles["Normal"].paragraph_format
    normal.line_spacing = 1.1
    normal.space_after = Pt(6)
    doc.add_paragraph(case["title"], style="Title")
    for paragraph in case["paragraphs"]:
        doc.add_paragraph(paragraph)
    doc.add_heading("References", level=1)
    doc.add_paragraph(case["reference"], style=bibliography)
    doc.save(path)


def materialize(path, case):
    body = "\n\n".join(case["paragraphs"])
    if path.suffix == ".docx":
        write_docx(path, case)
    elif path.suffix == ".md":
        text = f'# {case["title"]}\n\n{body}\n\n## References\n\n[1] {case["reference"]}\n'
        path.write_bytes(text.encode("utf-8"))
    else:
        reference, url = case["reference"].rsplit(" ", 1)
        text = (f'\\documentclass{{article}}\n\\usepackage{{url}}\n\\begin{{document}}\n'
                f'\\section*{{{case["title"]}}}\n\n{body}\n\n'
                f'\\begin{{thebibliography}}{{9}}\n\\bibitem{{fips180}} {reference} \\url{{{url}}}\n'
                '\\end{thebibliography}\n\\end{document}\n')
        path.write_bytes(text.replace("\n", "\r\n").encode("utf-8-sig"))


def prepare(folder, root, label):
    staging = root / label
    call(ROOT / "src/reproduce.py", "--input", folder, "--out", root / (label + "-out"),
         "--work", staging, "--prepare")
    assert not read_json(staging / "prepare_status.json")
    return read_json(staging / "sentences.json")


def proposal_for(rows, before, after, kind, reason, *, exact=False):
    matches = [row for row in rows if (row["original"] == before if exact else before in row["original"])]
    assert len(matches) == 1, before
    row = matches[0]
    original = row["original"]
    return row["id"], {"original": original, "revised": original.replace(before, after, 1),
                       "change_type": [kind], "reason": reason, "risk": "low"}


def verify_quotes(folder, out):
    completed = call_verify(folder, out)
    return json.loads(completed.stdout)["checked"]


def call_verify(folder, out):
    import subprocess
    import sys

    return subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "scripts/verify_quotes.py"),
                           "--input", str(folder), "--result", str(out / "result.json")],
                          check=True, capture_output=True, text=True, encoding="utf-8")


def unchanged_parts(source, revised, edits):
    before, after = Manuscript(source), Manuscript(revised)
    changed = {row["paragraph"] for row in edits}

    def outer_bytes(doc):
        chunks, position = [], 0
        for index in sorted(changed):
            block = doc.blocks[index - 1]
            chunks.append(doc.body[position:block.start])
            position = block.end
        return chunks + [doc.body[position:]]

    assert outer_bytes(before) == outer_bytes(after)
    count = check_round_trip(source, revised, edits)
    assert count > 0
    other_parts = 0
    if before.docx:
        with ZipFile(source) as old, ZipFile(revised) as new:
            assert old.namelist() == new.namelist()
            for name in old.namelist():
                if name != "word/document.xml":
                    assert old.read(name) == new.read(name), name
                    other_parts += 1
    return count, other_parts


def run_case(root, case):
    label = case["id"]
    folder = root / (label + "-input")
    source = case_input(folder, label, "draft." + case["format"], case["terms"])
    words = len(" ".join(case["paragraphs"]).split())
    assert 300 <= words <= 500, (label, words)
    materialize(source, case)
    (folder / "task.md").write_text(
        "# 润色任务\n\n修复正文的局部语言问题。保留原有事实、条件、引用和稿件格式。\n",
        encoding="utf-8")
    rows = prepare(folder, root, label)
    proposals = {row["id"]: {"original": row["original"], "revised": row["original"]} for row in rows}
    planned = dict(proposal_for(rows, *spec) for spec in case["edits"])
    proposals.update(planned)
    path = root / label / "proposals.json"
    write_json(path, proposals)
    extra = ("--preview",) if source.suffix == ".docx" else ()
    result, out = reproducible(root, folder, label, "--proposals", path, *extra)
    accepted = result["changes"]
    assert {row["id"]: row["revised"] for row in accepted} == {
        locator: edit["revised"] for locator, edit in planned.items()}
    assert result["status"] in {"success", "partial"}
    assert result["status"] == "success" or result["uncertainty"]
    assert not result["audit"]
    contract = result["_contract_report"]
    assert contract["covered"] == contract["contract_fields"] == 8
    verified = verify_quotes(folder, out)
    assert result["citation_evidence"] and verified > 0
    unchanged, parts = unchanged_parts(source, out / "manuscripts" / source.name, accepted)
    return {"case_id": label, "format": case["format"], "words": words, "status": result["status"],
            "uncertainty": result["uncertainty"], "sentence_count": result["sentence_count"],
            "changed": len(accepted), "change_rate": result["change_rate"],
            "types": dict(Counter(kind for row in accepted for kind in row["change_type"])),
            "unchanged_blocks": unchanged, "unchanged_docx_parts": parts,
            "verified_quotes": verified, "elapsed_seconds": result["budget"]["elapsed_seconds"]}


def run_negative(root, samples):
    label = "negative"
    folder = root / (label + "-input")
    source = case_input(folder, label, "draft.md", [])
    source.write_bytes(("\n\n".join(row[1] for row in samples) + "\n").encode("utf-8"))
    rows = prepare(folder, root, label)
    proposals, expected = {}, {}
    for axis, original, before, after, field in samples:
        locator, proposal = proposal_for(rows, original, original.replace(before, after, 1),
                                         "语法", "注入保真反例以验证回滚。", exact=True)
        proposals[locator] = proposal
        expected[locator] = (axis, field)
    path = root / label / "proposals.json"
    write_json(path, proposals)
    result, out = reproducible(root, folder, label, "--proposals", path)
    output = out / "manuscripts" / source.name
    assert output.read_bytes() == source.read_bytes()
    assert result["preservation"]["rolled_back"] == len(samples) == 8 and not result["changes"]
    after_rows = {row["id"]: row["original"] for _, row in span_rows_for(output)}
    evidence = []
    for finding in result["audit"]:
        locator = finding["id"]
        axis, field = expected.pop(locator)
        assert finding["decision"] == "rolled_back" and field in finding["fields"], finding
        assert finding["proposed"] == proposals[locator]["revised"]
        assert after_rows[locator] == proposals[locator]["original"]
        evidence.append({"axis": axis, **finding, "after_rollback": after_rows[locator]})
    assert not expected
    verify_quotes(folder, out)
    return evidence


def span_rows_for(path):
    from reproduce import span_rows

    return span_rows(Manuscript(path), path.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    args = parser.parse_args()
    fixture = read_json(ROOT / "examples/review-cases.json")
    summary = {"cases": [run_case(args.work, case) for case in fixture["cases"]],
               "negative": run_negative(args.work, fixture["negative"])}
    write_json(args.work / "summary.json", summary)
    print(json.dumps(summary["cases"], ensure_ascii=False, indent=2))
    print(f'回滚核验通过 {len(summary["negative"])} 条')


if __name__ == "__main__":
    main()
