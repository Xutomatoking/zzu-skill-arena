#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check.py — 本项目的质量信号。一条命令，任一 SMOKE 断言失败即 exit 1。

    python -B work/check.py

两段，不许混为一谈：
  SMOKE   S1 基准跑通且字段齐 / S2 偏移对齐 / S3 两次一致 /
          S4 受控结果矩阵（加密·损坏·无文字层·混合页·缺依赖·超时注入·中文路径应成功·
          乱码仅检测器单测）/ S5 证据强制（5 个负样本必须被拒，1 个正样本必须通过）
  QUALITY Q1 阅读顺序（人工对照渲染页标注的约束）/ Q2 表格投影与续表 /
          Q3 确定性消融（ABLATION，非 Agent A/B）

QUALITY 里的 ABLATION 标识确定性消融。断言失败会返回非零退出码。
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path

from fetch_sample import SHA256
from fixtures import make_fixtures, write_pdf
import hashlib
import json
import os
import shutil
import subprocess
import sys
import traceback
import tempfile

SKILL = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = SKILL
REPRO = os.path.join(SKILL, "src", "reproduce.py")
VERIFY = os.path.join(SKILL, "scripts", "verify_quotes.py")
PY = sys.executable

CONTRACT = {
    "case_id": "identifier", "status": "success | partial | failed",
    "正文": "body text with page locations", "章节": "section tree",
    "证据": "page/block locators",
    "不确定项": "undetermined items",
}

# 真值：人工对照 pdftoppm 渲染页阅读后写下的顺序约束 (先, 后, 是否必须严格相邻块)
# strict=False 表示这两段在同一段落块内，同一 block 即算满足
ORDER_TRUTH = {
    2: [
        ("FIG. 2.", "these predictions has", True),
        ("these predictions has", "In a previous work", False),
        ("In a previous work", "In this Letter we report", False),
        ("Synthesis and crystal structure", "ples of CsBaTi", True),
        ("ples of CsBaTi", "Geometrically, the distortion", False),
    ],
    11: [
        ("Supplementary Table 2", "We extrapolate the fitted lattice", True),
        ("We extrapolate the fitted lattice", "(S4)", True),
        ("(S4)", "CLASSICAL MAGNETIC ORDER", True),
        ("CLASSICAL MAGNETIC ORDER", "Ordering vector and spin structure", True),
    ],
    3: [
        ("TABLE I. Nearest-neighbour", "of the ruby lattice is weak", True),
        ("of the ruby lattice is weak", "Experimental characterization", False),
        ("Experimental characterization", "1.3 K a weak additional anomaly", True),
        ("1.3 K a weak additional anomaly", "H =", True),
    ],
}
SINGLE_COLUMN_TRUTH = {11}


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def run(argv, env=None, cwd=ROOT):
    return subprocess.run([PY, "-B"] + argv, cwd=cwd, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=1800, env=env)


def case_dir(tmp, name, pdf, case_id):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "case.json"), "w", encoding="utf-8") as fh:
        json.dump({"case_id": case_id, "output_contract": CONTRACT}, fh, ensure_ascii=False)
    shutil.copyfile(pdf, os.path.join(d, "paper.pdf"))
    return d


def load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------ SMOKE
def build_answers(idx, case_id):
    """用解析结果里逐字可切的块拼一份"完整答案"，只为验证 success 这条路能走通。
    不是案例答案、不是样例，不写进任何交付目录。"""
    blocks = [b for b in idx["blocks"] if len(b["text"]) >= 60][:3]
    paras = [{"page_index": b["page"], "block_id": f'{b["source"]}:{b["block_id"]}',
              "char_start": b["char_start"], "char_end": b["char_end"],
              "text": b["text"], "quote": b["text"]} for b in blocks]
    heading = paras[0]
    ev = [{k: v for k, v in heading.items() if k != "text"}]
    ev[0]["supports"] = "content.sections[0].heading"
    return {"case_id": case_id, "status": "success",
            "content": {"sections": [{"level": 1, "heading": heading["text"],
                                      "paragraphs": paras}]},
            "evidence": ev, "undetermined": []}


