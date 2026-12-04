# 可复现样例

正式评测材料由平台挂载。包内检查使用一篇公开论文和由标准库生成的异常夹具。论文身份、版本哈希和人工标注在 [EXPECTED.md](EXPECTED.md)。

从技能根目录取样和运行：

```bash
python3 examples/fetch_sample.py --out .check/fixtures
python3 examples/check.py --fixtures .check/fixtures --tmp .check/runs
```

Q1 按 18 页论文中的 3 页、13 条阅读顺序约束检查，并核对第 11 页为单栏。允许同块时比较两个摘录在块内的字符位置。
