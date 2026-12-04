"""句级保真检查。签名保留出现顺序、字面值与次数。"""
import re
from difflib import SequenceMatcher

NUMBER = r"[+−-]?\d+(?:[.,]\d+)*(?:[ \u00a0\u202f]\d{3}(?!\d))*(?:[eE][+−-]?\d+)?"
UNIT_POWER = r"(?:\^[+−-]?\d+|[+−-]\d+|[⁰¹²³⁴⁵⁶⁷⁸⁹⁻]+|\d+)?"
UNIT = (r"(?:Hz|mol|Pa|N|J|W|V|A|K|s|m|g|L|F|S|T|H|Bq|Sv|Gy|C|Ω|eV|rad|sr)"
        rf"{UNIT_POWER}")
UNIT = rf"(?:[qryzafpnumµμcdhkMGTPEZYRQ]|da)?{UNIT}"
UNIT_SUFFIX = rf"(?:[ \t]*[·/⋅][ \t]*[A-Za-zµμΩ]+{UNIT_POWER}|[ \t]+{UNIT}(?!\w))*"
PATTERNS = {
    "numbers": NUMBER,
    "units": rf"{NUMBER}[ \t\u00a0\u202f]*(?:(?:{UNIT}|dB|min|h|bar|rpm)(?!\w){UNIT_SUFFIX}|%|％|‰|°[CF]?|℃|℉|毫米|厘米|千米|毫秒|微克|千克|摄氏度|米|秒|赫兹|毫升)",
    "citations": r"\[(?:\d[\d,\s;–-]*|@[^\]]+)\]|\\(?:[a-zA-Z]*cite[a-zA-Z]*|ref|eqref)\*?(?:\[[^\]]*\]){0,2}\{[^}]*\}|\b[A-Z][a-z]+(?:\s+et al\.)?,?\s*\((?:19|20)\d\d[a-z]?\)|\([^()\n]*(?:19|20)\d\d[a-z]?[^()\n]*\)",
    "entities": r"\b(?:[A-Z]{2,}[A-Za-z0-9-]*|[A-Za-z]+[A-Z][A-Za-z0-9]*|[A-Z][a-z]+(?:[ -][A-Z][a-z]+)+)\b|[《「『][^》」』]+[》」』]",
    "negation": r"\b(?:no|not|never|neither|nor|none|without|cannot|lack(?:s|ed|ing)?)\b|\w+n[’']t\b|没有|并非|未能|尚未|不|无|未|非|ない|なかった|ず",
    "hedges": r"\b(?:may|might|could|would|can|must|should|suggest\w*|indicat\w*|appear\w*|seem\w*|potential\w*|significan\w*|likel\w*|possibl\w*|uncertain\w*|only|exactly|approximately|roughly|demonstrat\w*|prov(?:e|es|ed|en)|confirm\w*|associated|correlat\w*)\b|\babout(?=\s+(?:[+−-]?\d|half\b|one\b|two\b|three\b|a dozen\b))|显著|可能|表明|提示|推测|证明|证实|仅|大约|約|示唆|有意|可能性",
    "quantifiers": r"\b(?:all|any|each|every|some|many|much|most|few|several|more|less|fewer|at least|at most|half|one|two|three|four|five|six|seven|eight|nine|ten|both|either)\b|所有|全部|每|多数|少数|部分|一些|至少|至多|[一二三四五六七八九十百千万两]+[名项组个次倍种例]|すべて|各",
    "logic": r"\b(?:because|therefore|thus|if|unless|while|whereas|due to|lead(?:s|ing)? to|led to|caus\w*|result(?:s|ed|ing)? (?:in|from)|effect(?:s)?|associat\w*|correlat\w*|respectively|increase\w*|decrease\w*|higher|lower|before|after)\b|因果|导致|由于|因此|相关|如果|若|分别|增加|减少|之前|之后",
    "references": r"\b(?:fig(?:ure)?s?|tables?|eq(?:uation)?s?|sections?)\.?\s+[A-Z]?\d+(?:[.-]\d+)*[a-z]?|(?:图|表|式)\s*[A-Z]?\d+(?:[.-]\d+)*[a-z]?",
    "markup": r"\x60+[^\x60\n]+\x60+|(?<!\\)\${1,2}[^$\n]+\${1,2}|\\\([^()]*\\\)|\\\[[^\[\]]*\\\]|\\[a-zA-Z]+\*?(?:\[[^\]]*\]){0,2}(?:\{[^{}]*\})*|[{}\\%$&_^~*<>#=±×÷≤≥≈]|\[[^\]]+\]\([^)]+\)|https?://[^\s<>]+",
}
PATTERNS = {key: re.compile(value, 0 if key == "entities" else re.I)
            for key, value in PATTERNS.items()}
