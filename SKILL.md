---
name: nice-sch
description: >-
  Design and review analog and mixed-signal IC schematics and graphical symbols
  for Cadence Virtuoso. Use for circuit planning, recovery from paper figures
  or SPICE, redrawing, PDK pin and CDF mapping, routing checks, connectivity
  comparison, and SKILL export for CIW or virtuoso-bridge-lite. Supports requests
  in English and Chinese.
---

# Nice-sch for Cadence Virtuoso

**English** · [简体中文](SKILL.zh-CN.md) · [README](README.md)

Plan a circuit, recover a design from a source, generate schematics and symbols, or audit an existing cell. The [Python engine](scripts/sch_kit/__init__.py) and [JSON connectivity checker](scripts/compare_connectivity.py) use the standard library. Read only the guides relevant to the request.

## Choose a starting point

Run commands from `scripts/` under the skill folder. Quote paths with spaces. See the [README](README.md) for first use. For a symbol alone, start at 2B. For comparison or inspection, go to 3. Read 4 before writing to a library. If the target is unspecified, export scripts only.

Preserve the original connectivity, body ties, power domains, parameters, interface names, and hierarchy when redrawing. Existing views are protected by default. Avoid untrusted SKILL and `skill_override` inputs. Distinguish offline checks, CIW readback, visual review, and simulation.

### Phase 0 · Plan a new chip or subsystem

Use the [block planning guide](references/whitebox-blueprint.md) when the architecture is still open. Map the specification to four levels of the intended OpenAccess (OA) hierarchy, from L0 system, L1 functions and L2 analog cores to L3 primitives. Produce a block inventory. When useful, draw an interactive HTML/SVG diagram, power flow, or annotated device view. Resolve the interfaces before placing transistors.

### Step 1 · Recover circuit intent and find references

For specifications, figures, transistor netlists, and existing drawings, start with [inputs and structural recovery](references/input-and-structure.md). Record `electrical`, `evidence`, `structure`, and `presentation` decisions. Identify the layout constraints before assigning coordinates.

Search the index of 460 hand-drawn circuits by topic or structure. For the second command, place the source netlist in `scripts/dut.scs`.

```bash
python -m sch_kit.retriever "folded cascode common-mode feedback" -k 5
python -m sch_kit.retriever --spice "dut.scs" -k 5
```

### Step 2A · Build a schematic for the target PDK

- [Circuit families and teaching annotations](references/schematic-architecture.md)
- [Canvas methods, topology helpers, and PDK profiles](references/motif-and-pdk-api.md)
- [Layout patterns and the four-pitch rule](references/layout-patterns.md)

1. **Measure the symbols and inspect CDF first.** Query the target library with `OA_QUERY_SYMBOL_PINS_SKILL` or `OA_QUERY_LIBRARY_SYMBOLS_SKILL`. Convert with `symbol_spec_from_oa_query()`, save with `save_pdk_profile()`, and load with `SchematicCanvas(cell, pdk_preset="generic", pdk_profile="my_pdk.json")`. The only built-in preset is `generic`. Keep custom PDK data local.
2. **Draw connected devices.** For a single domain, put `VDD` above and `VSS` below. Keep distinct and floating rails separate. In analog and small blocks, use continuous orthogonal wires within four pitches. Label a shared bias trunk once. Prefer `R0/MY` for differential pairs and `MY/R0` for two-device mirrors with the reference on the left. Reflect power bridge legs about their voltage tiers.
3. **Add teaching notes when useful.** `TeachingAnnotator(sheet_w, sheet_h)` checks ASCII text and selects a nominal minimum height of 5.5 pixels to reduce text culling in IC617.

### Step 2B · Draw a functional symbol

Consult the [symbol guide](references/symbol-guide.md). Select from 16 vector templates in `sch_kit.symbols` according to function.

- **Logic and storage** — `make_inv_buf`, `make_and_nand`, `make_or_nor`, `make_aoi_oai`, `make_schmitt`, `make_dff`, `make_sr_latch`.
- **Amplifiers and comparators** — `make_triangle_amp` with explicit `+` and `-` inputs.
- **Switches** — `make_switch_blade` or the unframed `make_switch_tgate` with a low-active bubble.
- **Mixed-signal blocks** — `make_level_shifter`, `make_hv_level_shifter`, `make_waveform_icon`, `make_selector_trapezoid`, `make_analog_icon_block`.
- **Subsystems and large interfaces** — `make_balanced_block` targets `H/W <= 1.8`. Align adjacent buses with `left_y_override` and `right_y_override`.

Place inputs on the left, outputs on the right, supplies above and returns below. Use a 0.125 in terminal grid, ASCII text, native `normalLabel` and `NLPLabel` objects, and one selection box. Resolve every `drawing.validate()` finding before writing. Register `drawing.to_symbol_spec(lib)` in the parent canvas so wires land on the actual pins.

### Step 3 · Check geometry, readability, and connectivity

Use the [category thresholds and comparison guide](references/priors-and-lint.md). Run both offline checks before writing. Replace the example canvas and category with the design under review.

```python
from sch_kit import build_5t_ota_example, check_collisions_offline, evaluate_readability, thresholds_for_category, format_lint_report

cv = build_5t_ota_example()
snap = cv.to_snapshot()
hits = check_collisions_offline(snap)
if hits:
    raise ValueError(f"Offline wire collisions: {hits[:10]}")
rep = evaluate_readability(snap, thresholds_for_category("3_opamp_ota_amp"))
print(format_lint_report(rep))
if not rep.passed:
    raise ValueError(format_lint_report(rep))
```

For a redraw or hierarchy change, compare the source and target readbacks with `extract_connectivity_skill()` and `compare_oa_connectivity()`, or supply independent reference and actual manifests to the CLI.

```bash
python compare_connectivity.py expected.json actual.json --require-pin-nets --report diff.json
```

### Step 4 · Write and verify OA views

Follow the [README](README.md) to run `smoke.il` on a fresh test cell first. Record each CIW version, return values, and parameter differences separately. Consult the [Virtuoso guide](references/virtuoso-oa-guide.md) and [review checklist](references/review-checklist.md).

- **Mode A.** With `virtuoso-bridge-lite` configured, use the schematic and symbol clients’ `create` or `modify` methods and inspect their diagnostics.
- **Mode B.** Export with `cv.emit_standalone_il(lib, cell, annotator=ann)` or `drawing.emit_standalone_il(lib)`. Save the returned text to an `.il` file and call `load()` in the CIW.

Report four results independently. Mark anything that was not checked.

1. **Design evidence.** Record observed facts, inferences, engineering additions, and the source backup for a redraw.
2. **Tool checks and connectivity.** Require a clean schematic `schCheck` result `(0 0)` and successful `dbSave`. Verify `schSymbolToPinList`, read back `terms`, `labels`, `selectionBoxes` and `portOrder`, and resolve all unexplained connection and effective CDF differences.
3. **Readability.** Pass the offline checks and inspect an actual high-resolution export, for example 1920 × 1100. Check for missing text, overlap, obscured wires, and lines crossing symbol bodies.
4. **Electrical performance.** Report only measured simulation results. Connectivity and visual review cannot establish performance.

## Offline self-test

Run from `nice-sch/scripts/`.

```bash
python -B -S -m unittest discover -s sch_kit -t . -v
```
