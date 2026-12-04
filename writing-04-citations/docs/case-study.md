# 夏季街区热暴露稿件引用审计

`examples/realistic/draft.md` 是一份夏季街区热暴露观测方案示例。`refs.bib` 有 10 条记录，来自 8 篇已发表文献，其中两篇各有一条模拟的重复导出记录。保留了题名大小写及 DOI 写法差异，以检验自动合并的依据。

| 核验项 | 实测结果 | 结果字段 |
|---|---|---|
| 句级引用 | **12 条**，覆盖正文 8 句、图注 1 处、表注 1 处、附录 2 处。12 条均为 `confirmed`，各有 `basis` 和原文证据。 | `citations` |
| 去重 | 45 对比较中，**合并 2 对**，其余 43 对判为不同记录。 | `deduplication.comparisons`、`deduplication.merged_groups` |
| 编号同步 | **编号错误 0 处**。逐项核对 12 处引文和 8 项文末条目，完整映射 8 个旧编号。 | `numbering_map`、`renumbering` |
| BibTeX 往返 | 10 条记录的**字段差异数为 0**，缺失字段数为 0。 | `conversion.items[*].round_trip` |
| 离线复验 | `status=success`，独立校验问题数为 0，两次运行的 `result.json` 逐字节一致。 | `status`、`verification` |

旧号到新号的完整映射为 `1→4`、`2→2`、`3→6`、`4→1`、`5→8`、`6→7`、`7→3`、`8→5`。图注首次引入旧号 6，附录首次引入旧号 5。

| 合并记录 | 判据 |
|---|---|
| `oke1982energy`、`oke1982energy_export` | 去掉 DOI URL 前缀后与原记录完全一致，题名仅有大小写差异。 [Wiley 出版记录](https://rmets.onlinelibrary.wiley.com/doi/10.1002/qj.49710845502) |
| `shandas2019heat`、`shandas2019heat_export` | DOI 统一为小写后完全一致，题名仅有大小写差异。 [Climate 出版记录](https://www.mdpi.com/2225-1154/7/1/5) |

在仓库根目录复跑。

```powershell
python -B skill/src/reproduce.py --input skill/examples/realistic --out work/s04c/out --work work/s04c/trace
python -B skill/scripts/verify.py work/s04c/out/result.json --input skill/examples/realistic
python -B 'D:\skill比赛\_作战\_shared\check_package.py' skill
```

包检实测计入 22 个文件，退出码为 `1`。唯一阻断项是示例要求的 `refs.bib` 扩展名超出脚本允许范围。另有一条缺少 `GITHUB_URL.txt` 的警告。
