# 真实案例复现

样例为 *Towards a quantum ruby lattice antiferromagnet*（arXiv:2612.02449），翻译范围是补充材料第 2、3 节及补充图 1 图注。版面核对使用 PDF 物理第 10 页，共两节标题、两段正文、一条图注。图例和曲线本身处于范围外。

论文来源 [arXiv](https://arxiv.org/abs/2612.02449)。将版本哈希为 `1abe08918b1078bbae52a4b8122309720f24d9aaba77bcb686314faf27e4f238` 的 PDF 与 `ruby/` 下的 JSON 和任务文件一同放入本地案例目录，命名为 `paper.pdf`。本地复跑使用 `work/cases/ruby` 内的两份宿主译稿。从技能包独立运行时，按 SKILL.md 重新生成译稿。运行环境使用 Python 3.10+、PyMuPDF。解析器优先选择可用的 Poppler，样例以 PyMuPDF 的区块 ID 验证，后端变化需复核分段。

```bash
python -B skill/src/reproduce.py --input work/cases/ruby --out work/out-ruby --work work/run-ruby
python -B skill/scripts/selfcheck.py --result work/out-ruby/result.json --work work/run-ruby
python -B skill/src/reproduce.py --input work/cases/ruby --out work/out-baseline --work work/run-baseline --baseline
python -B skill/scripts/selfcheck.py --result work/out-baseline/result.json --work work/run-baseline
```

两组使用同一原文范围和字串保留机制。术语组用程序回填冻结词表，对照组由宿主自由处理术语。两组的术语命中都按冻结译名逐段计数，分母取源文各次出现，按段落和标准译名封顶。完整率分母为选译单元数，保护字串保留率分母为数字、单位、公式、编号和额外保护字串的总数。这个单篇小样本的计数用于审核执行效果，未评估泛化译文质量。

空文件和截断 PDF 放在 `work/cases/empty`、`work/cases/bad`，使用相同复现入口。