def s1(tmp, fx):
    out, work = os.path.join(tmp, "s1_out"), os.path.join(tmp, "s1_work")
    d = case_dir(tmp, "case_real", os.path.join(fx, "real_2col.pdf"), "check-real")
    questions = ["论文标题是什么？", "有多少位作者？", "How many equations are there?"]
    Path(d, "task.md").write_text(
        "# Questions\n\n" + "\n".join(f"{i}. {q}" for i, q in enumerate(questions, 1)), encoding="utf-8")
    if run([REPRO, "--input", d, "--out", out, "--work", work]).returncode != 0:
        return False, "reproduce 首次运行失败"
    prepared = load(os.path.join(out, "result.json"))
    metadata = prepared["content"]
    if (prepared["status"] != "success" or metadata["title"] != "Towards a quantum ruby lattice antiferromagnet"
            or len(metadata["authors"]) != 8 or metadata["authors"][0]["affiliation"] == "not_reported"
            or not metadata["abstract"].startswith("The ruby lattice,") or not isinstance(metadata["running_heads"], list)
            or [a["question"] for a in prepared.get("answers", [])] != questions):
        return False, "首页元数据或 task.md 问答兜底不符"
    if run([VERIFY, "--blocks", os.path.join(work, "blocks", "index.json"),
            "--result", os.path.join(out, "result.json")]).returncode != 0:
        return False, "首页元数据或兜底问答证据校验失败"
    idx = load(os.path.join(work, "blocks", "index.json"))
    if not idx["sources"]["P1"].get("geometry"):
        return False, "走降级路径（无几何），栏序不可用"
    ans = build_answers(idx, "check-real")
    json.dump(ans, open(os.path.join(work, "answers.json"), "w", encoding="utf-8"),
              ensure_ascii=False)
    code = run([REPRO, "--input", d, "--out", out, "--work", work]).returncode
    if code != 0:
        return False, "reproduce 合并 answers 失败"
    res = load(os.path.join(out, "result.json"))
    missing = [k for k in ("case_id", "status", "content", "evidence", "layout",
                           "undetermined") if k not in res]
    flat = [f for f in CONTRACT if f not in res]
    if missing or flat:
        return False, "缺键 top=%s flat=%s" % (missing, flat)
    if res.get("_mode") != "answers":
        return False, "完整答案未合并"
    pending = res["layout"]["pages_needing_review"]
    expected = "partial" if pending else "success"
    if res["status"] != expected:
        return False, "status=%s（应为 %s；待复核页 %s）" % (res["status"], expected, pending)
    if run([VERIFY, "--blocks", os.path.join(work, "blocks", "index.json"),
            "--result", os.path.join(out, "result.json")]).returncode != 0:
        return False, "完整答案未通过证据校验"
    return True, "status=%s blocks=%d 契约%d字段 证据校验通过" % (
        res["status"], len(idx["blocks"]), len(CONTRACT))


def s2(tmp, fx):
    idx_path = os.path.join(tmp, "s1_work", "blocks", "index.json")
    if not os.path.isfile(idx_path):
        return False, "缺 S1 索引"
    idx = load(idx_path)
    base = os.path.dirname(idx_path)
    cache, bad, checked = {}, [], 0
    for b in idx["blocks"]:
        key = (b.get("source") or "", b["page"])
        if key not in cache:
            sub = ((idx.get("sources") or {}).get(key[0]) or {}).get("dir", "")
            p = os.path.join(base, sub, "pages", "P%03d.txt" % b["page"])
            cache[key] = open(p, encoding="utf-8").read() if os.path.isfile(p) else None
        txt = cache[key]
        checked += 1
        if txt is None or txt[b["char_start"]:b["char_end"]] != b["text"]:
            bad.append(b["block_id"])
    if not checked:
        return False, "没有可校验的块"
    if bad:
        return False, "%d/%d 不对：%s" % (len(bad), checked, bad[:3])
    return True, "%d 块偏移全部对齐" % checked