TOKENS = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]|[^\W\d_\u3040-\u30ff\u3400-\u9fff]+|\d+(?:[.,]\d+)*|[^\w\s]", re.U)


def signatures(text, terms=()):
    result = {key: tuple(m.group(0) for m in pattern.finditer(text))
              for key, pattern in PATTERNS.items()}
    result["glossary"] = {term: text.count(term) for term in terms}
    # 单个首字母大写词在句中可能是姓氏、项目名或地名。
    result["proper_words"] = tuple(word.group() for word in
        re.finditer(r"\b[A-Z][a-z]{2,}\b", text) if word.start() > 0)
    return result


HORIZONTAL_SPACE = r"[ \t\u00a0\u202f\u3000]"
ET_AL = re.compile(rf"(\bet al){HORIZONTAL_SPACE}+\.", re.I)
INITIAL_LOWERCASE = re.compile(r"^[a-z]{2,}(?=\s|[,.!?;:])")
ABBREVIATION = re.compile(r"\b[A-Z]{2,}\b")


def violations(original, revised, terms=(), *, mechanical=False, operations=()):
    # 只撤销有明确来源的新增展开及句首大小写，再比较其他保护项。
    if mechanical:
        for operation in reversed(operations):
            rule = operation.get("rule")
            if rule == "first_expansion":
                revised = revised.replace(operation["revised"], operation["original"], 1)
            elif rule == "initial_case" and revised.startswith(operation["revised"]):
                revised = operation["original"] + revised[1:]
    before, after = signatures(original, terms), signatures(revised, terms)
    if mechanical:
        for fingerprint, text in ((before, original), (after, revised)):
            fingerprint["citations"] = signatures(ET_AL.sub(r"\1.", text))["citations"]
    return [key for key in before if before[key] != after[key]]


def edit_rate(original, revised):
    before, after = TOKENS.findall(original), TOKENS.findall(revised)
    diff = SequenceMatcher(None, before, after, autojunk=False)
    changed = sum(max(j - i, v - u) for code, i, j, u, v in diff.get_opcodes()
                  if code != "equal")
    return changed / max(len(before), len(after), 1)


MECHANICAL_RULES = (
    (ET_AL, r"\1.", "语法", "移除缩写点前空格"),
    (re.compile(rf"\b(the|of|in|for|with|and)(?:{HORIZONTAL_SPACE}+\1)+\b(?={HORIZONTAL_SPACE}+[A-Za-z])", re.I),
     r"\1", "冗余", "删除连续重复虚词"),
    (re.compile(r"(?<=[^\W\d_])[ \u3000]{2,}(?=[^\W\d_])"), " ", "冗余", "合并词间多余空格"),
    (re.compile(r"(?<=[^\W_]|[)）\]])[ \u3000]+(?=[.,;:!?，。；：！？](?![ \u3000]*\d))"),
     "", "语法", "移除标点前空格"),
    (re.compile(r"(?<=[A-Za-z])[，：](?= *[A-Za-z])"),
     lambda m: {"，": ",", "：": ":"}[m[0]], "语法", "统一英文标点宽度"),
    (re.compile(r"(?<=[\u3400-\u9fff])[,:](?=[\u3400-\u9fff])"),
     lambda m: {",": "，", ":": "："}[m[0]], "语法", "统一中文标点宽度"),
    (re.compile(r"(?<=[A-Za-z])[！？]+(?=$)"),
     lambda m: m[0].translate(str.maketrans("！？", "!?")), "语法", "统一英文标点宽度"),
    (re.compile(r"(?<=[\u3400-\u9fff])[!?]+(?=$)"),
     lambda m: m[0].translate(str.maketrans("!?", "！？")), "语法", "统一中文标点宽度"),
)
LITERAL = re.compile(r"\x60|[\"“”‘’「」『』]|(?<!\w)'|'(?!\w)|https?://")
REVIEW_PATTERNS = (
    (re.compile(r"\bin order to\b", re.I), "冗余", "检查目的短语是否可简化"),
    (re.compile(r"\bdiscuss(?:es|ed|ing)?\s+about\b", re.I), "搭配", "检查动词与宾语的搭配"),
)
LOCAL_LANGUAGE_RULES = (
    (re.compile(r"^[Ii]n order to(?= [a-z])"), "To", "冗余", "精简句首目的短语"),
    (re.compile(r"\b(discuss(?:es|ed|ing)?) +about\b", re.I), r"\1", "搭配", "删除 discuss 后多余的介词 about"),
    (re.compile(r"\b(?:was|were) consist of\b"), "consisted of", "语法", "修正 consist of 的过去时形式"),
)


