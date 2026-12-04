"""保守规则翻译。每条规则完整匹配一个句子或独立标签。"""

from collections import Counter
import re


SLOT = re.compile(r"\[\[[LT]\d+\]\]")
TOKEN = SLOT.pattern
S = f"({TOKEN})"

# 数字与显式保护项由原组装器处理。这里补充常见文献引用、链接和特殊词元。
LITERALS = re.compile(
    r"https?://[^\s)>,;]+(?<![.!?])"
    r"|\([^()\n]*[A-Z][^()\n]*\b(?:19|20)\d{2}[a-z]?\b[^()\n]*\)"
    r"|\b[A-Z][a-zA-Z’'-]+(?:\s+and\s+[A-Z][a-zA-Z’'-]+|\s+et al\.)?"
    r"\s+\((?:19|20)\d{2}[a-z]?\)"
    r"|\[(?:CLS|SEP|MASK)\]"
    r"|\b(?:BERT(?:BASE|LARGE)?|SQuAD\s+v\d+(?:\.\d+)*|SQuAD|SST-2|STS-B|MNLI(?:-[Mm])?|GLUE|SWAG|"
    r"WNLI|QNLI|MRPC|RTE|CoLA|QQP|ELMo|OpenAI GPT|GPT|Wikipedia|BooksCorpus|"
    r"DFT\+U|DFT|F1|NLP|NER|NSP|MLM|LTR|QANet|BiLSTM|TriviaQA|Cloud TPUs?)\b"
)
SENTENCES = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\[]|\d)")
ABBREVIATION = re.compile(r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|No|al|[A-Z])\.$")


