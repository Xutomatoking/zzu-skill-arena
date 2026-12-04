# 示例图谱精度自检

在 `examples/case_demo` 复跑得到的 110 条边中，使用 Python 3.12 的 `random.Random(15).sample(graph["edges"], 20)` 按导出顺序无放回抽取 20 条。逐条检查主客体的图谱类型及其在原文中的实际角色，再核对谓词、图表标题、作者元数据或样品命名等关系依据。两项均匹配才通过。对于 `supported` 边，按原文足以支持的强度判定。

**通过 19/20（95%）**。`instance_of` 为 4/5（80%），其余抽到的边类型均通过。分类型样本较小，未抽到的关系类型没有精度估计。

| 关系 | 通过／抽检 | 通过率 |
| --- | ---: | ---: |
| `authored_by` | 5/5 | 100% |
| `instance_of` | 4/5 | 80% |
| `reports_condition` | 4/4 | 100% |
| `reports_dataset` | 3/3 | 100% |
| `has_metric` | 1/1 | 100% |
| `compares_with` | 1/1 | 100% |
| `uses` | 1/1 | 100% |

| 边 ID | 原文位置 | 主体类型 → 客体类型 | 关系依据与判定 |
| --- | --- | --- | --- |
| `E:instance_of:759c3721` | P2/S2P29 | Sample → Material | 通过。原文称 `[BMIM][PF6]-modified LFP samples`，改性样品属于 LiFePO4 材料类。 |
| `E:authored_by:c9ce8fd1` | P2/`__metadata__` | Researcher → Paper | 通过。作者列表有 Amina Amarray。 |
| `E:reports_condition:ccd3fc4e` | P1/S1P13 | Paper → Condition | 通过。报告涂覆后的电极在 90 °C 下干燥。 |
| `E:reports_dataset:8d02f858` | P1/S1P34 | Paper → Dataset | 通过。Fig. 6 的图注报告碳包覆含量变化对应的测试数据。 |
| `E:authored_by:76d932c3` | P1/`__metadata__` | Researcher → Paper | 通过。作者列表有 Gongshin Qi。 |
| `E:has_metric:0f7fe627` | P2/S2P41 | Sample → Metric | 通过。`delivers` 将 LFP-30 绑定到约 160 mAh g−1 的放电容量，倍率为 0.1C。 |
| `E:instance_of:6b7c6ecc` | P2/S2P49 | Sample → Material | 未通过。`recently reported ionic-liquid-derived LiFePO4 cathodes` 泛指其他文献的阴极类别，主体没有独立样品身份。 |
| `E:authored_by:1217fa06` | P1/`__metadata__` | Researcher → Paper | 通过。作者列表有 Ayush Morchhale。 |
| `E:authored_by:ee3f69dc` | P2/`__metadata__` | Researcher → Paper | 通过。作者列表有 Jones Alami。 |
| `E:reports_dataset:4a9dc2cb` | P2/S2P22 | Paper → Dataset | 通过。Table 1 的表注报告三组 LFP 的结构和织构参数。 |
| `E:reports_condition:f1412040` | P2/S2P14 | Paper → Condition | 通过。`dried under vacuum` 明示真空干燥条件。 |
| `E:compares_with:f719ce75` | P2/S2P29 | Sample → Sample | 通过。段落分别报告 LFP-30 的 ID/IG 约 0.99、LFP-20 约 1.02，接着以 `compared with` 比较两者。证据跨相邻两句，边标为 `supported`。 |
| `E:uses:2967f80d` | P2/S2P13 | Paper → Method | 通过。`were employed to investigate` 明示研究采用了 TEM。 |
| `E:reports_condition:92fa0115` | P2/S2P15 | Paper → Condition | 通过。恒流测试采用 2.5–4.1 V 电压窗口。 |
| `E:instance_of:61167d9b` | P1/S1P5 | Sample → Material | 通过。`form the olivine-structured LFP` 指该煅烧过程得到的具体产物。 |
| `E:authored_by:6c5dae1c` | P2/`__metadata__` | Researcher → Paper | 通过。作者列表有 Mohamed Aqil。 |
| `E:instance_of:4faf14c6` | P1/S1P31 | Sample → Material | 通过。`LFP obtained at pH 7` 指明确制备条件下的 LFP 样品。 |
| `E:reports_condition:8ea4744d` | P1/S1P34 | Dataset → Condition | 通过。Fig. 6 图注明确写出电池以 C/3 循环。 |
| `E:reports_dataset:2feccfdb` | P1/S1P24 | Paper → Dataset | 通过。Fig. 2 是不同制备 pH 下的 SEM 图像。 |
| `E:instance_of:72c6db34` | P1/S1P39 | Sample → Material | 通过。`LFP-x samples` 指本文讨论的一组 LFP 样品，按代码前缀判定为 `supported`。 |

中间轮次的 `instance_of` 曾低于 80%。重跑前收紧样品类型规则，把背景中的通用涂层、材料及光谱物种归为材料，把表面工程策略归为方法，保留编号中以空格分隔的 pH 值。按边 ID 对比初版与最终图谱，退出的边都属于误判的 `instance_of` 或缺失 pH 编号的 `LFP-pH` 边。完整 pH 编号仍产生有出处的关系。

`compares_with` 额外核验了两组可触发旧规则的误判。充电容量与放电容量即使同为 mAh，也按不同测量端点处理。没有指标名的两个百分比也不再推出比较边。相同容量指标与有明确指标名的百分数对比仍能抽出，示例中 ID/IG 比较边仍存在。

示例的 6 条查询均有可重放的 `spec`、非空 `result` 和段落级 `evidence`。Q1 至 Q6 的引文数量依次为 26、30、3、35、15、5，共 114 条，全部通过段落区间回切。图谱自身的 733 条引文也全部通过回切。
