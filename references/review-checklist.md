# Step 4 — Review schematics, symbols, and teaching notes

**English** · [简体中文](review-checklist.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

Review each new or redrawn device under test (DUT), testbench (TB), and symbol before delivery.

## 1. Schematic placement and wiring

- [ ] **Supply domains.** For one domain, prefer `VDD` at the top and `VSS` at the bottom. Give floating supplies and separate domains their own rails. Preserve distinct supplies, returns, and references.
- [ ] **Symmetry.** Check `R0/MY` differential pairs and `MY/R0` mirror pairs with the reference on the left and a continuous gate trunk. Align the two sides of an H bridge by voltage tier.
- [ ] **Continuity.** In analog and small blocks, draw continuous orthogonal wires within four pitches. Check at least 85% direct wiring or the stricter category limit, zero isolated signal MOS devices, and one label per bias trunk. For digital blocks above 30 gates, wire each row directly, use clear stubs for long inter-block signals, and keep internal rows at least 2.75 in apart. Align neighboring block pins in Y for straight parallel buses.
- [ ] **Junctions and clearance.** Use three-way T junctions. Require zero four-way junctions, ports on junctions, wire collisions, and wires through symbol bodies. Check `check_collisions_offline(snap) == []`. On a toggling DFF, start with a 0.4375 in Q stub and at least 0.875 in for the QN return offset.
- [ ] **Body and net names.** Verify each body, well, and substrate bias. Use `analogLib/gnd` for the TB ground reference. To preserve an internal name, pass both `net=X` and `label=X`. Attach a named `noConn` with a 0.375–0.4375 in lead.
- [ ] **PDK and CDF.** Query target symbols for actual coordinates. Run the required CDF callbacks and compare the effective values after reopening the view.

## 2. Symbol interfaces

- [ ] **Recognizable geometry.** Check distinct shapes for INV, BUF, AND, NAND, OR, NOR, AOI, OAI, Schmitt triggers, DFFs, and SR latches. Use signed triangles for amplifiers and comparators, blades or bow ties with active-low bubbles for switches, and recognizable icons for level shifters, delay elements, and selectors.
- [ ] **Proportions.** Put inputs on the left, outputs on the right, supplies above, and returns below. Group supply domains. Aim for `H/W <= 1.8` on large blocks, with 2.2 as the review ceiling. Keep pins on the 0.125 in symbol grid or a verified compatible 0.0625 in grid.
- [ ] **Pin names and groups.** Preserve existing interfaces. For new analog names use uppercase, `VBN_*` or `VBP_*` for voltages, `IBN_*` or `IBP_*` for currents, `_P` and `_N` for differential endpoints, and explicit supply domains. Prefer lowercase for new logic pins and `_n` or `_b` for active-low signals. Use `a2d_*` and `d2a_*` at boundaries. Avoid case-only differences and Spectre constants `M_PI`, `M_E`, `M_LN2`, and `M_SQRT2`. Order each side from static analog references through dynamic analog to digital signals.
- [ ] **Native objects.** Require `drawing.validate() == []`. Read back `pin/label normalLabel`, `instance/label NLPLabel` for `[@instanceName]`, `device/label NLPLabel` for `[@partName]`, and exactly one `instance/drawing` selection box. Match schematic terminals, then check CDF `simInfo.termOrder` independently. Propagate pin changes from leaves to parents in dependency order and resolve `SCH-2162`.

## 3. Optional teaching notes

- [ ] **Legibility.** Use ASCII for all `stick` text. Avoid overlines, typographic dashes, plus/minus signs, arrows, mathematical inequality symbols, and the micro sign. Size text for at least 5.5 px at the intended IC617 Zoom Fit. Recalculate for large sheets.
- [ ] **Clearance.** Put dashed frames inside the supply rails. Keep notes within their frames and clear of devices, wires, pins, and CDF parameters.

## 4. Report four independent results

- [ ] **A. Evidence.** Label figure-derived facts `observed / inferred / unresolved / added`. Preserve source backups such as `schematic_bak_orig` and `symbol_bak_orig` before redrawing.
- [ ] **B. Tools and connectivity.** Require `check_collisions_offline(snap) == []` and `evaluate_readability(snap).passed`. Verify schematic `schCheck = (0 0)` and `dbSave`, then check the symbol with `schSymbolToPinList`. Use `compare_oa_connectivity()` or the [JSON checker](../scripts/compare_connectivity.py) to resolve every unexplained readback difference after redrawing or packaging a hierarchy.
- [ ] **C. Visual inspection.** Review a real high-resolution export, such as 1920 × 1100. Trace the planned signal paths, symmetry, and critical loops. Check for hidden or overlapping text, crowded outlines, and labels on wires.
- [ ] **D. Performance.** Cite actual simulation conditions and results. Drawing quality and connectivity checks alone cannot establish electrical performance.