RULES = (
    # 标题和图表标签。
    (r"([–—-]?)supplementary information([–—-]?)", r"\1补充材料\2"),
    (r"abstract", "摘要"),
    (r"introduction", "引言"),
    (r"related work", "相关工作"),
    (r"experiments", "实验"),
    (r"conclusions?", "结论"),
    (r"references", "参考文献"),
    (r"experimental details", "实验细节"),
    (r"computational details", "计算细节"),
    (r"results and discussion", "结果与讨论"),
    (r"materials and methods", "材料与方法"),
    (r"data availability", "数据可用性"),
    (r"limitations", "局限性"),
    (rf"towards a quantum {S} {S}", r"迈向量子\1\2"),
    (rf"determination of (?:the )?{S}", r"\1的测定"),
    (rf"additional {S} results", r"补充的\1结果"),
    (rf"unsupervised {S} approaches", r"无监督\1方法"),
    (rf"{S} from {S}", r"基于\2的\1"),
    (rf"{S} (?:with|of) {S}", r"\2的\1"),
    (rf"effect of {S}", r"\1的影响"),
    (rf"effect of {S} tasks", r"\1任务的影响"),
    (rf"{S} ablation studies", r"\1消融研究"),
    (rf"{S} approach with {S}", r"\2 的\1方法"),
    (rf"{S} approach", r"\1方法"),
    (rf"additional {S}", r"补充\1"),
    (rf"additional details for {S}", r"\1的补充细节"),
    (r"detailed experimental setup", "详细实验设置"),
    (rf"ablation (?:for|over) different {S}", r"不同\1的消融研究"),
    (rf"illustrations? of (?:the )?{S} tasks", r"\1任务示例"),
    (rf"illustrations? of {S} {S} on different tasks", r"\2在不同任务上的\1示例"),
    (rf"illustrations? of {S} on different tasks", r"不同任务的\1示例"),
    (rf"{S}([”\"])", r"\1\2"),
    (rf"comparison of {S},\s*{S},\s*and {S}", r"\1、\2 与 \3 的比较"),
    (r"masked sentence ([A-Z]) masked sentence ([A-Z])", r"掩码句子 \1　掩码句子 \2"),
    (r"unlabeled sentence ([A-Z]) and ([A-Z]) pair", r"未标注的句子对 \1 和 \2"),
    (r"start/end span", "起止区间"),
    (r"question paragraph", "问题　段落"),
    (r"question answer pair", "问答对"),
    (rf"sentence {S}", r"句子 \1"),
    (r"system dev test", "系统　开发集　测试集"),
    (rf"system dev (EM) {S} test (EM) {S}", r"系统　开发集 \1 \2　测试集 \3 \4"),
    (rf"system dev {S} test {S}", r"系统　开发集 \1　测试集 \2"),
    (rf"hyperparams {S} {S}", r"超参数　\1\2"),
    (rf"{S} \((ours)\)", r"\1（本文模型）"),
    (r"label = (IsNext|NotNext)", r"标签 = \1"),
    (rf"{S} steps \(thousands\)", r"\1步数（千步）"),
    (rf"{S} results", r"\1结果"),
    (rf"{S} {S} results", r"\1 \2 的结果"),
    (rf"{S} input representation", r"\1的输入表征"),
    (rf"the input {S} are the sum of the {S}, the {S} and the {S}", r"输入\1是\2、\3和\4之和"),
    (rf"masking rates {S} results", r"掩码比例　\1结果"),
    (rf"dev set tasks ((?:{TOKEN}\s*)+)", r"开发集任务　\1"),
    (rf"{S}: ((?:{TOKEN}(?:,\s*|\s*))+)", r"\1：\2"),
    (rf"atom ((?:{TOKEN}\s*)+)", r"原子 \1"),
    # 常见论文句式与图注。
    (rf"{S} shows? (?:the )?{S} for {S}", r"\1 给出了对 \3 进行\2的结果"),
    (rf"{S} shows? (?:the )?{S}", r"\1展示了\2"),
    (rf"(?:the )?{S} was measured using (?:the )?{S}", r"采用\2测量\1"),
    (rf"(?:the )?{S} was calculated using (?:the )?{S}", r"采用\2计算\1"),
    (rf"{S} lists (?:the )?{S} and {S} of {S} determined by {S}",
     r"\1 列出了对 \4 进行\5测定所得的\2和\3"),
    (rf"(?:a|an|the) {S} of {S} was found, indicating {S} of (?:the )?([A-Z][a-z]?) {S} moments",
     r"测得的\1为 \2，这表明 \4 的 \5 磁矩之间存在\3"),
    (rf"in {S}, we provide the full results? of (?:the )?{S} {S} calculations",
     r"\1 给出了采用 \2 进行\3计算所得的全部结果"),
    (rf"{S} are identified by (?:the )?([A-Z][a-z]?[-–][A-Z][a-z]?) distance given in the last line",
     r"\1按末行所列的 \2 距离确定"),
    (rf"{S} of the main text shows the first {S} {S} that form the {S}",
     r"正文中的\1 展示了构成\4的前 \2 项\3"),
    (rf"from {S}, it is clear that longer-range couplings both in the plane as well as between {S} layers are very small",
     r"由\1 可见，平面内的较长程耦合与\2各层之间的较长程耦合都很小"),
    (rf"{S} of (?:the )?{S} of {S}", r"\3的\2的\1"),
    (rf"(?:a|the) linear fit of the inverse of the {S} is shown as (?:a )?solid line", r"图中的实线表示对\1的倒数进行线性拟合所得的结果"),
    (rf"experimentally determined {S} of {S}", r"实验测定的 \2 \1"),
    (rf"the {S} of the monoclinic {S} {S} {S} are {S}, {S}, {S}, {S}, and {S}",
     r"单斜 \2 \3 \4 的\1为 \5、\6、\7、\8 和 \9"),
    (rf"{S} and equivalent isotropic {S} {S} are listed for all {S} symmetry-inequivalent sites, each on the general Wyckoff position {S}",
     r"表中列出了全部 \4 个对称不等价位点的\1和等效各向同性\2 \3，这些位点均处于一般 Wyckoff 位置 \5"),
    (r"numbers in parentheses indicate standard uncertainties in the last quoted digits",
     "括号中的数字表示末位数字的标准不确定度"),
    (rf"{S} of {S} in {S} space group calculated with {S} {S}",
     r"\3 空间群中 \2 的\1，采用 \4 的\5方法计算得到"),
    (rf"the set of couplings selected based on the experimental {S} {S} is given in bold face",
     r"表中用粗体标出了根据实验测得的\1 \2 选出的那组耦合"),
    (rf"relaxed {S} in a representative {S}, projected onto the ([a-z]{{2}}) plane", r"代表性\2中的弛豫\1在 \3 平面上的投影"),
    (r"arrows show the spin directions in an arbitrary spin-space orientation", "箭头表示在任意选定的自旋空间取向下的自旋方向"),
    (rf"bond widths qualitatively indicate the {S}", r"键的宽度定性表示\1"),
    (rf"orange bonds are {S} and {S}, across which the spins align parallel", r"橙色键为 \1 和 \2，键两端的自旋平行排列"),
    (r"spins across the blue-grey bonds are antiparallel", "蓝灰色键两端的自旋反平行排列"),
    (rf"the dashed outline marks the {S} {S}", r"虚线轮廓标出 \1 \2"),
    (rf"generalized (LT) map of {S} at {S}, with {S} and a logarithmic colour scale",
     r"\3 时 \2 的广义 \1 图，其中 \4，采用对数色标"),
    (rf"gr[ae]y lines mark {S}", r"图中的灰色线条标出了\1"),
    (rf"the Cartesian coordinates {S} and {S} lie in the reciprocal ([a-z]{{2}}) plane, with {S} parallel to {S}; arrows indicate the primitive reciprocal vectors {S} and {S}",
     r"笛卡尔坐标 \1 和 \2 位于倒易 \3 平面，\4 平行于 \5；箭头表示倒易原胞基矢 \6 和 \7"),
    (rf"mean {S} from zero-field (cMC) simulations of {S}, grouped into {S} the {S} triangle, {S} the {S} triangle, and {S} the six hexagon bonds",
     r"对 \3 进行零场 \2 模拟所得的平均\1，分为 \4 \5 三角形、\6 \7 三角形和 \8 六边形的六条键"),
    (rf"the averages are obtained from normalized angle histograms on a {S}-site cluster",
     r"这些平均值由含 \1 个格点的团簇的归一化角度直方图得到"),
    (rf"in this section, we present {S} {S} results on {S} {S} tasks", r"本节给出 \1 在 \3 项 \4 任务上的\2结果"),
    (rf"we (?:provide|give) examples of the {S} tasks in the following", r"下文给出\1任务的示例"),
    (rf"the {S} task can be illustrated in the following examples", r"以下示例说明\1任务"),
    (r"we organize the appendix into three sections", "附录分为以下三节"),
    (rf"we organize the appendix into {S} sections", r"附录分为以下 \1 节"),
    (rf"additional (?:implementation )?details for {S} are presented in appendix ([A-Z])", r"\1的补充细节见附录 \2"),
    (r"additional details for our experiments are presented in appendix ([A-Z]); and", r"实验的补充细节见附录 \1；以及"),
    (rf"additional {S} are presented in appendix ([A-Z])", r"补充\1见附录 \2"),
    (rf"we present additional {S} for {S} including", r"本文给出 \2 的补充\1，包括"),
    (rf"{S} (?:is|are) (?:shown|listed|presented) in {S}", r"\1见\2"),
    (rf"{S} can be found in appendix ([A-Z])", r"\1见附录 \2"),
    (rf"{S} can be seen in {S}", r"\1见\2"),
    (rf"a visualization of this construction can be seen in {S}", r"这一构造方式如\1 所示"),
    (rf"for a given {S}, its input representation is constructed by summing the corresponding {S}, {S}, and {S}",
     r"给定一个\1，其输入表征由相应的\2嵌入、\3嵌入和\4相加得到"),
    (rf"{S}: {S} input representation", r"\1：\2 的输入表征"),
    (rf"{S}: {S} {S} results", r"\1：\2 \3 的结果"),
    (rf"{S}: {S} results", r"\1：\2 的结果"),
    (rf"{S} presents {S} dev {S} after finetuning from a checkpoint that has been {S} for ([A-Za-z]) steps",
     r"\1 给出了从已进行 \5 步\4的检查点开始微调后，\2 在开发集上的\3"),
    (rf"we exclude entries that use {S} as one of their components",
     r"我们排除了将 \1 用作组成部分的条目"),
    (rf"the {S} benchmark includes the following datasets, the descriptions of which were originally summarized in {S}",
     r"\1 基准包含以下数据集，这些数据集的说明最初由 \2 汇总"),
    (rf"{S} {S} is a large-scale, crowdsourced entailment classification task {S}",
     r"\1 \2 是一项大规模众包构建的蕴含关系分类任务 \3"),
    (r"given a pair of sentences, the goal is to predict whether the second sentence is an entailment, contradiction, or neutral with respect to the first one",
     "给定一对句子，目标是预测第二句与第一句之间的关系属于蕴含、矛盾还是中立"),
    (rf"{S} {S} is a binary classification task where the goal is to determine if two questions asked on (Quora) are semantically equivalent {S}",
     r"\1 \2 是一项二分类任务，目标是判断在 \3 上提出的两个问题在语义上是否等价 \4"),
    (rf"{S} {S} consists of sentence pairs automatically extracted from online news sources, with human annotations for whether the sentences in the pair are semantically equivalent {S}",
     r"\1 \2 由从在线新闻来源自动提取的句子对组成，并由人工标注每对句子在语义上是否等价 \3"),
    (rf"we fine-tune the model for {S} epochs with a {S} of {S} and a {S} of {S}",
     r"我们将模型微调 \1 个轮次，\2为 \3，\4为 \5"),
    (rf"we primarily report results on two model sizes: {S} {S} and {S} {S}",
     r"我们主要报告两种模型规模的结果：\1 \2 和 \3 \4"),
    (rf"{S} was chosen to have the same {S} as {S} for comparison purposes",
     r"为了便于比较，我们选择了与 \3 的\2相同的 \1"),
    (rf"{S} is described in {S}, but the system has improved substantially after publication",
     r"\1 见 \2 的描述，该系统在论文发表后有显著改进"),
    (rf"{S} advances the state of the art for {S} {S} tasks",
     r"\1 提升了 \2 项 \3 任务的最佳水平"),
    (rf"the code and {S} models are available at {S}", r"代码和\1模型可在 \2 获取"),
)

