# 文献总结与结构化笔记

需要 Python 3.10+。使用 `python -m pip install -r skill/requirements.txt` 安装结构验证和 PDF 回退依赖。PDF 优先复用阅读01的 `pdfblocks.py` 与 `kgcore`，使用可用的 Poppler 或 PyMuPDF 提取几何块。回退到 pypdf 文本时查看解析报告。脚本本身不调用模型服务。

## 两步运行

```bash
python -B skill/src/reproduce.py --input CASE --work WORK --out OUT
python -B skill/src/reproduce.py --input CASE --work WORK --out OUT --draft WORK/draft.json --resolve-anchors
```

第一步写段落索引及规则摘录，同一字段保留 1–3 条可定位的原文片段。六类笔记和案例契约原名均平铺到 `result.json` 顶层。缺项用 `not_reported` 并列入 `limitations`。契约字段均有值且原文证据可重切时返回 `success`。第二步使用 Agent 依据任务和原文编写的草稿，验证后发布。草稿被拒收时脚本返回 1。

分章笔记每节选 3 条不重复的原文要点，每条显示文字最多 40 字符，另保留 `paragraph_id`、`quote` 和字符区间。规则笔记覆盖正文，参考文献、致谢和声明可在原始索引中查阅。原章节少于 5 节时按正文顺序聚为 5 组，优先保留段落边界。材料不足时保留能核对的要点，并记录缺口。`coverage` 记录有据章节数、按论文和段落去重后的引用段落数，以及通过重切的引文百分比。

用以下命令复核规则摘录的字符区间和引用位置。

```bash
python -B skill/scripts/verify.py --result OUT/result.json --paragraphs WORK/paragraphs.json --out WORK/check
```

## 多论文

默认入口逐篇准备可解析材料并生成六列 `comparison`。已报告的内容引用所属论文的证据，无法从材料确认的单元格用 `not_reported`。只有一篇论文时，对比表按原文命名的实验组或实验条件展开。可通过 `--file` 或 `--source` 缩小材料范围。

手工草稿可逐篇准备索引，再用 `--index` 注册其他来源。

```bash
python -B skill/src/reproduce.py --input CASE --work WORK --out OUT --file first.pdf
python -B skill/scripts/prepare.py --input CASE --out WORK/p2 --file second.pdf
python -B skill/src/reproduce.py --input CASE --work WORK --out OUT --draft WORK/draft.json --resolve-anchors --index P2=WORK/p2
```

主索引标签默认为 `primary`。若显式指定 `--source`，以实际来源 ID 为准。证据和章节用 `source_id` 隔离，同名段落可独立定位。

## 字段

| 字段 | 记录内容 |
|---|---|
| 问题 | 作者正在回答的研究问题及适用范围 |
| 方法 | 研究设计、步骤、关键参数和对照 |
| 数据 | 来源、样本、测量、重复及可访问性 |
| 结论 | 主要结果及成立条件 |
| 局限 | 作者指出的限制和有材料支持的适用边界 |
| 可复用点 | 可据论文复现的方法、参数、材料或数据入口 |

发布值含 `text` 和 `anchors`。引文的位置从相应论文桶的 `paragraphs[].text` 重切。它是索引中的规范化原文，PDF 的印刷版视觉换行与连字符可能不同。缺值记 `not_reported`，具体原因查 `limitations`。脚本验证引文和位置，内容是否准确覆盖论断还需结合原文审核。

[最小示例](examples/README.md) · [评分对照](docs/评分对照.md)
