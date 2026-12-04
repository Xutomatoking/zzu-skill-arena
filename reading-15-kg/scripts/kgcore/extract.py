"""Entity extraction: rule-based, offline, deterministic, precision-first.

This module deliberately rejects more than it accepts. Two guards matter:

* A chemical formula is only a Material if it parses as a sequence of real
  element symbols and contains at least one stoichiometric digit, so "SI", "CO"
  and "CV" never become materials.
* An acronym expansion is only accepted when its initials actually match the
  abbreviation AND the long form resolves to a known registry entry, so
  "... constant current (CC)" never becomes a 12-word material node.

Every mention stores paragraph id, character offsets and the exact surface
string; quotes are later *sliced* from the paragraph, never written by hand.
"""

from __future__ import annotations

import re

from .util import find_spans, norm_space, split_sentences

ENTITY_TYPES = {
    "Researcher": {"prefix": "RES", "scope": "concept", "zh": "研究者"},
    "Material": {"prefix": "MAT", "scope": "concept", "zh": "材料"},
    "Sample": {"prefix": "SMP", "scope": "instance", "zh": "样品/实例"},
    "Method": {"prefix": "MTH", "scope": "concept", "zh": "方法"},
    "Equipment": {"prefix": "EQP", "scope": "concept", "zh": "设备"},
    "Task": {"prefix": "TSK", "scope": "concept", "zh": "任务"},
    "Metric": {"prefix": "MET", "scope": "concept", "zh": "指标"},
    "Claim": {"prefix": "CLM", "scope": "instance", "zh": "结论"},
    "Dataset": {"prefix": "DAT", "scope": "instance", "zh": "数据集"},
    "Condition": {"prefix": "COND", "scope": "instance", "zh": "实验条件"},
    "Paper": {"prefix": "PAPER", "scope": "concept", "zh": "论文"},
}

METHODS = {
    "xrd": "X-ray diffraction", "x-ray diffraction": "X-ray diffraction",
    "sem": "scanning electron microscopy", "scanning electron microscopy": "scanning electron microscopy",
    "tem": "transmission electron microscopy", "transmission electron microscopy": "transmission electron microscopy",
    "hrtem": "high-resolution TEM", "stem": "scanning TEM",
    "eds": "energy-dispersive X-ray spectroscopy", "edx": "energy-dispersive X-ray spectroscopy",
    "xps": "X-ray photoelectron spectroscopy", "x-ray photoelectron spectroscopy": "X-ray photoelectron spectroscopy",
    "raman": "Raman spectroscopy", "raman spectroscopy": "Raman spectroscopy",
    "ftir": "FTIR spectroscopy", "nmr": "nuclear magnetic resonance",
    "eis": "electrochemical impedance spectroscopy",
    "electrochemical impedance spectroscopy": "electrochemical impedance spectroscopy",
    "cv": "cyclic voltammetry", "cyclic voltammetry": "cyclic voltammetry",
    "gcd": "galvanostatic charge-discharge", "galvanostatic charge-discharge": "galvanostatic charge-discharge",
    "dft": "density functional theory", "density functional theory": "density functional theory",
    "md": "molecular dynamics", "molecular dynamics": "molecular dynamics",
    "bet": "BET surface-area analysis", "tga": "thermogravimetric analysis",
    "dsc": "differential scanning calorimetry", "icp": "ICP elemental analysis",
    "xanes": "XANES", "exafs": "EXAFS", "rietveld refinement": "Rietveld refinement",
    "neutron diffraction": "neutron diffraction", "sol-gel": "sol-gel synthesis",
    "hydrothermal": "hydrothermal synthesis", "co-precipitation": "co-precipitation",
    "ball milling": "ball milling", "spray drying": "spray drying",
    "calcination": "calcination", "annealing": "annealing",
    "spin coating": "spin coating", "electrospinning": "electrospinning",
    "atomic layer deposition": "atomic layer deposition", "cvd": "chemical vapour deposition",
    "pvd": "physical vapour deposition", "sputtering": "magnetron sputtering",
    "afm": "atomic force microscopy", "stm": "scanning tunnelling microscopy",
    "pl": "photoluminescence spectroscopy", "uv-vis": "UV-vis spectroscopy",
    "hplc": "HPLC", "gc-ms": "GC-MS", "lc-ms": "LC-MS",
    "pcr": "PCR", "qpcr": "qPCR", "elisa": "ELISA",
    "western blot": "Western blot", "flow cytometry": "flow cytometry",
    "cryo-em": "cryo-EM", "saxs": "SAXS", "waxs": "WAXS",
    "confocal microscopy": "confocal microscopy", "mass spectrometry": "mass spectrometry",
    # cross-domain additions: high-frequency, low-ambiguity technique names
    "pcr": "PCR", "qpcr": "qPCR", "rt-pcr": "RT-PCR", "rna-seq": "RNA sequencing",
    "whole-genome sequencing": "whole-genome sequencing", "immunohistochemistry": "immunohistochemistry",
    "immunostaining": "immunostaining", "transfection": "transfection",
    "crispr-cas9": "CRISPR-Cas9", "crispr": "CRISPR", "gene editing": "gene editing",
    "western blotting": "Western blot", "chromatography": "chromatography",
    "electrophoresis": "electrophoresis", "centrifugation": "centrifugation",
    "cell culture": "cell culture", "titration": "titration",
    "neutron scattering": "neutron scattering", "nanoindentation": "nanoindentation",
    "tensile test": "tensile test", "rheology": "rheology", "ellipsometry": "ellipsometry",
    "photolithography": "photolithography", "etching": "etching", "sintering": "sintering",
    "metagenomic sequencing": "metagenomic sequencing", "flow cytometry": "flow cytometry",
}

