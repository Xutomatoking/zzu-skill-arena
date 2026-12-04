"""Input discovery.

The platform hands us ``/input/case.json`` plus a material bundle whose exact
file names are case-specific (this case: ``corpus-manifest.json``,
``material.json``, ``primary-material.json``, ``secondary-material.json`` and a
publisher JATS XML). We therefore *classify by content, not by file name*, and
write a discovery report so a reviewer can see exactly what was picked up.

Hard rule encoded here: root-level bibliographic metadata (the DOI/title/authors
at the top of case.json) describes the FIRST paper only. It is never copied onto
the second paper.
"""

from __future__ import annotations

import os
import re

from . import jats
from .util import norm_space, read_json, read_text, short_hash, split_sentences

TEXT_KEYS = ("text", "content", "paragraph", "body", "plain_text", "full_text", "value")
ID_KEYS = ("paragraph_id", "para_id", "pid", "p_id", "paragraphid", "id", "key", "index")
META_KEYS = ("doi", "title", "authors", "license", "journal", "year", "source_id", "label")
PAPER_LIST_KEYS = ("papers", "documents", "sources", "articles", "corpus")
SIDE_KEYS = ("primary", "secondary", "paper1", "paper2", "primary-material", "secondary-material")


def discover(input_dir: str) -> dict:
    input_dir = os.path.abspath(input_dir)
    files = _walk(input_dir)
    warnings = []
    case = {}
    task_md = ""
    docs = []
    manifest = []
    seen_paths = set()

    json_files = [p for p in files if p.lower().endswith(".json")]
    xml_files = [p for p in files if p.lower().endswith((".xml", ".jats", ".nxml"))]
    pdf_files = [p for p in files if p.lower().endswith(".pdf")]
    text_files = [p for p in files if p.lower().endswith((".md", ".txt"))]

    # case.json first: it tells us the case id and (when present) the contract.
    for path in json_files:
        name = os.path.basename(path).lower()
        if name == "case.json" or (not case and "case" in name):
            try:
                case = read_json(path)
                seen_paths.add(path)
            except Exception as exc:  # noqa: BLE001 - report, never crash the run
                warnings.append("case.json unreadable: %s" % exc)
            break

    task_path = next((p for p in text_files if os.path.basename(p).lower() == "task.md"), None)
    if task_path is None:
        task_path = next((p for p in text_files if "task" in os.path.basename(p).lower()
                          or os.path.basename(p).lower() in ("readme.md", "instructions.md")), None)
    if task_path is not None:
        task_md = read_text(task_path)
        seen_paths.add(task_path)

    # corpus manifest: a list of sources with DOIs / authors / hashes / licences
    for path in json_files:
        if path in seen_paths:
            continue
        try:
            obj = read_json(path)
        except Exception as exc:  # noqa: BLE001
            warnings.append("%s unreadable: %s" % (os.path.basename(path), exc))
            continue
        entries = _as_manifest(obj)
        if entries:
            manifest = entries
            seen_paths.add(path)
            break

    for path in xml_files:
        try:
            doc = jats.parse(read_text(path), _sid_from_name(path), os.path.basename(path))
            docs.append(doc)
        except Exception as exc:  # noqa: BLE001
            warnings.append("%s: JATS parse failed (%s)" % (os.path.basename(path), exc))

    for path in pdf_files:
        doc = _doc_from_pdf(path, warnings)
        if doc:
            docs.append(doc)

    for path in json_files:
        if path in seen_paths:
            continue
        try:
            obj = read_json(path)
        except Exception:  # noqa: BLE001
            continue
        docs.extend(_docs_from_json(obj, path, warnings))

    # Plain text/markdown fallback only when no structured material was found.
    if not docs and text_files:
        for path in text_files:
            if path in seen_paths:
                continue
            docs.append(_doc_from_text(read_text(path), _sid_from_name(path), os.path.basename(path)))

    docs = _dedupe(docs, warnings)
    docs = _attach_manifest(docs, manifest, warnings)
    docs = _order_docs(docs)
    docs = _apply_root_metadata(docs, case, warnings)

    for idx, doc in enumerate(docs, start=1):
        doc.setdefault("source_id", "P%d" % idx)
        doc.setdefault("label", "P%d" % idx)
        doc["role"] = "primary" if idx == 1 else ("secondary" if idx == 2 else "extra")
        if doc.get("n_paragraphs", 0) == 0:
            warnings.append("source %s has no usable paragraphs" % doc.get("source_id"))

    return {
        "input_dir": input_dir,
        "case": case if isinstance(case, dict) else {},
        "task_md": task_md,
        "tasks": _tasks_from(task_md, case if isinstance(case, dict) else {}),
        "documents": docs,
        "manifest": manifest,
        "warnings": warnings,
        "files": [os.path.relpath(p, input_dir).replace("\\", "/") for p in files],
    }


