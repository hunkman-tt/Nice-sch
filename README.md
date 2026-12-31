# Nice-sch

**English** · [简体中文](README.zh-CN.md)

**Generate editable analog and mixed-signal schematics and symbols for Cadence Virtuoso.** Use the Python library directly, or install Nice-sch as an AI skill to work from a circuit description, a netlist, a paper figure, or an existing design.

`1.1.1+public` · Python 3.10+ · Standard library only for offline use · Built-in `generic` preset · Custom PDK profiles

[Quick start](#quick-start) · [Install as an AI skill](#install-as-an-ai-skill) · [Build a five-transistor OTA](#build-a-five-transistor-ota) · [Verify in Virtuoso](#verify-in-virtuoso) · [Use a custom PDK](#use-a-custom-pdk)

## What you can do

| Task | How Nice-sch helps |
| --- | --- |
| Start from a specification, figure, or SPICE netlist | Ask your AI assistant to identify blocks, ports, and power domains, and flag uncertain connections. Search **460 indexed circuits** with English or Chinese keywords or a netlist. |
| Draw a transistor-level schematic | Combine differential pairs, current mirrors, vertical stacks, cross-coupled latches, Miller RC networks, and resistor dividers. Start from **five complete examples**. |
| Create a matching symbol | Choose from **16 template families** including amplifiers, logic gates, flip-flops, and level shifters. Check pins, labels, and selection boxes. |
| Review a redraw | Detect wires crossing device bodies, isolated MOSFETs, and four-way crossings offline. After writing the design, compare instances, ports, nets, and parameters against an independent reference. |
| Work with Virtuoso | Export SKILL (`.il`) scripts for the Command Interpreter Window (CIW) or write through a bridge. Keep pin geometry, terminal directions, and Component Description Format (CDF) mappings in a local JSON profile. |

## Quick start

Generate a voltage divider and its matching symbol with **Python 3.10 or later**. You can run this example offline without installing any Python packages, an AI assistant, or Virtuoso.

```text
VDD ── R1 (10 kΩ) ── VOUT ── R2 (10 kΩ) ── VSS
```

**1. Open the project folder.** Extract the ZIP or clone the repository. Open a terminal in the folder containing `SKILL.md`, `scripts/`, and `references/`. Choose the commands for your system. Keep `myScratchLib` for an offline trial. If you plan to load the scripts in Virtuoso, substitute the name of an existing writable test library before running the command.

**Windows PowerShell**

```powershell
Set-Location -LiteralPath ".\scripts"
python -B -m sch_kit.demo --lib myScratchLib --out "../demo-out"
```

**Linux / macOS**

```bash
cd scripts
python3 -B -m sch_kit.demo --lib myScratchLib --out "../demo-out"
```

**2. Check the output.** Once you see `Offline PASS`, open `demo-out/` next to `scripts/`. This step creates local files only. The scripts contain the library name you supplied.

| File | What to do with it |
| --- | --- |
| `smoke.il` | Load this one script for your first Virtuoso run. It creates both views, reads them back, and checks connections and ports. |
| `divider.il`, `divider_sym.il`, `readback.il` | For step-by-step debugging, load these three files in order. Skip `smoke.il` if you choose this route. |
| `expected.json` | Keep this independent reference for the two resistor values, their terminal connections, and the three ports. |
| `query.il` | Load these read-only functions to inspect pins and CDF parameters in your target library. |

**3. Find similar circuits and run the tests.** Run all remaining terminal commands from `scripts/`. You can leave `PYTHONPATH` unset. If you used `python3` above, continue using `python3` wherever you see `python` below.

```bash
python -B -m sch_kit.retriever "folded cascode common-mode feedback" -k 3
python -B -S -m unittest discover -s sch_kit -t .
```

The first command lists three matches and their circuit statistics. The second should print `Ran 56 tests` and `OK` for this release.

To search by netlist, put `dut.sp` in the current directory and run `python -B -m sch_kit.retriever --spice "dut.sp" -k 3`. The index contains titles, structural fingerprints, and statistics. The original drawings and device models are not included.

## Install as an AI skill

Skip this section if you only need Python. Choose one directory below and copy the entire folder containing `SKILL.md` into it. Name the copied folder `nice-sch`. Project paths are relative to the project root. The `~` symbol stands for your home directory.

| Assistant and official guide | This project only | All your projects |
| --- | --- | --- |
| [Codex](https://learn.chatgpt.com/docs/build-skills) | `.agents/skills/` | `~/.agents/skills/` |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/` | `~/.gemini/config/skills/` |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/` | `~/.claude/skills/` |
| [Cursor](https://cursor.com/docs/context/skills) | `.cursor/skills/` | `~/.cursor/skills/` |

For a project installation in Codex, check that `.agents/skills/nice-sch/SKILL.md` exists with `scripts/` and `references/` alongside it. Open the project, start a new session, and try one of these prompts.

**Generate a schematic**

> Use nice-sch with the generic preset to draw a two-stage op amp with Miller compensation. Label the differential pair, current mirror, and compensation network. Check for collisions and readability issues. Export the schematic and matching symbol as .il files and report the results. Leave the Virtuoso library unchanged.

**Generate several symbols**

> Use nice-sch to create symbols for a four-input NAND gate, a D flip-flop with reset, and a comparator with a bias pin. List each port and its direction first. Run validate() on each symbol and export only those that pass.

**Recover a circuit from a paper**

> Use nice-sch to inspect the attached circuit figure. List the devices, nets, body connections, and power domains. Flag any crossings where the connection is unclear and wait for my confirmation before drawing the schematic.

<details>
<summary>More prompts for redrawing and planning a design</summary>

**Redraw an existing schematic**

> Use nice-sch to reorganize an existing bandgap reference. Read back the ports, instances, body connections, and CDF parameters first. Preserve the original view and write only to a new test cell. Compare the readback against the original and explain each difference.

**Plan a design with several blocks**

> Use nice-sch to break the system specification into blocks at levels L0 through L3. List the interfaces and power connections. Show me a block diagram and the open questions before moving on to transistor-level schematics.

</details>

## Build a five-transistor OTA

This example combines a differential pair, a current mirror, and a tail current source into an operational transconductance amplifier (OTA). It adds a `VBIAS` pin to the triangular symbol and checks that the schematic and symbol agree on **all six port names and directions** before export.

Save the following code as `try_ota.py` in `scripts/` and run `python -B try_ota.py` from that directory.

```python
from pathlib import Path
import sch_kit as sch

cv = sch.build_5t_ota_example("ota5_demo")
sym = sch.make_triangle_amp(
    cv.cell_name,
    badge="OTA",
    bot_pins=[("VSS", "inputOutput", 1.0), ("VBIAS", "input", 2.0)],
)

snapshot = cv.to_snapshot()
issues = sch.check_collisions_offline(snapshot) + sym.validate()
report = sch.evaluate_readability(snapshot)
if issues or not report.passed:
    raise ValueError(issues, report.findings)
if sym.pin_dirs != {p.name: p.direction for p in cv.ports.values()}:
    raise ValueError("Schematic and symbol ports differ")

out = Path("../demo-out-ota")
out.mkdir()  # Use a fresh directory to preserve earlier results.
for filename, drawing in [("ota.il", cv), ("ota_sym.il", sym)]:
    script = drawing.emit_standalone_il("myScratchLib")
    (out / filename).write_text(script, encoding="utf-8", newline="\n")
print(f"OK: {len(cv.instances)} MOS, {len(sym.pin_dirs)} ports")
```

You should see `OK: 5 MOS, 6 ports` and find `ota.il` and `ota_sym.il` in `demo-out-ota/`. This example uses the library’s default device sizes to illustrate topology and wiring. Set the models, dimensions, bias conditions, and load for your design before simulation.

See [motifs.py](scripts/sch_kit/motifs.py) for a two-stage Miller-compensated op amp, a folded-cascode OTA, a bandgap reference core, and a comparator with hysteresis.

## Verify in Virtuoso

| Workflow | What you need | How to run it |
| --- | --- | --- |
| **Mode B · Standalone SKILL** | The Virtuoso CIW and a writable test library | Follow the steps below to load `smoke.il` from the quick start. |
| **Mode A · Bridge** | Install [virtuoso-bridge-lite](https://github.com/Arcadia-1/virtuoso-bridge-lite) separately and confirm that it connects to your own session. | Follow the Python examples in the [Virtuoso guide](references/virtuoso-oa-guide.md) to create and read back the views. |

### Load the divider

1. Check that the scripts target your writable test library and that it has no cell named `nice_divider`. Use a writable CIW working directory that does not already contain `nice_readback.json`.
2. Copy the entire `demo-out/` folder into the CIW working directory. Run this line in the CIW.

```lisp
load("./demo-out/smoke.il")
```

3. When you see `Nice-sch OA smoke PASS`, open the `schematic` and `symbol` views of `nice_divider`. Check that `VOUT` connects to the midpoint of the two resistors and that both views have `VDD`, `VSS`, and `VOUT` ports.
4. Copy `nice_readback.json` from the **CIW working directory** to your local `demo-out/` folder. Keep the original `expected.json`. From your local `scripts/` directory, run the following commands to compare device parameters and connectivity.

```bash
python -B -c "import json, pathlib, sch_kit; d = pathlib.Path('../demo-out'); raw = json.loads((d/'nice_readback.json').read_bytes()); (d/'actual.json').write_text(json.dumps(sch_kit.oa_to_manifest(raw), indent=2), encoding='utf-8')"
python -B compare_connectivity.py "../demo-out/expected.json" "../demo-out/actual.json" --require-pin-nets --report "../demo-out/diff.json"
```

Open `diff.json` to review the result. `PASS` (exit code 0) means that the connections and parameters declared in the reference match. For `FAIL` (1), inspect `differences`. For `ERROR` (2), check the input files and their format. See the [connectivity comparison guide](references/priors-and-lint.md) for details.

> **Check the target before writing.** The demo creates real cell views. A failed run can leave partial results. To retry, choose new values for `--cell` and `--out` and use a clean CIW working directory. Verify IC617, IC618, and each target PDK in their respective environments. Offline tests do not establish live compatibility or circuit performance.

## Use a custom PDK

The public package includes one preset, `generic`, for `analogLib` and `basic`. A local process design kit (PDK) profile can override those defaults. To replace `analogLib/res` in the divider with a two-terminal resistor, follow these steps.

1. Use the [pin and CDF mapping guide](references/motif-and-pdk-api.md) to load `query.il`, inspect the actual pins, coordinates, and writable parameters, and save your profile as `my_pdk.json`.
2. For this example, use the profile key `poly` and set `kind="res"`. If the terminals are `A` and `B`, confirm their polarity before mapping them as `{"PLUS":"A","MINUS":"B"}`. The divider requires two terminals on the same horizontal or vertical axis. A three-terminal device needs a separate substrate connection.
3. Put the verified CDF fields in callback order in `res-cdf.json`. For example, use `{"resistance":"10k"}` if the writable field is named `resistance`. Place both files in a `pdk-local/` folder alongside the project root. Adjust the library name and paths as needed.

```bash
python -B -m sch_kit.demo --lib myScratchLib --cell nice_pdk_check --profile "../../pdk-local/my_pdk.json" --res-master poly --res-cdf "../../pdk-local/res-cdf.json" --out "../demo-out-pdk"
```

Repeat the [divider verification](#load-the-divider) with `nice_pdk_check` as the cell and `demo-out-pdk` as the output directory. Use the new `expected.json`. Keep local profiles, netlists, exported scripts, and readback files in a controlled environment and out of public repositories.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `No module named sch_kit` | Switch to the `scripts/` directory containing `sch_kit/__init__.py`. To import from elsewhere, add the full path to `scripts/` to `PYTHONPATH`. |
| `Choose a fresh output directory` | Output files already exist. Try `--out "../demo-out-02"` and update the paths in later steps. |
| `Create the scratch library first` | Create a personal test library in Virtuoso or regenerate the scripts using an existing library name. |
| Your assistant cannot find the skill | Check for duplicate folder nesting. Verify that `nice-sch/SKILL.md` exists, then open a new session in the project where you installed the skill. |

## Further reading

The skill and all nine guides are available in English and Simplified Chinese. Use the language links at the top of any page.

[Skill entry point](SKILL.md) · [Block planning](references/whitebox-blueprint.md) · [Circuit recovery](references/input-and-structure.md) · [Schematic workflow](references/schematic-architecture.md) · [Layout patterns](references/layout-patterns.md) · [Symbol templates](references/symbol-guide.md)
