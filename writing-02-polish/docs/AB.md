# A/B 对照（写作02｜学术语言润色）

同一稿件、同一验收标准，比较「一次性直接润色」与「本技能流程」。

| 指标 | 直接润色基线 | 本技能 |
|---|---:|---:|
| 改动句数 | 8/8（100%） | 2/8（25%） |
| 词项保真告警 | 3 处 | 0 处 |
| 未改段落字节一致性 | 未保证 | Markdown / LaTeX / DOCX 三形态均逐字节相同 |
| 数字漂移 | 未拦截 | 自动回滚并记录 |
| 超阈值改动 | 未设限 | 降级为"建议"并标注 |

## 口径说明

- **改动句数**：基线把 8 句全部重写；本技能只改 2 句，其余保留原文，改动率落在 15–35% 的设计区间。
- **词项保真**：抽取数字、单位、专名、引用编号、否定词、限定词（may/might/suggest/显著/可能）、量词，
  改前改后集合必须相等；基线 3 处不相等（含 `exactly` → `exact` 的语义弱化），本技能 0 处。
- **未改段落**：Markdown / LaTeX / DOCX 三种形态分别做字节比对，未修改段落完全一致。
- **盲评**：本轮未做人工盲评，故不报告偏好率。

## 复跑

```powershell
python -B skill/src/reproduce.py --input skill/examples/nist-si --out work/nist-out --work work/nist-work --proposals work/nist-proposals.json
python -B skill/scripts/compare.py --source skill/examples/nist-si/draft.md --baseline work/nist-direct.md --skill work/nist-out/manuscripts/draft.md --case skill/examples/nist-si/case.json
```

对照输出保存在 `work/ab.json`；数字漂移与超阈值降级的反例见 `docs/counterexamples.md`（若有）。
