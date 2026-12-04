# 方法与复跑

## 字段规范

[断言 Schema](../nanopublication.schema.json)定义交换结构。

| 字段 | 约定 |
|---|---|
| 主体、客体和谓词 | 一条断言表达一个可独立核对的命题。主体和客体使用实体、过程或属性名称。谓词的 ID、标签和命名空间匹配[受控词表](../references/predicates.json)，无法映射时保留原文动词和回退标记。 |
| 状态与限定 | 用 `claim_state` 保留确认、推测和否定。用 `conditions` 和 `measurement` 记录比较条件、量值和单位。 |
| 引文与书目 | 以 `source_id` 和 `paragraph_id` 联合定位规范段落，字符区间为 Unicode 码点的零基半开区间。用段落哈希、页码、视图和结构标签辅助定位。来源缺失的书目信息填 `null`。 |
| 非最小引文 | 在候选断言上写 `"minimal": false`。入口保留证据区间，将断言 ID 和标记登记到 `result.json` 的 `limitations`。 |
| 契约 | 保留原字段名和类型。用 `contract_evidence` 记录支撑字段值的断言 ID。未报告字段在 `uncertainty.unreported` 中登记。允许字符串占位时写 `not_reported`，允许空值时可写 `null`。 |
| 发布包 | `nanopub.json` 记录三元组、出处和发布信息。实体 ID 优先用已确认 URI，否则用来源范围和规范名生成稳定 ID。 |

PDF 有框线且存在文字层的表格可提供单元格定位。非空单元格引用规范段落中以制表符分隔的原值。JATS 表格缺少单元格坐标时，限制说明保留表 ID、顺序和行列定位方式。

[20 条断言](../examples/assertions-samples.json)和[来源段落](../examples/assertions-source-paragraphs.json)提供独立的 Schema 和重切样本。

```powershell
python -B skill/scripts/validate_nanopub.py --assertions skill/examples/assertions-samples.json --paragraphs skill/examples/assertions-source-paragraphs.json --predicates skill/references/predicates.json
```

## 双论文基准

```powershell
python -B skill/src/reproduce.py --input work/benchmark/input --work work/s14c/review-stage --out work/s14c/review-output
python -B skill/scripts/validate_nanopub.py --result work/s14c/review-output/result.json --paragraphs work/s14c/review-stage/paragraphs.json
```

复核草稿使用 29 条断言。比例 `1/1.00/1` 由 A13 的图注回填。载量 `[20, 30]` wt% 来自 A18、A19 各自的样品条件。独立氟效应没有量化值，契约允许 `null`，未报告状态单独登记。A6 的引文同时含前置命题和氧化限制，保留原区间并登记非最小标记。

## 其他案例

| 案例 | 留存候选 | 历史复跑证据 |
|---|---|---|
| 指定 JATS 磷酸铁锂材料 | `work/review/r14b-assertions_raw.json` | 30/30 引文可复切。研究人群和主要结局均为 `not_reported`。两张 XML 表缺少可重切的单元格坐标。 |
| 指定红宝石晶格量子反铁磁体 PDF | `work/review/r14c-assertions_raw.json` | 20/20 引文可复切。契约含 CsBaTi₃F₁₂、固相合成和磁化测量。引文保留理论预测与实测的区分。 |
| 双论文早期草稿 | `work/l3/replay/assertions_raw.json` | 24/24 引文可复切。 |

此前三案例分别复跑三次，共重切 222/222 条引文，每个案例的三份结果哈希一致。复验可复制相应候选到独立 `--work` 的 `assertions_raw.json`，输入分别用 `work/benchmark/input` 和指定的 `case_jats14`、`case_ruby14` 夹具目录，再用 `--paragraphs` 独立复切。

## 对照与裁决

[A/B 对照](AB.md)保存固定样句、逐条裁决及复跑命令。评估新运行时使用同案例、模型、工具和预算，报告实际输出、Schema 校验、引文重切、证据充分率、单主张率及任务覆盖率。人工裁决记录断言 ID、原子性、证据、偏移、谓词和出处的通过情况，以及修订原因。用 `scripts/score_adjudication.py` 汇总裁决，缺少记录的项目写为未测。
