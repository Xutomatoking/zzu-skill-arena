"""Summarize task results with evidence from the original inputs."""
from __future__ import annotations

from collections import Counter
from typing import Any

from renumber import REFERENCE_LABEL, document_lines


ZONE_NAMES = {
    "body": "正文", "figure_caption": "图注", "table_note": "表注", "appendix": "附录",
}
CRITERION_NAMES = {
    "doi": "规范化 DOI", "normalized_title": "规范化题名", "author_year": "作者与年份",
}


def build_answers(result: dict[str, Any], source_texts: dict[str, str]) -> list[dict[str, Any]]:
    lines = {file: text.split("\n") for file, text in source_texts.items()}
    fallback = next(
        (
            {"source_file": file, "line": number}
            for file in dict.fromkeys(("task.md", "case.json", *lines)) if file in lines
            for number, quote in enumerate(lines[file], 1) if quote.strip()
        ),
        None,
    )
    answers = []

    def add(question: str, answer: str, evidence_rows: list[dict[str, Any] | None]) -> None:
        excerpts = {}
        for row in evidence_rows:
            if row and "line" in row:
                file, number = row["source_file"], row["line"]
                if lines[file][number - 1].strip():
                    excerpts[file, number] = lines[file][number - 1]
        if not excerpts and fallback:
            file, number = fallback["source_file"], fallback["line"]
            excerpts[file, number] = lines[file][number - 1]
        answers.append({
            "question": question,
            "answer": answer,
            "evidence": [
                {"file": file, "line": number, "quote": quote}
                for (file, number), quote in excerpts.items()
            ],
        })

    citations = result["citations"]
    for report in result["renumbering"]:
        file = report["source_file"]
        zones = {}
        labels = []
        reference_evidence = []
        for number, (_, line, zone, _) in enumerate(document_lines(source_texts[file]), 1):
            zones[number] = zone
            label = REFERENCE_LABEL.match(line) if zone == "reference_list" else None
            if label:
                labels.append(int(label.group(1)))
                reference_evidence.append({"source_file": file, "line": number})

        located = [
            row for row in citations
            if (row.get("evidence") or {}).get("source_file") == file and row.get("sentence_text")
        ]
        citation_evidence = [row["evidence"] for row in located]
        grouped = {zone: [] for zone in ZONE_NAMES}
        for row in located:
            number = row["evidence"]["line"]
            zone = zones.get(number, "body")
            if zone in grouped:
                marker = ""
                if row.get("placement") == "paragraph_end_fallback":
                    marker = "（段末，待复核）"
                elif row["action"] != "confirmed":
                    marker = "（待复核）"
                grouped[zone].append(f"第 {number} 行 {row['bibkey']}{marker}")
        locations = "；".join(
            f"{ZONE_NAMES[zone]} {len(items)} 处（{'、'.join(items)}）"
            for zone, items in grouped.items() if items
        )
        add(f"{file} 的正文、图注、表注和附录中，句内引用分别在哪里？",
            locations or "not_reported：未定位到可报告的句内引用。", citation_evidence)

        missing = report["unresolved_numbers"]
        repeated_labels = [f"[{label}]" for label, count in Counter(labels).items() if count > 1]
        missing_keys = list(dict.fromkeys(row["bibkey"] for row in located if row["action"] == "unresolved"))
        repeated_keys = [key for key, count in Counter(
            row["bibkey"] for row in located if row["action"] == "confirmed"
        ).items() if count > 1]
        keys = "、".join(missing_keys) or "无"
        repeats = "、".join(repeated_keys) or "无"
        if labels:
            missing_numbers = "、".join(f"[{number}]" for number in missing) or "无"
            repeated_numbers = "、".join(repeated_labels) or "无"
            numeric_check = f"缺少文末条目的数字引文：{missing_numbers}；文末重复标签：{repeated_numbers}"
        else:
            numeric_check = "not_reported：未找到带数字标签的文末条目，无法核对数字交叉引用"
        mapping = report["mapping"]
        add(f"{file} 有哪些引用缺失或重复？",
            f"无法解析的引用键：{keys}；重复引用同一文献的键：{repeats}；{numeric_check}。",
            citation_evidence + reference_evidence + [row["evidence"] for row in mapping])

        changes = "、".join(f"[{row['old']}]→[{row['new']}]" for row in mapping)
        unchanged = "、".join(f"[{row['old']}]" for row in mapping if row["old"] == row["new"]) or "无"
        mapping_rule = "有引文的条目按首次出现顺序排列，其余条目随后列出"
        add(f"{file} 中哪些编号需要重排？完整的旧号到新号映射是什么？",
            f"{mapping_rule}。旧号→新号：{changes}。保留原号：{unchanged}。" if changes
            else "not_reported：稿件中没有可重排的数字标签。",
            [row["evidence"] for row in mapping] + reference_evidence)

    if not result["documents"]:
        add("句内引用与数字引文重排结果是什么？",
            "not_reported：输入中没有可读取的稿件。", [])

    dedupe = result["deduplication"]
    comparisons = dedupe["comparisons"]
    pairs = []
    pair_evidence = []
    for pair in comparisons:
        if pair["decision"] == "distinct":
            continue
        criterion = CRITERION_NAMES[pair["criterion"]]
        decision = {"merge": "合并", "review": "待复核", "conflict": "冲突"}[pair["decision"]]
        if pair["decision"] == "merge" and not pair["same_merged_group"]:
            decision = "存在组内冲突，保留分立"
        doi = pair.get("normalized_doi")
        reason = doi or pair["reason"]
        pairs.append(f"{pair['left_key']} / {pair['right_key']}：{decision}（{criterion}，{reason}）")
        sides = [pair["left_evidence"], pair["right_evidence"]]
        pair_evidence.extend(sides)
        if doi:
            for file in dict.fromkeys(row["source_file"] for row in sides if row):
                pair_evidence.extend(
                    {"source_file": file, "line": number}
                    for number, line in enumerate(lines[file], 1) if doi in line.casefold()
                )
    if comparisons:
        distinct = sum(pair["decision"] == "distinct" for pair in comparisons)
        dedupe_answer = f"共比较 {len(comparisons)} 对记录，合并为 {dedupe['merge_count']} 组，{distinct} 对判定为不同记录。"
        if pairs:
            dedupe_answer += "逐对审核结论：" + "；".join(pairs) + "。"
    else:
        dedupe_answer = "not_reported：可解析的书目记录不足两条，无法进行成对比较。"
    add("哪些导出书目记录重复？逐对合并或复核的判据是什么？",
        dedupe_answer, pair_evidence or [row["evidence"] for row in result["references"]])

    conversion = result["conversion"]
    findings = []
    for item in conversion["items"]:
        report = item["round_trip"]
        details = [f"缺失 {field}" for field in report["missing_fields"]]
        details.extend(f"{diff['field']}：{diff['before']} → {diff['after']}" for diff in report["differences"])
        details.extend(str(issue) for issue in report["issues"])
        findings.append(f"{item['key']}（{'、'.join(details) if details else '无字段差异'}）")
    target = "BibTeX" if conversion["target"] == "bibtex" else conversion["target"]
    add(f"转换为 {target} 后，每条记录有哪些字段往返差异？",
        f"共检查 {len(findings)} 条记录。{'；'.join(findings)}。" if findings
        else "not_reported：没有可转换的书目记录。",
        [item["evidence"] for item in conversion["items"]])
    return answers
