"""领域配置与路由。

作者的决定（D-009）：
* 主场景是研究论文，综述只保留基础兼容；
* 关系稀疏时如实报缺，不放宽证据标准；
* 做轻量领域自适应：电池 / 生物医学 / 通用三套线索，简单透明路由；
* 通用词表冻结，领域线索单独成包，每条都要能被回归测试约束；
* 输出"领域适配度"自检，只警告不阻断。

路由原则：按标记词命中数选领域；命中不足则回退 generic。
"""

from __future__ import annotations

import re

# 领域标记词：只用于判断"这篇属于哪个领域"，不用于抽边。
BATTERY_MARKERS = ("lifepo4", "cathode", "anode", "electrolyte", "lithium",
                   "capacity", "cycling", "lithium-ion", "battery", "electrode")
BIOMED_MARKERS = ("crispr", "gene", "protein", "cell", "expression", "knockout",
                  "patient", "assay", "enzyme", "antibody", "rna", "dna", "mouse",
                  "tissue", "clinical", "mutation")

MIN_MARKER_HITS = 3

# 生物医学线索包：每条都要求"主语—线索—宾语"同句，且类型受 REL_TYPES 约束。
BIOMED_CUES = [
    (re.compile(r"\b(?:was|were|is|are)\s+(?:strongly\s+|significantly\s+)?associated with\b", re.I),
     "associated_with", 0.7),
    (re.compile(r"\bcorrelat(?:es|ed|ion)\s+with\b", re.I), "associated_with", 0.7),
    (re.compile(r"\b(?:up-?regulates?|down-?regulates?|regulates?|activates?|inhibits?|suppresses?|induces?)\b", re.I),
     "regulates", 0.75),
    (re.compile(r"\b(?:interacts? with|binds? to|targets?)\b", re.I), "interacts_with", 0.75),
    (re.compile(r"\b(?:knockout|knockdown|deletion|overexpression)\s+of\b", re.I), "regulates", 0.7),
]

GENERIC_CUES = []  # 通用线索就是 relations.CUES 里那批，由调用方拼接

PROFILES = {
    "battery": {"markers": BATTERY_MARKERS, "cues": []},
    "biomed": {"markers": BIOMED_MARKERS, "cues": BIOMED_CUES},
    "generic": {"markers": (), "cues": []},
}


def detect_domain(corpus: dict) -> dict:
    """Return {'name', 'marker_hits', 'low_confidence'} for the whole input."""
    text = []
    for doc in corpus.get("documents", []):
        for para in doc.get("paragraphs", []):
            text.append(para["text"])
    blob = " ".join(text).lower()

    hits = {}
    for name, profile in PROFILES.items():
        count = 0
        for marker in profile["markers"]:
            count += len(re.findall(r"\b" + re.escape(marker) + r"\b", blob))
        hits[name] = count

    best = max(hits, key=lambda k: (hits[k], k != "generic"))
    if hits[best] < MIN_MARKER_HITS:
        best = "generic"
    return {
        "name": best,
        "marker_hits": hits,
        "low_confidence": hits.get(best, 0) < MIN_MARKER_HITS or best == "generic",
        "note": "label only affects which cue pack is added; evidence rules never change",
    }


def cues_for(domain_name: str) -> list:
    return list(PROFILES.get(domain_name, PROFILES["generic"])["cues"])
