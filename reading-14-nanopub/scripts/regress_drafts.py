#!/usr/bin/env python3
"""Replay the two historical drafts against their original fixtures."""
import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


SKILL = Path(__file__).resolve().parents[1]
WORKSPACE = SKILL.parent
FIXTURES = WORKSPACE.parent / "_作战" / "fixtures"
DRAFTS = WORKSPACE / "work" / "review"
CASES = (("r14b", "case_jats14", 20), ("r14c", "case_ruby14", 15))


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def run(script, *args):
    return subprocess.run([sys.executable, "-B", str(script), *map(str, args)], check=True)


def replay(name, fixture, minimum_claims, stage):
    stage.mkdir()
    draft = stage / "assertions_raw.json"
    shutil.copyfile(DRAFTS / f"{name}-assertions_raw.json", draft)
    expected_quotes = sum(
        row["status"] in ("asserted", "conflict")
        for row in load_json(draft)["assertions"]
    )

    output = stage / "output"
    run(SKILL / "src" / "reproduce.py",
        "--input", FIXTURES / fixture, "--work", stage, "--out", output)
    result_path = output / "result.json"
    paragraphs = stage / "paragraphs.json"
    validation = run(SKILL / "scripts" / "validate_nanopub.py",
                     "--result", result_path, "--paragraphs", paragraphs,
                     "--case-meta", stage / "case_meta.json")

    result = load_json(result_path)
    claims = len(result["claims"])
    provenance = result["provenance_report"]
    checked = provenance["quotes_checked"]
    verified = provenance["quotes_verified"]
    assert claims >= minimum_claims, f"{name}: claims={claims}, expected >= {minimum_claims}"
    assert expected_quotes > 0 and verified == checked == expected_quotes, (
        f"{name}: verified {verified}/{checked} quotes, expected all {expected_quotes} draft quotes"
    )
    for paragraph in load_json(paragraphs):
        source_id, paragraph_id = paragraph["source_id"], paragraph["paragraph_id"]
        assert paragraph_id.startswith(source_id), f"{name}: {paragraph_id} must start with {source_id}"
    print(f"{name}: claims={claims}, quotes={verified}/{checked} (100%), "
          f"validate_nanopub --result exit={validation.returncode}", flush=True)


def main():
    with TemporaryDirectory(prefix="nanopub-regress-") as directory:
        for name, fixture, minimum_claims in CASES:
            replay(name, fixture, minimum_claims, Path(directory) / name)


if __name__ == "__main__":
    main()
