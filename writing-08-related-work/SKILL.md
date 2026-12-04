---
name: related-work-writer
description: Draft a research introduction from a case manifest, task and scholarly materials with background, related work, research gaps and contributions, a dimension-based literature comparison, and evidence-backed claim-citation binding using the case's original BibTeX keys.
---

# 引言与相关工作写作

## 准备材料

```bash
python3 <skill-dir>/src/reproduce.py --input /input --out /app/output --work /app/work --prepare
```

`--input` 接受案例目录或 `case.json` 路径。准备阶段只在 `--work` 写入 `corpus.json`、`case_contract.json`。先读契约中的任务、案例约束、输出字段和矩阵范围，再读语料中的各篇文献。问题、方法、数据、评测和局限下的候选切片带有 `paragraph_id` 和 `quote`。遇到候选不足或标签有歧义，查看该文献的 `paragraphs` 及案例原材料。标题的证据定位指向书目字段。

## Agent 起草

根据语料自行组织并写出背景、相关工作、研究空白和贡献四段。证据充足时每段至少写三句，段内避免重复。先交代研究问题为何重要，再围绕同一问题对比先行工作的测量对象、方法及适用条件。让空白承接前面的具体对比，贡献逐项回应空白，并保留目标材料的证据强度与时态。

- 每条论断对应一个可核验的命题。对比论断引用各侧文献。数字及其单位、分母、统计量和条件均须能在引文中核实。
- 从 `corpus.json` 的 `limitations` 中选择带局限线索的先行文献原句，如 `only`、`few`、`no study`、`fails to`、`does not`。跳过标注为研究空白的笔记和以 `gap`、`blank`、`尚未`、`空白` 开头的预写句。给每条推论绑定 `"kind": "limitation"` 的原文证据，将推论限定在原句支持的范围内。
- 每条贡献用目标项目资料取证，并用 `closes_gap` 引用它实际回应的空白编号，例如 `gap-2`。无法对应时填 `null`，脚本会将该项列入 `limitations`。
- 矩阵按 `case_contract.json` 中的 `matrix_bibkeys` 逐篇写行。每行填写 `问题`、`方法`、`数据`、`评测`、`局限`，每格绑定该行文献的证据，概括最多 25 字符。材料未报告的格子填 `"not_reported"`，并在不确定性中注明原因。
- 只使用案例已有的 bibkey。遇到证据不足、冲突或提取失败，在 `uncertainty` 说明事项与原因。

把正文论断、两张表和任务回答写入本次 `--work/draft.json`。可附 `case_id`、`uncertainty` 和 `contract_bindings`。

```json
{"background": [], "related_work": [], "gap": [], "contributions": [], "matrix": [], "gaps": [], "answers": []}
```

四段数组的每项和矩阵中有证据的格子都用下面的论断对象。

```json
{
  "text": "你撰写的单行论断",
  "evidence": [{"bibkey": "材料已有的引用键", "paragraph_id": "语料的段落标识", "quote": "逐字原文"}]
}
```

- 从 `corpus.json` 复制 `bibkey` 和 `paragraph_id`，选取该段内连续的逐字 `quote`。段落内同一引文重复时，可以加原文件或 PDF 页内的字符偏移 `start`。渲染器从 `evidence` 生成引文标记。
- `matrix` 的每项写 `bibkey` 和上述五个维度字段。每格用论断对象，可加 `matrix_text` 提供最多 25 字符的矩阵概括。
- `gaps` 与 `gap` 数组逐条对应。每项含 `gap_id`、`gap`、`from_papers`、`evidence_quote`、`limitation_sentence` 和 `limitation_of`。字段定义见 [证据与契约字段](docs/draft-format.md)。
- 按 `task.md` 原顺序逐条处理显式问题。任务用陈述句提出要求时，将独立的研究或写作要求逐项列出。`answers` 每项写 `question`（摘自任务原文，保留足以辨别要求的上下文）和 `claim_ids`（回答该问题的正文论断，按作答顺序排列）。例如 `{"question":"比较先行工作的方法与评测口径","claim_ids":["related_work-1","related_work-2"]}`。论断标识使用四段字段名加从 1 开始的数组位置。这里引用的所有正文证据须提供 `paragraph_id`。答案需要新增文献论断时，先把论断和证据补进对应段落。只有矩阵中的内容需要用于回答时，也须先在相关工作正文交代。材料不足的问题在 `uncertainty` 说明原因。
- 如需直接按文件取证、整理非标准案例书目或绑定自定义契约字段，查看 [证据与契约字段](docs/draft-format.md)。

## 校验和组装

```bash
python3 <skill-dir>/src/reproduce.py --input /input --out /app/output --work /app/work
```

脚本重读案例原件，校验引用键、段落与逐字切片、数字及矩阵，按原契约组装结果。审阅 `draft.md` 和 `result.json` 中的诊断，修订草稿后复跑。证据能否支持论断、比较口径是否一致，由 Agent 核查。

## 输出与状态

| 文件 | 内容 |
| --- | --- |
| `result.json` | 案例契约字段、`draft` 正文 Markdown、四段论断、对比表、参考文献、论断引用绑定、`answers`、`case_id`、`status`、`sources`、`uncertainty`、`change_log` 和 `_contract_report` |
| `draft.md` | 带引用的四段正文、逐篇文献对比表、逐条研究空白溯源表 |
| `evidence.json` | 去重后的证据切片、来源指纹、文献 ID 和坐标 |

缺失项以及被拦截的论断写入 `limitations`。工作目录没有 `draft.json` 时，脚本用规则从材料抽取正文和表格，并执行同样的局限取证与贡献关联检查。案例 JSON 无法读取或解析时返回 `failed`。

每条输出答案包含 `question`、`answer`、`cites` 和 `evidence`。脚本按顺序拼接选定的正文论断并提取引用键和 `{paragraph_id, quote}`。复核每个问题的要求是否都由所选论断回答。规则抽取仅识别明确要求重写四段的任务指令。

契约保持原字段名。脚本支持显式别名和按规定类型投影，未知字段可由 Agent 提供 `contract_bindings`。缺失项写入空值和不确定性。遇到嵌套字段时保留嵌套结构，并将无冲突的叶字段同时平铺在顶层。

## 核验及边界

```bash
python3 <skill-dir>/scripts/verify_quotes.py --input /input --result /app/output/result.json
```

本地案例位于 `examples/mt-metric-deltas-public-papers/`。UTF-8 文本无需额外包，PDF 文字层可使用可选的 `pypdf`。缺少可提取文字层时记录证据缺失。
