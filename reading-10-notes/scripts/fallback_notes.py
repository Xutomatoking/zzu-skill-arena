"""Build extractive chapter notes with offsets into the canonical paragraph index."""

from collections import defaultdict
from itertools import chain
import re


NUMBERED_HEADING = re.compile(
    r"^(?P<number>[0-9]+(?:\.[0-9]+)*)(?:[.、)]?\s+|[、)](?=\S)|[.、)]?$)(?P<title>.*)$"
)
COMMON_TITLE = (
    r"(?:Abstract|Introduction|Methods?|Materials? and Methods|Results?(?: and Discussion)?|"
    r"Discussion|Conclusions?|References|Acknowledg(?:e)?ments|Appendix|Supplementary(?: Material)?|"
    r"摘要|引言|材料与方法|方法|结果(?:与讨论)?|讨论|结论|参考文献|致谢)"
)
COMMON_HEADING = re.compile(rf"{COMMON_TITLE}\s*[:：]?", re.IGNORECASE)
INLINE_HEADING = re.compile(rf"^\s*({COMMON_TITLE})(?:\s*[:：]\s*|\.\s*[—–]\s*)(\S.*)$", re.IGNORECASE)
SENTENCE_BREAK = re.compile(
    r"(?:[。！？]|[!?](?=\s|$)|(?<!\bet al)(?<!\bFig)(?<!\bFigs)(?<!\bEq)"
    r"(?<!\bi\.e)(?<!\be\.g)(?<!\b(?-i:[A-Z]))\.(?=[\"”’)]*(?:\s|$)))[\"”’）)]*",
    re.IGNORECASE,
)
SUMMARY_SIGNAL = re.compile(
    r"\d|\b(?:results?|conclusions?|conclud\w*|show\w*|found|findings?|increas\w*|decreas\w*)\b|"
    r"结果|结论|表明|显示|发现|提高|降低", re.IGNORECASE,
)
NON_BODY = re.compile(
    r"^(?:references?|bibliography|acknowledg(?:e)?ments|conflicts? of interest|author contributions?|"
    r"supplementary materials?|参考文献|致谢|利益冲突|作者贡献|补充材料)\b|"
    r"^(?:参考文献|致谢|利益冲突|作者贡献|补充材料)$", re.IGNORECASE
)


def heading_number(text):
    match = NUMBERED_HEADING.fullmatch(text)
    return match["number"] if match else None


def is_heading(text, *, pdf=False):
    text = text.strip()
    if COMMON_HEADING.fullmatch(text):
        return True
    match = NUMBERED_HEADING.fullmatch(text)
    if not match or len(text) > 90:
        return False
    title = match["title"].strip()
    if not title:
        return not pdf
    if not title[0].isalpha() or title.endswith(tuple(".?!。！？-")):
        return False
    if pdf:
        # Standalone axes and broken fraction text can start with a bare number.
        marker = text[:match.start("title")].strip()
        if marker.isdigit() and title[0].islower():
            return False
        if re.search(r"[.!?]\s", title):
            return False
    return True


def sentence_spans(text):
    start = 0
    for end in chain((match.end() for match in SENTENCE_BREAK.finditer(text)), (len(text),)):
        raw = text[start:end]
        quote = raw.strip()
        if quote:
            offset = start + len(raw) - len(raw.lstrip())
            yield offset, offset + len(quote), quote
        start = end


def is_heading_row(row):
    title = row["section"].split(" / ")[-1]
    return row.get("heading") or row["canonical_text"] == " ".join(title.split())


POINT_LIMIT = 40


def short_point(text):
    return text if len(text) <= POINT_LIMIT else text[:POINT_LIMIT - 1].rstrip() + "…"


def paragraph_spans(rows):
    return [(row, start, end, quote) for row in rows
            for start, end, quote in sentence_spans(row["canonical_text"])]


def group_spans(rows):
    spans = paragraph_spans(rows)
    count = max(1, min(5, len(spans)))
    boundaries = [i for i in range(1, len(spans)) if spans[i - 1][0] is not spans[i][0]]
    start = 0
    for group in range(count):
        remaining = count - group - 1
        end = len(spans)
        if remaining:
            target = start + (end - start) // (remaining + 1)
            minimum = min(3, (end - start) // (remaining + 1))
            eligible = [i for i in boundaries if start + minimum <= i <= end - remaining * minimum]
            end = min(eligible, key=lambda i: abs(i - target), default=target)
        yield spans[start:end]
        start = end


def select_points(spans):
    selected, deferred = [], []
    seen_paragraphs, seen_texts = set(), set()
    for span in spans:
        row, _, _, quote = span
        preview = short_point(quote)
        if preview in seen_texts:
            continue
        seen_texts.add(preview)
        pid = row["paragraph_id"]
        if pid in seen_paragraphs:
            deferred.append(span)
        else:
            selected.append(span)
            seen_paragraphs.add(pid)
        if len(selected) == 3:
            return selected
    return (selected + sorted(deferred, key=lambda item: not bool(SUMMARY_SIGNAL.search(item[-1]))))[:3]


def build_chapters(index, toc, cite, source, *, group_if_sparse=True):
    rows_by_path = defaultdict(list)
    for row in index["paragraphs"]:
        path = tuple(row["section"].split(" / ")) if row["section"] else ()
        for depth in range(1, len(path) + 1):
            rows_by_path.setdefault(path[:depth], [])
        if not is_heading_row(row):
            rows_by_path[path].append(row)

    # Preparation emits a TOC entry when each nonempty path first appears.
    paths = dict(zip((p for p in rows_by_path if p), toc, strict=True))
    if group_if_sparse:
        paths = {path: heading for path, heading in paths.items()
                 if not any(NON_BODY.match(re.sub(r"^\d+(?:\.\d+)*[.、)]?\s+", "", title))
                            for title in path)}
        body_paths = {""} | {" / ".join(path) for path in paths}
        body_rows = [row for row in index["paragraphs"] if row["section"] in body_paths
                     and not is_heading_row(row)]
    if group_if_sparse and len(paths) < 5:
        chapters = [
            ({"section_id": f"cluster-{i}", "title": f"正文第 {i} 组", "level": 1},
             spans, spans)
            for i, spans in enumerate(group_spans(body_rows), 1)
        ]
    else:
        if rows_by_path.get(()):
            paths = {(): {"section_id": "front_text", "title": "前置文本", "level": 1}, **paths}
        chapters = []
        for path, heading in paths.items():
            rows = rows_by_path[path]
            descendants = [row for child in paths
                           if path and len(child) > len(path) and child[:len(path)] == path
                           for row in rows_by_path[child]]
            body = [row for row in rows + descendants if not row.get("locator")]
            spans = paragraph_spans(body or rows or descendants)
            chapters.append((heading, [(row, 0, len(row["canonical_text"]), row["canonical_text"])
                                       for row in rows], spans))

    headings = []
    sections = []
    for heading, paragraph_ranges, spans in chapters:
        heading = {**heading, "section_id": f"{source}:{heading['section_id']}", "source_id": source}
        headings.append(heading)
        paragraphs = [{"text": quote, "paragraph_id": row["paragraph_id"],
                       "char_start": start, "char_end": end}
                      for row, start, end, quote in paragraph_ranges]
        points = []
        for row, start, end, quote in select_points(spans):
            points.append({**cite(row, start, end, quote), "text": short_point(quote),
                           "status": "reported", "type": "background",
                           "key_point_id": f"chapter-{heading['section_id']}-{len(points) + 1}"})
        sections.append({**heading, "heading": heading["title"], "paragraphs": paragraphs,
                         "key_points": points})
    return headings, sections
