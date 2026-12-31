"""Continuous-Wire Schematic Canvas Builder & Orthogonal Channel Router for Virtuoso OA.

Implements quantitative readability rules distilled from 460 human-drawn Analog Canvas circuits:
  1. Continuous orthogonal wires for all local (<= 4 pitch) connections (`connect`, `connect_bus`, `rail`).
  2. Strict 4-pitch guard on `distant_stub()` to prevent floating-island MOS schematics.
  3. Obstacle-aware L/Z/U orthogonal routing avoiding unrelated device bodies and 4-way crossings.
  4. Unified pre-flight `to_snapshot()` export compatible with `lint.evaluate_readability()`.
  5. Multi-PDK SKILL emission (`emit_skill()` for bridge and `emit_standalone_il()` for zero-bridge CIW `load()`).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .skill_io import name as oa_name, quote as _q, number, write_guard
from .pins import (
    VALID_ORIENTS,
    OA_QUERY_SYMBOL_PINS_SKILL,
    BBox,
    GENERIC_ANALOGLIB_SYMBOLS,
    PDK_PRESETS,
    Point,
    SCH_GRID,
    SymbolSpec,
    load_pdk_profile,
    snap_grid, transform_point,
    snap_pt,
)

# Normalized Virtuoso schematic pitch (1 P = 1.5 H ≈ 1.50 in)
DEFAULT_PITCH_IN = 1.50
MAX_LOCAL_WIRE_PITCHES = 4.0


@dataclass
class PlacedInst:
    name: str
    spec: SymbolSpec
    origin: Point
    orient: str = "R0"
    params: Dict[str, Any] = field(default_factory=dict)
    skill_override: Optional[str] = None

    def pin(self, pin_name: str) -> Point:
        return self.spec.world_pin(self.origin, self.orient, pin_name)

    def pin_ref(self, pin_name: str) -> Tuple[str, str]:
        # Validate pin exists immediately
        _ = self.pin(pin_name)
        return (self.name, pin_name)

    def dep(self, pin_name: str) -> Point:
        return self.spec.world_departure(self.orient, pin_name)

    def bbox(self) -> BBox:
        return self.spec.world_bbox(self.origin, self.orient)


@dataclass
class WireSegment:
    points: List[Point]
    net: Optional[str] = None
    label: Optional[str] = None
    label_pos: Optional[Point] = None
    justify: str = "lowerLeft"
    height: float = 0.10
    is_stub: bool = False


@dataclass
class PortPin:
    name: str
    xy: Point
    direction: str = "inputOutput"  # input | output | inputOutput
    orient: str = "R0"


@dataclass
class CanvasNote:
    text: str
    xy: Point
    height: float = 0.125


def _pt_skill(pt: Point) -> str:
    return f"list({number(pt[0])} {number(pt[1])})"


def _skill_val(val: Any) -> str:
    """Serialize Python scalar values to native Cadence SKILL literals (preserving int/bool)."""
    if isinstance(val, bool):
        return "t" if val else "nil"
    if isinstance(val, int):
        if not -(2**31) <= val < 2**31:
            raise ValueError("CDF integer exceeds signed 32-bit range")
        return str(val)
    if isinstance(val, float):
        return number(val)
    if isinstance(val, str):
        return _q(val)
    raise TypeError(f"Unsupported CDF scalar: {val!r}")


def _device_pairs(spec: SymbolSpec, params: Mapping[str, Any]) -> List[Tuple[str, Any]]:
    """Explicit cdf overrides logical parameter mapping and callback ordering."""
    explicit = "cdf" in params
    if explicit and (set(params) - {"cdf"}):
        raise ValueError("Use either cdf or ordinary parameters, not both")
    raw = params.get("cdf") if explicit else params
    if not isinstance(raw, (Mapping, list, tuple)):
        raise ValueError("cdf requires a mapping or ordered list of (name, value) pairs")
    pairs = raw.items() if isinstance(raw, Mapping) else raw
    result = {}
    for item in pairs:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError(f"Invalid CDF pair {item!r}")
        key, value = item
        if not explicit and key == "master":
            raise ValueError("Specify master via symbol_key, or use explicit cdf for a field called master")
        key = key if explicit else spec.cdf_map.get(key, key)
        oa_name(key)
        if key in result or key in spec.cdf_readonly:
            raise ValueError(f"{spec.cell}: duplicate or read-only CDF parameter {key}")
        typ = spec.cdf_types.get(key)
        if typ == "int":
            if isinstance(value, bool) or not str(value).lstrip("+-").isdigit():
                raise ValueError(f"{key} must be an integer")
            value = int(value)
        elif typ == "float":
            if isinstance(value, bool):
                raise ValueError(f"{key} must be numeric")
            value = float(value)
        elif typ in {"boolean", "bool"}:
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be a bool")
        elif typ in {"string", "cyclic", "radio"}:
            if not isinstance(value, str):
                raise ValueError(f"{key} must be a string")
        elif typ is not None:
            raise ValueError(f"Unsupported CDF type {typ!r}")
        _skill_val(value)
        result[key] = value
    if not explicit and spec.cdf_order:
        return [(k, result[k]) for k in dict.fromkeys((*spec.cdf_order, *result)) if k in result]
    return list(result.items())


def _cdf_pairs_skill(pairs: Sequence[Tuple[str, Any]]) -> str:
    inner = " ".join(f"list({oa_name(k)} {_skill_val(v)})" for k, v in pairs)
    return f"list({inner})" if inner else "nil"


def _seg_hits_bbox(p0: Point, p1: Point, box: BBox, margin: float = 0.01) -> bool:
    """Return True if an axis-aligned segment (p0, p1) enters the strict interior of box."""
    x0, y0, x1, y1 = box[0] + margin, box[1] + margin, box[2] - margin, box[3] - margin
    if x0 >= x1 or y0 >= y1:
        return False
    ax, ay = p0
    bx, by = p1
    if abs(ax - bx) < 1e-6:  # vertical
        lo, hi = min(ay, by), max(ay, by)
        return (x0 < ax < x1) and (hi > y0 and lo < y1)
    if abs(ay - by) < 1e-6:  # horizontal
        lo, hi = min(ax, bx), max(ax, bx)
        return (y0 < ay < y1) and (hi > x0 and lo < x1)
    return False


def _clean_polyline(pts: Sequence[Point]) -> List[Point]:
    """Snap points to grid and remove consecutive duplicates & collinear midpoints."""
    snapped = [snap_pt(p) for p in pts]
    dedup: List[Point] = []
    for p in snapped:
        if not dedup or p != dedup[-1]:
            dedup.append(p)
    if len(dedup) <= 2:
        return dedup
    out: List[Point] = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        a, b, c = out[-1], dedup[i], dedup[i + 1]
        same_x = abs(a[0] - b[0]) < 1e-6 and abs(b[0] - c[0]) < 1e-6
        same_y = abs(a[1] - b[1]) < 1e-6 and abs(b[1] - c[1]) < 1e-6
        if not ((same_x or same_y) and min(a[0], c[0]) <= b[0] <= max(a[0], c[0]) and min(a[1], c[1]) <= b[1] <= max(a[1], c[1])):
            out.append(b)
    out.append(dedup[-1])
    return out


SCH_KIT_SKILL_HELPERS = OA_QUERY_SYMBOL_PINS_SKILL + r'''
procedure(_schKitVerifyPins(lib cell expected @optional master)
  let((actual pin)
    actual = if(master _schKitMasterPins(master) cadr(assoc("pins" _schKitQuerySymbolPins(lib cell))))
    unless(length(actual) == length(expected)
      error("Pin count mismatch on %s/%s. Refresh the PDK profile." lib cell))
    foreach(row expected
      pin = nil
      foreach(pn car(row)
        when(assoc(pn actual) pin = assoc(pn actual)))
      unless(pin && abs(car(caddr(pin)) - cadr(row)) < 0.00001 && abs(cadr(caddr(pin)) - caddr(row)) < 0.00001
        error("Pin geometry mismatch on %s/%s %L. Refresh the PDK profile." lib cell car(row)))
      when(cadddr(row) && cadr(pin) != cadddr(row)
        error("Direction changed on %s/%s.%s" lib cell car(pin))))
    t))

procedure(_schKitVerifyPlaced(inst expected)
  unless(inst && inst~>master error("Missing placed master"))
  _schKitVerifyPins(inst~>libName inst~>cellName expected inst~>master)
  inst)

procedure(_schKitCheckNet(cv name aliases netName)
  let((dev it)
    dev = car(setof(d cv~>instances d~>name == name && !d~>pin))
    unless(dev error("Missing instance after schCheck: %s" name))
    it = car(setof(conn dev~>instTerms member(conn~>term~>name aliases)))
    unless(it && it~>net && it~>net~>name == netName
      error("Unexpected net after schCheck: %s.%L should be %s" name aliases netName))
    t))

procedure(_schKitRunCdf(inst pairs)
  let((cdfgData cdfgForm p initP doneP val typ editable test requested effective)
    cdfgData = cdfGetInstCDF(inst)
    unless(cdfgData error("Missing CDF on %s" inst~>name))
    cdfgForm = nil
    initP = cdfgData~>formInitProc
    when(initP && initP != ""
      unless(errset(funcall(concat(initP) cdfgData) t) error("CDF init failed on %s" inst~>name)))
    foreach(pair pairs
      p = cdfFindParamByName(cdfgData car(pair))
      unless(p error("Unknown CDF parameter %s on %s" car(pair) inst~>name))
      val = cadr(pair)
      typ = p~>paramType
      editable = p~>editable
      when(stringp(editable)
        cond(
          (member(editable list("nil" "false" "FALSE" "0" "")) editable = nil)
          (member(editable list("t" "true" "TRUE" "1")) editable = t)
          (t
            test = errset(evalstring(editable) t)
            unless(test error("CDF editable expression failed on %s.%s" inst~>name car(pair)))
            editable = car(test))))
      unless(editable error("Read-only CDF field %s.%s" inst~>name car(pair)))
      when(typ == "int" && stringp(val) && sprintf(nil "%d" atoi(val)) == val
        val = atoi(val))
      when(typ == "int" && !fixp(val) error("Expected int: %s" car(pair)))
      when(typ == "boolean" && val != t && val != nil error("Expected boolean: %s" car(pair)))
      when(typ == "float" && !numberp(val) error("Expected number: %s" car(pair)))
      when(member(typ list("string" "cyclic" "radio")) && !stringp(val)
        error("Expected string: %s" car(pair)))
      when(member(typ list("cyclic" "radio")) && listp(p~>choices) && p~>choices && !member(val p~>choices)
        error("Illegal CDF choice on %s.%s" inst~>name car(pair)))
      p~>value = val
      requested = cons(list(car(pair) val) requested)
      when(p~>callback && p~>callback != ""
        unless(errset(evalstring(p~>callback) t) error("CDF callback failed on %s.%s" inst~>name car(pair)))))
    doneP = cdfgData~>doneProc
    when(doneP && doneP != ""
      unless(errset(funcall(concat(doneP) inst) t) error("CDF done failed on %s" inst~>name)))
    effective = cdfGetInstCDF(inst)
    foreach(pair requested
      p = cdfFindParamByName(effective car(pair))
      unless(p error("CDF field disappeared on %s.%s" inst~>name car(pair)))
      unless(equal(p~>value cadr(pair))
        error("CDF changed %s.%s: requested %L, effective %L. Check order, units and derived fields."
              inst~>name car(pair) cadr(pair) p~>value)))
    t))

procedure(_schKitCreateDevice(cv lib cell name x y orient pairs)
  let((m inst)
    m = dbOpenCellViewByType(lib cell "symbol" nil "r")
    unless(m error("Cannot open %s/%s/symbol" lib cell))
    unwindProtect(inst = dbCreateInst(cv m name list(x y) orient) dbClose(m))
    unless(inst error("Cannot place %s" name))
    when(pairs _schKitRunCdf(inst pairs))
    inst))

'''

class SchematicCanvas:
    """Continuous-wire analog schematic builder with geometry tracking and lint export."""

    def __init__(
        self,
        cell_name: str,
        pitch: float = DEFAULT_PITCH_IN,
        pdk_preset: Optional[str] = None,
        pdk_profile: Optional[str | Path | Mapping[str, SymbolSpec]] = None,
        extra_symbols: Optional[Mapping[str, SymbolSpec]] = None,
    ):
        if pdk_preset is None:
            pdk_preset = "generic"
        if pdk_preset not in PDK_PRESETS:
            raise ValueError(f"Unknown pdk_preset {pdk_preset!r}; choose from {sorted(PDK_PRESETS)}")
        oa_name(cell_name)
        if pitch <= 0:
            raise ValueError("pitch must be positive")
        self.cell_name = cell_name
        self.pitch = pitch
        self.pdk_preset = pdk_preset
        self.symbols: Dict[str, SymbolSpec] = dict(PDK_PRESETS[pdk_preset])
        if pdk_profile is not None:
            self.register_pdk_profile(pdk_profile)
        if extra_symbols:
            self.symbols.update(extra_symbols)
        self.instances: Dict[str, PlacedInst] = {}
        self.wires: List[WireSegment] = []
        self.ports: Dict[str, PortPin] = {}
        self.notes: List[CanvasNote] = []
        self._stub_endpoints: Dict[str, List[Point]] = {}

    def register_symbol(self, key: str, spec: SymbolSpec) -> None:
        self.symbols[key] = spec

    def register_pdk_profile(self, profile: str | Path | Mapping[str, SymbolSpec]) -> None:
        """Load and merge a JSON PDK profile or dict of SymbolSpec into this canvas."""
        specs = profile if isinstance(profile, Mapping) else load_pdk_profile(profile)
        self.symbols.update(specs)

    # ---- Placement API ----

    def place_inst(
        self,
        symbol_key: str,
        name: str,
        xy: Point,
        orient: str = "R0",
        params: Optional[Dict[str, Any]] = None,
        skill_override: Optional[str] = None,
    ) -> PlacedInst:
        if name in self.instances:
            raise ValueError(f"Duplicate instance name: {name}")
        if symbol_key not in self.symbols:
            raise KeyError(f"Unknown symbol {symbol_key!r}; register via register_symbol()")
        oa_name(name)
        if orient not in VALID_ORIENTS:
            raise ValueError(f"Unsupported orientation {orient!r}")
        self.symbols[symbol_key].check_grid()
        inst = PlacedInst(
            name=name,
            spec=self.symbols[symbol_key],
            origin=snap_pt(xy),
            orient=orient,
            params=dict(params or {}),
            skill_override=skill_override,
        )
        self.instances[name] = inst
        return inst

    def place_mos(
        self,
        master: str,
        name: str,
        xy: Point,
        w: Optional[str] = None,
        l: Optional[str] = None,
        fw: Optional[str] = None,
        nf: str = "1",
        m: str = "1",
        orient: str = "R0",
    ) -> PlacedInst:
        spec = self.symbols[master]
        if spec.kind not in ("nmos", "pmos"):
            raise ValueError(f"{master}: expected a MOS, set kind in the PDK profile")
        if (w is None) != (l is None):
            raise ValueError("Provide both w and l, or omit both to use the master defaults")
        params = {} if w is None else {"w": w, "l": l}
        if fw is not None:
            params["fw"] = fw
        if str(nf) != "1" or "nf" in spec.cdf_map:
            params["nf"] = nf
        if str(m) != "1" or "m" in spec.cdf_map:
            params["m"] = m
        return self.place_inst(master, name, xy, orient=orient, params=params)

    def _passive(self, kind, master, name, xy, orient, sizes, repeat, count, cdf):
        sp = self.symbols[master]
        if sp.kind != kind:
            raise ValueError(f"{master} must be a {kind} in the profile")
        params = {k:v for k,v in sizes.items() if v is not None}
        if cdf is not None:
            if params or str(count) != "1":
                raise ValueError("Do not mix cdf with geometry or multiplicity")
            params = {"cdf": cdf}
        else:
            if params and len(params) != len(sizes):
                raise ValueError(f"Provide both {tuple(sizes)} or use cdf")
            if kind == "res" and (type(count) is not int or count <= 0):
                raise ValueError("segs must be a positive integer")
            if str(count) != "1" or repeat in sp.cdf_map:
                params[repeat] = count
            if kind == "res" and set(params) - set(sp.cdf_map):
                raise ValueError("Map the resistor geometry fields in cdf_map or pass explicit cdf")
            if sp.lib == "analogLib" and params and not sp.cdf_map:
                raise ValueError("Use explicit cdf for analogLib (r or c), or map geometry with cdf_map")
        return self.place_inst(master, name, xy, orient, params)

    def place_res(self, name: str, xy: Point, seg_w=None, seg_l=None, segs: int = 1,
                  master: Optional[str] = None, orient: str = "R0", *, cdf=None) -> PlacedInst:
        master = master or "res"
        return self._passive("res", master, name, xy, orient, {"width":seg_w,"length":seg_l}, "segments", segs, cdf)

    def place_cap(self, name: str, xy: Point, w=None, l=None, m="1", orient: str = "R0",
                  master: Optional[str] = None, *, cdf=None) -> PlacedInst:
        master = master or "cap"
        return self._passive("cap", master, name, xy, orient, {"w":w,"l":l}, "m", m, cdf)

    def place_pnp(self, name: str, xy: Point, m="1", orient: str = "R0",
                  master: Optional[str] = None, *, cdf=None) -> PlacedInst:
        master = master or "pnp"
        sp = self.symbols[master]
        if sp.kind != "pnp" or (cdf is not None and str(m) != "1"):
            raise ValueError("Expected a PNP master and either m or explicit cdf")
        params = {"m": m} if (str(m) != "1" or "m" in sp.cdf_map) else {}
        return self.place_inst(master, name, xy, orient, {"cdf":cdf} if cdf is not None else params)

    def place_gnd(self, name: str, xy: Point) -> PlacedInst:
        return self.place_inst("gnd", name, xy, orient="R0")

    def iso_ties(
        self,
        inst_name: str,
        *,
        ties: Mapping[str, str],
        stub_len: float = 0.25,
    ) -> List[WireSegment]:
        """Connect explicitly selected auxiliary roles to named nets. No default substrate bias."""
        sp = self.instances[inst_name].spec
        if not isinstance(ties, Mapping):
            raise ValueError("ties must map pin roles to net names")
        reserved = {"nmos": ("G","D","S"), "pmos": ("G","D","S"),
                    "res": ("PLUS","MINUS"), "cap": ("PLUS","MINUS"),
                    "diode": ("PLUS","MINUS"), "npn": ("B","C","E"), "pnp": ("B","C","E")}
        occupied = {tuple(sp.pins[sp.pin_name(r)]) for r in reserved.get(sp.kind, ()) if sp.has_role(r)}
        for role, net in ties.items():
            oa_name(net)
            xy = tuple(sp.pins[sp.pin_name(role)])
            if xy in occupied:
                raise ValueError(f"{role} is a signal pin or already tied on {inst_name}")
            occupied.add(xy)
        return [self.distant_stub((inst_name, role), net, length=stub_len, allow_short=True,
                                  reason=f"{role} auxiliary tie") for role, net in ties.items()]

    def add_port(
        self,
        name: str,
        xy: Point,
        direction: str = "inputOutput",
        orient: str = "R0",
        lead_to: Optional[Point] = None,
        label_wire: bool = False,
    ) -> PortPin:
        """Place a formal schematic Port; optionally connect a short lead to `lead_to`."""
        oa_name(name)
        if name in self.ports or direction not in {"input", "output", "inputOutput"} or orient not in VALID_ORIENTS:
            raise ValueError(f"Duplicate port or invalid direction/orientation: {name} {direction} {orient}")
        pt = snap_pt(xy)
        if any(p.xy == pt for p in self.ports.values()):
            raise ValueError(f"Port {name} would coincide with another port at {pt}")
        port = PortPin(name=name, xy=pt, direction=direction, orient=orient)
        self.ports[name] = port
        if lead_to is not None:
            self.add_wire([pt, snap_pt(lead_to)], net=name, label=name if label_wire else None)
        return port

    def add_note(self, text: str, xy: Point, height: float = 0.125) -> CanvasNote:
        """Add human-review canvas annotation on non-electrical `text/drawing` layer."""
        from .teaching import assert_stick_ascii
        assert_stick_ascii(text)
        n = CanvasNote(text=text, xy=snap_pt(xy), height=height)
        self.notes.append(n)
        return n

    # ---- Coordinate Resolution & Obstacle Checking ----

    def resolve(self, target: Point | Tuple[str, str]) -> Tuple[Point, Optional[str]]:
        """Resolve either a raw `(x, y)` point or `(inst_name, pin_name)` reference."""
        if isinstance(target[0], str):
            inst_name, pin_name = target  # type: ignore[misc]
            return (self.instances[inst_name].pin(pin_name), inst_name)
        return (snap_pt((float(target[0]), float(target[1]))), None)  # type: ignore[arg-type]

    def _path_hits_obstacles(self, pts: Sequence[Point], ignore_insts: set[str]) -> bool:
        for i in range(len(pts) - 1):
            p0, p1 = pts[i], pts[i + 1]
            for name, inst in self.instances.items():
                if name in ignore_insts:
                    continue
                if _seg_hits_bbox(p0, p1, inst.bbox()):
                    return True
        return False

    # ---- Wiring API ----

    def add_wire(
        self,
        points: Sequence[Point],
        net: Optional[str] = None,
        label: Optional[str] = None,
        label_pos: Optional[Point] = None,
        justify: str = "lowerLeft",
        height: float = 0.10,
        is_stub: bool = False,
    ) -> WireSegment:
        pts = _clean_polyline(points)
        if len(pts) < 2:
            raise ValueError(f"Wire needs >= 2 distinct points after cleanup: {points}")
        if any(a[0] != b[0] and a[1] != b[1] for a, b in zip(pts, pts[1:])):
            raise ValueError(f"Non-orthogonal wire: {pts}")
        if net and label and net != label:
            raise ValueError(f"Wire label {label!r} conflicts with net {net!r}")
        if net:
            oa_name(net)
        if label:
            oa_name(label)
        seg = WireSegment(
            points=pts,
            net=net or label,
            label=label,
            label_pos=snap_pt(label_pos) if label_pos else None,
            justify=justify,
            height=height,
            is_stub=is_stub,
        )
        self.wires.append(seg)
        return seg

    def connect(
        self,
        a: Point | Tuple[str, str],
        b: Point | Tuple[str, str],
        net: Optional[str] = None,
        label: Optional[str] = None,
        route: str = "auto",  # "auto" | "hv" | "vh" | "mid_x" | "mid_y"
        via_x: Optional[float] = None,
        via_y: Optional[float] = None,
        label_pos: Optional[Point] = None,
    ) -> WireSegment:
        """Connect two pins or coordinates with a continuous obstacle-avoiding orthogonal polyline."""
        pa, ia = self.resolve(a)
        pb, ib = self.resolve(b)
        ignore = {x for x in (ia, ib) if x is not None}

        if abs(pa[0] - pb[0]) < 1e-6 or abs(pa[1] - pb[1]) < 1e-6:
            cand = [pa, pb]
            if not self._path_hits_obstacles(cand, ignore):
                return self.add_wire(cand, net=net, label=label, label_pos=label_pos)

        if via_x is not None:
            vx = snap_grid(via_x)
            return self.add_wire([pa, (vx, pa[1]), (vx, pb[1]), pb], net=net, label=label, label_pos=label_pos)
        if via_y is not None:
            vy = snap_grid(via_y)
            return self.add_wire([pa, (pa[0], vy), (pb[0], vy), pb], net=net, label=label, label_pos=label_pos)

        candidates: List[List[Point]] = []
        mx = snap_grid((pa[0] + pb[0]) / 2.0)
        my = snap_grid((pa[1] + pb[1]) / 2.0)
        if route == "hv":
            candidates = [[pa, (pb[0], pa[1]), pb]]
        elif route == "vh":
            candidates = [[pa, (pa[0], pb[1]), pb]]
        elif route == "mid_x":
            candidates = [[pa, (mx, pa[1]), (mx, pb[1]), pb]]
        elif route == "mid_y":
            candidates = [[pa, (pa[0], my), (pb[0], my), pb]]
        else:
            candidates = [
                [pa, (pb[0], pa[1]), pb],
                [pa, (pa[0], pb[1]), pb],
                [pa, (mx, pa[1]), (mx, pb[1]), pb],
                [pa, (pa[0], my), (pb[0], my), pb],
            ]
            # Add shifted corridor detours in case direct L/Z hits a symbol body
            for off in (0.375, -0.375, 0.75, -0.75):
                candidates.append([pa, (pa[0], snap_grid(my + off)), (pb[0], snap_grid(my + off)), pb])
                candidates.append([pa, (snap_grid(mx + off), pa[1]), (snap_grid(mx + off), pb[1]), pb])

        chosen = None
        for c in candidates:
            cleaned = _clean_polyline(c)
            if len(cleaned) >= 2 and not self._path_hits_obstacles(cleaned, ignore):
                chosen = cleaned
                break
        if chosen is None:
            raise ValueError(f"No obstacle-free route between {pa} and {pb}")
        return self.add_wire(chosen, net=net, label=label, label_pos=label_pos)

    def connect_bus(
        self,
        pins: Sequence[Point | Tuple[str, str]],
        axis: str = "horizontal",
        coord: Optional[float] = None,
        net: Optional[str] = None,
        label: Optional[str] = None,
        overhang: float = 0.0,
    ) -> List[WireSegment]:
        """Draw a single continuous shared trunk + short taps ('one-trunk one-label' rule)."""
        pts = [self.resolve(p)[0] for p in pins]
        if len(pts) < 2:
            raise ValueError("connect_bus requires at least 2 pins")
        segs: List[WireSegment] = []
        if axis == "horizontal":
            y_bus = snap_grid(coord if coord is not None else pts[0][1])
            xs = [p[0] for p in pts]
            x_min = snap_grid(min(xs) - overhang)
            x_max = snap_grid(max(xs) + overhang)
            lpos = (snap_grid((x_min + x_max) / 2.0), y_bus)
            segs.append(self.add_wire([(x_min, y_bus), (x_max, y_bus)], net=net, label=label, label_pos=lpos))
            for p in pts:
                if abs(p[1] - y_bus) > 1e-6:
                    segs.append(self.add_wire([p, (p[0], y_bus)], net=net))
        else:
            x_bus = snap_grid(coord if coord is not None else pts[0][0])
            ys = [p[1] for p in pts]
            y_min = snap_grid(min(ys) - overhang)
            y_max = snap_grid(max(ys) + overhang)
            lpos = (x_bus, snap_grid((y_min + y_max) / 2.0))
            segs.append(self.add_wire([(x_bus, y_min), (x_bus, y_max)], net=net, label=label, label_pos=lpos))
            for p in pts:
                if abs(p[0] - x_bus) > 1e-6:
                    segs.append(self.add_wire([p, (x_bus, p[1])], net=net))
        return segs

    def rail(
        self,
        net: str,
        y: float,
        pins: Sequence[Point | Tuple[str, str]],
        overhang: float = 0.375,
        add_port: bool = True,
        port_side: str = "left",  # "left" | "right" | "none"
    ) -> List[WireSegment]:
        """Draw a clean continuous VDD/VSS supply rail with single Port (never on a junction)."""
        pts = [self.resolve(p)[0] for p in pins]
        if not pts or port_side not in {"left", "right", "none"}:
            raise ValueError("Invalid rail taps or port_side")
        add_port = add_port and port_side != "none"
        y_rail = snap_grid(y)
        xs = [p[0] for p in pts]
        x_left = snap_grid(min(xs) - (overhang if port_side == "left" else 0))
        x_right = snap_grid(max(xs) + (overhang if port_side == "right" else 0))
        segs: List[WireSegment] = []
        # Trunk wire spans [x_left, x_right] so endpoints are clear of any tap junction!
        if x_left < x_right:
            segs.append(self.add_wire([(x_left, y_rail), (x_right, y_rail)], net=net, label=None if add_port else net))
        for p in pts:
            if abs(p[1] - y_rail) > 1e-6:
                segs.append(self.add_wire([p, (p[0], y_rail)], net=net))
        if add_port and port_side != "none":
            if port_side == "left":
                self.add_port(net, (x_left, y_rail), direction="inputOutput", orient="R0")
            else:
                self.add_port(net, (x_right, y_rail), direction="inputOutput", orient="MY")
        return segs

    def local_closure(
        self,
        inst_name: str,
        pin_a: str = "G",
        pin_b: str = "D",
        drop_y: Optional[float] = None,
        net: Optional[str] = None,
        label: Optional[str] = None,
    ) -> WireSegment:
        """Tight local diode-connection closure beside its owner (mirror reference)."""
        inst = self.instances[inst_name]
        pa = inst.pin(pin_a)
        pb = inst.pin(pin_b)
        if drop_y is None:
            # Drop cleanly horizontally from drain to gate's X, then vertically to gate
            pts = [pb, (pa[0], pb[1]), pa]
        else:
            dy = snap_grid(drop_y)
            pts = [pb, (pb[0], dy), (pa[0], dy), pa]
        return self.add_wire(pts, net=net, label=label)

    def body_tie(
        self,
        inst_name: str,
        target: str | Point = "source",  # "source" | "rail_y" point
        rail_y: Optional[float] = None,
        net: Optional[str] = None,
    ) -> WireSegment:
        """Explicit 4-terminal MOS body tie staying clear of the signal channel."""
        inst = self.instances[inst_name]
        if inst.spec.kind not in ("nmos", "pmos") or not inst.spec.has_role("B"):
            raise ValueError(f"{inst_name} has no identifiable body pin")
        pb = inst.pin("B")
        dep_x = inst.dep("B")[0] or 1.0
        out_x = snap_grid(pb[0] + dep_x * 0.25)
        if target == "source" and rail_y is None:
            ps = inst.pin("S")
            if abs(inst.dep("B")[1]) > 0 and inst.dep("B")[0] == 0:
                out_y = snap_grid(pb[1] + inst.dep("B")[1] * 0.25)
                return self.add_wire([pb, (pb[0],out_y), (ps[0],out_y), ps], net=net)
            # Exit bulk outward by 0.25 in, route vertically to source level (or slightly toward rail), rejoin
            return self.add_wire([pb, (out_x, pb[1]), (out_x, ps[1]), ps], net=net)
        if rail_y is not None:
            ry = snap_grid(rail_y)
            if not any(a[1] == b[1] == ry and min(a[0], b[0]) <= out_x <= max(a[0], b[0])
                       and (not net or w.net == net) for w in self.wires for a,b in zip(w.points, w.points[1:])):
                raise ValueError(f"No matching rail at ({out_x}, {ry}) for {inst_name}.B")
            return self.add_wire([pb, (out_x, pb[1]), (out_x, ry)], net=net)
        if isinstance(target, tuple):
            return self.connect(pb, target, net=net)
        raise ValueError(f"Unsupported body_tie target={target!r}")

    def distant_stub(
        self,
        pin_ref: Tuple[str, str],
        net: str,
        length: float = 0.50,
        direction: Optional[Point] = None,
        allow_short: bool = False,
        reason: str = "",
    ) -> WireSegment:
        """Restricted short pin stub + net label ONLY for distant (> 4 pitch) or cross-block signals.

        Enforces the 4-pitch continuous-wire iron law: raises ValueError if another stub of the
        same net already sits within 4 device pitches unless `allow_short=True` with explicit reason.
        """
        if allow_short and not reason.strip():
            raise ValueError("allow_short requires a reason")
        inst_name, pin_name = pin_ref
        inst = self.instances[inst_name]
        p0 = inst.pin(pin_name)
        max_local_dist = MAX_LOCAL_WIRE_PITCHES * self.pitch
        prev_pts = self._stub_endpoints.get(net, [])
        for prev in prev_pts:
            manhattan = abs(p0[0] - prev[0]) + abs(p0[1] - prev[1])
            if manhattan <= max_local_dist and not allow_short:
                raise ValueError(
                    f"4-pitch continuous-wire rule violated on net {net!r}: pin {pin_ref} at {p0} "
                    f"is only {manhattan:.2f} in (<= {max_local_dist:.2f} in = 4P) from previous stub {prev}. "
                    f"Use canvas.connect() instead of distant_stub()!"
                )
        d = direction if direction is not None else inst.dep(pin_name)
        if d == (0.0, 0.0):
            d = (-1.0, 0.0)
        p1 = snap_pt((p0[0] + d[0] * length, p0[1] + d[1] * length))
        self._stub_endpoints.setdefault(net, []).append(p0)
        return self.add_wire([p0, p1], net=net, label=net, is_stub=True)

    # ---- Snapshot & SKILL Emission ----

    def to_snapshot(self) -> Dict[str, Any]:
        """Export geometry snapshot directly consumable by `lint.evaluate_readability()`."""
        inst_rows = []
        for inst in self.instances.values():
            pin_map = {pn: list(transform_point(inst.origin, xy, inst.orient)) for pn, xy in inst.spec.pins.items()}
            inst_rows.append(
                {
                    "name": inst.name,
                    "lib": inst.spec.lib,
                    "cell": inst.spec.cell,
                    "kind": inst.spec.kind,
                    "origin": list(inst.origin),
                    "orient": inst.orient,
                    "bbox": list(inst.bbox()),
                    "pins": pin_map,
                    "roles": {role: inst.spec.pin_name(role) for role in ("D","G","S","B","WELL","SUB","PLUS","MINUS",*inst.spec.roles)
                              if inst.spec.has_role(role)},
                }
            )
        wire_rows = [
            {
                "points": [list(p) for p in w.points],
                "net": w.net,
                "label": w.label,
                "is_stub": w.is_stub,
            }
            for w in self.wires
        ]
        port_rows = [
            {"name": p.name, "xy": list(p.xy), "direction": p.direction, "orient": p.orient}
            for p in self.ports.values()
        ]
        return {
            "cell": self.cell_name,
            "units": "inch",
            "pitch": self.pitch,
            "instances": inst_rows,
            "wires": wire_rows,
            "ports": port_rows,
            "notes": [{"text": n.text, "xy": list(n.xy)} for n in self.notes],
        }

    def _helpers(self):
        return SCH_KIT_SKILL_HELPERS.strip()

    @staticmethod
    def _expected_pins(sp):
        by_xy = {}
        for pn, xy in sp.pins.items():
            by_xy.setdefault(tuple(xy), []).append(pn)
        rows = []
        for (x, y), names in by_xy.items():
            labels = " ".join(oa_name(n) for n in names)
            directions = {sp.directions[n] for n in names if sp.directions.get(n)}
            if len(directions) > 1:
                raise ValueError(f"{sp.cell}: conflicting directions for {names}")
            direction = oa_name(next(iter(directions))) if directions else "nil"
            rows.append(f"list(list({labels}) {number(x)} {number(y)} {direction})")
        return "list(" + " ".join(rows) + ")"

    def _master_checks(self):
        checks = []
        seen = set()
        for inst in self.instances.values():
            sp = inst.spec
            if inst.skill_override or id(sp) in seen:
                continue
            seen.add(id(sp))
            checks.append(f'_schKitVerifyPins({oa_name(sp.lib)} {oa_name(sp.cell)} {self._expected_pins(sp)})')
        return "\n".join(checks)

    def _check_skill(self):
        """Verify explicit scalar net assignments after extraction and before saving."""
        from .lint import _pt_on_segment
        rows = ['let((chk) chk = schCheck(cv) unless(equal(chk list(0 0)) error("schCheck failed: %L" chk)))']
        segments = [(a,b,w.net or w.label) for w in self.wires if w.net or w.label
                    for a,b in zip(w.points, w.points[1:])]
        for inst in self.instances.values():
            if inst.skill_override or any(c in inst.name for c in "<>,"):
                continue
            groups = {}
            for pn, xy in inst.spec.pins.items():
                groups.setdefault(transform_point(inst.origin, xy, inst.orient), []).append(pn)
            for pt, names in groups.items():
                nets = {net for a,b,net in segments if _pt_on_segment(pt,a,b)}
                nets.update(p.name for p in self.ports.values() if p.xy == pt)
                if len(nets) > 1:
                    raise ValueError(f"{inst.name}.{names} attached to conflicting nets {sorted(nets)}")
                if not nets:
                    continue
                net = next(iter(nets))
                if any(c in text for text in (*names, net) for c in "<>,"):
                    continue  # bus aliases require expanded bit-by-bit readback
                labels = " ".join(oa_name(n) for n in names)
                rows.append(f'_schKitCheckNet(cv {oa_name(inst.name)} list({labels}) {oa_name(net)})')
        return "\n".join(rows)

    def emit_skill(self, include_helpers: bool = True) -> str:
        """Emit clean Cadence SKILL statements for `client.schematic.create(...)`."""
        from .teaching import wire_components
        hits, auto_labels = wire_components(self.to_snapshot())
        if hits:
            raise ValueError(f"Unsafe schematic connectivity: {hits[:5]}")
        lines: List[str] = []
        if include_helpers:
            lines.append(self._helpers())
            lines.append(self._master_checks())

        # 1. Ports
        for port in self.ports.values():
            p_master = {"input": "ipin", "output": "opin", "inputOutput": "iopin"}.get(port.direction, "iopin")
            lines.append(
                f'let((pm) pm=dbOpenCellViewByType("basic" {_q(p_master)} "symbol" nil "r") '
                f'unless(pm error("Missing basic pin master")) '
                f'unwindProtect(unless(schCreatePin(cv pm {_q(port.name)} {_q(port.direction)} nil '
                f'{_pt_skill(port.xy)} {_q(port.orient)}) error("Pin creation failed")) dbClose(pm)))'
            )

        # 2. Instances
        for inst in self.instances.values():
            if inst.skill_override:
                lines.append(inst.skill_override)
                continue
            x, y = inst.origin
            cdf_pairs = _device_pairs(inst.spec, inst.params)
            lines.append(
                f'_schKitCreateDevice(cv {_q(inst.spec.lib)} {_q(inst.spec.cell)} '
                f'{_q(inst.name)} {number(x)} {number(y)} {_q(inst.orient)} {_cdf_pairs_skill(cdf_pairs)})'
            )
            # CDF callbacks can select a different submaster with moved or renamed pins.
            lines[-1] = f"_schKitVerifyPlaced({lines[-1]} {self._expected_pins(inst.spec)})"

        # 3. Continuous Wires & Labels
        for index, w in enumerate(self.wires):
            label = w.label or auto_labels.get(index)
            pts_str = " ".join(_pt_skill(pt) for pt in w.points)
            lbl_expr = ""
            if label:
                lp = w.label_pos or (
                    snap_grid((w.points[0][0] + w.points[1][0]) / 2.0),
                    snap_grid((w.points[0][1] + w.points[1][1]) / 2.0),
                )
                lbl_expr = (
                    f' unless(schCreateWireLabel(cv car(skW) {_pt_skill(lp)} {_q(label)} '
                    f'{_q(w.justify)} "R0" "stick" {number(w.height)} nil) error("Wire label failed"))' 
                )
            lines.append(
                f'let((skW) skW=schCreateWire(cv "draw" "full" list({pts_str}) 0.0625 0.0625 0.0) '
                f'unless(skW error("schCreateWire failed")){lbl_expr} skW)'
            )

        # 4. Non-electrical text/drawing annotations
        for n in self.notes:
            lines.append(
                f'dbCreateLabel(cv list("text" "drawing") {_pt_skill(n.xy)} '
                f'{_q(n.text)} "lowerLeft" "R0" "stick" {number(n.height)})'
            )

        if include_helpers:
            lines.append(self._check_skill())
        return "\n".join(lines)

    def emit_standalone_il(
        self,
        lib: str,
        cell: Optional[str] = None,
        view: str = "schematic",
        annotator: Any = None,
        check_and_save: bool = True,
        backup_view: Optional[str] = None,
    ) -> str:
        """Emit a self-contained `.il` SKILL file executable directly in Virtuoso CIW via `load("...")`.

        Works with zero `virtuoso-bridge-lite` dependency. Refuses to overwrite a cellview that is
        currently open for editing in Virtuoso; if `backup_view` is given and the target already
        exists, copies it safely to `backup_view` first.
        """
        target_cell = self.cell_name if cell is None else cell
        if not self.instances and not self.wires and not self.ports:
            raise ValueError("Cannot export an empty schematic")
        body = self.emit_skill(include_helpers=False)
        ann_body = annotator.emit_skill() if annotator is not None else ""
        backup_block = write_guard(lib, target_cell, view, backup_view)
        check_block = self._check_skill() if check_and_save else ""
        check_block += '\n    unless(dbSave(cv) error("dbSave failed"))'
        indented_body = "\n".join("    " + ln for ln in body.splitlines() if ln.strip())
        indented_ann = "\n".join("    " + ln for ln in ann_body.splitlines() if ln.strip())
        return (
            f"; Auto-generated by Nice-sch (sch_kit) - load directly in Virtuoso CIW\n"
            f"{self._helpers()}\n\n"
            f"{self._master_checks()}\n"
            f"let((lib cell view cv)\n"
            f"  lib = {_q(lib)}\n"
            f"  cell = {_q(target_cell)}\n"
            f"  view = {_q(view)}\n"
            f"  when(dbFindOpenCellViewByName(lib cell view)\n"
            f"    error(\"Close open cellview %s/%s/%s before running standalone Nice-sch script\" lib cell view))"
            f"{backup_block}\n"
            f"  cv = dbOpenCellViewByType(lib cell view \"schematic\" \"w\")\n"
            f"  unless(cv error(\"Cannot open %s/%s/%s for write\" lib cell view))\n"
            f"  unwindProtect(\n"
            f"    progn(\n"
            f"{indented_body}\n"
            + (f"{indented_ann}\n" if indented_ann else "")
            + f"{check_block}\n"
            f"    )\n"
            f"    dbClose(cv)\n"
            f"  )\n"
            f")\n"
        )
