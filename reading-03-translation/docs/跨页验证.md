# 跨页与跨栏验证

使用 NAACL 2019 的 BERT 会议版论文。PDF 共 16 个物理页（印刷页 4171–4186），PyMuPDF 识别出 16 个双栏页。下表按 PDF 图面检查每处翻页的末段和首段，主文、参考文献和脚注分别判断。图表可位于续段之前，脚注不充当正文末段。段号以区块 ID 表示，接续段在翻译计划中以 `+` 合成一个段号，各区间仍独立可重切。 [论文原件](https://aclanthology.org/N19-1423.pdf)

| 物理页 | 前页末段 | 后页首段 | 判定 | 版面依据 |
| --- | --- | --- | --- | --- |
| 1 → 2 | p001b011 | p002b001 | 接续 | 引言跨页续写掩码词预测，第一页底部会议信息单列。 |
| 2 → 3 | p002b013 | p003b019 | 接续 | 第 2.2 节断词续接，次页先排图 1。 |
| 3 → 4 | p003b029 | p004b001 | 断开 | 模型架构段结束，次页另起输入输出表示。 |
| 3 → 4 | p003b031 | p004b007 | 接续 | 脚注 4 从第 3 页右栏底接到第 4 页左栏底。 |
| 4 → 5 | p004b010 | p005b006 | 断开 | 次页图 2 后另起 NSP 与既有方法的关系段。 |
| 5 → 6 | p005b017 | p006b003 | 断开 | 分类损失段结束，次页表 1 后另起训练设置。 |
| 6 → 7 | p006b014 | p007b011 | 接续 | 第 4.2 节断词续接，次页先排表 2 和表 3。 |
| 7 → 8 | p007b028 | p008b005 | 接续 | 消融研究导语续接，次页先排表 5。 |
| 8 → 9 | p008b016 | p009b001 | 接续 | 第 5.2 节关于模型规模的论述续接。 |
| 9 → 10 | p009b020 | p010b001 | 断开 | 结论结束，次页进入参考文献。 |
| 10 → 11 | p010b044 | p011b001 | 断开 | Jernite 等的条目结束，次页另起 Joshi 等的条目。 |
| 11 → 12 | p011b049 | p012b001 | 接续 | Wang 等的 GLUE 参考文献条目续接，段首还含 p011b048。 |
| 12 → 13 | p012b041 | p013b028 | 接续 | 附录 A.1 的 MLM 收敛论述续接，次页先排图 3。 |
| 13 → 14 | p013b044 | p014b001 | 断开 | 同一列表跨页，次页以新的项目符号开始。 |
| 14 → 15 | p014b019 | p015b024 | 接续 | SST-2 数据集描述续接，次页先排图 4。 |
| 15 → 16 | p015b046 | p016b001 | 断开 | WNLI 描述结束，次页进入附录 C，脚注单列。 |

15 处翻页主阅读流，共 8 处接续、7 处断开、0 处重复段落，另有 1 处跨页脚注接续。复核的 9 处续接全部保留在同一个段号内。另确认并合并以下 8 处同页续段。

| 物理页 | 左栏末段 → 右栏首段 | 判定 |
| --- | --- | --- |
| 3 | p003b024 → p003b025 | 接续 |
| 5 | p005b010 → p005b011 | 接续 |
| 6 | p006b006 → p006b009 | 接续 |
| 7 | p007b014 → p007b021 | 接续 |
| 8 | p008b010 → p008b011 | 接续 |
| 9 | p009b004 → p009b016 | 接续 |
| 13 | p013b038 → p013b039 | 接续 |
| 16 | p016b008 → p016b019 | 接续 |

433 个正文区索引区块重组成 406 个计划单元。核验脚本检查每个区块在计划中出现一次、区间不重叠、页文本和区块文本切片一致，并核对每条接续记录的首尾锚点相邻。同一物理页的布局图、表格、参考文献可能由多个区块组成，406 是计划单元数。第 15 页图 4 有 4 个独立字符 `N / M / N / M` 在页文本中，原索引过滤了单字符块。该页已以 `column_ambiguous` 计入 `uncertainty`，限制在图内标签范围。全文运行只准备批次，译文和公式二维排版未全量核验。 [翻页计划与引文](../../work/review03/bert/result.json)

## 复跑

从任务目录运行。记录用 PyMuPDF 2.1 后端生成，脚本依赖当前 PDF 和该后端的区块编号。任务目录的 `work/cases/bert` 保留 PDF 与案例配置，PDF 的 SHA-256 为 `987545ffb087f1ece898142c403a516baeabeb70ce19089397fac6f7db12c3d4`。

```powershell
python -B skill/src/reproduce.py --input work/cases/bert --out work/review03/bert-before --work work/review03/run-bert-before --prepare
python -B work/review03/audit_layout.py --index work/review03/run-bert-before/blocks/index.json --scope work/review03/run-bert/scope.json
python -B skill/src/reproduce.py --input work/cases/bert --out work/review03/bert --work work/review03/run-bert
python -B work/review03/audit_layout.py --index work/review03/run-bert/blocks/index.json --result work/review03/bert/result.json
python -B skill/scripts/verify_quotes.py --result work/review03/bert/result.json
```

实测引文校验通过 1228/1228，含完整段落锚点及句级引文。 [版面核验脚本](../../work/review03/audit_layout.py)

## 三列表格夹具

指定夹具的第 1 页 Table 1 输出 `cols = 3`、4 行。表头为 `Sample`、`Temperature (K)`、`Susceptibility`，数据含原文小数点。12/12 格依照自己的物理页、区块和字符区间重切，含表格在内的引文校验通过 86/86。有题注但缺少边框或无法唯一重切的表格按 `table_structure_unclear` 记录。 [夹具结果](../../work/review03/table/result.json)

```powershell
python -B skill/src/reproduce.py --input 'D:\skill比赛\_作战\fixtures\case_table' --out work/review03/table --work work/review03/run-table
python -B skill/scripts/verify_quotes.py --result work/review03/table/result.json
python -B work/review03/check_table_fixture.py
```
