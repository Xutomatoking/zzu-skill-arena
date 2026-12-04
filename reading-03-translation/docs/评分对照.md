# 评分对照

权重及各项子分值见 [rubric.json](rubric.json)，依据官方赛题 API 的 `content` 字段。 [官方赛题](https://play.bohrium.com/api/challenges/product-arena-01-5a9928c1)

| 评分项 | 分值 | 证据 |
|---|---:|---|
| 实际效果 | 40 | `result.json` 的逐段译文、译法依据、术语报告 |
| 使用增益 | 25 | 相同范围的锁定组与对照组，比较术语命中、段落完整、字串保留率和脚本耗时 |
| 创新 | 15 | `batch.json` 计划指纹、冻结术语回填与区间双向重切 |
| 可靠 | 10 | `selfcheck.py` 和空 PDF、截断 PDF 演练 |
| 生态 | 10 | `SKILL.md`、开源组件许可和可复现示例 |
| 附加 | 5 | 本轮未提供已发布的本技能仓库链接 |

输入、执行命令和指标口径见 [复现示例](../examples/README.md)。