def suspicious_points(text):
    hints = [{"type": kind, "reason": reason}
             for pattern, kind, reason in REVIEW_PATTERNS if pattern.search(text)]
    if not (LITERAL.search(text) or PATTERNS["markup"].search(text)):
        hints.extend({"type": kind, "reason": reason}
                     for pattern, _, kind, reason in MECHANICAL_RULES if pattern.search(text))
        if INITIAL_LOWERCASE.match(text):
            hints.append({"type": "语法", "reason": "检查句首大小写"})
    return hints


def mechanical_candidate(text, terms, first_expansions=None, *, sentence_start=True):
    # 避免改动引语、源码以及含内联公式或命令的句子。
    if LITERAL.search(text) or signatures(text)["markup"]:
        return None
    revised, operations = text, []

    def apply(left, right, part, kind, reason, rule=None):
        nonlocal revised
        operation = {"original": revised[left:right], "revised": part, "type": kind, "reason": reason}
        if rule:
            operation["rule"] = rule
        candidate = revised[:left] + part + revised[right:]
        if rule == "first_expansion" and any(candidate.count(term) < revised.count(term) for term in terms):
            return
        if not violations(text, candidate, terms, mechanical=True, operations=(*operations, operation)):
            revised = candidate
            operations.append(operation)

    for pattern, replacement, kind, reason in (*MECHANICAL_RULES, *LOCAL_LANGUAGE_RULES):
        for match in reversed(list(pattern.finditer(revised))):
            part = replacement(match) if callable(replacement) else match.expand(replacement)
            apply(*match.span(), part, kind, reason)
    if sentence_start and INITIAL_LOWERCASE.match(revised):
        # 保护术语的原始大小写，包括位于句首的缩写或产品名。
        capitalized = revised[0].upper() + revised[1:]
        if all(capitalized.count(term) == revised.count(term) for term in terms):
            apply(0, 1, capitalized[0], "语法", "句首字母改为大写", "initial_case")

    for short, long in (first_expansions or {}).items():
        match = re.search(rf"\b{short}\b", revised)
        if not match:
            continue
        before, after = revised[:match.start()], revised[match.end():]
        if before[-1:] in ("-", "/", "‐", "–") or after[:1] in ("-", "/", "‐", "–"):
            continue
        # 保留已有的“全称（缩写）”或“缩写（全称）”，以及括号内的缩写。
        words = r"\s+".join(map(re.escape, long.split()))
        if (re.search(rf"\b{words}\s*$", before, re.I)
                or re.match(rf"\s*[（(]\s*{words}\s*[）)]", after, re.I)
                or before.rstrip().endswith(("(", "（"))):
            continue
        if match.start() == 0:
            long = long[0].upper() + long[1:]
        apply(*match.span(), f"{long} ({short})", "术语", "首次出现时补写已知全称", "first_expansion")
    if not operations:
        return None
    reason = "、".join(dict.fromkeys(op["reason"] for op in operations))
    return {"revised": revised, "type": operations[0]["type"],
            "change_type": list(dict.fromkeys(op["type"] for op in operations)),
            "reason": reason if len(reason) <= 30 else "逐处修订理由见变更日志",
            "risk": "low", "edit_rate": edit_rate(text, revised), "mechanical": True,
            "mechanical_edits": operations}

