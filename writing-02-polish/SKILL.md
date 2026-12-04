---
name: academic-polisher
description: "Polish academic manuscripts through sentence-level minimal edits, fidelity checks and reversible changes (逐句最小编辑 + 保真 + 可回滚). Use when asked to polish grammar, collocations, scholarly register or terminology in Markdown, LaTeX, DOCX or UTF-8 research drafts while preserving claims, data and citations."
---

# 学术语言润色

由 Agent 逐句审阅原稿并撰写改句，脚本负责保真校验、回写和生成对照表。

1. 阅读 `/input/task.md` 和 `/input/case.json`，然后运行准备命令。脚本将逐句清单写入 `/app/work/sentences.json`，将本次的 `plan_sha256` 写入 `/app/work/plan.json`。

   ```bash
   python skill/src/reproduce.py --input /input --out /app/output --work /app/work --prepare
   ```

2. 逐条读取 `/app/work/sentences.json` 中的 `original`，用 `file` 和 `paragraph` 定位原稿上下文，参考 `hints` 判断是否需要编辑。逐句作出决定，提示为空的句子也要审阅。保留已通顺或含义存疑的句子。对确需改动的句子做句内最小编辑，保留数字、单位、专名、引文、术语、否定范围、因果和限定强度，禁止整段重写。

   审阅完后一次写入所有待改句到 UTF-8 的 `/app/work/proposals.json`。从 `/app/work/plan.json` 原样复制 `plan_sha256`，以清单中的实际 `sentence_id` 为键。每条填写完整改句 `revised`、一个改动类型 `type`（语法、搭配、冗余、语序、衔接或术语）和说明具体改法的 `reason`。保留的句子省略。如全部保留，仍写入当前哈希和空的 `proposals` 对象。

   以下内容可直接保存为 `proposals.json`，用于 `skill/examples/nist-si` 的准备结果。处理其他输入时使用当次哈希、句 ID 和改句。

   ```json
   {
     "plan_sha256": "c5a226b83442ea8c40e30d705805ced27038cbaaf1514a930468b6eeb79834a1",
     "proposals": {
       "draft.md#p1:s2": {
         "revised": "The numerical value assigned to the speed of light in vacuum is exactly 299 792 458 m/s [1].",
         "type": "冗余",
         "reason": "删除重复的介词 in。"
       },
       "draft.md#p1:s3": {
         "revised": "The unit of length is the metre.",
         "type": "语法",
         "reason": "移除句号前多余的空格。"
       },
       "draft.md#p3:s1": {
         "revised": "This note does not discuss practical realizations of the units.",
         "type": "搭配",
         "reason": "discuss 直接接宾语，删除 about。"
       }
     }
   }
   ```

3. 用相同的输入、输出和工作目录重跑，去掉 `--prepare`。脚本读取 `proposals.json`，校验后按原格式回写。缺少默认提案文件或提案为空时，各格式的可编辑句子均使用同一套机械修订兜底。若没有可安全回写的改动，返回 `partial` 并在 `limitations` 记录原因。

   Markdown、LaTeX 和 DOCX 共用下列命令。正式回写时默认渲染 DOCX 的 PDF 预览，可通过 `manuscripts[].preview.path` 找到相对于输出目录的文件。预览失败时返回 `partial`，并在 `limitations` 记录原因。

   ```bash
   python skill/src/reproduce.py --input /input --out /app/output --work /app/work
   ```

4. 查看 `/app/output/result.json` 的 `preservation.rolled_back`。若有回滚，在 `audit` 中找出 `decision` 为 `rolled_back` 的记录，按句 ID 查看 `reason` 和可用的 `fields`。保护项发生变化时，对照原句恢复被改动的数字、术语、否定等内容，重写相应提案。将需要修正的提案一次更新后重跑步骤 3。交付前确认 `status` 为 `success`，`preservation.rolled_back` 和 `preservation.preservation_violations` 均为 0，检查 `uncertainty`，并确认 `changes` 中每条改动均有 `type` 和 `reason`。交付原格式稿件和 `sentence_diff.csv`。

5. 全流程最多使用 64 次模型请求。集中审阅、一次写完全部提案，需要修订时也批量处理，避免逐句发起多轮请求。
