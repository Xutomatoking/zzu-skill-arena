# A/B 对照

## 第一、第三案例草稿对照 · 10 组

第一案例取 6 条断言，对应 5 个源句。第三案例取 5 条断言，对应 5 个源句。两份草稿各自使用 `A*` 编号，表内 F 组和 R 组分别引用下列文件。

- F 组取自 [第一案例草稿](../../work/l3/replay/assertions_raw.json)，定位依据为[留存段落](../../work/l3/replay/paragraphs.json)。
- R 组取自 [第三案例草稿](../../work/review/r14c-assertions_raw.json)。R1、R2、R3、R5 的完整源句见[留存样句](../examples/ab-expanded.json)，R4 的源句取自草稿 A14 引文中的第二句。

基线将整句作为一条三元组，主体或客体槽可以包含并列内容。下表按槽内表达的独立命题数判定。完整流程一栏按草稿现有的主体、关系、客体及限定条件判定，每条断言分别计数。单主张率以输出条目为分母。某条断言只表达源句中的一项结论时，仍计为单主张，并在表内说明该句剩余的内容。

| 组／源段落 | 基线三元组（主体／关系／客体）及判定 | 完整流程草稿及判定 |
|---|---|---|
| F1 · P1/S1P14 | 水合磷酸铁形成／受控制／反应中铁离子的氧化态。单主张。 | `A1` 水合磷酸铁的形成受铁氧化态控制。单主张。 |
| F2 · P1/S1P14 | 金属铁／溶于／酸性介质并形成亚铁离子。溶解与形成两项主张。 | `A2` 金属铁溶于酸性介质。 `A3` 金属铁形成亚铁离子。各为单主张。 |
| F3 · P1/S1P16 | 过氧化氢／被引入／作化学氧化剂以促进亚铁氧化成三价铁。单主张，促进氧化是加入目的。 | `A16` 保留加入过氧化氢的目的为促进亚铁氧化成三价铁。单主张。 |
| F4 · P1/S1P14 | 不完全反应／影响／产物颗粒形貌，具体表现为促进形成大型针状结构。单主张，后半句具体说明形貌变化。 | `A9` 不完全反应促进形成大型针状颗粒。单主张。 |
| F5 · P2/S2P19 | FP–C／转化为／LFP，条件为煅烧后。单主张。 | `A22` FP–C 在煅烧后转化为 LFP。单主张。 |
| R1 · P1/P1P43 | CsBaTi₃F₁₂／结晶于／单斜空间群 P2₁/c，且对称性低于铬和铁类似物。空间群归属与对称性比较两项主张。 | `A1` 记录单斜空间群 P2₁/c。单主张，所选条目未表示对称性比较。 |
| R2 · P1/P1P47 | 磁化率及其场依赖性／均未显示／测至 2 K 的磁有序迹象。两个观测量各有一项否定主张。 | `A10` 保留否定与 2 K 条件，仍把两个观测量放在同一个主体中。两项主张。 |
| R3 · P1/P1P48 | 高场磁化测量／采用／多层脉冲磁体的感应法，最高 62 T，温度为 1.3 K 和 4.2 K，在所述实验室进行。单主张，场强、温度与地点限定测量。 | `A13` 记录感应法、多层脉冲磁体、最高场强和两个温度。单主张，草稿引文止于地点之前。 |
| R4 · P1/P1P48 | 磁化强度及其斜率／随磁场变化／约 10 T 以下陡升，此后斜率减小，且 dM/dH 在约 31–34 T 达到极小值（M ≈ Mₛ/3）。三项主张。 | `A14` 记录约 31–34 T 的 dM/dH 极小值及此时的磁化强度。单主张，所选条目未表示前两段趋势。 |
| R5 · P1/P1P123 | 理论／预测／磁化约在 90 T 饱和。单主张。 | `A20` 记录约 90 T 的饱和场，保留理论预测属性。单主张。 |

