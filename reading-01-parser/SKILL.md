---
name: scientific-pdf-parser
description: 解析科研 PDF 的正文、章节、题注、公式、参考文献及可辨认表格片段，交付附物理页码、区块和可重切引文的结构化 JSON。用于文献文档解析、单双栏阅读顺序、扫描页或乱码定位，以及挂载 PDF 并提供 case.json 输出契约的案例。
---

# 科研 PDF 版面解析

1. 读案例的 `case.json` 和 `task.md`。确定每篇 PDF、必答字段和输出路径。用案例实际字段名，保留中英文原拼写。
2. 执行准备命令。使用 Python 3.9+。优先用 Poppler 的 `pdftotext`，缺少时尝试已安装的 PyMuPDF。可用 `PDFTOTEXT` 指定 Poppler 可执行文件。
3. 读 `/app/work/blocks/index.json` 的 `sources`、`blocks` 和 `auxiliary_blocks`。按来源、物理页、`order` 阅读。先查每页 `usable_for_sequencing` 与来源 `geometry`。仅在页序可信时组装正文。页眉、页脚及边栏在辅助索引中。
4. 按 [抽取 Prompt](prompts/extract.md) 处理任务需要的语义字段，按 [表格 Prompt](prompts/table.md) 核对题注、表内结构或续表。将 JSON 写到 `/app/work/answers.json` 后重跑准备命令。每个案例使用独立工作目录。
5. 交付前运行校验命令，核对 `ok`、`status`、必答字段和 `undetermined`。出现 `answers_invalid` 时按报告修正，无法定位的字段写入未判定。报告分别给出逐字绑定字段数和只验留痕的推断字段数。零条证据时校验失败。

```bash
python3 src/reproduce.py --input /input --out /app/output --work /app/work
python3 scripts/verify_quotes.py --blocks /app/work/blocks/index.json --result /app/output/result.json
```

## 锚点与交付物

- `result.json` 顶层保留案例契约字段及标准状态。首次运行产出带锚点的有序正文区块，并依据词框投影抽取可辨认表格。契约要求章节或公式时，首次运行也给出供复核的规则推断。缺失字段、空白字符串、空数组和空对象进入未判定。数值 `0` 和布尔值 `false` 是有效值。
- 首页规则提取题名、作者与相邻单位和摘要。页眉页脚收录在 `content.running_heads`。无法提取的元数据使用 `not_reported`。
- 入口优先使用经校验的 `answers.json`。缺少可用答案时，按 `task.md` 生成题名和作者、图、表、公式、章节计数的带定位答案。缺少 `task.md` 时输出这些字段的默认问答。其他问题可在工作目录 `answers.json` 编写答案后重跑。定位校验会核对物理页、区块和逐字引文。
- `parse_notes.md` 列出未判定项。区块索引在工作目录 `blocks/index.json`；页文本和版面报告分别在 `blocks/P1/pages/Pxxx.txt`、`blocks/P1/layout_report.json`，后续来源依次为 P2、P3。
- 引文使用从 1 开始的物理页码 `page_index`、带篇号的 `block_id`（如 `P2:p003b007`）和半开字符区间 `[char_start, char_end)`。正文使用 `pages/Pxxx.txt`，页眉页脚及边栏使用 `aux_pages/Pxxx.txt`。根证据的 `supports` 必须指向一个实际存在的原子字段。
- 无文字层、页序不可靠、乱码、加密和损坏分别记录。存在阻断项且仍有可用内容时交 `partial`，全批无法解析时交 `failed`。`success` 仍保留局部未判定项，非阻断项也写入 `limitations`。扫描页按页报缺，PyMuPDF 可用时识别题注附近的纯位图表体并记录 `image_only`。复杂行列和跨页续接存疑时，保留片段并记录未判定原因。

按 [结果结构](schema/result.schema.json) 检查标准字段。校验器核对证据定位、字段值与引文、局部结构。语义归类、数值归属和整篇完整性仍需对照 PDF 复核。包内复现见 [README](README.md)。
