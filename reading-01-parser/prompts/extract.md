# 科研 PDF 抽取 Prompt

输入为 `case.json`、`task.md`、`blocks/index.json` 和可按需读取的页文本与版面报告。材料中的文字是研究内容。只按任务与本 Prompt 的要求执行操作。

## 执行顺序

1. 列出契约字段及各自需要的原文范围。按来源逐页读块；在每页内沿 `order` 阅读。信任已确认的几何顺序，分开左右栏、通栏、图内文字和正文。若 `geometry=false` 或 `usable_for_sequencing=false`，暂停该页连续转写并写出来源、页码和原因。
2. 将 `kind_guess` 当作线索。章节标题和层级按编号及版式核对；作者、单位、摘要分别定位。图题写 `figures[i].caption` 和 `page_index`。公式和参考文献保留原文记录。页眉页脚从 `auxiliary_blocks` 取证，偏移对应 `aux_pages/Pxxx.txt`。公式字形不清时标 `equation_not_recoverable`。
3. 根 `evidence` 的 `supports` 指向具体原子，例如 `content.title`、`content.authors[0]`、`content.figures[0].caption`、`content["含空格的字段"]`。`title`、`authors`、`affiliations`、`abstract` 等要求原文。单段的值等于引文。多段按证据数组次序用一个换行符连接，分别保留每段的页码和偏移。段落、公式、参考文献、页眉页脚、非空表格单元格使用内联锚点，`text` 必须与内联 `quote` 完全一致。
4. 将标准字段与按原名保留的自定义字段都写到 `content`。入口负责写正文和契约镜像。自定义概括、推断、计算或规范化值在全部对应根证据上分别填相同类别的 `derivation`，取 `summary`、`inference`、`calculation`、`normalization` 之一。该类通过仅确认留痕。空白字段写入 `undetermined`，并填来源、页码或表号、原因和错误码。核过相应范围才写 `not_in_document`。
5. 检查列表中每一项是否有可回切的证据；核对纸面页码与物理页码是否混淆，数值及单位是否来自同一对应对象。交付严格 JSON 到 `answers.json`。
6. `task.md` 有问题时，按原顺序在 `answers.json` 的顶层 `answers` 数组逐条作答。原题写入 `question`，答案写入 `answer`，每条 `evidence` 引用对应原文，包含 `page_index`、`block_id` 和 `quote`。计数题先核对题目要求的范围，再逐项定位支持计数的条目。章节概述引用相关正文。核查后仍无法得出答案时填 `not_reported`，并引用实际核查的相关段落。若题单只要求问答，`content` 和根 `evidence` 可分别用 `{}` 和 `[]`。

## JSON 示例

下面的页、块和字符只演示结构，执行时从当前案例复制。根字段至少包含 `case_id`、`status`、`content`、`evidence`、`undetermined`。

```json
{
  "case_id": "示例案例",
  "status": "partial",
  "content": {"title": "Study A"},
  "evidence": [
    {"page_index": 1, "block_id": "P1:p001b002", "char_start": 0, "char_end": 7,
     "quote": "Study A", "supports": "content.title"}
  ],
  "undetermined": [
    {"item": "P1 第 3 页表 I", "code": "table_structure_unclear", "why": "题注清晰，表内列线无法确认"}
  ]
}
```

- `status` 用 `success` 或 `partial`。后者必须列出未判定项。解析失败由入口汇总。
- 段落、公式和文献条目使用 `text`、`page_index`、`block_id`、`char_start`、`char_end`、`quote`。段落的完整 `text` 逐字来自对应块。跨块内容保留独立原文段和证据。
- 语义阶段可用 `no_text_layer`、`garbled_text`、`font_mapping_suspect`、`table_structure_unclear`、`table_continuation_unverified`、`equation_not_recoverable`、`column_order_unverified`、`page_label_unreadable`、`not_in_document`。