TASK_ACTIONS = [
    ("build", ("build one graph", "build a graph", "construct a graph", "构建", "建图")),
    ("run_queries", ("run queries", "execute queries", "执行查询", "运行查询")),
    ("list", ("列出", "列举", "哪些", "有哪些", "清单", "汇总", "给出", "list", "enumerate")),
    ("compare", ("比较", "对比", "异同", "差异", "compare", "contrast", "differ")),
    ("explain", ("说明", "解释", "阐述", "为什么", "原因", "explain", "why", "reason")),
    ("record", ("记录", "登记", "标注", "record", "log")),
    ("judge", ("判断", "是否", "能否", "有没有", "determine", "whether", "judge")),
    ("summarize", ("总结", "概括", "归纳", "summarize", "summary")),
    ("extract", ("抽取", "提取", "找出", "识别", "extract", "identify", "find")),
]


def _action_of(text):
    if re.match(r"^(?:record\b|记录)", text, re.IGNORECASE):
        return "record"
    low = text.lower()
    if re.search(r"\b(?:run|execute)\b.{0,45}\bquer(?:y|ies)\b|(?:运行|执行).{0,15}查询", low):
        return "run_queries"
    if re.match(r"^(?:please\s+)?(?:answer|give|provide|report|return)\b", low):
        return "answer"
    for action, cues in TASK_ACTIONS:
        if any(re.search(r"\b" + re.escape(cue) + r"\b", low) if cue.isascii() else cue in low
               for cue in cues):
            return action
    return None


def _is_question(text):
    return text.rstrip().rstrip("*_`\"'”’）)] ").endswith(("?", "\uff1f"))


def _split_subtasks(text):
    """Split "compare X and explain Y" into tasks, but never split inside a word.

    Splitting on every "\u5e76" broke "\u5408\u5e76" (merge) into "\u5408" + "\u5e76";
    the conjunction only counts when the next character starts another action.
    """
    parts = [p.strip() for p in re.split(
        r"(?:\uff1b|;|\n|(?<![\u5408\u4e14\u5e76])[*\uff0c\s]*\u5e76(?=[\u5217\u6bd4\u8bf4\u8bb0\u5224\u603b\u5206\u62bd\u7ed9\u67e5\u5217])"
        r"|\uff0c\s*(?:\u7136\u540e|\u540c\u65f6|\u63a5\u7740)(?=[\u5217\u6bd4\u8bf4\u8bb0\u5224\u603b\u5206\u62bd\u7ed9\u67e5\u5217]))",
        text) if p.strip()]
    out = []
    for part in parts:
        if not out:
            out.append(part)
        elif _action_of(part) or _is_question(part):
            out.append(part)
        else:
            out[-1] = out[-1] + "\uff0c" + part
    return out or [text.strip()]


def _task_blocks(task_md):
    """Join wrapped prose while preserving Markdown item boundaries and line numbers."""
    parts = []
    start = None
    fenced = False
    marker = re.compile(r"^(?:[-*+]\s+|\d+[.)]\s+|\d+、\s*|[(（]\d+[)）]\s*)")
    for lineno, raw in enumerate((task_md or "").splitlines(), 1):
        text = raw.strip()
        prefix = marker.match(text)
        if not text or text.startswith(("#", "```", "~~~")) or prefix:
            if parts:
                yield start, " ".join(parts)
                parts = []
        if text.startswith(("```", "~~~")):
            fenced = not fenced
        elif text.startswith("#") and not fenced and _is_question(text):
            heading = text.lstrip("#").strip()
            yield lineno, marker.sub("", heading)
        elif text and not fenced and not text.startswith("#"):
            if not parts:
                start = lineno
            parts.append(text[prefix.end():] if prefix else text)
    if parts:
        yield start, " ".join(parts)


