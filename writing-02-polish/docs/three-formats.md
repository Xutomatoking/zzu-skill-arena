# 三种稿件格式的本地验证

## S02d 机械修订验收

| 格式与案例 | 状态 | 改动句数 | 逐处改动 | 保真违规数 | 未改正文段落字节一致 | 耗时（秒） |
|---|---|---:|---:|---:|---:|---:|
| Markdown，NIST SI 定义短稿 | `success` | 3 / 8 | 7 | 0 | 2 / 2 | 0.0204 |
| LaTeX，NIST SI 定义与受保护公式 | `success` | 3 / 8 | 6 | 0 | 2 / 2 | 0.0176 |
| DOCX，温度传感器稳定性合成稿 | `success` | 0 / 16 | 0 | 0 | 5 / 5 | 0.0183 |

三例均使用无提案入口。改动句数取 `changes`，逐处改动数取 `change_log`，保真违规数取 `preservation.preservation_violations`，耗时取 `budget.elapsed_seconds`。

- Markdown 实测合并词间双空格、两次移除标点前空格、统一全角逗号、将句首 `in` 改为 `In`、删除 `in in` 中的重复词，以及首次展开 `SI`。7 处均有 `type` 和 `reason`，类别为语法、冗余或术语，理由均不超过 30 字。整稿与仅应用这 7 处修订的预期字节一致，引文和修改证据复核 9/9。[运行结果](../../work/s02d/md-out/result.json) · [句级四列表](../../work/s02d/md-out/sentence_diff.csv)
- LaTeX 保留 UTF-8 BOM、CRLF 行尾及公式块原字节。自检另验证 `Smith et al . (2020)` 的缩写点前空格可独立修复。[自检记录](../../work/s02d/selfcheck/evidence.json) · [LaTeX 运行结果](../../work/s02d/selfcheck/tex-out/result.json)
- DOCX 样例未命中规则，输出与解码后的原始文件逐字节一致，ZIP 完整性检查通过。自检中的另一个 DOCX 命中 6 处规则，并验证编辑后其他 OOXML 部件与未改段落的字节一致性。[样例运行结果](../../work/s02d/docx-out/result.json) · [DOCX 回写自检](../../work/s02d/selfcheck/docx-out/result.json)

```powershell
python -B skill/src/reproduce.py --input skill/examples/nist-si --out work/s02d/md-out --work work/s02d/md-work
python -B skill/src/reproduce.py --input skill/examples/docx-case --out work/s02d/docx-out --work work/s02d/docx-work
python -B skill/scripts/selfcheck.py --work work/s02d
python -B "D:\skill比赛\_作战\_shared\check_package.py" skill
```

## 上轮验收

| 格式与案例 | status | 改动句数 | 保真违规数 | 耗时（秒） |
|---|---|---:|---:|---:|
| Markdown，NIST SI 定义短稿，显式提案 | `success` | 2 / 8 | 0 | 0.0136 |
| LaTeX，NIST SI 定义与公式，无提案 | `success` | 2 / 8 | 0 | 0.0141 |
| DOCX，温度传感器稳定性合成稿，无提案 | `success` | 0 / 16 | 0 | 0.0239 |

保真违规数取 `preservation.preservation_violations`。耗时取 `budget.elapsed_seconds`，统计单次主脚本处理，不含准备、写提案和独立核验。

