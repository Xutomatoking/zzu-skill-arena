---
name: literature-translation
description: Translate research PDFs into paragraph-aligned bilingual text with enforced terminology and source-linked translation rationales. 适用于论文翻译、双语段落对照、术语锁定和逐段译法依据。
---

# 学术文献双语翻译作业手册

1. **准备批次。** 在包含 `skill/` 的目录执行下列命令。待译批次写入 `/app/work/batch.json`，其中 `units` 的 `paragraph_id` 是 ID，`source_text` 是原文，`section`、`kind` 和相邻单元提供上下文。

   ```sh
   python skill/src/reproduce.py --input /input --out /app/output --work /app/work --prepare
   ```

2. **由你完成整批翻译。** 一次读完 `/app/work/batch.json` 的全部待译单元，一次写齐 UTF-8 的 `/app/work/translation.json`。以各单元的 `paragraph_id` 为键填入 `segments`。每项填写简体中文 `target`、格式为 `["术语=译法"]` 的 `terms`（无术语时填 `[]`），以及具体的译法依据 `rationale`。全篇使用一致的术语译法，并遵循 `slots` 中冻结的译名。以 `masked` 为翻译底稿，逐字保留每个 `[[T…]]`、`[[L…]]` 及其出现次数，让脚本原样回填数字、公式和引用。遇到不确定的句子，在对应单元的 `target` 保留完整 `source_text`，设置 `untranslated: true`，并在 `rationale` 说明具体原因。写齐全部 ID 后，从三条记录的[格式示例](examples/translation.json)核对字段，并运行下列命令，在同一文件内补齐现有组装器读取的批次指纹和译文字段。

   ```sh
   python - /app/work <<'PY'
   import json
   import sys
   from pathlib import Path

   work = Path(sys.argv[1])
   batch = json.loads((work / "batch.json").read_text(encoding="utf-8"))
   path = work / "translation.json"
   draft = json.loads(path.read_text(encoding="utf-8-sig"))
   draft["plan_sha256"] = batch["plan_sha256"]
   draft["translations"] = {
       segment_id: (
           {"uncertainty": entry["rationale"]}
           if entry.get("untranslated") is True
           else {"text": entry["target"], "rationale": entry["rationale"]}
       )
       for segment_id, entry in draft["segments"].items()
   }
   path.write_text(json.dumps(draft, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
   PY
   ```

3. **组装并校验。** 原命令去掉 `--prepare` 后重跑。检查 `/app/output/result.json` 的 `status`。译文写入 `/app/output/translation.txt`，双语对照写入 `/app/output/bilingual.md`。

   ```sh
   python skill/src/reproduce.py --input /input --out /app/output --work /app/work
   ```

   缺少 `translation.json` 时，脚本会对能识别的简短标题和句子提供待复核的直译占位。对应段落标记 `untranslated: true`，结果为 `partial`。

4. **复核组装成功的结果。** 使用同一工作目录复核引文与译文对齐。

   ```sh
   python -B skill/scripts/selfcheck.py --result /app/output/result.json --work /app/work
   ```

5. **仅在失败时排查。** 如果组装后的 `status` 不是 `success`，或复核失败，再查看 `/app/output/result.json` 的 `uncertainty`，按原因修正输入或译文，然后回到相应步骤。
