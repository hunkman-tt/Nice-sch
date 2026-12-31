# Step 3 — Check readability and electrical connectivity

**English** · [简体中文](priors-and-lint.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

The [learned priors](../scripts/sch_kit/learned_priors.json) and [retrieval index](../scripts/sch_kit/corpus_index.json) describe 460 human-drawn circuits from the Analog Canvas Public Gallery. Run commands from `scripts/`.

## 1. Apply category-specific thresholds

Use the five-transistor OTA for a first run. For a real design, supply its canvas and category. Resolve every collision and failed readability check before writing.

```python
from sch_kit import (
    build_5t_ota_example,
    check_collisions_offline,
    evaluate_readability,
    thresholds_for_category,
    format_lint_report,
)

cv = build_5t_ota_example()
snap = cv.to_snapshot()
hits = check_collisions_offline(snap)
if hits:
    raise ValueError(f"Offline collisions: {hits[:10]}")

th = thresholds_for_category("3_opamp_ota_amp", strict=False)
rep = evaluate_readability(snap, th)
print(format_lint_report(rep))
if not rep.passed:
    raise ValueError(format_lint_report(rep))
```

`strict=False` allows long clock or enable connections and constrains the direct-wire minimum to 85–88%. With these data, the amplifier category uses 88% by default and 92% with `strict=True`. The table describes the sample distributions, not pass thresholds.

| Category key | Circuits | Median utilization | Direct wires, median (P10) | Median aspect ratio | Mirror usage | Isolated MOS |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `1_bgr_bias` | 67 | 37.3% | 100.0% (96.1%) | 1.57 | 90.5% | 0 |
| `2_cmfb_diff` | 34 | 38.5% | 100.0% (96.3%) | 1.25 | 100.0% | 0 |
| `3_opamp_ota_amp` | 106 | 37.3% | 100.0% (96.8%) | 1.52 | 97.1% | 0 |
| `4_comparator_latch` | 48 | 36.8% | 100.0% (95.3%) | 1.64 | 97.0% | 0 |
| `5_ldo_pwr_cp_sw` | 72 | 37.5% | 100.0% (96.9%) | 1.49 | 76.3% | 0 |
| `6_osc_vco_pll_clk` | 61 | 38.4% | 100.0% (100.0%) | 1.40 | 78.6% | 0 |
| `7_data_conv_filter` | 32 | 37.5% | 100.0% (100.0%) | 1.62 | 100.0% | 0 |
| `8_rf_lna_mixer` | 40 | 37.5% | 100.0% (100.0%) | 1.28 | 33.3% | 0 |

### Read an existing OA view without modifying it

Load the generated `query.il` in the CIW or evaluate the string `sch_kit.OA_EXTRACT_READABILITY_SKILL` through your bridge. Call `_schKitExtractReadability("lib" "cell" "schematic")` with actual names. Convert the decoded result with `normalize_oa_readability(raw, profile=specs)`. Pass the snapshot to `evaluate_readability()` to identify isolated MOS devices, four-way junctions, wires through bodies, and ports on junctions.

- `BULK_PIN_NAMES` handles substrate and well names such as `B / BULK / SUB / WELL / NW / DNW`. Check role mappings so a signal named `B` remains a signal.
- The extractor prefers non-label shapes on `device/drawing`. Without those shapes it falls back to the instance bounding box, which can include CDF text. Inspect apparent collisions in the actual drawing.
- An isolated MOS device with D and S on one net may count toward `decap_or_dummy_mos_count`. Verify that the short is intentional.

## 2. Compare circuits and parameters

### Option A · Compare two OA readbacks

Generate SKILL with `extract_connectivity_skill(lib, cell, view)` for each view, such as `schematic_bak_orig` and `schematic`. Execute each expression in the intended environment and assign the decoded results to `orig_snap` and `new_snap`. Adapt the required master prefixes to the circuit.

```python
from sch_kit import extract_connectivity_skill, compare_oa_connectivity

diffs = compare_oa_connectivity(
    orig_snap,
    new_snap,
    require_params_prefixes=("yourPdkLib/", "analogLib/vdc", "analogLib/idc"),
)
assert diffs == [], f"Connectivity/CDF mismatch: {diffs}"
```

The comparator accepts decoded SKILL association lists or Python dictionaries. It reports `INCOMPLETE` for empty snapshots, duplicate keys, or missing parameters on required masters. By default it requires parameter evidence for `analogLib/vdc`, `idc`, `vpulse`, and `ipulse`. Specifying `require_params_prefixes` replaces the list.

The comparison covers ports, the instance set, masters, every terminal net, `basic/noConn` partner nets, and all CDF values returned. Pass `cdf_keys={"yourPdkLib/nch":["w","l"]}` to `compare_oa_connectivity` to require fields even if both sides omit them. Other changed fields remain visible.

### Option B · Compare JSON manifests

Use the standalone [connectivity CLI](../scripts/compare_connectivity.py) with an independent design reference (`expected.json`) and a CAD readback (`actual.json`). The last command also requires a `rename.json` mapping from actual to expected net names. It must be one-to-one and cannot merge nets.

```bash
python compare_connectivity.py --help
python compare_connectivity.py expected.json actual.json --report diff.json
python compare_connectivity.py expected.json actual.json --net-map rename.json --report diff.json
```

- Exit `0` means PASS. Exit `1` means FAIL, with differences in `diff.json`. Exit `2` means ERROR, typically invalid input or a file problem.
- Check the exact instance set, master, `numInst`, every terminal mapping, reference-declared parameters, external ports, and any declared nets.
- A pass covers only the declared reference fields. Run `schCheck`, inspect the drawing, and simulate separately.

### Convert a CIW readback for the CLI

For this local example, put `nice_readback.json` and an independent `expected.json` in `scripts/`. The README keeps them in the demo output folder and uses paths relative to that folder. A legacy snapshot with directions alone lacks the required network and width information.

```python
from pathlib import Path
import json
from sch_kit import oa_to_manifest
raw = json.loads(Path("nice_readback.json").read_text(encoding="utf-8"))
Path("actual.json").write_text(json.dumps(oa_to_manifest(raw), indent=2), encoding="utf-8")
```

Run `python compare_connectivity.py expected.json actual.json --require-pin-nets --report diff.json`. Keep the reference independent of the readback.

## 3. Interpret corpus statistics

Across eight categories, the index covers 460 circuits and the priors summarize 2,791 occurrences of seven motifs. In index 2.1, the first component of the 13-dimensional vector sums six recognized device families. Priors 2.0 still count all parts in each source drawing. The index change did not retrain the priors. Similarity scores help find examples and cannot establish electrical equivalence.
