# 评分对照（阅读01｜文献文档解析）

对应官方评分表（100 分 + GitHub 5 分）。每行：评分点 → 证据 → 复跑命令。只写跑过的。

| 评分项 | 分值 | 本包证据 | 复跑 |
|---|---:|---|---|
| 实际效果·完成度 | 15 | `result.json` 六个契约字段全非空：正文 442、章节 8、表格 3、公式 66、证据 442、不确定项 4 | `python skill/src/reproduce.py --input <case> --out <out> --work <work>` |
| 实际效果·正确性 | 15 | 每条证据带 `page_index/block_id/char_start/char_end/quote`；`verify_quotes.py` 重切 | `python skill/scripts/verify_quotes.py --blocks <work>/blocks/index.json --result <out>/result.json` |
| 实际效果·完整性 | 5 | 章节树 8 个（标题 + 段落）；表格 3 张（13×5、35×5、7×8）；公式 66 条 | 看 `result.json` |
| 实际效果·可核验性 | 5 | `schema/result.schema.json` 校验通过；引文可重切 | 用 jsonschema 校验 `result.json` |
| 使用增益·质量 | 15 | 高密度表格页：不抽表格时该页只能给正文；本包给出 cell 级结构 | `work/review01_acceptance` 对照 |
| 使用增益·效率 | 5 | 纯规则、0 次模型请求；单篇 18 页约数秒 | 计时 |
| 使用增益·可验证性 | 5 | 同输入两次 `result.json` 完全一致（已验） | 连跑两次 diff |
| 创新·新增能力 | 5 | 词级 bbox 列聚类（`derive_tables.py`）；章节由标题块推导并标 `inferred` | 见 `derive_tables.py` |
| 创新·方法改进 | 5 | 推断字段全带 `basis` 与 `inferred`，不假装人工确认 | `result.json` 的 `inference` |
| 创新·证据 | 5 | 无表时输出"未检出"占位而不是 null；有表时给 cells | `_作战\fixtures\case_table` |
| 可靠·易用 | 3 | 一条命令；`SKILL.md` 写清流程与退化 | — |
| 可靠·稳定 | 4 | 空/坏/截断/混杂 PDF 分别返回 `failed`/`partial`，不崩 | `work/tmp/{blank,enc,mal,mixed}` |
| 可靠·异常 | 3 | `undetermined` 带 code（`column_order_unverified`、`table_structure_unclear`） | 同上 |
| 生态·文档 | 3 | `SKILL.md`、`README.md`、`docs/judges-guide.md`、本文件 | — |
| 生态·复用 | 4 | 换 PDF 即用；`schema/` 可校验他人产出 | — |
| 生态·推广 | 3 | `GITHUB_URL.txt`（待填） | 未登录打开 |
| GitHub | +5 | `GITHUB_URL.txt` 第一行 | 未登录浏览器打开 |

## 已知边界（不隐瞒）

- 只在本机 1 篇真实论文 + 1 个合成双栏表格夹具上验证；平台 3 个固定案例未跑。
- 2 页 `column_order_unverified`（栏序判不出），已写入不确定项，不强行排序。
- 扫描件无文字层：**没有 OCR**，如实报 `no_text_layer`。
- 跨页续表：能识别"未确认"，但未做到自动合并。
