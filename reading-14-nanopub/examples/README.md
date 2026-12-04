# 最小示例

这里使用虚构材料演示接口。创建 input/case.json，内容为 `{"case_id":"demo","output_contract":{"claims":"array","yield_at_60_c":"number"}}`。创建 input/task.md，内容为“提取一条产率断言并报告 60 °C 的产率”。创建 input/paper.txt，内容为“在 60 °C 时，催化剂甲的产率为 92%。”。

运行 `python -B skill/src/reproduce.py --input input --out out --work work`。从 [抽取提示](../extract_prompt.md) 的 JSON 示例取 A1、Q1 和 yield_at_60_c，写入 work/assertions_raw.json 后重跑。

示意输出包含 case_id 为 demo、yield_at_60_c 为 92，以及一条 confirmed 断言。引文位置由脚本在 P1P1 段落中重切并写入 nanopub.json。

真实论文的 [20 条断言](assertions-samples.json) 和[来源段落](assertions-source-paragraphs.json)可离线复切。字段含义与命令见[字段规范](../docs/METHOD.md#字段规范)。
