---
name: nanopublication-builder
description: Extract atomic scientific claims with exact evidence spans from papers or research excerpts in PDF, JATS/XML, JSON, Markdown, or text; use for nanopublication, assertion decomposition, scientific claim extraction, provenance, and evidence-grounded reading; produces nanopub.json, assertions.md, and contract-complete result.json.
---

# 科研断言与 Nanopublication

预算为 64 次模型请求、900 秒。一次写完 `assertions_raw.json`，不要逐段多轮。

1. 运行 `python skill/src/reproduce.py --input /input --work /app/work --out /app/output`，生成 `/app/work/paragraphs.json`。
2. 读 `/app/work/paragraphs.json` 和 [extract_prompt.md](extract_prompt.md)，按任务要求一次写完 `/app/work/assertions_raw.json`。照抄下方结构，用实际来源、段落 ID 和原文替换示例值。`quote_start` 和 `quote_end` 是按 Unicode 字符计数的左闭右开区间。
3. 重跑 `python skill/src/reproduce.py --input /input --work /app/work --out /app/output`，组装并校验结果。
4. 运行 `python skill/scripts/validate_nanopub.py --result /app/output/result.json`。
5. 仅在结果为 partial、failed 或校验失败时查看 `/app/output/result.json` 的 `uncertainty`。

## 最小示例

以下为虚构示例。`P1P1`、`P1P2`、`P1P3` 的段落全文分别为“样品甲呈蓝色”“样品乙含铜”“样品丙外壳由钢制成”。

```json
{
  "assertions": [
    {
      "id": "A1",
      "subject": {"text": "样品甲"},
      "predicate": {"id": "local:relates_to", "label": "relates to", "vocabulary": "local", "unmapped": true, "source_verb": "呈"},
      "object": {"text": "蓝色"},
      "status": "asserted",
      "evidence": {"paragraph_id": "P1P1", "quote": "样品甲呈蓝色", "quote_start": 0, "quote_end": 6},
      "provenance": {"source_id": "P1"}
    },
    {
      "id": "A2",
      "subject": {"text": "样品乙"},
      "predicate": {"id": "local:relates_to", "label": "relates to", "vocabulary": "local", "unmapped": true, "source_verb": "含"},
      "object": {"text": "铜"},
      "status": "asserted",
      "evidence": {"paragraph_id": "P1P2", "quote": "样品乙含铜", "quote_start": 0, "quote_end": 5},
      "provenance": {"source_id": "P1"}
    },
    {
      "id": "A3",
      "subject": {"text": "样品丙外壳"},
      "predicate": {"id": "local:relates_to", "label": "relates to", "vocabulary": "local", "unmapped": true, "source_verb": "制成"},
      "object": {"text": "钢"},
      "status": "asserted",
      "evidence": {"paragraph_id": "P1P3", "quote": "样品丙外壳由钢制成", "quote_start": 0, "quote_end": 9},
      "provenance": {"source_id": "P1"}
    }
  ]
}
```