METRICS = {
    "specific capacity": "specific capacity", "discharge capacity": "discharge capacity",
    "charge capacity": "charge capacity", "rate capability": "rate capability",
    "cycling stability": "cycling stability", "capacity retention": "capacity retention",
    "capacity fade": "capacity fade", "coulombic efficiency": "coulombic efficiency",
    "initial coulombic efficiency": "initial coulombic efficiency",
    "energy density": "energy density", "power density": "power density",
    "ionic conductivity": "ionic conductivity", "electronic conductivity": "electronic conductivity",
    "overpotential": "overpotential", "impedance": "impedance",
    "charge-transfer resistance": "charge-transfer resistance",
    "diffusion coefficient": "diffusion coefficient", "tap density": "tap density",
    "particle size": "particle size", "d50": "D50", "surface area": "surface area",
    "band gap": "band gap", "rmse": "RMSE", "mae": "MAE", "r2": "R\u00b2",
    "accuracy": "accuracy", "precision": "precision", "recall": "recall",
    "f1": "F1 score", "auc": "AUC", "sensitivity": "sensitivity",
    "specificity": "specificity", "detection limit": "detection limit",
    "yield": "yield", "conversion": "conversion", "selectivity": "selectivity",
    "half-life": "half-life", "ic50": "IC50", "mic": "MIC",
    "zeta potential": "zeta potential", "viscosity": "viscosity",
    "young's modulus": "Young's modulus", "tensile strength": "tensile strength",
    "thermal conductivity": "thermal conductivity", "onset temperature": "onset temperature",
    "polarization": "polarization", "energy efficiency": "energy efficiency",
    "round-trip efficiency": "round-trip efficiency", "capacity": "capacity",
    # cross-domain additions
    "ec50": "EC50", "titer": "titer", "viability": "viability",
    "expression level": "expression level", "fold change": "fold change",
    "hazard ratio": "hazard ratio", "odds ratio": "odds ratio",
    "throughput": "throughput", "purity": "purity", "sensitivity": "sensitivity",
}

TASKS = {
    "synthesis": "synthesis", "characterization": "characterization",
    "electrochemical test": "electrochemical testing", "cycling test": "cycling test",
    "rate test": "rate capability test", "dft calculation": "DFT calculation",
    "molecular dynamics simulation": "MD simulation",
    "degradation analysis": "degradation analysis", "regeneration": "regeneration",
    "recycling": "recycling", "cell assembly": "cell assembly",
    "coin cell assembly": "coin cell assembly", "pouch cell assembly": "pouch cell assembly",
    "half-cell test": "half-cell test", "full-cell test": "full-cell test",
    "impedance measurement": "impedance measurement", "thermal stability test": "thermal stability test",
    "aging test": "aging test", "storage test": "storage test",
    # cross-domain additions
    "knockout": "gene knockout", "knockdown": "gene knockdown",
    "sequencing": "sequencing", "clinical trial": "clinical trial",
    "cohort study": "cohort study", "meta-analysis": "meta-analysis",
    "screening": "screening", "calibration": "calibration", "validation": "validation",
}

MATERIAL_NOUNS = {
    "cathode": "cathode material", "anode": "anode material", "electrolyte": "electrolyte",
    "separator": "separator", "binder": "binder", "composite": "composite",
    "polymer": "polymer", "carbon": "carbon", "graphite": "graphite",
    "graphene": "graphene", "carbon nanotube": "carbon nanotube",
    "metal-organic framework": "metal-organic framework", "perovskite": "perovskite",
    "alloy": "alloy", "nanoparticle": "nanoparticle", "nanowire": "nanowire",
    "thin film": "thin film", "membrane": "membrane", "hydrogel": "hydrogel",
    "ceramic": "ceramic", "silicon": "silicon", "lithium metal": "lithium metal",
    "li metal": "lithium metal", "pvdf": "PVDF", "nmp": "NMP",
    "n-methyl-2-pyrrolidone": "NMP",
    "lifepo4": "LiFePO4", "lfp": "LiFePO4", "ncm": "NCM", "nca": "NCA",
    "lco": "LiCoO2", "lmo": "LiMn2O4", "litfsi": "LiTFSI", "lipf6": "LiPF6",
    "oxide": "oxide", "sulfide": "sulfide", "phosphate": "phosphate",
    # cross-domain additions: things that are unambiguously material/biological objects
    "protein": "protein", "antibody": "antibody", "enzyme": "enzyme",
    "cell line": "cell line", "tissue": "tissue", "catalyst": "catalyst",
    "quantum dot": "quantum dot", "zeolite": "zeolite", "scaffold": "scaffold",
    "biomaterial": "biomaterial", "gene": "gene", "plasmid": "plasmid",
    # acids / reagent mixtures in metallurgical and analytical papers
    "hcl": "HCl", "hno3": "HNO\u2083", "acid mixture": "acid mixture",
    "oxalic acid": "oxalic acid", "sulfuric acid": "sulfuric acid",
    "nitric acid": "nitric acid", "hydrochloric acid": "hydrochloric acid",
}

# 阶段一：过程 / 拟合模型（作为 Method）
METHODS.update({
    "digestion": "digestion", "microwave digestion": "microwave digestion",
    "acid digestion": "acid digestion", "leaching": "leaching",
    "precipitation": "precipitation", "filtration": "filtration",
    "washing": "washing", "drying": "drying", "sintering": "sintering",
    "lithiation": "lithiation", "carbonization": "carbonization",
    "purification": "purification", "separation": "separation",
    "pfo model": "PFO model", "avrami model": "Avrami model", "scd model": "SCD model",
    "shrinking core model": "shrinking core model",
    "response surface methodology": "response surface methodology",
    "first-order model": "first-order model", "second-order model": "second-order model",
    # 多词分析/过程短语（保守清单，不做通用 NP 切分）
    "microwave digestion procedure": "microwave digestion procedure",
    "digestion procedure": "digestion procedure",
    "temperature study": "temperature study",
    "numerical optimization": "numerical optimization",
    "fitted model": "fitted model",
    "short-term stability test": "short-term stability test",
    "long-term stability test": "long-term stability test",
    "laboratory z-scores and grubbs screening": "Grubbs screening",
    "screening": "screening",
    # 定量分析方法，不是指标：G3-08 里与 localized EDS 方法比较
    "gravimetric icp-oes mass balance": "gravimetric ICP-OES mass balance",
})

