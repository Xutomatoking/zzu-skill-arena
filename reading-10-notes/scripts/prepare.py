#!/usr/bin/env python3
"""prepare.py — deterministic input -> canonical paragraphs + section candidates.

Deterministic contract (see SKILL.md R3):
  * one immutable canonical_text per paragraph; quotes and char offsets bind to it;
  * paragraph_id = P{page:02d}-{seq:03d}, stable under fixed input + parser version;
  * normalization: NFC, whitespace collapse, dehyphenation (recorded);
  * pages are physical PDF pages when a PDF is present; for JSON/text input without
    pages a deterministic synthetic page index is assigned and recorded as such.

Inputs: PDF, JATS XML, JSON paragraph index, or plain .txt/.md.
Outputs: discovery_report.json, paragraphs.json, toc.json.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import unicodedata
from xml.etree.ElementTree import ParseError

from fallback_notes import INLINE_HEADING, heading_number, is_heading
from jats import read_jats
from pdfblocks import build as build_pdf_blocks

PARSER_VERSION = "0.6.0"

TEXT_KEYS = ("text", "content", "paragraph", "body", "plain_text", "full_text", "value")
ID_KEYS = ("paragraph_id", "para_id", "pid", "p_id", "paragraphid", "id", "key", "index")

TABLE_CAPTION_RE = re.compile(r"^\s*(Table|TABLE)\s+(\d+|[IVXLC]+)[\.\:\s]", re.M)
FIGURE_CAPTION_RE = re.compile(r"^\s*(Fig(?:ure)?\.?|FIGURE)\s+(\d+)[\.\:\s]", re.I)


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s or "")


def _collapse_ws(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def _dehyphenate(s: str) -> str:
    # "word-\nword" -> "wordword"; "well-known" (single line) is left alone.
    return re.sub(r"([A-Za-z])-\n\s*([a-z])", r"\1\2", s)


def canonicalize(s: str) -> str:
    return _collapse_ws(_nfc(_dehyphenate(_nfc(s or ""))))


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _walk(root: str):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        for name in sorted(filenames):
            if not name.startswith("."):
                out.append(os.path.join(dirpath, name))
    return out


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _is_para(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    for k in TEXT_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and len(v.strip()) >= 20:
            return True
    return False


def _para_id(obj, fallback):
    for k in ID_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, int):
            return str(v)
    return "p%d" % fallback


def _para_text(obj) -> str:
    best = ""
    for k in TEXT_KEYS:
        v = obj.get(k)
        if isinstance(v, str) and len(v.strip()) > len(best):
            best = v
    return best


def _outline_titles(items):
    for item in items:
        if isinstance(item, list):
            yield from _outline_titles(item)
        elif getattr(item, "title", None):
            yield _collapse_ws(item.title)


def extract_pdf_pages(path, warnings):
    """Return physical pages, extraction backend and optional PDF outline titles."""
    pages = []
    titles = set()
    try:
        from pypdf import PdfReader
        reader = PdfReader(path)
        try:
            titles = set(_outline_titles(reader.outline))
        except Exception as exc:  # optional outline must not block page extraction
            warnings.append(f"PDF outline unreadable: {exc}")
        for i, page in enumerate(reader.pages, start=1):
            try:
                pages.append((i, page.extract_text() or ""))
            except Exception as exc:  # other pages remain usable
                warnings.append(f"pypdf page {i}: {exc}")
                pages.append((i, ""))
        if any(text.strip() for _, text in pages):
            return pages, "pypdf", titles
    except Exception as exc:
        warnings.append(f"pypdf failed: {exc}")
    try:
        import subprocess
        proc = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"],
                              capture_output=True, encoding="utf-8", timeout=120)
        if proc.returncode == 0 and proc.stdout.strip():
            return list(enumerate(proc.stdout.removesuffix("\f").split("\f"), start=1)), "pdftotext", titles
        if proc.stderr.strip():
            warnings.append("pdftotext: " + proc.stderr.strip())
    except (OSError, subprocess.TimeoutExpired, UnicodeError) as exc:
        warnings.append(f"pdftotext failed: {exc}")
    return pages, None, titles


def _paragraphs_from_json(obj, path, warnings):
    """Return list of dicts {paragraph_id, section, text, order}."""
    out = []
    if isinstance(obj, dict):
        # single document with a paragraphs list
        if isinstance(obj.get("paragraphs"), list):
            for i, item in enumerate(obj["paragraphs"], 1):
                if isinstance(item, str) and len(item.strip()) >= 20:
                    out.append({"paragraph_id": "p%d" % i, "section": "",
                                "text": item, "order": i})
                elif _is_para(item):
                    out.append({"paragraph_id": _para_id(item, i),
                                "section": str(item.get("section") or ""),
                                "text": _para_text(item), "order": i,
                                "source_id": str(item.get("source_id") or item.get("source") or "")})
            return out
        # flat paragraph index inside a keyed wrapper
        for key in ("paragraphs", "sections", "body"):
            val = obj.get(key)
            if isinstance(val, list):
                out = _paragraphs_from_json(val, path, warnings)
                if out:
                    return out
    elif isinstance(obj, list):
        for i, item in enumerate(obj, 1):
            if isinstance(item, str) and len(item.strip()) >= 20:
                out.append({"paragraph_id": "p%d" % i, "section": "", "text": item, "order": i,
                            "source_id": ""})
            elif _is_para(item):
                out.append({"paragraph_id": _para_id(item, i),
                            "section": str(item.get("section") or ""),
                            "text": _para_text(item), "order": i,
                            "source_id": str(item.get("source_id") or item.get("source") or "")})
    if not out:
        warnings.append("%s: no paragraphs recognised" % os.path.basename(path))
    return out


def _text_blocks(text, outline_titles=(), *, pdf=False):
    lines = []
    for line in text.splitlines():
        inline = INLINE_HEADING.fullmatch(line)
        if not line.strip() or inline or is_heading(line, pdf=pdf) or _collapse_ws(line) in outline_titles:
            if lines:
                yield "\n".join(lines)
                lines.clear()
            if inline:
                yield inline[1]
                lines.append(inline[2])
            elif line.strip():
                yield line.strip()
        else:
            lines.append(line)
    if lines:
        yield "\n".join(lines)


def _detect_sections(paras, outline_titles):
    """Assign section to paragraphs that carry none, using heading heuristics."""
    current = ""
    numbered = []
    for p in paras:
        if p.get("section"):
            current = p["section"]
            continue
        text = p["original_text"].splitlines()[0].strip()
        m = _collapse_ws(text) in outline_titles or is_heading(text, pdf=p["page_source"] == "physical")
        if m and text == p["original_text"].strip() and len(text) <= 90:
            number = heading_number(text)
            if number:
                while numbered and not number.startswith(numbered[-1][0] + "."):
                    numbered.pop()
                numbered.append((number, text))
                current = " / ".join(title for _, title in numbered)
            else:
                numbered.clear()
                current = text
            p["heading"] = True
        p["section"] = current
    return paras


def run(input_dir, out_dir, source_filter=None, selected_file=None):
    warnings = []
    files = _walk(input_dir)
    paper_files = []

    for path in files:
        name = os.path.basename(path).lower()
        if name not in {"case.json", "task.md", "instructions.md"} and name.endswith(
            (".pdf", ".xml", ".jats", ".nxml", ".json", ".txt", ".md")
        ):
            paper_files.append(path)

    if selected_file is not None:
        paper_files = [p for p in paper_files if
                       os.path.normcase(os.path.abspath(p)) == os.path.normcase(selected_file)]
        if not paper_files:
            warnings.append("selected material file not found or unsupported")
    elif len(paper_files) > 1:
        materials = [p for p in paper_files if os.path.basename(p).lower() != "readme.md"]
        paper_files = materials or paper_files
        if len(paper_files) > 1:
            warnings.append("multiple candidates; confirm the material against task.md")

    # Prefer PDF, then original JATS, then pre-extracted inputs.
    paras = []
    path = None
    source_sha256 = None
    doc_format = None
    backend = None
    outline_titles = set()
    unnumbered_hints = set()
    pdf = [p for p in paper_files if p.lower().endswith(".pdf")]
    jats = [p for p in paper_files if p.lower().endswith((".xml", ".jats", ".nxml", ".jats.txt"))]
    article = None
    if pdf:
        doc_format = "pdf"
        path = pdf[0]
        source_sha256 = sha256_file(path)
        layout = build_pdf_blocks(path, os.path.join(out_dir, "pdfblocks"))
        if layout["status"] == "success":
            backend = "pdfblocks/" + layout["backend"]
            for page in layout["pages"]:
                if not page["usable_for_sequencing"]:
                    warnings.append(f"PDF layout: inspect physical page {page['page']} for OCR, encoding or column order")
            for block in layout["blocks"]:
                text = block["text"]
                has_heading = any(is_heading(line, pdf=True) or INLINE_HEADING.fullmatch(line)
                                  for line in text.splitlines())
                parts = _text_blocks(text, pdf=True) if has_heading else (text,)
                for part, body in enumerate(parts, 1):
                    block_id = block["block_id"] if part == 1 else f"{block['block_id']}.{part}"
                    paras.append({"paragraph_id": block_id, "section": "", "text": body,
                                  "order": len(paras) + 1, "page": block["page"]})
            pages = []
        else:
            if layout.get("error"):
                warnings.append("PDF layout: " + layout["error"]["message"])
            pages, backend, outline_titles = extract_pdf_pages(path, warnings)
        numbered_titles = {
            _collapse_ws(line.strip()[len(number):].lstrip(".、) "))
            for _, text in pages
            for line in text.splitlines()
            if is_heading(line, pdf=True) and (number := heading_number(line.strip()))
        }
        # Avoid reopening numbered sections when the same text labels a diagram.
        unnumbered_hints = outline_titles - numbered_titles
        blank = [str(n) for n, text in pages if not text.strip()]
        if blank:
            warnings.append("PDF pages without text (inspect for OCR): " + ", ".join(blank))
        for page_no, page_text in pages:
            for block in _text_blocks(page_text, unnumbered_hints, pdf=True):
                paras.append({"paragraph_id": None, "section": "",
                              "text": block, "order": len(paras) + 1,
                              "page": page_no})
    elif jats:
        doc_format = "jats"
        path = jats[0]
        source_sha256 = sha256_file(path)
        try:
            paras, article = read_jats(path)
        except (OSError, ParseError, ValueError) as exc:
            warnings.append(f"JATS parse failed: {exc}")
    else:
        jsons = [p for p in paper_files if p.lower().endswith(".json")]
        if jsons:
            doc_format = "json"
            best = None
            for jp in jsons:
                try:
                    obj = _read_json(jp)
                    raw = _paragraphs_from_json(obj, jp, [])
                    # prefer the file that yields the most paragraphs (skip manifests)
                    if raw and (best is None or len(raw) > len(best[1])):
                        best = (jp, raw)
                except Exception as exc:  # noqa: BLE001
                    warnings.append("%s unreadable: %s" % (os.path.basename(jp), exc))
            if best:
                path, raw = best
                source_sha256 = sha256_file(path)
                for p in raw:
                    paras.append({"paragraph_id": p["paragraph_id"], "section": p.get("section", ""),
                                  "text": p["text"], "order": p["order"], "page": None,
                                  "source_id": p.get("source_id", "")})
            else:
                warnings.append("no JSON file yielded paragraphs")
        else:
            texts = [p for p in paper_files if p.lower().endswith((".txt", ".md"))]
            if texts:
                doc_format = "text"
                path = texts[0]
                source_sha256 = sha256_file(path)
                with open(path, encoding="utf-8-sig") as stream:
                    raw = stream.read()
                for i, b in enumerate(_text_blocks(raw), 1):
                    paras.append({"paragraph_id": None, "section": "", "text": b,
                                  "order": i, "page": None})
            else:
                warnings.append("no paper file found (pdf/jats/json/txt/md)")

    if not paras:
        warnings.append("no usable paragraphs extracted")

    # optional source filter (multi-paper corpora carry a source_id per paragraph)
    source_ids = sorted({p.get("source_id") for p in paras if p.get("source_id")})
    if source_filter:
        paras = [p for p in paras if p.get("source_id") == source_filter]
        if not paras:
            warnings.append("source filter %r matched no paragraphs" % source_filter)

    elif len(source_ids) > 1:
        warnings.append("multiple source IDs; select each requested paper with --source")
        paras = []

    # Stable ordinal buckets for non-PDF paragraph IDs
    pages_synthetic = doc_format != "pdf"
    if pages_synthetic and paras:
        per_page = 15
        for i, p in enumerate(paras):
            p["page"] = (i // per_page) + 1

    # canonical text + stable ids
    out_paras = []
    seq_by_page = {}
    for p in paras:
        canonical = canonicalize(p["text"])
        if not canonical:
            continue
        page = p["page"] or 0
        seq_by_page[page] = seq_by_page.get(page, 0) + 1
        pid = "P%02d-%03d" % (page, seq_by_page[page])
        out_paras.append({
            "paragraph_id": pid,
            "source_paragraph_id": p.get("paragraph_id"),
            "source_id": p.get("source_id", ""),
            "pdf_page_index": page if not pages_synthetic else None,
            "page_source": "physical" if not pages_synthetic else "synthetic",
            "section": p.get("section") or "",
            "order": p.get("order"),
            "canonical_text": canonical,
            "original_text": p["text"],
            **({"locator": p["locator"]} if p.get("locator") else {}),
        })

    _detect_sections(out_paras, unnumbered_hints)

    # figure/table caption locator hints
    captions = []
    for p in out_paras:
        if p.get("locator"):
            if p["locator"]["kind"] == "figure_caption":
                captions.append({"paragraph_id": p["paragraph_id"], **p["locator"]})
            continue
        t = p["canonical_text"]
        m = TABLE_CAPTION_RE.match(t)
        if m:
            captions.append({"paragraph_id": p["paragraph_id"], "kind": "table_cell",
                             "table_id": "Table %s" % m.group(2)})
        m = FIGURE_CAPTION_RE.match(t)
        if m:
            captions.append({"paragraph_id": p["paragraph_id"], "kind": "figure_caption",
                             "figure_id": "Figure %s" % m.group(2)})

    sections = {}
    for paragraph in out_paras:
        lineage = paragraph["section"].split(" / ") if paragraph["section"] else []
        for depth, title in enumerate(lineage, start=1):
            path_key = tuple(lineage[:depth])
            if path_key not in sections:
                number = heading_number(title)
                entry = {"section_id": str(len(sections) + 1), "title": title,
                         "level": max(depth, number.count(".") + 1) if number else depth}
                if number:
                    entry["number"] = number
                sections[path_key] = entry
            page = paragraph["pdf_page_index"]
            if page is not None:
                sections[path_key].setdefault("pdf_page_start", page)
                sections[path_key]["pdf_page_end"] = page

    toc = list(sections.values())

    report = {
        "parser_version": PARSER_VERSION,
        "input_dir": input_dir,
        "files": [os.path.relpath(p, input_dir).replace("\\", "/") for p in files],
        "source_sha256": source_sha256,
        "selected_file": os.path.relpath(path, input_dir).replace("\\", "/") if path else None,
        "material_candidates": [os.path.relpath(p, input_dir).replace("\\", "/") for p in paper_files],
        "doc_format": doc_format,
        "pdf_backend": backend,
        "pdf_outline_titles": sorted(outline_titles),
        "available_source_ids": source_ids,
        "selected_source_id": source_filter,
        "pages_synthetic": pages_synthetic,
        "text_processing": {
            "normalization": "NFC", "whitespace": "collapse", "hyphenation": "dehyphenate",
            "cross_page": "split_at_page_boundary", "canonical_stored": True,
        },
        "n_paragraphs": len(out_paras),
        "n_captions": len(captions),
        "warnings": warnings,
    }

    index = {"paragraphs": out_paras}
    if doc_format == "jats":
        index["structured_source"] = "jats"
        report["article"] = article
        report["n_table_cells"] = sum(p.get("locator", {}).get("kind") == "table_cell" for p in out_paras)
    paragraphs_path = os.path.join(out_dir, "paragraphs.json")
    with open(paragraphs_path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(index, fh, ensure_ascii=False, indent=2)
    report["paragraphs_sha256"] = sha256_file(paragraphs_path)
    with open(os.path.join(out_dir, "discovery_report.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)
    with open(os.path.join(out_dir, "toc.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump({"toc": toc, "captions": captions}, fh, ensure_ascii=False, indent=2)
    return report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--source", help="only keep paragraphs with this source_id (multi-paper corpora)")
    ap.add_argument("--file", help="material file relative to the input directory")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    selected = os.path.abspath(os.path.join(args.input, args.file)) if args.file else None
    try:
        report = run(args.input, args.out, source_filter=args.source, selected_file=selected)
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"WARN: {exc}", file=sys.stderr)
        return 1
    print("prepare: %d paragraphs, format=%s, pages_synthetic=%s%s" % (
        report["n_paragraphs"], report["doc_format"], report["pages_synthetic"],
        ", source=%s" % args.source if args.source else ""))
    for w in report["warnings"]:
        print("WARN:", w, file=sys.stderr)
    return 0 if report["n_paragraphs"] > 0 else 1


if __name__ == "__main__":
    sys.exit(main())