def _tasks_from(task_md, case):
    """Inventory of requested tasks from task.md and case.json.

    Recognises questions, imperatives, numbered items and multiple subtasks in
    one sentence. No new file: the inventory travels in discovery_report.json
    and result.json.
    """
    raw = []
    for lineno, block in _task_blocks(task_md):
        block = re.sub(r"(\*\*|__)([^\n]+?)\1", r"\2", block)
        for start, end in split_sentences(block):
            for text in re.findall(r".*?[?？][\"'”’）)\]*_`]*|.+$", block[start:end]):
                text = text.strip()
                if _action_of(text) or _is_question(text):
                    raw.append((text, "task.md:%d" % lineno))

    if isinstance(case, dict):
        for key in ("questions", "tasks", "qa", "question_list", "\u95ee\u7b54\u9898", "\u95ee\u9898", "\u9898\u76ee"):
            value = case.get(key)
            if isinstance(value, list):
                for index, item in enumerate(value):
                    if isinstance(item, str) and item.strip():
                        raw.append((item.strip(), "case.json:%s[%d]" % (key, index)))
                    elif isinstance(item, dict):
                        text = item.get("question") or item.get("text") or item.get("task") or item.get("q")
                        if text:
                            raw.append((str(text).strip(), "case.json:%s[%d]" % (key, index)))
            elif isinstance(value, str) and value.strip():
                raw.append((value.strip(), "case.json:%s" % key))

    tasks = []
    seen = set()
    for text, source in raw:
        for piece in _split_subtasks(text):
            action = _action_of(piece)
            key = re.sub(r"\s+", "", piece.lower())
            if key in seen:
                continue
            seen.add(key)
            tasks.append({
                "task_id": "T%d" % (len(tasks) + 1),
                "text": piece,
                "action": action or "answer",
                "source": source,
                "croles": [],
            })
    return tasks


def _walk(root: str):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in sorted(dirnames) if not d.startswith(".")]
        for name in sorted(filenames):
            if name.startswith("."):
                continue
            out.append(os.path.join(dirpath, name))
    return out


def _sid_from_name(path: str) -> str:
    stem = os.path.splitext(os.path.basename(path))[0]
    return stem


def _as_manifest(obj):
    """Accept the several shapes a corpus manifest takes in the wild.

    A paper file also carries a DOI, so "has a doi" is not enough to be a
    manifest. Anything with a ``paragraphs`` list is a paper, never a manifest.
    """
    if isinstance(obj, dict) and isinstance(obj.get("paragraphs"), list):
        return []
    candidates = []
    if isinstance(obj, list):
        candidates = obj
    elif isinstance(obj, dict):
        for key in ("sources", "corpus", "papers", "entries", "items", "documents"):
            if isinstance(obj.get(key), list):
                candidates = obj[key]
                break
        else:
            if "paragraphs" not in obj and any(k in obj for k in ("doi", "license", "sha256", "hash")):
                candidates = [obj]
    cleaned = []
    for item in candidates:
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("paragraphs"), list):
            continue  # a paper mistaken for a manifest entry
        if not any(k in item for k in ("doi", "sha256", "hash", "license", "source_id", "authors")):
            continue
        cleaned.append({
            "source_id": item.get("source_id") or item.get("id") or item.get("paper_id"),
            "doi": item.get("doi"),
            "title": item.get("title"),
            "authors": item.get("authors") or item.get("author"),
            "year": item.get("year") or item.get("published"),
            "license": item.get("license") or item.get("rights"),
            "sha256": item.get("sha256") or item.get("hash") or item.get("source_hash"),
            "file": item.get("file") or item.get("path") or item.get("filename"),
        })
    return cleaned


