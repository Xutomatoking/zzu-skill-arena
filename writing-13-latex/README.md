# LaTeX Writer Skill

把科研材料写成可编辑、可编译的 LaTeX 源码（`main.tex` + 分文件），并在有 TeX 工具链的环境里做编译收敛。

## 快速开始

```bash
python -B skill/src/reproduce.py --input skill/examples/variance --out out --work work --prepare
# 根据 work/brief.json 撰写 work/sections.json
python skill/src/reproduce.py --input skill/examples/variance --out out --work work
python skill/scripts/check_tex.py out/main.tex
```

## 说明

- 脚本使用 agent 撰写的 `sections.json` 生成分文件源码和纯文本 `preview.pdf`（需要 PyMuPDF）。缺少 `sections.json` 时用规则模板生成正文，结果标记为 `status: partial`。
- 复跑入口优先调用 `pdflatex`，其次调用 `latex-compiler`。缺少编译器时保留源码和静态检查报告，并在结果中记录编译状态。
- 静态校验覆盖：环境配对、花括号平衡、`\cite`/`\ref` 键存在性、未转义特殊字符。
- 限制：复杂宏包、扫描件公式、BibTeX 多遍收敛仍需实测。

见 [SKILL.md](SKILL.md) 与 [材料和复跑说明](docs/material.md)。
