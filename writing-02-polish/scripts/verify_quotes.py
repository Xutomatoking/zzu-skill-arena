"""从输入重切 result.json 中的引文与修改记录。"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from manuscript import Manuscript, manuscript_path
from preservation import violations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    args = parser.parse_args()
    result = json.loads(args.result.read_text(encoding="utf-8"))
    documents = {}
    problems = []
    quotes = result["sources"] + result["citation_evidence"]
    for row in quotes:
        name = row["file"]
        path = manuscript_path(args.input, name).resolve()
        if not path.is_relative_to(args.input.resolve()):
            problems.append(row["locator"])
            continue
        if name not in documents:
            documents[name] = Manuscript(path)
        block = documents[name].blocks[row["paragraph"] - 1]
        if row["quote"] != block.text[row["start"]:row["end"]] or not row["checked"]:
            problems.append(row["locator"])
    for row in result["changes"]:
        if violations(row["original"], row["revised"], result["glossary"],
                      mechanical=row.get("mechanical", False),
                      operations=row.get("mechanical_edits", ())):
            problems.append(row["id"])
    print(json.dumps({"checked": len(quotes), "problems": problems}, ensure_ascii=False))
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
