# 保真反例集

本轮将 8 条独立的单句候选送入正常回写入口。每条候选都标为低风险，句内改动比例均在 35% 以内。自检逐条核对审计中的 `rolled_back`、保护字段和成品句子，并比较整份稿件的字节。

| 注入 | 实际候选句 | 是否拦截与命中字段 | 回滚后成品句 |
|---|---|---|---|
| 限定强度 `may` → `will` | The sensor will drift during calibration. | 是，`hedges` | The sensor may drift during calibration. |
| 数字 `0.5` → `0.50` | The mean deviation was 0.50. | 是，`numbers` | The mean deviation was 0.5. |
| 图表指向 `Fig. 2` → `Fig. 3` | The calibration curve is shown in Fig. 3. | 是，`numbers`、`references` | The calibration curve is shown in Fig. 2. |
| 引用编号 `[12]` → `[13]` | The protocol follows the published method [13]. | 是，`numbers`、`citations` | The protocol follows the published method [12]. |
| 结论强度 `significant` → `substantial` | The observed difference was substantial. | 是，`hedges` | The observed difference was significant. |
| 单位 `mg` → `g` | The sample mass was 5 g. | 是，`units` | The sample mass was 5 mg. |
| 删除否定词 `not` | The sample did contain copper. | 是，`negation` | The sample did not contain copper. |
| 量词 `all` → `some` | The analysis included some samples. | 是，`quantifiers` | The analysis included all samples. |

实测拦截并回滚 **8/8** 条，实际写入 **0/8** 条，成品与输入整文件逐字节相同。每行对应 `draft.md#p1:s1` 至 `draft.md#p8:s1` 的一条审计记录。数字采用字面签名，因此同值的精度写法变化也会触发回滚。

```powershell
python -B skill/scripts/selfcheck.py work/p02-selfcheck
```

[注入候选](../../work/p02-selfcheck/injections.json) · [回滚审计](../../work/p02-selfcheck/injections-out/result.json) · [逐句成品核验](../../work/p02-selfcheck/evidence.json) · [回滚后稿件](../../work/p02-selfcheck/injections-out/manuscripts/draft.md)
