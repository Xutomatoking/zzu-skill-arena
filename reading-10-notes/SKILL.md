---
name: structured-literature-notes
description: Turn research papers in PDF, JATS/XML, text or indexed paragraphs into structured literature notes, chapter summaries, paper cards and evidence-backed answers. Use for 文献总结、结构化笔记、论文阅读或逐段证据复核.
---

# 文献总结与结构化笔记

把论文按原章节展开，在每篇论文下记录问题、方法、数据、结论、局限和可复用点。用实际材料回答任务问题，逐条保存原文引文。

## 快速入口

```bash
python3 /skills/weekly-skill/src/reproduce.py --input /input --work /app/work --out /app/output
```

入口读取 `case.json` 和材料，生成定位索引。未提供草稿时，按规则为六类笔记各保留最多三条原文摘录及定位。抽不到的类别写为 `not_reported`，并列入 `limitations`。契约字段均有值且原文证据可重切时返回 `success`。需要围绕任务回答或补齐证据时，按抽取提示和草稿结构继续阅读和发布。[抽取提示](prompts/extract.md) · [草稿结构](schema/paper_card.schema.json) · [使用说明](README.md)

## 从材料到结果

1. 先读 `case.json` 和 `task.md`。以 `output_contract` 和任务要求确定交付物。确认文件身份，注意主文、补充材料和独立论文的关系。多个候选时用 `--file` 指定论文。多来源 JSON 用 `--source` 指定来源。
2. 检查工作目录的 `discovery_report.json`、`paragraphs.json` 和 `toc.json`。用实际论文确认章节标题、层级和次序。PDF 的 `pdfblocks/` 还保留物理页及几何块，便于处理双栏。正文、图表和补充材料有出入时，列出各自引文与核对范围。
3. 生成草稿。按论文分别组织六类笔记。每类填 `[{ "text": "...", "evidence_ids": ["E1"] }]`，未取得受支持的值填 `not_reported`。草稿使用 `note_fields[source_id][字段名]`。普通 PDF/JATS 单源的默认 `source_id` 是 `primary`。在 `uncertainty` 写清是作者未报告、材料残缺、证据冲突还是尚未核实。条件、数值、比较组和单位必须一起回查。可复用点写论文已有的具体方法、参数或材料，说明适用条件。
4. 按任务写答案与顶层契约字段。证据用来源 ID、段落 ID 和逐字短引文。字符区间按索引里的 `canonical_text` 零基、左闭右开计数。可省略两个偏移，让脚本查找唯一匹配。重复摘录需给出明确偏移或更长的唯一片段。没有物理页码时保留段落 ID。
5. 发布并检查三份结果。所有真实值都须有可重切的引文。部分字段无证据时先交可用内容，给出接管位置。任何契约缺口都写明原因。

```bash
python3 /skills/weekly-skill/src/reproduce.py --draft /app/work/draft.json --resolve-anchors
```

- `result.json` 平铺案例契约原名，包括中文字段，并保留运行状态、证据、不确定性及变更记录。
- `notes.json` 按论文分桶，含六类值、原文章节树和可独立重切的原文段落。
- `notes.md` 汇集带定位的六类笔记、按章节排列的要点及核验结果。

每节写 3 条要点，每条显示文字最多 40 字符，保留段落编号和逐字引文。原章节不足 5 节时按段落顺序聚为 5 组。材料无法支撑所需数量时，记录实际覆盖和缺口。多论文的 `comparison` 包含论文、研究问题、方法、数据、主要发现及局限，单篇则按原文明示的实验组比较。缺失项目填 `not_reported`。`coverage` 汇总覆盖章节、已引用的不同来源段落及通过重切的引文百分比。

## 退化与预算

文件损坏、加密、缺失、扫描件缺文本层或乱码时，保留已有可信结果。查看原页或用环境提供的 OCR 核对，并记录无法读取区域。图表缺少文字时，保留已确认的图号和缺口。遇到无法核实的事实或偏移，修正草稿或填 `not_reported`。复跑时先检查索引绑定的材料哈希。错误草稿会被拒收，并保留前一次已核验发布。

平台上限为 64 次模型请求、900 秒、单响应 16384 token。优先处理契约必填项及关键证据，预留校验和写出时间。独立语义审阅未执行时记为 `not_evaluated`。
