"""用同一稿件和签名规则比较现有两份可编辑输出。"""
import argparse
import json
from pathlib import Path
import sys
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from manuscript import Manuscript
from preservation import edit_rate, violations
from reproduce import span_rows


def score(source, candidate, terms):
    started = perf_counter()
    rows = list(span_rows(Manuscript(candidate), "manuscript"))
    if len(rows) != len(source) or any(
            row["id"] != after["id"] for (_, row), (_, after) in zip(source, rows)):
        return {"status": "unaligned", "reason": "逐句结构不同，需人工对齐后再计数。"}
    diff = []
    for (_, before), (_, after) in zip(source, rows):
        original, revised = before["original"], after["original"]
        if original != revised:
            diff.append({"locator": before["id"], "edit_rate": edit_rate(original, revised),
                         "flags": violations(original, revised, terms)})
    return {"status": "aligned", "sentences": len(source), "changed_sentences": len(diff),
            "changed_rate": len(diff) / max(len(source), 1),
            "flagged_sentences": sum(bool(row["flags"]) for row in diff),
            "flag_count": sum(len(row["flags"]) for row in diff),
            "automated_review_seconds": round(perf_counter() - started, 6),
            "human_review_seconds": None, "diff": diff}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "baseline", "skill", "case"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    case = json.loads(args.case.read_text(encoding="utf-8-sig"))
    terms = case.get("protected_terms", [])
    source = list(span_rows(Manuscript(args.source), "manuscript"))
    print(json.dumps({"baseline": score(source, args.baseline, terms),
                      "skill": score(source, args.skill, terms)}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