COMPILED_RULES = [(re.compile(pattern, re.I), replacement) for pattern, replacement in RULES]
LEADING = re.compile(rf"^(?P<mark>•\s*|[–—]\s+)?(?P<label>{TOKEN}\.\s+|"
                     rf"[A-Z]\.{TOKEN}\s+|[A-Z]\s+(?=additional|detailed)|\[\[L\d+\]\]\s*)?", re.I)
FIGURE = re.compile(rf"\b(supplementary )?(figure|table|fig\.)\s+({TOKEN})", re.I)


def sentences(text):
    start = 0
    for gap in SENTENCES.finditer(text):
        if not (ABBREVIATION.search(text[:gap.start()])
                or re.fullmatch(rf"{TOKEN}\.", text[start:gap.start()])):
            yield text[start:gap.start()]
            start = gap.end()
    yield text[start:]


def translate_sentence(sentence, slots):
    sentence = sentence.strip()
    # 图表交叉引用作为名词短语参与更长的句式规则。
    references = {}

    def figure_reference(match):
        supplement, label, number = match.groups()
        prefix = ("补充" if supplement else "") + ("表" if label.lower() == "table" else "图")
        token = f"[[T{len(slots) + len(references) + 1}]]"
        references[token] = prefix + " " + number
        return token

    text = FIGURE.sub(figure_reference, sentence)
    label = LEADING.match(text)[0]
    # 句首若是数据集、模型或词元，占位符属于句子主语。
    lead_slots = SLOT.findall(label)
    if (lead_slots and lead_slots[0] in slots and not
            re.fullmatch(r"\d+(?:\.\d+)*|\([a-z]\)", slots[lead_slots[0]]["source"])):
        bullet = re.match(r"^(?:•\s*|[–—]\s+)", label)
        label = bullet[0] if bullet else ""
    body = text[len(label):]
    # 只有常见图表标签可用短语级替换，正文必须匹配句式。
    punct = {".": "。", "?": "？", ":": "：", ";": "；"}.get(body[-1:], "")
    bare = body[:-1] if punct else body
    bare = bare.replace("ﬁ", "fi").replace("ﬂ", "fl")
    target = None
    if re.fullmatch(rf"(?:{TOKEN}[\s,–—-]*)+", bare):
        if references or any(slots[token]["kind"] == "T" and slots[token]["source"] != slots[token]["target"]
                             for token in SLOT.findall(bare) if token in slots):
            target = bare
    if target is None:
        for pattern, replacement in COMPILED_RULES:
            if match := pattern.fullmatch(bare):
                target = match.expand(replacement)
                break
    if target is None:
        return None
    target = label + target + punct
    return SLOT.sub(lambda m: references.get(m[0], m[0]), target)


def translate(unit):
    pieces = [translate_sentence(s, unit["slots"])
              for s in sentences(unit["masked"])]
    if any(piece is None for piece in pieces):
        return None
    text = "".join(pieces)
    if Counter(SLOT.findall(text)) == Counter(unit["slots"].keys()):
        return text
    return None


def notes(unit):
    terms = {slot["source"]: slot["target"] for slot in unit["slots"].values()
             if slot["kind"] == "T" and slot["source"] != slot["target"]}
    return "；".join(f"{source}＝{target}" for source, target in terms.items())
