# Step 2A — Placement, wiring, and readability

**English** · [简体中文](layout-patterns.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

The Analog Canvas Public Gallery sample covers 460 hand-drawn, netlistable analog and mixed-signal circuits in eight families. Analysis of geometry and SPICE connectivity identified 2,791 instances of seven motifs. See [learned priors](../scripts/sch_kit/learned_priors.json) and the [circuit index](../scripts/sch_kit/corpus_index.json).

## 1. What makes a schematic easy to trace?

| Metric | Corpus evidence | Placement decision |
| --- | --- | --- |
| Signal pins joined by continuous wires, excluding body ties | Median 100.0%, P10 96.6% | Wire nearby devices directly. A label at every pin hides the topology. |
| MOS devices without a direct path to another device or port | Zero across the sample | Place functional groups before wiring. |
| Use of `MY` among the 276 circuits with MOS devices | 85.1% overall, 97–100% for amplifier, CMFB, comparator, and converter families | Mirror differential pairs, facing mirrors, and regenerative pairs where the symbol permits. |
| Area utilization | Median 37.5%, IQR 36.6–40.0% | Bring related blocks together. |
| Aspect ratio (long side / short side) | Median 1.50, P90 2.36 | Aim for 3.5 or lower and apply any stricter category limit. Consider hierarchy around 25–30 devices if it helps. Obtain authorization before changing existing hierarchy. |
| Nearest device centers | Median 1.00 pitch, or 1.5 H | Align series stacks and space parallel branches about 1.5–2.0 H apart. |
| Routes and labels per part | Medians 2.46 routes and 1.09 labels | Share a continuous bias trunk and label it once. |

### Motif statistics

Offsets are medians in normalized height units followed by the stored Virtuoso spacing recommendations in inches. Orientation pairs are listed left to right.

| Motif | Samples | Δx (H → in) | Δy (H → in) | Alignment | Mirroring | Common arrangement |
| --- | ---: | --- | --- | --- | --- | --- |
| `diff_pair` | 263 | 3.00 → 2.250 | 0 | Horizontal 88.2% | 76.4% | `R0+MY` 60.8%, gates outward |
| `current_mirror` | 843 | 3.00 → 2.250 | 0 | Horizontal 95.6% | 68.0% | `MY+R0` 53.0%, `R0+R0` 31.0% for rows |
| `cross_coupled_pair` | 43 | 2.50 → 1.875 | 0 | Horizontal 100.0% | 93.0% | `MY+R0` 88.4%, gates facing inward |
| `cascode_stack` | 697 | 0.50 → 0.375 | 1.50 → 1.125 | Coaxial 47.8% | — | Vertical pitch of 1.5 H |
| `cmos_inverter` | 72 | 0 | 2.00 → 1.500 | Coaxial 73.6% | Same orientation 91.6% | `R0+R0` 58.3%, `MY+MY` 33.3% |
| `bjt_pair` | 174 | 2.50 → 1.875 | 0 | Horizontal 78.2% | 61.5% | `MY+R0` and `R0+R0` each 38.5% |
| `res_divider` | 699 | 1.25 → 1.000 | 1.50 → 1.125 | — | — | Vertical series chain with lateral taps |

## 2. Normalize spacing across libraries

`H` is the effective drawing height of a four-terminal MOS device. The corpus uses a pitch `P = 1.5 H` and a conversion height of 0.75 in. The generic MOS source-to-drain span is 0.375 in. The canvas uses a separate routing parameter `pitch`, default 1.50 in. Tune it to the measured symbol bounds and label clearance. The following ranges are starting points.

| Relationship | Relative spacing | Example in inches | Guideline |
| --- | --- | --- | --- |
| Series devices sharing an S–D node | 1.5 H | ΔY 1.00–1.25 | Align the conduction pins at one X coordinate. |
| Adjacent branches in a row | 1.5–2.0 H | ΔX 1.50–2.00 | Reserve space for CDF text. |
| Differential pair centers | 2.0–3.0 H | ΔX 2.00–2.50 | Use `R0` left and `MY` right. Leave room for a centered tail junction. |
| Successive gain stages | 2.5–3.5 H | ΔX 2.50–3.50 | Keep related stages adjacent. |
| Rail to nearest device terminal | 0.75–1.0 H | ΔY 0.625–0.875 | Extend 0.375–0.50 in past the outer branches. Place one port per rail. |
| Feedback or compensation return | 0.75–1.0 H | 0.625–1.00 outside | Keep a dedicated channel close to the outermost device. |

## 3. Route continuous wires

### Four-pitch rule

- Draw continuous orthogonal wires for Manhattan distances up to four routing pitches, within a functional block, and between neighboring stages.
- Use paired, identically labeled stubs only when a long direct route would span more than four pitches of empty space or repeatedly cross unrelated blocks. The canvas checks the distance between same-net stubs. Review local continuity visually as well.
- Connect gates sharing `VB1` or `VBIAS_P` along one horizontal trunk with short T taps and one label.
- For one input feeding several pins on the same side within three pitches, use one port and short branches.

### Six wiring patterns

| Pattern | Typical use | Geometry |
| --- | --- | --- |
| Direct | Series S–D, port leads, adjacent stages | Minimize bends. Match differential input lead lengths. |
| T junction | Common tail | Use a symmetric bar with one centered vertical drop. |
| Trunk and taps | Supply rails and common bias | Span the row, with short perpendicular branches at clear junctions. |
| Local closure | Diode-connected reference transistor | Use a tight U from gate to drain beside the device. |
| Separate return | Miller RC, startup, hysteresis | Reserve a path above, below, or between stages away from the forward path. |
| Body tie | Four-terminal MOS device | Preserve the intended potential. Connect locally to the source or rail when specified. Route a separately biased body explicitly. |

### Review criteria

Use three-way junctions for connections and uninterrupted crossings for independent nets. Move formal ports off junctions onto short leads (`VISUAL_PORT_ON_JUNCTION`). Eliminate collinear overlap between different nets, wires through bodies, and text over wires or other text. Check the actual domain of every rail before connecting supplies or returns.

## 4. Place common circuit families

1. **Bandgap references and bias (`1_bgr_bias`).** Put the reference core on the left, with the mirror above, amplifier in the center, and `R_PTAT`, `Q1(1x)`, and `Q2(Nx)` aligned below. Put wide-swing cascodes or bias replicas in the middle. Place startup on the right and route its injection return below the ground rail.
2. **Amplifiers, OTAs, and CMFB (`2_cmfb_diff`, `3_opamp_ota_amp`).** For a two-stage Miller amplifier, progress from a left bias branch to a mirrored input pair and active load, a horizontal `Rz + Cc` bridge, then a coaxial common-source output stage and load. For a folded cascode, keep the input pair together on one side. Place the two four-device stacks side by side so the input pair does not split them.
3. **Comparators and regenerative latches (`4_comparator_latch`).** Put the inputs on the left, regenerative pair in the center, and buffer on the right. Offset reciprocal routes by one grid unit. In double-tail designs, wire each stage continuously and use clear paired labels where needed between stages.
4. **LDOs, power devices, pumps, and switches (`5_ldo_pwr_cp_sw`).** Arrange the error input pair, gain and horizontal compensation, `M_PASS` below the top rail, and a vertical `Rf1-Rf2` chain next to `VOUT`. For pumps and H bridges, put high-side switches above low-side switches and span the relevant midpoints with the flying capacitor.
5. **Oscillators, clocks, and delay chains (`6_osc_vco_pll_clk`).** Place bias mirrors on the left and evenly spaced repeated stacks to the right. Span the row with top and bottom bias trunks. Route ring or timeout feedback below the array to the first stage.
