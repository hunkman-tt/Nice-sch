# Step 2A — Plan six circuit families and add teaching notes

**English** · [简体中文](schematic-architecture.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

A reader should be able to identify the main path within about ten seconds. Decide on the structure early enough that placement and wiring reinforce it.

## 1. Plan before generating coordinates

1. **Choose a circuit family.** Select A through F below according to the structure that the reader needs to follow.
2. **Set rail polarity.** In a single domain, use one upper `VDD` and one lower `VSS` rail. Place parallel branches side by side. Keep floating supplies, isolated interfaces, and separate domains on their actual nets.
3. **Allocate channels.** Divide the left-to-right signal path into two to five numbered vertical regions. Reserve 1.5–2.5 in between them for forward arrows and connections. Show a feedback annotation above the upper rail in its own dashed channel.
4. **Align pins and orientations.** Use `MY` on the left reference and `R0` on the right copy for a facing mirror or diode clamp pair. Connect the gates horizontally. Use `R0` left and `MY` right for an input pair. Align H-bridge legs by voltage, highest above intermediate rails and `VSS` below, with left `R0` and right `MY`. For hierarchy, move the child in Y or use `make_balanced_block(..., left_y_override=..., right_y_override=...)` to obtain straight parallel bit lines.
5. **Estimate sheet size.** When adding notes, pass the total width and height to `TeachingAnnotator`. Its ASCII and nominal pixel-height checks help keep labels visible on IC617.

## 2. Placement by circuit family

| Family | Initial arrangement | Checks and annotations |
| --- | --- | --- |
| A · Analog cores, BGRs, OTAs, comparators, current sensors, oscillators | Startup and bias mirrors → input or core → load and compensation → output buffer | Use mirrored input pairs and facing two-device mirrors. Align parallel branches in a single band. Record currents, ratios, overdrive, and offset budget below. |
| B · Resistor ladders and binary switch trees | A continuous vertical serpentine ladder on the left, paired 2:1 switches in mirrored columns by bit on the right | Share vertical `S/SB` control trunks. Show a central `VSS` substrate connection where specified. Check that every series element connects. |
| C · Power bridges and cascaded drivers | Label driver scaling from left to right, for example `1x->4x->16x`. Face the two bridge legs across the external inductor. | Align voltage tiers. Include a switch-state truth table and isolation-well or guard-ring notes below. |
| D · Bit-sliced paths, NCOs, adders, shifters, counters | Decode and control on the left. Put `b0` at the bottom and `bN` at the top, 4.25–4.50 in between rows. | Run each bit pipeline horizontally and step the carry upward. Label each bit on the left. |
| E · Irregular logic and FSMs, about 30 to 1,500+ gates | Use four or five vertical groups of three to five rows. Wire each row directly. Label long cross-block links. Consider a declarative gate representation above 100 gates. | Connect the outer rows to the nearest rails. Use 0.25 in supply stubs on inner rows and at least 2.75 in row spacing. Add row IDs such as `(1A)` through `(5D)`, mark latches and flip-flops, and reserve a 2 × 2 guide below. |
| F · Hierarchical controllers and chip top levels | Use three or four regions with ports grouped by function at the left and right. | Register each child `SymbolSpec` first. Match corresponding Y coordinates and 0.375–0.50 in pitch for parallel buses. Use an upper feedback channel and a dashed callout on the right for off-chip passives. |

## 3. Use the four annotation layers

Run from `scripts/`. This example checks a generic comparator and demonstrates the annotation API on a large illustrative sheet. Replace the frame coordinates and captions with those of the actual design before loading the result. For custom devices, build the circuit with `SchematicCanvas("my_new_block", pdk_profile="my_pdk.json")`.

```python
from sch_kit import (
    SchematicCanvas,
    TeachingAnnotator,
    check_collisions_offline,
    evaluate_readability,
    format_lint_report,
    thresholds_for_category,
)

from sch_kit import build_hyst_comparator_example
cv = build_hyst_comparator_example("my_new_block")
snap = cv.to_snapshot()

hits = check_collisions_offline(snap)
rep = evaluate_readability(snap, thresholds_for_category("4_comparator_latch", strict=False))
assert not hits, f"Offline wire collisions: {hits[:10]}"
assert rep.passed, format_lint_report(rep)

ann = TeachingAnnotator(sheet_w=120.0, sheet_h=70.0)
ann.title(-2.0, 22.0, "CHIP | my_new_block - Purpose & Key Spec", "Flow: [1] Bias -> [2] Core -> [3] Out")
ann.box(2.0, -10.0, 38.0, 16.0, "[1] Bias & Startup")
ann.flow_arrow(38.5, 41.5, 17.5)
ann.box(42.0, -10.0, 88.0, 16.0, "[2] Core Stage")
ann.feedback_arrow([(82.0, 18.5), (82.0, 19.8), (18.0, 19.8), (18.0, 18.5)], label="Feedback Loop")
ann.sub_banner(3.0, 13.5, "(1A) Mirror MY(ref) <-> R0(copy)")
ann.guide_grid_2x2(
    -2.0, -13.0, 90.0, -35.0,
    [
        ("GUIDE 1: TRUTH / BIAS TABLE", ["..."]),
        ("GUIDE 2: SIGNAL FLOW STORY",  ["..."]),
        ("GUIDE 3: ASCII TIMING WAVE",  ["CLK: ___/---\\___"]),
        ("GUIDE 4: DESIGN WHY & RISKS", ["..."]),
    ],
)

# with client.schematic.create("myLib", "my_new_block") as ed:
#     ed.add(cv.emit_skill(include_helpers=True))
#     ed.add(ann.emit_skill())

il_code = cv.emit_standalone_il("myLib", "my_new_block", annotator=ann)
```

The example returns standalone SKILL in `il_code`. For a configured bridge, add `cv.emit_skill(include_helpers=True)` followed by `ann.emit_skill()` inside the schematic editor context.

### Display layers

Verify the layer and purpose mappings in the target `display.drf`.

- `text/drawing1` carries dashed group outlines and upper feedback arrows. Keep outlines strictly inside the supply rails.
- `annotate/drawing4` carries titles, group names, forward arrows, and row identifiers.
- `text/drawing` carries notes, truth tables, equations, and ASCII waveforms.

## 4. Check the actual rendering on IC617 and IC618

1. **Zoom Fit.** At 1920 × 1100 with a 0.90 margin, the nominal usable area is 1728 × 990 pixels. Estimate `px_per_in = min(1728 / sheet_w, 990 / sheet_h)`. IC617 may hide `stick` text when `h * px_per_in < 5.0`. Use `min_legible_height(sheet_w, sheet_h, min_px=5.5)` or `TeachingAnnotator`. Target at least 5.5 px for body text and row labels and 6.0 px for titles. Allow about `0.94 * h` per character. Recalculate internal net-label heights for sheets at least 35 in high.
2. **ASCII.** `TeachingAnnotator(strict_ascii=True)` rejects characters that can disappear in `stick` text. Use `-`, `_`, `+/-`, `->`, `<=`, and `u` for dashes, overbars, plus/minus, arrows, inequalities, and micro units.
3. **Rail endpoints.** Stop the right end at the outermost connected pin or the port. A dangling rail segment can cause a floating-wire warning.
4. **Named nets.** Pass both `net="X"` and `label="X"` for a named direct connection. Avoid dangling label stubs. For a named `basic/noConn` connection, use a labeled 0.375–0.4375 in lead.
5. **Toggle DFF.** For `QN -> D` feedback, start with a Q lead offset of 0.4375–0.50 in and put the vertical return at least 0.875 in away, typically up to 1.125 in. Check for accidental endpoint contact.
6. **SKILL identifiers.** `t` represents true. Use `tm` or `trm` as the iterator in a terminal loop.
7. **Final review.** Inspect a high-resolution image from the actual view even after clean offline checks and `schCheck`. Verify that all text is visible and clears frames and wires.