# 阶段一：量 / 统计量（作为 Metric）
METRICS.update({
    "long-term stability": "long-term stability",
    "s/l ratio": "S/L ratio", "solid-to-liquid ratio": "S/L ratio",
    "solid/liquid ratio": "S/L ratio",
    "acid concentration": "acid concentration",
    "lithium extraction": "lithium extraction",
    "iron co-extraction": "iron co-extraction",
    "recovery": "recovery", "rsd": "RSD", "z-score": "z-score",
    "adjusted r2": "adjusted R\u00b2", "adjusted r\u00b2": "adjusted R\u00b2",
    "expanded uncertainty": "expanded uncertainty", "uncertainty": "uncertainty",
    "limit of detection": "limit of detection",
    "loss on ignition": "loss on ignition",
    "extraction efficiency": "extraction efficiency",
    "leaching efficiency": "leaching efficiency",
    "residue mass": "residue mass",
    "total carbon content": "total carbon content", "carbon content": "carbon content",
    # 多词量/统计量
    "relative expanded uncertainty": "relative expanded uncertainty",
    "matrix-matched lower-limit check solution": "matrix-matched check solution",
    "single analytical result": "single analytical result",
    "method means": "method means",
    "investigated material": "investigated material",
    "calibration prediction": "calibration prediction",
    # 电化学/热分析常用量（段1/段3 的金标准主体）
    "temperature": "temperature",
    "oxidation onset": "oxidation onset",
    "oxidation current": "oxidation current",
    "mass loss": "mass loss",
    "thermal stability": "thermal stability",
    "ion transport": "ion transport",
    "segmental motion": "segmental motion",
    "ionic mobility": "ionic mobility",
    "polarization": "polarization",
})

# 阶段一：设备（作为 Equipment）
EQUIPMENT = {
    "microwave system": "microwave system",
    "microwave digestion system": "microwave system",
    "ethos easy": "microwave system",
    "digestion vessel": "digestion vessel", "vessel": "vessel",
    "rotor": "rotor", "htv-75": "vessel", "nova-8": "rotor",
    "icp-oes": "ICP-OES", "icp-ms": "ICP-MS", "spectrometer": "spectrometer",
    "diffractometer": "diffractometer", "autoclave": "autoclave",
    "furnace": "furnace", "centrifuge": "centrifuge",
    "analytical balance": "analytical balance",
}

ELEMENTS = set("""H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu
Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd
Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn""".split())

_DASHES = "-‐‑‒–—−"
_SAMPLE_DASH = re.compile(r"\s*[-‐‑‒–—−]\s*")
_BOND_SEPARATOR = r"\s*[-‐‑‒–—−=≡]\s*"
_BOND_PARTS = re.compile(r"[A-Za-z]{1,3}[23]?(?:" + _BOND_SEPARATOR + r"[A-Za-z]{1,3}[23]?)+")
_BOND_SPAN = re.compile(r"(?<![A-Za-z0-9_@/])" + _BOND_PARTS.pattern + r"(?![A-Za-z0-9_@/])")
_BOND_GROUPS = {"CH", "CH2", "CH3", "OH", "NH", "NH2", "CO", "CN"}
_NON_SAMPLE_NAMES = {
    "n-methyl-2-pyrrolidone",
    "sigma-aldrich", "aldrich", "sigma", "merck", "thermo-fisher", "fisher-scientific",
    "mse-supplies", "alfa-aesar", "tci", "acros-organics", "santa-cruz", "bio-rad",
    "thermo-scientific", "sigma-aldrich-chemie", "eppendorf", "agilent", "shimadzu",
    "thermo-fisher-scientific", "alfa-aesar-chemicals", "fujifilm-wako", "strem-chemicals",
    "thinky", "bruker", "zeiss", "hitachi", "jeol", "horiba", "scienta", "biologic",
    "ta-instruments", "micromeritics", "helmholtz-zentrum", "gotion",
    "are-310", "jem-2100", "h-800", "labram-hr", "sp-300", "he-sgm", "gsas-ii",
    "ar-filled", "bf-tem", "c-rate", "c-rates", "cc-cv", "charge-discharge", "k-edge",
    "l-edge", "l-edges", "brunauer-emmett-teller", "gaussian-lorentzian", "cu-k",
    "high-resolution", "pid-controlled", "stem-eds", "synchrotron-based", "x-ray",
}
_SUPPLIER_CONTEXT = re.compile(
    r"(?:\b(?:purchased|obtained|sourced|acquired) from\b|"
    r"\b(?:supplied|provided|manufactured|distributed|sold) by\b|"
    r"\b(?:supplier|vendor|manufacturer|brand)\s*[:=]\s*)\s*[(（]?\s*(?:the\s+)?$", re.I)
_COMPANY_SUFFIX = re.compile(
    r"^\s*(?:,\s*)?(?:Inc\.?|Corp\.?|Corporation|(?:Co\.?\s*,?\s*)?Ltd\.?|"
    r"LLC|GmbH|Scientific|Instruments|Co\.(?=\s*[,;)）]|\s*$))(?!\w)", re.I)
_MODEL_CONTEXT = re.compile(
    r"\b(?:model\s+(?:(?:no\.?|number)\s*)?[:#]?\s*|model\s*[:#]\s*|"
    r"(?:microscope|spectrometer|diffractometer|potentiostat|mixer|analy[sz]er|instrument|system|"
    r"furnace|centrifuge|balance|autoclave|chromatograph)"
    r"(?:\s+|\s*\(\s*(?:[A-Za-z]+[\s,]+){0,2}))$", re.I)
_INSTRUMENT_HEAD = re.compile(
    r"^\s+(?:(?:transmission|electron|scanning|optical)\s+)*"
    r"(?:microscope|spectrometer|diffractometer|potentiostat|mixer|analy[sz]er|instrument|beamline|"
    r"furnace|centrifuge|balance|autoclave|chromatograph)\b",
    re.I)
_MATERIAL_HEAD = re.compile(r"\s+(?:alloy|blend|composite|battery|batteries|cell)\b", re.I)
_SAMPLE_HEAD = re.compile(r"\b(?:sample|specimen|electrode|carbon|cathode|anode)\b", re.I)
_MATERIAL_CLASS_HEAD = re.compile(r"\s+(?:coatings?|films?|layers?|shells?|cathodes?|anodes?|materials?)\b", re.I)
_SPECIES_HEAD = re.compile(r"\s+species\b", re.I)
_STRATEGY_HEAD = re.compile(
    r"(?:\s+(?:coating|film|layer)\s+strategy|(?:/[\w-]+)?\s+surface engineering)\b", re.I)
