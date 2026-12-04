# literature-knowledge-graph

## 中文速览

把一批论文变成可查询的知识图谱：**每个节点、每条边都能回到段落 ID + 原文片段**，而且引文由程序切片复核，不是模型写出来的。

```bash
python3 scripts/kg.py run --input examples/case_demo --out /tmp/kg-out
python3 scripts/kg.py selfcheck --out /tmp/kg-sc     # 7 项自检
```

- **不依赖大模型**：抽取阶段 0 次模型调用，同一输入两次运行结果字节一致。
- **类与实例分离**：`LiFePO4` 是共享的材料类；`LFP-20`、`LFP-30` 是各自论文的样品，永不合并。
- **不编造**：查不到、不可比、没有矛盾，全部写进 `unreported` 与 `undetermined`。
- **可回查**：示例图谱包含 316 个节点、144 条边。`provenance_report.json` 逐字复核引文，831/831 通过。`graph.json` 的 `merge_decisions` 记录双方证据及身份判据。

方法细节见 `docs/`（实体关系定义、证据规范、合并策略、查询指南、异常处理、鲁棒性测试）。

## 能力边界（2026-12-03 实测，务必先读）

关系抽取目前**不是通用能力**。真实数字如下：

| 验证轮 | 语料 | 金标准 | 严格语义召回 | 候选精度 |
|---|---|---|---|---|
| 第 3 轮（开发） | 8 段 | 74 行 | 16.2%（词面） | 9/20 |
| 第 4 轮（独立） | 8 段 | 57 行 | 3.5%（词面） | 3/10 |
| 第 5 轮（开发） | 8 段 | 125 行 | **36.0%**（人工严格） | 130/151 |
| 第 6 轮（独立） | 8 段 | 69 行 | **26.1%**（人工严格） | **44/48 = 91.7%** |

- **高精度、覆盖有限、证据可核验**：候选边大多成立，但金标准行覆盖不足。
- 词面匹配器会把**部分覆盖**计成完整覆盖（如只抽到一个样品值、漏掉对照值），因此严格召回以人工映射为准。
- `supports`、`compares_with`、`instance_of` 是主要缺口；抽取器目前对"材料—指标—条件"句式较稳，对综述/比较/证据句较弱。
- 证据重切片 100% 只证明定位准确，不等于关系语义正确。
- 因此：**当前版本优于原版，但不构成 80 分证据**；是否提交由作者决定。

---

A runnable, deterministic skill that turns a bundle of research papers into a
**queryable knowledge graph whose every node and edge carries a paragraph-level
quote**. Built for the Bohrium Product Arena "文献知识图谱构建" track, usable by
any agent that can run a shell command.

- Python 3.8+, standard library only, no network, no GPU.
- Two papers → graph in ~1–3 s.
- Deterministic: same input, byte-identical output.
- 100 % of quotes machine-verified against the source paragraph.

## Quick start

```bash
python3 scripts/kg.py run --input examples/case_demo --out /tmp/kg-out
```

Then open `graph.md` (one screen), `queries.json` (three executed queries with
evidence) and `provenance_report.json` (quote verification).

```bash
python3 scripts/kg.py selfcheck --out /tmp/kg-selfcheck   # 7 regression checks
```

## Why this design

| requirement in the brief | mechanism here |
|---|---|
| 抽得准 — entities really occur in the paper | gazetteer + validated chemical formulas + validated acronym expansions; mentions store surface form and offsets |
| 连得对 — relation type, direction and conditions match the text | cue-and-argument pairing inside one sentence, type compatibility decides direction, condition phrase carried on the edge |
| 对得齐 — aliases merged, distinct objects kept apart | two-tier identity: concept nodes merge with a recorded basis, instance nodes are paper-scoped by construction |
| 查得到、回得去 — queries work and every element is traceable | three executed queries + `provenance_report.json` re-slicing every quote |
| 增量更新 — new paper keeps existing ids | content-addressed node ids + `update_log.json` proving 0 renumbering |

## Output map

`result.json` is the scored artifact; everything else is supporting evidence.

```
result.json            case_id, status, summary, queries, evidence, uncertainty, change_log, contract fields
graph.json             nodes / edges / merges / kept_separate / policy / stats
nodes.jsonl edges.jsonl edges.csv graph.graphml graph.md
queries.json           executed queries with results, evidence, undetermined
provenance_report.json quotes checked vs verified, coverage, failures
coverage_report.json   entity and relation type coverage
discovery_report.json  input files and how each paper was identified
contract_report.json   output_contract fields mapped / unmapped
run.log                run trace
```

## Repository layout

```
SKILL.md                 what an agent reads first
README.md                this file
docs/EVIDENCE.md         extraction, attribution, merging, queries and failure handling
docs/acceptance.md             交付验收、示例覆盖诊断、对照基准与鲁棒性记录
docs/JUDGE_GUIDE.md      review guide and demo results
schema/*.json            machine-readable contracts for nodes, edges, results, queries
examples/case_demo/      real two-paper fixture (CC BY, DOIs in the manifest)
examples/EXAMPLE.md      minimal call and illustrative output
scripts/kg.py            CLI entry point
scripts/kgcore/          loader, extractor, aligner, query engine, validator
GITHUB_URL.txt           public repository link
```

## Scope and known limits

- Relation recall is bounded by an explicit cue lexicon; a relation stated without
  an in-sentence cue stays unasserted rather than guessed.
- Figure/table content is used only through captions; pixel data and
  supplementary files are out of scope.
- Sample identity comes from surface wording; a paper that silently renames a
  sample keeps it as a separate instance (conservative by design).
- The graph is built from the supplied text. It does not fetch the original PDF
  and never invents page numbers.

## Licence

MIT. The bundled demo papers are open access (CC BY); their DOIs, authors and
licences are recorded in `examples/case_demo/corpus-manifest.json`.

