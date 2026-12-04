# 可复现样例（真实公开论文）

本题的正式案例由平台在评测时挂载，作者没有可再分发的正式材料；本目录因此**不提供组织方案例**，
也不用自造案例充数。

可复现的最小样例换成一篇真实、开放获取的论文：

| 项 | 值 |
|---|---|
| 论文 | *Towards a quantum ruby lattice antiferromagnet* |
| 来源 | arXiv:2612.02449（cond-mat.str-el） |
| 许可 | arXiv 开放获取（以 arXiv 页面标注为准） |
| 页数 | 18 |
| 版式 | 双栏（第 9–17 页为双栏正文），第 11、18 页为单栏补充材料页 |
| SHA256 | `1abe08918b1078bbae52a4b8122309720f24d9aaba77bcb686314faf27e4f238` |

## 取得材料

```bash
python3 examples/fetch_sample.py --out .check/fixtures
```

## 最小流程

```bash
python3 ../src/reproduce.py --input <含 case.json 与 paper.pdf 的目录> --out /tmp/out --work /tmp/work
python3 ../scripts/verify_quotes.py --blocks /tmp/work/blocks/index.json --result /tmp/out/result.json
```

## 人工标注的阅读顺序真值（13 条约束）

标注方式：`pdftoppm -f N -l N -png -r 80` 渲染页面后逐段阅读，只记录"哪段必须在哪段之前"。
`strict=true` 要求前段所在块先于后段所在块。`false` 允许同块，同时要求前段的字符起点小于后段。包内检查器包含故意反转同块摘录的控制用例。

| 页 | 前 | 后 | strict | 依据 |
|---|---|---|---|---|
| 2 | `FIG. 2.` | `these predictions has` | 是 | 题注在正文之上 |
| 2 | `these predictions has` | `In a previous work` | 否 | 同段续写 |
| 2 | `In a previous work` | `In this Letter we report` | 否 | 同段续写 |
| 2 | `Synthesis and crystal structure` | `ples of CsBaTi` | 是 | **左栏末尾 → 右栏开头**（拦跨栏串序的关键约束） |
| 2 | `ples of CsBaTi` | `Geometrically, the distortion` | 否 | 右栏同段 |
| 3 | `TABLE I. Nearest-neighbour` | `of the ruby lattice is weak` | 是 | 表格在正文之上 |
| 3 | `of the ruby lattice is weak` | `Experimental characterization` | 否 | 同栏续写 |
| 3 | `Experimental characterization` | `1.3 K a weak additional anomaly` | 是 | 左栏末段 → 右栏续文 |
| 3 | `1.3 K a weak additional anomaly` | `H =` | 是 | 公式在段后 |
| 11 | `Supplementary Table 2` | `We extrapolate the fitted lattice` | 是 | 补充材料页：题注 → 表 → 正文 |
| 11 | `We extrapolate the fitted lattice` | `(S4)` | 是 | 公式号在正文之后 |
| 11 | `(S4)` | `CLASSICAL MAGNETIC ORDER` | 是 | 节标题在公式之后 |
| 11 | `CLASSICAL MAGNETIC ORDER` | `Ordering vector and spin structure` | 是 | 二级标题紧随其后 |

另有一条版式真值：**第 11 页是单栏页**（两张大表通栏、正文通栏）。栏检测把它判成双栏即为错。

## 这些真值的边界

- 只覆盖 3 页、13 条约束，是**顺序约束抽样**，不是全页逐块对齐的完整性指标；
- Q2 使用一张独立的两页合成表，预期 3 列 5 行。核对合并后的单元格内容及逐格重切。
  真实论文的复杂表格没有完整的逐格真值标注。
- 论文版本更新会导致 SHA256 变化，届时必须重新下载并重新标注，不得沿用旧标签。
