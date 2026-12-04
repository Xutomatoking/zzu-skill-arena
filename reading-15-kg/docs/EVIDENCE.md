# 方法与证据

- [证据与归因](#evidence-model)
- [实体与关系](#ontology)
- [合并策略](#merge-policy)
- [查询](#query-guide)
- [异常处理](#failure-modes)
- [语义复核](#混合复核候选--语义复核--机器验收)
- [设计决定](#决定日志)

## Evidence model

The brief's hardest requirement is "每个节点和每条边都能回到论文的具体位置和原文
片段". This document defines how that is implemented and how a reviewer can check
it in ten seconds.

### The record

Every node source and every edge carries the same five fields:

```json
{
  "source_id": "P2",
  "paragraph_id": "S2P41",
  "char_start": 118,
  "char_end": 176,
  "quote": "the LFP-30 sample delivers a higher capacity than LFP-20"
}
```

The invariant is exactly one line of code:

```python
document[source_id].paragraphs[paragraph_id].text[char_start:char_end] == quote
```

`provenance_report.json` evaluates it for every reference and publishes
`checked`, `verified`, `failed`, `verified_pct` and up to 50 failures. On the
bundled demo case the report reads `831/831, 100.0%`.

### Why quotes cannot be hallucinated

Quotes are **sliced**, never generated:

1. The extractor finds a mention and records integer offsets into the paragraph.
2. The graph builder writes `quote = paragraph_text[start:end]`.
3. Nothing downstream rewrites a quote; truncation shrinks `char_end` so the
   slice stays exact instead of appending an ellipsis.
4. The validator re-slices and compares.

A model that adds a sentence by hand cannot pass step 4. That is the point.

### Location semantics

| locator | meaning | allowed? |
|---|---|---|
| `paragraph_id` | organizer's JATS paragraph id | yes — the only true location |
| `__metadata__` | title/authors paragraph derived from the manifest | yes, marked `pid_source: derived` |
| `p1..pN` | synthesised ids when the source has none | yes, and flagged in `limitations` |
| PDF page number | not present in the bundle | **never** — a self-made page is not an original page |

### Evidence strength

| value | rule | how a reviewer should read it |
|---|---|---|
| `direct` | both arguments and the cue inside one clause, gap ≤ 90 chars | safe to quote as a finding |
| `supported` | same sentence, wider gap | correct but read the sentence |
| `candidate` | reserved for the optional recall mode; never asserted, never counted | not a fact |

Cross-paper `contradicts` edges are `supported` and additionally carry
`counter_evidence` with its own `source_id`, `paragraph_id`, offsets and quote —
the validator checks both sides.

### Why attribution matters

Why it matters: "previous studies report 160 mAh g⁻¹" is **not** this paper's
measurement. Merging the two, or quoting the cited number as the paper's own
result, is one of the failure modes the brief explicitly penalises
("没有把共现、综述转述或推测当成直接证据").

### What is deliberately not treated as evidence

- two entities in the same paragraph but different sentences;
- an entity in the abstract and a value in the conclusion;
- the same method name in two papers (implies nothing about instruments);
- figure pixels, supplementary attachments, clinical or experimental raw data —
  the bundle does not contain them, so nothing is inferred from them;
- in-source conflicts that the authors themselves flag: these are preserved in
  `uncertainty`, not resolved by the pipeline.

### Reviewer's ten-second check

```bash
python3 scripts/kg.py validate --input examples/case_demo --out /tmp/kg-out
# {"ok": true, "quotes": {"checked": 582, "verified": 582, "verified_pct": 100.0}}
```

Then pick any `edge_id` from `edges.csv` and run
`python3 scripts/kg.py query --graph /tmp/kg-out/graph.json --out /tmp/kg-out`
with `{"kind": "evidence_for", "edge_id": "E:uses:..."}` to see the sentence the
edge came from.

### Attribution

Every edge carries `attribution` ∈ {`authors_own`, `cited_other`, `unknown`, `metadata`}
plus an `attribution_basis`:

| basis | meaning |
|---|---|
| `explicit_own` | the sentence says we / our / this work / here we |
| `explicit_citation` | the sentence says et al. / and co-workers / according to / has been reported |
| `previous_sentence_anaphora` | no cue here, but the previous sentence introduced other work and this one opens with "the resulting / they / such"; the inherited sentence is stored in `attribution_source` |
| `metadata` | authors and titles from the metadata paragraph |
| `reviewed_quote` | a review decision cites a locatable paragraph span for the attribution |
| `unresolved` | no usable attribution basis. The quote stays in the graph and the attribution gap is listed in `result.json#unreported` |

Inheritance stops at one sentence and never crosses a paragraph, and any own-voice cue cancels it.

## Ontology

Everything the graph can say is defined here. A node type or relation type that
is not in this file does not exist in the output.

### Node types

`scope` decides identity behaviour: **concept** nodes may merge across papers,
**instance** nodes never do (see [merge policy](#merge-policy)).

| type | prefix | scope | zh | accepted when | example canonical |
|---|---|---|---|---|---|
| `Researcher` | `RES` | concept | 研究者 | author of the paper (from metadata), or a cited author | `achraf sadid` |
| `Paper` | `PAPER` | concept | 论文 | one per source in the corpus manifest | `P1` |
| `Material` | `MAT` | concept | 材料 | gazetteer noun, or a formula that parses as real element symbols **with at least one stoichiometric digit** | `LiFePO4`, `carbon` |
| `Sample` | `SMP` | instance | 样品/实例 | sample code or qualified sample phrase (`LFP-30`, `pristine LFP`, `coated LFP`) | `lfp-30` |
| `Method` | `MTH` | concept | 方法 | characterisation/synthesis technique in the method registry | `X-ray diffraction` |
| `Task` | `TSK` | concept | 任务 | activity the paper performs (`synthesis`, `cycling test`) | `synthesis` |
| `Metric` | `MET` | concept | 指标 | measured quantity in the metric registry | `capacity retention` |
| `Claim` | `CLM` | instance | 结论 | a full sentence carrying a conclusion cue (`we show`, `indicating that`, `consistent with`, …) | the sentence itself |
| `Dataset` | `DAT` | instance | 数据集 | reserved; emitted only when the material names a dataset explicitly | — |

#### Deliberate rejections

| rejected string | why |
|---|---|
| `SI`, `CO`, `CV`, `OH` | parse as element sequences but carry no stoichiometry — they are abbreviations, not compounds |
| `the relative contributions of the constant current` | acronym expansion whose initials do not match `CC` |
| `ID/IG` | ratio, not a composite material (both sides ≤ 2 characters) |
| `FePO` | formula truncated by a previous normalisation bug; identity requires the full stoichiometry `FePO4` |

An entity mention also stores `surface` (exact text), `char_start`, `char_end`,
`paragraph_id`, `section`. The same node keeps up to eight `sources` entries, one
per distinct mention.

### Relation types

Direction is always `subject -> object` as written in `edges.jsonl`.

| type | zh | subject types | object types | accepted cue (must sit between the two arguments, same sentence) | example |
|---|---|---|---|---|---|
| `uses` | 使用 | Sample, Material, Task | Method | `using`, `by`, `via`, `through`, `characterized by`, `prepared by` | `LFP -> X-ray diffraction` |
| `has_metric` | 指标取值 | Sample, Material, Task | Metric | `exhibited`, `showed`, `delivered`, `achieved`, `reached`, `retained`, **plus a number+unit in the sentence** | `LFP -> capacity` |
| `outperforms` | 优于 | Sample, Material | Sample, Material | `higher than`, `better than`, `outperform`, `superior to`, or a comparative word within 40 chars of `than` | `lfp-30 -> lfp-20` |
| `compares_with` | 比较 | Sample, Material | Sample, Material | `compared with/to`, `versus`, `vs.`, `relative to` | `lfp-30 -> LiFePO4` |
| `supports` | 支持 | Metric, Method | Claim | `indicating`, `suggesting`, `confirming`, `consistent with`, `attributed to` | `capacity -> <claim>` |
| `contradicts` | 矛盾 | Claim | Claim | cross-paper only: shared metric, opposite polarity, contrast cue in at least one claim | see [evidence strength](#evidence-strength) |
| `instance_of` | 实例属于 | Sample | Material | the sample's own wording contains the material form | `lfp-30 -> LiFePO4` |
| `associated_with` | 相关 | Sample, Material, Metric, Task | 同左（对称） | `was associated with`, `correlated with` | `gene X -> outcome Y` |
| `regulates` | 调控 | Sample, Material, Method | Sample, Material, Metric | `regulates`, `upregulates`, `inhibits`, `activates`, `knockdown of` | `protein X -> gene Y` |
| `interacts_with` | 相互作用 | Sample, Material | Sample, Material | `interacts with`, `binds to`, `targets` | `protein A -> protein B` |

| `authored_by` | 撰写 | Researcher | Paper | metadata paragraph | `achraf sadid -> P2` |

**领域线索包**：电池、生物医学、通用三套。路由按标记词命中数自动选择（阈值 3），只影响**加入哪套线索**，不改变任何证据规则。当前状态记录在 `result.json` 的 `domain` 字段；命中不足时 `low_confidence: true`，提示"本领域支持有限"，但不删边、不降标准。

#### Edge attributes

| field | meaning |
|---|---|
| `evidence_strength` | `direct` (arguments ≤ 90 chars apart), `supported` (same sentence, wider), `candidate` (reserved; never asserted) |
| `attribution`, `attribution_basis` | see [attribution](#attribution) |
| `polarity` | `positive` / `negative`, from the comparative wording between the arguments |
| `condition` | explicit test condition phrase in the sentence (`at 1C`, `under 0 °C`), else `null` |
| `confidence` | cue weight × distance factor; used for ranking, not for filtering |
| `derivation` | present on derived edges (`cross_paper_polarity_conflict`) |
| `counter_evidence` | second quotation, present only on cross-paper `contradicts` |

### Rules that are not negotiable

1. No cue inside the same sentence → no edge. Co-occurrence is not evidence.
2. `cited_other` edges never count as the paper's own finding.
3. A relation between two identical canonical nodes is dropped (self-loop).
4. One subject per `(relation, object, paragraph)`: the most specific type wins,
   `Sample` before `Material` before `Task`.
5. Values are never summed, averaged or transferred between papers.

## Merge policy

"对得齐" is the criterion most systems fail, because it has two opposite failure
modes that look identical from the output: duplicate nodes (under-merging) and
wrongly fused nodes (over-merging). This skill makes the decision structural
instead of discretionary.

### Two tiers of identity

| tier | node types | may merge across papers? | why |
|---|---|---|---|
| **concept** | Method, Metric, Material, Task, Paper, Researcher | yes, with a recorded basis | the scientific notion is genuinely shared |
| **instance** | Sample, Claim, Dataset | never | the object, specimen, dataset or assertion is local to one paper |

The tier is encoded in `ENTITY_TYPES[type]["scope"]`. The node id for an instance
type is computed from `(canonical, source_id)`, so two papers writing `sample S1`
**cannot** collide even if the extractor is naive. The safety is structural, not
a heuristic.

### Merge bases (why two mentions became one node)

| `basis` | when | recorded detail |
|---|---|---|
| `acronym_expansion` | short and long form co-occur and the initials match: `LiFePO4 (LFP)` | both surface forms |
| `formula_identity` | same stoichiometry after normalisation (`LiFePO₄` → `LiFePO4`) | normalised string |
| `controlled_vocabulary` | both forms hit the same registry entry (`EIS` / `electrochemical impedance spectroscopy`) | registry canonical |
| `exact_match` | identical canonical after case folding | the string |

Every merge is a row in `graph.json#merges` with `node_id`, `type`,
`surface_forms`, `source_ids`, `basis` and up to three evidence records. Nothing
merges silently.

### Non-merge rules (why two look-alike mentions stayed apart)

| `rule` | situation | recorded detail |
|---|---|---|
| `INSTANCE_ISOLATION` | identical surface, instance type, different papers | both source ids |
| `CLASS_VS_INSTANCE` | shared material class but per-paper sample codes | `per_paper_instances` map |
| `ACRONYM_COLLISION` | one abbreviation expands to two different concepts | both canonicals + node ids |

`kept_separate` in `graph.json` and `result.json.merge_decisions` expose these,
and the second query (`material_identity`) returns them as `do_not_merge`.

### Worked example (bundled demo)

- `LiFePO4` appears in both papers → **one** Material node, `basis:
  controlled_vocabulary` (registry maps `LFP` and `LiFePO4` to the same entry).
- `LFP-20` (paper 1) and `LFP-30` (paper 2) → **two** Sample nodes, each with one
  `source_id`, linked to the class by `instance_of`.
- A third record of type `class_vs_instance` states: the class is shared, the
  specimens are not, so capacities must not be pooled.

That last record is the answer to the brief's warning that "相同通用方法/材料术语
不代表两篇使用了相同物理样品".

### Identifier scheme

```
MAT:lifepo4           MAT:carbon            MTH:x-ray-diffraction
SMP:lfp-30-<hash>     CLM:<sentence slug>   PAPER:P1
```

Node ids are content-addressed (`PREFIX:slug`), therefore:

- adding a paper never renumbers an existing node;
- re-running produces identical ids;
- the same canonical string always lands on the same id.

`diff` proves it on real files:

```bash
python3 scripts/kg.py diff --before old/graph.json --after new/graph.json --out /tmp/x
# {"summary": {"nodes_stable": 94, "nodes_added": 85, "renumbered": 0}, "ok": true}
```

### What the policy refuses to do

- refuse to merge two samples just because the sample names look similar;
- refuse to merge two claims just because they mention the same metric;
- refuse to merge a `cited_claim` with the paper's own finding;
- refuse to reconcile conflicting numbers by averaging or picking one.

Conflicts are surfaced, not resolved. Resolution needs a human or new evidence.

## Query guide

The brief asks for "至少 3 个真实查询，展示结果子图、支撑证据以及无法确定的关系".
The skill ships three queries that only a correctly aligned cross-paper graph can
answer, and they run automatically on every `run`.

### Evidence policy: direct by default

Weak edges (`evidence_strength: supported`) stay in the graph and in every export,
but **default answers use `direct` evidence only**. Each result reports the policy:

```json
"evidence_policy": {
  "default": "direct_only",
  "include_supported": false,
  "supported_edges_in_graph": 11,
  "note": "supported edges stay in the graph and in exports; they are excluded from default answers"
}
```

To include them on purpose: `python3 scripts/kg.py query --include-supported`.
This keeps a weak edge auditable without letting it answer a question by default.

### Built-in queries

| id | kind | question | why it is a real test of the graph |
|---|---|---|---|
| Q1 | `shared_methods` | 两篇论文共享哪些方法，各自证据在哪？ | needs method nodes merged across papers *and* per-paper evidence |
| Q2 | `material_identity` | 两篇论文中的材料是否同一对象，能否合并？ | needs the concept/instance split, otherwise everything collapses |
| Q3 | `comparable_claims` | 两篇各自报告了哪些可并列的测量值？样品和条件能否支持直接比较？ | needs each measurement's original metric, sample, condition, and quote |

Each result has the same envelope:

```json
{
  "query_id": "Q1",
  "kind": "shared_methods",
  "question": "…",
  "question_en": "…",
  "executed": true,
  "result": { "n_shared_methods": 9, "shared_methods": [ … ] },
  "evidence": [ {"source_id": "P1", "paragraph_id": "p20", "quote": "XRD"} ],
  "undetermined": [],
  "limitations": ["shared method vocabulary is not evidence that the two papers used identical instruments"]
}
```

`executed: true` means the query ran against the graph and the numbers come from
it. A query that cannot be answered returns `executed: true` with
`undetermined: [{reason}]` — never a guessed answer.

### What the demo case actually returns

- Q1 → 13 shared methods, each with one evidence record per paper and a merge
  basis in `graph.json#merge_decisions`.
- Q2 → 15 shared material classes; per-paper instance lists; `do_not_merge`
  populated with the class-vs-instance and collision records.
- Q3 → P1 reports 168 mAh g−1 at C/10 for its pH 7 LFP sample (S1P31). P2 reports
  approximately 160 mAh g−1 at 0.1C for LFP-30 (S2P50). The query includes both
  metric labels and citations. A performance ranking remains undetermined.

### Custom queries

Write a JSON list and pass `--query-file`:

```json
[
  {"id": "Q4", "kind": "entity", "text": "LiFePO4",
   "question": "LiFePO4 在两篇论文中分别出现在哪里？"},
  {"id": "Q5", "kind": "neighbors", "node_id": "MAT:lifepo4",
   "question": "与 LiFePO4 直接相连的关系有哪些？"},
  {"id": "Q6", "kind": "evidence_for", "edge_id": "E:uses:1a2b3c4d",
   "question": "这条关系的原文证据是什么？"}
]
```

Supported kinds: `shared_methods`, `material_identity`, `comparable_claims`,
`entity`, `neighbors`, `evidence_for`. An unsupported kind returns
`executed: false` plus the list of valid kinds, so a caller can recover.

### Answering the case's own questions

Cases usually add their own questions in `task.md` or `case.json`. Do not force
them into a query kind. The flow is:

1. run the pipeline, open `graph.md` and `queries.json`;
2. for each case question, locate the relevant nodes/edges and copy their
   `source_id` + `paragraph_id` + `quote`;
3. write `answer.md` with one section per question and an inline citation after
   each claim;
4. if the graph does not contain the fact, write "材料未报告/无法判断" and point
   to `coverage_report.json`.

That keeps the narrative honest and the evidence machine-checkable.

### Query cost

All queries are pure in-memory graph traversals over a list of dicts; the whole
three-query set runs in milliseconds and costs zero model requests — which is the
main reason the skill fits a 64-request / 900-second budget.

## Failure modes

Every row is a real input problem plus what the skill does instead of crashing or
inventing. `status` is always written; the process still exits 0 so a harness can
collect a partial deliverable.

| # | situation | detection | behaviour | what the reviewer sees |
|---|---|---|---|---|
| 1 | no parseable material at all | `discover()` returns zero documents | `status: failed`, error text, no graph | `result.json.error`, `discovery_report.json.files` |
| 2 | only one paper in the bundle | `n_documents == 1` | graph built normally | cross-paper queries return `undetermined: cross-paper answer unavailable`, `summary.n_documents: 1` |
| 3 | paragraphs without ids | `has_explicit_pids: false` | deterministic `p1..pN` | `limitations` names it, `pid_source: synthetic` |
| 4 | JATS with a broken namespace / unbound prefix | XML parse error | default namespace stripped, retry; on failure the file is skipped with a warning | `warnings[]` entry, other sources still processed |
| 5 | PDF with no extractable text | text extraction unavailable | record missing text in discovery warnings | `limitations` if other material is usable |
| 6 | duplicate views of the same paper (index + full JSON) | ≥60 % paragraph-hash overlap | merged, explicit ids preferred over synthetic | `warnings: merged duplicate view of P2` |
| 7 | root DOI/title belongs to paper 1 only | metadata provenance tracked | applied to the first document only, never to paper 2 | `discovery_report.documents[].doi` differs per paper |
| 8 | acronym expanded two different ways | same short form, different canonicals | both nodes kept | `kept_separate` with `rule: ACRONYM_COLLISION` |
| 9 | two papers use the same sample label | instance scope in the id | two nodes, one source each | `kept_separate` with `rule: INSTANCE_ISOLATION` |
| 10 | shared material class, different specimens | class + instance nodes | class merges, instances stay separate | `kept_separate` with `rule: CLASS_VS_INSTANCE` |
| 11 | sentence has entities but no relation cue | cue regex misses | no edge | `coverage.edge_types_missing` names the gap |
| 12 | relation cue present, arguments missing/ambiguous | type compatibility fails | no edge, no guess | `undetermined` in the relevant query |
| 13 | metric appears without a number | `has_metric` needs a number+unit | no `has_metric` edge | `coverage.edge_types_missing: has_metric` |
| 14 | query returns nothing | empty traversal | `executed: true`, empty result, reason recorded | `undetermined: [{reason: "no node matched"}]` |
| 15 | quote fails re-slicing (bug or hand edit) | validator compares strings | `status: partial`, failure listed | `provenance_report.failures[]` |
| 16 | output_contract field the skill cannot map | synonym table miss | field contains a labelled fallback payload | `contract_report.fallback` |
| 17 | output directory not writable | `OSError` | run aborts, nothing fabricated | stderr + non-zero exit for that call only |
| 18 | non-ASCII console (Windows cp936) | mojibake in stdout | `stdout` forced to UTF-8; files always UTF-8 | readable digest, readable JSON |

### Escalation rule

A run succeeds when it produces the core graph and required queries with
verifiable quotes. Weak evidence, unresolved attribution, and explicitly missing
query evidence go into `limitations`. An invalid quote, broken graph reference,
or missing required query output makes the run `partial`. A run with no
parseable documents or no nodes is `failed`.

### Recovering

```bash
python3 scripts/kg.py doctor --input /input      # what was actually detected
python3 scripts/kg.py validate --input /input --out /app/output
python3 scripts/kg.py selfcheck --out /tmp/sc    # regression against the demo case
```

### Known boundary (2026-12-03)

Relation extraction is **not general** at this revision. Measured on two frozen
human gold sets:

| Set | Rows | Recall | Candidate precision |
|---|---|---|---|
| Round 3 (development) | 74 | 12/74 = 16.2% | 9/20 (raw) |
| Round 4 (independent) | 57 | 2/57 = **3.5%** | **3/10 = 30%** |

- A 100% quote re-slice proves *location*, not *semantics*; round 4 had three
  correct locations bound to the wrong subject or aspect.
- `regulates` (20 rows) and `supports` (12 rows) in the independent set produced
  **no** correct edges; the extractor currently only handles "material — metric —
  condition" phrasing.
- Improvement over the original `kg-skill-v2` (12/74 vs 0/74 on the same set) is
  real but **not evidence of an 80-point submission**.

## 混合复核：候选 → 语义复核 → 机器验收

这一层是给"使用增益"和"创新"两项评分的：规则负责**找得到、定位准**，Agent 负责**判得对**，
程序负责**拒绝任何没有原文支撑的修改**。

### 三条铁律

1. **Agent 只能改，不能造。** 所有修改必须指向图中已存在的边或节点，并且附带原文切片。
2. **机器验收优先于 Agent 判断。** 引文不能逐字重切、来源与段落对不上、修改类型不在白名单，一律拒绝并记录。
3. **报告必须可复现。** `semantic_review_report.json` 记录每条修改的接受/拒绝与理由；同一输入两次运行结果一致。

### 流程

```
规则脚本 → candidates.json（节点/边 + 精确证据）
        → Agent 审阅（每例 8–12 次调用，只读候选，不读全文）
        → corrections.json（Agent 提交的修改建议）
        → kg.py review（逐条机器验收）
        → graph.reviewed.json + semantic_review_report.json
        → kg.py validate / regress（重新切片、全量回归）
```

### corrections.json 格式

```json
{
  "reviewer": "agent",
  "case_id": "case-demo-lfp",
  "decisions": [
    {
      "edge_id": "E:uses:1a2b3c4d",
      "action": "drop",
      "reason": "宾语是仪器，不是方法",
      "source_id": "P1",
      "paragraph_id": "S1P12",
      "quote": "visualized using a ChemiDoc Imaging System"
    },
    {
      "edge_id": "E:has_metric:9f8e7d6c",
      "action": "swap",
      "reason": "lower than 方向反了",
      "source_id": "P1",
      "paragraph_id": "S1P30",
      "quote": "LFP-20 showed lower capacity than LFP-30"
    }
  ]
}
```

`attribute` 只接受 {authors_own, cited_other, unknown, metadata}，非法值按 `attribution_not_allowed` 拒绝。

允许的 `action`：

| action | 含义 | 机器验收条件 |
|---|---|---|
| `drop` | 删除该边 | 边存在；引文能在该段逐字重切 |
| `retype` | 改关系类型 | 边存在；新类型在 schema 枚举内；引文可重切 |
| `swap` | 交换主客体（方向修正） | 边存在；关系类型允许换向；引文可重切 |
| `keep` | 明确保留（用于记录"我审过，不改"） | 边存在 |

**被拒绝的修改不会改变图**，只在报告里留痕。拒绝原因分四类：
`edge_not_found` / `quote_not_found` / `type_not_allowed` / `action_unknown`。

#### 受限 `add`（只连现有节点）

`add` **不能新建节点**，只能给图中已有的两个节点补一条边。调用方只提供：
关系类型、两个节点标识、`source_id` / `paragraph_id`；引文由程序切片，**不接受手写**。

可选 `hint`（必须是段落中逐字存在的句子）与 `subject_start` / `object_start`
（偏移处必须确实是该字符串）。表面形式在句中多次出现又没给偏移时，按
`ambiguous_span` 拒绝——唯一确定位置是调用方的责任，不是工具的猜测。

| 拒绝原因 | 触发条件 |
|---|---|
| `source_not_found` | 段落不存在，或 hint 不是段落的逐字子串 |
| `subject_not_found` / `object_not_found` | 节点不存在，或表面形式不在该段，或偏移与字符串不符 |
| `cross_sentence` | 主客体不在同一句 |
| `type_incompatible` | 关系类型不在 schema，或主客体类型不满足约束 |
| `self_loop` | 主语等于宾语 |
| `duplicate_edge` | 同类型、同主客体已存在 |
| `ambiguous_span` | 表面形式在允许范围内出现多次且未给偏移 |

成功新增的边带 `origin: "agent_add"` 和复核理由，便于单独抽检与回退；
新增后仍可继续 `drop/retype/swap/keep`。


### 报告字段

```json
{
  "case_id": "...",
  "reviewed_at": "...",
  "n_decisions": 12,
  "applied": 7,
  "rejected": 5,
  "decisions": [{"edge_id": "...", "action": "drop", "status": "applied", "reason": "..."}],
  "graph_before": {"nodes": 214, "edges": 87},
  "graph_after": {"nodes": 214, "edges": 81},
  "machine_checks": {"quotes_reverified": 612, "quotes_failed": 0}
}
```

### 调用预算

每例 8–12 次：1 次读候选摘要，3–6 次分批审边（每批 20 条），1 次补漏，1 次生成 corrections。
**不读全文**，只读候选里的引文片断。

### 消融（用于"创新证据"）

同一案例跑三种配置，并列记录：

| 配置 | 说明 |
|---|---|
| A 规则-only | 不做语义复核 |
| B 规则+复核 | 上面这条链路 |
| C 人工抽检 | 8 条抽样判定，作为上界参考 |

比较：保留边数、抽检成立率、被拒修改数、耗时、模型调用数。
**不虚构基础 Agent 的结果**——平台自己会做那个对照，我们只提供可复现的 A/B。

## 决定日志

这份文件记录**每一个影响作品的判断**：谁定的、为什么、影响了什么。
它有两个用途：一是让作者身份可追溯，二是让评审看到方法论而不是结果堆砌。

规则：
- 「拍板人」写的是做决定的人，不是写代码的人。
- 每条决定必须能回答"如果不这么做会怎样"。
- 被推翻的决定不删除，标记为「已推翻」并写原因。

---

### D-001 实体分两层：类 / 实例

- **日期**：2026-11-30
- **拍板人**：待确认（候选：作者）
- **决定**：材料、方法、指标、任务属于"类"，可跨论文合并；样品、结论、数据集属于"实例"，永远按论文隔离。
- **理由**：题目明确警告"相同通用材料术语不代表两篇用了同一物理样品"。压成一层会把两篇的数值并成一个结论。
- **不这么做**：`LiFePO4` 只有一个节点，两篇的容量被当成同一个对象的结果 → 正确性失分。
- **验证**：`graph.json` 里 `kept_separate` 含 `rule: CLASS_VS_INSTANCE`；`selfcheck` 的 `instance_isolation` 通过。

### D-002 关系必须有同句线索，否则不连

- **日期**：2026-11-30
- **拍板人**：待确认
- **决定**：两个实体和连接词必须在同一句；缺一条就不建边。
- **理由**：共现不是证据。题目点名"没有把共现、综述转述或推测当成直接证据"。
- **不这么做**：边数会翻几倍，但抽查时会被评委抓到假边 → 正确性失分。
- **验证**：`edges.csv` 里每条边都有 `cue` 和 `quote`；抽查 10 条能对上原文。

### D-003 引文只切不写

- **日期**：2026-11-30
- **拍板人**：待确认
- **决定**：每个节点/边的 `quote` 由程序从段落里切片得到，禁止手写；校验器重新切片比对。
- **理由**：模型写的引用"看起来对"，但可能不存在。可复核性只有一种实现方式：能被程序复现。
- **不这么做**：证据变成"看起来像"，评委十秒抽查就可能推翻。
- **验证**：`provenance_report.json` → `671/671, 100.0%`。

### D-004 增加数值兜底规则（4 条 → 13 条 measures）

- **日期**：2026-11-30
- **拍板人**：待确认（有精度代价，需作者同意）
- **决定**：指标与对象之间没有连接词时，若"句中有数值 + 两者相邻"也算一条 `measures`，但证据强度降为 `supported`。
- **理由**：实测 80 个含指标与对象的句子里，62 个没有任何连接词，召回太低会让查询答不出东西。
- **代价**：抽查 13 条，约 3–4 条偏弱（把"碳含量增加"当成碳的容量）。
- **验证**：`measures` 从 4 条增至 13 条；`edges.csv` 可逐条抽查。
- **待办**：加"数值必须带单位"的闸门，把精度提回 85% 以上。

### D-005 提交策略：三次机会，先验格式再冲分

- **日期**：2026-11-30
- **拍板人**：待确认（属于作者决定）
- **决定**：第 1 次提交用于验证格式与加载（目标 12/2），第 2 次交改进版，第 3 次交定稿。
- **理由**：格式错误等于 0 分，而分数取三次最高，所以"早交一版验格式"的成本只是消耗一次机会。
- **不这么做**：可能在最后一天才发现提交格式不对，没有补救时间。
- **验证**：第 1 次提交后能拿到分数、且平台无格式报错。

### D-006 由作者判定驱动的四条抽取修正

- **日期**：2026-12-01
- **拍板人**：作者（人工判定 5 条边：1错、2错、3错、4错、5对）
- **决定**：按作者归纳的四类错误模式修改抽取规则。
- **四条模式与修法**：

| 错误模式 | 作者的原话 | 代码修法 |
|---|---|---|
| 关系主语/方向反 + 实体混淆 | 碳含量≠碳；主语错 | 材料名词后跟 content/loading/ratio 时丢弃该提及 |
| 实体截断 + 动词错 + 数值丢失 | `Si@N-doped carbon` → `carbon` | 向左吸收含 `-` 或 `@` 的复合修饰语 |
| 实体截断 + 比较对象错 | `[BMIM][PF6]` → `PF6` | 前面是 `[` 的化学式不再当作材料 |
| 比较对象错 + 关系过度概括 | `than LFP-20` ≠ `LiFePO4`；更高≠优于 | `outperforms` 要求两个样品 + 句中有性能指标；`compares_with` 至少一方是样品 |

- **不这么做**：这四类边会留在图里，评委抽查 5 条能抓到 4 条错的。
- **代价**：边数从 77 降到 68，`outperforms` 在该语料上降为 0——因为这两篇论文的比较都是"性质比较"而非"性能优劣"，空缺如实报在 `coverage.edge_types_missing`。
- **验证**：`selfcheck` 7/7；四种输入布局仍全过；引文 603/603。

### D-007 关系 `measures` 改名为 `has_metric`

- **日期**：2026-12-01
- **拍板人**：作者（A/B/C 三选一，选 B）
- **决定**：把关系名 `measures` 改为 `has_metric`，语义为"该主语在此指标上有取值"，主语是**被描述对象**而不是**执行测量的主体**。
- **理由**：作者在判定第 3、4 条边时指出"碳没有执行测量""产率不是 FePO4 测得的"。问题不在抽取，在命名——名字让人误读成"谁测量谁"。
- **备选与代价**：
  - A 保留 `measures`，仅在文档里定义 → 零改动，但语义仍然别扭；
  - **B 改名 `has_metric`（采纳）** → 改 schema/查询/文档，约 40 分钟；
  - C 拆成 `measures` + `has_metric` 两种 → 最精确，但类型翻倍、出错面变大。
- **顺带修掉的两处**：工艺指标（产率/转化率/选择性/纯度）只允许挂 Task/Method，不再挂材料。
- **验证**：`edges_by_type` 里出现 `has_metric: 9`；`selfcheck` 7/7；引文 619/619。

### D-008 词表扩展到多领域，并冻结

- **日期**：2026-12-01
- **拍板人**：作者（选 A+B：扩低歧义词表 + 输出未识别清单）
- **决定**：加入生物/医学/材料/物理的低歧义术语（PCR、CRISPR、抗体、细胞系、催化剂、量子点等约 60 条），并放宽结论线索词（we review / this study / here we）。
- **理由**：跨领域测试发现 CRISPR 论文只能抽出 32 个节点、0 条结论——词表过度偏向电池化学，官方案例若是别的学科会严重失分。
- **结果**：
  - CRISPR 研究论文：63 节点、11 边、33 条结论、引文 123/123；
  - CRISPR 综述：53 节点、9 边、1 条结论（综述本身只转述他人实验）；
  - 电池样例：212 节点、62 边，未被污染。
- **代价**：关系密度仍依赖领域线索词；生物医学的比较/使用关系明显偏少，如实报在 `coverage.edge_types_missing`。
- **冻结**：词表自此不再扩，避免无限调参。

### D-009 跨领域：主攻研究论文，如实报缺，做轻量领域自适应

- **日期**：2026-12-01
- **拍板人**：作者（五问全答）
- **决定与理由（原文要点）**：
  1. **重点做研究论文**：研究论文是主要得分来源；综述只有单篇样本，无法区分领域差异与文体差异，不为综述单独建流程，只保留兼容与异常提示。
  2. **关系稀疏如实报缺**：证据可信是最稳定优势；放宽标准造假边会同时损害准确率与信任。可以增加有依据的候选召回，但不能降低验收标准。
  3. **做领域自适应**：仅电池/生物医学/通用三套线索，简单透明路由 + 低置信度回退，不训练分类器；上线前必须同集 A/B 验证，有回退立即撤销。
  4. **加领域适配度自检**：只输出非阻断警告与命中率，不自动删边、不自动切换低精度规则。
  5. **词表冻结在 60 条**：继续扩会引入 affect/involve/link 这类低特异性词；领域线索放独立配置，每条需正例、反例与验证记录。
- **实施结果**：
  - 路由生效：电池样例命中 battery 254 / biomed 10，判定 battery；CRISPR 论文命中 biomed 159，判定 biomed。
  - 电池主场景**零回退**：212 节点 / 62 边 / 646 引文，与改前完全一致。
  - CRISPR 论文仍 11 条边——**瓶颈不在线索词，在实体识别**：255 句里仅 12 句含生物医学线索，其中只有 2 句同时出现两个已识别实体（TpCas1、TpHU 这类型号抽不出来）。
  - `result.json` 已输出 `domain` 字段（含命中率与 `low_confidence`）。
- **新暴露的问题**：生物医学的基因/蛋白专名（`TpCas1`、`TpHU`、`p53`）不在词表内 → 实体密度低 → 关系自然少。是否为此增加"编号型专名"识别，需要作者另拍板。

### D-010 编号型专名识别（保守方案 C）

- **日期**：2026-12-01
- **拍板人**：作者（三选一，选 C）
- **决定**：只收"全文出现 ≥3 次、且不在词表与停用表里"的编号型专名（`TpCas1`、`BRCA1`、`ECcas1`），不算通用扩词，不进通用词表。
- **理由**：生物医学案例的瓶颈是实体密度（255 句里仅 2 句同时出现两个已识别实体），不是线索词；不解决实体，领域自适应没有落点。
- **A/B 结果**：
  - CRISPR 论文：72 节点 / 14 边 / 引文 180/180（改前 63 / 11 / 123）；
  - 电池样例：203 节点 / 63 边 / 引文 658/658（改前 212 / 62 / 646）。
- **代价（如实记录）**：电池场景新增 1 条弱边 `lif —has_metric→ discharge capacity`，来自"容量随碳含量增加"的趋势句；同类弱边仍在 `REVIEW.md` 的已知问题里。
- **验证**：`selfcheck` 7/7；四种输入布局 4/4。

### D-011 精度优先，不放宽召回；弱证据边保留但默认不进答案

- **日期**：2026-12-01
- **拍板人**：作者（C 块四项：A / A / A / A）
- **决定与理由**：
  1. **保精度（A）**：维持现有阈值，不放宽召回。作者指出我的论证需要修正——75% 只是第二轮小样本抽检结果，不是整体精度；100% 只是引文重定位；17/17 只覆盖已知回归项。放宽也不必然退回 47%，真正理由是：新增边的预期收益不足以抵消假边污染查询与审计信誉的风险。
  2. **`outperforms` 保持严格、允许为 0（A）**：不为凑类型覆盖率制造该关系；只有原文明确给出两个可比样品、同一性能指标、清晰优劣方向时才新增，不能仅凭"更高/更好"触发。
  3. **文档语言（A）**：叙述性内容约 80% 中文、20% 英文；英文只保留文件名、代码、字段、命令、原始引文与必要术语，不为凑比例翻译原文证据。
  4. **弱证据边（A）**：保留 `supported` 并标注，但**默认查询只用 `direct`**，`supported` 需 `--include-supported` 主动开启，并单独统计。
- **实施**：`queries.json` 新增 `evidence_policy` 字段（`direct_only`、`supported_edges_in_graph`）；`kg.py query --include-supported` 可纳入弱证据。示例中图内 11 条 `supported` 不进默认答案，第三条查询证据由 3 条变为 5 条（开启后）。
- **不这么做**：删除弱证据会丢掉真实关系；不隔离则使用者会把弱证据当直接证据。

### D-012 技术文档不翻译，保留"执行用英文、评委用中文"的分工

- **日期**：2026-12-02
- **拍板人**：作者（A：保持现状并冻结语言）
- **决定**：`ONTOLOGY`、`EVIDENCE`、`MERGE_POLICY`、`QUERY_GUIDE`、`FAILURE_MODES` 保持英文；JUDGE_GUIDE 保持中文，并确保其术语、文件名、命令准确指向英文原文。
- **理由（作者原话要点）**：全量翻译约 2 小时，还会产生术语误译、中英版本漂移与重复维护；翻译不增加抽取精度、召回或证据可信度，赛前改动反而可能造成文档与代码不一致。此前"80% 中文"只针对评委阅读材料，不机械套用到整个仓库。
- **配套动作**：核对阅读包中 12 处文件引用，10 处直接存在；`graph.json`、`edges.csv` 为运行产物，已在包内注明"未随仓库提交，执行命令后生成"。
- **不这么做**：评委若深读三篇方法文档，需要英文阅读能力——接受这个代价，换零漂移风险。

### D-013 收窄能力声明：专精化学/材料/电池研究论文

- **日期**：2026-12-02
- **拍板人**：作者（D 块结论）
- **决定**：正式版本**只对化学、材料、电池领域的研究论文**声明能力；生物医学只保留为实验性鲁棒性测试，不纳入正式能力声明；不扩人文社科。
- **依据（作者归因）**：跨领域抽检 4 条全部不成立，且失败类型不是"信息密度低"，而是：
  1. **实体边界误切**：`CRISPR gene editing systems` 被切成 `gene`，产生 `gene —uses→ CRISPR`；
  2. **关系方向反转**：原文是 PCR 产物"visualized using a ChemiDoc"，生成 `ChemiDoc —uses→ PCR`；
  3. **关系类型过度泛化**：`AcrIIA4 inhibits Type II-A CRISPR systems` 被写成 `regulates → protein`（inhibits 泛化成 regulates，具体对象换成泛称）；
  4. **类型约束未阻止术语被化学式规则误收**：`IC50` 同时成为材料与指标，产生 `IC50 —has_metric→ IC50`；
  5. **文体适配缺失**：综述多为"某研究报告"，而结论线索面向 `our data indicate` 类句式。
- **对外统一口径（原样使用）**：
  > 当前版本面向化学、材料与电池研究论文，并在该范围内验证图谱生成、证据回查和固定回归能力；生物医学结果仅用于暴露领域迁移问题，不构成跨领域抽取质量承诺，其他学科尚未验证。
- **不这么做**：继续扩词只会产生"高覆盖、低可信"的图谱——泛称节点爆炸、一词多义误合并、错误边同样能拿到 100% 引文重定位。
- **代码**：生物医学线索包保留（可复现实验），但不再作为能力声明；`IC50` 一类"术语被化学式误收"已修。

---

### 待你拍板

1. D-001 / D-002 / D-003 是否同意？（不同意就说，我改规则）
2. D-004 你接受"召回换精度"吗？（接受 / 只保留强证据）
3. D-005 第一次提交放在 12/2 还是更早？
