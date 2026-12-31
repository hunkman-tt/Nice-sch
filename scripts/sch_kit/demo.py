"""Export a matched analogLib divider, symbol and read-only CIW utilities."""
import argparse
import json
from pathlib import Path

from .skill_io import name, balanced
from .pins import snap_grid, transform_offset, load_pdk_profile, GENERIC_ANALOGLIB_SYMBOLS, _assoc_to_dict

from . import (SchematicCanvas, make_balanced_block, check_collisions_offline,
               evaluate_readability, OA_QUERY_SYMBOL_PINS_SKILL, OA_QUERY_LIBRARY_SYMBOLS_SKILL,
               OA_READ_SYMBOL_PORTS_SKILL, OA_EXTRACT_READABILITY_SKILL, extract_connectivity_skill)


def build_demo(spec=None, params=None, cell="nice_divider"):
    """Adapt the divider to two-terminal resistors, preserving actual pin names."""
    spec = spec or GENERIC_ANALOGLIB_SYMBOLS["res"]
    if spec.kind != "res" or len(set(map(tuple, spec.pins.values()))) != 2:
        raise ValueError("Use a two-terminal resistor with kind=res for this smoke test")
    if params is None:
        if (spec.lib, spec.cell) != ("analogLib", "res"):
            raise ValueError("Specify the real resistor parameters with --res-cdf")
        params = {"r": "10k"}
    if not isinstance(params, dict) or not params:
        raise ValueError("Expected a non-empty parameter object")
    cv = SchematicCanvas(cell, pdk_preset="generic", pdk_profile={"demo_res":spec})
    for orient in ("R0", "R180", "R90", "R270"):
        px, py = transform_offset(*spec.pins[spec.pin_name("PLUS")], orient)
        nx, ny = transform_offset(*spec.pins[spec.pin_name("MINUS")], orient)
        if px == nx and py > ny:
            break
    else:
        raise ValueError("The two resistor pins must lie on the same axis")
    span = py - ny
    y = max(.3125, snap_grid(span / 2))
    for i, oy in enumerate((y-ny, -y-py), 1):
        cv.place_res(f"R{i}", (-px, oy), master="demo_res", orient=orient, cdf=params)
    a, b = cv.instances.values()
    cv.connect(a.pin_ref("MINUS"), b.pin_ref("PLUS"), net="VOUT")
    cv.add_port("VOUT", (max(1, span + y),0), "output", "MY", lead_to=(0,0))
    cv.rail("VDD", y + span + .375, [a.pin_ref("PLUS")])
    cv.rail("VSS", -y - span - .375, [b.pin_ref("MINUS")])
    sym = make_balanced_block(cv.cell_name, [], [("VOUT","output")],
                              [("VDD","inputOutput")], [("VSS","inputOutput")], title="VDD / 2")
    snap = cv.to_snapshot()
    problems = check_collisions_offline(snap) + sym.validate()
    if problems or not evaluate_readability(snap).passed or sym.pin_dirs != {p.name:p.direction for p in cv.ports.values()}:
        raise ValueError(f"Divider preflight failed: {problems}, {evaluate_readability(snap).findings}")
    return cv, sym


def expected_divider(spec=None, params=None):
    """Independent design intent. Never derive the expected nets from actual wiring."""
    spec = spec or GENERIC_ANALOGLIB_SYMBOLS["res"]
    plus_pin, minus_pin = spec.pin_name("PLUS"), spec.pin_name("MINUS")
    return {
        "instances": [
            {"name": name, "lib": spec.lib, "cell": spec.cell, "view": "symbol",
             "numInst": 1, "params": params or {"r": "10k"}, "terms": {plus_pin: plus, minus_pin: minus}}
            for name, plus, minus in (("R1", "VDD", "VOUT"), ("R2", "VOUT", "VSS"))
        ],
        "pins": {net: {"direction": "output" if net == "VOUT" else "inputOutput",
                       "numBits": 1, "net": net} for net in ("VDD", "VOUT", "VSS")},
    }


