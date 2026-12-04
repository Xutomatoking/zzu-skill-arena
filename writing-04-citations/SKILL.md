---
name: reference-citation-manager
description: Manage references and citations in manuscript tasks, including sentence-level bibkey placement, synchronized numeric citation renumbering across body text/references/figure captions/table notes/appendices, conservative DOI/title/author-year deduplication, GB/T 7714–APA–BibTeX conversion with round-trip checks, source consistency verification, and deterministic result.json generation from case.json and task.md. Use for BibTeX, RIS, JSON, Markdown, TeX, or DOCX reference-library cleanup and citation audits; not for ordinary prose editing or citation-style explanations that do not process supplied files.
---

# 参考文献与引用管理

## 职责边界

处理用户提供的稿件与文献库，生成可重切、可复核的定位、映射和校验结果。仅解释引用规则、修改普通行文或不涉及引用文件时，不使用本技能。

## 标准流程

1. 读取 `case.json` 和 `task.md`，逐项登记 `output_contract` 的原始字段名；字段名不得翻译或改写。
2. 盘点输入稿件和 `.bib/.ris/.json` 文献库。JSON 仅按文献库解析；`case.json` 不作为文献来源。
3. 用 `scripts/bibparse.py` 解析并保留原始字段、记录区间和解析错误。无法确认的元数据保持缺失或 `unverified`，不得补造 DOI、作者、年份、页码。
4. 引用定位分两步。先运行带 `--prepare` 的入口，读取工作目录的 `citations.json`。逐点核对 `sentence_id`、`sentence_text` 和候选的 `bibkey`、`reason`，再结合文献库判断哪篇文献支持具体论断。候选为空或不合适时可查阅同一输入的文献库。只绑定到具体句子，有歧义的段末标记留待复核。
5. 将判定写入同一工作目录的 `bindings.json`。每个句子可提交一个 bibkey。按实际证据选择 `题名词项`、`显式标记` 或 `方法名` 作为 `basis`。有明确依据时用 `high`，存疑但可提出候选时用 `low`，后者进入复核。证据不足时可省略该句。文件形如：

   ```json
   {"bindings":{"draft.md:s0001":{"bibkey":"example2020","basis":"方法名","confidence":"high"}}}
   ```

6. 去掉 `--prepare`，用相同的输入和工作目录重跑入口。脚本验证句子 ID、bibkey、依据和置信度。使用绑定文件时，未绑定的句子只沿用原稿的显式引用，词项匹配留在候选文件中。缺少绑定文件时，入口按规则定位引用，逐条记录 `basis`，并在 `limitations` 中说明未用 agent 绑定。有效绑定进入引用结果，已确认项决定文献库编号的首次出现顺序。入口同时调用下列模块。
   - `renumber.py`：按首次出现顺序建立 old→new 映射，同步正文、文末列表、图注、表注、附录，检查连续性。
   - `dedupe.py`：依次评估 DOI、规范化标题、作者+年；前两级可给出高置信合并，作者+年单独命中仅列为候选，存疑不合并。
   - `format_convert.py`：在结构化记录间转换并渲染 GB/T 7714、APA、BibTeX；执行字段级 round-trip，缺失字段单列。
   - `verify.py`：只进行离线一致性和证据核验；外部真实性无法确认时标记 `unverified`，冲突标记 `conflict`。
7. 运行 `scripts/selfcheck.py`，再用 `scripts/verify.py` 检查 `result.json`。所有证据须满足 `text[char_start:char_end] == quote`。
8. 结果至少包含 `case_id`、`status`、`sources`、`uncertainty`、`change_log`，并逐一补齐 `output_contract` 中的字段。有可读稿件时，将改稿 `revised.md` 和按文献库编号排序的 `references.bib` 写入输出目录，并在 `result.json` 的 `revised` 字段记录相对路径。契约字段均有值且核心产物通过离线校验时可返回 `success`，提供的绑定文件如有问题则记录在 `uncertainty`。局部解析、格式转换和重复项复核问题写入 `limitations`。必填值缺失、核心输入不可读或产物无法校验时返回 `partial` 或 `failed`。

## 入口与复跑

```bash
python src/reproduce.py --input /input --out /app/output --work /app/work --prepare
# 核对 /app/work/citations.json 并写入 /app/work/bindings.json
python src/reproduce.py --input /input --out /app/output --work /app/work
python scripts/selfcheck.py
```

所有路径由命令行参数传入。入口只使用 Python 标准库，不访问网络。输入和绑定相同时，复跑的输出字节应一致。稿件或文献库修改后，重新准备并复核绑定。

## 交付约束

- 不携带具体案例的预制答案，不修改输入文件。
- 结论同时给出 `source_file`、字符区间、原文切片；可用时附行号。
- 编号重排不得用全局数字替换；引用定位不得把存疑匹配当作确定匹配。
- 格式化文本不承诺恢复未在文本中出现的字段；结构化转换保留原始字段并明确报告缺失项。
