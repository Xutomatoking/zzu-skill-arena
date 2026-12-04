# 评分对照（写作09｜方法与实验章节写作）

对应官方评分表（100 分 + GitHub 5 分）。每行：评分点 → 证据文件 → 复跑命令。
**只写跑过的**；没测的标"待平台实测"。

| 评分项 | 分值 | 本包证据 | 复跑 |
|---|---:|---|---|
| 实际效果·完成度 | 15 | `result.json` 含 7 个契约字段；`chapter.md` 方法与实验两节齐全 | `python skill/src/reproduce.py --input skill/examples/digits --out <out>` |
| 实际效果·正确性 | 15 | `evidence.json`：10 条引文全部原文重切；6 处数值均带 source（图号/表号/配置键） | `python skill/scripts/verify_quotes.py --input skill/examples/digits --result <out>/result.json` |
| 实际效果·完整性 | 5 | 六要素表：步骤/设置/参数/数据集/对照/复现与限制；缺失项写"材料未提供" | 看 `six_elements.json` |
| 实际效果·可核验性 | 5 | 每条事实带 `page/block/char_start/char_end/quote` | 同上 |
| 使用增益·质量 | 15 | `docs/AB.md`：直接生成 vs 要素驱动（要素覆盖、无源数值数） | 按 AB 命令 |
| 使用增益·效率 | 5 | 从证据清单生成+校验 0.70 秒，0 次模型请求 | `REPORT.md` 计时 |
| 使用增益·可验证性 | 5 | 同输入两次结果一致 | 连续跑两次 diff |
| 创新·新增能力 | 5 | 数值溯源 + 冲突双写（`conflict`）+ 缺口清单 | `docs/interface.md` |
| 创新·方法改进 | 5 | 要素驱动生成：先建六要素表，再写正文 | 同上 |
| 创新·证据 | 5 | 无源数值被拦截（`unsourced_numbers=0`） | `selfcheck.py` |
| 可靠·易用 | 3 | 一条命令 + 示例 `examples/digits` | — |
| 可靠·稳定 | 4 | 缺文件/坏编码/坏 JSON 返回 `partial` 或 `failed` | `selfcheck.py` |
| 可靠·异常 | 3 | `status` + `uncertainty` 双通道 | — |
| 生态·文档 | 3 | `SKILL.md` / `README.md` / `docs/interface.md` / 本文件 / `LICENSE.txt` | — |
| 生态·复用 | 4 | 换数据集只需改 `case.json` 与 `evidence.json`；schema 可校验 | — |
| 生态·推广 | 3 | `GITHUB_URL.txt`（待填仓库地址） | 未登录打开 |
| GitHub 链接 | +5 | `GITHUB_URL.txt` 第一行 | 未登录浏览器打开 |

## 已知边界

- 平台 3 个固定案例未本地复现；本轮用 scikit-learn digits 公开案例跑通 1 个。
- 对照模型版本在材料缺失时保留 `null`，不补编。
- 限制只写具体失效场景（如"图像布局或采集来源变化时不适用"），不写套话。
