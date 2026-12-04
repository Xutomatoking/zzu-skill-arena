# Reference and Citation Manager

一个零网络、零第三方依赖的参考文献与引用管理 Skill 草案。入口读取任务目录，生成确定性的 `result.json`；不会改写输入稿件或文献库。

## 安装与运行

需要 Python 3.10 或更高版本。无需安装依赖，也无需执行单独注册。

```bash
python src/reproduce.py --input /input --out /app/output --work /app/work
```

三个参数均有默认值：`--input /input`、`--out /app/output`、`--work /app/work`。`--out` 可以是目录，也可以是以 `.json` 结尾的目标文件。工作目录用于记录本次输入清单，不是输出合同的替代品。

本地示例：

```bash
python src/reproduce.py --input examples/demo_input --out /tmp/ref-output --work /tmp/ref-work
```

该命令展示参数形式；仓库不附带固定案例或其预制答案，运行前需自行提供输入目录。

## 输入

- 必需：`case.json`。支持 `output_contract` 为对象或字段名数组。
- 可选：`task.md`、Markdown/TeX/TXT/DOCX 稿件、BibTeX/RIS/JSON 文献库。
- DOCX 通过标准库读取 `word/document.xml`，提取段落和表格文本；不保留修订、批注或复杂排版。
- JSON 文献库支持记录数组、`{"references": [...]}`、`{"items": [...]}` 或 `{"records": [...]}`。

## 输出

默认写入 `/app/output/result.json`。有可读稿件时，输出目录同时包含可编辑的 `revised.md` 和按文献库编号排序的 `references.bib`，两者的相对路径记录在 `revised` 字段。顶层固定字段：

- `case_id`
- `status`：`success`、`partial`、`failed` 或 `refused`
- `sources`
- `uncertainty`
- `change_log`

此外，`case.json` 的 `output_contract` 中每个字段都会原样出现在顶层。内置分析使用 `citations`、`renumbering`、`deduplication`、`conversion`、`verification`、`documents`、`libraries` 和 `errors`；合同中的同义字段会映射到对应结果，无法安全推断的自定义字段写 `null` 并进入 `uncertainty`。

所有定位证据使用输入目录相对路径，提供 `char_start`、`char_end`、`quote`，并尽可能提供 `line`。字符偏移按 Python Unicode 字符串计算。

`references` 与 `references.bib` 使用同一组去重条目，并保留来源定位证据。`deduplication.merged_groups` 记录每组保留键 `canonical`、合并键 `merged_keys` 和判据 `basis`，优先使用 DOI，其次使用题名与年份。`numbering_map` 保留稿件中所有方括号旧号到新号的映射。若同组的不同引用键与旧号相邻出现且对应关系明确，相关旧号会映射到同一新号。多份稿件按来源文件分别列出映射。`library_numbering_map` 先按稿件中已确认的引用顺序，再按文献库读取顺序为剩余保留键分配连续编号。`citations` 记录句子原文、保留键、匹配依据和置信度，发生键替换时用 `original_bibkey` 保留原键。仅能提供文献库映射时，`sentence_text` 为 `null`。契约字段齐全且证据、交叉引用和编号均通过校验时返回 `success`。局部解析问题、去重疑点与格式转换损失记入 `limitations`。

## 功能与保守策略

- 句级定位：优先解析已有显式引用；建议新引用时要求匹配键在句中出现，或题名/作者与句中文字有可审计的词项重合。低置信结果只列为候选。
- 编号重排：处理方括号数字引用及连续编号参考文献，保留数字区间语义；不识别 author–year 为数值引用。
- 去重：DOI 和规范化标题是强判据，作者+年只产生复核候选。冲突记录不自动合并。
- 格式转换：结构化记录保留未知 BibTeX 字段；纯文本 GB/T 7714 与 APA 解析是保守的，不足以无损恢复全部字段时明确报告。
- 来源核验：只核对输入内部的一致性、DOI 形式和证据可重切性，不声称完成在线数据库真实性验证。

## 自检

```bash
python scripts/selfcheck.py
```

自检覆盖编号连续、交叉引用解析、BibTeX round-trip、证据重切、保守去重和入口输出合同。失败时以非零状态退出。

也可校验已生成结果：

```bash
python scripts/verify.py result.json --input /input
```

## 已知限制

未接入 Crossref、PubMed 等外部数据库，不能把离线一致性检查等同于来源真实性核验。扫描版 DOCX/PDF、图片引文、宏定义复杂的 TeX、自由格式参考文献和自然语言跨文件指代仍需人工复核。句级建议不是语义事实核查；自动重排仅处理可确定的数字标记。