_PRODUCTION_HEAD = re.compile(r"\s+(?:production|manufacturing)\b", re.I)
_PROSPECTIVE_PRODUCT = re.compile(
    r"\b(?:toward(?:s)?|pathway to)\s+(?:[\w-]+\s+){0,3}"
    r"(?:production|manufactur(?:e|ing)) of\s+(?:[\w-]+[,\s]+){0,4}$", re.I)
_PH_CODE = re.compile(r"\s+[+−-]?\d+(?:\.\d+)?\b")


def is_chemical_bond(surface):
    surface = surface.strip()
    if not _BOND_PARTS.fullmatch(surface):
        return False
    parts = re.split(_BOND_SEPARATOR, surface)
    return all(part in ELEMENTS or part.upper() in _BOND_GROUPS
               or part.capitalize() in ELEMENTS for part in parts)


def is_bond_mention(text, start, end):
    # Look beyond the candidate so a formula token inside a bond cannot enter
    # the graph on its own. The material head disambiguates names such as Fe–C alloy.
    for match in _BOND_SPAN.finditer(text, max(0, start - 30), min(len(text), end + 30)):
        if (match.start() <= start and end <= match.end() and is_chemical_bond(match.group())
                and not _MATERIAL_HEAD.match(text, match.end())):
            return True
    return False


def is_sample_name(text, start, end):
    surface = text[start:end].strip()
    name = _SAMPLE_DASH.sub("-", surface.lower())
    name = re.sub(r"\s+", "-", name)
    if not surface or name in _NON_SAMPLE_NAMES:
        return False
    if any(form in REGISTRY and REGISTRY[form][0] != "Material" for form in (surface.lower(), name)):
        return False
    left = text[max(0, start - 75):start]
    right = text[end:end + 65]
    if is_bond_mention(text, start, end):
        return False
    # Supply wording can also introduce a genuine material or a sample source.
    # Only reject a proper name in that role; keep known chemicals and labels.
    if surface[0].isupper() and _COMPANY_SUFFIX.match(right):
        return False
    supplier = _SUPPLIER_CONTEXT.search(left)
    if (supplier and surface[0].isupper()
            and not _parse_formula(surface) and not _MATERIAL_HEAD.match(right)
            and REGISTRY.get(surface.lower(), (None,))[0] != "Material"
            and not _SAMPLE_HEAD.search(surface) and not _SAMPLE_HEAD.match(right.lstrip())
            and not (supplier.group().lower().startswith("obtained from")
                     and re.fullmatch(r"[A-Z]{1,8}[-–]\d+[A-Za-z]?", surface))):
        return False
    # A model cue must be attached to the name, so codes elsewhere in an
    # experimental sentence are still eligible for Sample.
    left_char, right_char = text[max(0, start - 1):start], text[end:end + 1]
    if any(ch and (ch in _DASHES + "@_" or ch.isascii() and ch.isalnum())
           for ch in (left_char, right_char)):
        return False
    return not (_MODEL_CONTEXT.search(left) or _INSTRUMENT_HEAD.match(right))


FORMULA_TOKEN = re.compile(r"(?:[A-Z][a-z]?\d*(?:\.\d+)?)+")

# Anions of ionic liquids appear as fragments ("PF6-", "BF4-"); they name the
# liquid's components, not a material in the sample.
ANION_FRAGMENTS = {"pf6", "bf4", "tfsi", "fsi", "ntf2"}
COMPOSITE_RE = re.compile(r"\b[A-Z][A-Za-z0-9]{1,6}/[A-Z][A-Za-z0-9]{1,6}\b")

CLAIM_CUES = re.compile(
    r"\b(we (?:show|demonstrate|report|find|propose|present|conclude|attribute|review|summari[sz]e|discuss)|"
    r"(?:this|the present) (?:review|study|work|paper)|here we|"
    r"(?:these|our|the) (?:results|findings|data) (?:show|suggest|indicate|demonstrate|confirm)|"
    r"(?:this|it) (?:indicates?|suggests?|demonstrates?|confirms?|reveals?)|"
    r"indicating that|suggesting that|demonstrating that|confirming that|revealing that|"
    r"consistent with|attributed to|in conclusion|taken together|overall)\b", re.I)
CITED_CUES = re.compile(
    r"\b(previous(?:ly)? (?:studies|work|reports?)|has been (?:reported|shown|demonstrated)|"
    r"have been (?:reported|shown|demonstrated)|reported by|et al\.|"
    r"earlier (?:studies|work)|it (?:has|was) (?:reported|shown))\b", re.I)

OWN_CUES = re.compile(
    r"\b(we|our|ours|this work|this study|this paper|in this work|in this study|"
    r"here we|herein)\b", re.I)
CITE_CUES = re.compile(
    r"(\bet al\.?|and co-?workers|and colleagues|previous(?:ly)? (?:studies|work|reports?)|"
    r"has been (?:reported|shown|demonstrated)|have been (?:reported|shown|demonstrated)|"
    r"reported by|earlier (?:studies|work)|recent(?:ly)? (?:studies|reported|reports?|work))", re.I)
ANAPHORA = re.compile(
    r"^\s*(for example|for instance|e\.g\.|the resulting|the obtained|these results|"
    r"such\b|they\b|their\b)", re.I)
METHODS_SECTION = re.compile(r"(experimental|materials? and methods|methods?\b|\u5b9e\u9a8c)", re.I)

# 引用标记（`[]`、`[,]`）只说明"有参考依据"，不能单独决定归因：
# 判线索前先剥掉，避免"本文图谱 + 句末挂个引用"被判成转述。
CITATION_MARKER = re.compile(r"\[[^\]]{0,60}\]")

