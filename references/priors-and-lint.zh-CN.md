# Step 3：460 套分类门禁、离线碰线与连接等价核对

[English](priors-and-lint.md) · **简体中文** · [技能入口](../SKILL.zh-CN.md) · [README](../README.zh-CN.md)

数据源：[统计先验](../scripts/sch_kit/learned_priors.json)与[检索索引](../scripts/sch_kit/corpus_index.json)（基于 460 套 Analog Canvas 公开人工电路训练得到）。

---

## 一、八大家族 OA 可读性分类门禁

```python
from sch_kit import (
    build_5t_ota_example,
    check_collisions_offline,
    evaluate_readability,
    thresholds_for_category,
    format_lint_report,
)

cv = build_5t_ota_example()  # 实际任务改用待检查的画布和类别
snap = cv.to_snapshot()
# 1. 离线碰线/引脚短路预检（必须为 []）
hits = check_collisions_offline(snap)
if hits:
    raise ValueError(f"Offline collisions: {hits[:10]}")

# 2. 分类可读性硬门禁
# strict=False（默认工程档：85-88% 连续导线 floor，允许跨级全局 CLK/EN）
# strict=True （严格教科书档，使用训练后限幅阈值，当前连续率为 92%，默认分类档为 88%）
th = thresholds_for_category("3_opamp_ota_amp", strict=False)
rep = evaluate_readability(snap, th)
print(format_lint_report(rep))
if not rep.passed:
    raise ValueError(format_lint_report(rep))
```

| 类别键名 | 样本数 | 利用率中位 | 连续导线中位 (P10) | 长宽比中位 | 镜像率 | 孤岛 MOS |
| --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `1_bgr_bias` | 67 | 37.3% | 100.0% (96.1%) | 1.57 | 90.5% | 0 |
| `2_cmfb_diff` | 34 | 38.5% | 100.0% (96.3%) | 1.25 | 100.0% | 0 |
| `3_opamp_ota_amp` | 106 | 37.3% | 100.0% (96.8%) | 1.52 | 97.1% | 0 |
| `4_comparator_latch` | 48 | 36.8% | 100.0% (95.3%) | 1.64 | 97.0% | 0 |
| `5_ldo_pwr_cp_sw` | 72 | 37.5% | 100.0% (96.9%) | 1.49 | 76.3% | 0 |
| `6_osc_vco_pll_clk` | 61 | 38.4% | 100.0% (100.0%) | 1.40 | 78.6% | 0 |
| `7_data_conv_filter` | 32 | 37.5% | 100.0% (100.0%) | 1.62 | 100.0% | 0 |
| `8_rf_lna_mixer` | 40 | 37.5% | 100.0% (100.0%) | 1.28 | 33.3% | 0 |

### 实库 OA 原理图只读可读性体检
对已有 Virtuoso OA 单元做只读体检时，在 CIW 加载示例导出的 `query.il`，或经 Bridge 执行 `sch_kit.OA_EXTRACT_READABILITY_SKILL` 并运行 `_schKitExtractReadability("lib" "cell" "schematic")`，用 `normalize_oa_readability(raw, profile=specs)` 将 OA 数组转为快照，再交给 `evaluate_readability()` 即可检出孤岛 MOS、4 向十字、穿体线与端口压接点。
- `BULK_PIN_NAMES` 自动豁免 `B / BULK / SUB / WELL / NW / DNW` 等衬底短标引脚，不拉低真实信号连续导线率；
- `OA_EXTRACT_READABILITY_SKILL` 优先提取 `device/drawing` 的非文字图形边界，缺失时会退回实例边界框，可能包含 CDF 文字，请目视复核；
- `D=S` 同网短接的独立 MOSCAP 去耦管/Dummy 管自动计入 `decap_or_dummy_mos_count`（需另查是否有意短接）。

---

## 二、两种连接与参数一致性核对工具（重绘 / 复原必跑）

### 方式 1：`sch_kit.compare_oa_connectivity()`（直接对接 Virtuoso OA 读回）
适用于重绘已有电路（对比 `schematic_bak_orig` 与新 `schematic`）：
```python
from sch_kit import extract_connectivity_skill, compare_oa_connectivity

# 分别对源视图与目标视图执行 extract_connectivity_skill(lib, cell, view) 获取读回快照
diffs = compare_oa_connectivity(
    orig_snap,
    new_snap,
    require_params_prefixes=("yourPdkLib/", "analogLib/vdc", "analogLib/idc"),
)
assert diffs == [], f"Connectivity/CDF mismatch: {diffs}"
```
特点：
- 同时接受 Bridge 解码的 SKILL 关联列表或 Python 字典。空快照、重复键或指定前缀下的器件缺少参数会报 `INCOMPLETE`。默认仅检查 `analogLib` 中的 `vdc/idc/vpulse/ipulse` 是否缺参。传入 `require_params_prefixes` 会替换默认清单，请列全需要检查的库或器件前缀。
- 自动校验端口、实例集、master、全部端子网名、`basic/noConn` 搭档网络及全部读回的 CDF 参数（调用方传 `cdf_keys` 不会静默忽略其他发生变化的 CDF 参数）。

### 方式 2：[`scripts/compare_connectivity.py`](../scripts/compare_connectivity.py)（独立标准库 CLI，适用 JSON 基准比对）
适用于论文/设计清单 JSON（`expected.json`）与 CAD 读回 JSON（`actual.json`）的严格核对：
```bash
python compare_connectivity.py --help
python compare_connectivity.py expected.json actual.json --report diff.json
python compare_connectivity.py expected.json actual.json --net-map rename.json --report diff.json
```
- 退出码：`0` = PASS，`1` = FAIL（查看 `diff.json`），`2` = ERROR（格式或文件错误）；
- 核对实例精确集合、master、实例数量（`numInst`）、全部端子映射、基准声明参数、外部端口及可选网络声明；`--net-map` 为严格一对一且不会合并网络的 actual → expected 网名映射；
- **口径提醒**：PASS 仅覆盖基准实际声明的端口与参数字段，**不能**替代 `schCheck`、视觉核查或电路性能仿真。

### 从 CIW 读回到 CLI

以下示例将 `nice_readback.json` 与独立的 `expected.json` 放在 `scripts/` 下。README 的示例则使用输出目录内的文件。最后一个带 `--net-map` 的命令需另备 `rename.json`。

```python
from pathlib import Path
import json
from sch_kit import oa_to_manifest
raw = json.loads(Path("nice_readback.json").read_text(encoding="utf-8"))
Path("actual.json").write_text(json.dumps(oa_to_manifest(raw), indent=2), encoding="utf-8")
```

基准须来自独立设计清单或原视图，用 `python compare_connectivity.py expected.json actual.json --require-pin-nets --report diff.json`。仅有方向的旧版快照不够转换。在 Python 的 `compare_oa_connectivity` 中用 `cdf_keys={"yourPdkLib/nch":["w","l"]}` 为每个 master 指定必读字段。两侧都缺也将报错。

语料共 460 条、8 类、7 类母题合计 2791 次。索引 2.1 的 13 维向量首项统一为六种可识别器件之和，统计先验 2.0 的总器件数仍使用原图全体器件。未重新训练。检索仅做相似性参考，不能证明电气等价。
