---
name: literature-translation
description: Translate research PDFs into paragraph-aligned bilingual text with enforced terminology and source-linked translation rationales. 适用于论文翻译、双语段落对照、术语锁定和逐段译法依据。
---

# 学术文献双语翻译作业手册

> 目标：**一次准备、一次翻译、一次组装**。全程最多 3 次命令、1 次模型输出；不要逐段多轮，不要失败重试。

## 1. 准备批次

```sh
python skill/src/reproduce.py --input /input --out /app/output --work /app/work --prepare
```

读取 `/app/work/batch.json`。`units[].paragraph_id` 是 ID，`source_text` 是原文，`masked` 是带 `[[T…]]`/`[[L…]]` 占位的翻译底稿。

## 2. 一次写完全部译文

**在同一条回复里**写完 `translation.json`（不要分批、不要追问）：

```json
{
  "plan_sha256": "<抄 batch.json 的值>",
  "segments": {
    "<paragraph_id>": {
      "target": "简体中文译文",
      "terms": ["术语=译法"],
      "rationale": "为什么这样译（≤30 字）",
      "untranslated": false
    }
  }
}
```

规则：
- 术语全篇一致；`masked` 里的每个 `[[T…]]`、`[[L…]]` 原样保留、次数不变；
- **最多处理 20 个单元**（优先摘要、引言末段、结果、结论）。其余全部照抄 `source_text` 到 `target`，设 `"untranslated": true`、`rationale` 写“超出单轮预算”；
- 译不出的句子同样保留原文并标 `untranslated: true`，不要留空；
- 时间预算紧张时优先译摘要、引言、结果、结论。

## 3. 组装（只执行一次）

```sh
python skill/src/reproduce.py --input /input --out /app/output --work /app/work
```

产出 `/app/output/result.json`、`translation.txt`、`bilingual.md`、`terminology-report.md`。

## 4. 失败处理（不要重试）

若 `status` 不是 `success`，**只读** `/app/output/result.json` 的 `uncertainty`，把原因写进交付说明即可；**不要反复重跑命令、不要第二次改稿**——重复执行会让评测超时。