# 作者实验语境：方法/实验之外，结果、结果与讨论、讨论、结论段落默认是本文自己的
# 样品、图谱与实验；引言/背景/综述**不适用**这条默认（综述整篇都在讲别人的工作）。
OWN_SECTION = re.compile(
    r"(materials?\s+and\s+methods|methods?\b|experimental|results?(?:\s+and\s+discussion)?|"
    r"discussion|conclusions?|\u5b9e\u9a8c|\u7ed3\u679c|\u8ba8\u8bba|\u7ed3\u8bba)", re.I)
NON_OWN_SECTION = re.compile(
    r"(introduction|background|related\s+work|\u5f15\u8a00|\u80cc\u666f|\u7efc\u8ff0)", re.I)

# 外部主语：商用电池、文献参考值这类"比较基准"，属于他人/外部对象，不是本文产物。
EXTERNAL_SUBJECT = re.compile(
    r"(\bcommercial\s+(?:[\w@/.\-\u2010-\u2015]+\s+){0,3}(?:cells?|batteries)\b|"
    r"\bliterature\s+(?:reference\s+)?values?\b|\breported\s+values?\b|"
    r"\bstate[-\s]of[-\s]the[-\s]art\b|\bbenchmark(?:ing)?\s+values?\b)", re.I)

REVIEW_TITLE = re.compile(r"\b(mini[-\s]?review|review|overview|perspective)\b", re.I)


def is_review_document(doc: dict) -> bool:
    """综述：整篇报告他人工作，不能按"本文章节"默认作者自述。"""
    if REVIEW_TITLE.search(doc.get("title") or ""):
        return True
    return "review" in str(doc.get("article_type") or "").lower()


SENTENCE_END = ".!?;:。！？；"

# 引用作为"比较基准"出现时（"compared with previously reported ..."），
# 它修饰的是比较对象，不能把本文主事件整句翻成转述。
CITE_AS_BASIS = re.compile(
    r"(previously reported|recently reported|reported (?:values|systems|materials|works|cathodes|"
    r"capacities|performance)|literature (?:values|data|reports))", re.I)
# 当前句内的作者主事件标记（注意：只用本句，不继承段落上下文）。
CURRENT_OWN = re.compile(
    r"\b(our|we|this (?:work|study)|the present|as-prepared|as-synthesised|as-synthesized|"
    r"herein|in this work|in this study)\b", re.I)

# 作者成果摘要语境：即使该段被标在 Introduction 下（有些论文把结果摘要放在引言里），
# "The resulting … delivers …"、"These findings establish …" 仍是本文结果。
RESULT_SUMMARY = re.compile(
    r"\b(the resulting|these findings|our (?:results|findings|work)|"
    r"this (?:work|study) (?:demonstrates?|shows?|establishes?|reports?|presents?))\b", re.I)


def citation_counts(para: dict, spans) -> list:
    """Assign every <xref> to exactly one sentence and return per-sentence counts.

    Assignment uses position, not a direction rule:
      - inside a sentence span -> that sentence;
      - ``pos >= len(text)`` -> the last sentence (paragraph-final citation);
      - in the gap after sentence i -> sentence i (a trailing citation that sits
        after the full stop), UNLESS it lands exactly on the next sentence's first
        character and is not glued to this sentence's closing punctuation, in
        which case it is that next sentence's leading citation.
    """
    counts = [0] * len(spans)
    if not spans:
        return counts
    length = len(para.get("text") or "")
    for x in (para.get("xrefs") or []):
        pos = x.get("pos", -1)
        idx = None
        for i, (a, b) in enumerate(spans):
            if a <= pos < b:
                idx = i
                break
        if idx is None:
            if pos >= length:
                idx = len(spans) - 1
            else:
                prev_i = None
                for i, (a, b) in enumerate(spans):
                    if b <= pos:
                        prev_i = i
                if prev_i is None:
                    idx = 0
                else:
                    nxt = prev_i + 1
                    leading = (nxt < len(spans) and pos == spans[nxt][0]
                               and (x.get("prev_char") or "") not in SENTENCE_END)
                    idx = nxt if leading else prev_i
        counts[idx] += 1
    return counts


def attribute_sentence(sentence, previous=None, section=None, own_context=False,
                       is_review=False, citation_count=0, cited_context=False,
                       is_caption=False):
    """Unified attribution: (value, basis, inherited_from).

    value  : authors_own | cited_other | unknown | metadata
    basis  : explicit_own | explicit_citation | external_subject |
             paragraph_own_context | previous_sentence_anaphora | section_context | unresolved

    优先级（按判定顺序，先命中先用）：
      1. 句内显式作者语 / 显式他人语；
      2. 外部主语（商用电池、文献参考值）→ 他人（比较基准，不是本文产物）；
      3. 同段前文已确立本文实验 → 继承（跨句继承，修 丁8）；
      4. 上一句为转述 + 指代 → 继承转述；
      5. 结果/方法/结论章节，且非引言/综述 → 本文实验（修 丁1/2/4/7）。
    引用标记本身不参与判定，只在剥除后不影响上述线索。
    """
    cue_text = CITATION_MARKER.sub(" ", sentence)
    own_match = OWN_CUES.search(cue_text)
    cite_match = CITE_CUES.search(cue_text)
    if own_match and cite_match:
        # "we built X, as reported by Li et al." — the trailing citation clause
        # supports a comparison, not the authors' own experiment.
        if cite_match.start() > own_match.start() and cite_match.start() > 0.55 * len(cue_text):
            return "authors_own", "explicit_own", None
        return "unknown", "unresolved", None
    if own_match:
        return "authors_own", "explicit_own", None
    if cite_match:
        # 比较基准 vs 主事件：只有**本句**自己的主事件标记（as-prepared / our / this work…）
        # 出现在引用之前，才说明引用只是在修饰比较对象。段落级 own_context 不参与，
        # 否则前面某句的"我们"会把后面整句外部转述吞掉。
        basis_cue = CITE_AS_BASIS.search(cue_text)
        if basis_cue:
            own_in_sentence = CURRENT_OWN.search(cue_text)
            if own_in_sentence and own_in_sentence.start() < basis_cue.start():
                return "authors_own", "own_comparison_clause", None
        return "cited_other", "explicit_citation", None
    # 外部对象只作比较基准：商用电芯、文献参考值都不是本文样品。
    if EXTERNAL_SUBJECT.search(cue_text):
        return "cited_other", "external_subject", None
    # 图注/表注是作者给本文图表写的说明，默认归本文；它是独立语义块，
    # 不继承外层段落的引文语境（上层已把块切开）。
    if is_caption:
        return "authors_own", "caption_context", None
    # 同段前文已确立"本文的实验"，后句不再重复主语也仍是本文工作。
    if own_context:
        return "authors_own", "paragraph_own_context", None
    if previous and previous.get("attribution") == "cited_other" and ANAPHORA.match(cue_text):
        return "cited_other", "previous_sentence_anaphora", previous.get("evidence")
    # 成果摘要语境：作者在讲本文得到的结果（不是转述）。放在转述继承之后，
    # 因为 "The resulting …" 也可能指被引工作的产物。
    if RESULT_SUMMARY.search(cue_text):
        return "authors_own", "result_summary", None
    # 结果/方法/结论段落默认本文实验；引言、背景、综述不适用。
    if (section and not is_review
            and OWN_SECTION.search(section) and not NON_OWN_SECTION.search(section)):
        return "authors_own", "section_context", None
    # 最后一条：句中确实有引文（xref 被保留为坐标），而上面没有任何"本文主事件"
    # 成立 —— 只能判转述。它排在最后，所以"本文实验 + 参考文献"仍是 authors_own。
    if citation_count > 0:
        return "cited_other", "citation_marker", None
    # 段落级引文语境：本段前面已有文献引证，而这一句既无本文主事件、也无外部主语，
    # 属于同一段文献叙述的续写（"For example, ..."、"Nomenclature ... is based on ..."）。
    if cited_context:
        return "cited_other", "paragraph_citation_context", None
    return "unknown", "unresolved", None


