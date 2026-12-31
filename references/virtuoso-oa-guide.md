# Step 4 — Create and verify Virtuoso OA views

**English** · [简体中文](virtuoso-oa-guide.zh-CN.md) · [Skill guide](../SKILL.md) · [README](../README.md)

This guide covers schematic and symbol creation, readback, and validation. Test each IC617 or IC618 release and installed update in its own target environment.

## 1. Choose the workflow

| Mode | Requirements | Schematic | Symbol |
| --- | --- | --- | --- |
| A · Bridge | [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) installed and connected to the intended session | Add `cv.emit_skill()` to a `client.schematic.create` editor. | Add `drawing.emit_skill()` to a `client.symbol.create` editor. |
| B · Standalone SKILL | Access to the Virtuoso Command Interpreter Window (CIW) | Save `cv.emit_standalone_il(lib, cell, annotator=ann)` and load the file in the CIW. | Save `drawing.emit_standalone_il(lib)` and load the symbol script. |

## 2. Before writing

1. Back up the original schematic or symbol, for example as `schematic_bak_orig` or `symbol_bak_orig`, or use a fresh target cell or view. Use `create()` for new views or explicitly authorized replacement. Use `modify()` for incremental additions.
2. Close any writable editor for the target view first. Standalone scripts check for open views with `dbFindOpenCellViewByName`.
3. Leave unexpected modal dialogs, including licensing prompts, for the user to review. Avoid sending blind confirmation or cancellation events in a shared CIW.
4. On multi-user hosts, verify the actual Virtuoso process, session, and writable personal library. Keep other users’ sessions, technology libraries, and reference libraries untouched.

## 3. Mode A · Bridge API

The next two snippets share a Python session. Run them from `scripts/` after configuring the bridge. Replace `myScratchLib` with an existing test library and choose an unused cell. Both snippets write real views.

### Create the schematic and inspect diagnostics

The editor runs its checks on exit. If needed, add teaching notes with `sch.add(ann.emit_skill())` in the editor context. Inspect diagnostics and read back the positions and parameter evidence.

```python
from virtuoso_bridge import VirtuosoClient
from sch_kit.demo import build_demo
cv, cmp_sym = build_demo()

client = VirtuosoClient.from_env()

with client.schematic.create("myScratchLib", cv.cell_name) as sch:
    sch.add(cv.emit_skill(include_helpers=True))

report = client.schematic.check_and_save("myScratchLib", cv.cell_name)
assert report.ok and not report.warnings, [(d.severity, d.code, d.message) for d in report.diagnostics]

readback = client.schematic.read("myScratchLib", cv.cell_name, include_positions=True, include_param_evidence=True)
```

### Create the symbol and read back its semantics

```python
with client.symbol.create("myScratchLib", cmp_sym.cell) as sym:
    sym.add(cmp_sym.emit_skill())

# res = client.symbol.generate_from_schematic("myLib", "myBlock", sort_pins="geometric", overwrite=False)

ports = client.symbol.read_ports("myScratchLib", cmp_sym.cell)
```

Check these four groups in `ports`.

- Pin names use `pin/label` with `normalLabel`.
- `[@instanceName]` uses `instance/label` with `NLPLabel`.
- `[@partName]` uses `device/label` with `NLPLabel`.
- Require exactly one `selectionBoxes` entry. Check effective `pinOrder` and `portOrder`, then compare terminal names, directions, and bit widths against the schematic.

Use `schCheck(cv)` for the schematic. Validate the symbol with `schSymbolToPinList(lib cell view)`. Check the results of the symbol editor or the standalone symbol script and inspect the saved view.

## 4. Mode B · Standalone scripts

Run from `scripts/` in a fresh working copy. Choose a library or cell distinct from the Bridge example.

```python
from pathlib import Path
from sch_kit.demo import build_demo
cv, sym = build_demo()
Path("build_div.il").write_text(cv.emit_standalone_il("myScratchLib"), encoding="utf-8")
Path("build_div_sym.il").write_text(sym.emit_standalone_il("myScratchLib"), encoding="utf-8")
```

Copy both files to the CIW working directory. Run `load("./build_div.il")` followed by `load("./build_div_sym.il")`. Follow the [README](../README.md) for the complete smoke test and readback flow. Use a new cell for each test. A bridge `create` call does not inherit the standalone script’s backup checks.

## 5. Verify CDF behavior in the target PDK

The emitter uses the instance CDF. In the callback scope it sets `cdfgForm` to `nil`, invokes `formInitProc` with the CDF, applies parameter callbacks in order, and calls `doneProc` with the instance when present. Run callbacks only for trusted libraries. GUI-dependent editability, normalization, or callback changes to a requested value can stop strict verification. Inspect names, units, types, and ordering before retrying. Keep the checks enabled.

In Mode B the emitter checks the symbol before writing and verifies the actual master after callbacks. By default, after `schCheck` and before `dbSave` it checks scalar terminals touching explicitly named wire segments. Independently verify buses, instance arrays, unnamed wiring, chained aliases, and explicit `skill_override` code. The symbol script reads `schSymbolToPinList` after saving. Inspect any remaining view if that check fails.

See the [README](../README.md) for `smoke.il` and retry instructions. Record `getVersion(t)`, library, diagnostic output, readback differences, and screenshots in each environment. The test covers a divider and its matching symbol. Other templates, GUI callbacks, netlisting, and simulation require their own checks.

### Practical checks

1. **Inspect CDF first.** Determine whether `w` denotes total or per-finger width, and check fields such as `nf` versus `fingers`, `m` versus `simM`, and `fw` versus `Wfg`. Derive conversions from the actual PDK.
2. **Run required callbacks.** Direct property edits can leave area, perimeter, or parasitic values stale and affect simulation or LVS. The bridge’s parameter API may use a different callback environment. Reopen the view and verify effective values.
3. **Preserve native types.** Keep integer counts and Boolean `t/nil` values in their native SKILL representation. Incorrect strings can cause netlisting errors such as `CMI-2198`.
4. **Export a real image.** With the intended editor window bound to `win`, check the local signatures and use `schZoomFit(1.0 0.90)` and `hiExportImage(?fileName "out.png" ?window win ?width 1920 ?height 1100)`. Inspect the full-resolution result.

### References for checking the installed release

- In the local *Virtuoso Schematic Editor SKILL Functions Reference* 6.1, see pages 167, 171–172, and 178–180, or look up `schCreatePin`, `schCreateSymbolLabel`, and `schCreateWire` in `cdsFinder`. Compare the [symbol emitter](../scripts/sch_kit/symbols.py). It tries `device label` for the part name and falls back to `logical label` only if no object was created. Check the resulting properties.
- Cadence Community discussion 31459 covers instance CDF, `cdfgForm`, and form dependencies. Inspect the [callback and readback implementation](../scripts/sch_kit/builder.py).
- Cadence Community discussion 28124 covers terminal figures and coordinate transforms. Inspect the [pin query and transform code](../scripts/sch_kit/pins.py).
- Confirm the definitions for the installed update (ISR) with the local documentation and a CIW run.
