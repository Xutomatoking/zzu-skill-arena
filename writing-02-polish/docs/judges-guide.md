# 评委阅读包

`academic-polisher` 接收原稿和案例契约，输出同格式可编辑全文、逐句四列 CSV、带证据与回滚记录的 JSON。每项修改只做局部修正。模型按段提出候选，脚本核查候选与原文锚点，比较保护项，再把通过的改动写回原文位置。

**复跑演示**

```bash
python -B skill/src/reproduce.py --input skill/examples/nist-si --out work/nist-out --work work/nist-work
python -B skill/scripts/verify_quotes.py --input skill/examples/nist-si --result work/nist-out/result.json
python -B skill/scripts/selfcheck.py work/selfcheck
```

核对 `sentence_diff.csv` 的两行局部改动、`result.json` 的原文切片和数字回滚测试。演示由公开 NIST 材料改编，并加入可定位的语言错误。真实评测时由 Skill 读取平台当轮输入和契约。
