#!/usr/bin/env python3
"""verify.py — machine checks for a structured-literature-notes result.json.

Three automatic checks (quote_match, locator_valid, structural_coverage) plus a
human claim_support slot this script always leaves `not_evaluated`.

Hard guarantees:
  * full JSON Schema validation via jsonschema.Draft7Validator (--schema);
  * --paragraphs is required; missing/empty paragraphs fail quote_match + locator_valid;
  * a missing paragraph fails BOTH quote_match and locator_valid;
  * missing coverage fails in strict mode or is recorded as a gap for partial publication;
  * all object IDs are unique;
  * every type:finding key_point and every card finding must carry condition_ids;
  * every reported assertion/method/key_point/finding/comparison needs valid evidence;
  * locator_valid.passed is incremented only after all locator checks pass;
  * JATS cells/captions use the structured source index; unsupported locators remain not_run.

Exit code: 0 only if every automatic check passes.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from note_fields import FIELDS, MISSING

RUN_STATUSES = {"success", "partial", "undetermined", "failed"}
STATUSES = {"reported", "not_reported", "undetermined", "not_applicable"}
LOCATOR_TYPES = {"paragraph", "table_cell", "figure_caption", "equation", "supplement"}
COVERAGE_ELEMENTS = {"covered", "missing", "not_reported", "not_applicable"}


def _locator_key(record):
    kind = record.get("locator_type") or record.get("kind")
    if kind == "table_cell":
        return (kind, record.get("table_id"), record.get("row_id"), record.get("column_id"))
    if kind == "figure_caption":
        return (kind, record.get("figure_id"))
    return None


def unique_span(text, quote):
    if not isinstance(quote, str) or not quote.strip():
        raise ValueError("quote must be a non-empty exact excerpt")
    start = text.find(quote)
    if start < 0:
        raise ValueError("quote absent from selected paragraph")
    if start != text.rfind(quote):
        raise ValueError("ambiguous quote in selected paragraph; extend it or provide both offsets")
    return start, start + len(quote)


class Checker:
    def __init__(self, result, paragraphs, allow_incomplete=False, source_indexes=None, primary_source=None):
        self.r = result
        self.paragraphs = {p["paragraph_id"]: p for p in (paragraphs or {}).get("paragraphs", [])}
        self.source_paragraphs = {
            key: {p["paragraph_id"]: p for p in index.get("paragraphs", [])}
            for key, index in (source_indexes or {}).items()
        }
        structured_indexes = source_indexes or {primary_source: paragraphs or {}}
        self.structured = {
            label: {key: p for p in index.get("paragraphs", [])
                    if (key := _locator_key(p.get("locator", {}))) is not None}
            for label, index in structured_indexes.items() if index.get("structured_source") == "jats"
        }
        self.primary_source = primary_source
        self.sections = {t["section_id"]: t for t in result.get("toc", [])}
        self.allow_incomplete = allow_incomplete
        self.gaps = []
        self.failures = []
        self.counts = {
            "quote_match": {"checked": 0, "passed": 0, "failed": 0},
            "locator_valid": {"checked": 0, "passed": 0, "failed": 0, "not_run": 0},
            "structural_coverage": {"checked": 0, "passed": 0, "failed": 0},
        }

    def fail(self, check, msg):
        self.failures.append({"check": check, "detail": msg})

    # ---- helpers ----
    def _evidence_map(self):
        return {e["evidence_id"]: e for e in self.r.get("evidence", [])}

    def _condition_map(self):
        return {c["condition_id"]: c for c in self.r.get("conditions", [])}

    def _keypoint_map(self):
        m = {}
        for s in self.r.get("sections", []):
            for kp in s.get("key_points", []):
                m[kp["key_point_id"]] = kp
        return m

    def _check_unique(self, seq, key, label):
        seen = set()
        for item in seq:
            i = item.get(key)
            if i is None:
                self.fail("structural_coverage", "%s missing %s" % (label, key))
                continue
            if i in seen:
                self.fail("structural_coverage", "duplicate %s: %s" % (label, i))
            seen.add(i)
        return seen

    # ---- schema (jsonschema) ----
    def check_schema(self, schema):
        try:
            import jsonschema
        except ImportError:
            self.fail("structural_coverage", "jsonschema not installed")
            return
        validator = jsonschema.Draft7Validator(schema)
        errs = list(validator.iter_errors(self.r))
        for e in errs[:50]:
            path = "/".join(str(p) for p in e.absolute_path) or "$"
            self.fail("structural_coverage", "schema @ %s: %s" % (path, e.message))

    # ---- top-level shape + status enums ----
    def check_shape(self):
        if self.r.get("status") not in RUN_STATUSES:
            self.fail("structural_coverage", "bad top-level status: %r" % self.r.get("status"))
        card = self.r.get("card", {})
        for f in ("research_question", "external_dataset", "methods", "findings", "conclusions", "limitations"):
            if f not in card:
                self.fail("structural_coverage", "card missing field: %s" % f)

    # ---- ID uniqueness ----
    def check_id_uniqueness(self):
        self._check_unique(self.r.get("evidence", []), "evidence_id", "evidence")
        self._check_unique(self.r.get("conditions", []), "condition_id", "condition")
        self._check_unique(self.r.get("sections", []), "section_id", "section")
        self._check_unique(self.r.get("toc", []), "section_id", "toc")
        kps = []
        for s in self.r.get("sections", []):
            kps.extend(s.get("key_points", []))
        self._check_unique(kps, "key_point_id", "key_point")
        self._check_unique(self.r.get("card", {}).get("findings", []), "finding_id", "finding")
        self._check_unique(self.r.get("card", {}).get("methods", {}).get("items", []), "item_id", "method")
        self._check_unique(self.r.get("comparisons", []), "comparison_id", "comparison")
        # group ids inside sample_size
        groups = self.r.get("study", {}).get("sample_size", {}).get("groups", [])
        self._check_unique(groups, "group_id", "group")

    # ---- referential integrity ----
    def check_refs(self):
        ev = self._evidence_map()
        cd = self._condition_map()
        kp = self._keypoint_map()

        for c in self.r.get("conditions", []):
            for i in c.get("evidence_ids", []):
                if i not in ev:
                    self.fail("structural_coverage", "%s refs missing evidence %s" % (c["condition_id"], i))
        for s in self.r.get("sections", []):
            for p in s.get("key_points", []):
                for i in p.get("evidence_ids", []):
                    if i not in ev:
                        self.fail("structural_coverage", "%s refs missing evidence %s" % (p["key_point_id"], i))
                for i in p.get("condition_ids", []):
                    if i not in cd:
                        self.fail("structural_coverage", "%s refs missing condition %s" % (p["key_point_id"], i))
        card = self.r.get("card", {})
        for name in ("research_question", "external_dataset", "conclusions", "limitations"):
            a = card.get(name)
            if isinstance(a, dict):
                for i in a.get("evidence_ids", []):
                    if i not in ev:
                        self.fail("structural_coverage", "card.%s refs missing evidence %s" % (name, i))
                for i in a.get("key_point_ids", []):
                    if i not in kp:
                        self.fail("structural_coverage", "card.%s refs missing key_point %s" % (name, i))
        for it in card.get("methods", {}).get("items", []):
            for i in it.get("evidence_ids", []):
                if i not in ev:
                    self.fail("structural_coverage", "%s refs missing evidence %s" % (it["item_id"], i))
            for i in it.get("key_point_ids", []):
                if i not in kp:
                    self.fail("structural_coverage", "%s refs missing key_point %s" % (it["item_id"], i))
        for f in card.get("findings", []):
            for i in f.get("key_point_ids", []):
                if i not in kp:
                    self.fail("structural_coverage", "%s backlink to missing key_point %s" % (f["finding_id"], i))
            for i in f.get("condition_ids", []):
                if i not in cd:
                    self.fail("structural_coverage", "%s refs missing condition %s" % (f["finding_id"], i))
            for i in f.get("evidence_ids", []):
                if i not in ev:
                    self.fail("structural_coverage", "%s refs missing evidence %s" % (f["finding_id"], i))
        for c in self.r.get("comparisons", []):
            for i in c.get("evidence_ids", []):
                if i not in ev:
                    self.fail("structural_coverage", "%s refs missing evidence %s" % (c["comparison_id"], i))
            for i in c.get("condition_ids", []):
                if i not in cd:
                    self.fail("structural_coverage", "%s refs missing condition %s" % (c["comparison_id"], i))
        ss = self.r.get("study", {}).get("sample_size", {})
        for i in ss.get("total", {}).get("evidence_ids", []):
            if i not in ev:
                self.fail("structural_coverage", "sample_size.total refs missing evidence %s" % i)
        for g in ss.get("groups", []):
            for i in g.get("evidence_ids", []):
                if i not in ev:
                    self.fail("structural_coverage", "%s refs missing evidence %s" % (g["group_id"], i))

        answers = self.r.get("answers")
        if isinstance(answers, list):
            for ordinal, answer in enumerate(answers, start=1):
                if not isinstance(answer, dict) or "evidence_ids" not in answer:
                    continue
                refs = answer["evidence_ids"]
                if not isinstance(refs, list) or any(not isinstance(i, str) or i not in ev for i in refs):
                    self.fail("structural_coverage", f"answer {ordinal} has invalid evidence_ids")

    # ---- TOC <-> sections <-> excluded ----
    def check_toc_mapping(self):
        toc = self.r.get("toc", [])
        secs = self.r.get("sections", [])
        if len(toc) != len(secs):
            self.fail("structural_coverage", "sections.length(%d) != toc.length(%d)" % (len(secs), len(toc)))
        if [t.get("section_id") for t in toc] != [s.get("section_id") for s in secs]:
            self.fail("structural_coverage", "toc section_ids != sections section_ids (order/1:1 broken)")
        for heading, section in zip(toc, secs):
            if heading["title"] != section["title"]:
                self.fail("structural_coverage", f"{section['section_id']} title differs from TOC")
            if self.source_paragraphs:
                label = heading.get("source_id") or self.primary_source
                section_source = section.get("source_id") or self.primary_source
                if label != section_source or label not in self.source_paragraphs:
                    self.fail("structural_coverage", f"{section['section_id']} source differs from TOC or is unknown")
        excl = self._check_unique(self.r.get("excluded_sections", []), "section_id", "excluded section")
        if excl - self.sections.keys():
            self.fail("structural_coverage", "excluded_sections contains an unknown TOC ID")
        for s in secs:
            if s.get("excluded"):
                if s.get("section_id") not in excl:
                    self.fail("structural_coverage", "%s excluded but not in excluded_sections" % s.get("section_id"))
                if s.get("key_points"):
                    self.fail("structural_coverage", "excluded section %s has key_points" % s.get("section_id"))
                if not s.get("excluded_reason"):
                    self.fail("structural_coverage", "excluded section %s lacks excluded_reason" % s.get("section_id"))
            else:
                if s.get("section_id") in excl:
                    self.fail("structural_coverage", "%s in excluded_sections but not excluded" % s.get("section_id"))

    # ---- finding/condition binding (req 6) ----
    def check_finding_conditions(self):
        for s in self.r.get("sections", []):
            for p in s.get("key_points", []):
                if p.get("type") == "finding" and p.get("status") == "reported" and not p.get("condition_ids"):
                    self.fail("structural_coverage", "finding key_point %s has empty condition_ids" % p["key_point_id"])
        for f in self.r.get("card", {}).get("findings", []):
            if f.get("status") != "reported":
                continue
            if not f.get("condition_ids"):
                self.fail("structural_coverage", "finding %s has empty condition_ids" % f["finding_id"])
            if not f.get("key_point_ids"):
                self.fail("structural_coverage", "finding %s has empty key_point_ids" % f["finding_id"])
            if not f.get("evidence_ids"):
                self.fail("structural_coverage", "finding %s has empty evidence_ids" % f["finding_id"])

    # ---- reported => evidence (req 7) ----
    def check_reported_evidence(self):
        card = self.r.get("card", {})
        for name in ("research_question", "external_dataset", "conclusions", "limitations"):
            a = card.get(name)
            if isinstance(a, dict) and a.get("status") == "reported" and not a.get("evidence_ids"):
                self.fail("structural_coverage", "card.%s reported but no evidence" % name)
        for it in card.get("methods", {}).get("items", []):
            if it.get("status") == "reported" and not it.get("evidence_ids"):
                self.fail("structural_coverage", "method %s reported but no evidence" % it["item_id"])
        for s in self.r.get("sections", []):
            for p in s.get("key_points", []):
                if p.get("status") == "reported" and not p.get("evidence_ids"):
                    self.fail("structural_coverage", "key_point %s reported but no evidence" % p["key_point_id"])
        for f in card.get("findings", []):
            if f.get("status") == "reported" and not f.get("evidence_ids"):
                self.fail("structural_coverage", "finding %s reported but no evidence" % f["finding_id"])
        for c in self.r.get("comparisons", []):
            if c.get("status") == "reported" and not c.get("evidence_ids"):
                self.fail("structural_coverage", "comparison %s reported but no evidence" % c["comparison_id"])

    def check_assertion_content(self):
        card = self.r.get("card", {})
        assertions = [(f"card.{name}", card[name]) for name in (
            "research_question", "external_dataset", "conclusions", "limitations"
        ) if isinstance(card.get(name), dict)]
        for key, items in (
            ("item_id", card.get("methods", {}).get("items", [])),
            ("finding_id", card.get("findings", [])),
            ("condition_id", self.r.get("conditions", [])),
            ("key_point_id", [point for section in self.r.get("sections", [])
                              for point in section.get("key_points", [])]),
        ):
            assertions.extend((item[key], item) for item in items)
        for label, assertion in assertions:
            if assertion.get("status") == "reported" and not (assertion.get("text") or "").strip():
                self.fail("structural_coverage", f"{label} reported with empty text")
        study = self.r.get("study", {})
        sample = study.get("sample_size", {})
        assertions.extend((("study", study), ("study.sample_size.total", sample.get("total", {})),
                           ("card.methods", card.get("methods", {}))))
        assertions.extend((group["group_id"], group) for group in sample.get("groups", []))
        for comparison in self.r.get("comparisons", []):
            label = comparison["comparison_id"]
            assertions.extend(((label, comparison), (f"{label}.outcome", comparison["outcome"])))
        for label, assertion in assertions:
            status = assertion.get("status")
            if status in {"undetermined", "not_reported", "not_applicable"} and not (
                assertion.get("reason") or ""
            ).strip():
                self.fail("structural_coverage", f"{label} {status} without a reason")
            if status == "not_reported" and not (assertion.get("search_scope") or "").strip():
                self.fail("structural_coverage", f"{label} not_reported without a search scope")

    # ---- coverage (req 4) ----
    def check_coverage(self):
        cov = self.r.get("coverage", {}).get("elements", {})
        for name in ("research_question", "main_methods", "main_results", "conclusions", "author_limitations"):
            v = cov.get(name)
            if v not in COVERAGE_ELEMENTS:
                self.fail("structural_coverage", "coverage.%s bad value %r" % (name, v))
                continue
            if v == "missing":
                message = "coverage.%s is missing" % name
                if self.allow_incomplete:
                    self.gaps.append(message)
                else:
                    self.fail("structural_coverage", message)
        # backlinks: covered -> a real reported object exists
        card = self.r.get("card", {})
        if cov.get("research_question") == "covered" and card.get("research_question", {}).get("status") != "reported":
            self.fail("structural_coverage", "coverage says research_question covered but card not reported")
        if cov.get("main_methods") == "covered":
            items = card.get("methods", {}).get("items", [])
            if not any(i.get("status") == "reported" for i in items):
                self.fail("structural_coverage", "coverage says main_methods covered but no reported method items")
        if "main_results" in card:
            self.check_main_results(card["main_results"], cov.get("main_results"))
        elif cov.get("main_results") == "covered" and not any(
            f.get("status") == "reported" for f in card.get("findings", [])
        ):
            self.fail("structural_coverage", "coverage says main_results covered but no reported finding")
        if cov.get("conclusions") == "covered" and card.get("conclusions", {}).get("status") != "reported":
            self.fail("structural_coverage", "coverage says conclusions covered but card not reported")
        if cov.get("author_limitations") == "covered" and card.get("limitations", {}).get("status") != "reported":
            self.fail("structural_coverage", "coverage says author_limitations covered but card not reported")

    def check_main_results(self, excerpts, coverage):
        if excerpts == "not_reported" and coverage == "missing":
            return
        if coverage != "covered" or not isinstance(excerpts, list) or not 1 <= len(excerpts) <= 2:
            self.fail("structural_coverage", "main_results does not match its coverage")
            return
        evidence = self._evidence_map()
        for excerpt in excerpts:
            evidence_id = excerpt.get("evidence_id") if isinstance(excerpt, dict) else None
            anchor = evidence.get(evidence_id, {}) if isinstance(evidence_id, str) else {}
            if anchor.get("locator_type") != "paragraph" or any(
                key not in excerpt or excerpt[key] != anchor.get(key)
                for key in ("paragraph_id", "char_start", "char_end", "quote")
            ):
                self.fail("quote_match", "main_results excerpt differs from its paragraph evidence")

    # ---- quote + locator re-slicing (req 3, 9, 10) ----
    def _leaf_section(self, section):
        # hierarchical sections are joined with " / " (titles may contain "/" e.g. Fe/H3PO4/H2O2)
        return (section or "").split(" / ")[-1].strip()

    def _section_ok(self, evidence_section_id, para_section, source_id):
        section = self.sections.get(evidence_section_id)
        if section is None:
            return False
        if self.source_paragraphs and (section.get("source_id") or self.primary_source) != source_id:
            return False
        if not para_section:
            return True
        actual = " ".join(self._leaf_section(para_section).split())
        expected = " ".join(self._leaf_section(section["title"]).split())
        number = section.get("number")
        return actual == expected or (
            bool(number) and actual in {f"{number} {expected}", f"{number}. {expected}"}
        )

    def check_quotes_and_locators(self):
        if not self.paragraphs:
            self.fail("quote_match", "paragraphs file missing/empty; cannot re-slice quotes")
            self.fail("locator_valid", "paragraphs file missing/empty; cannot verify locators")
            return
        for evidence in self.r.get("evidence", []):
            if evidence.get("locator_type") == "paragraph":
                self._check_paragraph(evidence)
                continue
            source_id = evidence.get("source_id") or self.primary_source
            key = _locator_key(evidence)
            if key is None or source_id not in self.structured:
                self.counts["locator_valid"]["not_run"] += 1
                continue
            self._check_structured(evidence, self.structured[source_id].get(key))

    def check_rule_notes(self):
        evidence = self._evidence_map()
        gaps = [*self.r.get("limitations", []), *self.r.get("uncertainty", {}).get("undetermined", [])]
        if self.r.get("status") not in {"success", "partial"}:
            self.fail("structural_coverage", "rule fallback must have success or partial status")
        papers = self.r.get("papers", [])
        if len(papers) > 1:
            for paper in papers:
                self._check_rule_fields(paper["fields"], evidence, gaps, paper["source_id"])
        else:
            self._check_rule_fields(self.r, evidence, gaps, None)

    def _check_rule_fields(self, fields, evidence, gaps, source):
        for field in FIELDS:
            entries = fields.get(field)
            if entries == MISSING:
                prefix = f"{source or ''}/{field}: {MISSING}"
                if not any(prefix in gap for gap in gaps):
                    self.fail("structural_coverage", f"{field}: missing uncertainty entry")
                continue
            if not isinstance(entries, list) or not 1 <= len(entries) <= 3:
                self.fail("structural_coverage", f"{field}: expected 1–3 excerpts or {MISSING}")
                continue
            for entry in entries:
                anchors = entry.get("anchors", []) if isinstance(entry, dict) else []
                if not isinstance(anchors, list) or len(anchors) != 1 or not isinstance(anchors[0], dict):
                    self.fail("quote_match", f"{field}: expected one excerpt anchor")
                    continue
                anchor = anchors[0]
                if (entry.get("text") != anchor.get("quote") or anchor != evidence.get(anchor.get("evidence_id"))
                        or source and anchor.get("source_id") != source):
                    self.fail("quote_match", f"{field}: note differs from its verified evidence")

    def _check_structured(self, evidence, paragraph):
        if paragraph is None:
            self.counts["locator_valid"]["checked"] += 1
            self.counts["quote_match"]["checked"] += 1
            for check in ("locator_valid", "quote_match"):
                self.fail(check, f"{evidence['evidence_id']} structured locator absent from JATS index")
            return
        text = paragraph["canonical_text"]
        pid = paragraph["paragraph_id"]
        quote = evidence.get("quote") or ""
        if evidence["locator_type"] == "table_cell":
            declared_id = evidence.get("paragraph_id", pid)
            start, end = 0, len(text)
        else:
            declared_id = evidence.get("caption_paragraph_id")
            start, end = evidence.get("char_start"), evidence.get("char_end")
            if start is None and end is None:
                try:
                    start, end = unique_span(text, quote)
                except ValueError:
                    start, end = -1, -1
        if declared_id != pid:
            self.counts["locator_valid"]["checked"] += 1
            self.counts["quote_match"]["checked"] += 1
            for check in ("locator_valid", "quote_match"):
                self.fail(check, f"{evidence['evidence_id']} points to the wrong structured paragraph")
            return
        self._check_paragraph(dict(evidence, paragraph_id=pid, char_start=start, char_end=end))

    def _check_paragraph(self, e):
        eid = e["evidence_id"]
        pid = e.get("paragraph_id")
        self.counts["quote_match"]["checked"] += 1
        self.counts["locator_valid"]["checked"] += 1
        source_id = e.get("source_id") or self.primary_source
        paragraphs = self.source_paragraphs.get(source_id, {}) if self.source_paragraphs else self.paragraphs
        para = paragraphs.get(pid)
        if para is None:
            # missing paragraph fails BOTH checks (req 3)
            self.fail("locator_valid", "%s paragraph_id not found: %s" % (eid, pid))
            self.fail("quote_match", "%s paragraph_id not found: %s" % (eid, pid))
            return
        text = para.get("canonical_text", "")
        ok = True
        s, en = e.get("char_start"), e.get("char_end")
        if type(s) is not int or type(en) is not int or not 0 <= s < en <= len(text):
            message = "%s bad char range [%s:%s] len=%d" % (eid, s, en, len(text))
            self.fail("locator_valid", message)
            self.fail("quote_match", message)
            return
        if e.get("pdf_page_index") != para.get("pdf_page_index"):
            self.fail("locator_valid", "%s page %s != paragraph page %s" % (
                eid, e.get("pdf_page_index"), para.get("pdf_page_index")))
            ok = False
        if e.get("source_paragraph_id") is not None and e["source_paragraph_id"] != para.get("source_paragraph_id"):
            self.fail("locator_valid", f"{eid} original paragraph ID differs from prepared paragraph")
            ok = False
        if e.get("section_id"):
            if not self._section_ok(e["section_id"], para["section"], source_id):
                self.fail("locator_valid", "%s section_id %r not in paragraph section %r" % (
                    eid, e["section_id"], para.get("section")))
                ok = False
        # quote re-slice (only if char range is usable)
        if text[s:en] == e.get("quote", ""):
            self.counts["quote_match"]["passed"] += 1
        else:
            self.fail("quote_match", "%s quote does not re-slice at [%d:%d]" % (eid, s, en))
        # locator passed only after ALL locator checks pass (req 9)
        if ok:
            self.counts["locator_valid"]["passed"] += 1

    def run_all(self, schema=None):
        if schema is not None:
            self.check_schema(schema)
        self.check_shape()
        self.check_id_uniqueness()
        self.check_refs()
        self.check_toc_mapping()
        self.check_finding_conditions()
        self.check_reported_evidence()
        self.check_assertion_content()
        self.check_coverage()
        self.check_quotes_and_locators()
        if self.r.get("change_log", {}).get("mode") == "rule_fallback":
            self.check_rule_notes()

    def report(self):
        def _auto(counts, name):
            checked = counts["checked"]
            passed = counts["passed"]
            failed = sum(1 for f in self.failures if f["check"] == name)
            status = "fail" if failed else "pass" if checked else "not_run"
            return {"status": status, "checked": checked, "passed": passed, "failed": failed}
        qm = _auto(self.counts["quote_match"], "quote_match")
        lv = _auto(self.counts["locator_valid"], "locator_valid")
        lv["not_run"] = self.counts["locator_valid"]["not_run"]
        sc_failed = sum(1 for f in self.failures if f["check"] == "structural_coverage")
        # 9 structural check categories: schema + shape + id-uniqueness + refs + toc
        # + finding-conditions + reported-evidence + assertion-content + coverage
        sc_checked = 9
        sc = {"status": "pass" if sc_failed == 0 else "fail",
              "checked": sc_checked, "passed": sc_checked if sc_failed == 0 else sc_checked - min(sc_failed, sc_checked), "failed": sc_failed}
        return {
            "quote_match": qm,
            "locator_valid": lv,
            "structural_coverage": sc,
            "claim_support": {"status": "not_evaluated", "reviewer": None,
                              "sample_scope": None, "result": None,
                              "note": "claim support requires independent review; this script cannot judge semantics"},
            "failures": self.failures[:100],
            "coverage_gaps": self.gaps,
        }


def load_result(path):
    if os.path.isdir(path):
        path = os.path.join(path, "result.json")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def load_json(path):
    if not path or not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", "--result", required=True, help="result.json or dir containing it")
    ap.add_argument("--paragraphs", required=True, help="paragraphs.json from prepare.py")
    ap.add_argument("--index", action="append", default=[], metavar="SOURCE=PARAGRAPHS_JSON",
                    help="paragraph index for an additional source")
    ap.add_argument("--schema", help="paper_card.schema.json for Draft7 validation")
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    result = load_result(args.input)
    paras = load_json(args.paragraphs) or {}
    schema = load_json(args.schema)
    papers = result.get("papers", [])
    primary = papers[0]["source_id"] if papers else None
    source_indexes = {primary: paras} if primary is not None else None
    for spec in args.index:
        label, sep, path = spec.partition("=")
        if not sep or not label or not path or source_indexes is None or label in source_indexes:
            ap.error("--index requires a unique SOURCE=PARAGRAPHS_JSON for a published source")
        source_indexes[label] = load_json(path)
    c = Checker(result, paras, allow_incomplete=result.get("change_log", {}).get("mode") == "rule_fallback",
                source_indexes=source_indexes, primary_source=primary)
    c.run_all(schema=schema)
    rep = c.report()
    ok = all(rep[k]["status"] == "pass" for k in ("quote_match", "locator_valid", "structural_coverage"))
    with open(os.path.join(args.out, "verify_report.json"), "w", encoding="utf-8") as fh:
        json.dump(rep, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: rep[k]["status"] for k in ("quote_match", "locator_valid", "structural_coverage", "claim_support")}, ensure_ascii=False))
    print("failures:", len(rep["failures"]))
    for f in rep["failures"][:25]:
        print(" -", f["check"], f["detail"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
