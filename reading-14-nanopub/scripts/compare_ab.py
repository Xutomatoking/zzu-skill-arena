"""Replay the sentence-level comparisons documented in docs/AB.md."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


SKILL = Path(__file__).resolve().parents[1]
EXAMPLES = SKILL / "examples"
SOURCE = ("P1", "P1P20")
RULES = [
    r"We found high (correlations between) (.+?) and (.+)",
    r"Likewise, (.+?) was (moderately correlated with) (.+)",
    r"(\S+) was (not correlated with) (.+)",
]
# Reviewed against the source sentences and each extracted subject–object pair.
CLAIM_COUNTS = {"B1": 2, "B2": 3, "B3": 1, **dict.fromkeys((f"A{i}" for i in range(7, 13)), 1)}
EXPANDED_RULE = re.compile(
    r"(.+?) (is strongly governed by|dissolves in|was introduced as|was synthesized via|"
    r"was subsequently converted to|crystallizes in|shows|were performed|are|predicts) (.+)\."
)


def load(name):
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def covered(paragraph, source, paragraph_id, start, end, quote):
    text = paragraph["text"]
    return (
        (source, paragraph_id) == (paragraph["source_id"], paragraph["paragraph_id"])
        and isinstance(start, int) and isinstance(end, int)
        and 0 <= start < end <= len(text)
        and text[start:end] == quote
    )


def metrics(rows):
    return {"total": len(rows), "single_claim": sum(row["single_claim"] for row in rows),
            "provenance_covered": sum(row["provenance"] for row in rows),
            "human_repairs": None, "rows": rows}


def compare():
    paragraph = next(row for row in load("assertions-source-paragraphs.json")
                     if (row["source_id"], row["paragraph_id"]) == SOURCE)
    text = paragraph["text"]
    scope_end = text.index(" However,")
    sentences = list(re.finditer(r"\S.*?(?:\.(?=\s|$))", text[:scope_end]))
    if len(sentences) != len(RULES):
        raise ValueError("Expected three source sentences in the fixed A/B scope")

    baseline = []
    for number, (sentence, rule) in enumerate(zip(sentences, RULES), 1):
        match = re.fullmatch(rule, sentence.group())
        if match is None:
            raise ValueError(f"Sentence {number} did not match the rule")
        parts = match.groups()
        subject, predicate, obj = (parts[1], parts[0], parts[2]) if number == 1 else parts
        start, end = sentence.span()
        aid = f"B{number}"
        baseline.append({
            "id": aid, "triple": [subject, predicate, obj],
            "single_claim": CLAIM_COUNTS[aid] == 1,
            "provenance": covered(paragraph, *SOURCE, start, end, sentence.group()),
            "locator": {"source_id": SOURCE[0], "paragraph_id": SOURCE[1],
                        "char_start": start, "char_end": end, "quote": sentence.group()},
        })

    full = []
    for assertion in load("assertions-samples.json")["assertions"]:
        evidence = assertion["evidence"]
        source = assertion["provenance"]["source_id"]
        pid, start, end = (evidence[key] for key in ("paragraph_id", "char_start", "char_end"))
        if (source, pid) != SOURCE or end > scope_end:
            continue
        aid = assertion["id"]
        full.append({"id": aid, "single_claim": CLAIM_COUNTS[aid] == 1,
                     "provenance": covered(paragraph, source, pid, start, end, evidence["quote"])})
    if {row["id"] for row in baseline + full} != CLAIM_COUNTS.keys():
        raise ValueError("A/B rows differ from the reviewed sample")

    return {"baseline": metrics(baseline), "full": metrics(full)}


def run_pipeline(input_dir, stage, output):
    run = subprocess.run(
        [sys.executable, "-B", str(SKILL / "src" / "reproduce.py"),
         "--input", str(input_dir), "--work", str(stage), "--out", str(output)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env={**os.environ, "PYTHONIOENCODING": "utf-8"},
    )
    if run.returncode:
        raise RuntimeError(f"Pipeline failed for {input_dir}:\n{run.stdout}{run.stderr}")


def compare_case(input_dir, groups, run_dir):
    if not input_dir.is_dir():
        raise ValueError(f"Input directory does not exist: {input_dir}")
    stage, output = run_dir / "stage", run_dir / "output"
    run_pipeline(input_dir, stage, output)
    paragraphs = {
        (row["source_id"], row["paragraph_id"]): row
        for row in json.loads((stage / "paragraphs.json").read_text(encoding="utf-8"))
    }
    baseline, candidates, review = [], [], {}
    for group in groups:
        group_id = group["id"]
        source, pid = group["source_id"], group["paragraph_id"]
        paragraph = paragraphs[source, pid]
        sentence = group["sentence"]
        if paragraph["text"].count(sentence) != 1:
            raise ValueError(f"{group_id}: expected one exact sentence in {pid}")
        start = paragraph["text"].index(sentence)
        end = start + len(sentence)
        match = EXPANDED_RULE.fullmatch(sentence)
        if not match or match[2] != group["baseline_predicate"]:
            raise ValueError(f"{group_id}: baseline output differs from the review")
        baseline.append({
            "id": group_id, "group": group_id, "triple": list(match.groups()),
            "single_claim": group["baseline_claim_count"] == 1,
            "provenance": covered(paragraph, source, pid, start, end, sentence),
            "locator": {"source_id": source, "paragraph_id": pid,
                        "char_start": start, "char_end": end, "quote": sentence},
        })

        for draft in group["full"]:
            assertion_id = f"A{len(candidates) + 1}"
            anchor = draft.get("anchor", sentence)
            if sentence.count(anchor) != 1 or draft["source_verb"] not in anchor:
                raise ValueError(f"{group_id}: invalid anchor or source verb for {assertion_id}")
            anchor_start = start + sentence.index(anchor)
            candidate = {
                "id": assertion_id,
                "subject": {"text": draft["subject"]},
                "predicate": {"id": "local:relates_to", "label": "relates to",
                              "vocabulary": "local", "unmapped": True,
                              "source_verb": draft["source_verb"]},
                "object": {"text": draft["object"]},
                "status": "asserted",
                "confidence_basis": "所选句子直接陈述该关系。",
                "evidence": {"paragraph_id": pid, "anchor": anchor, "quote_start": anchor_start,
                             "quote_end": anchor_start + len(anchor)},
                "provenance": {"source_id": source},
            }
            candidate.update({key: draft[key] for key in ("measurement", "conditions", "modality", "polarity")
                              if key in draft})
            candidates.append(candidate)
            review[assertion_id] = (group_id, paragraph, start, end, draft["claim_count"])

    (stage / "assertions_raw.json").write_text(
        json.dumps({"assertions": candidates}, ensure_ascii=False), encoding="utf-8"
    )
    run_pipeline(input_dir, stage, output)
    assertions = json.loads((output / "result.json").read_text(encoding="utf-8"))["claims"]
    if len(assertions) != len(review) or {row["id"] for row in assertions} != review.keys():
        raise ValueError(f"Exported claims differ from the reviewed sample: {input_dir}")
    full = []
    for row in assertions:
        aid = row["id"]
        group_id, paragraph, sentence_start, sentence_end, claim_count = review[aid]
        evidence = row["evidence"]
        start, end = evidence["char_start"], evidence["char_end"]
        provenance = covered(paragraph, row["provenance"]["source_id"], evidence["paragraph_id"],
                             start, end, evidence["quote"])
        full.append({
            "id": f"{group_id}:{aid}", "group": group_id, "single_claim": claim_count == 1,
            "provenance": provenance and sentence_start <= start < end <= sentence_end,
            "triple": [row["subject"]["text"], row["predicate"]["source_verb"], row["object"]["text"]],
            "locator": {"source_id": row["provenance"]["source_id"],
                        "paragraph_id": evidence["paragraph_id"],
                        "char_start": start, "char_end": end, "quote": evidence["quote"]},
        })
    return baseline, full


def compare_expanded(first_input, ruby_input):
    cases = load("ab-expanded.json")
    baseline, full = [], []
    with tempfile.TemporaryDirectory(prefix="nanopub-ab-") as temp:
        for case, path in (("first", first_input), ("ruby", ruby_input)):
            case_baseline, case_full = compare_case(path, cases[case], Path(temp) / case)
            baseline.extend(case_baseline)
            full.extend(case_full)
    return {"groups": len(baseline), "baseline": metrics(baseline), "full": metrics(full)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ruby-input", type=Path, help="Run expanded comparison with this third-case fixture")
    parser.add_argument("--first-input", type=Path, default=SKILL.parent / "work" / "benchmark" / "input")
    args = parser.parse_args()
    result = compare_expanded(args.first_input, args.ruby_input) if args.ruby_input else compare()
    print(json.dumps(result, ensure_ascii=False, indent=2))
