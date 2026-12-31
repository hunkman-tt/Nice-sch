# Phase 0 — Plan a transparent hierarchy for analog and mixed-signal ICs

**English** · [简体中文](whitebox-blueprint.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

A reviewer should be able to identify the blocks, interfaces, and direction of signal and energy flow in about 30 seconds. Let them open a block to inspect transistor details, measurements, risks, and missing evidence.

## 1. Select the level of detail

| View | When to use it | Show | Keep in the next level |
| --- | --- | --- | --- |
| V1 · System map | Architecture selection, progress reviews, changes to the block inventory | Physical responsibilities, interfaces, supply domains, approximate targets, signal and energy flow, per-block status | Transistor W/L, derivations, simulation logs |
| V2 · Block record | Detailed design, tuning, acceptance | Topology choice, internal blocks, devices and biases, measured results versus targets, PASS/WARN/GAP | Large waveform sets and intermediate drafts |
| V3 · Engineering evidence | Data checks, signoff, reproduction | Virtuoso OA views, netlists, per-device operating point (OP) and safe operating area (SOA), raw waveforms | Retrieve individual records on demand |

## 2. Phase A · Agree on the system plan

For a new system specification, present a compact V1 plan for review before transistor-level work.

### Four levels mapped to the intended OA hierarchy

1. **L0 system.** Show the functional domains, relative block positions, and primary paths for energy and signals in one overview.
2. **L1 subsystems.** List all physical and control functions. Examples include `V2I`, integrators, differentiators, `PWM`, gate drivers, power bridges, state machines, and `OVP/UVLO`.
3. **L2 analog and mixed-signal cores.** List bandgap references (`BGR`), `LDO` regulators, op amps, OTAs, comparators, level shifters, zero-crossing detectors (`ZCD`), ramp sources, and charge pumps as applicable. Identify shared cells and allocate preliminary budgets.
4. **L3 logic primitives.** Record one provisional palette row for reusable families such as `INV / BUF / NAND2 / NOR2 / AOI / OAI / SCH / SR / DFF / DLY`. Defer gate counts to logic design. Before implementing a controller, provide a truth table, timing waveforms, and a gate-level diagram.

### Block inventory

Use the future OA cell name as the identifier. Give each planned block a row.

| OA cell | Type | Function | Interface | Preliminary budget | Status |
| --- | --- | --- | --- | --- | --- |
| `<CELL_NAME>` | Analog core, functional block, control logic, or logic palette | One physical responsibility | Inputs → outputs | Power, speed or bandwidth, accuracy, swing or voltage rating | PASS / WARN / GAP / Planned |

Keep the plan and OA hierarchy synchronized. Each implemented row should identify an independently testable, replaceable cell. Preserve the planned boundaries in the drawing.

- For sizing, compensation, or operating-point changes inside a block, update its V2 record.
- For added or removed blocks, changed interfaces or budgets, or a different topology family, revise the V1 map and inventory first. Explain the change before editing the circuit.

## 3. Phase B · Review an individual block

Include four parts in each V2 record.

1. **Function and design rationale.** Explain the chosen topology, relevant alternatives, signal path, critical nodes, bottlenecks, and reused child cells.
2. **Internal implementation.** Relate each sub-block, key device, branch current, dimension, and operating-region assumption to the annotated schematic.
3. **Results against targets.** Include the process, temperature, voltage, load, stimulus, and simulation or measurement method for each value.
4. **Status.** Carry warnings and evidence gaps into the V1 overview.

| PASS | WARN | GAP |
| --- | --- | --- |
| All hard limits meet their specified margins. | Margins are narrow, a compromise remains, or local changes may disrupt cancellation elsewhere. | Coverage is missing, such as additional corners, low temperature, Monte Carlo, or post-layout simulation. |

## 4. Phase C · Interactive design views

Use HTML with inline SVG for design reviews when interaction helps. Keep body text and SVG `<text>` at least 12 px. After review, carry the agreed topology into Virtuoso with `sch_kit`.

### A. System overview

Group blocks by function and supply domain with dashed outlines. Route only the principal signal and energy arrows through open channels. Keep them clear of other boxes. Show labeled red, amber, and green status indicators. Selecting a block should reveal its purpose, interfaces, and targets, with a link to V2 for analog cores.

### B. Power-stage switching states

For switching converters, PMICs, harvesters, and multiphase circuits, keep a fixed symmetric topology across states. Highlight closed switches with their gate signals, dim open switches, and show transition pulses. Animate current arrows only along actual closed paths. Mark unconnected crossings with bridges. Include entry and exit triggers, synchronized waveform strips, and a matrix covering every switch in every state.

### C. Annotated transistor view

For amplifiers, comparators, references, regulators, and drivers, use supply rails above and below, facing `MY/R0` mirrors, local diode connections, symmetric differential pairs, a T junction into the tail source, and continuous orthogonal wires. Group functions left to right with dashed outlines. Put the signal-polarity sequence above and key dimensions and status below. For digital logic and state machines, show gates, truth tables, and timing.

### Five checks before delivery

- [ ] Verify device names, terminals, switch states, current directions, and values against a real netlist or document. Leave missing evidence explicit.
- [ ] Keep wires clear of bodies, labels, and unrelated boxes. Use bridges or clear offsets for unconnected crossings.
- [ ] Check light and dark themes. Use semantic colors or outlined labels on a light background.
- [ ] Briefly restate the blocks or operating states covered before drawing a complex system or power flow.
- [ ] Save presentation files in temporary or documentation directories. Keep existing circuit libraries unchanged unless the user authorizes changes.
