# 本地演示

案例正文依据 NIST SP 330 第 2 节编写，刻意加入局部语言缺陷。案例 ID 和契约由本地自定义，适用于流程验证。[NIST SP 330 第 2 节](https://www.nist.gov/pml/special-publication-330/sp-330-section-2)

```powershell
python -B skill/src/reproduce.py --input skill/examples/nist-si --out work/nist-out --work work/nist-work
python -B skill/scripts/verify_quotes.py --input skill/examples/nist-si --result work/nist-out/result.json
```

当工作目录没有 `proposals.json` 时，直接运行会启用机械修订。本例 8 句中改动 4 句，共 8 处，状态为 `success`。首次出现的 `SI` 展开为 `International System of Units (SI)`。其余修订涉及空格、标点宽度、重复虚词、目的短语和动词搭配。定义值、引文和未改段落保留。

逐句润色时，先在复跑命令后加 `--prepare`，然后按 [技能说明](../SKILL.md) 审阅句清单并写入 `proposals.json`，最后用原命令核验并生成稿件。
