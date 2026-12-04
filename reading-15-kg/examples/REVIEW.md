# Honest review of the bundled demo run

This is a self-critique of `examples/case_demo` (two CC BY papers on LiFePO4).
It exists because a graph that only advertises its strengths is not verifiable.
Every claim below can be checked against the committed output.

> The demo is a development fixture. It is **not** a result on an official
> evaluation case, and its numbers must never be presented as a score.

## What the run got right

- **Provenance is exact.** 677 references, all re-sliced and compared: 100 %.
  No quote was written by hand; truncation shrinks the span instead of appending
  "…", so equality survives.
- **Identity decisions are structural.** `LiFePO4` merges across the two papers
  as a material *class*; `LFP-20` (paper 1) and `LFP-30` (paper 2) stay as
  separate *sample* nodes, each with one `source_id`. No instance node spans two
  papers — enforced by the id scheme, then checked.
- **Rubric-relevant entity types are covered**: Researcher, Paper, Material,
  Sample, Method, Task, Metric, Claim.
- **Re-running is byte-identical** (`selfcheck` → `deterministic_graph: true`).

## What it got wrong, and why

| # | problem | example | cause | impact |
|---|---|---|---|---|
| 1 | relation recall is low | 9 `has_metric` edges from 74 metric mentions (about 75 % precision on a spot check) | `has_metric` needs a connective; a number-only fallback was added, trading precision for recall | queries about reported values are thinner than the papers allow |
| 2 | subject attachment is sometimes wrong | an edge whose subject is the generic `carbon` instead of the sample | nearest-compatible-argument heuristic, no dependency parse | a reviewer who opens that edge sees a true sentence but a weak subject |
| 3 | `instance_of` was over-produced (fixed) | 83 edges before the fix, 17 after | the link fired for every material in the sentence and repeated per paragraph | inflated edge count; now one edge per sample, nearest material only |
| 4 | no `contradicts` edge on this corpus | `contradicts` absent from `edges_by_type` | needs a shared metric, opposite polarity **and** a contrast cue; these two papers never disagree explicitly | reported honestly as `edge_types_missing: ["contradicts"]`, not fabricated |
| 5 | tables are under-used | capacity values that live only in a table cell are not captured | only captions are read; cell text is skipped | some numbers never enter the graph |
| 6 | formula noise survives at the edges | `CF2`, `CH3COO` appear as Material | chemically valid parse, but they are fragments of a larger species | minor precision loss in the material list |

## 人工抽检与固定回归集

引文校验只能证明"引文能重新定位"，不能证明"关系抽对了"。因此另做人工抽检，判定人不是写代码的一方。

**方法**：按关系类型分层抽样（每类 2 条，不足则全取）；每条提供整段原文，引文用「」标出；
判定三档：成立 / 不成立 / 存疑。判定只回答三问——原文里真的有这两个东西吗、说的是这个关系吗、
数值与条件对得上吗。

**口径**：两轮抽检的样本数量与具体样本不同，47% 和 75% 仅描述当轮样本的判定结果，
**不代表整体抽取准确率，也不用于计算性能提升**；抽检只覆盖关系，不构成对全部实体、
合并操作和查询答案的全面质量评估。

| 轮次 | 样本 | 成立 | 不成立 | 结果 |
|---|---|---|---|---|
| 第一轮（修复前） | 15 条 | 7 | 8 | 47% |
| 第二轮（修复后） | 8 条 | 6 | 2 | 75% |

**修复表述**：两条错误对应的规则已修改；相同样本复跑后未再生成这两条错误边，
该结果仅说明对应错误在当前样本中已消除，不代表其他样本不会出现同类错误。

## 抽检样本（判定时使用的原始记录）

