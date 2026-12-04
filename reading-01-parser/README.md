# scientific-pdf-parser

科研 PDF 版面解析、原文抽取与证据复核。输入为案例目录中的 PDF 和 `case.json`，可附 `task.md`。运行需要 Python 3.9+，以及支持 `-bbox-layout` 的 Poppler `pdftotext` 或已安装的 PyMuPDF。不同后端可能切出不同区块。

```bash
python3 src/reproduce.py --input /input --out /app/output --work /app/work
# 按 prompts/extract.md 复核语义，将 JSON 写到 /app/work/answers.json，再运行同一命令
python3 src/reproduce.py --input /input --out /app/output --work /app/work
python3 scripts/verify_quotes.py --blocks /app/work/blocks/index.json --result /app/output/result.json
```

首次运行输出带页码、区块和逐字引文的正文，以及可用词框恢复的表格。每个表格单元格有独立的字符范围。契约要求章节或公式时，也会输出带锚点的规则推断。模型答案通过证据覆盖和字段绑定后才会合入。必答内容为空时会列出具体字段，状态为 `partial`。失败案例仍会生成错误报告，证据校验器对零证据返回非零退出码。

## 从 ZIP 复现

解包后在含 `SKILL.md` 的目录执行：

```bash
python3 examples/fetch_sample.py --out .check/fixtures
python3 examples/check.py --fixtures .check/fixtures --tmp .check/runs
```

可把与 [EXPECTED.md](examples/EXPECTED.md) 的 SHA256 一致的论文保存为 `.check/fixtures/real_2col.pdf` 进行离线复现。检查器自行生成小型异常夹具。已安装 `jsonschema` 时，S5 会额外运行 Schema 正负例，并明确报告结果。

| 检查 | 核对范围 |
|---|---|
| S1–S4 | 端到端流程、契约、偏移、两次干净运行、受控异常 |
| S5 | 原文和推断留痕正例、24 个证据与契约负例、入口拒绝伪造、空字段降级 |
| S6 | 真实论文 7 个指定摘录，以及合成论文 4 个完整字段的合入与输出 |
| Q1 | 三页 13 条顺序约束及一条单栏判断。允许同块时比较字符位置，并用逆序控制验证 |
| Q2 | 3 列 5 行跨页表及逐格重切 |
| Q3 | 安装 Poppler 时运行确定性的版面对照。Agent A/B 尚未运行 |

证据报告的 `verified_pct` 只计算区块与页文本偏移重切。必须同时查看 `ok`、`literal_fields` 和 `derived_fields_trace_only`。逐字匹配不能证明片段的语义归类，推断留痕不能证明推断成立。

PyMuPDF 可用时会标记题注附近的纯位图表体，位图和扫描页均无 OCR。对于跨页表，列位与无表头首行可核验时合并，存疑时保留片段和未判定原因。复杂表格仍需核对。无法确认栏序的页面保留在索引中，连续正文只使用可排序的页面。
