# Step 1 — Recover circuit intent and hierarchy

**English** · [简体中文](input-and-structure.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

Turn a paper figure, IP specification, flat netlist, or existing CAD view into a traceable circuit description and a placement plan. Then use `sch_kit` to build the native schematic.

## 1. Identify the input and the task

Distinguish reconstruction, structural redrawing, new design, and technology migration. They can be combined when requested. State where one ends and the next begins.

### Paper figure

- Examine the drawing, caption, and surrounding text. Record a page, figure, and region for each device and critical connection.
- Mark each observation `observed`, `inferred`, or `unresolved`. Check the source and caption first. Group any remaining topology questions for the user and continue work on unambiguous sections.
- Keep a faithful reconstruction separate from engineering additions such as bias, startup, body ties, or protection. List each addition and its purpose. Record target PDK masters, pin maps, and parameters separately. Recheck dimensions and performance in the target process.
- Verify the source against the `electrical` record first. Then compare that record with the CAD readback. A comparison built entirely from a mistaken transcription can still pass.

### IP specification

Tabulate the process, supply domains, input and output ranges, loads, bandwidth, accuracy, noise, power, interfaces, and priorities. Use first-order estimates to resolve the dominant tradeoffs and select an architecture. Establish explicit connections and starting values before drawing. Distinguish a candidate, an initial size, and a verified operating range.

### Flat netlist, extracted connectivity, or existing CAD view

Trust terminal connections and database readback. For SPICE or Spectre, take the terminal order from the actual `subckt` or PDK declaration. Merging parallel devices, swapping drain and source, deleting parasitics, or joining identically named supplies across levels changes the electrical design.

### Published circuit with new requirements

List the mechanisms to retain, permissible changes, process mapping, and rationale. Track the reconstructed source and the new design as separate versions.

## 2. Record circuit intent

Use stable identifiers from recognition through placement, drawing, and verification. Short notes are enough for small circuits.

| Record | Required information | How to revise it |
| --- | --- | --- |
| `electrical` | Instance identity, actual master or unbound type, parameters, every terminal-to-net assignment, external ports, domains, bit order | This is the wiring reference. Version and explain any electrical change. |
| `evidence` | Source locations, `observed/inferred/unresolved/added`, doubts and reasons for additions | Refine inferences while preserving original observations. |
| `structure` | Owning block, local motifs marked `confirmed/candidate/unknown`, inter-block relationships, critical paths and loops | Keep interpretation separate from wiring. Fitting a template must preserve connectivity. |
| `presentation` | Main path, adjacency, alignment, mirroring, routing channels, label strategy, and visual checks | Iterate while retaining a trace to each electrical identity. |

### Plan placement before assigning coordinates

- **Local groups.** Identify which instances must remain adjacent in a differential pair, mirror, cross-coupled pair, or divider.
- **Relative positions.** Specify rows, columns, orientations such as `R0/MY`, and local symmetry axes.
- **Connections.** Identify relationships to show with continuous wires and any long inter-block signals that need matching labels. Locate both endpoints.
- **Reading order.** Choose a primary path or loop to trace in the exported image.

## 3. Recover structure from individual devices

1. **Build a device–net bipartite graph.** Preserve instance IDs and terminal names. Ignore arbitrary net names and netlist order as functional clues. Identify supplies, returns, substrate, wells, and references. Separate `AGND`, `DGND`, `AVDD`, and `DVDD` unless the source explicitly connects them. Preserve body wiring independently of source connections.
2. **Trace from ports and supply branches.** Examine DC conduction separately from gate control. Then trace small-signal gain, sampling and feedback, followed by clock phases, reset, precharge, and state. Record references to high-fanout nets before expanding them.
3. **Classify by connectivity.** A differential pair needs two inputs, paired controlled branches, and a shared tail. Rule out parallel switches and reset devices. A mirror needs like devices, a common gate and source reference, and a traceable reference branch or diode connection. A shared gate alone may be a bias bus. Trace conduction paths and biases for cascodes and folded branches. Look for gain nodes, reciprocal control, and complementary pull-up and pull-down networks when identifying compensation, latches, and digital switches.
4. **Record confidence and ownership.** Mark each motif `confirmed`, `candidate`, or `unknown`. Keep unfamiliar devices in an `unknown` block if needed. Assign each physical instance exactly one `owner_core`. Reference other functions without duplicating or discarding devices.

## 4. Resolve layout conflicts

Relax lower priorities first. Use this order from highest to lowest.

1. Preserve devices, actual terminals, nets, parameters, domains, and bit order.
2. Respect the requested drawing task, existing hierarchy, stable interfaces, and change scope.
3. Make local groups, primary paths, and feedback loops easy to follow. Remove ambiguous crossings and text.
4. Apply placement patterns only to structures present in this circuit.
5. Refine compactness, spacing, and overall alignment.

Use three-way T junctions for intentional connections. Split four-way junctions. At an unconnected crossing, run both paths straight through without endpoints, pins, or branches at the intersection. Verify distinct nets after saving. In `schCreateWire`, `"route"` can orthogonalize a path. Use `"draw"` for intentional local diagonals and check the saved geometry.

## 5. Decide when to create a child cell and symbol

Introduce hierarchy when repeated DAC switches, identical drivers, or a large digital block obscure the top-level array, stage sequence, or functional relationships. Device count alone is a poor criterion. Preserve a flat OA hierarchy when the user asks only for a redraw.

Share a master only after comparing role-based connections, supply domains, and all parameters. Keep a flat reference. Read back the parent, children, and symbols. Expand paths in their own instance scopes so `S0/DB` and `S1/DB` stay distinct. Compare leaf instances, masters, parameters, terminals, external ports, and effective `portOrder`. Resolve every difference.
