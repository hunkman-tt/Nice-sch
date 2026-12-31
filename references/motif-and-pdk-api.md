# Step 2A — SchematicCanvas, topology helpers, and custom PDKs

**English** · [简体中文](motif-and-pdk-api.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

The [schematic engine](../scripts/sch_kit/__init__.py) uses the Python standard library.

## 1. Sample the target library

From `scripts/`, run `python -m sch_kit.demo --lib myScratchLib --out "../sample"`. Copy `sample/` into the CIW working directory. Loading `query.il` defines read-only query functions. Substitute the actual library and cell names before running these calls.

```lisp
load("./sample/query.il")
_schKitWriteJson("pins.json" _schKitQueryLibraryPins("yourPdkLib" '("nch" "pch" "poly" "cap_demo")))
_schKitQueryCdf("yourPdkLib" "nch")
```

Copy `pins.json` from the CIW working directory to your local Python working directory. It contains an array of association lists. The CDF query lists the field name, type, editability expression, default value, and callback flag. Keep files containing process data local.

In the example below, the keys in `roles` are logical roles and the values are actual OA terminal names. The example assumes terminals `A` and `B` for the resistor. Adapt them to the measured symbol. For native `PLUS/MINUS` names, omit that mapping. First try placement with the library defaults.

```python
from dataclasses import replace
from sch_kit import load_pdk_profile, save_pdk_profile, SchematicCanvas
specs = load_pdk_profile("pins.json")
specs["nch"] = replace(specs["nch"], kind="nmos",
    roles={"G":"G", "D":"D", "S":"S"},
    cdf_map={"w":"wf","nf":"fingers"}, cdf_types={"fingers":"int"},
    cdf_order=("l","fingers","wf"), cdf_readonly=("area",))
specs["poly"] = replace(specs["poly"], kind="res", roles={"PLUS":"A","MINUS":"B"})
save_pdk_profile(specs, "my_pdk.json")
cv = SchematicCanvas("my_ota", pdk_preset="generic", pdk_profile="my_pdk.json")
cv.place_inst("nch", "M1", (0,0))
```

### Terminal and CDF mapping

- For each bridge result, call `sp = symbol_spec_from_oa_query(item)` and register it under `sp.cell`. Preserve case. The engine recognizes lowercase `g/d/s/b`, three-terminal MOS devices, and `1/2` passive terminals. Use `roles` for other names. Handle multiple access points, off-grid pins, and incompatible orientations explicitly.
- Explicit `cdf` pairs use actual names, native scalar values, and the given order. Ordinary parameters use `cdf_map` and `cdf_order`. Put derived fields in `cdf_readonly`. Determine total width versus finger width from the PDK. Verify callbacks that depend on the GUI or proprietary libraries in the target environment.
- Mirrored patterns expect a gate on the left and vertically aligned D/S in `R0`. Use automatic source ties only for new designs where this policy is appropriate. Preserve original body connections during a redraw. Use `place_inst` individually when necessary.
- With `place_miller_rc`, choose `r_master/c_master` and pass `r_cdf/c_cdf` for actual values. Omitting parameters leaves library defaults in place.
- Create a rail spanning the tap before calling `cv.body_tie("M1", rail_y=y, net="VSS")`. For a mapped auxiliary pin, `cv.iso_ties("R1", ties={"SUB":"VSS"})` connects a verified substrate role to a specified net. Confirm both before use. Never tie a signal terminal as a substrate.

### Scope and limits

- `generic` is the sole built-in preset and the default. A `pdk_profile` adds entries or overrides matching keys on this canvas only.
- Load either a single query or a batch JSON export. Prefer the `device/drawing` geometry for body bounds. Check inferred `kind` and role assignments against the actual PDK. Give masters with identical names distinct profile keys.
- For generic devices, use `cv.place_res("R1", (0,0), cdf={"r":"10k"})` or `cv.place_cap("C1", (1,0), cdf={"c":"1p"})`. For other libraries, specify `master` and the verified fields. Segmented resistor arguments `seg_w/seg_l/segs` correspond to logical keys `width/length/segments`. Map these in `cdf_map` or pass `cdf` directly. Vertical branches retain supplied values and otherwise use device defaults.
- `place_diff_pair(..., body_to_tail=False)` also disables the tail device’s automatic source tie unless `tail_body_to_source` overrides it. For the latch, use `place_cross_coupled_latch(..., body_to_source=False)`. Route independent substrates separately.
- Follow the [README](../README.md) to test a two-terminal resistor. Sample the library again when terminal direction, position, device type, or CDF changes.

## 2. Generic preset and orientations

Schematic connections use a 0.0625 in grid. The eight OA transforms are `R0/R90/R180/R270/MX/MY/MXR90/MYR90`.

`pdk_preset="generic"` provides `nmos4`, `pmos4`, `res`, `cap`, `ind`, `pnp`, `npn`, `vdc`, `idc`, `vpulse`, `ipulse`, `vsin`, `gnd`, `vdd`, and `basic/noConn`. Check `analogLib` geometry against the local installation with `_schKitQuerySymbolPins`.

## 3. Canvas methods

See [builder.py](../scripts/sch_kit/builder.py) for complete signatures.

| Action | Methods and behavior |
| --- | --- |
| Register symbols | `register_symbol(key, spec)` or `register_pdk_profile(profile)` for a path or mapping |
| Place an instance | `place_inst(symbol_key, name, xy, orient="R0", params=..., skill_override=...)` |
| Place common devices | `place_mos`, `place_res`, `place_cap`, `place_pnp`, `place_gnd` and explicit `iso_ties` |
| Ports and notes | `add_port(name, xy, direction, orient, lead_to=...)` and `add_note(text, xy)` |
| Point-to-point route | `connect(a, b, net=..., label=..., route="auto", via_x=..., via_y=...)` tries orthogonal L and Z routes around other device bodies. |
| Shared trunk | `connect_bus(pins, axis="horizontal", coord=..., net=..., label=...)` places one label on the trunk. |
| Supply rail | `rail(net, y, pins, overhang=0.375, port_side="left")` adds an end port away from the taps. |
| Diode connection | `local_closure(inst_name, "G", "D")` keeps the connection close to the reference device. |
| Body connection | `body_tie(inst_name, target="source")` or `body_tie(inst_name, rail_y=y, net=net)` |
| Remote connection | `distant_stub(pin_ref, net)` raises `ValueError` by default for another same-net stub within four pitches. |

Run `check_collisions_offline()` and `evaluate_readability()` on `to_snapshot()`. Use `emit_skill(include_helpers=True)` inside a bridge schematic editor. For standalone scripts, use `emit_standalone_il(lib, cell=None, view="schematic", annotator=None, check_and_save=True, backup_view=None)`, save the returned text to an `.il` file, and load it in the CIW. Keep checks enabled. **Setting `check_and_save=False` skips the check but still saves the view.**

## 4. Six reusable patterns and five examples

See [motifs.py](../scripts/sch_kit/motifs.py). Verify geometry and parameters as described above.

| Function | Arrangement |
| --- | --- |
| `place_diff_pair` | Left `R0`, right `MY`, outward gates, symmetric source bar, and a centered T junction into the tail. This pairing accounts for 60.8% of sampled pairs. |
| `place_current_mirror` | Facing `MY+R0` for two devices. Larger rows use an offset bias trunk and short taps below PMOS or above NMOS. |
| `place_vertical_branch` | Align series terminals at the same X coordinate and connect adjacent endpoints directly. Start near 1.5 H pitch and allow for actual bounds. |
| `place_cross_coupled_latch` | Inward `MY+R0` gates (88.4% of sampled pairs) with staggered orthogonal feedback. |
| `place_miller_rc` | Choose rotations from terminal positions and bridge two gain nodes with a horizontal series resistor and capacitor. |
| `place_divider_chain` | Stack resistors vertically and bring labeled taps out to the side. |

`build_5t_ota_example`, `build_two_stage_miller_example`, `build_folded_cascode_example`, `build_banba_bgr_core_example`, and `build_hyst_comparator_example` use `generic`. They illustrate topology and wiring with default MOS sizes and illustrative passive values. Supply the project’s models, bias conditions, and dimensions before simulation.
