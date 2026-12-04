# S15e 交付验收

使用 `examples/case_demo` 从指定入口生成产物。复跑状态为 `success`，共 316 个节点、144 条边。

| 交付项 | 结论 | 核对方法 |
| --- | --- | --- |
| `result.json` | **7/7（100%）**，顶层字段 `case_id`、`status`、`main_result`、`knowledge_graph`、`evidence`、`queries`、`uncertainty` 均与案例键名逐字一致且有值 | 逐键比对 `case.json` 的 `output_contract` 与产物，确认映射报告无兜底或未映射字段。复核图谱文件的 SHA-256 和引文报告路径 |
| `queries.json` | **3/3 实际执行，3/3 有结果和证据** | 用每条记录保存的 `spec` 在导出的 `graph.json` 上重跑，完整记录一致。与 `result.json` 内嵌的结果和证据一致 |
| `provenance_report.json` | **831/831（100%）** 条图谱引文重切通过，其中节点来源 687 条、边 144 条。另有查询引文 **58/58（100%）** 全部通过 | 用 `source_id` 和 `paragraph_id` 定位，再按报告所示的字符区间回切，与 `quote` 逐字比较 |
| `graph.md` | **23 行，一页摘要** | 首屏列出来源、规模、合并决定数和验收计数，随后用 4 条关系展示段落定位。全文图谱、边表、查询和溯源报告的相对链接均存在 |

| 查询 | 实际结果 | 证据数 |
| --- | --- | ---: |
| Q1 · 共享方法 | 13 个跨篇共享方法 | 26 |
| Q2 · 材料身份 | 15 个共享材料类，12 项分开保留的身份决定 | 30 |
| Q3 · 测量值比较 | 1 组质量比容量报告可并列查看。样品与完整试验规程的等同性未获证实，性能高低仍未确定 | 2 |

原先的 `graph.md` 有 144 行，逐条铺开边样本与合并决定，现已缩为摘要。现有普通中文字段映射通过了 `答案`、`图谱`、`证据链` 三个键的测试。用临时案例复现了两项契约缺口。JSON Schema 形式曾把 `type`、`properties`、`required` 当成交付字段，现按 `properties` 中声明的原始键名输出。无法映射的字段曾被误报为通过，现将其标为 `unmapped`，保留带标记的兜底值。以上三个变体都通过指定入口验证。

在包根目录运行下列命令。复跑退出码为 **0**，包检退出码为 **0**，包内计 **40 个文件**。

```powershell
$o = Join-Path ([IO.Path]::GetTempPath()) ('s15e-' + [guid]::NewGuid())
python -B src/reproduce.py --input examples/case_demo --out $o
python -B "D:\skill比赛\_作战\_shared\check_package.py" .
```

以上验收基于随包示例及本地变体。66.33 分对应的原始评测产物未用于本次复核。

---

## S15d 示例图谱诊断

## 现象与决策

任务单中的 11 个节点、11 条边无法用当前的 `examples/case_demo` 复现。本轮改动前，指定入口即输出 **316 个节点、144 条边**。相邻任务的本地验收日志也分别记录了 S15b 的 271 个节点、89 条边和 S15c 的 316 个节点、144 条边。缺少 11/11 对应的输入快照、代码版本和产物，无法把历史数字归因于段落不足、词表过窄或关系规则过严。

当前入口读到两篇论文的正文索引，章节涵盖引言、实验、结果与讨论及结论。正文实体覆盖为 **89/95（93.7%）**，超过 80% 目标。最终图谱的 144 条边包括 30 条同句规则边、60 条结构化抽取边和 54 条作者或实例关系。现有覆盖与规模已达到要求，本轮保留原有输入、词表和抽取规则，尤其保留关系的方向、角色、数值和归因约束。

## 输入与覆盖

按发现和去重后的 `(source_id, paragraph_id)` 计数。段落只要出现在至少一个最终节点的 `sources` 中，即算实体抽取覆盖。关系覆盖另按最终边的主引文位置计数。两篇论文各有一个由题名和作者生成的 `__metadata__` 段，排除在正文分母之外。正文索引将部分图表说明一并存为 `body`。

