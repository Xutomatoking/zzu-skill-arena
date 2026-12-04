---
name: literature-knowledge-graph
description: Build an evidence-bound, cross-paper literature knowledge graph from the case bundle (JATS/XML/JSON/PDF text) and answer queries over it. Use when the task asks to 构建文献知识图谱 / 抽取实体与关系 / 实体对齐与别名归一 / 证据溯源与页码段落定位 / 跨论文比较 / incremental graph update, or when a case supplies two or more papers plus a corpus manifest and asks for nodes, edges, queries and evidence. Produces nodes.jsonl, edges.jsonl, a queryable graph.json, a machine-verified provenance report and a result.json that honours the case's own output_contract.
---

# Literature knowledge graph (evidence first)

## 中文速览（先看这段）

**这是什么**：把一批论文变成一张可查询的知识图谱，图里每个节点、每条边都能回到"哪篇论文的第几段、第几个字、原文是什么"。

**一条命令**：

```bash
python3 <skill-dir>/scripts/kg.py run --input /input --out /app/output
```

**产出**：`result.json`（含案例要求的全部字段）、`graph.json`（含 `merge_decisions`）、`queries.json`（默认执行 6 条查询，逐条附执行规格、结果和证据）、`provenance_report.json`（逐条复核引文）、`graph.md`（一页可读）。

**四条硬规则**：
1. 位置只用**段落 ID**，包里没有 PDF 页码，所以绝不编页码。
2. **实体身份**。方法、指标、材料和任务可共享类节点。样品、结论、数据集和实验条件各自绑定到一篇论文。数据集节点标识图注或表注所述数据。
3. **同句才连**：两个实体和连接词必须在同一句，否则不建边；共现不算证据。
4. **未报告单独列出**：不可比、找不到矛盾、某类关系没证据，都写进 `unreported`，不用编的补。

**自检**：`python3 <skill-dir>/scripts/kg.py selfcheck --out /tmp/sc`，7 项全过。

---

Turn a case's paper bundle into one graph where **every node and edge can be
traced back to a paragraph id plus an exact quote**, cross-paper identity is
decided explicitly, and at least three queries are actually executed.

## When to use

Use this skill when the input is a research-literature bundle and the deliverable
is structured knowledge rather than prose: entity/relation extraction, alias
normalisation, evidence binding, graph export, relation queries, incremental
updates. Works for one paper, two papers (the usual case), or a larger corpus.

Do **not** use it for: summarising a single abstract, translating a document, or
anything where no graph/evidence structure is requested.

## One command

```bash
python3 <skill-dir>/scripts/kg.py run --input /input --out /app/output
```

`<skill-dir>` is the directory holding this SKILL.md (at evaluation time
`/skills/weekly-skill`). If `python3` is missing use `python`. No network, no
third-party packages, no writes outside `--out`.

Runtime: ~1–3 s for two papers. Exit code is 0 even when the case is imperfect;
read `status` in `result.json` instead of relying on the exit code.

## What it writes (all under --out)

| file | content | why it matters |
|---|---|---|
| `result.json` | case_id, status, summary, graph refs, queries, evidence stats, uncertainty, limitations, change_log + every `output_contract` field | the scored deliverable |
| `graph.json` | nodes, edges, merge ledger, kept-separate ledger, policy, stats | the graph itself |
| `nodes.jsonl` / `edges.jsonl` | one record per line | diff-friendly, ingestible |
| `edges.csv` | edge table with quotes | opens in Excel/pandas |
| `graph.graphml` | GEXF/GraphML graph | opens in Gephi/Cytoscape |
| `graph.md` | human-readable digest | fastest thing for a reviewer to read |
| `queries.json` | Six default queries with replayable specs, results, evidence and undetermined items | the "查得到、回得去" proof |
| `provenance_report.json` | every quote re-sliced and compared | machine-checked traceability |
| `coverage_report.json` | entity/relation type coverage | shows what the case did not contain |
| `discovery_report.json` | which files were read, how each paper was identified | auditable input handling |
| `contract_report.json` | contract fields mapped / unmapped | no silent gaps |
| `update_log.json` | only with `--prev`: stable / added / renumbered ids | incremental proof |
| `run.log` | one-screen run trace | debugging |

