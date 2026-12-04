"""Extract evidence-linked fallback claims when no agent draft is available."""
from __future__ import annotations

import re

MAX_ASSERTIONS = 40
TERM_LIMIT = 80
SENT_SPLIT = re.compile(
    r"(?:(?<=[.!?。！？])|(?<=[A-Za-z)\]]\.)\d+(?:,\d+)*)\s+(?=[A-Z0-9\[(])"
)
ABBREVIATION = re.compile(r"\b(?:figs?|ref|eq|vs|e\.g|i\.e|et al)\.$", re.I)
INCOMPLETE_SUBJECT = re.compile(r"\b(?:an?|the|of|with|which|that)\s*$", re.I)
INCOMPLETE_TAIL = re.compile(r"\b(?:S\s*=|plateaus?\s+at|spin-)\s*\d+\s*$", re.I)

# Include the auxiliary in the split, and capture the meaningful verb separately.
CUES = (
    "composed of", "consists of", "consist of", "consisted of", "consisting of",
    "synthesized by", "synthesized using", "synthesized via", "synthesized through",
    "synthesized without", "prepared by", "prepared through", "prepared using", "prepared via",
    "synthesized", "prepared", "measured", "measures",
    "governed by", "introduced as", "converted to", "characterized by",
    "relies primarily on", "relies on", "acts as", "reacts with", "react with",
    "dissolves in", "depends on", "contributes to", "performed",
    "leads to", "lead to", "results in", "result in",
    "requires", "require", "forms", "form", "produced", "produces", "yields",
    "promotes", "promote", "facilitates", "inhibits", "inhibit", "suppresses",
    "reduces", "reduce", "limit", "limits",
    "increases", "increased", "decreases", "decreased", "contains", "contain", "exhibits", "exhibited",
    "shows", "show", "showed", "revealed", "confirmed", "delivered",
    "influences", "enables", "is", "are", "was", "were", "has", "have",
)
REACTION_CUES = {"reacts with", "react with"}


def _alternatives(phrases):
    return "|".join(re.escape(phrase).replace(r"\ ", r"\s+")
                    for phrase in sorted(phrases, key=len, reverse=True))


CUE = re.compile(
    r"(?<!\w)(?:(?:is|are|was|were|has|have|can|could|may|might|should|would|will)\s+"
    r"(?:(?:not|first|then|subsequently|strongly|significantly|simultaneously)\s+)*)?"
    r"(?:(?:first|then|subsequently|strongly|significantly|simultaneously)\s+)?"
    r"(?P<verb>" + _alternatives(CUES) + r")(?!\w)", re.I,
)
DEPENDENT_CUES = (
    "leading to the formation of", "leading to", "resulting in", "followed by", "yielding",
    "promoting", "making", "to form",
)
CLAUSE_SPLIT = re.compile(
    r";\s+|,\s+(?=(?:which|" + _alternatives(DEPENDENT_CUES) + r")\b)"
    r"|\s+(?=to form\b)|\s+because\s+"
    r"|\s+and\s+(?=" + CUE.pattern + r"\b)", re.I,
)
DEPENDENT = re.compile(r"^(?P<verb>" + _alternatives(DEPENDENT_CUES) + r")\b", re.I)
ADDITIVE = re.compile(
    r"(?P<subject>\[[^\]\s]+\]\[[^\]\s]+\]|[\w–-]+)\s+"
    r"as (?:an? )?(?:[\w–-]+\s+){0,4}additive for\s+(?P<object>.+)", re.I,
)
TENTATIVE = re.compile(r"\b(?:may|might|could|can|suggests?|predicted|possible|likely)\b", re.I)
NEGATIVE = re.compile(
    r"\b(?:not\b(?!\s+only\b)|neither|no\s+(?:evidence|sign|signature|effect|change))\b", re.I,
)
CAPTION_SUBJECT = re.compile(
    r"^(?:(?:fig\.?\s*\d+\s*)?(?:\([a-z]\)\s*)?(?:[\w-]+\s+){0,2}image of\s+)(?:the\s+)?",
    re.I,
)
CONTEXT_PREFIX = re.compile(
    r"^(?P<context>(?:during|following|without|under)\s+[^,]+),\s*", re.I,
)
DISCOURSE_PREFIX = re.compile(
    r"^(?:however|as a result|initially|to overcome these limitations),\s*", re.I,
)
DISCOURSE_BREAK = re.compile(
    r"(?<!\w)(?:However\s*,\s*|Moreover\b(?:\s*,\s*|\s+)|"
    r"In addition\b(?!\s+to\b)(?:\s*,\s*|\s+))", re.I,
)
TERM_CLAUSE = re.compile(
    r"[；;。！？!?]|\.(?=\s+[A-Z])|"
    r"(?:,\s*|\s+)(?:which|whereas|because|that\s+(?=\w+\s))\b|"
    r"\s+and\s+(?=" + CUE.pattern + r")", re.I,
)
TERM_DETAIL = re.compile(
    r"\s+(?=(?:using|under|during|to promote|in a (?:chemical|continuous stirred tank) reactor)\b"
    r"|of\s+\S+\s*=|\([^)]*\bwt\s*\.?\s*%)", re.I,
)
DEICTIC = re.compile(r"^(?:(?:this|such|the)\s+)(?=[\w\[])|^(?:it|they|which|these|those)$", re.I)
INCOMPLETE_CONVERSION = re.compile(
    r"\binsufficient to fully convert (?P<reactant>.+?) into (?P<product>.+?)"
    r"(?: under (?P<context>[^.]+))?[.]?$", re.I,
)

