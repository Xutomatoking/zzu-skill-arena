"""Publish evidence-backed fields and chapter trees for each paper."""

FIELDS = ("问题", "方法", "数据", "结论", "局限", "可复用点")
MISSING = "not_reported"


def chapter_tree(sections):
    roots, stack = [], []
    for section in sections:
        node = {**section, "children": []}
        while stack and stack[-1]["level"] >= node["level"]:
            stack.pop()
        (stack[-1]["children"] if stack else roots).append(node)
        stack.append(node)
    return roots


def evidence_anchor(evidence, paragraphs, source):
    pid = evidence.get("paragraph_id") or evidence.get("caption_paragraph_id")
    if not pid and evidence.get("locator_type") == "table_cell":
        keys = ("table_id", "row_id", "column_id")
        matches = [
            row["paragraph_id"] for row in paragraphs.values()
            if row.get("locator", {}).get("kind") == "table_cell"
            and all(row["locator"].get(key) == evidence.get(key) for key in keys)
        ]
        if len(matches) == 1:
            pid = matches[0]
    row = paragraphs.get(pid)
    if row is None:
        return None
    quote, original = evidence["quote"], row["canonical_text"]
    start, end = evidence.get("char_start"), evidence.get("char_end")
    if start is None and end is None:
        start = original.find(quote)
        if start < 0 or original.find(quote, start + 1) >= 0:
            return None
        end = start + len(quote)
    if not (type(start) is type(end) is int and 0 <= start < end <= len(original)
            and original[start:end] == quote):
        return None
    return {**evidence, "source_id": source, "paragraph_id": pid,
            "char_start": start, "char_end": end, "quote": original[start:end]}


def build_notes(result, indexes, discoveries, primary):
    entries = result.pop("note_fields", {})
    if not isinstance(entries, dict) or entries.keys() - indexes.keys():
        raise ValueError("note_fields 必须按已核验的 source_id 分桶")
    gaps = result["limitations"]
    papers = []
    for source, index in indexes.items():
        paragraphs = {row["paragraph_id"]: row for row in index["paragraphs"]}
        anchors_by_id = {}
        for item in result["evidence"]:
            if (item.get("source_id") or primary) == source:
                anchor = evidence_anchor(item, paragraphs, source)
                if anchor is not None:
                    anchors_by_id[item["evidence_id"]] = anchor
        source_fields = entries.get(source, {})
        if not isinstance(source_fields, dict) or source_fields.keys() - set(FIELDS):
            raise ValueError(f"{source}: note_fields 必须使用六类字段名")
        fields = {}
        for field in FIELDS:
            reported = []
            proposed = source_fields.get(field, MISSING)
            if proposed != MISSING:
                if not isinstance(proposed, list):
                    raise ValueError(f"{source}/{field}: 需要条目列表或 not_reported")
                for item in proposed:
                    if not isinstance(item, dict):
                        raise ValueError(f"{source}/{field}: 条目必须是对象")
                    text, ids = item.get("text"), item.get("evidence_ids")
                    if not isinstance(text, str) or not text.strip() or not isinstance(ids, list) or not ids:
                        raise ValueError(f"{source}/{field}: 缺少笔记正文或证据 ID")
                    anchors = []
                    for eid in ids:
                        anchor = anchors_by_id.get(eid) if isinstance(eid, str) else None
                        if anchor is None:
                            raise ValueError(f"{source}/{field}: {eid!r} 缺失、跨论文或无法重切")
                        anchors.append(anchor)
                    reported.append({"text": text, "anchors": anchors})
            fields[field] = reported or MISSING
            if not reported:
                gaps.append(f"{source}/{field}: {MISSING}，当前材料或已核验草稿未支持该字段。")
        by_section = {
            s["section_id"]: s for s in result["sections"]
            if (s.get("source_id") or primary) == source
        }
        sections = [
            {**by_section.get(heading["section_id"], {}), **heading}
            for heading in result["toc"] if (heading.get("source_id") or primary) == source
        ]
        source_info = discoveries[source]
        metadata = result["paper"] if source == primary else source_info.get("article") or {}
        cited_paragraphs = {anchor["paragraph_id"] for anchor in anchors_by_id.values()}
        papers.append({
            "source_id": source, "title": metadata.get("title") or (
                source if source_info.get("selected_source_id") else source_info["selected_file"]
            ),
            "source_file": source_info["selected_file"], "source_sha256": source_info["source_sha256"],
            "fields": fields, "chapter_tree": chapter_tree(sections),
            "evidence": list(anchors_by_id.values()),
            "paragraphs": [
                {"paragraph_id": row["paragraph_id"], "text": row["canonical_text"],
                 "source_paragraph_id": row["source_paragraph_id"],
                 "pdf_page_index": row["pdf_page_index"]}
                for row in paragraphs.values()
                if row["paragraph_id"] in cited_paragraphs
            ],
        })
    return papers


