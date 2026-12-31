"""OA Symbol Pin Geometry, Orientation Transforms, and Multi-PDK Registry.

Built-in preset:
  - `GENERIC_ANALOGLIB_SYMBOLS` : Standard Cadence `analogLib` / `basic` primitives

Any other PDK or custom subcircuit can be onboarded in
one read-only Virtuoso CIW query using `OA_QUERY_SYMBOL_PINS_SKILL` or
`OA_QUERY_LIBRARY_SYMBOLS_SKILL`, converted via `symbol_spec_from_oa_query()`, and saved/loaded
with `save_pdk_profile()` / `load_pdk_profile()`.

Cadence OA orientation convention (confirmed against IC617 `dbCreateInst` / `dbTransformPoint`):
  - `R0`    : ( x,  y)
  - `R90`   : (-y,  x)
  - `R180`  : (-x, -y)
  - `R270`  : ( y, -x)
  - `MX`    : ( x, -y)   (mirror across X axis)
  - `MY`    : (-x,  y)   (mirror across Y axis — horizontal left/right flip!)
  - `MXR90` : ( y,  x)   (MX then R90 -> (y, x))
  - `MYR90` : (-y, -x)   (MY then R90 -> (-y, -x))
"""
from __future__ import annotations

import json
import math
from .skill_io import name as oa_name, OA_WRITE_JSON_SKILL
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

Point = Tuple[float, float]
BBox = Tuple[float, float, float, float]  # (x0, y0, x1, y1)

VALID_ORIENTS = ("R0", "R90", "R180", "R270", "MX", "MY", "MXR90", "MYR90")

# Standard Cadence schematic grid step (inches)
SCH_GRID = 0.0625


def snap_grid(val: float, grid: float = SCH_GRID) -> float:
    """Snap a coordinate to the Virtuoso 0.0625-inch schematic grid."""
    return round(round(val / grid) * grid, 6)


def snap_pt(pt: Point, grid: float = SCH_GRID) -> Point:
    return (snap_grid(pt[0], grid), snap_grid(pt[1], grid))


def transform_offset(dx: float, dy: float, orient: str) -> Point:
    """Apply Cadence OA orientation transform to a local pin offset `(dx, dy)`."""
    if orient == "R0":
        return (dx, dy)
    if orient == "R90":
        return (-dy, dx)
    if orient == "R180":
        return (-dx, -dy)
    if orient == "R270":
        return (dy, -dx)
    if orient == "MX":
        return (dx, -dy)
    if orient == "MY":
        return (-dx, dy)
    if orient == "MXR90":
        return (dy, dx)
    if orient == "MYR90":
        return (-dy, -dx)
    raise ValueError(f"Unsupported OA orientation: {orient!r} (valid: {VALID_ORIENTS})")


def transform_point(origin: Point, local_offset: Point, orient: str = "R0") -> Point:
    tx, ty = transform_offset(local_offset[0], local_offset[1], orient)
    return (round(origin[0] + tx, 6), round(origin[1] + ty, 6))


