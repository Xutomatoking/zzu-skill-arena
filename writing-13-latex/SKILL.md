---
name: latex-writer
description: Turn research notes, numeric tables, equations and supplied BibTeX into an editable multi-file LaTeX article. Use for LaTeX writing, template selection, compile verification, citation and cross-reference checks, and source-level error diagnosis.
---

# LaTeX 写作与编译

## 从材料到分文件源码

1. 先运行 `--prepare`。阅读 `<work>/brief.json` 中的任务、`output_contract`、结构化材料、来源位置、书目 key 和章节骨架，再回看对应的原始材料。
2. 由 agent 按章节骨架撰写正文，并将 UTF-8 JSON 保存为 `<work>/sections.json`。按任务调整章节安排，将材料组织成完整论述，解释方法选择、结果含义和适用边界。数字、公式、表格和引文以可核对的材料为依据。按 `task.md` 的顺序逐条回答，在同一 JSON 的顶层填写 `answers`，保留原题文字，并给出依据所在的文件名和从 1 开始的行号。缺证据的事实从正文省略，缺项在结果中说明。
3. 运行同一入口处理 `sections.json`。脚本将案例内的 `.cls`、`.sty` 和 `template/` 内的文件按原路径复制到输出目录。提供多个文档类时，优先选择路径最浅的类，同层按路径排序取第一个。未提供文档类时使用 `article`，也未提供 `.sty` 时 `template.source` 为 `builtin`。`result.json.template` 记录实际使用的类、复制的文件列表和模板来源。脚本生成 `main.tex` 和分文件，核验环境配对、引文与标签，再执行编译和预览。修正 `result.json` 中报告的问题后复跑。

~~~bash
python -B skill/src/reproduce.py --input <case> --out <out> --work <work> --prepare
# 读取 brief.json，写入同一工作目录的 sections.json
python -B skill/src/reproduce.py --input <case> --out <out> --work <work>
python skill/scripts/check_tex.py <out>/main.tex
~~~

`sections.json` 格式如下。`title` 为纯文本，`body` 为 LaTeX 段落，段间用空行。引用可在论断处内联写 `\cite{key}`，或用 `cites` 将引文放在该节末句后。使用 `brief.json` 给出的 key。表格和公式使用 [结构化字段](docs/material.md#agent-撰写格式)，由脚本排版。

正文覆盖摘要、引言、方法、结果、讨论、结论。`result.json.sections` 记录各节的源文件、正文、段数和状态。少于两段的章节保留已有正文并标记 `not_reported`。

~~~json
{"sections":[{"title":"...","body":"...","cites":["key"],"tables":[],"equations":[]}],"answers":[{"question":"...","answer":"...","evidence":[{"file":"material.md","line":3}]}]}
~~~

## 编译收敛与错误定位

1. 静态检查通过后，`reproduce.py` 自动在源码副本目录执行以下顺序。
   - 优先尝试 `pdflatex -interaction=nonstopmode -halt-on-error main.tex`，另加 `-file-line-error` 和 `-no-shell-escape`。
   - PATH 只有 `latex-compiler` 时运行 `latex-compiler --main main.tex --work <w>`。
   - 两者均缺失时保留 `main.tex`、分文件源码、静态检查报告和 `missing_tool` 诊断。静态错误或工具缺失记录在 `result.json.diag`，每条含 `file`、`line`、`code` 和 `message`。静态检查通过后用 PyMuPDF 生成带有 “text preview, not LaTeX-compiled” 页脚的 `preview.pdf`。Agent 路径在有编译器时也生成该预览。
2. 在同一工作目录完成三遍 TeX 编译。第一遍生成 `.aux`，项目包含 `.bib` 时在第一遍后运行 `bibtex main`。平台编译器可以处理本机缺少独立 `bibtex` 的情况，后续日志用来核对结果。任一步超过 90 秒即停止并记录超时诊断。`compile.runs` 记录遍次、退出码和 PDF 页数，顶层 `compile_runs` 保留完整诊断和日志信息。
3. 优先用 `文件:行号:消息` 定位。只有 `!` 和 `l.<行号>` 时，查诊断前的文件打开上下文。无法确认路径时保留未知。先按根因分组并修掉同源错误，再复验整个工程。

   | 根因 | 动作 |
   | --- | --- |
   | 缺 `.sty`、`.cls`、`.bst` | 记录确切依赖。删宏包前核对对应命令是否均已替换。 |
   | 文本中的 `% & _ #` | 转义字面字符，保留数学下标和对齐列分隔符。 |
   | 环境未闭合 | 按打开行核对最近的 `\begin` 和对应 `\end`，检查花括号。 |
   | 引用未定义 | 核对大小写、分文件载入、`.bib` key 或 `\label`，再补来源或删引用。 |

## 降级和状态

- 工作目录没有 `sections.json` 时，用现有规则模板渲染可用材料，结果标记为 `writing_mode: template_fallback`。案例可在 `case.json` 中预置经过核对的 `answers`，供无 Agent 的示例复跑。已提供但格式错误的 `sections.json` 会在结果中报告具体字段。
- 契约字段为空或静态校验失败时使用 `partial`。局部材料缺项与尚未运行编译器的情况写入 `limitations`。无可用正文、公式、表或书目时写 `failed`。
- 平台缺宏包或标准版未收敛时保存源码和诊断，可在独立输出目录加 `--plain` 重跑。该模式保留所选文档类，省略生成器添加的宏包，并使用 `\hline`、字面公式和标准 BibTeX。
- 编译日志收敛且本轮生成至少两页的 PDF 后，交付 `main.pdf`，写入 `compile.status: compiled` 和 `compilation_status: verified`。如有缺失依赖，在 `limitations` 写入文件名。`answers` 附带编译是否通过、PDF 页数和缺失依赖三个答案。
- 静态检查通过、契约字段齐全且本轮编译验证通过时记为 `status: success`。`compile.unverified_reason` 记录未验证的原因，验证通过时为 `null`。
- 缺少 TeX 工具链时，`compile.status` 为 `unavailable`，`compilation_status` 为 `compile_unverified`。只要有可交付源码，整体状态就是 `partial`。实际编译失败时也交付可用源码、静态检查报告和诊断，记为 `partial`。诊断记录文件、行号、根因分类和原始消息，无法定位时用 `null`。`refused` 用于请求本身不能执行的情形。预算上限为 64 请求、900 秒、16k tokens。

复跑 [方差计算案例](examples/variance/case.json) 的完整命令见 [使用说明](docs/material.md)。
