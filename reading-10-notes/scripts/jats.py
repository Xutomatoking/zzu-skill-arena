"""Read structured text and locators from local JATS article XML."""

import re
from xml.etree import ElementTree as ET


def _text(node):
    if node is None:
        return ""
    # Ignore labels for bibliography links while retaining figure/table callouts.
    parts = [node.text or ""]
    for child in node:
        if not (child.tag == "xref" and child.get("ref-type") == "bibr"):
            parts.append(_text(child))
        parts.append(child.tail or "")
    return "".join(parts)


def _clean_text(node):
    return re.sub(r"\s+", " ", _text(node)).strip()


def _span(cell, name, maximum):
    value = cell.get(name, "1")
    return min(int(value), maximum) if value.isascii() and value.isdigit() and 1 <= len(value) <= 4 else 1


def _table_rows(table):
    for child in table:
        if child.tag == "tr":
            yield child, "table"
        elif child.tag in {"thead", "tbody", "tfoot"}:
            for row in child.findall("tr"):
                yield row, child.tag


def _table_cells(table):
    rows = list(_table_rows(table))
    used_until = {}
    for row_num, (row, group) in enumerate(rows, 1):
        column = 1
        for cell in row:
            if cell.tag not in {"td", "th"}:
                continue
            colspan = max(1, _span(cell, "colspan", 256))
            rowspan = max(1, _span(cell, "rowspan", len(rows)))
            while any(used_until.get(c, 0) >= row_num for c in range(column, column + colspan)):
                column += 1
            yield cell, {
                "row_id": f"r{row_num}", "column_id": f"c{column}", "row_group": group,
                "rowspan": rowspan, "colspan": colspan, "header": cell.tag == "th",
            }
            for c in range(column, column + colspan):
                used_until[c] = row_num + rowspan - 1
            column += colspan


def read_jats(path):
    root = ET.parse(path).getroot()
    for node in root.iter():
        if "}" in node.tag:
            node.tag = node.tag.rsplit("}", 1)[1]
    if root.tag == "article":
        article = root
    else:
        articles = root.findall("article")
        if len(articles) != 1:
            raise ValueError("expected one JATS article in the file")
        article = articles[0]
    body = article.find("body")
    if body is None:
        raise ValueError("JATS article has no body")
    records = []

    def add(node, lineage, original_id=None, text=None, locator=None):
        value = _clean_text(node) if text is None else text
        if value.strip():
            records.append({
                "paragraph_id": original_id or node.get("id"),
                "section": " / ".join(lineage), "text": value,
                "order": len(records) + 1, "page": None, "locator": locator,
            })

    def structure(node, lineage):
        xml_id = node.get("id")
        label = _clean_text(node.find("label"))
        caption = node.find("caption")
        cap_text = _clean_text(caption)
        if node.tag == "fig":
            loc = {"kind": "figure_caption", "figure_id": xml_id, "label": label} if xml_id else None
            add(node, lineage, xml_id, f"{label} {cap_text}".strip(), loc)
        if node.tag == "table-wrap":
            add(node, lineage, xml_id, f"{label} {cap_text}".strip())
            tables = node.findall("table")
            if xml_id:
                for n, table in enumerate(tables, 1):
                    table_id = xml_id if len(tables) == 1 else f"{xml_id}.{n}"
                    for cell, coordinates in _table_cells(table):
                        locator = {"kind": "table_cell", "table_id": table_id, "label": label, **coordinates}
                        add(cell, lineage, locator=locator)
            note = node.find("table-wrap-foot")
            if note is not None:
                add(note, lineage)

    def walk(node, lineage):
        for child in node:
            if child.tag == "sec":
                label, title = (_clean_text(child.find(t)) for t in ("label", "title"))
                heading = " ".join(dict.fromkeys(x for x in (label, title) if x))
                path = (*lineage, heading) if heading else lineage
                if heading:
                    add(child, path, text=heading)
                walk(child, path)
            elif child.tag == "p":
                add(child, lineage)
                for desc in child.iter():
                    if desc.tag in {"fig", "table-wrap"}:
                        structure(desc, lineage)
            elif child.tag in {"fig", "table-wrap"}:
                structure(child, lineage)
            elif child.tag in {"fig-group", "table-wrap-group", "ack", "app-group", "app"}:
                walk(child, lineage)
            elif child.tag in {"list", "boxed-text", "disp-quote", "disp-formula"}:
                add(child, lineage)
                for desc in child.iter():
                    if desc.tag in {"fig", "table-wrap"}:
                        structure(desc, lineage)

    article_meta = article.find("front/article-meta")
    title_node = article.find("front/article-meta/title-group/article-title")
    if article_meta is not None:
        for abstract in article_meta.findall("abstract"):
            if abstract.get("abstract-type") not in {"graphical", "toc"}:
                label = _clean_text(abstract.find("title")) or "Abstract"
                add(abstract, (label,), text=label)
                walk(abstract, (label,))
    walk(body, ())
    back = article.find("back")
    if back is not None:
        walk(back, ())
    return records, {
        "title": _clean_text(title_node),
        "doi": _clean_text(article.find("front/article-meta/article-id[@pub-id-type='doi']")),
    }

