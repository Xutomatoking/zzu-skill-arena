#!/usr/bin/env python3
"""Independently re-slice all published evidence and verify claim links."""
import argparse
import hashlib
import sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from reproduce import case_file, inside, pages, read_json


def verify(input_path, result_path):
    root = case_file(input_path).parent.resolve()
    result = read_json(result_path)
    material = {}
    errors = []
    checked = []
    for src in result["sources"]:
        try:
            file = src["file"]
            if file not in material:
                path = inside(root, file)
                data = path.read_bytes()
                material[file] = (pages(path, data), hashlib.sha256(data).hexdigest())
            text_by_page, digest = material[file]
            original = text_by_page[src["page"]]
            start, end = src["start"], src["end"]
            if (not src["checked"] or digest != src["sha256"] or not 0 <= start < end <= len(original)
                    or original[start:end] != src["quote"]):
                raise ValueError("切片或材料指纹不符")
            checked.append(src)
        except (KeyError, OSError, TypeError, ValueError) as exc:
            errors.append(f"{src.get('file')} {src.get('locator')}: {exc}")
    bindings = result["claim_citations"]
    for claim in bindings:
        refs = list(dict.fromkeys(src["bibkey"] for src in claim["evidence"]))
        if not refs or refs != claim["bibkeys"] or any(src not in checked for src in claim["evidence"]):
            errors.append(f"{claim['claim_id']}: 论断引用与核验证据对不上")
    if result["status"] == "success" and not bindings:
        errors.append("success 缺少论断")
    if errors:
        raise ValueError("\n".join(errors))
    return len(checked), len(bindings)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    args = parser.parse_args()
    try:
        sources, claims = verify(args.input, args.result)
    except (KeyError, OSError, TypeError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    print(f"{sources} 个证据切片、{claims} 条论断通过核验")


if __name__ == "__main__":
    main()
