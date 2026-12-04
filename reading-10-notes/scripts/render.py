#!/usr/bin/env python3
"""render.py — render a structured-literature-notes result.json to Markdown.

Rendering is a pure function of the JSON: no semantic re-extraction, no fabrication.
Verify numbers (if shown) come from a real verify_report.json passed via --verify;
they are never hardcoded.

Usage:
  python3 scripts/render.py --input runs/p1/result.json \
      --out runs/p1/notes.md [--verify runs/p1/verify_report.json]
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from note_fields import COMPARISON_COLUMNS, MISSING


def _zh_status(st):
    return {"reported": "已报告", "not_reported": "全文未报告", "undetermined": "未定",
            "not_applicable": "不适用"}.get(st, st)


def _fmt_locator(e):
    """Generic locator formatter — never %d on a possibly-None field."""
    lt = e.get("locator_type")
    if lt == "paragraph":
        page = e.get("pdf_page_index")
        prefix = f"PDF 第 {page} 页 · " if page is not None else ""
        if e.get("source_id"):
            prefix = f"{e['source_id']} · {prefix}"
        paragraph = e.get("source_paragraph_id") or e.get("paragraph_id")
        return f"{prefix}{paragraph}[{e.get('char_start', 0)}:{e.get('char_end', 0)}]"
    prefix = f"{e['source_id']} · " if e.get("source_id") else ""
    if lt == "table_cell":
        return prefix + "%s 行 %s 列 %s" % (e.get("table_id", "?"), e.get("row_id", "?"), e.get("column_id", "?"))
    if lt == "figure_caption":
        return prefix + "%s 图注 @ %s" % (e.get("figure_id", "?"), e.get("caption_paragraph_id", "?"))
    if lt == "equation":
        return "%s" % (e.get("equation_id") or "%s[%d:%d]" % (
            e.get("paragraph_id", "?"), e.get("char_start", 0), e.get("char_end", 0)))
    if lt == "supplement":
        return "%s %s" % (e.get("file_id", "?"), e.get("internal_locator", "?"))
    return "?"


def render(result, verify=None):
    p = result.get("paper", {})
    L = []
    L.append("# %s" % (p.get("title") or result.get("case_id")))
    if p.get("doi"):
        L.append("DOI: %s" % p["doi"])
    if p.get("venue"):
        L.append("出处: %s" % p["venue"])

    # page/locator disclaimer from text_processing.note (not hardcoded)
    note = result.get("text_processing", {}).get("note")
    if note:
        L.append("")
        L.append("> %s" % note)

    n_total = len(result.get("toc", []))
    n_extracted = sum(1 for s in result.get("sections", []) if s.get("key_points"))
    L.append("")
    L.append("状态: `%s`；TOC %d 节 / 已抽取 %d 节" % (result.get("status"), n_total, n_extracted))

    answers = result.get("answers")
    if isinstance(answers, list) and any(isinstance(x, dict) and x.get("answer") for x in answers):
        L.extend(("", "## 任务回答"))
        for answer in answers:
            if isinstance(answer, dict) and isinstance(answer.get("answer"), str):
                anchors = " ".join(f"[{eid}]" for eid in answer.get("evidence_ids", []))
                L.append(f"- **{answer.get('question') or '回答'}** {answer['answer']} {anchors}".rstrip())

    card = result.get("card", {})
    L.append("")
    L.append("## 研究问题")
    L.append("- %s `[%s]`" % (card.get("research_question", {}).get("text") or "—",
                            _zh_status(card.get("research_question", {}).get("status"))))
    L.append("")
    L.append("## 外部数据集")
    ext = card.get("external_dataset", {})
    L.append("- %s `[%s]`" % (ext.get("text") or ext.get("reason") or "—", _zh_status(ext.get("status"))))
    L.append("")
    L.append("## 方法")
    methods = card.get("methods", {})
    for it in methods.get("items", []):
        L.append("- %s `[%s]`" % (it.get("text"), _zh_status(it.get("status"))))
    if methods.get("status") == "not_reported" and not methods.get("items"):
        L.append(f"- {methods.get('reason') or '—'} `[not_reported]`")
    L.append("")
    L.append("## 主要发现")
    for f in card.get("findings", []):
        cnd = ", ".join(f.get("condition_ids", [])) or "无前置条件"
        L.append("- **%s** %s（条件: %s）`[%s]`" % (f.get("finding_id"), f.get("text"), cnd,
                                                _zh_status(f.get("status"))))
    if result.get("change_log", {}).get("mode") == "rule_fallback":
        for finding in card.get("main_findings", []):
            anchors = " ".join(f"[{eid}]" for eid in finding.get("evidence_ids", []))
            text = finding.get("text") or finding.get("reason")
            L.append(f"- {text} {anchors} `[{finding['status']}]`")
    L.append("")
    L.append("## 结论")
    L.append("- %s `[%s]`" % (card.get("conclusions", {}).get("text") or "—",
                            _zh_status(card.get("conclusions", {}).get("status"))))
    L.append("")
    L.append("## 局限")
    L.append("- %s `[%s]`" % (card.get("limitations", {}).get("text") or "—",
                            _zh_status(card.get("limitations", {}).get("status"))))

    # conditions (readable, so CND-001 does not require opening the JSON)
    conds = result.get("conditions", [])
    if conds:
        L.append("")
        L.append("## 前提条件")
        for c in conds:
            val = "" if c.get("value") is None else (" = %s" % c["value"])
            unit = "" if not c.get("unit") else (" %s" % c["unit"])
            L.append("- `%s` %s%s%s `[%s]`" % (c["condition_id"], c.get("text"), val, unit,
                                               _zh_status(c.get("status"))))

    # comparisons (readable)
    comps = result.get("comparisons", [])
    if comps:
        L.append("")
        L.append("## 对照")
        for c in comps:
            out = c.get("outcome", {}).get("name") or c.get("label")
            estimate = c.get("estimate")
            value = estimate if estimate is not None else c.get("raw_statistics") or "—"
            L.append("- `%s` %s: %s `[%s]`" % (c["comparison_id"], out,
                                               value,
                                               _zh_status(c.get("status"))))

    if result.get("comparison"):
        L.extend(("", f"## {result['comparison_title']}", "",
                  "| " + " | ".join(COMPARISON_COLUMNS) + " |",
                  "| " + " | ".join("---" for _ in COMPARISON_COLUMNS) + " |"))
        for row in result["comparison"]:
            cells = []
            for name in COMPARISON_COLUMNS:
                value = row[name]
                entries = value if isinstance(value, list) else [value]
                rendered = []
                for entry in entries:
                    if entry == MISSING:
                        rendered.append(MISSING)
                        continue
                    text = " ".join(entry["text"].split()).replace("|", "\\|")
                    anchors = " ".join(f"[{a['evidence_id']}]" for a in entry.get("anchors", []))
                    provenance = entry.get("evidence", {}).get("source_id", "").replace("|", "\\|")
                    rendered.append(f"{text} {anchors or provenance}".strip())
                cells.append("<br>".join(rendered))
            L.append("| " + " | ".join(cells) + " |")

    L.append("")
    L.append("---")
    L.append("## 分章笔记（章节映射，非固定模板）")
    for s in result.get("sections", []):
        L.append("")
        label = f"{s['source_id']} · " if s.get("source_id") else ""
        L.append("### %s%s — %s" % (label, s.get("section_id"), s.get("title")))
        if s.get("excluded"):
            L.append("*（排除：%s）*" % (s.get("excluded_reason") or "未说明"))
            continue
        if s.get("purpose"):
            L.append("> %s" % s["purpose"])
        for kp in s.get("key_points", []):
            anchors = " ".join("[%s]" % e for e in kp.get("evidence_ids", []))
            pid = f"`{kp['paragraph_id']}` " if kp.get("paragraph_id") else ""
            quote = f" “{kp['quote']}”" if kp.get("quote") and kp["quote"] != kp.get("text") else ""
            L.append(f"- {kp.get('text')} {pid}{anchors}{quote}")

    L.append("")
    L.append("---")
    L.append("## 证据锚点")
    for e in result.get("evidence", []):
        quote = e.get("quote") or ""
        shown = quote[:70] + ("…" if len(quote) > 70 else "")
        L.append("- `%s` @ %s %s" % (e["evidence_id"], _fmt_locator(e), shown))

    # real verify numbers, if a verify report was supplied (never hardcoded)
    if verify:
        qm = verify.get("quote_match", {})
        lv = verify.get("locator_valid", {})
        sc = verify.get("structural_coverage", {})
        L.append("")
        L.append("---")
        L.append("## 机器校验（来自 verify_report.json）")
        L.append("- 引文重切: %d/%d %s；定位器: %d/%d %s；结构覆盖: %s" % (
            qm.get("passed", 0), qm.get("checked", 0), qm.get("status", "?"),
            lv.get("passed", 0), lv.get("checked", 0), lv.get("status", "?"),
            sc.get("status", "?")))
        review = verify.get("claim_support", {})
        L.append(f"- 论断支持记录：{review.get('status', 'not_evaluated')}")
        if review.get("status") in {"reviewed", "failed"}:
            L.append(f"- 复核者：{review['reviewer']}。范围：{review['sample_scope']}。结果：{review['result']}。")


    unc = result.get("uncertainty", {})
    if result.get("limitations"):
        L.extend(("", "## 交付限制与待复核项"))
        L.extend(f"- {item}" for item in result["limitations"])
    if unc.get("undetermined") or unc.get("unreported") or unc.get("conflicts"):
        L.append("")
        L.append("## 缺失声明")
        for x in unc.get("undetermined", []):
            L.append("- 未定: %s" % x)
        for x in unc.get("unreported", []):
            L.append("- 全文未报告: %s" % x)
        for x in unc.get("conflicts", []):
            L.append("- 来源冲突: %s" % x)

    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--verify", help="verify_report.json for real check numbers")
    args = ap.parse_args()
    with open(args.input, encoding="utf-8") as fh:
        result = json.load(fh)
    verify = None
    if args.verify and os.path.isfile(args.verify):
        with open(args.verify, encoding="utf-8") as fh:
            verify = json.load(fh)
    md = render(result, verify)
    with open(args.out, "w", encoding="utf-8") as fh:
        fh.write(md)
    print("rendered %s -> %s (%d chars)" % (args.input, args.out, len(md)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
