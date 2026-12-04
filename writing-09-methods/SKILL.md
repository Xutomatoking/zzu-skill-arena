---
name: methods-section-writer
description: Draft, revise or audit academic Methods and Experiments sections from research notes, papers, code, configs, logs and tables, producing reproducibility checklists, explicit gaps and traceable numerical evidence.
---

# 方法与实验章节写作

将原始材料整理成可编辑章节、六要素表、证据清单和契约 JSON。用于方法补写、实验设置核对、参数溯源和复现性审查。

~~~bash
python3 -B /skills/weekly-skill/src/reproduce.py --input /input --work /app/work --out /app/output --prepare
~~~

1. 阅读原始 `case.json`、`task.md` 和材料，确认契约原字段名、语言、文体、受众与编辑格式。PDF、Office、图片或表格先按[材料接口](docs/interface.md)制作 UTF-8 提取底稿。
2. 运行准备命令，读取工作目录的 `evidence.json` 和 `brief.json`。用 `evidence.json` 中的 `E…` 编号定位数值、步骤、数据集和条件。引文按 `paragraph_id` 和字符偏移回到原文。`brief.json` 列出六类待填信息。
3. 由 agent 按任务和简报撰写连贯的论文段落，保存为工作目录的 `chapter.json`。方法交代每一步的输入、操作和输出。实验交代数据版本、划分、条件和参数的作用对象与单位。对照写清可比组别、共同指标、各方数值，以及材料可以支持的解释。每段列出支持其中所有实质陈述的证据编号。材料中的阿拉伯数字保留原写法，包括正负号、小数位和百分号。原文用文字表示的量逐项对读核实。核对同名配置或数据在不同阶段、版本和运行轮次的含义。材料缺项在 `uncertainty` 说明需要的材料、用途和补充方。
4. 按下方格式关联六要素、对照和限制。限制写出具体实验场景或变化条件，以及在该场景下失效的分析或结论。由材料推断的场景在限制项中标记 `inference: true`。
5. 使用相同的输入与工作目录运行入口，去掉 `--prepare`。核对 `result.json` 的 `status` 和 `chapter_audit`。通过校验的草稿返回 `success`，其中 `unsupported_numbers` 为 `0`，`six_elements_covered` 为 `6`。运行 `scripts/verify_quotes.py --input /input --result /app/output/result.json`，再核对单位、语义、契约类型和产物一致性。修正 `chapter.json` 后重跑。要求 Office 产物时同时保存已检查的渲染预览。

## chapter.json 格式

- `sections` 是章节数组。每节写 `heading`、`section`（`methods` 或 `experiments`）和 `paragraphs`。标题恰为“方法”或“实验”时可省略 `section`。每段写单行 `text` 和证据编号数组 `sources`。标题如含数值，须由该节的段落引文支持。
- `six_elements` 使用简报中的六个键 `steps`、`settings`、`parameters`、`dataset`、`controls`、`reproducibility`。每个键的值是非空段落编号数组，按 `sections` 与 `paragraphs` 的阅读顺序编号为 `P1`、`P2` 等。一个段落可支持多个要素。
- `comparisons` 列出属于 `controls`、含可核验数值的对照段落编号。材料无法支持量化对照时填空数组，在缺口中说明。
- `limitations` 中每项含 `paragraph`、`scenario`、`effect`。场景与影响是该段落内可分别定位的短语，该段落需关联 `reproducibility`。例如以“拟合包含全部交互项的全模型时”为场景，以“没有误差自由度，因而无法进行显著性检验”为影响。至少写一项。
- 段落可用 `checks` 标记材料支持的复现项，键为 `environment`、`seed`、`split`、`evaluation`、`hyperparameters`。同条件的不同取值使用相同 `subject` 和各自可核验的 `value`，脚本并列保留并标记冲突。可选 `uncertainty` 为含 `item`、`reason`、`owner` 的缺口数组。
- 参数段落填写作用对象 `subject`、原文取值 `value` 和单位 `unit`。一个参数有多档取值时，可逐档记录并区分适用条件。单位与输出格式见[材料接口](docs/interface.md)。

| 产物 | 内容 |
|---|---|
| result.json | 原契约字段、案例标识、状态、证据、缺口、修改记录及契约覆盖 |
| chapter.md | 可编辑的章节正文与两张六要素表 |
| six_elements.json | 六类要素，缺项附原因 |
| evidence.json | 输出目录内已采用并重切的原文，工作目录内保存准备阶段的证据索引 |
| runtime.json | 渲染脚本实测耗时与模型请求数 |

平台记录 Agent 模型请求。每案例上限为 64 次请求、900 秒、单响应 16384 tokens。先保存可核验的部分成果。[公开示例](examples/README.md) 提供本地复跑命令。

## 规则兜底

工作目录默认是当前目录下的 `work/`。省略 `--work` 和 `--ledger` 时，入口可直接核验材料目录随附的 `chapter.json`。缺少 `chapter.json` 时，入口沿用旧版证据清单或规则抽取来组装可核验片段，返回 `partial` 并记录 `fallback_used: true`。旧版清单可通过 `--ledger` 指定，格式见[证据格式](schema/evidence.schema.json)。已写稿中的无源陈述会被拦截，错误见结果的 `uncertainty`。材料改动后重新准备，逐一核对稿件中的引用编号，再组装。