CONTEXT_REFERENCE = re.compile(r"\b(?:this|these|it|such|they|those)\b", re.I)
CAPTION_FRAGMENT = re.compile(r"^(?:fig\.?\s*\d+|\([a-z]\)\s+)", re.I)
COORDINATED_CLAIMS = re.compile(
    r"\b(?:acts|serves|functions)\s+as\s+[^,;.]+\b(?:precursor|source|agent|catalyst)"
    r"\s+and\s+[^,;.]+\b(?:precursor|source|agent|catalyst)\b"
    r"|\b(?:enables|facilitates|promotes)\s+simultaneous\s+[^,;.]+,\s+[^,;.]+,\s+and\s+[^,;.]+",
    re.I,
)
COORDINATED_EFFECTS = re.compile(r"^enhanced\s+\w+\s+and\s+\w+\s+properties\b", re.I)
DOUBLE_NEGATIVE = re.compile(
    r"\bnot\s+(?:(?:be|entirely|necessarily|completely)\s+)*"
    r"(?:without|unable|unlikely|uncommon|unrelated|in(?:adequate|capable|consistent|sufficient)|impossible)\b"
    r"|\b(?:cannot|could not|does not|did not)\b[^,;.!?]{1,80}\bwithout\b", re.I,
)
FIGURE_HIGHLIGHT = re.compile(r"^highlighted in (?:blue|red|green|yellow|white|black)\b", re.I)
METHOD_VERB = re.compile(r"^(?:prepared|synthesized) (?:through|via|by)$")
METHOD_OBJECT = re.compile(
    r"^(?:an? )?(?:scalable )?(?P<method>[\w-]+) (?:route|process)(?P<detail> in .+)?$", re.I,
)


def ambiguous_claim(row, quote):
    obj = row.get("object")
    label = obj.get("text") if isinstance(obj, dict) else None
    return bool(DOUBLE_NEGATIVE.search(quote) or (isinstance(label, str) and (
        (COORDINATED_CLAIMS.search(quote) and re.search(r"\band\b", label, re.I))
        or COORDINATED_EFFECTS.search(label)
    )))


