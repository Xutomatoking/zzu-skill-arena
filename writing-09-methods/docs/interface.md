# 材料和证据接口

脚本需要 Python 3.10 或更新版本，仅使用标准库。调用方阅读材料、判断证据语义并编写[章节稿](../SKILL.md)，入口脚本重切证据、检查数值并组装产物。

- UTF-8 日志、配置、代码和说明可直接引用。`--prepare` 生成带 `E1` 等编号的工作索引。每条切片包含文件、从 1 开始的行号和段号 `paragraph_id`、`char_start`、`char_end` 及 `quote`。段落以空行分隔。字符偏移为文件内从 0 开始的左闭右开区间，计数时去掉 UTF-8 BOM 并保留原换行。旧版 `--ledger` 清单仍支持以行号定界、用 LF 拼接的引文。
- 对 PDF、Office、图片和复杂表格，用运行环境的工具逐页提取和核查。可在工作目录建立材料镜像，复制原始 case.json 和 task.md，加入提取底稿，再将镜像传入 --input。定位应同时记下原文件名与真实页、表或图号，提取底稿应随结果保留或可重建。
- 参数证据使用 `subject` 标明作用对象及必要的运行条件，`value` 保留材料字面形式。`unit` 使用引文中的单位原写法，已知无量纲时填 `dimensionless`，材料不足以确定时填 `not_reported`。旧版证据可省略 `unit`，输出记为 `not_reported`。
- `result.json` 的 `facts` 同时保留已核验的章节陈述和规则抽取的原文事实。每条的 `quote` 是首条原文引文，`source` 数组保留所有可重切的引文和段号 `paragraph_id`。
- `result.json` 的 `parameters` 每项包含 `name`、`value`、`unit`、`subject` 和 `source`。每个来源包含原文的 `paragraph_id`、`quote`、文件名 `file` 和定位 `locator`。段号按文件从 1 开始计算。
- `result.json` 的 `six_elements` 与 `six_elements.json` 均使用 `steps`、`setup`、`parameters`、`datasets`、`controls` 和 `reproducibility` 六个非空数组。无证据的类别含一条 `status` 为 `not_reported` 且带 `reason` 的记录。分章节的表格位于 `result.json` 的 `six_element_sections`。
- `result.json` 的 `comparisons` 每项包含 `name`、`groups`、`test` 和 `source`。组内统计字段为 `label`、`n`、`mean`、`sd`，检验字段为 `name`、`statistic`、`df`、`p`。无法取得的值用 `not_reported`，原因见 `limitations`。章节中对照段落的原文与数值定位见 `comparison_evidence`。
- 数值检查验证阿拉伯数字在对应证据里逐字出现。单位、语义、中文数词、复杂公式及跨页表格需要调用方复核。
- 准备阶段保留非空材料行以供章节作者选择出处。找不到 `chapter.json` 时，规则路径汇总可核验片段并返回 `partial`。材料缺失、损坏、乱码或定位出界时继续产出可验证部分。
- 脚本可映射常见字段。定制字段、嵌套类型和特定产物需要依据原契约复核及补齐，未知值保留 null。
