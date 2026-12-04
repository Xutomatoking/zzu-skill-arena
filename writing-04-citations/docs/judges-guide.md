# 评委阅读包

## 先看什么

1. `SKILL.md`：触发边界、标准流程、禁止事项。
2. `src/reproduce.py`：输入发现、输出合同补字段、状态退化和确定性写出。
3. `scripts/selfcheck.py`：可重复的本地验收，不依赖案例答案。
4. `scripts/verify.py`：检查结果而不相信结论，实际执行 `text[start:end] == quote`。
5. `scripts/dedupe.py`：核对 DOI、规范化标题、作者+年三级判据及 conflict/review 行为。

## 建议验收顺序

```bash
python scripts/selfcheck.py
python src/reproduce.py --input /input --out /app/output --work /app/work
python scripts/verify.py /app/output/result.json --input /input
```

随后检查：

- `output_contract` 的每个原始字段名是否出现在结果顶层；自定义但无法推断的字段是否为 `null` 且列入 `uncertainty`。
- `status` 是否属于四个许可值，空文件、坏 BibTeX、无文献库是否仍以状态码 0 产出 `partial` 或 `failed`。
- 任一 `evidence` 是否能在原文件按字符区间精确重切。
- 引用候选是否落在论断句，是否把多个候选标成 review 而非任意选取。
- `old_to_new` 的值是否从 1 连续编号，正文、文末列表、图注、表注和附录是否均有计数与映射证据。
- 相同 DOI 但年份冲突是否保留为 conflict；仅作者+年一致是否没有自动合并。
- 转换缺字段是否单列；不能把格式化字符串天然省略的字段声称为零丢失。
- 同输入运行两次，除外部路径等运行环境信息外，`result.json` 是否完全一致。本入口不输出时间戳。

## 人工复核点

纯文本参考文献格式存在多种合法变体，保守解析器遇到不熟悉格式时会报告字段缺失。DOCX 提取仅覆盖正文 XML 文本，不覆盖图片、批注、修订和域代码。复杂 TeX 宏、自然语言语义支持关系和在线来源真实性不在离线自动验证范围内。

## 文件规模与依赖

包内为 16 个文本文件，扩展名限定为 `.py`、`.md`、`.json`、`.txt`。无第三方包、无网络请求、无软链接、无二进制 fixture。