## Agent protocol (keep it inside the request budget)

1. **Orient (no model call).** Read `/input/case.json` and `task.md`; note
   `case_id`, the questions, and the `output_contract` keys. The root DOI, title
   and authors describe **paper 1 only** — never attach them to paper 2.
2. **Build + query + validate in one call.** Run the command above. It is
   deterministic: rerunning gives byte-identical `graph.json`.
3. **Read the digest, not the whole graph.** `graph.md` (≈1 screen) +
   `queries.json` + `provenance_report.json`. Confirm `status`, `verified_pct`,
   `coverage.node_types_missing`, `contract.unmapped`.
4. **Read the task inventory.** `discovery_report.json` → `tasks[]` holds every
   request found in `task.md` and `case.json` (questions, imperatives, numbered
   items, and subtasks split out of one sentence). For each `task_id`, check that
   `action` matches what the line actually asks; if the routing is wrong, answer
   that task from existing graph evidence and say so — never invent a source.
5. **Verify closure, not just presence.** `result.json` → `tasks[]` must have a
   status for every inventoried task: `answered` (with evidence), `partial`
   (e.g. missing test conditions), or `undetermined` (with `missing` naming
   entity / relation / value / condition). Cross-paper tasks must cite both
   `source_id`s. A task with no answer and no `missing` reason is a bug.
6. **Write the case answer.** If the case asks specific questions, add
   `answer.md` next to `result.json`: one short section per question, each claim
   followed by `[source_id ¶paragraph_id]`. Copy only ids and quotes that exist
   in `graph.json`; never introduce a number, page or citation by hand.
5. **Fill genuine gaps only.** If `contract_report.json` lists `unmapped`
   fields, add them to `result.json` under their exact contracted names using
   values already computed. If a field cannot be answered from the material,
   write the reason — do not fabricate a value.

Do not re-run extraction "to improve" numbers by hand. If something is wrong,
fix the input classification (`discovery_report.json` shows what was detected) or
report the limitation.

## Semantic review loop (8–12 calls, optional but recommended)

The rules find candidates and pin their evidence; a model decides whether an
edge is *correct*. Every model edit is machine-checked, so a wrong review cannot
silently enter the graph.

```
kg.py run ...                                    # rule candidates + exact quotes
# read graph.md, then up to 20 edges at a time; write corrections.json
kg.py review --input CASE --graph OUT/graph.json \
             --corrections corrections.json --out OUT
kg.py validate --input CASE --graph OUT/graph.reviewed.json --out OUT
```

`corrections.json` is a list of decisions on **existing** edges:

```json
{"decisions": [{"edge_id": "E:uses:1a2b3c4d", "action": "drop",
                "reason": "the object is an instrument, not a method",
                "source_id": "P1", "paragraph_id": "S1P12",
                "quote": "visualized using a ChemiDoc Imaging System"}]}
```

Allowed actions: `drop`, `retype`, `swap`, `keep`. An edit is applied **only if**
the edge exists and the quote re-slices exactly from the cited paragraph; anything
else is rejected and recorded. Read `semantic_review_report.json` and report
`applied` / `rejected` honestly — a rejection means the reviewer was wrong, not
that the tool is broken.

Do not add nodes or edges this way, and do not use it to "raise recall": it can
only remove, retype, swap or confirm what the rules already produced.

## Non-negotiable rules

- **Location = paragraph id.** The case gives JATS paragraph ids. There are no
  PDF page numbers in the bundle; never write "page 1" for a self-made page.
- **Quote = substring.** Every `quote` is sliced from the stored paragraph text;
  `provenance_report.json` re-checks it byte for byte. Do not edit quotes.
- **Merge classes, isolate instances.** Methods, metrics, materials and tasks may
  merge across papers *with a recorded basis*. Samples, claims and datasets are
  paper-scoped and never merge, even when two papers use the same wording.
- **No cross-paper pooling.** The same method term does not mean the same
  instrument, sample or condition. Never combine two papers' values into one
  conclusion; report them side by side and say they are not comparable.
- **Unreported stays unreported.** Missing values go to `uncertainty` /
  `undetermined`, never to an imputed number.
