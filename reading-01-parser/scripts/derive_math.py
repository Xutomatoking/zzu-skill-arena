"""从可核对的等式文本与 PDF 字形转写 LaTeX。"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

from pdfblocks import CAPTION_PREFIX, in_graphic


EQ_NUMBER = re.compile(r"[(（]\s*([A-Z]?\d{1,3}[a-z]?)\s*[)）]\s*$")
EQUAL = re.compile(r"(?<![<>!≠])=(?!=)")
MATH_OPERATOR = re.compile(
    r"[=+*/^_×⋅·±∓≤≥≠≈∼∑∫√<>]|"
    r"(?<=[\w)\]])\s*[-−]\s*(?=[\w(\\])|\\(?:frac|cdot|times|sum|int|sqrt|ne)\b"
)
LEGEND = re.compile(r"^(?:exp\.|calc\.|theory\b|experiment\b|legend\b|图例|\([a-z]\)(?=\s|$))", re.I)
GREEK = {
    char: "\\" + unicodedata.name(char).rsplit(" ", 1)[-1].lower()
    for char in "αβγδεζηθικλμνξπρστυφχψω"
}
GREEK.update(zip("ΓΔΘΛΞΠΣΥΦΨΩ", ("\\" + name for name in
             ("Gamma", "Delta", "Theta", "Lambda", "Xi", "Pi", "Sigma",
              "Upsilon", "Phi", "Psi", "Omega"))))
GREEK.update({"µ": r"\mu", "∆": r"\Delta", "λ": r"\lambda", "ϵ": r"\varepsilon", "ϑ": r"\vartheta",
              "ϕ": r"\varphi", "ϱ": r"\varrho", "ϖ": r"\varpi", "ς": r"\varsigma",
              **dict(zip("ΑΒΕΖΗΙΚΜΝΟΡΤΧ", "ABEZHIKMNOPTX")), "ο": "o"})
SYMBOLS = {**GREEK, "−": "-", "–": "-", "×": r"\times", "⋅": r"\cdot", "·": r"\cdot",
           "±": r"\pm", "∓": r"\mp", "≤": r"\le", "≥": r"\ge", "≠": r"\ne",
           "≈": r"\approx", "∼": r"\sim", "∞": r"\infty", "∑": r"\sum", "∫": r"\int",
           "⟨": r"\langle", "⟩": r"\rangle", "°": r"^{\circ}", "′": "'", "″": "''",
           "∗": r"\ast", "ℏ": r"\hbar", "→": r"\to", "∂": r"\partial"}
SCRIPTS = re.compile(r"([⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁱⁿ]+)|([₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎ₐₑₕᵢⱼₖₗₘₙₒₚᵣₛₜᵤᵥₓ]+)")
FUNCTIONS = {"exp", "sin", "cos", "tan", "arcsin", "arccos", "arctan", "log", "ln", "det", "lim", "max", "min"}
UNITS = {"K", "T", "J", "Hz", "m", "s", "V", "A", "N", "mol", "Pa", "eV", "meV", "keV", "GeV",
         "kg", "cm", "mm", "nm", "W", "C", "emu", "emuK", "Ti"}
PROSE = re.compile(r"\b(?:a weak|and|or|of|for|from|where|with|the|this|that|was|were|is|are|"
                   r"near|our|at|by|give|gives|in|we|shows?|calc|exp\.)\b", re.I)
LONG_WORD = re.compile(r"[A-Za-z]{4,}")
ATOM = r"(?:\([^()=/]+\)|\d+(?:\.\d+)?|\\[A-Za-z]+|[A-Za-z])(?:[_^]\{[^{}]+\}){0,2}"
SLASH = re.compile(rf"(?<![\w./\\}}\)])({ATOM})\s*/\s*({ATOM})(?![\w./^_(])")
DISPLAY_PROSE = re.compile(r"[\u3400-\u9fff。！？@]|\b(?:let|if|when|set|see|note|but|use)\b", re.I)
INLINE_DOLLAR = re.compile(r"(?<![\\$])\$(?!\$)((?:\\.|[^\\$\r\n]){1,120})(?<!\\)\$(?![$\d])")
INLINE_GREEK = re.compile("[" + "".join(GREEK) + "]")
INLINE_SCRIPT = re.compile(r"[_^](?:\{[^{}\s]{1,16}\}|[A-Za-z0-9]{1,12})")
INLINE_TOKEN = re.compile(r"[\w^{}−+′./|=<>≤≥≈≠]+")


def _equation_like(text):
    text = re.sub(r"\\[A-Za-z]+", "", text)
    return (len(text) <= 400 and not PROSE.search(text)
            and all(word in FUNCTIONS or word in UNITS or word == "const"
                    for word in LONG_WORD.findall(text)))


def _script(match):
    marker = "^" if match[1] else "_"
    return marker + "{" + unicodedata.normalize("NFKC", match[0]) + "}"


def _latex_text(text):
    text = text.replace("̸=", "≠").replace("≠", "≠")
    text = SCRIPTS.sub(_script, text)
    if any(c not in SYMBOLS and not (c.isascii() and (c.isalnum() or c in " +-*=.,()[]{}_^/<>!|;:%'\\"))
           for c in text):
        return None
    text = "".join(SYMBOLS.get(c, c) + (" " if SYMBOLS.get(c, "").startswith("\\") else "")
                   for c in text)
    text = re.sub(r"([_^])\s*([A-Za-z0-9]+)", r"\1{\2}", text)
    text = re.sub(r"(?<!\\)\b(" + "|".join(sorted(FUNCTIONS)) + r")\b", r"\\\1", text)
    text = re.sub(r"(?<=\d)\s*(" + "|".join(sorted(UNITS, key=lambda u: (-len(u), u))) + r")\b",
                  r"\\,\\mathrm{\1}", text)
    text = re.sub(r"\bconst\b", r"\\mathrm{const}", text)
    return text.replace("%", r"\%")


def _finish(latex):
    if not latex:
        return None
    latex = re.sub(r"\s+", " ", latex).strip().rstrip(".,").rstrip()
    latex = re.sub(r"\s+([_^,;.)\]])", r"\1", latex)
    if (not MATH_OPERATOR.search(latex)
            or latex.startswith(("=", "/")) or latex.endswith(("+", "-", "=", "/", "^", "_"))):
        return None
    stack = []
    for char in latex:
        if char in "([{":
            stack.append(char)
        elif char in ")]}":
            if not stack or stack.pop() != {")": "(", "]": "[", "}": "{"}[char]:
                return None
    if stack or latex.count("|") % 2:
        return None

    def fraction(match):
        numerator, denominator = (value[1:-1] if value.startswith("(") else value
                                  for value in match.groups())
        return r"\frac{" + numerator + "}{" + denominator + "}"

    return SLASH.sub(fraction, latex)


def _plain_equation(text):
    if len(text.splitlines()) != 1 or not (MATH_OPERATOR.search(text) or SCRIPTS.search(text)):
        return None
    if not _equation_like(text):
        return None
    return _finish(_latex_text(text))


def _display_text(text):
    if any(text[:match.start()].strip() or text[match.end():].strip(" \t.,。")
           for match in INLINE_DOLLAR.finditer(text)):
        return False
    return (MATH_OPERATOR.search(text) and not DISPLAY_PROSE.search(text)
            and _equation_like(text)
            and not re.fullmatch(r"\d{1,4}([./-])\d{1,2}\1\d{1,4}", text))


def _span_text(spans, baseline, size):
    """以较小字形相对主基线的位置判断上下标。"""
    parts = []
    scripts = {}
    anchor_right = None

    def flush():
        for marker, value in scripts.items():
            parts.append(marker + "{" + value + "}")
        scripts.clear()

    for span in sorted(spans, key=lambda s: s["bbox"][0]):
        text = span["text"].strip()
        if not text:
            continue
        if span["font"].startswith("CMEX"):
            # 该字库中的控制码对应伸缩定界符。其它字形需要可靠的字符映射。
            text = text.translate({18: "(", 19: ")", 20: "[", 21: "]"})
            if span["text"].strip() == text:
                return None
        latex = _latex_text(text)
        if latex is None:
            return None
        x, y = span["origin"]
        if span["size"] <= 0.86 * size and abs(y - baseline) >= 0.10 * size:
            if anchor_right is None or x - anchor_right > 0.35 * size:
                return None
            marker = "_" if y > baseline else "^"
            scripts[marker] = scripts.get(marker, "") + latex
        else:
            if not span["font"].startswith("CMEX") and abs(y - baseline) > 0.22 * size:
                return None
            flush()
            if anchor_right is not None and x - anchor_right > 0.09 * size:
                parts.append(" ")
            parts.append(latex)
            anchor_right = span["bbox"][2]
    flush()
    return "".join(parts)


def _with_fraction_bars(spans, baseline, size, bars):
    remaining = list(spans)
    for x0, y0, x1, y1 in bars:
        y = (y0 + y1) / 2
        if abs(y - (baseline - 0.24 * size)) > 0.12 * size:
            continue
        over_bar = [s for s in remaining if x0 - 1.5 <= s["bbox"][0] and
                    s["bbox"][2] <= x1 + 1.5 and 0.2 <= abs(s["origin"][1] - y) <= 1.15 * size]
        top = [s for s in over_bar if y - 1.15 * size <= s["origin"][1] <= y - 0.12 * size]
        bottom = [s for s in over_bar if y + 0.42 * size <= s["origin"][1]]
        if not top or not bottom:
            continue
        num_base = max(top, key=lambda s: s["size"])["origin"][1]
        den_base = max(bottom, key=lambda s: s["size"])["origin"][1]
        # 某些下标的基线低于分线，它们仍然跟随分子的主字形。
        top = [s for s in over_bar if abs(s["origin"][1] - num_base) <
               abs(s["origin"][1] - den_base)]
        bottom = [s for s in over_bar if s not in top]
        num = _span_text(top, num_base, max(s["size"] for s in top))
        den = _span_text(bottom, den_base, max(s["size"] for s in bottom))
        if not num or not den:
            return None
        remaining = [s for s in remaining if s not in over_bar]
        remaining.append({"latex": r"\frac{" + num + "}{" + den + "}", "bbox": (x0, y, x1, y),
                          "origin": (x0, baseline), "size": size, "text": "", "font": ""})
    chunks = []
    group = []
    for span in sorted(remaining, key=lambda s: s["bbox"][0]):
        if "latex" not in span:
            group.append(span)
            continue
        preceding = _span_text(group, baseline, size)
        if preceding is None:
            return None
        chunks.extend((preceding, span["latex"]))
        group.clear()
    tail = _span_text(group, baseline, size)
    return "".join(chunks) + tail if tail is not None else None


def _within(span, box):
    x0, y0, x1, y1 = span["bbox"]
    return box[0] - 1 <= x0 and x1 <= box[2] + 1 and box[1] - 2 <= (y0 + y1) / 2 <= box[3] + 2


def _numbered_row(block, marker, page, neighbours):
    tag = next((s for line in page["lines"] for s in line
                if _within(s, block["bbox"]) and EQ_NUMBER.fullmatch(s["text"].strip())
                and EQ_NUMBER.fullmatch(s["text"].strip())[1] == marker), None)
    if not tag:
        return None, [], False
    right, baseline = tag["origin"]
    size = tag["size"]
    gutter = page.get("gutter")
    left = gutter if gutter and block.get("column") == 1 else 0
    def row_at(y):
        return [s for line in page["lines"] for s in line if s["text"].strip()
                and left <= s["origin"][0] < right - 1 and (
                    abs(s["origin"][1] - y) <= 1.18 * size or
                    s["font"].startswith("CMEX") and s["bbox"][1] <= y <= s["bbox"][3])]

    row = row_at(baseline)
    # 标签须在独立等式右侧。靠近同一行末尾的引用编号不能据此扩展。
    if not row or right - max(s["bbox"][2] for s in row) < 0.65 * size:
        return None, [], False
    raw = " ".join(s["text"].strip() for s in sorted(row, key=lambda s: s["origin"][0]))
    evidence_spans = row
    if raw.startswith(("=", "+", "-", "−")):
        above = [s for line in page["lines"] for s in line if EQUAL.search(s["text"])
                 and 1.6 * size < baseline - s["origin"][1] < 3.5 * size
                 and left <= s["origin"][0] < right]
        if above:
            first_row = row_at(max(s["origin"][1] for s in above))
            if _equation_like(" ".join(s["text"].strip() for s in first_row)):
                evidence_spans = row + first_row
    if (not _equation_like(raw) or DISPLAY_PROSE.search(raw)
            or not any(MATH_OPERATOR.search(s["text"]) for s in evidence_spans)):
        return None, [], False
    fragments = [b for b in neighbours if b is not block and len(b["text"]) <= 120
                 and _eligible(b, page) and
                 any(_within(s, b["bbox"]) for s in evidence_spans)
                 and (b["bbox"][3] - b["bbox"][1] <= 4 * size)]
    bars = [bar for bar in page["bars"] if left <= bar[0] and bar[2] < right]
    latex = _finish(_with_fraction_bars(row, baseline, size, bars)) if evidence_spans is row else None
    return latex, fragments, True


def _standalone_line(block, page):
    text = block["text"].strip()
    number = EQ_NUMBER.search(text)
    expression = text[:number.start()].strip() if number else text
    if ("\n" in expression or not _display_text(expression)
            or not re.search(r"\w", expression)):
        return False, None
    if not page:
        return block.get("n_lines", 1) == 1, _plain_equation(expression)
    spans = [s for line in page["lines"] for s in line
             if s["text"].strip() and _within(s, block["bbox"])]
    if not spans:
        return False, None
    primary = max(spans, key=lambda s: s["size"])
    baseline, size = primary["origin"][1], primary["size"]
    x0, _, x1, _ = block["bbox"]
    # 检查同一基线上的相邻字形，避免把 PDF 拆开的行内表达式判为独立公式。
    gutter = page.get("gutter")
    left = gutter if gutter and x0 >= gutter else 0
    right = gutter if gutter and x1 <= gutter else float("inf")
    neighbours = [s for line in page["lines"] for s in line
                  if s["text"].strip() and abs(s["origin"][1] - baseline) <= 0.20 * size
                  and left <= s["origin"][0] < right and not _within(s, block["bbox"])]
    if any(PROSE.search(s["text"]) or DISPLAY_PROSE.search(s["text"])
           or any(word.islower() and word not in FUNCTIONS | UNITS | {"const"}
                  for word in LONG_WORD.findall(s["text"])) for s in neighbours):
        return False, None
    if block.get("n_lines", 1) > 1 and any(
            s["size"] >= 0.86 * size and abs(s["origin"][1] - baseline) > 0.80 * size for s in spans):
        return False, None
    if number:
        spans = [s for s in spans if not EQ_NUMBER.fullmatch(s["text"].strip())]
    if any(x0 <= start <= x1 < end and abs(y - (baseline - 0.24 * size)) <= 0.12 * size
           for start, y, end, _ in page["bars"]):
        return True, None
    return True, _finish(_span_text(spans, baseline, size))


def _eligible(block, page):
    text = block["text"].strip()
    return (block.get("zone", "body") == "body"
            and block.get("kind_guess") not in {"caption_guess", "reference_guess", "heading_guess", "table_guess"}
            and not (CAPTION_PREFIX.match(text) or LEGEND.match(text) or in_graphic(block, page)))


def equation_candidates(blocks, pages):
    by_page = defaultdict(list)
    for b in blocks:
        by_page[b.get("source"), b.get("page")].append(b)
    numbered, fragment_ids = {}, set()
    for key, group in by_page.items():
        page = pages.get(key)
        for b in group:
            if b.get("kind_guess") != "formula_guess" or not _eligible(b, page):
                continue
            text = b["text"].strip()
            number = EQ_NUMBER.search(text)
            latex, fragments, located = (None, [], False)
            if page and number and b.get("bbox"):
                latex, fragments, located = _numbered_row(b, number[1], page, group)
            if not located:
                continue
            numbered[id(b)] = (b, number[1] if number else None, latex, fragments)
            fragment_ids.update(id(fragment) for fragment in fragments)

    for b in blocks:
        if id(b) in numbered:
            yield (*numbered[id(b)], "numbered_display")
            continue
        page = pages.get((b.get("source"), b.get("page"))) if b.get("bbox") else None
        if not _eligible(b, page):
            continue
        text = b["text"].strip()
        if id(b) in fragment_ids:
            # 分式和续行可能各自成为带定位的区块。只含小字号的上下标留在原公式记录内。
            body_size = page.get("body_size", 0)
            has_main_glyph = any(s["size"] >= 0.86 * body_size and s["text"].strip()
                                 and _within(s, b["bbox"]) for line in page["lines"] for s in line)
            if (has_main_glyph and MATH_OPERATOR.search(text)
                    and not (PROSE.search(text) or DISPLAY_PROSE.search(text))):
                yield b, None, None, [], "display_fragment"
            continue
        standalone, latex = _standalone_line(b, page)
        if standalone:
            number = EQ_NUMBER.search(text)
            yield b, number[1] if number else None, latex, [], "standalone_display"


def _inline_word_scripts(block, page, text):
    if not page or not block.get("word_spans") or not block.get("bbox"):
        return
    spans = [s for line in page["lines"] for s in line
             if s["text"].strip() and _within(s, block["bbox"])]
    if not any(s["size"] <= 0.86 * page.get("body_size", 0) for s in spans):
        return
    for start, end, *box in block["word_spans"]:
        token = re.split(r"\[\d|◦|°", text[start:end], maxsplit=1)[0].rstrip(",.;:!?")
        if not token or len(token) > 40 or re.fullmatch(r"[A-Z][a-z]{2,},?\d+", token):
            continue
        glyphs = sorted((s for s in spans if _within(s, box)), key=lambda s: s["bbox"][0])
        if len(glyphs) < 2:
            continue
        primary = max(glyphs, key=lambda s: s["size"])
        baseline, size = primary["origin"][1], primary["size"]
        if "".join(s["text"].strip() for s in glyphs).rstrip(",.;:!?") != token:
            continue
        if not any(s["size"] <= 0.86 * size and abs(s["origin"][1] - baseline) >= 0.10 * size
                   and s["bbox"][0] >= primary["bbox"][2] - 0.15 * size and re.search(r"\w", s["text"])
                   for s in glyphs):
            continue
        latex = _span_text(glyphs, baseline, size)
        latex = latex.strip().rstrip(",.;:!?") if latex and re.search(r"[_^]\{", latex) else None
        yield (start, start + len(token)), latex


def inline_candidates(block, page):
    if not _eligible(block, page) or block.get("kind_guess") == "formula_guess":
        return
    text = block["text"].strip()
    if not text or (not page and _display_text(text)):
        return
    occupied = []
    for match in INLINE_DOLLAR.finditer(text):
        latex = match[1].strip()
        occupied.append(match.span())
        if latex and (text[:match.start()].strip() or text[match.end():].strip(" \t.,。")):
            yield match.span(), latex
    for (start, end), latex in _inline_word_scripts(block, page, text):
        if not any(a < end and start < b for a, b in occupied):
            occupied.append((start, end))
            yield (start, end), latex
    for match in INLINE_TOKEN.finditer(text):
        token = match[0].rstrip(".,:;!?")
        greek = INLINE_GREEK.findall(token)
        if not token or len(token) > 40 or any(a < match.end() and match.start() < b for a, b in occupied):
            continue
        if (SCRIPTS.search(token) or INLINE_SCRIPT.search(token) or
                greek and (len(greek) < len(token) or len(greek) <= 3)):
            latex = _latex_text(token)
            yield (match.start(), match.start() + len(token)), latex.strip() if latex else None
