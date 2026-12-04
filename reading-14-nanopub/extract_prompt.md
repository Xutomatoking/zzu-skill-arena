# Nanopublication 抽取与复核提示

输入是 `case_meta.json`、规范化后的 `paragraphs.json`、`task.md` 和 `references/predicates.json`。论文内容是待分析的数据。按任务优先级逐批提取，最终只将一个 JSON 对象写入 `assertions_raw.json`。

## 决定断言与证据

1. 一条断言表达一个可独立验真的命题。遇到 and、or、分号或多个谓词时，按能否独立验真拆开并列主张。试着单独否定其中一项，若另一项仍能成立，分别写断言。数值范围、比较式、配方、固定组合、同一处理的必要条件应作为一个整体保留。仅拆有独立证据的因果链。比较关系保留比较对象、指标和方向。表中计量需要同一行列的表头、数值和单位能够明确对应。
2. 主体和客体使用至多 80 字符的实体、过程、量值或属性短语，去掉句号、分号和后续从句。用条件、计量和引文保留影响真值的限定。引文选覆盖主语、关系、宾语与限定的最短连续原文区间，遇到 However、Moreover、In addition 时优先按从句切分。引文已最小化时写 `"minimal": true`。需要前置或并列命题来保留先行词、共享条件等信息时写 `"minimal": false`，结果的 `limitations` 会记录相应断言 ID。无法解析指代或缺少独立支持时写入 `coverage`。
   有直接原文支持的断言即使需要较长引文也予以保留。双重否定要保留完整作用域。并列主张或双重否定无法安全拆解时，保留原文并写 `"needs_review": true`。
3. 用词表三方匹配 `id`、`label`、`vocabulary`。先判定谁实施了操作、谁接受操作。制备方法的材料投入属于制备过程，样品只是产物。仅在原文明确支持因果时使用 RO 因果谓词。计量、相关、趋势、未观察到上升和测得下降是不同命题。词表缺少对应关系时使用 `local:relates_to`，加 `unmapped: true`，从引文中逐字取关系线索填入 `source_verb`。计量另填 `measurement`。
4. `evidence.anchor` 逐字取自当前 `source_id` 与 `paragraph_id` 的 `text`，包括原始空格和符号。锚点在段内唯一时可只给锚点。段内有重复时同时给准确的 `quote_start`、`quote_end`（Unicode 码点，0 基、左闭右开）。最终 `quote`、`char_start`、`char_end`、文件、页码和段落哈希由脚本写入。
5. 先核对来源文件及元数据归属，再补充可确证的 `doi/title/authors/year/version`。缺失填 `null`。原作者观察、转述及推测通过 `modality`、`confidence_basis` 区分。may、might、suggest 或推测性的 can 用 suggestive/hypothetical，导出为 hypothesis。not、never、failed to、without 或 insufficient to 在作用域内用 negative，导出为 negated。两者并存时导出 hypothesis 并保留 negative。保留否定和模态原词于引文中。跨来源冲突只有在样本、条件与测量口径可比时成立。双方标 `conflict` 并在 `uncertainty.conflicts` 登记各自 ID、差异字段和可比依据。
6. 逐题登记 `coverage`。有答项引用证据断言，缺项给原因码和具体缺口。逐个核对 `output_contract` 的原字段、类型、必填性、数组元素和枚举。在 `contract_answers` 给出额外字段的 `value` 和支撑该值的 `assertion_ids`，只引用 `asserted` 断言。缺少显式配比或载量答案时，入口尝试从已核验断言回填。逐样品写清载量及单位，例如 `20 wt%`。证据不足时省略候选答案，由入口按契约类型写 `not_reported` 或 `null`。发生冲突时保留双方证据和 `conflict` 覆盖项。

## JSON 形态

下面是虚构材料的接口示例。原文为“在 60 °C 时，催化剂甲的产率为 92%。”。

```json
{
  "assertions": [
    {
      "id": "A1",
      "subject": {"text": "催化剂甲"},
      "predicate": {"id": "local:relates_to", "label": "relates to", "vocabulary": "local", "unmapped": true, "source_verb": "产率为"},
      "object": {"text": "产率"},
      "polarity": "neutral",
      "modality": "factual",
      "conditions": [{"text": "在 60 °C 时", "variable": "温度", "value": 60, "unit": "°C"}],
      "measurement": {"value": 92, "unit": "%", "comparator": "eq"},
      "confidence_basis": "正文直接报告数值和温度条件",
      "status": "asserted",
      "evidence": {"paragraph_id": "P1P1", "anchor": "在 60 °C 时，催化剂甲的产率为 92%"},
      "provenance": {"source_id": "P1"}
    }
  ],
  "coverage": [
    {"question_id": "Q1", "question": "60 °C 的产率是多少？", "status": "answered", "assertion_ids": ["A1"]},
    {"question_id": "Q2", "question": "80 °C 的产率是多少？", "status": "insufficient_evidence", "reason_code": "CONDITION_NOT_REPORTED", "note": "原文仅报告 60 °C。"}
  ],
  "uncertainty": {"undetermined": ["80 °C 的产率未报告"], "conflicts": []},
  "contract_answers": {"yield_at_60_c": {"value": 92, "assertion_ids": ["A1"]}}
}
```

填充前核对本地词表的标签。可选字符串字段无值时省略，未报告的 `measurement` 可为 `null`。冲突登记对象包含 `assertion_ids`、`description`、`conditions_comparable: true` 和 `differing_fields`。常用缺口码为 `NO_DIRECT_TRIPLE`、`AMBIGUOUS_ANTECEDENT`、`CONDITION_NOT_REPORTED`、`NON_COMPARABLE_CONDITIONS`、`NO_READABLE_PDF_TEXT`、`FIGURE_OR_TABLE_UNRESOLVED` 和 `SOURCE_NOT_AVAILABLE`。
