# 示例

`mt-metric-deltas-public-papers/` 采用 ACL Anthology 的真实论文和书目记录，任务是为一篇机器翻译评测论文重写引言。此目录包含输入材料。在技能根目录运行以下命令。

```bash
python3 src/reproduce.py --input examples/mt-metric-deltas-public-papers --out /app/output --work /app/work
```

使用空的工作目录时，脚本从材料抽取四段和带 bibkey 的论断，输出六篇先行研究的对比表和研究空白溯源表，预期状态为 `success`。也可按 [草稿格式](../docs/draft-format.md) 提供自行撰写的内容，再用相同命令核验证据。

材料包括目标论文及六篇先行研究，其中 Mathur 等人与 Kocmi 等人的早期研究分别提供离群系统和成对排序的评测对照。 [目标论文](https://aclanthology.org/2024.acl-long.110/)、[Post](https://aclanthology.org/W18-6319/)、[Lo 等人](https://aclanthology.org/2023.mtsummit-research.16/)、[Callison-Burch 等人](https://aclanthology.org/E06-1032/)、[Freitag 等人](https://aclanthology.org/2023.wmt-1.51/)、[Mathur 等人](https://aclanthology.org/2020.acl-main.448/)、[Kocmi 等人（2021）](https://aclanthology.org/2021.wmt-1.57/)
