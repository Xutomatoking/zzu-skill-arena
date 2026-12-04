# 最小调用示例

以下均为**示例**，不是平台案例，也不包含预制答案。

## 输入目录

```text
example-input/
├── case.json
├── task.md
├── manuscript.md
└── references.bib
```

`case.json` 示例：

```json
{
  "case_id": "example-001",
  "output_contract": {
    "citations": "array",
    "renumbering": "array",
    "deduplication": "object",
    "conversion": "object",
    "verification": "object"
  }
}
```

`task.md` 示例：

```markdown
检查句级引用，进行编号与重复记录审计，并将文献规范化为 BibTeX。
```

`manuscript.md` 示例：

```markdown
已有研究记录了该现象。\cite{demo2020}

## References

[1] Example Author. Example title. 2020.
```

`references.bib` 示例：

```bibtex
@article{demo2020,
  author = {Example Author},
  title = {Example title},
  year = {2020}
}
```

## 运行

```bash
python src/reproduce.py --input example-input --out example-output --work example-work
python scripts/verify.py example-output/result.json --input example-input
python scripts/selfcheck.py
```

结果文件为 `example-output/result.json`。示例任务未要求改写输入，因此原稿和文献库保持不变；可审阅结果在 `renumbering[*].revised_text` 中。
