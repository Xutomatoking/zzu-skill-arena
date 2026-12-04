# 术语锁定 A/B 对照

沿用首轮本地实测。两组使用同一篇 arXiv:2612.02449、同一选译范围（物理第 10 页的补充材料第 2、3 节和补充图 1 图注）及同一保护字串机制。锁定组由脚本回填冻结译名，对照组由宿主自由翻译术语。

| 指标 | 锁定组 | 对照组 |
| --- | ---: | ---: |
| 冻结译名命中 | 10/10（100%） | 7/10（70%） |
| 段落完整率 | 5/5（100%） | 5/5（100%） |
| 受保护字串保留率 | 11/11（100%） | 11/11（100%） |
| 最终脚本耗时 | 0.644 秒 | 0.576 秒 |

术语以原文出现次数为分母，逐段计数并按该段的预期出现次数封顶。段落以选译单元为分母，统计通过校验且有译文和译法依据的单元。保护字串按出现次数计数，含数字、单位、公式和编号。耗时取 `result.json` 的 `run.seconds`，覆盖最终脚本运行，不含宿主撰写译稿与单独引文审计。分组端到端耗时未测。以上为单个案例的本地对照。

从项目根目录执行下列 PowerShell 命令。复用 `work/cases/ruby-ab` 中的 PDF、词表和两份译稿，使用首轮的 PyMuPDF 区块编号。每次运行的实际耗时会波动。

```powershell
$ab = Join-Path $env:TEMP ('reading03-ab-' + [guid]::NewGuid().ToString('N'))
python -B skill/src/reproduce.py --input work/cases/ruby-ab --out "$ab/locked-out" --work "$ab/locked-run"
python -B skill/src/reproduce.py --input work/cases/ruby-ab --out "$ab/baseline-out" --work "$ab/baseline-run" --baseline
foreach ($group in 'locked', 'baseline') {
    $result = Get-Content -Raw -Encoding UTF8 "$ab/$group-out/result.json" | ConvertFrom-Json
    [pscustomobject]@{ Group = $group; Status = $result.status; Metrics = $result.metrics; Seconds = $result.run.seconds } | ConvertTo-Json -Depth 4
}
```

首轮实测记录见 [锁定组结果](../../work/out-ruby/result.json) 和 [对照组结果](../../work/out-baseline/result.json)。

## 盲评说明

题单含 **12 对同段译文**。其中 5 对来自首轮对照，另有 7 对来自 BERT 论文的选译单元，覆盖摘要、引言、正文、图注和结论。新增锁定组复用术语矩阵译文，对照组由本轮宿主根据同段原文自由翻译，并通过 `--baseline` 回填数字与编号等受保护字串。上表的自动指标只覆盖首轮 5 对。**当前人工评了 0 段。** [匿名题单](../../work/blind/blind-sheet.md) · [BERT 锁定组](../../work/review03/matrix/result.json) · [BERT 对照组](../../work/blind/bert-baseline/output/result.json)

题目顺序和每题的 A/B 位置均已随机打乱。评审只领取匿名题单，逐题对照原文，选择 A、B 或平手，并引用具体词句说明理由。比较时检查四项。

- **术语一致性**。同一概念的译名在题内是否一致，相关术语是否区分准确。
- **指代**。代词或省略成分指向的对象是否清楚，句间关系是否保留。
- **否定**。否定、例外和限定词的作用范围是否准确。
- **数字**。数值、正负号、单位、版本、图表编号和增幅是否对应原文。

收齐评审记录后，主持人用分组密钥解盲，按锁定组胜、对照组胜、平手、未评四项汇总，并保留判断理由。 [分组密钥](../../work/blind/answer-key.json)

从项目根目录复跑新增对照组，核验 7 段的数字等受保护字串和引文。

```powershell
$bert = 'work/blind/bert-baseline'
python -B skill/src/reproduce.py --input work/cases/bert --out "$bert/output" --work $bert --baseline
python -B skill/scripts/verify_quotes.py --result "$bert/output/result.json"
```