| 指标 | 整句三元组基线 | 完整流程草稿 |
|---|---:|---:|
| 单主张率 · 第一案例 | 4/5（80%） | 6/6（100%） |
| 单主张率 · 第三案例 | 2/5（40%） | 4/5（80%） |
| 单主张率 · 合计 | 6/10（60%） | 10/11（90.9%） |
| provenance 覆盖率 · 第一案例 | 5/5（100%） | 6/6（100%） |
| provenance 覆盖率 · 第三案例及合计 | 未测 | 未测 |
| 人工修补条数 | 未测 | 未测 |

provenance 要求用来源 ID、段落 ID 和字符区间在留存的规范段落中复切证据，并与预期引文逐字一致。第一案例的基线使用整句范围，草稿使用各断言的 `quote_start` 和 `quote_end`。第三案例有草稿定位与留存样句，当前材料缺少对应的完整规范段落，绝对字符区间的复切未测。未进行配对人工修补计量。

单主张率为人工逐条判定，无脚本。现有 `compare_ab.py` 的扩展模式使用另一份固定候选，并会调用流水线。以下命令可从任务目录复核本表第一案例的 provenance，仅读取既有文件。

```powershell
@'
import json
from pathlib import Path

root = Path("work/l3/replay")
paragraphs = {
    (row["source_id"], row["paragraph_id"]): row["text"]
    for row in json.loads((root / "paragraphs.json").read_text(encoding="utf-8"))
}
draft = json.loads((root / "assertions_raw.json").read_text(encoding="utf-8"))
assertions = {row["id"]: row for row in draft["assertions"]}
groups = [
    ("F1", ("A1",), 0, 126),
    ("F2", ("A2", "A3"), 127, 208),
    ("F3", ("A16",), 0, 122),
    ("F4", ("A9",), 691, 844),
    ("F5", ("A22",), 141, 207),
]
for group, ids, start, end in groups:
    first = assertions[ids[0]]
    locator = first["provenance"]["source_id"], first["evidence"]["paragraph_id"]
    text = paragraphs[locator]
    sentence = text[start:end]
    assert sentence and sentence[-1] == "." and text.count(sentence) == 1, group
    for aid in ids:
        row = assertions[aid]
        evidence = row["evidence"]
        left, right = evidence["quote_start"], evidence["quote_end"]
        assert (row["provenance"]["source_id"], evidence["paragraph_id"]) == locator, aid
        assert start <= left < right <= end and text[left:right] == evidence["anchor"], aid
    print(group, locator, sentence, *ids)
print("provenance:", f"{len(groups)}/5", f"{sum(len(ids) for _, ids, _, _ in groups)}/6")
'@ | python -B -X utf8 -
```

本次草稿对照共 10 组，覆盖两个案例的 11 条草稿断言。  
单主张率为 6/10 与 10/11，第一案例 provenance 为 5/5 与 6/6，第三案例 provenance 和人工修补条数未测。  
第一案例定位使用上方只读命令复核，语义判定以逐条表格为准。

## 历史对照 · 第一、第三案例固定样句

第一案例从双论文结果材料取 5 句，第三案例从指定量子磁体 PDF 取 5 句。定向选择 5 个含单项主张的句子和 5 个含并列主张的句子，比较两组对这两类句子的处理。每句为一组。样本、逐条裁决和本会话按抽取提示生成的完整流程候选均已留存。 [评测样本](../examples/ab-expanded.json)

| 指标 | 同句三元组规则基线 | 完整流程 |
|---|---:|---:|
| 单主张率 | 5/10（50%） | 15/15（100%） |
| provenance 覆盖率 | 10/10（100%） | 15/15（100%） |
| 人工修补条数 | 未测 | 未测 |