- **Attribution matters.** Statements marked `cited_claim` come from other work
  quoted by the paper; they are not this paper's own finding.

## Optional extras

```bash
# rerun queries against an existing graph, or add your own
python3 <skill-dir>/scripts/kg.py query --graph /app/output/graph.json --out /app/output \
        --query-file my_queries.json

# prove id stability when a new paper is added
python3 <skill-dir>/scripts/kg.py run --input /input --out /app/output --prev old/graph.json

# compare two graphs directly
python3 <skill-dir>/scripts/kg.py diff --before old/graph.json --after new/graph.json --out /app/output

# what did the loader actually see?
python3 <skill-dir>/scripts/kg.py doctor --input /input

# end-to-end regression on the bundled sample case
python3 <skill-dir>/scripts/kg.py selfcheck --out /app/output
```

## Failure handling

| situation | behaviour |
|---|---|
| no parseable material | `status: failed`, reason in `result.json`, exit 0 |
| one paper only | graph still built; `summary.n_documents: 1`; cross-paper evidence is unavailable and reported in `limitations` |
| paragraphs without ids | deterministic `p1..pN` assigned; `limitations` says so; `has_explicit_pids: false` |
| no relation cue found | `coverage.edge_types_missing` lists the gap; queries answer with `undetermined`, no invented edge |
| ambiguous alias | both nodes kept, `kept_separate` entry with `rule: ACRONYM_COLLISION` |
| query returns nothing | `executed: true`, empty result, `undetermined` reason — never a fabricated answer |

`status: success` requires the core output, three executed queries, and verifiable quotes. Weak evidence and explicitly missing references belong in `limitations`. Invalid quotes or broken graph references make a produced result `partial`.

See [method and evidence](docs/EVIDENCE.md) for the failure matrix, ontology,
merge rules, and query formats.

## Standard pipeline (agent-assisted extraction is part of the default flow)

The deterministic extractor runs first; the agent then proposes extra relations from
the source paragraphs, and the program validates and merges them **before** queries,
validation and `result.json` are produced. The agent never writes `graph.json`,
`result.json` or `queries.json`.

### Candidate format (JSON list)

```json
{"source_id": "primary-publisher", "paragraph_id": "p3",
 "relation": "has_metric", "subject": "PLAP electrolyte", "subject_type": "Sample",
 "object": "ionic conductivity", "object_type": "Metric",
 "quote": "<verbatim fragment copied from that paragraph>",
 "value": "3.8 × 10−4 S cm−1", "condition": "25 °C", "direction": "increase"}
```

Rules: `quote` must appear verbatim in the paragraph; subject/object must exist in
that paragraph; `relation` and the two entity types must be allowed by the schema.

### Call order

```bash
# 1) one-shot: deterministic graph -> agent merge -> queries -> validate -> result.json
python3 <skill-dir>/scripts/kg.py run --input <case> --out <out> \
    --candidates candidates.json --query-file custom_queries.json

# 2) verify the final merged graph (same graph.json result.json points at)
python3 <skill-dir>/scripts/kg.py validate --input <case> --out <out>
```

`agent_report.json` lists accepted/rejected counts and rejection reasons
(`quote_not_found`, `type_not_allowed`, `subject_not_grounded`, `duplicate_existing`,
`uses_subject_not_process`, `battery_metric_needs_full_cell`, `monitoring_not_evidence`,
`fraction_needs_composition`). Rejected candidates never enter the graph.

### Degradation

If the agent is unavailable, `candidates.json` is empty, or every candidate is
rejected, the deterministic graph is kept unchanged: `result.json.agent_extraction`
records `accepted: 0`, and `limitations` notes that the deterministic graph was kept.
The run still succeeds; no edge is invented.

### Standalone merge (advanced)

To merge into an existing graph without regenerating `result.json`:

```bash
python3 <skill-dir>/scripts/agent_extract.py \
    --candidates candidates.json --input <case> --graph <out>/graph.json --out <out>
```

This writes the merged `graph.json` and a `graph_base.json` backup. Re-run the
one-shot command afterwards if `result.json` and `queries.json` must reflect the
merged graph.
