# 术语一致性报告

以 BERT 会议版的 12 个单元实测。标题、摘要、正文、图注和结论分别包含 1、2、5、3、1 个已译单元。冻结词表命中产生 35 个术语占位符，译文逐一通过校验并回填。原文引文重切通过 42/42。 [样本结果](../../work/review03/matrix/result.json)

每格为「冻结译名 · 译文实见次数 / 原文应见次数」。应见次数按冻结英文词条匹配，兼容 PDF 的 `ﬁ` 连字，词形变化单独反映在实见次数中。`0 / 0` 表示样本该位置无命中。匹配数逐段按应见次数封顶，因此额外出现无法补偿别段的缺失。

| 原文术语 | 标题 | 摘要 | 正文 | 图注 | 结论 |
| --- | --- | --- | --- | --- | --- |
| BERT | BERT · 1 / 1 | BERT · 4 / 4 | BERT · 3 / 3 | BERT · 3 / 3 | BERT · 0 / 0 |
| pre-training | 预训练 · 1 / 1 | 预训练 · 1 / 0 | 预训练 · 3 / 2 | 预训练 · 3 / 2 | 预训练 · 2 / 1 |
| language understanding | 语言理解 · 1 / 1 | 语言理解 · 0 / 0 | 语言理解 · 0 / 0 | 语言理解 · 0 / 0 | 语言理解 · 1 / 1 |
| bidirectional | 双向 · 1 / 1 | 双向 · 2 / 2 | 双向 · 2 / 2 | 双向 · 0 / 0 | 双向 · 1 / 1 |
| question answering | 问答 · 0 / 0 | 问答 · 2 / 2 | 问答 · 1 / 1 | 问答 · 0 / 0 | 问答 · 0 / 0 |
| fine-tuning | 微调 · 0 / 0 | 微调 · 1 / 0 | 微调 · 1 / 1 | 微调 · 5 / 4 | 微调 · 0 / 0 |
| Transformers | Transformer 模型 · 1 / 1 | Transformer 模型 · 1 / 1 | Transformer 模型 · 0 / 0 | Transformer 模型 · 0 / 0 | Transformer 模型 · 0 / 0 |

## 六处计数差异

- 摘要 · `pre-training`。`pre-trained` 译作「经过预训练」，实见多 1 次。 [p001b005](../../work/review03/matrix/bilingual.md#para-p001b005)
- 摘要 · `fine-tuning`。文字层中的 `ﬁnetuned` 译作「进行微调」，实见多 1 次。 [p001b005](../../work/review03/matrix/bilingual.md#para-p001b005)
- 正文 · `pre-training`。`pre-trained architecture` 译作「预训练架构」，实见多 1 次。 [p003b024+p003b025](../../work/review03/matrix/bilingual.md#para-p003b024-p003b025)
- 图注 · `pre-training`。`pre-trained model parameters` 译作「预训练参数」，实见多 1 次。 [p003b018](../../work/review03/matrix/bilingual.md#para-p003b018)
- 图注 · `fine-tuning`。`ﬁne-tuned` 译作「进行微调」，实见多 1 次。 [p003b018](../../work/review03/matrix/bilingual.md#para-p003b018)
- 结论 · `pre-training`。`pre-trained model` 译作「预训练模型」，实见多 1 次。 [p009b020](../../work/review03/matrix/bilingual.md#para-p009b020)

## 复跑

从任务目录直接使用当前冻结词表与译稿。运行后查看 `result.json` 的 `term_report`，或打开同目录下的 `terminology-report.md`。JSON 的每个差异保留段号、次数、原因和双语段落链接。自动报告指出译名出现不足或过量，上面六条给出了此次逐段复核的具体词形。

```powershell
python -B skill/src/reproduce.py --input work/cases/bert --out work/review03/matrix --work work/review03/run-matrix
python -B skill/scripts/verify_quotes.py --result work/review03/matrix/result.json
```

可复用 `scope.json` 中的 `position` 显式标记标题、摘要、正文、图注或结论。缺失时根据段落类型和章节名称归类。实际审核应同时查看报告中的已译单元数、应见次数和差异。
