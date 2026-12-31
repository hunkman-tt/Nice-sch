# Step 2B — Graphical symbols and the sch_kit.symbols API

**English** · [简体中文](symbol-guide.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

Choose a shape that communicates the circuit’s function. The [symbol module](../scripts/sch_kit/symbols.py) generates vector geometry from Python and exposes the same pin locations to the parent `SchematicCanvas`.

## 1. Visual and electrical rules

### Geometry

- Logic symbols use triangles and inversion bubbles for buffers and inverters, a D outline for AND families, curved shields for OR families, and two small stages for AOI/OAI. Show a hysteresis loop for a Schmitt trigger, a clock triangle for a DFF, and a bubble for `QB` on an SR latch.
- Use a triangle with visible `+` and `-` markings for an amplifier, OTA, comparator, or differential stage.
- Draw a switch blade or an unframed bow-tie transmission gate. Mark active-low controls with bubbles.
- Show voltage steps or dashed domain separators on level shifters, waveforms for edges or delays, trapezoids for selectors, and appropriate source, clamp, or driver icons.
- Use `make_balanced_block` for large interfaces. Target `H/W <= 1.8` and keep below the 2.2 review limit. Optional emblems are `bridge`, `mux_cmp`, and `sar_dac`.

### Terminals and names

Place inputs left, outputs right, supplies above, and returns below. Align domains such as `VDDL/VDDH` with their corresponding returns such as `VSS/PGND`. Order side pins from static analog references through dynamic analog signals to digital signals. Use a 0.125 in grid, or a verified compatible 0.0625 in grid.

- Preserve existing interfaces. For new analog names, use uppercase and distinguish voltage biases (`VBN_*`, `VBP_*`) from branch currents (`IBN_*`, `IBP_*`). Include a known reference value where useful, for example `VREF_1P0`. Use `_P` and `_N` for differential endpoints. Identify power domains explicitly with names such as `AVDD`, `DVDD`, `PVDD`, `AVSS`, `DVSS`, or `PGND`.
- Prefer lowercase for new digital ports. Mark active-low signals with `_n` or `_b`, as in `rst_n` and `en_b`. Use `a2d_*` and `d2a_*` at mixed-signal boundaries.
- Avoid nets distinguished only by case and Spectre reserved constants such as `M_PI`, `M_E`, `M_LN2`, and `M_SQRT2`. Keep symbol text ASCII for the IC617 `stick` font.

### Native object semantics

| Object | What to verify |
| --- | --- |
| Pin name | `schCreateSymbolLabel` with the pin-name role, `pin/label` and `normalLabel` |
| Instance | `instance/label`, `NLPLabel` and `[@instanceName]` |
| Cell | `device/label`, `NLPLabel` and `[@partName]` |
| Selection box | Exactly one `instance/drawing` rectangle fitted to the symbol |
| Order | Write `cv~>portOrder` and check `schGetPinOrder(cv)`. Match names, directions, and widths against the schematic. Preserve simulator CDF settings and check `simInfo.termOrder` and the generated netlist independently. |

## 2. All 16 factories

Each factory returns a `SymbolDrawing` with `validate()`, `to_symbol_spec(lib)`, `emit_skill()`, and `emit_standalone_il(lib)`. The table shows selected arguments. Use keywords for optional parameters.

| Function and selected arguments | Shape and options |
| --- | --- |
| `make_inv_buf(cell, inverted=True, in_pin="A", out_pin="Y", vdd_pin="VDD", vss_pin="VSS", tag="")` | Triangle with optional output bubble |
| `make_and_nand(cell, in_pins=("A","B"), out_pin="Y", inverted=True)` | D-shaped gate with two to four inputs |
| `make_or_nor(cell, in_pins=("A","B"), out_pin="Y", inverted=True)` | Curved gate with two to four inputs |
| `make_aoi_oai(cell, variant="AOI21", in_pins=None, out_pin="Y")` | Two stages for AOI21, AOI22, AOI211, OAI21, OAI22, or OAI211 |
| `make_schmitt(cell, inverted=True, in_pin="A", out_pin="Y", tag="")` | Hysteresis loop and optional inversion |
| `make_dff(cell, d_pin="D", clk_pin="CK", q_pin="Q", qn_pin=None, rst_pin=None, set_pin=None)` | Clock edge marker, optional inverted Q and asynchronous set or reset |
| `make_sr_latch(cell, s_pin="S", r_pin="R", q_pin="Q", qb_pin="QB", note="R>S")` | SR latch with a bubble on QB |
| `make_triangle_amp(cell, inp="VINP", inn="VINN", out_pins=(("VOUT",0.0),), badge="AMP")` | Single or differential outputs. Use `top_pins` and `bot_pins` for bias and clock pins. |
| `make_switch_blade(cell, top_pin="A", bot_pin="B", ctrl_pin="CTRL", right_pin=None, badge="SW")` | Contacts, blade, and control linkage |
| `make_switch_tgate(cell, a_pin="A", b_pin="B", bubble_pins=("ENB",), badge="TG")` | Bow tie with optional control bubbles and configurable upper and lower terminals |
| `make_level_shifter(cell, in_pin="IN", out_pin="OUT", step_up=True, vdd_lo="VDDL", vdd_hi="VDDH", badge=None)` | Directional outline with a voltage step |
| `make_hv_level_shifter(cell, in_pin="IN", out_pin="OUT", clamp_pin=None, badge="HV_LS")` | High and low domains, dashed divider, arrow, configurable supplies |
| `make_waveform_icon(cell, mode="dly", in_pin="IN", out_pin="OUT", bias_pin=None, badge="DLY")` | `dly`, `rise`, `fall`, or `clk` |
| `make_selector_trapezoid(cell, in_pins=("A","B"), out_pin="Y", top_label="MAX", badge="SEL")` | Two to four inputs for MAX, MIN, MUX, or substrate selection |
| `make_analog_icon_block(cell, kind, left_pins, right_pins, badge="BLK")` | `ibias` current source, `vclamp` diode, `nonov` nonoverlap clocks, `driver` buffer, or `vx` threshold |
| `make_balanced_block(cell, left_pins, right_pins, top_pins=(), bot_pins=(), title=None, max_hw=1.8, emblem=None, left_y_override=None, right_y_override=None)` | Adjusts width for the target ratio and supports exact Y alignment |

## 3. Validate symbols and connect a parallel bus

Run from `scripts/` in a fresh working copy. The example validates a differential comparator, exports `COMP_MAIN_sym.il`, and registers two other symbols in an offline parent canvas. Matching Y offsets keep the four bus wires horizontal. Change `myLib` to the target test library before loading `load("./COMP_MAIN_sym.il")` in the CIW. Create both child views in that library before attempting to write the parent.

```python
from pathlib import Path
from sch_kit import (
    SchematicCanvas,
    make_triangle_amp,
    make_balanced_block,
    check_collisions_offline,
)

cmp_sym = make_triangle_amp(
    "COMP_MAIN",
    inp="VINP", inn="VINN",
    out_pins=(("VOP", 0.375), ("VON", -0.375)),
    top_pins=(("AVDD", "inputOutput", 1.25), ("clk", "input", 2.0)),
    bot_pins=(("AVSS", "inputOutput", 1.25), ("en", "input", 2.0)),
    badge="CMP",
)
assert cmp_sym.validate() == []

bus_ys = {"d0": 0.75, "d1": 0.25, "d2": -0.25, "d3": -0.75}
tx_sym = make_balanced_block("TX_BLK", [("clk", "input")], [(k, "output") for k in bus_ys],
                             [("DVDD", "inputOutput")], [("DVSS", "inputOutput")],
                             right_y_override=bus_ys, title="TX CORE")
rx_sym = make_balanced_block("RX_BLK", [(k, "input") for k in bus_ys], [("done", "output")],
                             [("DVDD", "inputOutput")], [("DVSS", "inputOutput")],
                             left_y_override=bus_ys, title="RX CORE")
assert tx_sym.validate() == [] and rx_sym.validate() == []

# with client.symbol.create("myLib", "COMP_MAIN") as sym:
#     sym.add(cmp_sym.emit_skill())

Path("COMP_MAIN_sym.il").write_text(cmp_sym.emit_standalone_il("myLib"), encoding="utf-8")

cv = SchematicCanvas("top_chip", pdk_preset="generic")
cv.register_symbol("TX_BLK", tx_sym.to_symbol_spec("myLib"))
cv.register_symbol("RX_BLK", rx_sym.to_symbol_spec("myLib"))
x_tx = cv.place_inst("TX_BLK", "X_TX", (0.0, 0.0))
x_rx = cv.place_inst("RX_BLK", "X_RX", (8.0, 0.0))
for sig in bus_ys:
    cv.connect(x_tx.pin_ref(sig), x_rx.pin_ref(sig), net=sig, label=sig)
assert check_collisions_offline(cv.to_snapshot()) == []
```

For Bridge mode, add `cmp_sym.emit_skill()` in a `client.symbol.create` context. See the [Virtuoso guide](virtuoso-oa-guide.md).

## 4. Read back and update dependents

Use `client.symbol.read_ports(lib, cell)` or evaluate `sch_kit.OA_READ_SYMBOL_PORTS_SKILL` and call its helper. Check every semantic object above, including exactly one `selectionBoxes` entry, and match the effective order to the interface.

After moving a leaf pin, update parent connections in dependency order from leaf through subsystem to top level. Repeat `schCheck` and `dbSave` on affected schematics and resolve stale `SCH-2162` diagnostics.
