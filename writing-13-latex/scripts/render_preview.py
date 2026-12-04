"""Lay out the generated article templates as a text-only PDF preview."""

import io
import re
from html import escape
from textwrap import wrap

from check_tex import BIB_ENTRY


TEXT_TOKEN = re.compile(
    r"\\(textbackslash|textasciitilde|textasciicircum)\{\}"
    r"|\\([{}$&#_%])|\\(cite|ref)\{([^{}]+)\}|~"
)
LITERALS = {"textbackslash": "\\", "textasciitilde": "~", "textasciicircum": "^"}
CELL_PADDING = 10
CSS = f"""
    body {{ margin: 0; font-family: serif; font-size: 11.5pt;
            line-height: 1.5; color: #222831; }}
    h1 {{ font-size: 28pt; line-height: 1.15; margin: 0 0 25pt; }}
    h2 {{ font-size: 17pt; line-height: 1.2; margin: 0 0 16pt; }}
    h3 {{ font-size: 11pt; margin: 14pt 0 5pt; }}
    p {{ margin: 0 0 10pt; }}
    pre {{ font-family: monospace; font-size: 10pt; line-height: 1.45;
           background-color: #f2f4f6; margin: 0 0 12pt; padding: 8pt 10pt; }}
    table {{ width: 100%; border-spacing: 0; }}
    td, th {{ text-align: left; padding: 6pt {CELL_PADDING}pt; font-size: 11pt; }}
    th {{ background-color: #edf0f3; }}
"""


def plain_text(tex, labels=None):
    def replace(match):
        if match[0] == "~":
            return " "
        named, literal, command, key = match.groups()
        if named:
            return LITERALS[named]
        if literal:
            return literal
        return f"[{key}]" if command == "cite" else (labels or {}).get(key, key)

    return TEXT_TOKEN.sub(replace, tex)


def equation_html(tex, number):
    plain = tex.startswith(r"\refstepcounter{")
    lines = []
    for line in tex.splitlines():
        line = line.strip()
        if not line or line.startswith(("%", r"\begin{equation}", r"\end{equation}",
                                        r"\label{", r"\refstepcounter{", r"\noindent ")):
            continue
        source = plain_text(line.removesuffix(r"\par")) if plain else line
        lines.extend(wrap(source, width=67, replace_whitespace=False))
    if not lines:
        return ""
    display = escape("\n".join(lines))
    return f'<h3>Equation ({number})</h3><pre id="equation-{number}">{display}</pre>'


def table_html(tex, number):
    if r"\begin{table}" not in tex or r"\begin{tabular}" not in tex:
        return ""
    caption = re.search(r"(?ms)^\\caption\{(.*?)\}\n\\label\{", tex)
    tabular = tex.split(r"\begin{tabular}", 1)[1].partition("\n")[2]
    tabular = tabular.split(r"\end{tabular}", 1)[0]
    rules = {r"\toprule", r"\midrule", r"\bottomrule", r"\hline"}
    data = "\n".join(line for line in tabular.splitlines() if line.strip() not in rules)
    row_end = " " + r"\\" + "\n"
    rows = [row.split(" & ") for row in (data + "\n").split(row_end)[:-1]]
    if not rows:
        return ""
    heading = f"Table {number}."
    if caption:
        heading += " " + escape(plain_text(caption.group(1)))
    parts = [f"<h3>{heading}</h3>", "<table>"]
    for index, cells in enumerate(rows):
        row_id = f"table-{number}-row-{index}"
        tag = "th" if index == 0 else "td"
        parts.append(f'<tr id="{row_id}">' + "".join(
            f'<{tag} id="{row_id}-cell-{column}" style="width:{100 / len(cells):g}%">'
            f"{escape(plain_text(cell))}</{tag}>"
            for column, cell in enumerate(cells)
        ) + "</tr>")
    return "\n".join([*parts, "</table>"])


def references_html(bib):
    entries = list(BIB_ENTRY.finditer(bib))
    parts = ["<h2>References</h2>"]
    for index, entry in enumerate(entries):
        end = entries[index + 1].start() if index + 1 < len(entries) else len(bib)
        fields = {}
        for match in re.finditer(
            r'(?i)\b(author|title|journal|booktitle|publisher|year|doi)\s*=\s*'
            r'(?:\{((?:[^{}]|\{[^{}]*\})*)\}|"([^"]*)"|(\d+))',
            bib[entry.end():end],
        ):
            value = next(part for part in match.groups()[1:] if part is not None)
            fields[match[1].lower()] = " ".join(value.replace("{", "").replace("}", "").split())
        author = fields.get("author", "").replace(" and ", "; ")
        venue = fields.get("journal") or fields.get("booktitle") or fields.get("publisher")
        description = ". ".join(value.rstrip(".") for value in (
            author, fields.get("year"), fields.get("title"), venue, fields.get("doi"),
        ) if value)
        key = escape(entry[1])
        parts.append(f"<p><b>[{key}]</b> {escape(description)}</p>")
    return "\n".join(parts)


