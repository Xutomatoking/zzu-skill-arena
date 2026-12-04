#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""下载并校验本题用的真实公开论文（arXiv，开放获取），用于复现 examples/EXPECTED.md。

    python3 fetch_sample.py --out ../work/fixtures

只下载真实材料，不生成、不修改内容；SHA256 不符即失败，不静默替换。
"""

import argparse
import hashlib
import os
import ssl
import sys
import urllib.request

ARXIV_ID = "2612.02449"
URL = "https://arxiv.org/pdf/%s" % ARXIV_ID
SHA256 = "1abe08918b1078bbae52a4b8122309720f24d9aaba77bcb686314faf27e4f238"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=".")
    ap.add_argument("--name", default="real_2col.pdf")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    dst = os.path.join(args.out, args.name)
    if os.path.isfile(dst):
        got = hashlib.sha256(open(dst, "rb").read()).hexdigest()
        print("exists", dst, got)
        return 0 if got == SHA256 else 2
    ctx = ssl._create_unverified_context()   # 无系统 CA 时仍可下载；随后用 SHA256 强校验
    req = urllib.request.Request(URL, headers={"user-agent": "scientific-pdf-parser"})
    with urllib.request.urlopen(req, timeout=180, context=ctx) as r, open(dst, "wb") as fh:
        fh.write(r.read())
    got = hashlib.sha256(open(dst, "rb").read()).hexdigest()
    print("downloaded", dst, got)
    if got != SHA256:
        print("SHA256 不匹配：期望 %s，实际 %s（arXiv 可能已更新版本）" % (SHA256, got),
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