def s3(tmp, fx):
    hs = []
    for tag in ("x", "y"):
        out, work = os.path.join(tmp, "s3_out_" + tag), os.path.join(tmp, "s3_work_" + tag)
        if run([REPRO, "--input", os.path.join(tmp, "case_real"), "--out", out,
                "--work", work]).returncode != 0:
            return False, "第 %s 次运行失败" % tag
        hs.append((sha256(os.path.join(work, "blocks", "index.json")),
                   sha256(os.path.join(out, "result.json"))))
    if hs[0] != hs[1]:
        return False, "两次不一致"
    return True, "index=%s result=%s" % (hs[0][0][:8], hs[0][1][:8])


def _one(tmp, fx, name, pdf, want_status, want_code, tag):
    d = case_dir(tmp, name, os.path.join(fx, pdf), name)
    out, work = os.path.join(tmp, name + "_out"), os.path.join(tmp, name + "_work")
    run([REPRO, "--input", d, "--out", out, "--work", work])
    rp = os.path.join(out, "result.json")
    if not os.path.isfile(rp):
        return False, "%s: 没有 result.json" % tag
    res = load(rp)
    codes = [u.get("code") for u in res.get("undetermined", [])]
    err = (res.get("error") or {}).get("code")
    if res.get("status") != want_status:
        return False, "%s: status=%s（期望 %s）" % (tag, res.get("status"), want_status)
    if want_code and want_code not in codes and err != want_code:
        return False, "%s: 缺 %s（codes=%s err=%s）" % (tag, want_code, codes, err)
    return True, "%s→%s/%s" % (tag, res.get("status"), want_code or "-")


def s4(tmp, fx):
    rows, ok = [], True
    for name, pdf, st, code, tag in (
            ("blank", "blank_notext.pdf", "failed", "no_text_layer", "纯图片"),
            ("enc", "encrypted_synth.pdf", "failed", "password_required", "加密"),
            ("mal", "malformed_trunc.pdf", "failed", "malformed_pdf", "损坏"),
            ("mixed", "mixed_pages.pdf", "partial", "no_text_layer", "混合页"),
    ):
        try:
            good, detail = _one(tmp, fx, name, pdf, st, code, tag)
        except Exception:                                     # noqa: BLE001
            good, detail = False, "%s: %s" % (tag, traceback.format_exc().splitlines()[-1])
        rows.append(detail)
        ok &= good

    # 缺依赖：指定不存在的 Poppler 并跳过 Python site-packages。
    d = case_dir(tmp, "case_dep", os.path.join(fx, "real_2col.pdf"), "dep")
    out, work = os.path.join(tmp, "dep_out"), os.path.join(tmp, "dep_work")
    env = dict(os.environ, PATH="", PDFTOTEXT=os.path.join(d, "missing-pdftotext"))
    run(["-S", REPRO, "--input", d, "--out", out, "--work", work], env=env)
    res = load(os.path.join(out, "result.json"))
    dep_ok = ((res.get("error") or {}).get("code") == "dependency_missing"
              or "dependency_missing" in [u.get("code") for u in res.get("undetermined", [])])
    rows.append("缺依赖→%s" % ("dependency_missing" if dep_ok else "未识别"))
    ok &= dep_ok

    # 中文输出路径：夹具在中文工作区里，若退回纯文本就说明回归
    idx = load(os.path.join(tmp, "s1_work", "blocks", "index.json"))
    geom = idx["sources"]["P1"].get("geometry")
    rows.append("中文路径（应成功，非异常）→geometry=%s" % geom)
    ok &= bool(geom)

    # 乱码检测器单测（PUA/替换符占比）——只是检测器单测，不代表有真实乱码 PDF 夹具
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    import pdfblocks  # noqa: E402
    r_bad = pdfblocks.garbage_ratio("\ue000\ue001\ue002" * 40)
    r_ok = pdfblocks.garbage_ratio("The ruby lattice is a two-dimensional network. " * 4)
    rows.append("乱码检测器单测 bad=%.2f ok=%.2f" % (r_bad, r_ok))
    ok &= (r_bad > 0.02 and r_ok < 0.02)

    # 超时分支：注入 TimeoutExpired（不真等 900 秒），验证给出 timeout 而不是崩
    from kgcore import discovery                        # noqa: E402
    real = discovery.run_pdftotext

    def fake_timeout(*a, **k):
        return False, "pdftotext failed: TimeoutExpired(cmd, 900)"
    discovery.run_pdftotext = fake_timeout
    try:
        res_to = pdfblocks.build(os.path.join(fx, "real_2col.pdf"),
                                 os.path.join(tmp, "to_work"))
    finally:
        discovery.run_pdftotext = real
    to_code = (res_to.get("error") or {}).get("code")
    rows.append("注入 TimeoutExpired 分支测试→%s" % (to_code or "未识别"))
    ok &= (to_code == "timeout" and res_to.get("status") == "failed")

    return ok, "全部产生预期受控结果：" + " · ".join(rows)