def evidence_grade(row, *, fallback):
    """Grade the exact sliced quote, before validation and export."""
    quote = row["evidence"].get("quote")
    if row.get("status") not in ("asserted", "conflict") or not quote:
        return None, None
    predicate = row.get("predicate", {})
    verb = predicate.get("source_verb")
    if predicate.get("id") == "local:relates_to" and (
        not isinstance(verb, str) or not verb.strip()
    ):
        return "C", "仅有 relates_to，缺少明确的原文关系动词"
    if row.get("minimal") is False:
        return "B", "引文保留了先行词、共享条件或其他必要上下文"
    if CONTEXT_REFERENCE.search(quote):
        return "B", "原文含指代，需要上下文补足先行词"
    if fallback and (CAPTION_FRAGMENT.match(quote) or verb == "additive for"):
        return "B", "引文为图注或名词短语，依赖上下文补足陈述或实验条件"
    return "A", None


def _sentences(text):
    start = 0
    for match in SENT_SPLIT.finditer(text):
        end = match.start()
        if not ABBREVIATION.search(text[max(start, end - 10):end]):
            yield start, end
            start = match.end()
    if start < len(text):
        yield start, len(text)


def normalize_term(text):
    """Keep the first complete phrase. Leave removed details available in evidence."""
    text = re.sub(r"\s*\(\s*\)(?=[\s.,;]|$)", "", text)
    text = " ".join(text.split()).strip(" ,;:.；。")
    text = TERM_CLAUSE.split(text, maxsplit=1)[0].strip(" ,;:")
    if len(text) > TERM_LIMIT or "." in text:
        text = TERM_DETAIL.split(text, maxsplit=1)[0].rstrip(" ,;:")
    return text


def pure_term(text):
    return (isinstance(text, str) and 0 < len(text) <= TERM_LIMIT
            and not re.search(r"[.;。；]|^(?:it|they|which|these|those)$", text, re.I)
            and TERM_CLAUSE.search(text) is None)


def evidence_windows(text):
    """Split at discourse transitions without changing the paragraph string."""
    start = 0
    for marker in DISCOURSE_BREAK.finditer(text):
        end = len(text[:marker.start()].rstrip(" ,;\t\r\n"))
        if end > start:
            yield start, end
        start = marker.end()
    if text[start:].strip():
        yield start, len(text)


def _event(subject, verb, prior_verb, obj, preceding):
    if verb == "to form" and prior_verb in REACTION_CUES and subject and obj:
        return f"Reaction of {subject} with {normalize_term(obj)}"
    if verb in {"yielding", "followed by"} and prior_verb.startswith(("prepared", "synthesized")):
        return normalize_term(obj)
    # Keep an explicitly named process in a clause such as "reactions occur".
    if re.search(r"\boccurs?$", preceding, re.I):
        return re.sub(r"\s+occurs?$", "", DISCOURSE_PREFIX.sub("", preceding), flags=re.I)
    return subject