第三轮样本仍在当前图中，出处与引文如下；前两轮的样本多数已在修复后被删除，此处保留边名与判定，便于对照 [方法与证据中的决定日志](../docs/EVIDENCE.md#决定日志) 的修复记录。

### 第二轮（8 条，当前图内）

| # | 边 | 出处 | 引文片段 | 判定 |
|---|---|---|---|---|
| 1 | `LiFePO4 —uses→ ball milling` | P1 p5 | To enhance the electronic conductivity of the inherently ins | 成立 |
| 2 | `LiFePO4 —uses→ co-precipitation` | P2 p17 | FP precursor particles were first prepared through a co-prec | 成立 |
| 3 | `lif —has_metric→ discharge capacity` | （已删除） | — | 不成立 |
| 4 | `LiFePO4 —has_metric→ capacity` | P1 p31 | The LFP obtained at pH 7 exhibits the highest initial capaci | 成立 |
| 5 | `calcination —supports→ 结论` | （已删除） | — | 不成立 |
| 6 | `Raman spectroscopy —supports→ 结论` | P2 p29 | The larger mass loss observed for LFP-30 indicates a higher  | 成立 |
| 7 | `lfp-30 —compares_with→ lfp-20` | P2 p29 | The slightly lower ID/IG ratio of LFP-30 suggests a modest i | 成立 |
| 8 | `[bmim][pf6]-modified lifepo4 —instance_of→ LiFePO4` | P2 p38 | [BMIM][PF6]-modified LiFePO4 | 成立 |

### 第一轮（已修复，样本多为删除项）

| 边 | 判定 | 处理后 |
|---|---|---|
| `carbon —uses→ thermogravimetric analysis` | 不成立 | 主语错，规则已修 |
| `carbon —has_metric→ capacity` | 不成立 | 复合材料已改为样品节点 |
| `LiFePO4 —compares_with→ PF6` | 不成立 | 方括号化学式不再单独成词 |
| `lfp-30 —outperforms→ LiFePO4` | 不成立 | outperforms 要求两侧都是样品 |
| `Raman —supports→ 结论` | 成立 | 保留 |
| `carbon —has_metric→ capacity（复合）` | 不成立 | 同名不同层级 |
| `FePO4 —has_metric→ yield` | 不成立 | 工艺指标不挂材料 |
| `improving cathode —instance_of→ 材料` | 不成立 | 样品名必须含编号或连字符 |
| `lfp-0 —instance_of→ LiFePO4` | 成立 | 保留 |
| `X-ray diffraction —supports→ 结论` | 成立 | 保留 |

## 固定回归集（对最终版本复跑）

把抽检与后续复核中出现过的边固化成一个检查集：人工判定为错的必须**不再出现**，判定为对的必须**仍然存在**。

| 期望 | 关系 | 主语 | 宾语 | 结果 |
|---|---|---|---|---|
| 应消失 | uses | carbon | thermogravimetric | 通过 |
| 应消失 | has_metric | carbon | capacity | 通过 |
| 应消失 | compares_with | LiFePO4 | PF6 | 通过 |
| 应消失 | outperforms | lfp-30 | LiFePO4 | 通过 |
| 应存在 | supports | Raman spectroscopy | （结论） | 通过 |
| 应存在 | uses | LiFePO4 | ball milling | 通过 |
| 应存在 | uses | LiFePO4 | co-precipitation | 通过 |
| 应消失 | has_metric | FePO4 | yield | 通过 |
| 应消失 | compares_with | lfp-30 | LiFePO4 | 通过 |
| 应存在 | compares_with | lfp-30 | lfp-20 | 通过 |
| 应存在 | supports | X-ray diffraction | （结论） | 通过 |
| 应消失 | instance_of | improving cathode | （结论） | 通过 |
| 应存在 | instance_of | lfp-0 | LiFePO4 | 通过 |
| 应消失 | has_metric | lif | discharge capacity | 通过 |
| 应存在 | has_metric | LiFePO4 | capacity | 通过 |
| 应消失 | supports | calcination | （结论） | 通过 |
| 应存在 | instance_of | [bmim][pf6]-modified lifepo4 | LiFePO4 | 通过 |

合计 **17/17 通过**。复跑命令：`python3 scripts/kg.py regress --graph <graph.json> --out <dir>`。

## 提交前干净环境核验发现的问题

按"不轻信 run 的自我报告"的原则，在干净目录依次跑 `run → validate → regress`，发现一处自相矛盾：

| 现象 | `run` 报告 658/658，单独跑 `validate` 只有 615/658（93.47%） |
|---|---|
| 原因 | 建图时会临时插入一个 `__metadata__` 段落（放标题与作者），但 `validate` 重新读取输入时没有这个段落，43 条元数据证据被判"找不到段落" |
| 影响 | "任何人都能重复这两条命令得到同样结果"这句话，在修复前**是假的** |
| 修复 | `validate` 在读取输入后补建同一个派生段落，两条命令看到完全相同的段落集合 |
| 复核 | `validate` → `ok: true, 572/572, 100%`；`regress` → 17/17 |

这条留在这里，是因为它说明：**自我报告的数字必须用另一条命令独立复算**，否则"100%"可能只是同一条代码路径的自我确认。

## 跨领域抽检（4 条，全部不成立）

在 CRISPR 研究论文与综述上抽样 4 条关系，判定人仍非写代码方：

| 抽检项 | 判定 | 失败类型 |
|---|---|---|
| `specificity —supports→ 结论` | 不成立 | 证据句就是结论本身，循环 |
| `ChemiDoc —uses→ PCR` | 不成立 | 方向反转：仪器用于成像，不是使用 PCR 的主体 |
| `gene —uses→ CRISPR` | 不成立 | 实体边界误切：`CRISPR gene editing systems` 被切成 `gene` |
| `AcrIIA4 —regulates→ protein` | 不成立 | 关系泛化：`inhibits` 写成 `regulates`，对象换成泛称 |

抽检同时发现一个新缺陷：`IC50` 同时被识别为材料与指标，产生 `IC50 —has_metric→ IC50`。
原因是化学式解析把 `I`+`C`+`50` 当成合法分子式；已修为"术语若已在登记表中，不再按化学式解析"。

**结论**：实体识别与证据回查可以跨领域运行，但实体边界、关系方向、关系类型与文体适配**不能**，
因此正式能力范围收窄为化学、材料与电池研究论文（见 [方法与证据中的决定日志](../docs/EVIDENCE.md#决定日志) D-013）。

## What this means for a reviewer

Rows 1 and 3 are the honest weak points: **recall is bounded by the cue lexicon,
and one relation type (`instance_of`) is deliberately over-eager.** Both are
visible in `coverage_report.json` and `edges.csv`, so they can be audited rather
than discovered by surprise.

Row 4 is the behaviour we want: when the corpus does not contain a contradiction,
the skill says so instead of inventing one.

## What would fix them

1. widen `has_metric` to accept a metric followed by a value within the same
   clause, without requiring the verb (recall ↑, precision risk ↑ — needs a
   sampled precision check first);
2. restrict `instance_of` to sample strings that literally contain the material
   form as a token, not a substring;
3. add table-cell text as a low-strength evidence channel, clearly labelled
   (`locator_kind: table_cell`).

None of these is implemented in the committed version. They are listed so the
next iteration has a concrete starting point, and so nobody mistakes the current
output for the ceiling.

## 第 3 轮人工判定（2026-12-02，分层抽样）

抽样：12 条已抽边（关系类型 × 证据强度分层）+ 6 条候选补边句 + 6 条随机对照；判定人为作者。

| 结果 | 数量 | 明细 |
|---|---|---|
| 已抽边成立 | 10 | uses 3、has_metric 3、supports 1、compares_with 1、instance_of 2 |
| 已抽边不成立 | 2 | A2 `characterization —uses→ calcination`（方向错）；A8 `purity —supports→ 结论`（循环支持） |
| 真实漏抽 | 2 | B1 `EDS —associated_with→ SEM`（仪器连接）；B2 `carbon —regulates→ electronic conductivity`（碳包覆提高电导率） |
| 候选句不成立 | 4 | B3 lif 误连、B4 PF6 前驱体、B5 主体错、B6 仅共现 |
| 随机对照不成立 | 6 | 全部无应补关系 |

**实体层面修正**：

- `PF6`（[BMIM][PF6] 的阴离子片段）不再生成材料节点——新增阴离子片段名单与括号/邻接边界规则。
- `LiF` **保留**：P2 S2P38 原文 "characteristic of LiF … formation of inorganic fluoride species"（XPS 688.5 eV）是真实物相；此前的错误是把它连到 LFP-7 上，该边已不存在。

**边界声明**：本轮样本参与了规则修正，因此表中 100% 只说明"这批已判边在修正后无错"，不代表泛化精度。

## 留出评估（2026-12-02，未参与修正的段落）

抽样：第 1 轮未判定的 78 个段落中，按关系类型 × 证据强度抽 10 条已抽边、6 条候选补边句、6 条对照句。
判定人：作者。规则在执行前已冻结（指纹见判定包），执行后不再按输出临时改规则。

| 指标 | 结果 |
|---|---|
| 规则候选语义正确率 | **7 / 10 = 70%** |
| 失败类型 | 元数据关系（A3）、循环支持（A7）、电极当材料（A9） |
| 对照句误补 | **0 / 6** |
| 真实漏抽 | **3 条**（B1 EDS 用于确认碳、B2 湿化学法制备前驱体、B3 沉淀法制备 nano-LFP） |
| 本轮实际补入 | **1 条**（B1；B2/B3 所需的 Method 节点不存在，按约定不临时造节点） |
| 全链路证据有效率 | 567 / 567 = 100% |

**三条失败对应的规则修正**（已进回归，gate 第 15 项）：

1. 合成元数据段落不得生成关系边（`authored_by` 除外）——A3 的 `uses` 不再出现。
2. 指标不得支持重述该指标的结论（方法豁免）——A7 的 `surface area → supports` 不再出现。
3. 电极实例不得直接 `instance_of` 泛化的电极材料类——A9 不再出现。

修正后同一批 10 条的候选集缩减为 7 条且全部成立。**这是同批修正后的结果，不是泛化精度**：
下一轮必须在**新的未判定段落**上重抽才能估计提升。

B2/B3 记录为"真实漏抽但本轮不可补"：方法节点（wet chemical method / precipitation method）
不在图中，补边接口不允许新建节点。