def s5(tmp, fx):
    """同时覆盖 CLI、答案合并、契约降级与可选 JSON Schema。"""
    idx_path = os.path.join(tmp, "s1_work", "blocks", "index.json")
    idx = load(idx_path)
    good = build_answers(idx, "check-real")
    good["layout"] = {}
    title_anchor = good["evidence"][0]
    good["content"]["title"] = title_anchor["quote"]
    good["evidence"].append({**title_anchor, "supports": "content.title"})
    current = os.path.join(tmp, "evidence_case.json")

    def write(path, data):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)

    def passes(data):
        write(current, data)
        process = subprocess.run([PY, "-B", VERIFY, "--blocks", idx_path, "--result", current],
                                 capture_output=True, text=True, encoding="utf-8",
                                 env=dict(os.environ, PYTHONUTF8="1"))
        report = json.loads(process.stdout)
        if process.returncode not in (0, 1) or report["ok"] != (process.returncode == 0):
            raise AssertionError(process.stderr or report)
        return report["ok"]

    if not passes(good):
        return False, "合法证据误拒"
    extra = deepcopy(good)
    paragraphs = good["content"]["sections"][0]["paragraphs"][:2]
    extra["content"] = {
        "abstract": "\n".join(e["quote"] for e in paragraphs),
        "authors": [title_anchor["quote"]],
        "要点 概括": "Manual review required.", "测量值": 0, "存在差异": False,
    }
    extra["evidence"] = [
        {k: v for k, v in e.items() if k != "text"} | {"supports": "content.abstract"}
        for e in paragraphs
    ] + [
        {**title_anchor, "supports": "content.authors[0]"},
        {**title_anchor, "supports": 'content["要点 概括"]', "derivation": "summary"},
        {**title_anchor, "supports": "content.测量值", "derivation": "calculation"},
        {**title_anchor, "supports": "content.存在差异", "derivation": "inference"},
    ]
    if not passes(extra):
        return False, "合法多段字段或推断留痕误拒"

    def change(field, value):
        data = deepcopy(good)
        data["content"][field] = value
        return data

    fixture_frag = {"table_id": "P1:T1", "page_index": title_anchor["page_index"],
                    "caption_block": title_anchor["block_id"], "caption": "Fabricated caption"}
    attacks = {
        "无锚点": {**good, "content": {}, "evidence": []},
        "空证据且全伪造": {**good, "evidence": [], "content": {
            "title": "FABRICATED TITLE", "authors": ["Invented Author"], "abstract": "A fake abstract."}},
        "真实锚点给假标题背书": change("title", "FABRICATED TITLE"),
        "伪造作者": change("authors", ["Invented Author"]),
        "伪造摘要": change("abstract", "A fake abstract."),
        "伪造单位": change("affiliations", ["Invented University"]),
        "伪造图题": change("figures", [{"page_index": 1, "caption": "Fabricated Figure."}]),
        "伪造表格片段": change("table_fragments", [fixture_frag]),
        "片段无结构": change("table_fragments", [{"caption": title_anchor["quote"]}]),
        "伪造自定义原子": change("output", {"details": ["FABRICATED"]}),
        "伪造页眉": change("headers_footers", [{**title_anchor, "text": title_anchor["quote"]}]),
        "顶层契约绕过": {**good, "题名": "FABRICATED", "contract": {"题名": "FABRICATED"}},
        "非空状态虚报": change("abstract", " "),
        "未核对的空表": change("tables", [{**fixture_frag, "rows": []}]),
    }
    for name, key, value in (
        ("路径不存在", "supports", "content.fake[0]"),
        ("指向父容器", "supports", "content.sections[0]"),
        ("偏移越界", "char_end", 10**6),
        ("页码伪造", "page_index", 99),
        ("标准字段推断绕过", "derivation", "summary"),
        ("引文改写", "quote", "FABRICATED TITLE"),
    ):
        a = deepcopy(good)
        a["evidence"][-1][key] = value
        attacks[name] = a
    for key in ("supports", "char_end", "page_index"):
        a = deepcopy(good)
        del a["evidence"][-1][key]
        attacks[f"缺少 {key}"] = a
    a = deepcopy(extra)
    a["evidence"][0], a["evidence"][1] = a["evidence"][1], a["evidence"][0]
    attacks["多段顺序颠倒"] = a

    missed = [name for name, data in attacks.items() if passes(data)]
    if missed:
        return False, "漏拒：" + "、".join(missed)

    d = case_dir(tmp, "gate_input", os.path.join(fx, "real_2col.pdf"), "check-real")
    work, out = os.path.join(tmp, "gate_work"), os.path.join(tmp, "gate_out")
    os.makedirs(work, exist_ok=True)
    ans = os.path.join(work, "answers.json")
    args = [REPRO, "--input", d, "--out", out, "--work", work]
    result_path = os.path.join(out, "result.json")
    forged = deepcopy(attacks["真实锚点给假标题背书"])
    forged.pop("layout")
    forged["content"].update(authors=["Invented Author"], abstract="Made-up abstract.")
    write(ans, forged)
    if run(args).returncode:
        return False, "入口未受控处理伪造答案"
    result = load(result_path)
    if (result.get("_mode") != "prepared" or result["status"] != "success"
            or result["content"]["title"] != "Towards a quantum ruby lattice antiferromagnet"
            or not any(u["code"] == "answers_invalid" for u in result["undetermined"])):
        return False, "伪造字段已写入结果"
    checks = ["题名", "作者", "章节", "extra", "flag", "zero"]
    write(os.path.join(d, "case.json"), {"case_id": "check-real", "output_contract": checks})
    empty = deepcopy(extra)
    empty.pop("layout")
    empty["content"].update(title=" \t", authors=[], sections=[], extra={}, flag=False, zero=0)
    empty["evidence"] = [e for e in empty["evidence"] if e["supports"] != "content.authors[0]"]
    empty["evidence"].extend([
        {**title_anchor, "supports": "content.flag", "derivation": "inference"},
        {**title_anchor, "supports": "content.zero", "derivation": "calculation"},
    ])
    write(ans, empty)
    if run(args).returncode:
        return False, "空契约入口报错"
    result = load(result_path)
    missing = {u["item"] for u in result["undetermined"] if u["code"] == "contract_field_missing"}
    if (result.get("_mode") != "answers" or result["status"] != "partial"
            or not set(checks[:4]) <= missing or result["zero"] != 0 or result["flag"] is not False
            or not passes(result)):
        return False, "空值未正确降级或误伤 0/false"
    try:
        from jsonschema import Draft7Validator
    except ImportError:
        schema_result = "Schema 未运行（缺 jsonschema）"
    else:
        validator = Draft7Validator(load(os.path.join(SKILL, "schema", "result.schema.json")))
        validator.check_schema(validator.schema)
        validator.validate(result)
        if any(validator.is_valid(attacks[name]) for name in (
                "空证据且全伪造", "缺少 supports", "片段无结构")):
            return False, "Schema 放过结构负例"
        schema_result = "Schema 正负例通过"
    return True, f"{len(attacks)} 个负例拒绝；入口拦截伪造，空契约降级；{schema_result}"