def _parts(sentence):
    """Yield a relation and terms, retaining a preceding subject for coordinated verbs."""
    separators = list(CLAUSE_SPLIT.finditer(sentence))
    boundaries = [*separators, None]
    subject = ""
    obj = ""
    prior_verb = ""
    start = 0
    subject_start = 0
    object_start = 0
    previous_separator = ""
    for boundary in boundaries:
        end = boundary.start() if boundary else len(sentence)
        clause = sentence[start:end].strip()
        clause_start = start + len(sentence[start:end]) - len(sentence[start:end].lstrip())
        clause_end = clause_start + len(clause)
        preceding = sentence[:start].rstrip(" ,;")
        start = boundary.end() if boundary else end
        if previous_separator.startswith(";"):
            subject = ""
            obj = ""
            prior_verb = ""
        previous_separator = boundary[0] if boundary else ""
        explicit_subject = False
        if clause.casefold().startswith("which "):
            if not obj:
                continue
            subject = obj.strip()
            clause = clause[6:]
        dependent = DEPENDENT.match(clause)
        if dependent:
            verb = dependent["verb"].casefold()
            # "Making X a Y" requires identifying both X and Y before it can be exported.
            actor = _event(subject, verb, prior_verb, obj, preceding)
            if actor and verb != "making":
                target = clause[dependent.end():]
                evidence_end = clause_end
                evidence_start = subject_start
                minimal = False
                if verb == "to form":
                    target = target.split(":", 1)[0]
                    evidence_end = clause_start + dependent.end() + len(target.rstrip())
                    # The reactants and product are arguments of one reaction.
                    minimal = prior_verb in REACTION_CUES
                    if minimal:
                        clause = sentence[subject_start:evidence_end]
                if verb in {"yielding", "followed by"} and prior_verb.startswith(("prepared", "synthesized")):
                    evidence_start = object_start
                    minimal = True
                    if verb == "followed by":
                        target = re.split(r"\s+using\s+", target, maxsplit=1, flags=re.I)[0]
                        evidence_end = clause_start + dependent.end() + len(target.rstrip())
                persistence = re.search(r"\s+and\s+the persistence of\s+", target, re.I)
                if verb == "leading to the formation of" and persistence:
                    first_start = DISCOURSE_PREFIX.match(sentence)
                    yield (actor, verb, target[:persistence.start()], clause,
                           first_start.end() if first_start and subject_start == 0 else subject_start,
                           clause_start + dependent.end() + persistence.start(),
                           bool(re.search(r"\boccurs?$", preceding, re.I)))
                    yield (actor, "persistence of", target[persistence.end():], clause,
                           subject_start, evidence_end, False)
                    continue
                yield actor, verb, target, clause, evidence_start, evidence_end, minimal
            continue
        for match in CUE.finditer(clause):
            prefix = clause[:match.start()].strip()
            if prefix and re.search(r"[A-Za-z\u4e00-\u9fff]", prefix):
                if INCOMPLETE_SUBJECT.search(prefix):
                    continue
                if prefix.casefold() not in {"it", "they"} or not subject:
                    term = DISCOURSE_PREFIX.sub("", prefix, count=1)
                    term = CONTEXT_PREFIX.sub("", term, count=1)
                    subject = CAPTION_SUBJECT.sub("", term, count=1)
                    if not sentence[clause_start:clause_end].casefold().startswith("which "):
                        subject_start = clause_start
                        explicit_subject = True
            elif prefix or not subject:
                continue
            obj = clause[match.end():]
            object_start = clause_start + match.end() + len(obj) - len(obj.lstrip())
            if not normalize_term(obj):
                break
            verb = " ".join(match["verb"].casefold().split())
            if verb == "measured":
                auxiliary = clause[match.start():match.start("verb")].strip().casefold()
                if auxiliary.startswith(("is", "are", "was", "were")) or prefix.endswith(","):
                    method = re.match(r"\s*(?:by|using|with)\s+(.+)", obj, re.I)
                    if method:
                        yield method[1], verb, subject, clause, subject_start, clause_end, explicit_subject
                        break
                    if auxiliary:
                        verb = f"{auxiliary} measured"
                    else:
                        verb = "measured " + obj.split(maxsplit=1)[0].casefold()
            if verb in {"increases", "increased", "decreases", "decreased"} and re.match(
                r"\s+(?:with|by|from|to|at|under|on|monotonically|significantly)\b", obj, re.I,
            ):
                obj = clause[match.start("verb"):]
            conversion = INCOMPLETE_CONVERSION.search(obj) if verb in {"is", "was"} else None
            if conversion:
                target = f"Complete conversion of {conversion['reactant']} into {conversion['product']}"
                yield subject, "insufficient to fully convert", target, clause, subject_start, clause_end, explicit_subject
            elif not (
                verb in REACTION_CUES and boundary
                and re.match(r"to form\s+", sentence[start:], re.I)
                and pure_term(f"Reaction of {subject} with {normalize_term(obj)}")
                and pure_term(normalize_term(re.split(r"[:;,]", sentence[start + len("to form"):], 1)[0]))
            ):
                yield subject, verb, obj, clause, subject_start, clause_end, explicit_subject
            prior_verb = verb
            break

    # A method clause can also state which samples received a specific additive.
    additive = ADDITIVE.search(sentence)
    if additive:
        yield additive["subject"], "additive for", additive["object"], additive[0], *additive.span(), True