| 来源 | 原始正文段 | 实体覆盖 | 关系主引文覆盖 |
| --- | ---: | ---: | ---: |
| P1 | 44 | 39（88.6%） | 25 |
| P2 | 51 | 50（98.0%） | 28 |
| 总计 | 95 | 89（93.7%） | 53（55.8%） |

另计元数据则为 91/97 段有节点引文。未见最终节点引文的正文段为 P1 的 `S1P10`、`S1P14`、`S1P17`、`S1P25`、`S1P40` 和 P2 的 `S2P30`。这些段落保留在原始输入中。

| 实体类型 | 最终节点数 |
| --- | ---: |
| 材料（Material） | 36 |
| 方法（Method） | 29 |
| 指标（Metric） | 31 |
| 结论（Claim） | 52 |
| 数据集（Dataset） | 15 |
| 条件（Condition） | 29 |
| 其他 | 124（样品 94、研究者 18、任务 6、设备 4、论文 2） |
| 总计 | 316 |

## 同句线索与共现

在本地运行中临时统计 `relations._pairs` 中的候选，并按生成路径标记边。在去除临时标记后，图谱与指定入口的原始输出完全一致。这些比率衡量规则命中，语义准确率仍需人工标注评估。

共有 2,529 对同句提及。距离过远淘汰 187 对，跨子句再淘汰 185 对，余下 2,157 对。其中 363 对匹配显式线索（16.8%），1,794 对无线索（83.2%）。现有词表已处理部分被动句和 `using`、`by`、`with` 搭配，跨子句限制仍生效。

| 同句规则路径 | 规则过滤前候选 | 去重前产出 | 最终边 |
| --- | ---: | ---: | ---: |
| 实体对之间有显式线索 | 363 | 32（8.8%） | 16 |
| 无显式线索，要求同句指标附近有合格数值 | 1,794 | 23（1.3%） | 9 |
| 句内结论支持线索（独立于实体对统计） | — | — | 5 |
| 仅有共现，缺少关系线索或数值依据 | — | 0 | 0 |

其余 114 条边来自结构化抽取（60）、明确的样品实例关系（36）和作者元数据（18）。最终同句边中，21/30（70%）有显式线索，9/30（30%）由指标数值支持。

## 复跑与验收

在 PowerShell 中从包根目录运行，输出保存在包外。

```powershell
$o = Join-Path ([IO.Path]::GetTempPath()) ('s15d-' + [guid]::NewGuid())
python -B src/reproduce.py --input examples/case_demo --out $o
python -B "D:\skill比赛\_作战\_shared\check_package.py" .
```

- 图谱状态为 `success`，316 个节点、144 条边，超过 60 个节点、40 条边的门槛。
- 引文逐字切片校验通过 831/831（100%）。
- Q1 返回 13 个跨篇共享方法（26 条证据）。Q2 返回 15 个共享材料类和 12 项保留独立的决定（30 条证据）。Q3 返回 1 组可并列呈现的容量报告（2 条证据），性能高低仍未确定。
- 包检退出码为 0，包内共 40 个文件。原 `docs/BENCHMARK.md` 全文随本报告收录在下方。

---

<a id="benchmark"></a>

# Measuring the gain (baseline vs skill)

"使用增益" is 25 of 100 points and "增益可验证性" is 5 of them. The platform runs
both conditions on the same case, so the only thing worth shipping is a
comparison another person can reproduce.

## Protocol

Same input, same case, same output contract, two conditions:

| | condition A (baseline) | condition B (skill) |
|---|---|---|
| agent | no skill loaded | this skill loaded |
| prompt | the case's `task.md` | the same `task.md` |
| tools | whatever the harness gives | same harness + `scripts/kg.py` |
| output | `result.json` | `result.json` + graph + provenance |

Run each three times (the platform does three repetitions) and compare medians,
so a lucky sample does not become a claim.

## Five measurements