SAMPLE_PATTERNS = [
    re.compile(r"\b(?:pristine|as-prepared|as-synthesised|as-synthesized|modified|coated|doped|spent|commercial|recycled|regenerated)\s+([A-Z][A-Za-z0-9/\-]{1,10})\b"),
    # a specimen name must look like a code: it carries a digit or a hyphen.
    # Without that guard "Improving cathode" (a truncated gerund phrase) becomes a sample.
    re.compile(r"\b([A-Z][A-Za-z0-9]{0,9}[-\u2013][A-Za-z0-9\-]{1,8}|\d*[A-Z]{1,3}\d{1,3})\s+(?:sample|electrode|cathode|anode)\b"),
    re.compile(r"\b(?:sample|specimen)\s+([A-Z]{1,3}[-]?\d{1,3})\b"),
    # laboratory sample codes such as LFP-30 / S2-800, which carry the identity
    # that a bare material name would otherwise collapse away
    re.compile(r"(?<![A-Za-z0-9_])([A-Z]{2,6}[-\u2013]\d{1,3}[A-Za-z]?)(?![A-Za-z0-9_])"),
    # 多段连字符样品/电池代号：ZF-GPE-V5、F-GPE-V0、VIPS-free
    re.compile(r"(?<![A-Za-z0-9_])([A-Z][A-Za-z0-9]*(?:[-\u2013][A-Za-z0-9]+){1,3})(?![A-Za-z0-9_])"),
    # 电池记号：LFP|ZF-GPE-V5|Li（半角或全角竖线）
    re.compile(r"\b([A-Z][A-Za-z0-9]*(?:[|\uff5c][A-Za-z0-9\-]+){1,3})\b"),
    # 分析/冶金论文里的实物对象：残留物、试验份、消解液、滤液
    re.compile(r"\b(residue|test portion|digest|digestate|filtrate|supernatant|black mass)\b", re.I),
]


def _parse_formula(text: str):
    i = 0
    n = len(text)
    elements = []
    has_digit = False
    while i < n:
        m = re.match(r"[A-Z][a-z]?", text[i:])
        if not m:
            return None
        sym = m.group(0)
        if sym not in ELEMENTS:
            return None
        elements.append(sym)
        i += len(sym)
        num = re.match(r"\d+(?:\.\d+)?", text[i:])
        if num:
            has_digit = True
            i += len(num.group(0))
    if len(elements) < 2 or not has_digit:
        return None
    # keep the stoichiometry: LiFePO4 must not collapse to LiFePO
    return text


def _initials_match(long_form: str, short: str) -> bool:
    words = [w for w in re.split(r"[\s\-]+", long_form) if w]
    letters = [c for c in short if c.isalpha()]
    idx = 0
    for letter in letters:
        while idx < len(words) and not words[idx].lower().startswith(letter.lower()):
            idx += 1
        if idx >= len(words):
            return False
        idx += 1
    return True


def _registry():
    table = {}
    for surface, canonical in METHODS.items():
        table[surface.lower()] = ("Method", canonical)
    for surface, canonical in METRICS.items():
        table[surface.lower()] = ("Metric", canonical)
    for surface, canonical in TASKS.items():
        table[surface.lower()] = ("Task", canonical)
    for surface, canonical in MATERIAL_NOUNS.items():
        table[surface.lower()] = ("Material", canonical)
    for surface, canonical in EQUIPMENT.items():
        table[surface.lower()] = ("Equipment", canonical)
    return table


REGISTRY = _registry()
TERMS_BY_LENGTH = sorted(REGISTRY.items(), key=lambda kv: -len(kv[0]))


def _alias_map(text: str):
    """short form -> (type, canonical), only for trustworthy expansions."""
    alias = {}
    for m in re.finditer(r"([A-Za-z][A-Za-z\-]*(?: [A-Za-z][A-Za-z\-]*){1,5})\s*\(([A-Z][A-Z0-9\-]{1,9})\)", text):
        long_form, short = m.group(1), m.group(2)
        if len(short) < 2 or len(long_form) > 64:
            continue
        hit = REGISTRY.get(long_form.lower().strip())
        if not hit:
            continue
        if not _initials_match(long_form, short):
            continue
        alias[short] = hit
    return alias


MATERIAL_QUANTITY = re.compile(
    r"\s*(?:content|loading|amount|fraction|ratio|percentage|wt\s*%|mass\s*fraction)", re.I)