def transform_bbox(origin: Point, local_bbox: BBox, orient: str = "R0") -> BBox:
    x0, y0, x1, y1 = local_bbox
    corners = [
        transform_point(origin, (x0, y0), orient),
        transform_point(origin, (x1, y0), orient),
        transform_point(origin, (x1, y1), orient),
        transform_point(origin, (x0, y1), orient),
    ]
    xs = [c[0] for c in corners]
    ys = [c[1] for c in corners]
    return (min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class SymbolSpec:
    """Pin offsets, departure vectors, and body bounding box in `R0` local coordinates."""

    lib: str
    cell: str
    kind: str  # "nmos" | "pmos" | "res" | "cap" | "pnp" | "npn" | "gnd" | "vdd" | "subckt"
    pins: Dict[str, Point]
    # Nominal outward pin departure direction in R0 (unit cardinal vector)
    departures: Dict[str, Point] = field(default_factory=dict)
    # Interior symbol body bbox in R0 (used by router & wire-through-symbol lint)
    body_bbox: BBox = (-0.0625, -0.1875, 0.3125, 0.1875)

    # Explicit role -> original OA name. Preserve case, pin labels and CDF types.
    roles: Dict[str, str] = field(default_factory=dict)
    directions: Dict[str, str] = field(default_factory=dict)
    cdf_map: Dict[str, str] = field(default_factory=dict)
    cdf_order: Tuple[str, ...] = ()
    cdf_readonly: Tuple[str, ...] = ()
    cdf_types: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        oa_name(self.lib)
        oa_name(self.cell)
        if not self.pins or len(self.body_bbox) != 4 or not all(map(math.isfinite, self.body_bbox)):
            raise ValueError(f"Invalid symbol geometry for {self.cell}")
        if any(self.body_bbox[i] > self.body_bbox[i+2] for i in (0, 1)):
            raise ValueError(f"Reversed symbol bbox for {self.cell}")
        for pin, point in self.pins.items():
            oa_name(pin)
            if len(point) != 2 or not all(map(math.isfinite, point)):
                raise ValueError(f"Invalid pin {self.cell}.{pin}")
        if any(raw not in self.pins for raw in self.roles.values()):
            raise ValueError(f"Unknown OA pin in roles for {self.cell}")
        if len(set(self.roles.values())) != len(self.roles):
            raise ValueError(f"Ambiguous pin role assignment for {self.cell}")
        if set(self.directions) - set(self.pins):
            raise ValueError(f"Directions reference missing terminals on {self.cell}")
        for role in self.roles:
            oa_name(role)
        for field_name in (*self.cdf_map, *self.cdf_map.values(), *self.cdf_order,
                           *self.cdf_types, *self.cdf_readonly):
            oa_name(field_name)
        # Partial aliases must not map gate & drain, or both passive terminals, to the same pin.
        expected = {"nmos": ("D","G","S","B"), "pmos": ("D","G","S","B"),
                    "pnp": ("E","B","C"), "npn": ("E","B","C"),
                    "res": ("PLUS","MINUS"), "cap": ("PLUS","MINUS")}.get(self.kind, ())
        mapped = [self.pins[self.pin_name(r)] for r in expected if self.has_role(r)]
        if len({tuple(pt) for pt in mapped}) != len(mapped):
            raise ValueError(f"Electrical roles collide on {self.cell}, check roles and pin positions")
        if len(set(self.cdf_order)) != len(self.cdf_order):
            raise ValueError(f"Duplicate cdf_order entry for {self.cell}")

    def pin_name(self, role: str) -> str:
        if role in self.roles:
            return self.roles[role]
        if role in self.pins:
            return role
        choices = {role.upper()}
        if self.kind in ("res", "cap", "ind", "diode"):
            choices.update({"PLUS": {"1", "P", "+"}, "MINUS": {"2", "N", "-"}}.get(role, ()))
        if self.kind in ("nmos", "pmos"):
            choices.update({"G": {"GATE"}, "S": {"SOURCE"}, "D": {"DRAIN"}, "B": {"BULK", "BODY"}}.get(role, ()))
        matches = [n for n in self.pins if n.upper() in choices]
        if len(matches) == 1:
            return matches[0]
        raise KeyError(f"Missing or ambiguous role {role!r} for {self.lib}/{self.cell}: {list(self.pins)}. Set roles explicitly.")

    def has_role(self, role: str) -> bool:
        try:
            self.pin_name(role)
        except KeyError:
            return False
        return True

    def check_grid(self):
        for pin, xy in self.pins.items():
            if any(abs(x - snap_grid(x)) > 1e-8 for x in xy):
                raise ValueError(f"{self.lib}/{self.cell}.{pin} {xy} off grid {SCH_GRID}. Cannot round a real pin.")

    def world_pin(self, origin: Point, orient: str, pin_name: str) -> Point:
        pin_name = self.pin_name(pin_name)
        return transform_point(origin, self.pins[pin_name], orient)

    def world_departure(self, orient: str, pin_name: str) -> Point:
        local = self.departures.get(self.pin_name(pin_name), (0.0, 0.0))
        dx, dy = transform_offset(local[0], local[1], orient)
        return (round(dx, 6), round(dy, 6))

    def world_bbox(self, origin: Point, orient: str) -> BBox:
        return transform_bbox(origin, self.body_bbox, orient)


# Read-only SKILL helper to query exact pin coordinates & bBox from any live Virtuoso OA symbol
OA_QUERY_SYMBOL_PINS_SKILL = r'''
procedure(_schKitMasterPins(cv)
  let((out pins bb cx cy)
    foreach(term cv~>terminals
      pins = term~>pins
      unless(length(pins) == 1 && length(car(pins)~>figs) == 1
        error("Expected a single access figure for %s/%s.%s" cv~>libName cv~>cellName term~>name))
      bb = car(car(pins)~>figs)~>bBox
      cx = (caar(bb) + caadr(bb)) / 2.0
      cy = (cadar(bb) + cadadr(bb)) / 2.0
      out = cons(list(term~>name term~>direction list(cx cy)) out))
    reverse(out)))

procedure(_schKitQuerySymbolPins(lib cell)
  let((cv result body bb)
    cv = dbOpenCellViewByType(lib cell "symbol" nil "r")
    unless(cv error("Cannot open %s/%s/symbol" lib cell))
    unwindProtect(
      progn(
        foreach(sh cv~>shapes
          when(sh~>layerName == "device" && sh~>purpose == "drawing" && sh~>objType != "label" && sh~>bBox
            bb = sh~>bBox
            if(body then
              body = list(list(min(caar(body) caar(bb)) min(cadar(body) cadar(bb)))
                          list(max(caadr(body) caadr(bb)) max(cadadr(body) cadadr(bb))))
            else body = bb)))
        result = list(list("lib" lib) list("cell" cell) list("bBox" cv~>bBox)
                      list("body_bbox" if(body body cv~>bBox)) list("pins" _schKitMasterPins(cv))))
      dbClose(cv))
    result))
'''

# Read-only SKILL helper to batch-query a list of cells in any PDK library and print JSON for load_pdk_profile()
OA_QUERY_LIBRARY_SYMBOLS_SKILL = OA_WRITE_JSON_SKILL + r'''
procedure(_schKitQueryCdf(lib cell)
  let((cdf)
    cdf = cdfGetCellCDF(ddGetObj(lib cell))
    unless(cdf error("No cell CDF: %s/%s" lib cell))
    mapcar(lambda((p) list(p~>name p~>paramType sprintf(nil "%L" p~>editable)
                            sprintf(nil "%L" p~>defValue) if(p~>callback && p~>callback != "" 1 0)))
           cdf~>parameters)))

procedure(_schKitQueryLibraryPins(lib cellList)
  mapcar(lambda((c) _schKitQuerySymbolPins(lib c)) cellList)
)
'''

# Standard Cadence analogLib / basic primitives (always verify against your target Virtuoso installation)
# Library-independent routing directions and drawing envelopes for the generic examples.
# Use measured terminals and bounds from a local profile for other symbols.
_NMOS_DEP = {"G": (-1., 0.), "D": (0., 1.), "B": (1., 0.), "S": (0., -1.)}
_PMOS_DEP = {**_NMOS_DEP, "S": (0., 1.), "D": (0., -1.)}
_MOS_BODY: BBox = (0.03125, -0.15625, 0.28125, 0.15625)
_RES_PINS: Dict[str, Point] = {"PLUS": (0., 0.), "MINUS": (0., -0.375)}
_RES_DEP: Dict[str, Point] = {"PLUS": (0., 1.), "MINUS": (0., -1.)}
# Alternative terminal names used by different analogLib installations.
for _alias, _terminal in (("1", "PLUS"), ("2", "MINUS")):
    _RES_PINS[_alias] = _RES_PINS[_terminal]
    _RES_DEP[_alias] = _RES_DEP[_terminal]

_RES_BODY: BBox = (-0.09375, -0.34375, 0.09375, -0.03125)
_CAP_BODY: BBox = (-0.125, -0.34375, 0.125, -0.03125)

_ANALOGLIB_NMOS_PINS: Dict[str, Point] = {
    "G": (0.0, 0.0),
    "D": (0.25, 0.1875),
    "B": (0.25, 0.0),
    "S": (0.25, -0.1875),
}
_ANALOGLIB_PMOS_PINS: Dict[str, Point] = {
    "G": (0.0, 0.0),
    "S": (0.25, 0.1875),
    "B": (0.25, 0.0),
    "D": (0.25, -0.1875),
}
_NPN_PINS: Dict[str, Point] = {"C": (0.25, 0.1875), "B": (0.0, 0.0), "E": (0.25, -0.1875)}
_NPN_DEP: Dict[str, Point] = {"C": (0.0, 1.0), "B": (-1.0, 0.0), "E": (0.0, -1.0)}

_PNP_PINS = {"E": _NPN_PINS["C"], "B": _NPN_PINS["B"], "C": _NPN_PINS["E"]}
_PNP_DEP = {"E": _NPN_DEP["C"], "B": _NPN_DEP["B"], "C": _NPN_DEP["E"]}

GENERIC_ANALOGLIB_SYMBOLS: Dict[str, SymbolSpec] = {
    "nmos4": SymbolSpec("analogLib", "nmos4", "nmos", _ANALOGLIB_NMOS_PINS, _NMOS_DEP, _MOS_BODY),
    "pmos4": SymbolSpec("analogLib", "pmos4", "pmos", _ANALOGLIB_PMOS_PINS, _PMOS_DEP, _MOS_BODY),
    "res": SymbolSpec("analogLib", "res", "res", _RES_PINS, _RES_DEP, _RES_BODY),
    "cap": SymbolSpec("analogLib", "cap", "cap", _RES_PINS, _RES_DEP, _CAP_BODY),
    "ind": SymbolSpec("analogLib", "ind", "ind", _RES_PINS, _RES_DEP, _RES_BODY),
    "pnp": SymbolSpec("analogLib", "pnp", "pnp", _PNP_PINS, _PNP_DEP, _MOS_BODY),
    "npn": SymbolSpec("analogLib", "npn", "npn", _NPN_PINS, _NPN_DEP, _MOS_BODY),
    "gnd": SymbolSpec("analogLib", "gnd", "gnd", {"gnd!": (0.0, 0.0)}, {"gnd!": (0.0, 1.0)}, (-0.0625, -0.125, 0.0625, -0.01)),
    "vdd": SymbolSpec("analogLib", "vdd", "vdd", {"vdd!": (0.0, 0.0)}, {"vdd!": (0.0, -1.0)}, (-0.0625, 0.01, 0.0625, 0.125)),
    "vdc": SymbolSpec("analogLib", "vdc", "subckt", {"PLUS": (0.0, 0.0), "MINUS": (0.0, -0.375)}, _RES_DEP, _CAP_BODY),
    "idc": SymbolSpec("analogLib", "idc", "subckt", {"PLUS": (0.0, 0.0), "MINUS": (0.0, -0.375)}, _RES_DEP, _CAP_BODY),
    "vpulse": SymbolSpec("analogLib", "vpulse", "subckt", {"PLUS": (0.0, 0.0), "MINUS": (0.0, -0.375)}, _RES_DEP, _CAP_BODY),
    "ipulse": SymbolSpec("analogLib", "ipulse", "subckt", {"PLUS": (0.0, 0.0), "MINUS": (0.0, -0.375)}, _RES_DEP, _CAP_BODY),
    "vsin": SymbolSpec("analogLib", "vsin", "subckt", {"PLUS": (0.0, 0.0), "MINUS": (0.0, -0.375)}, _RES_DEP, _CAP_BODY),
    "noConn": SymbolSpec("basic", "noConn", "noconn", {"noConn": (0.0, 0.0)}, {"noConn": (-1.0, 0.0)}, (0.0, -0.0625, 0.125, 0.0625)),
}

ALL_MOS_MASTERS = frozenset(k for k, sp in GENERIC_ANALOGLIB_SYMBOLS.items() if sp.kind in ("nmos", "pmos"))
ALL_RES_MASTERS = frozenset(k for k, sp in GENERIC_ANALOGLIB_SYMBOLS.items() if sp.kind == "res")
ALL_CAP_MASTERS = frozenset(k for k, sp in GENERIC_ANALOGLIB_SYMBOLS.items() if sp.kind == "cap")

PDK_PRESETS: Dict[str, Dict[str, SymbolSpec]] = {
    "generic": GENERIC_ANALOGLIB_SYMBOLS,
}


def infer_departures(pins: Mapping[str, Point], body_bbox: Optional[BBox] = None) -> Dict[str, Point]:
    """Infer outward cardinal departure vectors for each pin relative to symbol center."""
    if not pins:
        return {}
    if body_bbox is not None:
        cx = (body_bbox[0] + body_bbox[2]) / 2.0
        cy = (body_bbox[1] + body_bbox[3]) / 2.0
    else:
        xs = [p[0] for p in pins.values()]
        ys = [p[1] for p in pins.values()]
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
    deps: Dict[str, Point] = {}
    for name, (px, py) in pins.items():
        dx, dy = px - cx, py - cy
        if abs(dx) >= abs(dy):
            deps[name] = (1.0, 0.0) if dx >= 0 else (-1.0, 0.0)
        else:
            deps[name] = (0.0, 1.0) if dy >= 0 else (0.0, -1.0)
    return deps


def infer_device_kind(cell: str, pins: Mapping[str, Point]) -> str:
    """Best-effort device kind inference from cell name and pin set (override explicitly when needed)."""
    c = cell.lower()
    pset = {p.upper() for p in pins}
    pset.update({"DRAIN":"D", "SOURCE":"S", "GATE":"G"}.get(k,k) for k in list(pset))
    if {"G", "D", "S"}.issubset(pset):
        # Explicit technology-independent tokens take precedence over a vendor prefix.
        ptype = any(t in c for t in ("pmos", "pfet", "pch"))
        ntype = any(t in c for t in ("nmos", "nfet", "nch"))
        if ptype != ntype:
            return "pmos" if ptype else "nmos"
        if not ptype and c.startswith(("p","n")):
            return "pmos" if c.startswith("p") else "nmos"
        return "subckt"
    if {"B", "C", "E"}.issubset(pset):
        return "pnp" if "pnp" in c else "npn"
    if c.startswith(("r_", "rpoly", "rndiff")) or "res" in c:
        return "res"
    if c.startswith("c_") or any(tok in c for tok in ("cap", "mim", "mom", "ncap", "pcap")):
        return "cap"
    if any(tok in c for tok in ("dio", "zener", "schottky")):
        return "diode"
    if c == "gnd":
        return "gnd"
    if c == "vdd":
        return "vdd"
    if c == "noconn":
        return "noconn"
    return "subckt"


def _assoc_to_dict(obj: Any) -> Dict[str, Any]:
    if isinstance(obj, Mapping):
        return dict(obj)
    if isinstance(obj, (list, tuple)):
        data = {}
        for k, v in obj:
            if str(k) in data:
                raise ValueError(f"Duplicate OA field {k}")
            data[str(k)] = v
        return data
    raise TypeError(f"Unsupported OA query payload: {type(obj).__name__}")


def symbol_spec_from_oa_query(
    oa_result: Any,
    kind: Optional[str] = None,
    body_margin: float = 0.03125,
    roles: Optional[Mapping[str, str]] = None,
) -> SymbolSpec:
    """Convert live `_schKitQuerySymbolPins(lib cell)` output (dict or SKILL assoc-list) into a `SymbolSpec`."""
    data = _assoc_to_dict(oa_result)
    lib, cell = data["lib"], data["cell"]
    oa_name(lib)
    oa_name(cell)
    raw_pins = data.get("pins") or []
    directions = dict(data.get("directions") or {})
    pins: Dict[str, Point] = {}
    if isinstance(raw_pins, Mapping):
        for pname, pt in raw_pins.items():
            pins[str(pname)] = (float(pt[0]), float(pt[1]))
    else:
        for item in raw_pins:
            # Format from _schKitQuerySymbolPins: [name, direction, [cx, cy]]
            if len(item) >= 3:
                pname, direction, pt = item[0], item[1], item[2]
                directions[str(pname)] = direction
            else:
                pname, pt = item[0], item[1]
            if str(pname) in pins:
                raise ValueError(f"Duplicate pin {pname!r}")
            pins[str(pname)] = (float(pt[0]), float(pt[1]))
    if not pins:
        raise ValueError(f"No pins found in OA symbol query for {lib}/{cell}")

    raw_bb = data.get("body_bbox") or data.get("bBox")
    if raw_bb is not None:
        if len(raw_bb) == 2 and isinstance(raw_bb[0], (list, tuple)):
            x0, y0 = float(raw_bb[0][0]), float(raw_bb[0][1])
            x1, y1 = float(raw_bb[1][0]), float(raw_bb[1][1])
        else:
            x0, y0, x1, y1 = (float(v) for v in raw_bb)
        body_bbox: BBox = (round(min(x0, x1), 6), round(min(y0, y1), 6), round(max(x0, x1), 6), round(max(y0, y1), 6))
    else:
        xs = [p[0] for p in pins.values()]
        ys = [p[1] for p in pins.values()]
        body_bbox = (
            round(min(xs) + body_margin, 6),
            round(min(ys) + body_margin, 6),
            round(max(xs) - body_margin, 6),
            round(max(ys) - body_margin, 6),
        )
        if body_bbox[0] >= body_bbox[2] or body_bbox[1] >= body_bbox[3]:
            body_bbox = (min(xs), min(ys), max(xs), max(ys))

    roles = dict(roles if roles is not None else data.get("roles", {}))
    resolved_kind = kind or data.get("kind") or infer_device_kind(cell, {**pins, **roles})
    deps = infer_departures(pins, body_bbox)
    return SymbolSpec(lib=lib, cell=cell, kind=resolved_kind, pins=pins, departures=deps, body_bbox=body_bbox,
                      roles=roles, directions=directions, cdf_map=dict(data.get("cdf_map", {})),
                      cdf_order=tuple(data.get("cdf_order", ())), cdf_readonly=tuple(data.get("cdf_readonly", ())),
                      cdf_types=dict(data.get("cdf_types", {})))


def save_pdk_profile(specs: Mapping[str, SymbolSpec], path: str | Path) -> Path:
    """Serialize a dict of `SymbolSpec` entries to a portable JSON PDK profile."""
    out = {}
    for key, sp in specs.items():
        out[key] = {
            "lib": sp.lib,
            "cell": sp.cell,
            "kind": sp.kind, "roles": sp.roles, "directions": sp.directions,
            "cdf_map": sp.cdf_map, "cdf_order": sp.cdf_order,
            "cdf_readonly": sp.cdf_readonly, "cdf_types": sp.cdf_types,
            "pins": {pn: [pt[0], pt[1]] for pn, pt in sp.pins.items()},
            "departures": {pn: [pt[0], pt[1]] for pn, pt in sp.departures.items()},
            "body_bbox": list(sp.body_bbox),
        }
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2, sort_keys=True), encoding="utf-8")
    return p