def _is_para(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    for key in TEXT_KEYS:
        val = obj.get(key)
        if isinstance(val, str) and len(val.strip()) >= 40:
            return True
    return False


def _para_id(obj, fallback: int) -> str:
    for key in ID_KEYS:
        val = obj.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, int):
            return str(val)
    return "p%d" % fallback


def _para_text(obj) -> str:
    best = ""
    for key in TEXT_KEYS:
        val = obj.get(key)
        if isinstance(val, str) and len(val.strip()) > len(best):
            best = val
    return norm_space(best)


def _docs_from_json(obj, path, warnings):
    name = os.path.basename(path)
    docs = []

    papers = _find_papers(obj)
    if papers:
        for idx, paper in enumerate(papers, start=1):
            metas, paras = paper
            if not paras:
                continue
            doc = {
                "source_id": metas.get("source_id") or metas.get("doi") or ("%s-%d" % (os.path.splitext(name)[0], idx)),
                "title": metas.get("title") or "",
                "doi": metas.get("doi"),
                "authors": _as_list(metas.get("authors")),
                "year": metas.get("year"),
                "license": metas.get("license") or "",
                "file": name,
                "format": "json",
                "paragraphs": paras,
                "n_paragraphs": len(paras),
                "has_explicit_pids": any(p.get("pid_source") == "json" for p in paras),
            }
            docs.append(doc)
        return docs

    # Flat paragraph index: paragraphs carry (or inherit) a source hint.
    flat = _flatten_paragraphs(obj)
    if flat:
        groups = {}
        for hint, pid, text, section, order in flat:
            key = hint or "P1"
            groups.setdefault(key, []).append({
                "paragraph_id": pid,
                "section": section,
                "order": order,
                "text": text,
                "kind": "body",
                "pid_source": "json",
            })
        for key in sorted(groups):
            paras = groups[key]
            docs.append({
                "source_id": key,
                "title": "",
                "doi": None,
                "authors": [],
                "license": "",
                "file": name,
                "format": "json-index",
                "paragraphs": paras,
                "n_paragraphs": len(paras),
                "has_explicit_pids": True,
            })
        return docs

    if not docs:
        warnings.append("%s: no paragraphs recognised" % name)
    return docs


def _find_papers(obj, depth=0):
    """Find dicts that carry both metadata and a paragraph list."""
    found = []
    if depth > 4:
        return found
    if isinstance(obj, dict):
        if isinstance(obj.get("paragraphs"), list) and any(k in obj for k in META_KEYS):
            metas = {k: obj.get(k) for k in META_KEYS if k in obj}
            paras = []
            for i, item in enumerate(obj["paragraphs"], start=1):
                if _is_para(item):
                    paras.append({
                        "paragraph_id": _para_id(item, i),
                        "section": str(item.get("section") or ""),
                        "order": i,
                        "text": _para_text(item),
                        "kind": "body",
                        "pid_source": "json",
                    })
                elif isinstance(item, str) and len(item.strip()) >= 40:
                    paras.append({
                        "paragraph_id": "p%d" % i,
                        "section": "",
                        "order": i,
                        "text": norm_space(item),
                        "kind": "body",
                        "pid_source": "synthetic",
                    })
            if paras:
                found.append((metas, paras))
                return found
        for key, val in obj.items():
            if isinstance(val, (dict, list)):
                found.extend(_find_papers(val, depth + 1))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_find_papers(item, depth + 1))
    return found


def _flatten_paragraphs(obj, hint=None, out=None, counter=None):
    out = [] if out is None else out
    counter = {"n": 0} if counter is None else counter
    if isinstance(obj, dict):
        if _is_para(obj):
            counter["n"] += 1
            hint2 = hint or obj.get("source_id") or obj.get("paper_id") or obj.get("doc") or obj.get("source")
            out.append((
                str(hint2) if hint2 else None,
                _para_id(obj, counter["n"]),
                _para_text(obj),
                str(obj.get("section") or ""),
                counter["n"],
            ))
            return out
        for key, val in obj.items():
            low = str(key).lower()
            next_hint = hint
            if low in SIDE_KEYS:
                next_hint = low
            elif hint is None and isinstance(val, dict) and ("doi" in val or "title" in val):
                next_hint = val.get("source_id") or val.get("doi") or low
            _flatten_paragraphs(val, next_hint, out, counter)
    elif isinstance(obj, list):
        for item in obj:
            _flatten_paragraphs(item, hint, out, counter)
    return out