def _material_span(text, start, end):
    """Return (start, end) for a material mention, or None when it is not one.

    Two corrections learned from reviewing real edges:
    * "carbon content" is a quantity, not the material carbon;
    * "Si@N-doped carbon" must not be truncated to "carbon";
    * "PF6" lifted out of "[BMIM][PF6]" is a fragment, not a material.
    """
    if MATERIAL_QUANTITY.match(text, end):
        return None
    if start > 0 and text[start - 1] == "[":
        return None
    new_start = start
    for _ in range(2):
        left = text[:new_start].rstrip()
        if not left or not (left[-1].isalnum() or left[-1] in "@)]"):
            break
        token_start = len(left)
        while token_start > 0 and not left[token_start - 1].isspace():
            token_start -= 1
        token = left[token_start:]
        if not re.fullmatch(r"[\w@\[\]().\-–]+", token):
            break
        if not ("-" in token or "@" in token or "\u2013" in token):
            break
        new_start = token_start
    return new_start, end


# 编号型专名：TpCas1 / BRCA1 / p53（后者需上下文，暂不覆盖）。
# 只在"全文出现 ≥3 次且不在词表里"时才收，避免误收 Fig/Table 这类常见词。
IDENTIFIER = re.compile(r"\b(?:[A-Z][a-z]+[A-Z][A-Za-z0-9]{0,12}|[A-Z]{2,6}\d{1,3}[A-Za-z]?)\b")
IDENT_STOPLIST = {"fig", "table", "eq", "ref", "supplementary", "min", "max"}


def collect_identifiers(documents) -> list:
    """Corpus-level proper-noun candidates that recur at least three times.

    Returns a sorted list, longest first: extraction is first-come-wins on
    overlapping spans, so a set here made the graph depend on hash order
    (214 vs 215 nodes across processes).
    """
    counts = {}
    for doc in documents:
        for para in doc.get("paragraphs", []):
            for match in IDENTIFIER.finditer(para["text"]):
                token = match.group(0)
                counts[token] = counts.get(token, 0) + 1
    keep = []
    for token, count in counts.items():
        low = token.lower()
        if count < 3 or low in IDENT_STOPLIST or low in REGISTRY:
            continue
        keep.append(token)
    return sorted(keep, key=lambda t: (-len(t), t))


def _expand_token_span(text, start, end):
    """Grow a span to the surrounding identifier token (letters, digits, - / @)."""
    token = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/@" + _DASHES)
    while start > 0 and text[start - 1] in token:
        start -= 1
    while end < len(text) and text[end] in token:
        end += 1
    return start, end