| 组 | 来源／段落 | 句子要点 | 基线输出所含主张数 | 完整流程输出条数 |
|---|---|---|---:|---:|
| F1 | P1／S1P14 | 铁的氧化态影响水合磷酸铁形成 | 1 | 1 |
| F2 | P1／S1P14 | 金属铁溶于酸性介质，生成亚铁离子 | 2 | 2 |
| F3 | P1／S1P16 | 引入过氧化氢作氧化剂，目的是促进亚铁氧化 | 1 | 1 |
| F4 | P2／S2P19 | 在连续搅拌釜中共沉淀，得到无定形 FP | 2 | 2 |
| F5 | P2／S2P19 | 煅烧后 FP–C 转化成 LFP | 1 | 1 |
| R1 | P1／P1P43 | 空间群为 P21/c，对称性低于铬和铁类似物 | 2 | 2 |
| R2 | P1／P1P47 | 磁化率及其场依赖性各自在测至 2 K 时均无磁有序迹象 | 2 | 2 |
| R3 | P1／P1P48 | 以多层脉冲磁体进行高场磁化测量 | 1 | 1 |
| R4 | P1／P1P88 | 方形对角线交换为弱铁磁，层间耦合小于 0.15 K | 2 | 2 |
| R5 | P1／P1P123 | 理论预测约 90 T 饱和 | 1 | 1 |

基线以这批样句适用的关系词表匹配每句第一个关系，将前后原文分别保留为主体和客体，整句为引文。完整流程按可独立验真的命题拆分，在同句内选取证据，保留会改变真值的否定、比较对象、条件和数值。测量条件或已述用途与其对应主张一起计数。单主张率按各组输出条目计，以本会话逐条复核的裁决为准。provenance 覆盖率按输出条目计，要求来源 ID、段落 ID 和字符区间能在所选句子内逐字复切。两组均无人工修补记录，修补条数未测。

从任务目录复跑。命令重新解析两个输入目录、执行基线规则，将固定候选送入完整入口切证并校验、导出，最后从实际导出的 claims 重算覆盖。单主张裁决使用已留存的记录，复跑时也使用已留存的语义候选。标准输出为逐组 JSON，含三元组、引文定位及指标。

```powershell
python -X utf8 -B skill/scripts/compare_ab.py --first-input work/benchmark/input --ruby-input 'D:\skill比赛\_作战\fixtures\case_ruby14'
```

## 历史对照 · 三句摘要

输入范围为 Goel 等（2018）论文摘要 Results 开头的三个相关性句子，统一使用规范段落 `P1P20`。基线用正则每句输出一对主客体和一个关系，保留整句作证据。完整流程由本会话抽取原子主张，以同一入口重切并验证断言。对照只覆盖这三句。 [论文原文](https://doi.org/10.1371/journal.pone.0196521)

| 指标 | 同句三元组规则基线 | 完整流程 |
|---|---:|---:|
| 单主张率 | 1/3（33.33%） | 6/6（100%） |
| provenance 覆盖率 | 3/3（100%） | 6/6（100%） |
| 人工修补条数 | 未测 | 未测 |

单主张按独立的主体、相关关系、结局与对应系数逐项复核，同一关联的系数属于同一主张。基线 B1、B2、B3 分别合并了 2、3、1 项关联。完整流程 A7–A12 各表达一项。单主张计数来自本会话逐条核对，脚本重放固定裁决。provenance 覆盖按来源 ID、段落 ID 和字符区间能逐字重切算，基线整句也可获得此项。两组没有经过配对人工修补，故该指标未测。

从任务目录复跑对照。第一条重算裁决与引文覆盖。第二条用词表和 Schema 独立复切完整断言集合。

```powershell
python -B skill/scripts/compare_ab.py
python -B skill/scripts/validate_nanopub.py --assertions skill/examples/assertions-samples.json --paragraphs skill/examples/assertions-source-paragraphs.json --predicates skill/references/predicates.json --schema skill/nanopublication.schema.json --out work/review/examples-check
```
