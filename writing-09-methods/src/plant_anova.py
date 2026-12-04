"""Recompute the three-group PlantGrowth ANOVA from the supplied R data."""

import argparse
from decimal import Decimal
from itertools import combinations
import json
import math
from pathlib import Path
import re
from statistics import mean, stdev


DATA_FRAME = re.compile(
    r"^\s*PlantGrowth\s*<-\s*data\.frame\(\s*weight\s*=\s*c\(([^()]*)\),"
    r"\s*group\s*=\s*factor\(\s*c\(([^()]*)\),\s*levels\s*=\s*1\s*:\s*3\s*,"
    r'\s*labels\s*=\s*c\(("[^"\n]+"\s*,\s*"[^"\n]+"\s*,\s*"[^"\n]+")\)\s*\)\s*\)',
    re.MULTILINE,
)
SCRIPT = "src/plant_anova.py"
COMPARISON_LIMITATION = (
    "精确置换检验没有自由度参数，df 记为 not_reported。"
    "两项双侧 p 值未做多重比较校正，检验依赖原假设下组标签可交换。"
)


def read_groups(path):
    material = path.read_text(encoding="utf-8-sig")
    match = DATA_FRAME.search(material)
    if match is None:
        raise ValueError("缺少可解析的 PlantGrowth 干重、分组编码或标签")

    weights = [Decimal(value.strip()) for value in match[1].split(",")]
    codes = [int(value) for value in match[2].split(",")]
    labels = json.loads(f"[{match[3]}]")
    if (len(weights) != len(codes) or set(codes) != {1, 2, 3}
            or len(set(labels)) != 3 or not all(weight.is_finite() for weight in weights)):
        raise ValueError("干重观测与三个分组的对应关系无效")

    groups = {label: [] for label in labels}
    for weight, code in zip(weights, codes):
        groups[labels[code - 1]].append(weight)
    if any(len(values) < 2 for values in groups.values()):
        raise ValueError("各组至少需要两条观测才能计算样本标准差")

    source = {"file": path.name,
              "lines": [material.count("\n", 0, match.start(1)) + 1,
                        material.count("\n", 0, match.end(3)) + 1]}
    return groups, source


def calculate(path):
    groups, source = read_groups(path)
    return anova(groups, source)


def anova(groups, source):
    groups = {label: list(map(float, values)) for label, values in groups.items()}
    weights = [weight for values in groups.values() for weight in values]
    summaries = {
        label: {"n": len(values), "mean": mean(values), "sd": stdev(values)}
        for label, values in groups.items()
    }
    grand_mean = mean(weights)
    ss_between = math.fsum(row["n"] * (row["mean"] - grand_mean) ** 2
                           for row in summaries.values())
    ss_within = math.fsum((weight - summaries[label]["mean"]) ** 2
                          for label, values in groups.items() for weight in values)
    if ss_within <= 0:
        raise ValueError("组内均方为零，无法计算有限的 F 统计量")

    df_between = len(groups) - 1
    df_within = len(weights) - len(groups)
    f = (ss_between / df_between) / (ss_within / df_within)
    # For numerator df = 2, the F distribution has this closed-form upper tail.
    p = math.exp(-df_within / 2 * math.log1p(2 * f / df_within))
    return {
        "f": f,
        "df_between": df_between,
        "df_within": df_within,
        "p": p,
        "groups": summaries,
        "source": source,
        "script": SCRIPT,
    }


def control_comparisons(groups, source):
    if "ctrl" not in groups:
        raise ValueError("材料缺少 ctrl 对照组")

    control = groups["ctrl"]
    summaries = {
        label: {"n": len(values), "mean": float(mean(values)), "sd": float(stdev(values))}
        for label, values in groups.items()
    }
    rows = []
    for label, treatment in groups.items():
        if label == "ctrl":
            continue
        # Multiply the difference of means by both group sizes to compare ties
        # directly in the precision of the original decimal observations.
        combined = treatment + control
        total_weight = sum(combined)
        total_size = len(combined)
        size = len(treatment)
        observed = total_size * sum(treatment) - size * total_weight
        extreme = sum(
            abs(total_size * sum(sample) - size * total_weight) >= abs(observed)
            for sample in combinations(combined, size)
        )
        rows.append({
            "name": f"{label} vs ctrl（干重）",
            "groups": [{"label": name, **summaries[name]} for name in (label, "ctrl")],
            "test": {
                "name": "双侧精确置换检验（均值差，未校正）",
                "statistic": float(observed / (size * len(control))),
                "df": "not_reported",
                "p": extreme / math.comb(total_size, size),
            },
            "source": source,
        })
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("material", type=Path)
    args = parser.parse_args()
    print(json.dumps(calculate(args.material), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
