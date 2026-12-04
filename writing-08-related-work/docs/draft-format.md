# 草稿及证据格式

将下列结构写入本次 `--work/draft.json`。每条论断独占一个 `text` 字段，不含手写的 BibTeX 引用符号，渲染器按证据生成引用。

```json
{
  "case_id": "与 case.json 一致",
  "background": [],
  "related_work": [],
  "gap": [],
  "contributions": [],
  "comparison_columns": [],
  "comparison": {"问题": {}, "方法": {}, "数据": {}, "评测": {}, "局限": {}},
  "answers": [],
  "uncertainty": [],
  "contract_bindings": {}
}
```

四个段落数组以及比较表的每个单元格均接收以下对象。比较表结构为 `comparison[维度][bibkey]`。证据文件路径相对案例目录。

```json
{
  "text": "简短且范围明确的论断",
  "evidence": [
    {
      "bibkey": "案例现有引用键",
      "file": "material.txt",
      "quote": "逐字复制的唯一原文切片",
      "kind": "support"
    }
  ]
}
```

- 研究空白的 `evidence` 只收录带 `kind: limitation` 的先行文献证据。每条引文都须位于含明确局限线索的同一原句内。将研究语境和项目目标的证据放在其他对应论断中。
- 贡献使用目标项目材料，并在贡献对象内填 `closes_gap`。用从 1 开始的 `gap` 数组位置引用对应论断，例如 `"closes_gap": "gap-2"`。对应关系须说明贡献实际回应了什么局限。无法对应时填 `null`，组装器会在输出的 `limitations` 中记录。
- 对比单元格可另填 `matrix_text`，提供同一证据支持的单行概括，最多 25 字符。省略时使用 `text`。超长或缺证单元格在 `related_work_matrix` 中写 `null`，正文表格显示 `not_reported`。
- `related_work_matrix` 逐篇排列，每行包含 `bibkey` 及 `问题`、`方法`、`数据`、`评测`、`局限` 五格。有效单元格各含 `text` 和该篇文献的 `evidence`，引用坐标和逐字切片均可核对。`comparison_table` 继续提供按维度排列的完整论断。
- `gaps` 逐条提供 `gap_id`、`gap`、按首次出现顺序去重的 `from_papers`、首条局限证据的逐字引文 `evidence_quote`、包含该引文的原句 `limitation_sentence` 和首条引文的 bibkey `limitation_of`。组装器从原材料重建这些字段。证据位置可在同序 `gap` 论断的 `limitations` 中核对，也会显示在正文的研究空白溯源表中。
- `answers` 中每项的 `question` 摘自任务说明，`claim_ids` 列出正文论断的位置，例如 `gap-1`。供答案引用的正文证据使用 `paragraph_id`，可从准备阶段生成的 `corpus.json` 获取。`result.json` 中的答案自动复用这些论断的文本、引用键和逐字证据。
- 回答也可用 `parts` 依次选择正文片段。每项填写 `claim_id`，可选填 `excerpt`。省略 `excerpt` 时引用整条论断，填写时须逐字出现在对应论断和证据中。`parts` 生成的回答最多 80 字符。案例可用 `answer_requests` 为规则抽取提供对应的回答配置。
- PDF 加 `page`，从 1 开始。使用 `pypdf.PdfReader(...).pages[page - 1].extract_text()` 的实际文本。文本和 PDF 均可在切片重复时添加 `start`，按 Python 字符偏移从 0 开始。输出中的文本行号从 1 开始，字符区间采用左闭右开。UTF-8 文件可带 BOM。
- 首选案例内联 `bibliography`，以 bibkey 为键。每项包含 `document_id`、`role`（`prior` 或 `target`）、`title`、`authors`、`year`、`url` 和 `files`。原清单不规整时，在草稿的 `bibliography` 提供相同结构，每项再填 `key_file`，指向案例声明且确实出现该 bibkey 的原始文本文件。把 DOI 只用于真实存在且可核验的记录。目录外材料和猜测的 bibkey 无法通过校验。
- `contract_bindings` 可按案例明确语义给出额外映射，比如 `{"综述段落":"related_work"}`。`output_contract` 可用字段名数组、字段描述对象或 JSON Schema 的 `properties` 表达。内置别名覆盖常见中文字段，未知字段可先用共享 `contract_map.py` 检查候选，再按本案语义确认绑定。相同叶字段出现在多个层级时，以完整嵌套路径为准。
- 案例目录中的 UTF-8 `*.bib` 以条目的键作为 `bibkey`，读取 `title`、`author`、`year`、`journal`、`doi` 和 `url`。同键字段以案例书目为准，`author` 转为 `authors` 数组。
- 省略 `files` 时可用准备阶段生成的 `paragraph_id`，或提供 `page` 与相对路径 `file`。只有页码时，可从案例声明的 PDF 中按与引用键同名的文件或唯一的 PDF 确定路径。找不到正文证据时，在参考文献中标记 `evidence: null`，并记录到 `limitations`。
- 缺少 Agent 草稿且任务未指定回答时，规则抽取按背景、相关工作、研究空白和贡献生成四条回答。每条复用对应章节首条已核验论断，缺少论断的章节标为 `not_reported`。
- `uncertainty` 项使用 `{"item":"待核实事项","reason":"材料和原因","kind":"unverified"}`。可用 `missing`、`conflict`、`failed` 等原因分类。若无可靠结论，保留对应空项即可。
- 对带位置标签的资料笔记，可用 `[位置，维度，短句：矩阵概括，资料笔记]` 标注矩阵单元格，标签字段用全角逗号分隔。带位置标签的空白依据须标注为 `[位置，局限摘录]` 或 `[位置，局限句，资料笔记]`，后者标识有来源位置的局限转述。两者正文均须含局限线索。普通论文正文可直接按句取证。研究空白标签和预写空白句均不参与推导。
- 案例可为顶层 `draft` 指定 `maxLength`。此时 `result.json` 的 `draft` 收录四段带标题及引文的完整正文，字符数包含 Markdown 标记和换行。超长会出现在诊断中，详表收录于 `draft.md` 和结构化字段。
- 规则抽取可用案例的 `comparison_focus` 指定正文的跨文献对比轴。每个对比轴映射到要比较的 bibkey 及其维度列表，行文复用对应单元格的短句和证据。
