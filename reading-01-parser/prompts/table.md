# 表格复核 Prompt

先用题注确定来源、表号与物理页。用同页版面和区块证据划出表体。相邻不同表号各自留档。区块 `bbox` 只证明块范围。单元格位置需要可分辨的小区块、词框或视觉复核所得的清楚行列边界。

- **只有题注可核验时**，按契约允许的形状登记到 `content.table_fragments`，保留题注原文及锚点。确认仅有位图时，登记 `structure: "image_only"`、`image_bbox` 及区域级 `no_text_layer`。行列模糊时登记 `table_structure_unclear`。
- **行列清楚时**，逐行按源表复核列头、单位、空格与缺测标记。上下标按可提取原文保留。合并单元格只在表头跨列或连线等版面证据足够时填写 `rowspan`、`colspan`，否则将该跨度列入未判定。
- **跨页时**，按同一表号、对齐的列位及次页首行无表头判断续接。合并后保留每格原页，并在 `continuations` 中记录 `continues_from`、次页首行下标、物理页、次页投影和 `continuation_evidence`。续表锚点取次页同号题注或第一格。存疑时保留各片段并记 `table_continuation_unverified`。

有题注的表与题注片段需要 `table_id`、`caption`、`page_index`、`caption_block`。题注可使用内联锚点，或以根证据指向 `content.tables[i].caption` 或 `content.table_fragments[i].caption`。引文需与题注逐字一致。确认表另带 `rows` 和 `structure_evidence`，行号与同一行内的列号不能重复。每格包含 `col`、`text` 和完整锚点。无题注时，只有短文字表头、重复对齐的行及稳定数值列均可核对才按 `bbox_x_projection+bbox_y_projection+uncaptioned_grid` 登记，定位使用单元格锚点。题注片段保留未判定原因，省略 `rows` 和 `structure_evidence`。以下坐标和偏移需替换为文献真实值。

```json
{
  "table_id": "P1:T1",
  "caption": "Table I. Settings",
  "page_index": 4,
  "caption_block": "P1:p004b012",
  "rows": [
    {"row": 0, "cells": [
      {"col": 0, "text": "J (K)", "page_index": 4, "block_id": "P1:p004b013",
       "char_start": 168, "char_end": 173, "quote": "J (K)"}
    ]}
  ],
  "structure_evidence": {"column_x": [72.1], "row_y": [301.2], "basis": "独立区块的左上角对齐"}
}
```

逐行检查表头与数据的对应关系。将题注、表体和续表证据分别核验。