- **Markdown** 按 `SKILL.md` 第 1–3 步提取句清单、写提案并重跑。提案通过 JSON Schema 验证，`plan_sha256` 与句清单的实际 SHA-256 一致，两个句 ID 均来自句清单。对照表记录了两句的 `change_type` 和 `reason`。将两处预期改动应用于原稿后，所得字节与成品完全一致。另用独立目录执行 NIST SI 无提案验收，退出码为 0，`status=success`，0 处改动，耗时 0.0156 秒，成品与原稿逐字节相同。[提案](../../work/s02c/md-work/proposals.json) · [提案运行结果](../../work/s02c/md-out/result.json) · [无提案验收结果](../../work/s02c/nist-out/result.json)
- **LaTeX** 从已有样例派生测试输入，在正文加入词间双空格、标点前空格和重复的 `of`。无提案运行只修复这三处，涉及两句，每处均记录了 `type` 和 `reason`。将三处预期修复应用于原稿后，所得字节与成品完全一致，包括未改段落、公式块、UTF-8 BOM 和 CRLF 行尾。[测试输入](../../work/s02c/tex-input/draft.tex) · [运行结果](../../work/s02c/tex-out/result.json)
- **DOCX** 无提案验收退出码为 0。样例未命中机械规则，成品与 Base64 解码后的原始 DOCX 逐字节相同，ZIP 完整性和主文档 XML 解析均通过。本轮仅核验文件与结构。[运行结果](../../work/s02c/docx-out/result.json)

## 更早的验证记录

从各自的输入目录运行句锚点提取、候选生成、保真检查、原格式回写与契约输出，再核对四列 CSV、原文证据和未改段落。表中的保真告警数取 `rolled_back`，写入后的违规数取 `preservation_violations`。耗时取本轮各次 `result.json` 中的 `budget.elapsed_seconds`，单位为秒，覆盖主脚本从启动到写出结果文件前的处理。

| 格式与案例 | 未改段字节一致 | 告警数 | 写入后违规数 | 耗时（秒） | 修改句数 | 契约字段有值 | 原文证据通过 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Markdown · NIST SI 定义短稿 | 1/1 | 0 | 0 | 0.0126 | 2/8 | 8/8 | 8/8 |
| LaTeX · NIST SI 定义与受保护公式 | 1/1 | 0 | 0 | 0.0105 | 2/8 | 8/8 | 8/8 |
| DOCX · 温度传感器稳定性合成稿 | 2/2 | 0 | 0 | 0.0398 | 3/16 | 8/8 | 6/6 |

- **Markdown** 逐字节核对未改正文段，内置检查另覆盖改动区间以外的所有字节。[原稿](../examples/nist-si/draft.md) · [成品](../../work/p02-selfcheck/md-out/manuscripts/draft.md) · [结果](../../work/p02-selfcheck/md-out/result.json)
- **LaTeX** 逐字节核对未改正文段，另验证 UTF-8 BOM、CRLF 行尾数量及受保护的公式块。公式块内特意放入可命中编辑规则的字样，成品中该块完整保留。[原稿](../../work/p02-selfcheck/tex-input/draft.tex) · [成品](../../work/p02-selfcheck/tex-out/manuscripts/draft.tex) · [结果](../../work/p02-selfcheck/tex-out/result.json)
- **DOCX** 在 ZIP 部件解包后比较完整段落 XML，第 1、4 段逐字节相同，`word/document.xml` 之外的 16/16 个部件也逐字节相同。原稿和成品均由 `python-docx` 重新打开。示例在包内以 Base64 文本封装，入口解码原始 DOCX 字节，成品写出为 `.docx`。[原稿](../../work/p02-original/draft.docx) · [成品](../../work/p02-docx-out/manuscripts/draft.docx) · [结果](../../work/p02-docx-out/result.json) · [独立核验](../../work/p02-docx-work/evidence.json)

三种格式均产出可编辑稿件、四列 CSV 和契约 JSON。独立引文核验合计 22/22。自检另跑了一个最小 DOCX 样例来检查预览退化。该样例因当前环境缺少 LibreOffice 返回 `partial`，可编辑 Word 成品仍写出。本轮未核验合成稿的视觉分页。

## 复跑命令

从工作区根目录运行。自检命令会生成 LaTeX 输入并跑完 Markdown、LaTeX 与反例。

```powershell
python -B skill/src/reproduce.py --input skill/examples/docx-case --out work/p02-docx-out --work work/p02-docx-work
python -B skill/scripts/selfcheck.py work/p02-selfcheck
python -B skill/scripts/verify_quotes.py --input skill/examples/docx-case --result work/p02-docx-out/result.json
python -B work/p02-docx-work/verify.py
```

[Markdown、LaTeX 与反例自检记录](../../work/p02-selfcheck/evidence.json)
