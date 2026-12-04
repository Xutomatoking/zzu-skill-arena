#!/usr/bin/env python3
"""Sentence-level citation discovery and conservative bibkey matching."""
from __future__ import annotations

import argparse
import json
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Sequence, Set, Tuple

from bibparse import evidence, parse_library, record_field

_STOPWORDS = {
    "about", "after", "among", "analysis", "based", "been", "being", "between", "could",
    "does", "during", "effects", "from", "have", "into", "its", "more", "other", "over",
    "show", "shown", "study", "such", "than", "that", "their", "there", "these", "this",
    "through", "under", "using", "very", "were", "when", "where", "which", "while", "with",
    "with", "would", "results", "method", "methods", "paper", "proposed", "model", "models",
}
_TEX_CITATION = re.compile(r"\\cite[a-zA-Z*]*\s*(?:\[[^]]*\]\s*){0,2}\{([^}]+)\}")
_PANDOC_CITATION = re.compile(r"\[[^]\n]*@[A-Za-z0-9_:.#$%&+?<>~/-]+[^]\n]*\]")
_PANDOC_KEY = re.compile(r"(?<![\w@])@([A-Za-z0-9_:.#$%&+?<>~/-]+)")
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n")
_PARAGRAPH_END = re.compile(r"[ \t]*(?:\n[ \t]*\n|\s*\Z)")
_CITATION_SPAN = re.compile(f"(?:{_TEX_CITATION.pattern})|(?:{_PANDOC_CITATION.pattern})")
_CITATION_ONLY = re.compile(rf"(?:{_CITATION_SPAN.pattern}[ \t]*)+[.!?。！？]?")


def split_sentences(text: str, source_file: str = "<memory>") -> List[Dict[str, Any]]:
    """Split on explicit sentence punctuation while preserving exact offsets."""
    boundaries: List[Tuple[int, int]] = []
    start = 0
    index = 0
    closers = {'"', "'", "”", "’", ")", "]", "}"}
    while index < len(text):
        paragraph_break = _PARAGRAPH_BREAK.match(text, index)
        if paragraph_break:
            boundaries.append((start, index))
            start = index = paragraph_break.end()
            continue
        citation = _CITATION_SPAN.match(text, index)
        if citation:
            index = citation.end()
            continue
        char = text[index]
        if char in ".!?!?。！？":
            # Decimal points and common abbreviations do not end a sentence.
            if char == "." and index > 0 and index + 1 < len(text) and text[index - 1].isdigit() and text[index + 1].isdigit():
                index += 1
                continue
            end = index + 1
            while end < len(text) and text[end] in closers:
                end += 1
            boundaries.append((start, end))
            while end < len(text) and text[end].isspace():
                end += 1
            start = end
            index = end
        else:
            index += 1
    if start < len(text):
        boundaries.append((start, len(text)))
    sentences = []
    for start, end in boundaries:
        leading = start
        while leading < end and text[leading].isspace():
            leading += 1
        trailing = end
        while trailing > leading and text[trailing - 1].isspace():
            trailing -= 1
        if leading >= trailing:
            continue
        sentences.append({
            "sentence_id": "%s:s%04d" % (source_file, len(sentences) + 1),
            "text": text[leading:trailing],
            "evidence": evidence(source_file, text, leading, trailing),
        })
    return sentences


def _title_tokens(title: str) -> Set[str]:
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return {
        token for token in re.findall(r"[a-z][a-z0-9-]{3,}", normalized)
        if token not in _STOPWORDS
    }


def _author_surnames(record: Dict[str, Any]) -> Set[str]:
    authors = record_field(record, "author")
    surnames = set()
    for author in re.split(r"\s+and\s+|;", authors, flags=re.I):
        author = author.strip()
        if not author:
            continue
        surname = author.split(",", 1)[0].strip() if "," in author else author.split()[-1]
        surname = re.sub(r"[^\w-]", "", surname, flags=re.UNICODE).casefold()
        if len(surname) >= 2:
            surnames.add(surname)
    return surnames


def _explicit_keys(sentence: str, known_keys: Set[str]) -> List[Tuple[str, str]]:
    found: List[Tuple[str, str]] = []
    for match in _TEX_CITATION.finditer(sentence):
        for key in match.group(1).split(","):
            key = key.strip()
            if key:
                found.append((key, "explicit_tex_citation"))
    for match in _PANDOC_KEY.finditer(sentence):
        key = match.group(1)
        if key in known_keys:
            found.append((key, "explicit_pandoc_citation"))
    for key in sorted(known_keys):
        if re.search(r"(?<![\w.-])" + re.escape(key) + r"(?![\w.-])", sentence):
            found.append((key, "explicit_bibkey_in_sentence"))
    unique = []
    seen = set()
    for key, basis in found:
        if key not in seen:
            unique.append((key, basis))
            seen.add(key)
    return unique