| # | metric | how to compute | baseline expectation | skill expectation |
|---|---|---|---|---|
| 1 | **evidence coverage** | share of nodes+edges with `source_id` + `paragraph_id` + quote that re-slices exactly | partial, free-text citations | 100 % by construction |
| 2 | **entity precision** | sample 20 entities, check each occurs verbatim in the cited paragraph | drops with long documents | high — mentions are extracted, not generated |
| 3 | **identity decisions** | count merges with a recorded basis, and collisions correctly kept apart | usually zero records, silent duplicates | every decision has a row |
| 4 | **query success** | number of the case's questions answered with a subgraph + evidence | answers in prose, evidence thin | 3+ executed queries, each with evidence |
| 5 | **cost** | wall time and model requests | many round trips of reading | 1 command, ~1–3 s, extraction costs 0 requests |

## The one command that produces the table

```bash
python3 scripts/ab_compare.py --baseline /tmp/run_a --skill /tmp/run_b
```

It reads both output directories and prints a side-by-side table:

```
metric                          baseline      skill
nodes                                  0        179
edges                                  0        127
quotes verified                      n/a   582/582 100.0%
edge types covered                   0/5        5/5
merges recorded                        0         46
collisions kept apart                  0          2
queries executed                       0          3
result.json present                   no        yes
```

If the baseline produced only prose, the zeros are the finding: the deliverable
is not comparable because the structure is missing.

## What this does not prove

- It does not prove the skill is better at *reading* a hard figure; it proves the
  output is structured, traceable and complete against the contract.
- Precision numbers depend on the sample drawn; publish the sample ids.
- The demo case is a development fixture, not an official case result. Never
  present its numbers as an evaluation score.

## Reproducibility checklist

- [ ] same input directory hash recorded for both conditions
- [ ] three repetitions, medians reported
- [ ] `provenance_report.json` archived with the numbers
- [ ] failing cases listed, not dropped
- [ ] no hand-edited `result.json`

## 三组对照（2026-12-02，非官方开发案例）

| 组别 | 节点 / 边 | 样品判定结果 | 说明 |
|---|---|---|---|
| 基础 DeepSeek Agent | **pending** | — | 本环境跑不了；不记零，也不用别的模型冒充 |
| A 规则-only | 203 / 87 | 12 条抽样：10 成立、2 不成立 → 83.3% | 错边：A2（方向错）、A8（循环支持） |
| B 规则+删改 | 203 / 85 | 同一批 12 条：删掉 2 条后其余 10 条全部成立 → 100% | 同批样本参与修正，**不能当泛化精度** |
| C 规则+删改+补边 | 203 / 87 | B 组保留的 10 条成立边，加 2 条真实新增边，共 12 条，判定为 12/12 | 同批样本参与修正，不代表泛化精度 |

**判定来源**：作者人工判定，抽样按关系类型 × 证据强度分层，另含 6 条候选补边句与 6 条随机对照。
B 组 6 条中确认 2 条真实漏抽（EDS—SEM 仪器关联、碳包覆提高电子电导率），其余 4 条不成立；C 组 6 条对照全部不成立。

**必须同时读的三条限制**：

1. 同一批样本既用于修规则又用于评估，100% 不是泛化精度；规则变动后要在未参与判定的段落或新论文上重抽。
2. 基础 Agent 组缺数据，所以"使用增益"当前**只有结构证据，没有对照证据**。
3. 边数不是质量指标：C 组补回 2 条后与 A 组同为 87 条，差别在"2 条错边被删、2 条漏边被补"。

## 留出评估（同日，规则冻结后）

| 指标 | 值 |
|---|---|
| 抽样 | 78 个未判定段落：10 条已抽边 + 6 条候选句 + 6 条对照 |
| 规则候选正确率 | 7/10 = 70% |
| 对照误补 | 0/6 |
| 真实漏抽 | 3 条（其中 1 条可补、2 条因节点缺失未补） |
| 证据有效率 | 567/567 |

修复三类错误后，同一批候选集缩减为 7 条且全成立；**同批样本，不是泛化精度**。

## 鲁棒性测试：换一种文件布局还能不能跑