def _as_list(val):
    if isinstance(val, list):
        return [str(x) for x in val]
    if isinstance(val, str) and val.strip():
        return [val.strip()]
    return []


def _doc_from_pdf(path, warnings):
    """PDF -> Document. Tries pdftotext first, then pypdf; never raises."""
    text = ""
    try:
        import subprocess
        proc = subprocess.run(["pdftotext", "-layout", path, "-"],
                              capture_output=True, text=True, timeout=180)
        if proc.returncode == 0 and proc.stdout.strip():
            text = proc.stdout
    except Exception:  # noqa: BLE001 - tool missing or blocked; try the library
        pass
    if not text.strip():
        try:
            from pypdf import PdfReader
            reader = PdfReader(path)
            text = "\n\n".join((page.extract_text() or "") for page in reader.pages)
        except Exception as exc:  # noqa: BLE001
            warnings.append("%s: PDF unreadable (%s)" % (os.path.basename(path), exc))
            return None
    if not text.strip():
        warnings.append("%s: PDF has no extractable text (scanned image?)" % os.path.basename(path))
        return None

    blocks = [norm_space(b) for b in re.split(r"\n\s*\n", text) if norm_space(b)]
    if len(blocks) < 5:
        # pdftotext -layout often keeps hard wraps; merge lines into paragraphs
        merged, buf = [], []
        for line in text.split("\n"):
            line = line.strip()
            if not line:
                continue
            buf.append(line)
            joined = " ".join(buf)
            if len(joined) >= 300 and line.endswith((".", "。", "!", "?")):
                merged.append(norm_space(joined))
                buf = []
        if buf:
            merged.append(norm_space(" ".join(buf)))
        blocks = [b for b in merged if b]

    paras = []
    n = 0
    for cleaned in blocks:
        if len(cleaned) < 40:
            continue
        n += 1
        paras.append({
            "paragraph_id": "p%d" % n,
            "section": "",
            "order": n,
            "text": cleaned,
            "kind": "body",
            "pid_source": "pdf",
        })
    if not paras:
        warnings.append("%s: PDF produced no usable paragraphs" % os.path.basename(path))
        return None
    return {
        "source_id": _sid_from_name(path),
        "title": "",
        "doi": None,
        "authors": [],
        "license": "",
        "file": os.path.basename(path),
        "format": "pdf",
        "paragraphs": paras,
        "n_paragraphs": len(paras),
        "has_explicit_pids": False,
    }


def _doc_from_text(text, source_id, filename):
    paras = []
    section = ""
    blocks = [b for b in text.split("\n\n") if b.strip()]
    n = 0
    for block in blocks:
        stripped = block.strip()
        if stripped.startswith("#"):
            section = stripped.lstrip("#").strip()
            continue
        if len(stripped) < 40:
            continue
        n += 1
        paras.append({
            "paragraph_id": "p%d" % n,
            "section": section,
            "order": n,
            "text": norm_space(stripped),
            "kind": "body",
            "pid_source": "synthetic",
        })
    return {
        "source_id": source_id,
        "title": "",
        "doi": None,
        "authors": [],
        "license": "",
        "file": filename,
        "format": "text",
        "paragraphs": paras,
        "n_paragraphs": len(paras),
        "has_explicit_pids": False,
    }


def _dedupe(docs, warnings):
    """Same paper delivered twice (index + full JSON) must not double the evidence."""
    kept = []
    for doc in docs:
        texts = set(short_hash(p["text"], 16) for p in doc.get("paragraphs", []))
        if not texts:
            continue
        duplicate = None
        for other in kept:
            other_texts = set(short_hash(p["text"], 16) for p in other["paragraphs"])
            if not other_texts:
                continue
            overlap = len(texts & other_texts) / float(min(len(texts), len(other_texts)))
            if overlap >= 0.6:
                duplicate = other
                break
        if duplicate is None:
            kept.append(doc)
            continue
        warnings.append("merged duplicate view of %s (%s + %s)" % (
            doc.get("source_id"), duplicate.get("file"), doc.get("file")))
        _merge_doc(duplicate, doc)
    return kept


