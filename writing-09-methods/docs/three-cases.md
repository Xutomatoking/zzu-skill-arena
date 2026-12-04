# 三案例复跑

三个案例均在输入目录没有 `evidence.json` 的条件下运行。可切率以 `result.json` 中的唯一引文为分母，由 `verify_quotes.py` 逐条重切核验。

| 案例 | 事实数 | 可切率 | status |
| --- | ---: | ---: | --- |
| digits | 13 | 100%（10/10） | `partial` |
| eddy-probe | 19 | 100%（14/14） | `success` |
| plant-growth | 14 | 100%（9/9） | `success` |

六要素表均列出全部六项。按上表顺序，有原文证据的要素分别为 4、5、5 项。

`digits` 原材料缺少契约要求的对照模型版本，已记入 `limitations`。