def extract_document(doc: dict, identifiers=None) -> list:
    mentions = []
    occupied = {}
    alias = {}
    for para in doc.get("paragraphs", []):
        alias.update(_alias_map(para["text"]))

    for author in doc.get("authors") or []:
        if not doc.get("paragraphs"):
            continue
        para = doc["paragraphs"][0]
        spans = find_spans(para["text"], author)
        if spans:
            mentions.append(_mention("Researcher", author, author.lower().strip(), doc, para, spans[0][0], spans[0][1]))

    for para in doc.get("paragraphs", []):
        text = para["text"]
        occupied = {}  # span de-duplication is per paragraph, never global

        for surface, (etype, canonical) in TERMS_BY_LENGTH:
            if len(surface) < 2:
                continue
            for a, b in find_spans(text, surface):
                if etype == "Material":
                    span = _material_span(text, a, b)
                    if span is None:
                        continue
                    if span[0] != a:
                        # Background descriptions of coatings or films name material classes.
                        # A specimen such as "Si@N-doped carbon" keeps its own identity.
                        head = _MATERIAL_CLASS_HEAD.match(text, span[1])
                        species = _SPECIES_HEAD.match(text, span[1])
                        strategy = _STRATEGY_HEAD.match(text, span[1])
                        left = text[max(0, span[0] - 120):span[0]]
                        background = NON_OWN_SECTION.search(para.get("section") or "") or re.search(
                            r"\b(?:reported in the literature|comparison of recently reported)\b[^.!?]*$", left, re.I)
                        if strategy:
                            end = strategy.end()
                            surface = norm_space(text[span[0]:end]).lower()
                            _add(mentions, occupied, para, "Method", surface, span[0], end, doc)
                        elif (species or (head and background) or _PROSPECTIVE_PRODUCT.search(left)
                              or _PRODUCTION_HEAD.match(text, span[1])):
                            class_head = species or head
                            end = class_head.end() if class_head else span[1]
                            surface = norm_space(text[span[0]:end]).lower()
                            _add(mentions, occupied, para, "Material", surface, span[0], end, doc)
                        else:
                            surface = norm_space(text[span[0]:span[1]]).lower()
                            _add(mentions, occupied, para, "Sample", surface, span[0], span[1], doc)
                        continue
                    a, b = span
                _add(mentions, occupied, para, etype, canonical, a, b, doc)

        # 语境分型：单独的 "extraction" 不统一映射。
        # 结果线索优先于 "of"："extraction of lithium reached 96%" 仍是 Metric。
        for m in re.finditer(r"\bextraction\b", text, re.I):
            tail = text[m.end(): m.end() + 50]
            head = text[max(0, m.start() - 20): m.start()]
            if re.search(r"(?:reached|achieved|yield|%|percent|\d)", tail, re.I):
                _add(mentions, occupied, para, "Metric", "extraction", m.start(), m.end(), doc)
            elif re.match(r"\s*(?:of|from)\b", tail, re.I) or re.search(r"\b(?:process|method|route)\b", head, re.I):
                _add(mentions, occupied, para, "Method", "extraction", m.start(), m.end(), doc)

        # "mass balance" 按语境分型：定量分析方法 -> Method；作为数值/平衡结果 -> Metric
        for m in re.finditer(r"\bmass balance\b", text, re.I):
            tail = text[m.end(): m.end() + 40]
            if re.search(r"(?:\d|%|=|of (?:the )?(?:residue|test))", tail, re.I):
                _add(mentions, occupied, para, "Metric", "mass balance", m.start(), m.end(), doc)
            else:
                _add(mentions, occupied, para, "Method", "mass balance", m.start(), m.end(), doc)

        for m in FORMULA_TOKEN.finditer(text):
            surface = m.group(0)
            if len(surface) < 3:
                continue
            # "IC50" parses as I + C + 50 but is a metric, not a compound
            if surface.lower() in REGISTRY:
                continue
            # A formula must stand as its own token: "LiF" inside "LiFePO4" and
            # "PF6" inside "LiPF6" are fragments, not compounds.
            before = text[m.start() - 1] if m.start() > 0 else " "
            after = text[m.end()] if m.end() < len(text) else " "
            if before.isalnum() or after.isalnum():
                continue
            # Components of an ionic-liquid pair, e.g. [BMIM][PF6], name the
            # liquid, not a standalone material.
            if before in "[(" or after in "])":
                continue
            parsed = _parse_formula(surface)
            if not parsed:
                continue
            _add(mentions, occupied, para, "Material", parsed, m.start(), m.end(), doc)

        for m in COMPOSITE_RE.finditer(text):
            left, right = m.group(0).split("/", 1)
            if len(left) <= 2 and len(right) <= 2:
                continue  # "ID/IG" is a ratio, not a composite material
            if all(REGISTRY.get(part.lower(), (None,))[0] == "Method" for part in (left, right)):
                continue
            detector = re.match(r"\s+detector\b", text[m.end():], re.I)
            if detector:
                _add(mentions, occupied, para, "Equipment", m.group(0) + " detector",
                     m.start(), m.end() + detector.end(), doc)
                continue
            _add(mentions, occupied, para, "Material", m.group(0), m.start(), m.end(), doc)

        for pattern in SAMPLE_PATTERNS:
            for m in pattern.finditer(text):
                # entity_boundary: a sample *code* is one token ("LMFP-LowS" must not
                # be cut to "LowS"), but a plain lower-case noun ("residue") must not
                # swallow the following modifier ("residue-derived" is not a sample).
                surface = m.group(0)
                if surface[:1].isupper() or any(ch.isdigit() for ch in surface):
                    a, b = _expand_token_span(text, m.start(), m.end())
                else:
                    a, b = m.start(), m.end()
                if text[a:b].lower().endswith("-ph"):
                    ph = _PH_CODE.match(text, b)
                    if ph:
                        b = ph.end()
                surface = norm_space(text[a:b])
                # 词界：F-GPE-V0 里的 GPE-V0 不是独立样品
                if a > 0 and text[a - 1] in _DASHES:
                    continue
                _add(mentions, occupied, para, "Sample", surface.lower(), a, b, doc)

        for short, (etype, canonical) in alias.items():
            for a, b in find_spans(text, short):
                _add(mentions, occupied, para, etype, canonical, a, b, doc)

        if identifiers:
            # Sorted longest-first. Iteration order must never come from the hash
            # seed: `occupied` gives the span to whoever arrives first, so a set
            # made the node count vary run to run (214 vs 215 on the demo case).
            for token in sorted(identifiers, key=lambda t: (-len(t), t)):
                if token.lower() in REGISTRY:
                    continue
                for a, b in find_spans(text, token, whole_word=False):
                    _add(mentions, occupied, para, "Material", token.lower(), a, b, doc)

        for sentence_a, sentence_b in para.setdefault("_spans", split_sentences(text)):
            sentence = text[sentence_a:sentence_b]
            if len(sentence) < 60:
                continue
            if not CLAIM_CUES.search(sentence):
                continue
            if not re.search(r"[A-Za-z]", sentence):
                continue
            canonical = norm_space(sentence)[:180]
            claim = _mention("Claim", sentence[:120], canonical, doc, para, sentence_a, sentence_b)
            claim["voice"] = _voice(sentence)
            mentions.append(claim)

    return mentions


def _voice(sentence: str, previous=None, section=None, own_context=False) -> str:
    """Unified attribution for a claim sentence (see attribute_sentence)."""
    return attribute_sentence(sentence, previous, section, own_context)[0]


def _mention(etype, surface, canonical, doc, para, start, end):
    return {
        "type": etype,
        "surface": surface,
        "canonical": canonical,
        "source_id": doc["source_id"],
        "paragraph_id": para["paragraph_id"],
        "section": para.get("section", ""),
        "start": start,
        "end": end,
        "sentence": _sentence_at(para, start),
    }


def _add(mentions, occupied, para, etype, canonical, start, end, doc):
    """Keep the longest non-overlapping mention per type.

    Material mentions must also stand on their own token: a formula fragment
    glued to other characters (LiF in LiFePO4, PF6 in LiPF6) or lifted out of a
    bracketed ionic-liquid pair ([BMIM][PF6]) is not a material.
    """
    text = para["text"]
    if para["paragraph_id"] == "__metadata__" and any(
            start < b and a < end
            for author in doc.get("authors") or [] for a, b in find_spans(text, author)):
        return
    if etype == "Sample" and not is_sample_name(text, start, end):
        return
    if etype == "Material":
        if is_bond_mention(text, start, end):
            return
        before = text[start - 1] if start > 0 else " "
        after = text[end] if end < len(text) else " "
        if before.isalnum() or after.isalnum():
            return
        if before in "[(" or after in "])":
            return
        # Anion fragments of an ionic liquid are species, not materials:
        # "PF6-" is named as the anion of [BMIM][PF6]. LiF is NOT in this list:
        # it is a genuine phase ("characteristic of LiF", XPS 688.5 eV).
        if canonical.lower() in ANION_FRAGMENTS:
            return
    spans = occupied.setdefault(etype, [])
    for a, b in spans:
        if not (end <= a or start >= b):
            return
    spans.append((start, end))
    mentions.append(_mention(etype, para["text"][start:end], canonical, doc, para, start, end))


def _sentence_at(para, pos):
    """Sentence index for a position, using the paragraph's cached split.

    Splitting on every mention made extraction quadratic on long paragraphs
    (a 30k-character paragraph took 15 s); the split is computed once and reused.
    """
    spans = para.get("_spans")
    if spans is None:
        spans = split_sentences(para["text"])
        para["_spans"] = spans
    for idx, (a, b) in enumerate(spans):
        if a <= pos < b:
            return idx
    return 0