def load_pdk_profile(path: str | Path) -> Dict[str, SymbolSpec]:
    """Load a portable JSON PDK profile created by `save_pdk_profile()` or OA query export."""
    raw = json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=_assoc_to_dict)
    if not raw:
        raise ValueError("PDK profile is empty")
    # Accept a single _schKitQuerySymbolPins result as well as a library batch.
    if isinstance(raw, list) and all(isinstance(r, list) and len(r) == 2 and isinstance(r[0], str) for r in raw):
        raw = [_assoc_to_dict(raw)]
    if isinstance(raw, Mapping) and isinstance(raw.get("cell"), str) and "lib" in raw and "pins" in raw:
        raw = [raw]
    if isinstance(raw, list):
        specs: Dict[str, SymbolSpec] = {}
        for item in raw:
            sp = symbol_spec_from_oa_query(item, kind=item.get("kind") if isinstance(item, Mapping) else None)
            if sp.cell in specs:
                raise ValueError(f"Duplicate master {sp.cell}. Use distinct profile keys.")
            specs[sp.cell] = sp
        return specs
    if not isinstance(raw, Mapping):
        raise ValueError("PDK profile JSON must be an object or list of OA symbol queries")
    specs = {}
    for key, rec in raw.items():
        from dataclasses import replace
        sp = symbol_spec_from_oa_query({"cell": key, **rec})
        if rec.get("departures"):
            sp = replace(sp, departures={k: tuple(v) for k, v in rec["departures"].items()})
        specs[str(key)] = sp
    return specs