def s6(tmp, fx):
    """人工给定样例真值，测试不同角色的真实摘录与合成论文完整抽取。"""
    from fixtures import write_pdf

    def save(path, data):
        Path(path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def locate(index, text, page, auxiliary=False):
        blocks = index["auxiliary_blocks" if auxiliary else "blocks"]
        block, = [b for b in blocks if b["page"] == page and text in b["text"]]
        offset = block["char_start"] + block["text"].index(text)
        return {"page_index": page, "block_id": f'{block["source"]}:{block["block_id"]}',
                "char_start": offset, "char_end": offset + len(text), "quote": text}

    idx = load(os.path.join(tmp, "s1_work", "blocks", "index.json"))
    paper = {"title": "Towards a quantum ruby lattice antiferromagnet",
             "authors": ["Pratyay Ghosh", "Daniel Guterding"],
             "affiliations": ["The University of Tokyo"]}
    paper_ev = [
        {**locate(idx, paper["title"], 1), "supports": "content.title"},
        *[{**locate(idx, name, 1), "supports": f"content.authors[{i}]"}
          for i, name in enumerate(paper["authors"])],
        {**locate(idx, paper["affiliations"][0], 1), "supports": "content.affiliations[0]"},
    ]
    figure = "FIG. 2. Exchange interactions and paths"
    table = "TABLE I. Nearest-neighbour Heisenberg couplings"
    table_ev = locate(idx, table, 3)
    header = locate(idx, "arXiv:2612.02449v1", 1, auxiliary=True)
    paper["figures"] = [{"page_index": 2, "caption": figure}]
    paper["table_fragments"] = [{"table_id": "P1:T1", "page_index": 3,
                                 "caption_block": table_ev["block_id"], "caption": table}]
    paper["headers_footers"] = [{**header, "text": header["quote"]}]
    paper_ev += [
        {**locate(idx, figure, 2), "supports": "content.figures[0].caption"},
        {**table_ev, "supports": "content.table_fragments[0].caption"},
    ]
    paper_path = os.path.join(tmp, "paper_ground_truth.json")
    save(paper_path, {"case_id": "ground-truth-excerpts", "status": "partial",
                      "content": paper, "evidence": paper_ev, "undetermined": [
                          {"item": "完整字段", "code": "semantic_review_pending",
                           "why": "仅验证人工指定的七个摘录"}]})
    if run([VERIFY, "--blocks", os.path.join(tmp, "s1_work", "blocks", "index.json"),
            "--result", paper_path]).returncode:
        return False, "真实论文的七个独立真值摘录未通过"

    tiny = Path(tmp) / "labelled_input"
    tiny.mkdir()
    targets = {"title": "Soil Moisture Study", "authors": ["Mira Patel"],
               "affiliations": ["River Research Center"],
               "abstract": "The team recorded soil moisture at three depths."}
    fields = {"title": targets["title"], "authors[0]": targets["authors"][0],
              "affiliations[0]": targets["affiliations"][0], "abstract": targets["abstract"]}
    pdf_code = [
        f"BT /F1 14 Tf 70 {710 - i * 55} Td ({text}) Tj ET"
        for i, text in enumerate(fields.values())
    ]
    write_pdf(tiny / "sample.pdf", ["\n".join(pdf_code).encode()])
    save(tiny / "case.json", {"case_id": "labelled", "output_contract": list(targets)})
    work, out = Path(tmp) / "labelled_work", Path(tmp) / "labelled_out"
    args = [REPRO, "--input", str(tiny), "--out", str(out), "--work", str(work)]
    if run(args).returncode:
        return False, "完整抽取夹具无法解析"
    index_path = work / "blocks/index.json"
    index = load(index_path)
    root = [{**locate(index, text, 1), "supports": f"content.{key}"}
            for key, text in fields.items()]
    save(work / "answers.json", {"case_id": "labelled", "status": "success", "content": targets,
                                  "evidence": root, "undetermined": []})
    if run(args).returncode:
        return False, "完整抽取答案未成功写入"
    result = load(out / "result.json")
    targets["authors"] = [{"name": "Mira Patel", "affiliation": "River Research Center"}]
    if (result["_mode"] != "answers" or result["status"] != "success"
            or {key: result[key] for key in targets} != targets
            or run([VERIFY, "--blocks", str(index_path), "--result", str(out / "result.json")]).returncode):
        return False, "完整抽取的 success、契约或证据验证失败"
    return True, "真实论文 7 个真值摘录；独立合成论文 4 个完整字段，合入与平铺逐值匹配"


def order_matches(seq, before, after, requires_distinct_block):
    first = next(((order, text.index(before)) for order, text in seq if before in text), None)
    second = next(((order, text.index(after)) for order, text in seq if after in text), None)
    return (first is not None and second is not None
            and (first[0] < second[0] if requires_distinct_block else first < second))


def q1(tmp, fx):
    """阅读顺序：只用人工标注的约束算，不用"检测到几栏"冒充正确性。"""
    idx = load(os.path.join(tmp, "s1_work", "blocks", "index.json"))
    by_page = {}
    for b in idx["blocks"]:
        by_page.setdefault(b["page"], []).append((b["order"], b["text"]))
    total = hit = 0
    detail = []
    for page, pairs in ORDER_TRUTH.items():
        seq = sorted(by_page.get(page, []))
        for before, after, strict in pairs:
            total += 1
            good = order_matches(seq, before, after, strict)
            if good:
                hit += 1
            else:
                detail.append("p%d 违例: %r→%r" % (page, before[:16], after[:16]))
    acc = hit / total if total else 0.0
    if total == 0:
        return None, "NOT RUN（无标注）"
    pages = {p["page"]: p["n_columns"] for p in idx["sources"]["P1"]["pages"]}
    for page in SINGLE_COLUMN_TRUTH:
        if pages.get(page) != 1:
            detail.append(f"p{page} 并非预期单栏")
    if order_matches([(1, "后文 前文")], "前文", "后文", False):
        detail.append("块内逆序控制未被拦截")
    ok = acc == 1.0 and not detail
    return ok, "%d 条约束 %d 条满足（%.0f%%）%s" % (
        total, hit, 100 * acc, "" if ok else "；" + "; ".join(detail[:2]))


def q2(tmp, fx):
    folder = Path(tmp) / "q2_case"
    folder.mkdir()
    expected = [["Sample", "Temperature (K)", "Signal"],
                ["A", "1.8", "0.0021"], ["B", "4.2", "0.0013"],
                ["C", "300", "0.0002"], ["D", "350", "0.0001"]]

    def text(x, y, value):
        value = value.replace("(", r"\(").replace(")", r"\)")
        return f"BT /F1 10 Tf {x} {y} Td ({value}) Tj ET\n"

    def rows(values, y):
        return "".join(text(x, y - 18 * i, cell) for i, row in enumerate(values)
                       for x, cell in zip((55, 175, 315), row))

    write_pdf(folder / "table.pdf", [
        (text(55, 134, "Table 7. Measurements") + rows(expected[:3], 110)).encode(),
        rows(expected[3:], 720).encode(),
    ])
    work, out = Path(tmp) / "q2_work", Path(tmp) / "q2_out"
    if run([REPRO, "--input", str(folder), "--out", str(out),
            "--work", str(work)]).returncode:
        return False, "跨页表格复现命令失败"
    path = out / "result.json"
    tables = load(path)["content"].get("tables", [])
    if len(tables) != 1:
        return False, f"期望 1 张合并表，得到 {len(tables)} 张"
    table = tables[0]
    actual = [[cell["quote"] for cell in row["cells"]] for row in table["rows"]]
    if actual != expected or table["n_cols"] != 3 or len(table.get("continuations", [])) != 1:
        return False, "期望 3 列 5 行和 1 个续表锚点"
    if run([VERIFY, "--blocks", str(work / "blocks" / "index.json"),
            "--result", str(path)]).returncode:
        return False, "表格单元格或续表锚点无法重切"
    return True, "3 列 5 行跨页合并，15 个单元格及续表锚点均通过重切"


def _layout_stream(fx, dst):
    sys.path.insert(0, os.path.join(SKILL, "scripts"))
    from kgcore import discovery
    ok, why = discovery.run_pdftotext(os.path.join(fx, "real_2col.pdf"), dst, mode="layout")
    if not ok:
        return None
    return open(dst, encoding="utf-8", errors="replace").read()


def q3(tmp, fx):
    """确定性消融：A=pdftotext -layout 文本流，B=几何区块。不是 Agent A/B。"""
    stream = _layout_stream(fx, os.path.join(tmp, "layout.txt"))
    if stream is None:
        return None, "NOT RUN（layout 流生成失败）"
    idx = load(os.path.join(tmp, "s1_work", "blocks", "index.json"))
    by_page = {}
    for b in idx["blocks"]:
        by_page.setdefault(b["page"], []).append((b["order"], b["text"]))

    a_hit = b_hit = total = 0
    page_stream = stream.split("\f")
    for page, pairs in ORDER_TRUTH.items():
        seq = sorted(by_page.get(page, []))
        for before, after, strict in pairs:
            total += 1
            text = page_stream[page - 1] if page <= len(page_stream) else ""
            ia, ib = text.find(before), text.find(after)
            if ia != -1 and ib != -1 and ia < ib:
                a_hit += 1
            if order_matches(seq, before, after, strict):
                b_hit += 1
    hyphens = len([1 for i in range(len(stream) - 1)
                   if stream[i] == "-" and stream[i + 1] == "\n"])
    blocks = idx["blocks"]
    cover_b = sum(1 for b in blocks if b.get("block_id") and b.get("char_start") is not None)
    return "ABLATION", ("确定性消融（非 Agent A/B，无模型参与）：A=layout 文本流 顺序 %d/%d、"
                        "锚点 0%%、行末断词 %d；B=几何区块 顺序 %d/%d、锚点 %d/%d（%.0f%%）、"
                        "行末断词 N/A（未统计）" % (
                            a_hit, total, hyphens, b_hit, total, cover_b, len(blocks),
                            100.0 * cover_b / max(1, len(blocks))))


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures", default=os.path.join(ROOT, ".check", "fixtures"))
    ap.add_argument("--tmp", default=os.path.join(ROOT, ".check", "runs"))
    args = ap.parse_args()
    sample = Path(args.fixtures) / "real_2col.pdf"
    if not sample.is_file() or sha256(sample) != SHA256:
        print("FAIL 真实样例缺失或哈希不符。先运行 examples/fetch_sample.py --out", args.fixtures)
        return 1
    make_fixtures(args.fixtures)
    os.makedirs(args.tmp, exist_ok=True)
    args.tmp = tempfile.mkdtemp(prefix="run-", dir=args.tmp)
    print("RUN", args.tmp)
    smoke = [("S1 跑通+字段齐", s1, True), ("S2 偏移对齐", s2, True),
             ("S3 两次一致", s3, True), ("S4 受控结果矩阵", s4, True),
             ("S5 证据强制", s5, True), ("S6 正例闭环", s6, True)]
    quality = [("Q1 阅读顺序", q1), ("Q2 表格结构抽取", q2), ("Q3 增益对照", q3)]

    rows, ok_all = [], True
    for name, fn, _ in smoke:
        try:
            ok, detail = fn(args.tmp, args.fixtures)
        except Exception:                                     # noqa: BLE001
            ok, detail = False, "异常：" + traceback.format_exc().splitlines()[-1]
        rows.append((name, "PASS" if ok else "FAIL", detail))
        ok_all &= ok
    for name, fn in quality:
        try:
            ok, detail = fn(args.tmp, args.fixtures)
        except Exception:                                     # noqa: BLE001
            ok, detail = False, "异常：" + traceback.format_exc().splitlines()[-1]
        if ok is None:
            label = "NOT RUN"
        elif isinstance(ok, str):
            label = ok
        else:
            label = "PASS" if ok else "FAIL"
        rows.append((name, label, detail))
        if ok is False:
            ok_all = False

    print("%-16s %-8s %s" % ("assertion", "res", "detail"))
    print("-" * 92)
    for name, res, detail in rows:
        print("%-16s %-8s %s" % (name, res, detail[:150]))
    print("-" * 92)
    n_smoke = sum(1 for r in rows[:len(smoke)] if r[1] == "PASS")
    print("SMOKE %d/%d %s" % (n_smoke, len(smoke), "PASS" if ok_all else "FAIL"))
    print("QUALITY: " + " · ".join("%s = %s" % (name, result)
                                   for name, result, _ in rows[len(smoke):]))
    return 0 if ok_all else 1


if __name__ == "__main__":
    sys.exit(main())