def extract(paragraphs, max_assertions=MAX_ASSERTIONS):
    assertions = []
    skipped = 0
    seen = set()
    for paragraph in paragraphs:
        text = paragraph.get("text") or ""
        windows = ((offset + start, offset + end)
                   for offset, stop in evidence_windows(text)
                   for start, end in _sentences(text[offset:stop]))
        for start, end in windows:
            start += len(text[start:end]) - len(text[start:end].lstrip())
            end -= len(text[start:end]) - len(text[start:end].rstrip())
            quote = text[start:end]
            if not quote or INCOMPLETE_TAIL.search(quote):
                continue
            count_before = len(assertions)
            context = CONTEXT_PREFIX.match(quote)
            for subject, verb, obj, clause, left, right, minimal in _parts(quote):
                subject = DEICTIC.sub("", normalize_term(subject))
                if verb in {"introduced as", "additive for"}:
                    obj = TERM_DETAIL.split(obj, maxsplit=1)[0]
                obj = normalize_term(obj)
                if not pure_term(subject) or not pure_term(obj):
                    continue
                if verb in {"is", "are", "was", "were"} and FIGURE_HIGHLIGHT.match(obj):
                    continue
                source = paragraph["source_id"]
                key = (source, subject.casefold(), verb, obj.casefold())
                if key in seen:
                    continue
                if len(assertions) >= max_assertions:
                    return _merge_method_restatements(assertions), skipped
                seen.add(key)
                negative = verb in {"synthesized without", "insufficient to fully convert"} or NEGATIVE.search(clause)
                row = {
                    "id": f"A{len(assertions) + 1}",
                    "subject": {"text": subject},
                    "predicate": {
                        "id": "local:relates_to", "label": "relates to",
                        "vocabulary": "local", "unmapped": True, "source_verb": verb,
                    },
                    "object": {"text": obj},
                    "status": "asserted",
                    "polarity": "negative" if negative and not DOUBLE_NEGATIVE.search(clause) else "neutral",
                    "modality": "suggestive" if TENTATIVE.search(clause) else "factual",
                    "confidence_basis": "规则兜底抽取，未经语义复核",
                    "evidence": {
                        "paragraph_id": paragraph["paragraph_id"],
                        "anchor": quote[left:right],
                        "quote_start": start + left,
                        "quote_end": start + right,
                    },
                    "provenance": {"source_id": source},
                }
                conditions = [context["context"]] if context else []
                if verb == "insufficient to fully convert":
                    conversion = INCOMPLETE_CONVERSION.search(clause)
                    if conversion["context"]:
                        conditions.append("Under " + conversion["context"])
                if conditions:
                    row["conditions"] = [{"text": condition} for condition in conditions]
                row["minimal"] = minimal
                assertions.append(row)
            skipped += len(assertions) == count_before
    return _merge_method_restatements(assertions), skipped


def _merge_method_restatements(assertions):
    """Prefer a scoped method statement over a matching generic restatement."""
    generic = {}
    detailed = {}
    for row in assertions:
        if row.get("conditions") or row["polarity"] != "neutral" or row["modality"] != "factual":
            continue
        if not METHOD_VERB.fullmatch(row["predicate"]["source_verb"]):
            continue
        method = METHOD_OBJECT.fullmatch(row["object"]["text"])
        if method:
            subject = re.sub(r"(?<= precursor) particles$", "", row["subject"]["text"], flags=re.I)
            key = (row["provenance"]["source_id"], subject, method["method"].casefold())
            (detailed if method["detail"] else generic).setdefault(key, []).append(row["id"])
    superseded = {aid for key in generic.keys() & detailed.keys() for aid in generic[key]}
    return [row for row in assertions if row["id"] not in superseded]