def article_sections(project):
    """Group each section with its following display items."""
    parts = []
    section = tables = equations = 0
    names = re.findall(r"(?m)^\\input\{([^{}]+)\}$", project["main.tex"])
    labels = {}
    for name in names:
        match = re.search(r"\\label\{([^{}]+)\}", project[f"{name}.tex"])
        if match and (name == "equation" or name.startswith("equation-")):
            equations += 1
            labels[match[1]] = f"({equations})"
        elif match and (name == "table" or name.startswith("table-")):
            tables += 1
            labels[match[1]] = str(tables)
    tables = equations = 0
    for name in names:
        tex = project[f"{name}.tex"].strip()
        if not tex or tex.startswith("%"):
            continue
        if name == "frontmatter":
            title = tex.removeprefix(r"\title{").split("}\n\\author", 1)[0]
            parts.append(f"<h1>{escape(plain_text(title))}</h1>")
        elif name.startswith("sections/"):
            if section:
                yield "\n".join(parts)
                parts = []
            section += 1
            heading, _, body = tex.partition("\n")
            title = heading.removeprefix(r"\section{").removesuffix("}")
            parts.append(f"<h2>{section}. {escape(plain_text(title))}</h2>")
            for paragraph in re.split(r"\n\s*\n", body):
                if paragraph.startswith(r"\textit{"):
                    paragraph = paragraph.removeprefix(r"\textit{").removesuffix("}")
                parts.append(f"<p>{escape(plain_text(paragraph, labels))}</p>")
        elif name == "equation" or name.startswith("equation-"):
            equations += 1
            parts.append(equation_html(tex, equations))
        elif name == "table" or name.startswith("table-"):
            tables += 1
            parts.append(table_html(tex, tables))
        elif name == "references" and project.get("references.bib"):
            if parts:
                yield "\n".join(parts)
            parts = [references_html(project["references.bib"])]
    if parts:
        yield "\n".join(parts)


def draw_table_grids(page, positions):
    rows = {}
    columns = {}
    for name, rect in positions.items():
        if not name.startswith("table-"):
            continue
        row_id, _, cell = name.partition("-cell-")
        if cell:
            if cell != "0":
                columns.setdefault(row_id, []).append(rect[0] - CELL_PADDING)
        else:
            rows[row_id] = rect

    shape = page.new_shape()
    for row_id, (left, top, right, bottom) in rows.items():
        shape.draw_rect((left, top, right, bottom))
        for x in columns.get(row_id, []):
            shape.draw_line((x, top), (x, bottom))
    if rows:
        shape.finish(width=0.5, color=(0.56, 0.60, 0.65), closePath=False)
        shape.commit()
    return {row_id.partition("-row-")[0] for row_id in rows}


def render_preview(project, target):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    paper = fitz.paper_rect("a4")
    margin = 70
    body = fitz.Rect(margin, 76, paper.width - margin, paper.height - 75)
    stream = io.BytesIO()
    positions_by_page = []
    writer = fitz.DocumentWriter(stream)
    try:
        for section in article_sections(project):
            story = fitz.Story(section, user_css=CSS)
            more = True
            while more:
                more, filled = story.place(body)
                if more and fitz.Rect(filled).is_empty:
                    raise ValueError("Preview content does not fit on an A4 page")
                positions = {}
                story.element_positions(lambda p: positions.update({p.id: p.rect})
                                        if p.id and p.open_close & 1 else None)
                positions_by_page.append(positions)
                story.draw(writer.begin_page(paper))
                writer.end_page()
    finally:
        writer.close()

    tables, equations = set(), set()
    footer_color = (0.30, 0.36, 0.43)
    with fitz.open(stream=stream.getvalue(), filetype="pdf") as document:
        for page, positions in zip(document, positions_by_page):
            tables.update(draw_table_grids(page, positions))
            equations.update(name for name in positions if name.startswith("equation-"))
            footer_y = paper.height - 40
            page.draw_line((body.x0, footer_y - 14), (body.x1, footer_y - 14),
                           color=(0.77, 0.80, 0.83), width=0.5)
            page.insert_text((body.x0, footer_y), "text preview, not LaTeX-compiled",
                             fontsize=9, color=footer_color)
            page_number = str(page.number + 1)
            number_width = fitz.get_text_length(page_number, fontname="helv", fontsize=9)
            page.insert_text((body.x1 - number_width, footer_y), page_number,
                             fontsize=9, color=footer_color)
        document.save(target, garbage=3, deflate=True)
        return {"pages": document.page_count, "tables_rendered": len(tables),
                "equations_rendered": len(equations)}