下表记录早期版本改变文件布局后的历史结果。当前包中的 JSON 变体可从
`examples/case_demo` 复制并改名。XML 用例所用的发布商 XML 未随包提供。

| 变形 | 文档数 | 节点 | 边 | 引文校验 | 结论 |
|---|---|---|---|---|---|
| 只有第一篇（单篇） | 1 | 106 | 24 | 308/308 | 通过：跨篇查询降级为"无法判断" |
| 只有 JSON 段落索引 | 2 | 203 | 87 | 566/566 | 通过：不需要 XML 也能建图 |
| 全部改名（sources / paper-a / paper-b） | 2 | 203 | 87 | 566/566 | **曾经失败，已修复** |
| 没有 manifest，只有两个 XML | 2 | 203 | 87 | 566/566 | 通过：元数据从 XML 里取 |

### 修复的那个 bug（真实案例）

**现象**：把 `corpus-manifest.json` 改名为 `sources.json`、两篇论文改名为
`paper-a.json` / `paper-b.json` 之后，只识别出 1 篇论文，节点数从 179 掉到 131，
而且第一篇的编号 `P1` 被贴到了第二篇上。

**原因**：判断"这是不是语料清单"时，用的是"对象里有没有 `doi` 字段"。
论文文件本身也有 `doi`，于是 `paper-a.json` 被当成清单吃掉——它既没进文档，
又把它的 `source_id` 通过兜底逻辑分配给了另一篇。

**修法**：带 `paragraphs` 列表的对象**永远不是清单**；清单条目也必须不含
`paragraphs`。判据从"有没有 doi"改成"结构像不像清单"。

**为什么这条重要**：如果官方案例的文件命名和我们假设的不同，这个 bug 会让
输出直接变成 0 个节点——也就是 0 分。它不是显示问题，是失分问题。

### 可复现

```bash
# 历史运行记录
# case                       docs nodes edges quotes
# 单篇（只有第一篇）              1   106    24  308/308
# 只有 JSON 段落索引             2   203    87  566/566
# 全部改名 sources/paper-a/paper-b  2   203    87  566/566
# 没有 manifest，只有两个 XML     2   203    87  566/566
```

当前版本的自检命令为 `python -B scripts/kg.py selfcheck --out tmp/sc`。

### 跨领域测试（实验性，不构成能力声明）

用两篇 CRISPR 领域的开放获取论文各跑一次，**目的不是证明通用，而是暴露领域迁移问题**：

| 输入 | 节点 | 边 | 结论数 | 引文校验 | 说明 |
|---|---|---|---|---|---|
| 电池研究论文（2 篇，主场景） | 214 | 87 | 52 | 566/566 | 正式支持范围 |
| CRISPR 研究论文（1 篇） | 72 | 14 | 33 | 180/180 | 流程可运行 |
| CRISPR 综述（1 篇） | 60 | 18 | 1 | 173/173 | 流程可运行 |

**跨领域抽检 4 条，全部不成立**，失败类型如下：

| 抽检项 | 判定 | 失败类型 |
|---|---|---|
| `specificity —supports→ 结论` | 不成立 | 证据句与被支撑的结论是同一句，循环 |
| `ChemiDoc —uses→ PCR` | 不成立 | 关系方向反转：仪器用于成像，不是"使用 PCR"的主体 |
| `gene —uses→ CRISPR` | 不成立 | 实体边界误切：`CRISPR gene editing systems` 被切成 `gene` |
| `AcrIIA4 —regulates→ protein` | 不成立 | 关系泛化：`inhibits` 写成 `regulates`，具体对象换成泛称 |

抽检中还发现 `IC50` 被化学式规则误收为材料，导致 `IC50 —has_metric→ IC50`；该缺陷已修（术语若已在登记表中，不再按化学式解析）。

**结论（收紧后）**：正式能力范围为化学、材料与电池研究论文；生物医学结果只证明"流程能在该文本上运行"，不证明实体边界、关系方向、文献归因与文体适配正确。其他学科尚未验证。
