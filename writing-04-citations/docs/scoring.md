# 评分对照

本表只说明实现位置与复跑方法，不预测得分。

实测值来自 [城市热暴露稿件案例](case-study.md)。落点以原句位置与引用键为单位逐条核对。编号同时核对修改稿和清单，去重 precision 按正确合并对数除以实际合并对数计算。

| 评分维度 | 对应文件与实现 | 复跑命令或检查点 | 实测值 |
|---|---|---|---|
| 完成度 | `src/reproduce.py` 按契约输出结构化结果 | 按案例命令复跑入口 | 10 条记录，12 条引用，9/9 个契约字段有值，`status=success` |
| 正确性 | `citeresolve.py` 区分确认和建议，`dedupe.py` 记录去重与复核决定 | 对照预期句子、引用键、重排稿和重复对 | 落点正确 12/12，编号错误 0/21，去重 precision 100%（1/1 对） |
| 完整性 | `renumber.py` 同步五类位置，格式转换报告字段差异 | 检查 `occurrences_by_zone`、`numbering_map` 和 `conversion.items[*].round_trip` | 覆盖 5/5 类位置，映射 9/9 个旧号，10 条记录往返差异 0 |
| 可核验 | 证据包含来源、行号、字符区间及原文，输入记录 SHA-256 | 用 `scripts/verify.py` 重切证据并比较输入哈希 | 离线证据校验问题 0，5/5 个来源哈希一致 |
| 使用增益 | 同一入口分析稿件和两份文献库，输出重排稿与审计结果 | 检查 `libraries`、`revised_text` 和输入清单 | 1 次调用读入 2 份库，输出覆盖 21 处编号的重排稿 |
| 创新 | 保留原句和匹配依据，逐对记录 DOI、题名及作者与年份 | 查看 `citations` 和 `deduplication.comparisons` | 11 条显式标记、1 条题名词项匹配，45/45 对有判据和理由 |
| 可靠 | 标准库离线运行，确定性输出，异常输入写入 `partial` 或 `failed` | 两次运行比较 `result.json`，并运行 `scripts/selfcheck.py` | 2 次运行字节差异 0，7/7 组自检通过 |
| 生态 | 命令行入口、JSON 结果、JSON Schema 和 MIT 许可证随包提供 | 运行共享包预检，查看 `schema/result.schema.json` | 23 个有效包文件，预检退出码 0 |
| GitHub 链接 | 当前本地技能包 | 查看包预检的链接提示 | 0 条仓库链接，预检保留 1 条警告 |

## 逐项复跑

```bash
# 文献解析
python scripts/bibparse.py references.bib --out parsed.json

# 句级引用定位
python scripts/citeresolve.py manuscript.md references.bib --out citations.json

# 数字编号同步与修改稿输出
python scripts/renumber.py manuscript.md --out renumbering.json --text-out revised.md

# 三级去重判据
python scripts/dedupe.py references.bib --out deduplication.json

# 格式转换与字段级 round-trip
python scripts/format_convert.py references.bib --target gbt7714 --out converted.json

# 总体自检
python scripts/selfcheck.py
```

上述文件名为调用占位符，不是随包提供的案例答案。运行前需替换为实际输入路径。

## 边界审查

自检不验证外部数据库中的文献真实性。GB/T 7714 和 APA 纯文本转换可能损失未渲染字段，输出中的 `zero_field_loss=false` 和缺字段列表必须保留，不得改写成“无损”。