def _merge_doc(target, extra):
    """Merge two views of the same paper without duplicating paragraphs."""
    by_text = {p["text"]: p for p in target["paragraphs"]}
    have = {p["paragraph_id"] for p in target["paragraphs"]}
    for para in extra["paragraphs"]:
        same = by_text.get(para["text"])
        if same is not None:
            # Prefer the organizer's real paragraph id over a synthesised one.
            if para.get("pid_source") == "jats" and same.get("pid_source") != "jats":
                same["paragraph_id"] = para["paragraph_id"]
                same["pid_source"] = "jats"
                have.add(para["paragraph_id"])
            continue
        if para["paragraph_id"] in have:
            continue
        target["paragraphs"].append(para)
        by_text[para["text"]] = para
        have.add(para["paragraph_id"])
    for key in ("title", "doi", "license"):
        if not target.get(key) and extra.get(key):
            target[key] = extra[key]
    if not target.get("authors") and extra.get("authors"):
        target["authors"] = extra["authors"]
    target["n_paragraphs"] = len(target["paragraphs"])
    target["has_explicit_pids"] = target.get("has_explicit_pids") or extra.get("has_explicit_pids")


def _attach_manifest(docs, manifest, warnings):
    if not manifest:
        return docs
    by_doi = {}
    for entry in manifest:
        if entry.get("doi"):
            by_doi[str(entry["doi"]).lower()] = entry
    used = set()
    for doc in docs:
        entry = None
        if doc.get("doi") and str(doc["doi"]).lower() in by_doi:
            entry = by_doi[str(doc["doi"]).lower()]
        if entry is None:
            # filename match ("primary" / "secondary")
            for cand in manifest:
                fname = str(cand.get("file") or "").lower()
                if fname and fname in str(doc.get("file") or "").lower():
                    entry = cand
                    break
        if entry is None:
            for cand in manifest:
                if id(cand) not in used:
                    entry = cand
                    break
        if entry is None:
            continue
        used.add(id(entry))
        doc["source_id"] = entry.get("source_id") or doc.get("source_id")
        doc["doi"] = doc.get("doi") or entry.get("doi")
        doc["title"] = doc.get("title") or entry.get("title") or ""
        if not doc.get("authors"):
            doc["authors"] = _as_list(entry.get("authors"))
        doc["license"] = doc.get("license") or entry.get("license") or ""
        doc["sha256"] = entry.get("sha256")
        doc["manifest_matched"] = True
    return docs


def _order_docs(docs):
    def key(doc):
        name = str(doc.get("file") or "").lower()
        sid = str(doc.get("source_id") or "").lower()
        if "secondary" in name or "secondary" in sid:
            return (1, name)
        if "primary" in name or "primary" in sid:
            return (0, name)
        return (0.5, name)

    return sorted(docs, key=key)


def _apply_root_metadata(docs, case, warnings):
    """Root DOI/title/authors belong to paper 1. Never propagate them."""
    if not docs:
        return docs
    first = docs[0]
    root_doi = case.get("doi") if isinstance(case, dict) else None
    if root_doi and not first.get("doi"):
        first["doi"] = root_doi
        first["metadata_source"] = "case.json root (paper 1 only)"
    root_title = case.get("title") if isinstance(case, dict) else None
    if root_title and not first.get("title"):
        first["title"] = root_title
    root_authors = case.get("authors") if isinstance(case, dict) else None
    if root_authors and not first.get("authors"):
        first["authors"] = _as_list(root_authors)
    for doc in docs[1:]:
        if doc.get("doi") and root_doi and str(doc["doi"]).lower() == str(root_doi).lower():
            warnings.append("source %s shares the root DOI; treated as a separate view" % doc.get("source_id"))
    return docs
