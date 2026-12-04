# 材料和复跑说明

复现程序要求 Python 3.10 或更新版本。缺少 TeX 时，生成纯文本预览需要 PyMuPDF。为每次试验指定独立的 `--out` 和 `--work` 目录。`source_files` 是当前结果的源码清单。

## 输入材料

`--input` 可指向含 `case.json` 的目录、JSON 文件、UTF-8 的 `.md` 或 `.txt`。目录模式也识别 `material.json`、`material.md`、`material.txt` 和 `draft.md`。`--prepare` 将 `task.md` 写入简报，供 Agent 逐条回答。

| 字段 | 形态 |
| --- | --- |
| `case_id` | 字符串标识 |
| `output_contract` | 顶层字段映射、`fields` 或 JSON Schema 的 `properties` |
| `material.title` | 可选标题 |
| `material.abstract`、`material.introduction`、`material.methods`、`material.results`、`material.discussion`、`material.conclusion` | 字符串或段落数组。段落可为字符串，或包含 `text` 及可选 `cite`、`ref` 数组的对象。`cite` 使用书目 key，`ref` 可用 `eq:main`、`tab:results`。 |
| `material.equation` | 可信材料提供的 TeX 数学表达式，由模板包进 `equation` |
| `material.table` | 含 `caption`、`columns`、`rows` 的对象。列名为字符串，行由文本或数字组成。 |
| `material.bibliography` | 案例目录内的 BibTeX 相对路径。缺省搜索 `references.bib`、`refs.bib`、`references.bib.txt`。 |

纯文本可用六节对应的中英文 Markdown 标题，段落之间留空行。章节标题之前的正文按方法材料保留。正文、表题和单元格自动转义。原始公式和 BibTeX 是 TeX 输入，只对可信材料运行编译器。含 CJK 的材料需在平台选择支持该文字的引擎和字库，并调整导言区。

## Agent 撰写格式

`--prepare` 将原始要点、来源位置、书目 key 和建议章节写到 `<work>/brief.json`。同一工作目录中的 `sections.json` 提供非空 `sections` 数组，元素按文稿顺序排列。

| 字段 | 形态 |
| --- | --- |
| `title` | 非空纯文本节标题，由脚本转义 |
| `body` | LaTeX 正文片段，使用段落空行和 LaTeX 特殊字符转义。缺少正文时可用空字符串。节标题和分文件载入由脚本生成。 |
| `cites` | 附在节末的 BibTeX key 数组。也可在 `body` 的论断处写 `\cite{key}`。 |
| `tables` | 表格数组。每项沿用材料的 `caption`、`columns`、`rows` 格式，可加 `label`。 |
| `equations` | TeX 数学表达式字符串数组，也可用含 `tex` 和可选 `label` 的对象。脚本负责 `equation` 环境。 |

后三项可为空数组或省略。第一个公式和第一个表格默认标签为 `eq:main`、`tab:results`，后续默认标签从 `eq:2`、`tab:2` 起。正文可写 `\ref{标签}`。每项显示内容紧随所属章节。预览以纯文本展示 TeX 内容，实际排版以编译版为准。

`answers` 与 `sections` 同级。每条回答包含 `question`、`answer` 和 `evidence`。证据使用可核对的文件路径 `file` 和从 1 开始的行号 `line`，引用输入材料时使用相对于案例目录的路径。复跑将这些回答写入 `result.json`，若 Agent 未提供 `answers` 则读取 `case.json` 中已核对的示例回答。

## 复跑和平台验证

~~~bash
python skill/examples/variance/measure.py
python -B skill/src/reproduce.py --input skill/examples/variance --out work/variance/out --work work/variance/checks --prepare
# 撰写 work/variance/checks/sections.json
python skill/src/reproduce.py --input skill/examples/variance --out work/variance/out --work work/variance/checks
python skill/scripts/check_tex.py work/variance/out/main.tex
~~~

包内 `.tex.txt` 和 `.bib.txt` 遵守平台扩展名白名单，复跑后写成实际的 `.tex` 和 `.bib`。

复跑入口按 [编译顺序](../SKILL.md#编译收敛与错误定位) 自动选择编译器，逐遍日志保存在 `--work` 中。可单独验证一份已有的源码。

~~~bash
python skill/scripts/verify_compile.py --main work/variance/out/main.tex --work work/variance/compile
~~~

验证器面向生成器的文本、表格、公式和书目。后续加入图文件时，在完整源码目录用平台编译器验证。临时编译目录随运行结束清理。单独运行验证器时，`--work` 中保留日志、`compile-report.json` 和实际生成的 PDF。通过复跑入口编译时，PDF 和 `result.json` 写入 `--out`。

静态校验覆盖本模板的命令、环境、项目依赖和文本特殊字符。注释可单独占行，行内注释在 `%` 前留空白。宏定义、动态路径、类别码和跨文件打开的环境超出静态校验范围。
