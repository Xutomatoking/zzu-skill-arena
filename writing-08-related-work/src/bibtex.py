"""Read the literal bibliographic fields in a local BibTeX file."""
import re

ENTRY = re.compile(r"@([a-z]+)\s*([({])", re.I)
FIELD = re.compile(r"\s*([a-z][\w-]*)\s*=\s*", re.I)
COMMENT = re.compile(r"(?m)^\s*%[^\n]*")
FIELDS = {"title", "author", "year", "journal", "doi", "url"}


def group_end(text, start, closing, entry=False):
    """Find the end of a delimited group, respecting nested braces."""
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "\\":
            index += 2
            continue
        if char == closing:
            return index
        if char == "{" or (entry and char == '"'):
            index = group_end(text, index, "}" if char == "{" else '"')
        index += 1
    raise ValueError("BibTeX 分隔符未闭合")


def fields(body):
    result = {}
    pos = 0
    while pos < len(body):
        match = FIELD.match(body, pos)
        if not match:
            break
        pos = match.end()
        parts = []
        while pos < len(body):
            if body[pos] in '{"':
                end = group_end(body, pos, "}" if body[pos] == "{" else '"')
                parts.append(body[pos + 1:end])
                pos = end + 1
            else:
                token = re.match(r"[^,\s#]+", body[pos:])
                if not token:
                    break
                parts.append(token[0])
                pos += token.end()
            while pos < len(body) and body[pos].isspace():
                pos += 1
            if pos == len(body) or body[pos] != "#":
                break
            pos += 1
            while pos < len(body) and body[pos].isspace():
                pos += 1
        name = match[1].lower()
        value = " ".join("".join(parts).split())
        if name in FIELDS and value:
            result[name] = value
        if pos == len(body) or body[pos] != ",":
            break
        pos += 1
    if "author" in result:
        result["authors"] = [name.strip() for name in re.split(r"\s+and\s+", result.pop("author"), flags=re.I)]
    if result.get("year", "").isascii() and result["year"].isdigit():
        result["year"] = int(result["year"])
    return result


def entries(text):
    text = COMMENT.sub("", text)
    pos = 0
    while match := ENTRY.search(text, pos):
        start = match.end() - 1
        end = group_end(text, start, "}" if match[2] == "{" else ")", entry=True)
        pos = end + 1
        if match[1].lower() in {"comment", "preamble", "string"}:
            continue
        key, separator, body = text[start + 1:end].partition(",")
        if separator and key.strip():
            yield key.strip(), fields(body)
