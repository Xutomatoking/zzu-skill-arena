# nanopublication-builder

以论文为输入，由 Agent 提取原子断言，脚本负责定位、重切、验证和导出。最小示例见 [examples/README.md](examples/README.md)。

```bash
python -m pip install -r skill/requirements.txt
python -B skill/src/reproduce.py --input input --out output --work work
```

首次运行准备段落与案例元数据。按 [抽取提示](extract_prompt.md) 写入 work/assertions_raw.json，再执行同一命令。各案例使用各自的工作目录，以便候选与输入版本对应。运行时可离线处理本地材料。Python 3.9+。PDF 可使用 Poppler、PyMuPDF 或 pypdf，优先读取词框和物理页。

```bash
python -B skill/scripts/validate_nanopub.py --paragraphs work/paragraphs.json --assertions work/assertions.json --predicates skill/references/predicates.json --schema skill/nanopublication.schema.json --case-meta work/case_meta.json --out output
```