def remap_explicit_citations(text: str, aliases: Dict[str, str]) -> str:
    def replace_tex(match: re.Match[str]) -> str:
        keys = re.sub(r"[^,\s]+", lambda key: aliases.get(key[0], key[0]), match[1])
        return match[0][:match.start(1) - match.start()] + keys + "}"

    text = _TEX_CITATION.sub(replace_tex, text)
    return _PANDOC_KEY.sub(lambda match: "@" + aliases.get(match[1], match[1]), text)


def has_adjacent_explicit_citation(text: str, start: int, end: int, key: str) -> bool:
    for match in _CITATION_SPAN.finditer(text):
        adjacent = ((match.end() <= start and not text[match.end():start].strip())
                    or (end <= match.start() and not text[end:match.start()].strip()))
        if adjacent:
            keys = [value.strip() for value in match[1].split(",")] if match[1] else _PANDOC_KEY.findall(match[0])
            if key in keys:
                return True
    return False


def resolve_citations(
    text: str, records: List[Dict[str, Any]], source_file: str = "<memory>",
    *, sentences: List[Dict[str, Any]] | None = None, include_inferred: bool = True,
) -> List[Dict[str, Any]]:
    known = {record.get("key", ""): record for record in records if record.get("key")}
    output = []
    if sentences is None:
        sentences = split_sentences(text, source_file)
    for sentence in sentences:
        content = sentence["text"]
        explicit = _explicit_keys(content, set(known))
        if explicit:
            end = sentence["evidence"]["char_end"]
            paragraph_end = bool(_CITATION_ONLY.fullmatch(content)) and (
                bool(_PARAGRAPH_END.match(text, end))
            )
            for key, basis in explicit:
                action = "confirmed" if key in known else "unresolved"
                confidence = "high" if key in known else "unverified"
                if paragraph_end and key in known:
                    action, confidence = "review", "ambiguous"
                output.append({
                    "sentence_id": sentence["sentence_id"], "sentence_text": content,
                    "bibkey": key,
                    "placement": "paragraph_end_fallback" if paragraph_end else "sentence",
                    "action": action, "confidence": confidence,
                    "basis": basis, "evidence": sentence["evidence"],
                    "library_evidence": known.get(key, {}).get("evidence"),
                })
            continue
        if not include_inferred:
            continue
        normalized_sentence = unicodedata.normalize("NFKC", content).casefold()
        sentence_tokens = set(re.findall(r"[a-z][a-z0-9-]{3,}", normalized_sentence))
        candidates = []
        for key, record in sorted(known.items()):
            title = record_field(record, "title")
            title_tokens = _title_tokens(title)
            overlap = sorted(title_tokens & sentence_tokens)
            normalized_title = re.sub(r"\W+", "", unicodedata.normalize("NFKC", title).casefold())
            compact_sentence = re.sub(r"\W+", "", normalized_sentence)
            title_exact = len(normalized_title) >= 6 and normalized_title in compact_sentence
            surname_overlap = sorted(name for name in _author_surnames(record) if re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", normalized_sentence))
            if title_exact or len(overlap) >= 2 or (overlap and surname_overlap):
                confidence = "high" if title_exact or len(overlap) >= 3 else "medium"
                basis = {
                    "title_exact_match": title_exact,
                    "title_token_overlap": overlap,
                    "author_surname_overlap": surname_overlap,
                }
                candidates.append((key, confidence, basis, record))
        if len(candidates) == 1:
            key, confidence, basis, record = candidates[0]
            output.append({
                "sentence_id": sentence["sentence_id"], "sentence_text": content,
                "bibkey": key,
                "placement": "sentence",
                "action": "suggested" if confidence == "high" else "review",
                "confidence": confidence,
                "basis": basis,
                "evidence": sentence["evidence"], "library_evidence": record.get("evidence"),
            })
        elif len(candidates) > 1:
            for key, _, basis, record in candidates:
                output.append({
                    "sentence_id": sentence["sentence_id"], "sentence_text": content,
                    "bibkey": key, "action": "review",
                    "placement": "sentence",
                    "confidence": "ambiguous", "basis": {**basis, "reason": "multiple_candidate_records"},
                    "evidence": sentence["evidence"], "library_evidence": record.get("evidence"),
                })
    return output


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("document")
    parser.add_argument("libraries", nargs="+")
    parser.add_argument("--out")
    args = parser.parse_args(argv)
    text = Path(args.document).read_text(encoding="utf-8-sig", errors="replace")
    records = []
    issues = []
    for filename in args.libraries:
        parsed, parse_issues = parse_library(Path(filename))
        records.extend(parsed)
        issues.extend(parse_issues)
    result = {"citations": resolve_citations(text, records, Path(args.document).name), "issues": issues}
    rendered = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
