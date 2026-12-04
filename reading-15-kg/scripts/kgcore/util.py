"""Small shared helpers: stable ids, text normalisation, sentence spans, JSON IO.

No third-party imports. Everything here is deterministic: the same input always
produces the same bytes, which is what makes reruns comparable and node ids
stable across incremental updates.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import unicodedata

WS = re.compile(r"\s+")

# Abbreviations that end with a '.' but do not end a sentence.
ABBREV = {
    "e.g", "i.e", "et al", "fig", "figs", "ref", "refs", "vs", "approx", "no",
    "eq", "eqs", "cf", "al", "dr", "prof", "min", "max", "ca", "resp", "suppl",
    "sec", "tab", "vol", "wt", "at", "inc", "ltd", "co", "st", "mt",
}

CJK_END = "\u3002\uff01\uff1f\uff1b"  # 。！？；
CLOSERS = "\"')]}\u201d\u2019"


def norm_space(text: str) -> str:
    """Collapse runs of whitespace. Applied once per paragraph, then never again,
    so character offsets recorded against ``text`` stay valid forever."""
    return WS.sub(" ", text).strip()


def ascii_slug(text: str, maxlen: int = 44) -> str:
    """Readable, ASCII-only slug. Non-Latin text falls back to a hash upstream."""
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    if len(text) > maxlen:
        text = text[:maxlen].rstrip("-")
    return text


def short_hash(text: str, n: int = 8) -> str:
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:n]


def make_id(prefix: str, key: str) -> str:
    """Content-addressed id: ``PREFIX:slug`` with a hash suffix only when needed.

    The id depends solely on the canonical key, so adding a new paper never
    renumbers existing nodes (the incremental-update requirement).
    """
    slug = ascii_slug(key)
    if len(slug) < 3:
        return "%s:%s" % (prefix, short_hash(key))
    return "%s:%s" % (prefix, slug)


def read_text(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def read_json(path: str):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return json.load(fh)


def write_json(path: str, obj) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=2, sort_keys=False)
        fh.write("\n")


def write_jsonl(path: str, rows) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True))
            fh.write("\n")


def read_jsonl(path: str):
    rows = []
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def find_spans(text: str, needle: str, whole_word: bool = True):
    """All case-insensitive occurrences of ``needle`` in ``text`` as (start, end).

    ``whole_word`` adds ASCII word boundaries only when both ends are
    alphanumeric, so "LFP" does not match inside "LFPX" but "LiFePO4" still
    matches next to a Chinese character.
    """
    if not needle:
        return []
    pattern = re.escape(needle)
    if whole_word and re.match(r"[A-Za-z0-9]", needle) and re.search(r"[A-Za-z0-9]$", needle):
        pattern = r"(?<![A-Za-z0-9])" + pattern + r"(?![A-Za-z0-9])"
    try:
        return [(m.start(), m.end()) for m in re.finditer(pattern, text, flags=re.IGNORECASE)]
    except re.error:
        return []


def split_sentences(text: str):
    """Return [(start, end)] sentence spans. Handles English '.'/'!'/'?' and CJK 。！？"""
    spans = []
    start = 0
    i = 0
    n = len(text)
    while i < n:
        ch = text[i]
        if ch in ".!?" or ch in CJK_END:
            j = i + 1
            while j < n and text[j] in CLOSERS:
                j += 1
            k = j
            while k < n and text[k] in " \t":
                k += 1
            ok = k < n and (ch in CJK_END or text[k].isupper() or text[k].isdigit()
                            or text[k] in "(\"'")
            # 图注式小写开头："… temperature range. a–e shows the Nyquist plots"
            if not ok and k < n and ch == ".":
                nxt = re.match(r"(?:[a-e](?:[\u2013-][a-e])?|shows|summarizes|presents|"
                               r"illustrates|depicts)\b", text[k:k + 14])
                if nxt:
                    ok = True
            if ch == "." and ok:
                # 数字内部的小数点不是句号："1.77" / "0.05C" 不能切句
                if i > 0 and i + 1 < n and text[i - 1].isdigit() and text[i + 1].isdigit():
                    ok = False
                tail = text[start:i]
                word = re.search(r"([A-Za-z][A-Za-z.]*)$", tail)
                if word:
                    token = word.group(1).lower().strip(".")
                    if token in ABBREV or len(token) == 1 and token.isalpha():
                        ok = False
            if ok:
                spans.append((start, j))
                start = k
                i = k
                continue
        i += 1
    if start < n:
        spans.append((start, n))
    return [(a, b) for a, b in spans if text[a:b].strip()]


def truncate(text: str, limit: int = 240) -> str:
    text = norm_space(text)
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "\u2026"


def md_escape(text: str) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


# Unit families: a capacity must be quoted in mAh, an efficiency in %, and so on.
# Without this, "pH 7" or "10C" next to a metric gets reported as its value.
UNIT_FAMILIES = {
    "capacity": ("mAh",),
    "discharge capacity": ("mAh",),
    "charge capacity": ("mAh",),
    "specific capacity": ("mAh",),
    "capacity retention": ("%",),
    "coulombic efficiency": ("%",),
    "initial coulombic efficiency": ("%",),
    "cycling stability": ("%",),
    "energy efficiency": ("%",),
    "ionic conductivity": ("S cm", "S/cm", "mS"),
    "electronic conductivity": ("S cm", "S/cm", "mS"),
    "particle size": ("nm", "\u00b5m", "\u03bcm"),
    "surface area": ("m2", "m\u00b2"),
    "energy density": ("Wh",),
    "power density": ("W",),
    "impedance": ("\u03a9", "ohm"),
    "overpotential": ("mV", "V"),
}

GENERIC_VALUE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(%|mAh\s*g(?:\^?-?1)?|mAh/g|mAh|mA\s*g(?:\^?-?1)?|mA/g|"
    r"S\s*cm(?:\^?-?1)?|S/cm|nm|\u00b5m|\u03bcm|mV|V\b|\u00b0C|\u2103|MPa|ppm|mol)", re.I)


def value_near(quote: str, metric: str):
    """The value that belongs to ``metric`` in ``quote``, or None.

    Only numbers carrying a unit of the metric's own family count, so a nearby
    pH or C-rate cannot be mistaken for the measurement.
    """
    if not quote:
        return None
    low = metric.lower()
    idx = quote.lower().find(low)
    window = quote[max(0, idx - 40): idx + 160] if idx >= 0 else quote
    family = UNIT_FAMILIES.get(low)
    if family:
        for unit in family:
            pattern = re.compile(r"(\d+(?:\.\d+)?)\s*" + re.escape(unit), re.I)
            match = pattern.search(window)
            if match:
                return match.group(0).strip()
        return None
    match = GENERIC_VALUE.search(window)
    return match.group(0).strip() if match else None