def enrich_sections(result, indexes, primary):
    from fallback_notes import short_point

    lookups = {source: {row["paragraph_id"]: row for row in index["paragraphs"]}
               for source, index in indexes.items()}
    anchors = {}
    for item in result["evidence"]:
        source = item.get("source_id") or primary
        anchor = evidence_anchor(item, lookups[source], source)
        if anchor is not None:
            anchors[item["evidence_id"]] = anchor
    covered = 0
    for section in result["sections"]:
        if section.get("excluded"):
            continue
        supported = 0
        source = section.get("source_id") or primary
        for point in section.get("key_points", []):
            anchor = next((anchors[eid] for eid in point.get("evidence_ids", [])
                           if eid in anchors and anchors[eid]["source_id"] == source), None)
            if anchor is None:
                continue
            for key in ("paragraph_id", "quote", "char_start", "char_end", "source_id"):
                point[key] = anchor[key]
            if isinstance(point["text"], str) and len(point["text"]) > 40:
                point.setdefault("full_text", point["text"])
                point["text"] = short_point(point["text"])
            if point.get("status") == "reported":
                supported += 1
        covered += bool(supported)
        if supported < 3:
            result["limitations"].append(
                f"{source} / {section['title']}：现有材料或草稿可核验的要点共 {supported} 条。"
            )
    if covered < 5:
        result["limitations"].append(f"全文仅有 {covered} 节可提供带原文引文的要点。")
    return covered, len({(a["source_id"], a["paragraph_id"]) for a in anchors.values()})


COMPARISON_COLUMNS = ("论文", "研究问题", "方法", "数据", "主要发现", "局限")


def publish_comparison(result, papers, findings, groups):
    def cell(entries, anchors):
        reported = []
        for entry in entries:
            text = entry.get("text")
            refs = [anchors[eid] for eid in entry.get("evidence_ids", []) if eid in anchors]
            if text and refs:
                reported.append({"text": text, "anchors": refs})
        return reported or MISSING

    def identity(paper, group=None):
        provenance = {k: paper[k] for k in ("source_id", "source_file", "source_sha256")}
        title = paper["title"]
        return {"text": title if group is None else f"{title} · {group['label']}",
                "evidence": provenance}

    if len(papers) > 1:
        result["comparison_title"] = "跨论文对比"
        rows = []
        for paper in papers:
            anchors = {item["evidence_id"]: item for item in paper["evidence"]}
            fields = paper["fields"]
            rows.append({
                "论文": identity(paper), "研究问题": fields["问题"], "方法": fields["方法"],
                "数据": fields["数据"], "主要发现": (
                    cell(findings.get(paper["source_id"], []), anchors)
                    if findings.get(paper["source_id"]) else fields["结论"]
                ),
                "局限": fields["局限"],
            })
    else:
        result["comparison_title"] = "同文内部对比"
        paper = papers[0]
        anchors = {item["evidence_id"]: item for item in paper["evidence"]}
        rows = []
        for group in groups:
            row = {"论文": {**identity(paper, group),
                            "anchors": cell([group["identity"]], anchors)[0]["anchors"]}}
            for column in COMPARISON_COLUMNS[1:]:
                row[column] = cell([group[column]], anchors) if column in group else MISSING
            rows.append(row)
        if not rows:
            rows = [{**dict.fromkeys(COMPARISON_COLUMNS, MISSING), "论文": identity(paper)}]
            result["limitations"].append("同文内部对比：材料中未抽取到两个可区分的实验组。")
    result["comparison"] = rows


def render_fields(papers):
    lines = ["## 六类论文笔记", ""]
    for paper in papers:
        lines.extend((f"### {paper['title']}（{paper['source_id']}）", ""))
        for name, values in paper["fields"].items():
            lines.extend((f"#### {name}", ""))
            if values == MISSING:
                lines.extend((MISSING, ""))
                continue
            for value in values:
                lines.append(f"- {value['text']}")
                for anchor in value["anchors"]:
                    pid, start, end = (anchor[key] for key in ("paragraph_id", "char_start", "char_end"))
                    quote = anchor["quote"].replace("\n", " ")
                    lines.append(f"  - `{pid}[{start}:{end}]` “{quote}”")
            lines.append("")
    return "\n".join(lines)