def _smoke(lib, cell, files, expected):
    """Single CIW load in a fresh scratch cell. Fail before either write on conflicts."""
    lib, cell = name(lib), name(cell)
    intro = f"""
printf("Nice-sch smoke test: %s\\n" getVersion(t))
unless(ddGetObj({lib}) error("Create the scratch library first"))
when(ddGetObj({lib} {cell}) || isFile("nice_readback.json")
  error("Use a new scratch cell and a clean CIW working directory"))
"""
    net_checks = []
    for dev in expected["instances"]:
        for pin, net in dev["terms"].items():
            net_checks.append(f'_schKitCheckNet(cv {name(dev["name"])} list({name(pin)}) {name(net)})')
    verify = f"""
let((cv info terms labels boxes term)
  cv = dbOpenCellViewByType({lib} {cell} "schematic" nil "r")
  unless(cv error("Cannot reopen divider schematic"))
  unwindProtect(
    progn(
      {" ".join(net_checks)}
      info = _schKitReadSymbolPorts({lib} {cell})
      terms = cadr(assoc("terms" info))
      labels = cadr(assoc("labels" info))
      boxes = cadr(assoc("selectionBoxes" info))
      unless(length(terms) == 3 && length(cv~>terminals) == 3 && length(boxes) == 1
        error("Unexpected terminal or selection box count"))
      foreach(tm cv~>terminals
        term = assoc(tm~>name terms)
        unless(term && cadr(term) == tm~>direction && caddr(term) == tm~>numBits
          error("Symbol and schematic disagree on %s" tm~>name))
        unless(exists(lbl labels car(lbl) == tm~>name && cadr(lbl) == "normalLabel" &&
                      caddr(lbl) == "pin" && cadddr(lbl) == "label")
          error("Missing normalLabel for %s" tm~>name)))
      foreach(row list(list("[@instanceName]" "instance") list("[@partName]" "device"))
        unless(exists(lbl labels car(lbl) == car(row) && cadr(lbl) == "NLPLabel" &&
                      caddr(lbl) == cadr(row) && cadddr(lbl) == "label")
          error("Missing NLPLabel %s" car(row)))))
    dbClose(cv)))
printf("Nice-sch OA smoke PASS. Compare nice_readback.json with expected.json for CDF values.\\n")
"""
    return "\n".join([intro, files["divider.il"], files["divider_sym.il"],
                      files["readback.il"].removeprefix(OA_QUERY_SYMBOL_PINS_SKILL), verify])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lib", required=True, help="Existing writable scratch library")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--cell", default="nice_divider")
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--res-master", help="Resistor key in the PDK profile")
    parser.add_argument("--res-cdf", type=Path, help="JSON object of actual CDF fields in callback order")
    args = parser.parse_args()
    if bool(args.profile) != bool(args.res_master):
        parser.error("Supply --profile and --res-master together")
    spec = load_pdk_profile(args.profile)[args.res_master] if args.profile else None
    params = json.loads(args.res_cdf.read_text(encoding="utf-8-sig"), object_pairs_hook=_assoc_to_dict) if args.res_cdf else None
    if args.res_cdf and (not isinstance(params, dict) or not params):
        parser.error("--res-cdf requires a non-empty JSON object")
    cv, sym = build_demo(spec, params, args.cell)
    expected = expected_divider(spec, params)
    body = extract_connectivity_skill(args.lib, cv.cell_name, "schematic")
    helpers = "\n".join((OA_QUERY_SYMBOL_PINS_SKILL, OA_QUERY_LIBRARY_SYMBOLS_SKILL,
                        OA_READ_SYMBOL_PORTS_SKILL, OA_EXTRACT_READABILITY_SKILL))
    files = {"expected.json": json.dumps(expected, indent=2) + "\n",
             "query.il":helpers, "divider.il":cv.emit_standalone_il(args.lib),
             "divider_sym.il":sym.emit_standalone_il(args.lib),
             "readback.il":helpers + '\n_schKitWriteJson("nice_readback.json" ' + body + ')\n'}
    files["smoke.il"] = _smoke(args.lib, args.cell, files, expected)
    for filename, source in files.items():
        if filename.endswith(".il") and not balanced(source):
            raise ValueError(f"Malformed SKILL source in {filename}")
    args.out.mkdir(parents=True, exist_ok=True)
    for filename in files:
        if (args.out/filename).exists():
            parser.error("Choose a fresh output directory")
    for filename, content in files.items():
        with (args.out/filename).open("x", encoding="utf-8", newline="\n") as output:
            output.write(content)
    print("Offline PASS. In CIW, load smoke.il once in a fresh scratch library.")


if __name__ == "__main__":
    main()
