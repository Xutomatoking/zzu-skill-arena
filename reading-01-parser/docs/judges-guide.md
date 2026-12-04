# 评委阅读包 · 阅读01 文献文档解析

一页看懂：这个技能做什么、凭什么可信、哪里做不到。

## 一、它解决的四个问题

| 题面要求 | 实现 | 可核对物证 |
|---|---|---|
| **提得全** | 词框级取字，块不按长度丢（只丢 <2 字符噪声）；页眉页脚、页码、页边水印单独标 `zone` 后剔除，不进正文 | `blocks.json` 与 `layout_report.json` 逐页对照 |
| **排得对** | 在页宽 35%–66% 找"穿越行最少"的装订线判栏；通栏块切"带"；带内先左栏后右栏；首屏标题/作者/摘要单独成 head 区 | 每页 `gutter_x`、`flow_start_y`、`crossing_lines` |
| **拆得清** | 章节编号结合短标题和句式判断。表格先按词框的 y 投影切行，再按 x 投影切列 | `basis`、编号标题的 `confidence`、表格的 `structure_evidence` 及各格锚点 |
| **核得回** | 每个块带 `page` + `bbox` + `char_start/char_end`；引文按偏移重切，`supports` 指到具体值并逐字匹配 | `verify_quotes.py` 的 `ok`、逐字字段数和推断留痕数 |

## 二、为什么不是"把 PDF 丢给模型"

模型拿到的文本没有位置信号判断"这句属于哪一栏"，串栏正是这样产生的。本技能把
**顺序判断交给几何**、把**语义判断留给模型**，两者用"引文能否逐字重切"钉在一起：
标题、作者、摘要、图题和表格片段均需绑定原文证据。推断另报留痕，供人工复核其成立条件。

## 三、失败时怎么说

错误码是稳定字符串，写在 `error.code` 与 `undetermined[].code`；不输出 traceback，不把
`pdftotext` 原始报错当结果。

| 情况 | 输出 |
|---|---|
| 加密 PDF（`/Encrypt`） | `status: failed`，`password_required`，**不得**报成无文字层 |
| 损坏/截断（缺 `%%EOF`） | `failed`，`malformed_pdf` |
| 缺 `pdftotext` | 尝试 PyMuPDF。两种后端均缺失时给 `dependency_missing` |
| 子进程超时 | `timeout`，其他来源继续解析 |
| 纯扫描件 | `no_text_layer` + `ocr_available: false` |
| 表格区域是位图（同页正文可读） | PyMuPDF 可用时，片段记录 `image_only` 及边框，未判定项为区域级 `no_text_layer` |
| 文本页 + 扫描页混合 | `status: partial`，逐页列出缺失页与原因 |
| 乱码字体（ToUnicode 坏） | 该页 `font_mapping_suspect`，字符原样保留不猜改 |
| 栏序判不出 | 该页 `column_ambiguous`，禁止据该页生成连续正文 |
| 表格结构不可辨 | `table_structure_unclear`，不交猜测的表 |
| 跨页续接存疑 | `table_continuation_unverified`，保留上一页表与次页片段 |

批量输入时单篇失败不中断其余文件。

## 四、验收范围

1. **表格结构与续表。** 指定样例为 3 列 4 行，12 个单元格可逐格重切。包内 Q2 合成表为
   3 列 5 行，15 个单元格和续表锚点通过重切。真实论文第 11、16 页的复杂表保留题注并标记
   `table_structure_unclear`。
2. **增益：只有确定性消融（ABLATION），不是 Agent A/B。** 同一组 13 条阅读顺序约束上：
   历史 Poppler 测试为 `pdftotext -layout` 文本流 12/13、页面区块锚点 0%、行末断词 76 处；
   几何区块 13/13、锚点 427/427（100%）、B 侧断词未统计（`N/A`）。
   锚点 0%→100% 只说明几何区块**格式**提供可回查结构；12/13→13/13 只是这一小样本里的
   一条约束差异，不构成准确率结论。当前 Windows 回归缺少 Poppler，消融未复跑。Agent A/B 为 `NOT RUN`。
3. **阅读顺序：当前 Windows 环境的 PyMuPDF 后端在 3 页抽样中满足全部 13 条约束。** 人工对照渲染页标注，属顺序抽样，
   既不等于全页逐块完整率，也不等于"通用双栏准确率"。
4. **无 OCR**：无文字层一律如实标注，不猜内容。
5. 上下标丢失（`Ti 3 F 12` 之于 Ti₃F₁₂）是 `pdftotext` 属性，原样保留并标注。

## 五、怎么自己验一遍

```bash
python3 src/reproduce.py --input <案例目录> --out /app/output --work /app/work
python3 scripts/verify_quotes.py --blocks /app/work/blocks/index.json --result /app/output/result.json
python3 examples/fetch_sample.py --out .check/fixtures
python3 examples/check.py --fixtures .check/fixtures --tmp .check/runs
```
