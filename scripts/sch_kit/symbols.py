"""Industry-Standard Graphic Symbol Builder & Validator for Cadence Virtuoso OA (`sch_kit.symbols`).

Eliminates blanket bare-rectangle symbols by providing pure-Python, zero-dependency Cadence SKILL
generators for recognizable IEEE / Analog IC graphic symbols:
  - IEEE Logic Gates   : INV/BUF triangles (+ bubble), AND/NAND D-shapes, OR/NOR curved shields,
                         mini composite AOI/OAI gates, Schmitt + hysteresis loop, DFF with clock
                         chevron `>`, SR latch with `QB` bubble.
  - Analog Triangles   : OpAmp / OTA / Comparator / Differential stage with explicit `+`/`-` signs.
  - Switches           : Vertical blade switch and zero-box IEEE bowtie transmission gate (+ bubble).
  - Mixed-Signal Icons : Voltage-domain chevron level shifter, split HV/LV shifter, waveform icons
                         (delay, rising/falling edge, clock), trapezoid MAX/MIN/MUX selector, and
                         current-source / diode-clamp / non-overlap / driver / threshold blocks.
  - Balanced Blocks    : Multi-pin subsystem / digital / top-level blocks enforcing `H/W <= max_hw`,
                         Top=Power / Bottom=Ground / Left=In / Right=Out, and exact pin-Y overrides
                         for 1:1 straight parallel inter-block buses.

Every generated `SymbolDrawing`:
  - Snaps all pins onto exact Virtuoso grid (default 0.125 in);
  - Enforces pure ASCII stick labels (IC617 safe);
  - Creates native semantic labels (`pin/label normalLabel`, `instance/label NLPLabel`,
    `device/label NLPLabel`), exactly one `instance/drawing` selection box, and both
    `cv~>portOrder` (simulator CDF termOrder is independent);
  - Exports a ready-to-register `SymbolSpec` via `.to_symbol_spec(lib)` so parent schematics wire
    to exact pin coordinates with zero guesswork;
  - Supports BOTH `virtuoso-bridge-lite` (`.emit_skill()`) and zero-bridge CIW `load()`
    (`.emit_standalone_il(lib)`).
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Set, Tuple

from .pins import BBox, Point, SymbolSpec, infer_departures
from .teaching import assert_stick_ascii
from .skill_io import balanced, name as oa_name, quote as _q, write_guard

SYM_GRID = 0.125


def _r(v: float) -> float:
    if not math.isfinite(v):
        raise ValueError("Non-finite symbol coordinate")
    return round(float(v), 6)


def snap_sym_grid(v: float, grid: float = SYM_GRID) -> float:
    return round(round(float(v) / grid) * grid, 4)


def _x_at_y(points: Sequence[Point], y: float) -> float:
    # Intersect the actual polyline, not the unsampled ideal curve.
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        if ay != by and min(ay, by) <= y <= max(ay, by):
            return _r(ax + (bx-ax)*(y-ay)/(by-ay))
    raise ValueError(f"No outline at y={y}")


def _bounds(a: Point, b: Point) -> BBox:
    return (min(a[0],b[0]), min(a[1],b[1]), max(a[0],b[0]), max(a[1],b[1]))


def _overlap(a: BBox, b: BBox) -> bool:
    return a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]


def _label_box(text, x, y, just, h):
    w = len(text) * 0.94 * h
    x -= 0 if just.endswith("Left") else w if just.endswith("Right") else w / 2
    y -= 0 if just.startswith("lower") else h if just.startswith("upper") else h / 2
    return (x, y, x + w, y + h)


class _PinCommand(str):
    """A SKILL statement with its source geometry for preflight."""
    pin: str
    direction: str
    points: Tuple[Point, ...]
    label_box: BBox


class _TextCommand(str):
    text: str
    label_box: BBox


def _pt_list_skill(pts: Iterable[Point]) -> str:
    return "list(" + " ".join(f"list({_r(x):.12g} {_r(y):.12g})" for x, y in pts) + ")"


# ---------------------------------------------------------------------------
# Pure Cadence SKILL symbol primitive builders (zero external dependencies)
# ---------------------------------------------------------------------------

def arc_pts(cx: float, cy: float, rx: float, ry: float, deg0: float, deg1: float, n: int = 20) -> List[Point]:
    return [
        (_r(cx + rx * math.cos(math.radians(deg0 + (deg1 - deg0) * i / n))),
         _r(cy + ry * math.sin(math.radians(deg0 + (deg1 - deg0) * i / n))))
        for i in range(n + 1)
    ]


def qbez_pts(p0: Point, p1: Point, p2: Point, n: int = 16) -> List[Point]:
    pts: List[Point] = []
    for i in range(n + 1):
        t = i / n
        u = 1.0 - t
        x = u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0]
        y = u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]
        pts.append((_r(x), _r(y)))
    return pts


def sym_line(pts: Iterable[Point], layer: str = "device", purpose: str = "drawing") -> str:
    return f'dbCreateLine(cv list({_q(layer)} {_q(purpose)}) {_pt_list_skill(pts)})'


def sym_poly(pts: Iterable[Point], layer: str = "device", purpose: str = "drawing") -> str:
    return f'dbCreatePolygon(cv list({_q(layer)} {_q(purpose)}) {_pt_list_skill(pts)})'


def sym_rect(x0: float, y0: float, x1: float, y1: float, layer: str = "device", purpose: str = "drawing") -> str:
    return f'dbCreateRect(cv list({_q(layer)} {_q(purpose)}) list(list({_r(x0):.12g} {_r(y0):.12g}) list({_r(x1):.12g} {_r(y1):.12g})))'


def sym_circle(cx: float, cy: float, r: float, layer: str = "device", purpose: str = "drawing") -> str:
    return (
        f'dbCreateEllipse(cv list({_q(layer)} {_q(purpose)}) '
        f'list(list({_r(cx - r):.12g} {_r(cy - r):.12g}) list({_r(cx + r):.12g} {_r(cy + r):.12g})))'
    )


def sym_label(
    text: str,
    x: float,
    y: float,
    just: str = "centerCenter",
    h: float = 0.12,
    layer: str = "annotate",
    purpose: str = "drawing4",
    rot: str = "R0",
) -> str:
    assert_stick_ascii(text)
    stmt = _TextCommand(
        f'dbCreateLabel(cv list({_q(layer)} {_q(purpose)}) list({_r(x):.12g} {_r(y):.12g}) '
        f'{_q(text)} {_q(just)} {_q(rot)} "stick" {_r(h):.12g})'
    )
    stmt.text = text
    stmt.label_box = _label_box(text, x, y, just, h)
    return stmt


def sym_selection_box(x0: float, y0: float, x1: float, y1: float) -> str:
    return (
        f'unless(dbCreateRect(cv list("instance" "drawing") '
        f'list(list({_r(x0):.12g} {_r(y0):.12g}) list({_r(x1):.12g} {_r(y1):.12g}))) '
        f'error("selection box not created"))'
    )


def sym_instance_label(
    x: float,
    y: float,
    text: str = "[@instanceName]",
    just: str = "lowerLeft",
    rot: str = "R0",
    font: str = "stick",
    h: float = 0.105,
) -> str:
    assert_stick_ascii(text)
    return (
        f'unless(schCreateSymbolLabel(cv \'({_r(x):.4f} {_r(y):.4f}) "instance label" '
        f'{_q(text)} {_q(just)} {_q(rot)} {_q(font)} {_r(h):.12g} "NLPLabel") '
        f'error("semantic label not created: instance label"))'
    )


def sym_logical_label(
    x: float,
    y: float,
    text: str = "[@partName]",
    just: str = "upperRight",
    rot: str = "R0",
    font: str = "stick",
    h: float = 0.085,
) -> str:
    assert_stick_ascii(text)
    # Product 6.1 names this choice "device label". Some editors accept the alternate
    # "logical label". Only retry when no label was created, then verify its layer.
    point = f"list({_r(x):.12g} {_r(y):.12g})"
    args = f'{_q(text)} {_q(just)} {_q(rot)} {_q(font)} {_r(h):.12g} "NLPLabel"'
    return (
        f'let((skLabel) skLabel = car(errset(schCreateSymbolLabel(cv {point} "device label" {args}) nil)) '
        f'unless(skLabel skLabel = schCreateSymbolLabel(cv {point} "logical label" {args})) '
        f'unless(skLabel && skLabel~>layerName == "device" && skLabel~>purpose == "label" '
        f'&& skLabel~>labelType == "NLPLabel" error("Missing device NLPLabel")) skLabel)'
    )


def sym_pin(
    name: str,
    px: float,
    py: float,
    direction: str = "inputOutput",
    lead_to: Optional[Point] = None,
    lx: Optional[float] = None,
    ly: Optional[float] = None,
    just: str = "centerLeft",
    h: float = 0.095,
    rot: str = "R0",
    half_size: float = 0.03125,
    via: Sequence[Point] = (),
) -> List[str]:
    assert_stick_ascii(name)
    qn = oa_name(name)
    qd = _q(direction)
    x0, y0, x1, y1 = _r(px - half_size), _r(py - half_size), _r(px + half_size), _r(py + half_size)
    label_x = _r(px if lx is None else lx)
    label_y = _r(py if ly is None else ly)
    pin_cmd = (
        f'let((rbExistingTerm rbNet rbTerm rbRect rbPin rbLabel) '
        f'rbExistingTerm = car(setof(x cv~>terminals x~>name == {qn})) '
        f'when(rbExistingTerm error("terminal already exists: %s" {qn})) '
        f'rbNet = dbFindNetByName(cv {qn}) unless(rbNet rbNet = dbCreateNet(cv {qn})) unless(rbNet error("Net creation failed")) '
        f'rbTerm = dbCreateTerm(rbNet {qn} {qd}) unless(rbTerm error("Term creation failed")) '
        f'rbRect = dbCreateRect(cv list("pin" "drawing") list(list({x0:.12g} {y0:.12g}) list({x1:.12g} {y1:.12g}))) '
        f'unless(rbRect error("Pin figure failed")) rbPin = dbCreatePin(rbNet rbRect {qn} rbTerm) unless(rbPin error("Pin creation failed")) '
        f'rbLabel = schCreateSymbolLabel(cv \'({label_x:.4f} {label_y:.4f}) "pin name" {qn} '
        f'{_q(just)} {_q(rot)} "stick" {_r(h):.12g} "normalLabel") '
        f'unless(rbLabel error("semantic label not created: pin name")) '
        f'rbPin)'
    )
    cmd = _PinCommand(pin_cmd)
    cmd.pin, cmd.direction = name, direction
    cmd.points = ((px, py), *via, lead_to) if lead_to is not None else ((px,py),)
    cmd.label_box = _label_box(name, label_x, label_y, just, h)
    cmds = [cmd]
    if lead_to is not None and (abs(lead_to[0] - px) > 1e-5 or abs(lead_to[1] - py) > 1e-5):
        cmds.append(sym_line(cmd.points))
    return cmds


def sym_port_order(order: Sequence[str]) -> List[str]:
    items = " ".join(_q(k) for k in order)
    return [
        f'cv~>portOrder = list({items})',
        f'unless(equal(cv~>portOrder list({items})) error("portOrder write failed"))',
    ]


def _plus_minus(cx: float, y_plus: float, y_minus: float, sz: float = 0.10) -> List[str]:
    return [
        sym_line([(cx - sz, y_plus), (cx + sz, y_plus)]),
        sym_line([(cx, y_plus - sz), (cx, y_plus + sz)]),
        sym_line([(cx - sz, y_minus), (cx + sz, y_minus)]),
    ]


def _mini_and(x0: float, x1: float, yc: float, hh: float) -> List[str]:
    x_arc = x1 - hh
    arc = arc_pts(x_arc, yc, hh, hh, -90, 90, 14)
    pts = [(x0, yc + hh), (x_arc, yc + hh)] + list(reversed(arc)) + [(x0, yc - hh), (x0, yc + hh)]
    return [sym_line(pts)]


def _mini_or(x0: float, x1: float, yc: float, hh: float) -> List[str]:
    back = qbez_pts((x0, yc - hh), (x0 + (x1 - x0) * 0.30, yc), (x0, yc + hh), 10)
    top = qbez_pts((x0, yc + hh), (x0 + (x1 - x0) * 0.65, yc + hh * 0.92), (x1, yc), 10)
    bot = qbez_pts((x1, yc), (x0 + (x1 - x0) * 0.65, yc - hh * 0.92), (x0, yc - hh), 10)
    return [sym_line(back), sym_line(top), sym_line(bot)]


def _footer(
    order: Sequence[str],
    x_inst: float,
    y_inst: float,
    just_inst: str,
    x_part: float,
    y_part: float,
    just_part: str,
    sel_box: BBox,
    h_inst: float = 0.105,
    h_part: float = 0.085,
) -> List[str]:
    cmds = [
        sym_selection_box(*sel_box),
        sym_instance_label(x_inst, max(y_inst, sel_box[3] + 0.625), just=just_inst, h=h_inst),
        sym_logical_label(x_part, min(y_part, sel_box[1] - 0.625), just=just_part, h=h_part),
    ]
    cmds += sym_port_order(order)
    return cmds


# ---------------------------------------------------------------------------
# SymbolDrawing container with offline validation & dual-mode SKILL export
# ---------------------------------------------------------------------------

@dataclass
class SymbolDrawing:
    cell: str
    kind: str
    pins: Dict[str, Point]
    pin_dirs: Dict[str, str]
    port_order: List[str]
    bbox: BBox
    selection_box: BBox
    skill_cmds: List[str]
    title: str = ""
    lib: str = ""
    departures: Dict[str, Point] = field(default_factory=dict)

    max_hw: float = 2.2
    _original: tuple = field(init=False, repr=False)

    def __post_init__(self):
        self._original = self._state()

    def _state(self):
        return (tuple(self.pins.items()), tuple(self.pin_dirs.items()), tuple(self.port_order),
                tuple(self.skill_cmds), self.bbox, self.selection_box, tuple(self.departures.items()))

    def _require_valid(self):
        problems = self.validate()
        if problems:
            raise ValueError("Invalid symbol: " + " | ".join(problems[:6]))

    def height_to_width(self) -> float:
        w = max(1e-6, self.bbox[2] - self.bbox[0])
        h = max(1e-6, self.bbox[3] - self.bbox[1])
        return round(h / w, 4)

    def to_symbol_spec(self, lib: Optional[str] = None, kind: str = "subckt") -> SymbolSpec:
        """Convert this symbol drawing into a `SymbolSpec` for direct placement on `SchematicCanvas`."""
        self._require_valid()
        deps = dict(self.departures) if self.departures else infer_departures(self.pins, self.bbox)
        return SymbolSpec(
            lib=lib if lib is not None else (self.lib or "workLib"),
            cell=self.cell,
            kind=kind,
            pins={k: (_r(x), _r(y)) for k, (x, y) in self.pins.items()},
            departures=deps,
            directions=dict(self.pin_dirs),
            body_bbox=tuple(_r(v) for v in self.bbox),  # type: ignore[arg-type]
        )

    def validate(self, grid: float = SYM_GRID, max_hw: float = 2.2) -> List[str]:
        """Offline pre-flight checks: pin grid, overlaps, aspect ratio, portOrder, ASCII, SKILL balance."""
        errors: List[str] = []
        if self._original != self._state():
            errors.append("STALE_GEOMETRY rebuild symbol after changing port or drawing data")
        if not self.pins or set(self.pin_dirs) != set(self.pins):
            errors.append("INVALID_TERMINALS")
        if len({n.casefold() for n in self.pins}) != len(self.pins):
            errors.append("CASE_COLLISION")
        if any(d not in {"input", "output", "inputOutput"} for d in self.pin_dirs.values()):
            errors.append("INVALID_DIRECTION")
        if self.bbox[0] >= self.bbox[2] or self.bbox[1] >= self.bbox[3]:
            errors.append("INVALID_BBOX")
        pin_cmds = [c for c in self.skill_cmds if isinstance(c, _PinCommand)]
        if len(pin_cmds) != len(self.pins):
            errors.append("PIN_COUNT_MISMATCH")
        leads, labels = [], []
        for cmd in pin_cmds:
            if cmd.points[0] != self.pins.get(cmd.pin) or cmd.direction != self.pin_dirs.get(cmd.pin):
                errors.append(f"PIN_DATA_MISMATCH {cmd.pin}")
            labels.append((cmd.pin, cmd.label_box))
            for a, b in zip(cmd.points, cmd.points[1:]):
                box = _bounds(a, b)
                for other, old in leads:
                    if other != cmd.pin and _overlap(box, old):
                        errors.append(f"LEAD_CROSSING {other}/{cmd.pin}")
                leads.append((cmd.pin, box))
        for cmd in self.skill_cmds:
            if isinstance(cmd, _TextCommand):
                labels.append((cmd.text, cmd.label_box))
        for i, (text, box) in enumerate(labels):
            for other, prev in labels[:i]:
                if _overlap(box, prev):
                    errors.append(f"LABEL_OVERLAP {text}/{other}")
            for pn, lead in leads:
                if _overlap(box, lead):
                    errors.append(f"LABEL_ON_LEAD {text}/{pn}")
        seen_coords: Dict[Point, str] = {}
        for pname, (px, py) in self.pins.items():
            if abs(px - snap_sym_grid(px, grid)) > 1e-4 or abs(py - snap_sym_grid(py, grid)) > 1e-4:
                errors.append(f"PIN_OFF_GRID {self.cell}.{pname} at ({px}, {py}) not on {grid} in grid")
            key = (_r(px), _r(py))
            if key in seen_coords:
                errors.append(f"PIN_OVERLAP {self.cell}: {seen_coords[key]} and {pname} both at {key}")
            seen_coords[key] = pname

        if set(self.port_order) != set(self.pins.keys()) or len(self.port_order) != len(self.pins):
            errors.append(f"PORT_ORDER_MISMATCH {self.cell}: port_order={self.port_order} pins={list(self.pins)}")

        hw = self.height_to_width()
        max_hw = min(max_hw, self.max_hw)
        if hw > max_hw:
            errors.append(f"ASPECT_RATIO_TALL {self.cell}: H/W={hw:.2f} > {max_hw:.2f}")

        full = "\n".join(self.skill_cmds)
        try:
            assert_stick_ascii(full.replace("\n", " "))
        except ValueError as exc:
            errors.append(f"NON_ASCII_SKILL {self.cell}: {exc}")
        if not balanced(full):
            errors.append(f"UNBALANCED_PARENS {self.cell}: (={full.count('(')} )={full.count(')')}")
        if full.count('list("instance" "drawing")') != 1:
            errors.append(f"SELECTION_BOX_COUNT {self.cell}: expected exactly 1 selection box")
        if '"[@instanceName]"' not in full or '"[@partName]"' not in full:
            errors.append(f"MISSING_SEMANTIC_LABELS {self.cell}: need [@instanceName] and [@partName]")
        return errors

    def emit_skill(self) -> str:
        """Return SKILL body suitable for `with client.symbol.create(lib, cell) as sym: sym.add(...)`."""
        self._require_valid()
        return "\n".join([*self.skill_cmds, self._verify_terminals()])

    def _verify_terminals(self):
        names = " ".join(f"list({_q(n)} {_q(self.pin_dirs[n])})" for n in self.port_order)
        return (
            f'let((skTerms skTerm) skTerms = list({names}) '
            'unless(length(cv~>terminals) == length(skTerms) error("Symbol terminal count changed")) '
            'foreach(tm cv~>terminals skTerm = assoc(tm~>name skTerms) '
            'unless(skTerm && tm~>direction == cadr(skTerm) && length(tm~>pins) == 1 '
            'error("Wrong symbol terminal: %s" tm~>name))) '
            'unless(equal(schGetPinOrder(cv) cv~>portOrder) error("Effective symbol pin order differs from portOrder")) t)'
        )

    def emit_standalone_il(
        self,
        lib: str,
        cell: Optional[str] = None,
        view: str = "symbol",
        backup_view: Optional[str] = None,
    ) -> str:
        """Return a standalone `.il` SKILL file runnable directly in Virtuoso CIW via `load("...")`."""
        target_cell = self.cell if cell is None else cell
        self._require_valid()
        backup_block = write_guard(lib, target_cell, view, backup_view)
        body = "\n".join("    " + ln for ln in self.emit_skill().splitlines())
        return (
            f"; Auto-generated by Nice-sch (sch_kit.symbols) - load directly in Virtuoso CIW\n"
            f"let((lib cell view cv pinList)\n"
            f"  lib = {_q(lib)}\n"
            f"  cell = {_q(target_cell)}\n"
            f"  view = {_q(view)}\n"
            f"  when(dbFindOpenCellViewByName(lib cell view)\n"
            f"    error(\"Close open symbol %s/%s/%s before running standalone Nice-sch script\" lib cell view))"
            f"{backup_block}\n"
            f"  cv = dbOpenCellViewByType(lib cell view \"schematicSymbol\" \"w\")\n"
            f"  unless(cv error(\"Cannot open %s/%s/%s for write\" lib cell view))\n"
            f"  unwindProtect(\n"
            f"    progn(\n"
            f"{body}\n"
            f'      unless(dbSave(cv) error("Symbol save failed"))\n' 
            f"      pinList = schSymbolToPinList(lib cell view)\n"
            f"      unless(pinList error(\"schSymbolToPinList failed for %s/%s/%s\" lib cell view))\n"
            f'      unless(length(pinList->ports) == {len(self.pins)} error("Incomplete symbol port list after save"))\n'
            f"      printf(\"Nice-sch symbol saved, inspect readback: %s/%s/%s (%d pins)\\n\" lib cell view length(cv~>terminals))\n"
            f"    )\n"
            f"    dbClose(cv)\n"
            f"  )\n"
            f")\n"
        )


def _build_drawing(
    cell: str,
    kind: str,
    pts: Dict[str, Point],
    dirs: Dict[str, str],
    bbox: BBox,
    cmds: List[str],
    title: str = "",
    lib: str = "",
    port_order: Optional[Sequence[str]] = None,
) -> SymbolDrawing:
    oa_name(cell)
    raw_pins = [c.pin for c in cmds if isinstance(c, _PinCommand)]
    if len(raw_pins) != len(set(raw_pins)) or set(raw_pins) != set(pts):
        raise ValueError(f"{cell}: duplicate or missing terminal names")
    x0, y0, x1, y1 = bbox
    deps: Dict[str, Point] = {}
    for pn, (px, py) in pts.items():
        if py > y1:
            deps[pn] = (0.0, 1.0)
        elif py < y0:
            deps[pn] = (0.0, -1.0)
        elif px <= x0:
            deps[pn] = (-1.0, 0.0)
        elif px >= x1:
            deps[pn] = (1.0, 0.0)
        elif py >= y1:
            deps[pn] = (0.0, 1.0)
        else:
            deps[pn] = (0.0, -1.0)
    order = list(port_order) if port_order is not None else list(pts.keys())
    return SymbolDrawing(
        cell=cell,
        kind=kind,
        pins={k: (_r(x), _r(y)) for k, (x, y) in pts.items()},
        pin_dirs=dict(dirs),
        port_order=order,
        bbox=tuple(_r(v) for v in bbox),  # type: ignore[arg-type]
        selection_box=tuple(_r(v) for v in bbox),  # type: ignore[arg-type]
        skill_cmds=cmds,
        title=title,
        lib=lib,
        departures=deps,
    )


# ===========================================================================
# 1. IEEE STANDARD LOGIC GATES (INV/BUF, AND/NAND, OR/NOR, AOI/OAI, SCHMITT, DFF, SR)
# ===========================================================================

def make_inv_buf(
    cell: str,
    inverted: bool = True,
    in_pin: str = "A",
    out_pin: str = "Y",
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    tag: str = "",
    lib: str = "",
) -> SymbolDrawing:
    """IEEE triangle inverter (with output bubble) or buffer."""
    pts: Dict[str, Point] = {in_pin: (0.0, 0.0), out_pin: (2.5, 0.0)}
    dirs: Dict[str, str] = {in_pin: "input", out_pin: "output"}
    if vdd_pin:
        pts[vdd_pin] = (1.25, 0.625)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (1.25, -0.625)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.5, -0.5, 2.0, 0.5)
    x_tip = 1.75 if inverted else 2.0
    y_pwr = 0.5 * (x_tip - 1.25) / (x_tip - 0.5)
    cmds = [sym_poly([(0.5, 0.5), (0.5, -0.5), (x_tip, 0.0)])]
    if inverted:
        cmds.append(sym_circle(1.875, 0.0, 0.125))
    cmds += sym_pin(in_pin, 0.0, 0.0, "input", (0.5, 0.0), 0.22, 0.08, "lowerCenter", 0.09)
    cmds += sym_pin(out_pin, 2.5, 0.0, "output", (2.0, 0.0), 2.28, 0.08, "lowerCenter", 0.09)
    if vdd_pin:
        cmds += sym_pin(vdd_pin, 1.25, 0.625, "inputOutput", (1.25, y_pwr), 1.35, 0.56, "lowerLeft", 0.085)
    if vss_pin:
        cmds += sym_pin(vss_pin, 1.25, -0.625, "inputOutput", (1.25, -y_pwr), 1.35, -0.56, "upperLeft", 0.085)
    if tag:
        cmds.append(sym_label(tag, 0.92, 0.0, "centerCenter", 0.10))
    cmds += _footer(list(pts.keys()), 0.45, 0.56, "lowerLeft", 2.05, -0.56, "upperRight", bbox)
    return _build_drawing(cell, "ieee_inv" if inverted else "ieee_buf", pts, dirs, bbox, cmds, tag or ("INV" if inverted else "BUF"), lib)


def make_and_nand(
    cell: str,
    in_pins: Sequence[str] = ("A", "B"),
    out_pin: str = "Y",
    inverted: bool = True,
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    lib: str = "",
) -> SymbolDrawing:
    """IEEE D-shaped 2-, 3-, or 4-input AND / NAND gate."""
    n = len(in_pins)
    if n == 2:
        ys, hh, y_pwr = [0.25, -0.25], 0.50, 0.875
        x_pwr, x_arc = 1.125, (1.25 if inverted else 1.50)
    elif n == 3:
        ys, hh, y_pwr = [0.375, 0.0, -0.375], 0.625, 1.0
        x_pwr, x_arc = 1.0, (1.125 if inverted else 1.375)
    elif n == 4:
        ys, hh, y_pwr = [0.375, 0.125, -0.125, -0.375], 0.625, 1.0
        x_pwr, x_arc = 1.0, (1.125 if inverted else 1.375)
    else:
        raise ValueError(f"make_and_nand supports 2..4 inputs, got {n}")

    pts: Dict[str, Point] = {p: (0.0, y) for p, y in zip(in_pins, ys)}
    pts[out_pin] = (2.5, 0.0)
    dirs: Dict[str, str] = {**{p: "input" for p in in_pins}, out_pin: "output"}
    if vdd_pin:
        pts[vdd_pin] = (x_pwr, y_pwr)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (x_pwr, -y_pwr)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.5, -hh, 2.0, hh)
    arc = arc_pts(x_arc, 0.0, hh, hh, -90, 90, 22)
    outline = [(0.5, hh), (x_arc, hh)] + list(reversed(arc)) + [(0.5, -hh), (0.5, hh)]
    cmds = [sym_line(outline)]
    if inverted:
        cmds.append(sym_circle(1.875, 0.0, 0.125))
    for p, y in zip(in_pins, ys):
        cmds += sym_pin(p, 0.0, y, "input", (0.5, y), 0.22, y + 0.05, "lowerCenter", 0.085)
    cmds += sym_pin(out_pin, 2.5, 0.0, "output", (2.0, 0.0), 2.28, 0.07, "lowerCenter", 0.085)
    if vdd_pin:
        cmds += sym_pin(vdd_pin, x_pwr, y_pwr, "inputOutput", (x_pwr, hh), x_pwr + 0.12, y_pwr - 0.06, "lowerLeft", 0.085)
    if vss_pin:
        cmds += sym_pin(vss_pin, x_pwr, -y_pwr, "inputOutput", (x_pwr, -hh), x_pwr + 0.12, -y_pwr + 0.06, "upperLeft", 0.085)
    cmds += _footer(list(pts.keys()), 0.45, hh + 0.10, "lowerLeft", 2.05, -hh - 0.10, "upperRight", bbox)
    return _build_drawing(cell, "ieee_nand" if inverted else "ieee_and", pts, dirs, bbox, cmds, ("NAND" if inverted else "AND") + str(n), lib)


def make_or_nor(
    cell: str,
    in_pins: Sequence[str] = ("A", "B"),
    out_pin: str = "Y",
    inverted: bool = True,
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    lib: str = "",
) -> SymbolDrawing:
    """IEEE curved-shield 2-, 3-, or 4-input OR / NOR gate."""
    n = len(in_pins)
    if n == 2:
        ys, hh, y_pwr = [0.25, -0.25], 0.50, 0.875
    elif n == 3:
        ys, hh, y_pwr = [0.375, 0.0, -0.375], 0.625, 1.0
    elif n == 4:
        ys, hh, y_pwr = [0.375, 0.125, -0.125, -0.375], 0.625, 1.0
    else:
        raise ValueError(f"make_or_nor supports 2..4 inputs, got {n}")

    x_left, x_pwr = 0.4375, 0.875
    x_tip = 1.75 if inverted else 2.0
    p0, p1, p2 = (x_left, -hh), (x_left + 0.36, 0.0), (x_left, hh)
    pts: Dict[str, Point] = {p: (0.0, y) for p, y in zip(in_pins, ys)}
    pts[out_pin] = (2.5, 0.0)
    dirs: Dict[str, str] = {**{p: "input" for p in in_pins}, out_pin: "output"}
    if vdd_pin:
        pts[vdd_pin] = (x_pwr, y_pwr)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (x_pwr, -y_pwr)
        dirs[vss_pin] = "inputOutput"
    bbox = (x_left, -hh, 2.0, hh)
    back = qbez_pts(p0, p1, p2, 16)
    top = [(x_left, hh), (0.95, hh)] + qbez_pts((0.95, hh), (1.42 if inverted else 1.56, hh * 0.90), (x_tip, 0.0), 16)
    bot = [(x_left, -hh), (0.95, -hh)] + qbez_pts((0.95, -hh), (1.42 if inverted else 1.56, -hh * 0.90), (x_tip, 0.0), 16)
    cmds = [sym_line(back), sym_line(top), sym_line(bot)]
    if inverted:
        cmds.append(sym_circle(1.875, 0.0, 0.125))
    for p, y in zip(in_pins, ys):
        xe = _x_at_y(back, y)
        cmds += sym_pin(p, 0.0, y, "input", (xe, y), 0.20, y + 0.04, "lowerCenter", 0.08)
    cmds += sym_pin(out_pin, 2.5, 0.0, "output", (2.0, 0.0), 2.28, 0.07, "lowerCenter", 0.085)
    if vdd_pin:
        cmds += sym_pin(vdd_pin, x_pwr, y_pwr, "inputOutput", (x_pwr, hh), x_pwr + 0.12, y_pwr - 0.06, "lowerLeft", 0.085)
    if vss_pin:
        cmds += sym_pin(vss_pin, x_pwr, -y_pwr, "inputOutput", (x_pwr, -hh), x_pwr + 0.12, -y_pwr + 0.06, "upperLeft", 0.085)
    cmds += _footer(list(pts.keys()), 0.40, hh + 0.10, "lowerLeft", 2.05, -hh - 0.10, "upperRight", bbox)
    return _build_drawing(cell, "ieee_nor" if inverted else "ieee_or", pts, dirs, bbox, cmds, ("NOR" if inverted else "OR") + str(n), lib)


def make_aoi_oai(
    cell: str,
    variant: str = "AOI21",
    in_pins: Optional[Sequence[str]] = None,
    out_pin: str = "Y",
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    lib: str = "",
) -> SymbolDrawing:
    """Mini composite IEEE gate: AND->NOR (AOI) or OR->NAND (OAI) + output bubble."""
    var = variant.upper()
    if var not in ("AOI21", "OAI21", "AOI22", "OAI22", "AOI211", "OAI211"):
        raise ValueError(f"Unsupported composite variant {variant!r}")
    is_aoi = var.startswith("AOI")
    if var in ("AOI21", "OAI21"):
        default_in = ("A1", "A2", "B")
        ys, y_pwr = [0.50, 0.25, -0.375], 1.0
    elif var in ("AOI22", "OAI22"):
        default_in = ("A1", "A2", "B1", "B2")
        ys, y_pwr = [0.625, 0.375, -0.375, -0.625], 1.125
    else:
        default_in = ("A1", "A2", "B", "C")
        ys, y_pwr = [0.625, 0.375, -0.125, -0.50], 1.125
    pins_in = list(in_pins) if in_pins is not None else list(default_in)
    if len(pins_in) != len(ys):
        raise ValueError(f"{var} requires {len(ys)} inputs, got {len(pins_in)}")

    x_pwr = 1.75
    pts: Dict[str, Point] = {p: (0.0, y) for p, y in zip(pins_in, ys)}
    pts[out_pin] = (2.75, 0.0)
    dirs: Dict[str, str] = {**{p: "input" for p in pins_in}, out_pin: "output"}
    if vdd_pin:
        pts[vdd_pin] = (x_pwr, y_pwr)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (x_pwr, -y_pwr)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.375, -0.875, 2.375, 0.875)

    cmds: List[str] = []
    stage1 = _mini_and if is_aoi else _mini_or
    stage2 = _mini_or if is_aoi else _mini_and
    x1_in = 0.4375 if is_aoi else _x_at_y(qbez_pts((0.4375,-0.25),(0.64375,0),(0.4375,0.25),10),0.125)
    hh2 = 0.4375 if "211" in var else 0.375
    rear = qbez_pts((1.4375,-hh2),(1.6625,0),(1.4375,hh2),10)
    stage_in = _x_at_y(rear, 0.25 if "211" in var else 0.1875) if is_aoi else 1.4375

    if var in ("AOI21", "OAI21"):
        cmds += stage1(0.4375, 1.125, 0.375, 0.25)
        cmds += sym_pin(pins_in[0], 0.0, ys[0], "input", (x1_in, ys[0]), 0.18, ys[0] + 0.04, "lowerCenter", 0.08)
        cmds += sym_pin(pins_in[1], 0.0, ys[1], "input", (x1_in, ys[1]), 0.18, ys[1] - 0.04, "upperCenter", 0.08)
        cmds += sym_pin(pins_in[2], 0.0, ys[2], "input", (1.30, ys[2]), 0.20, ys[2] + 0.05, "lowerCenter", 0.08)
        cmds.append(sym_line([(1.125, 0.375), (1.30, 0.375), (1.30, 0.1875), (stage_in, 0.1875)]))
        cmds.append(sym_line([(1.30, ys[2]), (1.30, -0.1875), (stage_in, -0.1875)]))
        cmds += stage2(1.4375, 2.1875, 0.0, 0.375)
    elif var in ("AOI22", "OAI22"):
        cmds += stage1(0.4375, 1.125, 0.50, 0.25)
        cmds += stage1(0.4375, 1.125, -0.50, 0.25)
        for idx, (p, y) in enumerate(zip(pins_in, ys)):
            off_y = 0.04 if idx in (0, 2) else -0.04
            just = "lowerCenter" if idx in (0, 2) else "upperCenter"
            cmds += sym_pin(p, 0.0, y, "input", (x1_in, y), 0.18, y + off_y, just, 0.075)
        cmds.append(sym_line([(1.125, 0.50), (1.30, 0.50), (1.30, 0.1875), (stage_in, 0.1875)]))
        cmds.append(sym_line([(1.125, -0.50), (1.30, -0.50), (1.30, -0.1875), (stage_in, -0.1875)]))
        cmds += stage2(1.4375, 2.1875, 0.0, 0.375)
    else:
        cmds += stage1(0.4375, 1.125, 0.50, 0.25)
        cmds += sym_pin(pins_in[0], 0.0, ys[0], "input", (x1_in, ys[0]), 0.18, ys[0] + 0.04, "lowerCenter", 0.075)
        cmds += sym_pin(pins_in[1], 0.0, ys[1], "input", (x1_in, ys[1]), 0.18, ys[1] - 0.04, "upperCenter", 0.075)
        cmds += sym_pin(pins_in[2], 0.0, ys[2], "input", (1.30, ys[2]), 0.20, ys[2] + 0.04, "lowerCenter", 0.075)
        cmds += sym_pin(pins_in[3], 0.0, ys[3], "input", (1.30, ys[3]), 0.20, ys[3] - 0.04, "upperCenter", 0.075)
        x2_in = stage_in
        cmds.append(sym_line([(1.125, 0.50), (1.30, 0.50), (1.30, 0.25), (x2_in, 0.25)]))
        cmds.append(sym_line([(1.30, ys[2]), (1.30, 0.0), (_x_at_y(rear, 0) if is_aoi else x2_in, 0.0)]))
        cmds.append(sym_line([(1.30, ys[3]), (1.30, -0.25), (x2_in, -0.25)]))
        cmds += stage2(1.4375, 2.1875, 0.0, 0.4375)

    cmds.append(sym_circle(2.28125, 0.0, 0.09375))
    cmds += sym_pin(out_pin, 2.75, 0.0, "output", (2.375, 0.0), 2.56, 0.07, "lowerCenter", 0.085)
    upper = qbez_pts((1.4375,hh2),(1.925,hh2*0.92),(2.1875,0),10)
    y2_edge = _x_at_y([(y,x) for x,y in upper], x_pwr) if is_aoi else hh2
    if vdd_pin:
        cmds += sym_pin(vdd_pin, x_pwr, y_pwr, "inputOutput", (x_pwr, y2_edge), x_pwr + 0.12, y_pwr - 0.08, "lowerLeft", 0.08)
    if vss_pin:
        cmds += sym_pin(vss_pin, x_pwr, -y_pwr, "inputOutput", (x_pwr, -y2_edge), x_pwr + 0.12, -y_pwr + 0.08, "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), 0.38, y_pwr - 0.15, "lowerLeft", 2.40, -y_pwr + 0.15, "upperRight", bbox, 0.10, 0.08)
    return _build_drawing(cell, "ieee_composite", pts, dirs, bbox, cmds, var, lib)


def make_schmitt(
    cell: str,
    inverted: bool = True,
    in_pin: str = "A",
    out_pin: str = "Y",
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    tag: str = "",
    lib: str = "",
) -> SymbolDrawing:
    """IEEE triangle Schmitt trigger with hysteresis loop (+ optional output bubble)."""
    pts: Dict[str, Point] = {in_pin: (0.0, 0.0), out_pin: (2.5, 0.0)}
    dirs: Dict[str, str] = {in_pin: "input", out_pin: "output"}
    if vdd_pin:
        pts[vdd_pin] = (1.125, 0.75)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (1.125, -0.75)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.4375, -0.5625, 2.0, 0.5625)
    x_tip = 1.75 if inverted else 2.0
    y_pwr = 0.5625 * (x_tip - 1.125) / (x_tip - 0.4375)
    cmds = [sym_poly([(0.4375, 0.5625), (0.4375, -0.5625), (x_tip, 0.0)])]
    if inverted:
        cmds.append(sym_circle(1.875, 0.0, 0.125))
    cmds.append(sym_line([(0.60, -0.18), (0.96, -0.18), (1.06, 0.18), (1.24, 0.18)]))
    cmds.append(sym_line([(1.24, 0.18), (0.88, 0.18), (0.78, -0.18), (0.60, -0.18)]))
    cmds += sym_pin(in_pin, 0.0, 0.0, "input", (0.4375, 0.0), 0.20, 0.07, "lowerCenter", 0.085)
    cmds += sym_pin(out_pin, 2.5, 0.0, "output", (2.0, 0.0), 2.26, 0.07, "lowerCenter", 0.085)
    if vdd_pin:
        cmds += sym_pin(vdd_pin, 1.125, 0.75, "inputOutput", (1.125, y_pwr), 1.24, 0.66, "lowerLeft", 0.08)
    if vss_pin:
        cmds += sym_pin(vss_pin, 1.125, -0.75, "inputOutput", (1.125, -y_pwr), 1.24, -0.66, "upperLeft", 0.08)
    if tag:
        cmds.append(sym_label(tag, 0.45, -0.68, "upperLeft", 0.08))
    cmds += _footer(list(pts.keys()), 0.42, 0.62, "lowerLeft", 2.05, -0.62, "upperRight", bbox, 0.10, 0.085)
    return _build_drawing(cell, "ieee_schmitt", pts, dirs, bbox, cmds, "SCHMITT" + ("_N" if inverted else ""), lib)


def make_dff(
    cell: str,
    d_pin: str = "D",
    clk_pin: str = "CK",
    q_pin: str = "Q",
    qn_pin: Optional[str] = None,
    rst_pin: Optional[str] = None,
    set_pin: Optional[str] = None,
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    badge: str = "DFF",
    lib: str = "",
) -> SymbolDrawing:
    """IEEE D Flip-Flop with dynamic clock chevron `>`, optional `QN` bubble, and optional async `SET`/`RST`."""
    x_l, x_r = 0.375, 2.125
    y_bot, y_top = -0.75, 0.75
    w = 2.625 if qn_pin else 2.5
    pts: Dict[str, Point] = {d_pin: (0.0, 0.375), clk_pin: (0.0, -0.375), q_pin: (w, 0.375)}
    dirs: Dict[str, str] = {d_pin: "input", clk_pin: "input", q_pin: "output"}
    if qn_pin:
        pts[qn_pin] = (w, -0.375)
        dirs[qn_pin] = "output"
    if set_pin:
        pts[set_pin] = (0.875, 1.0)
        dirs[set_pin] = "input"
    if vdd_pin:
        pts[vdd_pin] = (1.625 if set_pin else 1.25, 1.0)
        dirs[vdd_pin] = "inputOutput"
    if rst_pin:
        pts[rst_pin] = (0.875, -1.0)
        dirs[rst_pin] = "input"
    if vss_pin:
        pts[vss_pin] = (1.625 if rst_pin else 1.25, -1.0)
        dirs[vss_pin] = "inputOutput"
    bbox = (x_l, y_bot, x_r, y_top)

    cmds = [
        sym_rect(*bbox),
        sym_line([(x_l, -0.25), (x_l + 0.225, -0.375), (x_l, -0.50)]),
        sym_label(badge, (x_l + x_r) / 2.0, 0.0, "centerCenter", 0.14),
    ]
    cmds += sym_pin(d_pin, 0.0, 0.375, "input", (x_l, 0.375), x_l + 0.10, 0.375, "centerLeft", 0.10)
    cmds += sym_pin(clk_pin, 0.0, -0.375, "input", (x_l, -0.375), x_l + 0.28, -0.375, "centerLeft", 0.095)
    cmds += sym_pin(q_pin, w, 0.375, "output", (x_r, 0.375), x_r - 0.10, 0.375, "centerRight", 0.10)
    if qn_pin:
        cmds.append(sym_circle(x_r + 0.125, -0.375, 0.125))
        cmds += sym_pin(qn_pin, w, -0.375, "output", (x_r + 0.25, -0.375), x_r - 0.10, -0.375, "centerRight", 0.10)
    if set_pin:
        sx = pts[set_pin][0]
        cmds += sym_pin(set_pin, sx, 1.0, "input", (sx, y_top), sx - 0.08, 0.88, "lowerRight", 0.08)
    if vdd_pin:
        vx = pts[vdd_pin][0]
        cmds += sym_pin(vdd_pin, vx, 1.0, "inputOutput", (vx, y_top), vx + 0.10, 0.88, "lowerLeft", 0.085)
    if rst_pin:
        rx = pts[rst_pin][0]
        cmds += sym_pin(rst_pin, rx, -1.0, "input", (rx, y_bot), rx - 0.08, -0.88, "upperRight", 0.08)
    if vss_pin:
        gx = pts[vss_pin][0]
        cmds += sym_pin(vss_pin, gx, -1.0, "inputOutput", (gx, y_bot), gx + 0.10, -0.88, "upperLeft", 0.085)
    if qn_pin:
        bbox = (x_l, y_bot, x_r + 0.25, y_top)
    cmds += _footer(list(pts.keys()), x_l, y_top + 0.07, "lowerLeft", x_r, y_bot - 0.07, "upperRight", bbox)
    return _build_drawing(cell, "ieee_dff", pts, dirs, bbox, cmds, badge, lib)


def make_sr_latch(
    cell: str,
    s_pin: str = "S",
    r_pin: str = "R",
    q_pin: str = "Q",
    qb_pin: Optional[str] = "QB",
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    note: str = "R>S",
    lib: str = "",
) -> SymbolDrawing:
    """SR Latch with optional `QB` inversion bubble."""
    pts: Dict[str, Point] = {s_pin: (0.0, 0.375), r_pin: (0.0, -0.375), q_pin: (2.5, 0.375)}
    dirs: Dict[str, str] = {s_pin: "input", r_pin: "input", q_pin: "output"}
    if qb_pin:
        pts[qb_pin] = (2.5, -0.375)
        dirs[qb_pin] = "output"
    if vdd_pin:
        pts[vdd_pin] = (1.125, 1.0)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (1.125, -1.0)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.375, -0.75, 2.0, 0.75)

    cmds = [sym_rect(*bbox), sym_label("SR", 1.18, 0.10, "centerCenter", 0.15)]
    if note:
        cmds.append(sym_label(note, 1.18, -0.14, "centerCenter", 0.095, "text", "drawing"))
    cmds += sym_pin(s_pin, 0.0, 0.375, "input", (0.375, 0.375), 0.48, 0.375, "centerLeft", 0.10)
    cmds += sym_pin(r_pin, 0.0, -0.375, "input", (0.375, -0.375), 0.48, -0.375, "centerLeft", 0.10)
    cmds += sym_pin(q_pin, 2.5, 0.375, "output", (2.0, 0.375), 1.90, 0.375, "centerRight", 0.10)
    if qb_pin:
        cmds.append(sym_circle(2.125, -0.375, 0.125))
        cmds += sym_pin(qb_pin, 2.5, -0.375, "output", (2.25, -0.375), 1.90, -0.375, "centerRight", 0.10)
    if vdd_pin:
        cmds += sym_pin(vdd_pin, 1.125, 1.0, "inputOutput", (1.125, 0.75), 1.24, 0.88, "lowerLeft", 0.085)
    if vss_pin:
        cmds += sym_pin(vss_pin, 1.125, -1.0, "inputOutput", (1.125, -0.75), 1.24, -0.88, "upperLeft", 0.085)
    if qb_pin:
        bbox = (0.375, -0.75, 2.25, 0.75)
    cmds += _footer(list(pts.keys()), 0.375, 0.82, "lowerLeft", 2.0, -0.82, "upperRight", bbox)
    return _build_drawing(cell, "ieee_sr", pts, dirs, bbox, cmds, "SR LATCH", lib)


# ===========================================================================
# 2. TRIANGLE OPAMPS, OTAS, COMPARATORS & DIFFERENTIAL STAGES
# ===========================================================================

def make_triangle_amp(
    cell: str,
    inp: str = "VINP",
    inn: str = "VINN",
    out_pins: Sequence[Tuple[str, float]] = (("VOUT", 0.0),),
    top_pins: Sequence[Tuple[str, str, float]] = (("VDD", "inputOutput", 1.5),),
    bot_pins: Sequence[Tuple[str, str, float]] = (("VSS", "inputOutput", 1.5),),
    badge: str = "AMP",
    width: float = 3.5,
    half_h: float = 1.0,
    inp_dir: str = "input",
    lib: str = "",
) -> SymbolDrawing:
    """Standard analog triangle OpAmp / OTA / Comparator with explicit `+`/`-` signs."""
    x_l = 0.50
    if width < 2.5 or half_h < 0.75 or not out_pins or any(abs(y) >= half_h for _,y in out_pins):
        raise ValueError("Triangle dimensions and output positions must leave room for leads")
    x_tip = snap_sym_grid(width - 0.625)
    y_in = 0.50 if len(out_pins) == 1 else 0.375
    y_top_pin = snap_sym_grid(half_h + 0.125)
    y_bot_pin = -y_top_pin
    pts: Dict[str, Point] = {inp: (0.0, y_in), inn: (0.0, -y_in)}
    dirs: Dict[str, str] = {inp: inp_dir, inn: inp_dir}
    for opn, oy in out_pins:
        pts[opn] = (width, snap_sym_grid(oy))
        dirs[opn] = "output"
    for tpn, tdir, tx in top_pins:
        pts[tpn] = (snap_sym_grid(tx), y_top_pin)
        dirs[tpn] = tdir
    for bpn, bdir, bx in bot_pins:
        pts[bpn] = (snap_sym_grid(bx), y_bot_pin)
        dirs[bpn] = bdir
    bbox = (x_l, -half_h, x_tip, half_h)

    def _edge_y(x: float) -> float:
        return half_h * max(0.0, (x_tip - x) / (x_tip - x_l))

    def _edge_x(y: float) -> float:
        return x_tip - (x_tip - x_l) * abs(y) / half_h

    cmds = [sym_poly([(x_l, half_h), (x_l, -half_h), (x_tip, 0.0)])]
    cmds += _plus_minus(x_l + 0.22, y_in, -y_in, 0.10)
    cmds.append(sym_label(badge, x_l + (x_tip - x_l) * 0.42, 0.0, "centerCenter", 0.13))
    cmds += sym_pin(inp, 0.0, y_in, inp_dir, (x_l, y_in), 0.22, y_in + 0.06, "lowerCenter", 0.09)
    cmds += sym_pin(inn, 0.0, -y_in, inp_dir, (x_l, -y_in), 0.22, -y_in - 0.06, "upperCenter", 0.09)
    for opn, oy in out_pins:
        oys = snap_sym_grid(oy)
        xe = x_tip if abs(oys) < 1e-6 else _edge_x(oys)
        cmds += sym_pin(
            opn, width, oys, "output", (xe, oys), width - 0.22,
            oys + (0.07 if oys >= 0 else -0.07),
            "lowerCenter" if oys >= 0 else "upperCenter", 0.09,
        )
    for side, rows in ((1, top_pins), (-1, bot_pins)):
        for pn, direction, raw_x in rows:
            x, y = pts[pn]
            if not x_l <= x < x_tip:
                raise ValueError(f"{pn}: pin must lie over the triangle")
            # Keep the requested terminal coordinate. Dogleg before reaching output leads.
            limit = min((_edge_x(pts[key][1]) for key, _ in out_pins if side * pts[key][1] > 0),
                        default=x_tip + 0.125)
            end_x = min(x, limit - 0.125)
            if end_x < x_l:
                raise ValueError("Output too close to corner; increase triangle height")
            via = [(x, side * half_h), (end_x, side * half_h)] if end_x != x else []
            cmds += sym_pin(pn, x, y, direction, (end_x, side * _edge_y(end_x)), x + 0.08, y - side * 0.04,
                            "lowerLeft" if side > 0 else "upperLeft", 0.08, via=via)
    cmds += _footer(list(pts.keys()), x_l, half_h + 0.16, "lowerLeft", x_tip, -half_h - 0.16, "upperRight", bbox, 0.11, 0.09)
    return _build_drawing(cell, "analog_triangle_amp", pts, dirs, bbox, cmds, badge, lib)


# ===========================================================================
# 3. ANALOG / POWER SWITCHES & TRANSMISSION GATES
# ===========================================================================

def make_switch_blade(
    cell: str,
    top_pin: str = "A",
    bot_pin: str = "B",
    ctrl_pin: str = "CTRL",
    right_pin: Optional[str] = None,
    badge: str = "SW",
    lib: str = "",
) -> SymbolDrawing:
    """Vertical blade power/analog switch with contact circles and gate actuator bar."""
    pts: Dict[str, Point] = {top_pin: (1.25, 1.0), bot_pin: (1.25, -1.0), ctrl_pin: (0.0, 0.0)}
    dirs: Dict[str, str] = {top_pin: "inputOutput", bot_pin: "inputOutput", ctrl_pin: "input"}
    if right_pin:
        pts[right_pin] = (2.5, 0.375)
        dirs[right_pin] = "inputOutput"
    bbox = (0.5, -0.625, 2.0, 0.625)

    cmds = [
        sym_circle(1.25, 0.4375, 0.0625),
        sym_circle(1.25, -0.4375, 0.0625),
        sym_line([(1.25, -0.375), (1.625, 0.375)]),
        sym_line([(0.625, 0.0), (1.42, 0.0)]),
        sym_line([(1.42, -0.15), (1.42, 0.15)]),
        sym_circle(1.25, 0.0, 0.625),
        sym_label(badge, 0.90, -0.30, "centerRight", 0.09),
    ]
    cmds += sym_pin(top_pin, 1.25, 1.0, "inputOutput", (1.25, 0.50), 1.375, 0.85, "lowerLeft", 0.095)
    cmds += sym_pin(bot_pin, 1.25, -1.0, "inputOutput", (1.25, -0.50), 1.375, -0.85, "upperLeft", 0.095)
    cmds += sym_pin(ctrl_pin, 0.0, 0.0, "input", (0.625, 0.0), 0.25, 0.08, "lowerCenter", 0.095)
    if right_pin:
        cmds += sym_pin(right_pin, 2.5, 0.375, "inputOutput", (1.75, 0.375), 2.25, 0.45, "lowerCenter", 0.085)
    cmds += _footer(list(pts.keys()), 0.45, 0.72, "lowerLeft", 2.05, -0.72, "upperRight", bbox)
    return _build_drawing(cell, "switch_blade", pts, dirs, bbox, cmds, badge, lib)


def make_switch_tgate(
    cell: str,
    a_pin: str = "A",
    b_pin: str = "B",
    top_pins: Sequence[Tuple[str, str, float]] = (("EN", "input", 1.625),),
    bot_pins: Sequence[Tuple[str, str, float]] = (("ENB", "input", 1.625),),
    bubble_pins: Iterable[str] = ("ENB",),
    badge: str = "TG",
    lib: str = "",
) -> SymbolDrawing:
    """Zero-rectangle IEEE bowtie transmission-gate switch (`A` left <-> `B` right)."""
    w = 3.25
    xl, xm, xr, hh = 0.625, 1.625, 2.625, 0.50
    y_top, y_bot = 1.0, -1.0
    bub_set: Set[str] = set(bubble_pins)
    pts: Dict[str, Point] = {a_pin: (0.0, 0.0), b_pin: (w, 0.0)}
    dirs: Dict[str, str] = {a_pin: "inputOutput", b_pin: "inputOutput"}
    for pn, dr, px in top_pins:
        pts[pn] = (snap_sym_grid(px), y_top)
        dirs[pn] = dr
    for pn, dr, px in bot_pins:
        pts[pn] = (snap_sym_grid(px), y_bot)
        dirs[pn] = dr
    bbox = (xl, -hh, xr, hh)

    def _bowtie_y(x: float) -> float:
        return hh * min(1.0, abs(x - xm) / (xm - xl))

    cmds = [
        sym_poly([(xl, hh), (xl, -hh), (xm, 0.0)]),
        sym_poly([(xr, hh), (xr, -hh), (xm, 0.0)]),
        sym_label(badge, xl + 0.26, hh + 0.14, "lowerCenter", 0.10),
    ]
    cmds += sym_pin(a_pin, 0.0, 0.0, "inputOutput", (xl, 0.0), 0.25, 0.07, "lowerCenter", 0.10)
    cmds += sym_pin(b_pin, w, 0.0, "inputOutput", (xr, 0.0), w - 0.25, 0.07, "lowerCenter", 0.10)
    for side, rows in ((1, top_pins), (-1, bot_pins)):
        for pn, dr, _ in rows:
            px, py = pts[pn]
            if not xl <= px <= xr:
                raise ValueError(f"{pn} outside transmission gate")
            ye = side * _bowtie_y(px)
            if pn in bub_set:
                cmds.append(sym_circle(px, ye + side*0.10, 0.10))
                ye += side*0.20
            cmds += sym_pin(pn, px, py, dr, (px, ye), px + 0.08, py - side*0.10,
                            "lowerLeft" if side > 0 else "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), 0.35, 0.65, "lowerLeft", w - 0.35, -0.65, "upperRight", bbox, 0.10, 0.085)
    return _build_drawing(cell, "switch_bowtie", pts, dirs, bbox, cmds, badge, lib)


# ===========================================================================
# 4. LEVEL SHIFTERS, WAVEFORM ICONS, SELECTORS & ANALOG FUNCTIONAL BLOCKS
# ===========================================================================

def make_level_shifter(
    cell: str,
    in_pin: str = "IN",
    out_pin: str = "OUT",
    step_up: bool = True,
    vdd_lo: Optional[str] = "VDDL",
    vdd_hi: Optional[str] = "VDDH",
    vss_pin: Optional[str] = "VSS",
    badge: Optional[str] = None,
    lib: str = "",
) -> SymbolDrawing:
    """Directional chevron level shifter with internal voltage-step icon."""
    pts: Dict[str, Point] = {in_pin: (0.0, 0.0), out_pin: (2.75, 0.0)}
    dirs: Dict[str, str] = {in_pin: "input", out_pin: "output"}
    top_list = [p for p in (vdd_lo, vdd_hi) if p]
    if len(top_list) == 2:
        pts[top_list[0]] = (0.875, 0.875)
        pts[top_list[1]] = (1.625, 0.875)
        dirs[top_list[0]] = dirs[top_list[1]] = "inputOutput"
    elif len(top_list) == 1:
        pts[top_list[0]] = (1.25, 0.875)
        dirs[top_list[0]] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (1.25, -0.875)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.375, -0.50, 2.375, 0.50)
    tag = badge or ("UP" if step_up else "DN")

    cmds = [sym_poly([(0.375, 0.50), (1.875, 0.50), (2.375, 0.0), (1.875, -0.50), (0.375, -0.50)])]
    if step_up:
        cmds.append(sym_line([(0.65, -0.18), (1.05, -0.18), (1.05, 0.22), (1.60, 0.22)]))
        cmds.append(sym_label(tag, 1.15, -0.35, "centerCenter", 0.085))
    else:
        cmds.append(sym_line([(0.65, 0.22), (1.05, 0.22), (1.05, -0.18), (1.60, -0.18)]))
        cmds.append(sym_label(tag, 1.15, 0.34, "centerCenter", 0.085))
    cmds += sym_pin(in_pin, 0.0, 0.0, "input", (0.375, 0.0), 0.18, 0.07, "lowerCenter", 0.08)
    cmds += sym_pin(out_pin, 2.75, 0.0, "output", (2.375, 0.0), 2.55, 0.07, "lowerCenter", 0.08)
    if len(top_list) == 2:
        cmds += sym_pin(top_list[0], 0.875, 0.875, "inputOutput", (0.875, 0.50), 0.78, 0.75, "lowerRight", 0.075)
        cmds += sym_pin(top_list[1], 1.625, 0.875, "inputOutput", (1.625, 0.50), 1.72, 0.75, "lowerLeft", 0.075)
    elif len(top_list) == 1:
        cmds += sym_pin(top_list[0], 1.25, 0.875, "inputOutput", (1.25, 0.50), 1.35, 0.75, "lowerLeft", 0.08)
    if vss_pin:
        cmds += sym_pin(vss_pin, 1.25, -0.875, "inputOutput", (1.25, -0.50), 1.35, -0.75, "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), 0.375, 0.56, "lowerLeft", 2.375, -0.56, "upperRight", bbox, 0.10, 0.08)
    return _build_drawing(cell, "level_shifter_chevron", pts, dirs, bbox, cmds, tag, lib)


def make_hv_level_shifter(
    cell: str,
    in_pin: str = "IN",
    out_pin: str = "OUT",
    top_pins: Sequence[str] = ("VDDH", "VDDL"),
    bot_pins: Sequence[str] = ("VSS",),
    clamp_pin: Optional[str] = None,
    badge: str = "HV_LS",
    lib: str = "",
) -> SymbolDrawing:
    """Split-domain HV/LV level shifter with dashed domain divider and shift arrow."""
    w = 3.75
    pts: Dict[str, Point] = {in_pin: (0.0, -0.25), out_pin: (w, 0.25)}
    dirs: Dict[str, str] = {in_pin: "input", out_pin: "output"}
    if clamp_pin:
        pts[clamp_pin] = (0.0, 0.375)
        dirs[clamp_pin] = "inputOutput"

    def _x_pos(n: int) -> List[float]:
        if n <= 0:
            return []
        if n == 1:
            return [1.875]
        span = min(2.0, (n - 1) * 0.75)
        x0 = 1.875 - span / 2.0
        step = span / (n - 1)
        return [snap_sym_grid(x0 + i * step) for i in range(n)]

    for pn, px in zip(top_pins, _x_pos(len(top_pins))):
        pts[pn] = (px, 1.0)
        dirs[pn] = "inputOutput"
    for pn, px in zip(bot_pins, _x_pos(len(bot_pins))):
        pts[pn] = (px, -1.0)
        dirs[pn] = "inputOutput"
    bbox = (0.375, -0.75, w - 0.375, 0.75)

    cmds = [
        sym_rect(*bbox),
        sym_line([(0.50, 0.0), (w - 0.50, 0.0)], "text", "drawing1"),
        sym_line([(1.875, -0.28), (1.875, 0.28)]),
        sym_line([(1.75, 0.15), (1.875, 0.28), (2.00, 0.15)]),
        sym_label(badge, 1.875, 0.48, "centerCenter", 0.11),
        sym_label("HV SHIFT", 1.875, -0.50, "centerCenter", 0.085, "text", "drawing"),
    ]
    cmds += sym_pin(in_pin, 0.0, -0.25, "input", (0.375, -0.25), 0.48, -0.25, "centerLeft", 0.09)
    if clamp_pin:
        cmds += sym_pin(clamp_pin, 0.0, 0.375, "inputOutput", (0.375, 0.375), 0.48, 0.375, "centerLeft", 0.085)
    cmds += sym_pin(out_pin, w, 0.25, "output", (w - 0.375, 0.25), w - 0.48, 0.25, "centerRight", 0.09)
    for pn in top_pins:
        px = pts[pn][0]
        cmds += sym_pin(pn, px, 1.0, "inputOutput", (px, 0.75), px + 0.06, 0.86, "lowerLeft", 0.075)
    for pn in bot_pins:
        px = pts[pn][0]
        cmds += sym_pin(pn, px, -1.0, "inputOutput", (px, -0.75), px + 0.06, -0.86, "upperLeft", 0.075)
    cmds += _footer(list(pts.keys()), 0.375, 0.80, "lowerLeft", w - 0.375, -0.80, "upperRight", bbox, 0.10, 0.085)
    return _build_drawing(cell, "hv_level_shifter", pts, dirs, bbox, cmds, badge, lib)


def make_waveform_icon(
    cell: str,
    mode: str = "dly",
    in_pin: str = "IN",
    out_pin: str = "OUT",
    vdd_pin: Optional[str] = "VDD",
    vss_pin: Optional[str] = "VSS",
    bias_pin: Optional[str] = None,
    badge: str = "DLY",
    lib: str = "",
) -> SymbolDrawing:
    """Delay (`dly`), rising edge (`rise`), falling edge (`fall`), or clock (`clk`) waveform-icon block."""
    if mode not in ("dly", "rise", "fall", "clk"):
        raise ValueError(f"mode must be 'dly', 'rise', 'fall', or 'clk', got {mode!r}")
    w = 3.0 if mode == "clk" else 2.75
    pts: Dict[str, Point] = {in_pin: (0.0, 0.0), out_pin: (w, 0.0)}
    dirs: Dict[str, str] = {in_pin: "input", out_pin: "output"}
    if bias_pin:
        pts[bias_pin] = (0.875, 0.875)
        dirs[bias_pin] = "input"
    if vdd_pin:
        pts[vdd_pin] = (1.5 if bias_pin else snap_sym_grid(w / 2.0), 0.875)
        dirs[vdd_pin] = "inputOutput"
    if vss_pin:
        pts[vss_pin] = (snap_sym_grid(w / 2.0), -0.875)
        dirs[vss_pin] = "inputOutput"
    bbox = (0.375, -0.5625, w - 0.375, 0.5625)

    cmds = [sym_rect(*bbox)]
    if mode == "dly":
        cmds.append(sym_line([(0.62, -0.18), (0.88, -0.18), (0.88, 0.18), (1.15, 0.18)]))
        cmds.append(sym_line([(1.20, 0.0), (1.50, 0.0)]))
        cmds.append(sym_line([(1.42, 0.08), (1.50, 0.0), (1.42, -0.08)]))
        cmds.append(sym_line([(1.58, -0.18), (1.92, -0.18), (1.92, 0.18), (2.15, 0.18)]))
    elif mode == "rise":
        cmds.append(sym_line([(0.62, -0.18), (0.95, -0.18), (0.95, 0.18), (1.20, 0.18)]))
        cmds.append(sym_line([(0.88, -0.02), (0.95, 0.08), (1.02, -0.02)]))
        cmds.append(sym_line([(1.45, -0.18), (1.68, -0.18), (1.68, 0.18), (1.92, 0.18), (1.92, -0.18), (2.15, -0.18)]))
    elif mode == "fall":
        cmds.append(sym_line([(0.62, 0.18), (0.95, 0.18), (0.95, -0.18), (1.20, -0.18)]))
        cmds.append(sym_line([(0.88, 0.02), (0.95, -0.08), (1.02, 0.02)]))
        cmds.append(sym_line([(1.45, -0.18), (1.68, -0.18), (1.68, 0.18), (1.92, 0.18), (1.92, -0.18), (2.15, -0.18)]))
    else:
        cmds.append(sym_line([(0.65, -0.16), (0.90, -0.16), (0.90, 0.20), (1.25, 0.20), (1.25, -0.16),
                              (1.60, -0.16), (1.60, 0.20), (1.95, 0.20), (1.95, -0.16), (2.30, -0.16)]))
    cmds.append(sym_label(badge, w / 2.0, -0.38, "centerCenter", 0.085))
    cmds += sym_pin(in_pin, 0.0, 0.0, "input", (0.375, 0.0), 0.18, 0.07, "lowerCenter", 0.085)
    cmds += sym_pin(out_pin, w, 0.0, "output", (w - 0.375, 0.0), w - 0.18, 0.07, "lowerCenter", 0.085)
    if bias_pin:
        cmds += sym_pin(bias_pin, 0.875, 0.875, "input", (0.875, 0.5625), 0.78, 0.75, "lowerRight", 0.075)
    if vdd_pin:
        vx = pts[vdd_pin][0]
        cmds += sym_pin(vdd_pin, vx, 0.875, "inputOutput", (vx, 0.5625), vx + 0.10, 0.75, "lowerLeft", 0.08)
    if vss_pin:
        gx = pts[vss_pin][0]
        cmds += sym_pin(vss_pin, gx, -0.875, "inputOutput", (gx, -0.5625), gx + 0.10, -0.75, "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), 0.375, 0.62, "lowerLeft", w - 0.375, -0.62, "upperRight", bbox, 0.10, 0.08)
    return _build_drawing(cell, f"icon_{mode}", pts, dirs, bbox, cmds, badge, lib)


def make_selector_trapezoid(
    cell: str,
    in_pins: Sequence[str] = ("A", "B"),
    out_pin: str = "Y",
    top_label: str = "MAX",
    badge: str = "SEL",
    top_pins: Sequence[Tuple[str, str]] = (),
    bot_pins: Sequence[Tuple[str, str]] = (("VSS", "inputOutput"),),
    lib: str = "",
) -> SymbolDrawing:
    """Tapered trapezoid MUX / MAX / MIN / bulk-selector symbol."""
    n = len(in_pins)
    if n < 2 or n > 4:
        raise ValueError(f"make_selector_trapezoid supports 2..4 inputs, got {n}")
    hh_l = 0.625 if n <= 2 else 1.125
    hh_r = 0.375 if n <= 2 else 0.625
    w = 2.75 if n <= 2 else 3.5
    xl, xr = 0.375, w - 0.375
    ys = [0.25, -0.25] if n == 2 else ([0.50, 0.0, -0.50] if n == 3 else [0.75, 0.25, -0.25, -0.75])
    y_top = snap_sym_grid(hh_l + 0.25)
    y_bot = -y_top
    pts: Dict[str, Point] = {p: (0.0, y) for p, y in zip(in_pins, ys)}
    pts[out_pin] = (w, 0.0)
    dirs: Dict[str, str] = {**{p: "inputOutput" for p in in_pins}, out_pin: "inputOutput"}

    def _x_spread(k: int) -> List[float]:
        if k == 0:
            return []
        if k == 1:
            return [snap_sym_grid(w / 2.0)]
        span = min(w - 1.5, (k - 1) * 0.75)
        x0 = w / 2.0 - span / 2.0
        step = span / (k - 1)
        return [snap_sym_grid(x0 + i * step) for i in range(k)]

    for (pn, dr), tx in zip(top_pins, _x_spread(len(top_pins))):
        pts[pn] = (tx, y_top)
        dirs[pn] = dr
    for (pn, dr), bx in zip(bot_pins, _x_spread(len(bot_pins))):
        pts[pn] = (bx, y_bot)
        dirs[pn] = dr
    bbox = (xl, -hh_l, xr, hh_l)

    def _trap_y(x: float) -> float:
        return hh_l - (hh_l - hh_r) * (x - xl) / (xr - xl)

    cmds = [
        sym_poly([(xl, hh_l), (xr, hh_r), (xr, -hh_r), (xl, -hh_l)]),
        sym_label(top_label, (xl + xr) / 2.0, 0.10, "centerCenter", 0.14),
        sym_label(badge, (xl + xr) / 2.0, -0.16, "centerCenter", 0.085, "text", "drawing"),
    ]
    for p, y in zip(in_pins, ys):
        cmds += sym_pin(p, 0.0, y, "inputOutput", (xl, y), xl + 0.08, y, "centerLeft", 0.085)
    cmds += sym_pin(out_pin, w, 0.0, "inputOutput", (xr, 0.0), xr - 0.08, 0.0, "centerRight", 0.085)
    for pn, dr in top_pins:
        tx = pts[pn][0]
        cmds += sym_pin(pn, tx, y_top, dr, (tx, _trap_y(tx)), tx + 0.10, y_top - 0.08, "lowerLeft", 0.08)
    for pn, dr in bot_pins:
        bx = pts[pn][0]
        cmds += sym_pin(pn, bx, y_bot, dr, (bx, -_trap_y(bx)), bx + 0.10, y_bot + 0.08, "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), xl, hh_l + 0.08, "lowerLeft", xr, -hh_l - 0.08, "upperRight", bbox, 0.10, 0.08)
    return _build_drawing(cell, "trapezoid_selector", pts, dirs, bbox, cmds, badge, lib)


def make_analog_icon_block(
    cell: str,
    kind: str,
    left_pins: Sequence[Tuple[str, str]],
    right_pins: Sequence[Tuple[str, str]],
    top_pins: Sequence[Tuple[str, str]] = (("VDD", "inputOutput"),),
    bot_pins: Sequence[Tuple[str, str]] = (("VSS", "inputOutput"),),
    badge: str = "BLK",
    lib: str = "",
) -> SymbolDrawing:
    """Compact analog block with recognizable internal icon (`ibias`, `vclamp`, `nonov`, `driver`, `vx`)."""
    if kind not in ("ibias", "vclamp", "nonov", "driver", "vx"):
        raise ValueError(f"Unsupported icon kind {kind!r}")
    if max(len(top_pins), len(bot_pins)) > 3:
        raise ValueError("Use make_balanced_block for more than three pins per supply edge")
    w, hh = 3.0, max(0.75, 0.25 * max(len(left_pins), len(right_pins)))
    xl, xr = 0.375, w - 0.375
    y_top, y_bot = hh + 0.375, -hh - 0.375
    pts: Dict[str, Point] = {}
    dirs: Dict[str, str] = {}

    def _spread(n: int, step: float = 0.5) -> List[float]:
        return [0.0] if n == 1 else [snap_sym_grid((n - 1) / 2.0 * step - i * step) for i in range(n)]

    for (pn, dr), y in zip(left_pins, _spread(len(left_pins))):
        pts[pn] = (0.0, y)
        dirs[pn] = dr
    for (pn, dr), y in zip(right_pins, _spread(len(right_pins))):
        pts[pn] = (w, y)
        dirs[pn] = dr
    for (pn, dr), x in zip(top_pins, [snap_sym_grid(1.5 - (len(top_pins) - 1) * 0.375 + i * 0.75) for i in range(len(top_pins))]):
        pts[pn] = (x, y_top)
        dirs[pn] = dr
    for (pn, dr), x in zip(bot_pins, [snap_sym_grid(1.5 - (len(bot_pins) - 1) * 0.375 + i * 0.75) for i in range(len(bot_pins))]):
        pts[pn] = (x, y_bot)
        dirs[pn] = dr
    bbox = (xl, -hh, xr, hh)

    cmds = [sym_rect(*bbox)]
    xm = w / 2.0
    if kind == "ibias":
        cmds.append(sym_circle(xm, 0.14, 0.22))
        cmds.append(sym_circle(xm, -0.14, 0.22))
        cmds.append(sym_line([(xm, 0.26), (xm, -0.26)]))
        cmds.append(sym_line([(xm - 0.08, -0.14), (xm, -0.26), (xm + 0.08, -0.14)]))
        cmds.append(sym_label(badge, xm, -0.54, "centerCenter", 0.085))
    elif kind == "vclamp":
        for dy in (0.26, -0.18):
            cmds.append(sym_poly([(xm - 0.18, dy + 0.14), (xm + 0.18, dy + 0.14), (xm, dy - 0.12)]))
            cmds.append(sym_line([(xm - 0.18, dy - 0.12), (xm + 0.18, dy - 0.12)]))
        cmds.append(sym_line([(xm, 0.56), (xm, -0.50)]))
        cmds.append(sym_label(badge, xm, -0.60, "centerCenter", 0.085))
    elif kind == "nonov":
        cmds.append(sym_line([(0.75, 0.12), (1.05, 0.12), (1.05, 0.42), (1.75, 0.42), (1.75, 0.12), (2.15, 0.12)]))
        cmds.append(sym_line([(0.75, -0.42), (1.25, -0.42), (1.25, -0.12), (1.95, -0.12), (1.95, -0.42), (2.15, -0.42)]))
        cmds.append(sym_label(badge, xm, -0.60, "centerCenter", 0.08))
    elif kind == "driver":
        cmds.append(sym_poly([(0.95, 0.35), (0.95, -0.35), (1.85, 0.0)]))
        cmds.append(sym_label(badge, xm, -0.55, "centerCenter", 0.09))
    else:
        cmds.append(sym_poly([(0.95, 0.38), (0.95, -0.38), (1.95, 0.0)]))
        cmds += _plus_minus(1.12, 0.14, -0.14, 0.06)
        cmds.append(sym_label(badge, xm, -0.56, "centerCenter", 0.085))

    for pn, dr in left_pins:
        _, y = pts[pn]
        cmds += sym_pin(pn, 0.0, y, dr, (xl, y), xl + 0.08, y, "centerLeft", 0.085)
    for pn, dr in right_pins:
        _, y = pts[pn]
        cmds += sym_pin(pn, w, y, dr, (xr, y), xr - 0.08, y, "centerRight", 0.085)
    for pn, dr in top_pins:
        x, _ = pts[pn]
        cmds += sym_pin(pn, x, y_top, dr, (x, hh), x + 0.08, y_top - 0.10, "lowerLeft", 0.08)
    for pn, dr in bot_pins:
        x, _ = pts[pn]
        cmds += sym_pin(pn, x, y_bot, dr, (x, -hh), x + 0.08, y_bot + 0.10, "upperLeft", 0.08)
    cmds += _footer(list(pts.keys()), xl, hh + 0.08, "lowerLeft", xr, -hh - 0.08, "upperRight", bbox, 0.10, 0.085)
    return _build_drawing(cell, f"icon_{kind}", pts, dirs, bbox, cmds, badge, lib)


# ===========================================================================
# 5. BALANCED MULTI-PIN SUBSYSTEM / DIGITAL / TOP-LEVEL BLOCKS (H/W <= max_hw)
# ===========================================================================

def make_balanced_block(
    cell: str,
    left_pins: Sequence[Tuple[str, str]],
    right_pins: Sequence[Tuple[str, str]],
    top_pins: Sequence[Tuple[str, str]] = (),
    bot_pins: Sequence[Tuple[str, str]] = (),
    title: Optional[str] = None,
    pitch: float = 0.375,
    min_w: float = 5.0,
    max_hw: float = 1.8,
    emblem: Optional[str] = None,
    left_y_override: Optional[Dict[str, float]] = None,
    right_y_override: Optional[Dict[str, float]] = None,
    lib: str = "",
) -> SymbolDrawing:
    """Balanced multi-pin block symbol guaranteeing `H/W <= max_hw` and exact 0.125 in grid.

    Supports optional internal emblems (`"mux_cmp"`, `"bridge"`, `"sar_dac"`) and explicit
    `left_y_override` / `right_y_override` pin-Y maps so adjacent modules form straight 1:1 buses.
    """
    pts: Dict[str, Point] = {}
    dirs: Dict[str, str] = {}
    if pitch < SYM_GRID or min_w <= 0 or max_hw <= 0:
        raise ValueError("Invalid block dimensions or pin pitch")
    if emblem not in {None, "mux_cmp", "bridge", "sar_dac"}:
        raise ValueError(f"Unknown block emblem {emblem}")
    title_str = title or cell

    ly_map = {pn: snap_sym_grid(left_y_override[pn]) for pn, _ in left_pins} if left_y_override is not None else {
        pn: snap_sym_grid(-i * pitch) for i, (pn, _) in enumerate(left_pins)
    }
    ry_map = {pn: snap_sym_grid(right_y_override[pn]) for pn, _ in right_pins} if right_y_override is not None else {
        pn: snap_sym_grid(-i * pitch) for i, (pn, _) in enumerate(right_pins)
    }

    all_ys = list(ly_map.values()) + list(ry_map.values())
    y_hi_pin = max(all_ys) if all_ys else 0.0
    y_lo_pin = min(all_ys) if all_ys else 0.0
    y_body_top = snap_sym_grid(y_hi_pin + max(0.50, pitch))
    y_body_bot = snap_sym_grid(y_lo_pin - max(0.50, pitch))
    if emblem:
        padding = max(0, math.ceil((3.75 - (y_body_top - y_body_bot)) / (2 * SYM_GRID))) * SYM_GRID
        y_body_top += padding
        y_body_bot -= padding
    body_h = y_body_top - y_body_bot

    min_w_top_bot = max(len(top_pins), len(bot_pins)) * 1.25 + 1.5
    name_len = max((len(n) for n, _ in [*left_pins, *right_pins]), default=0)
    content_width = max(3.25 if emblem else 1.25, len(title_str)*0.17)
    w = math.ceil(max(min_w, min_w_top_bot, body_h / max_hw + 0.75,
                      1.25 + 0.25*name_len + content_width) / SYM_GRID) * SYM_GRID
    xl, xr = 0.375, _r(w - 0.375)
    y_top_pin = snap_sym_grid(y_body_top + 0.375)
    y_bot_pin = snap_sym_grid(y_body_bot - 0.375)

    for pn, dr in left_pins:
        pts[pn] = (0.0, ly_map[pn])
        dirs[pn] = dr
    for pn, dr in right_pins:
        pts[pn] = (w, ry_map[pn])
        dirs[pn] = dr

    def _x_spread(n: int) -> List[float]:
        if n == 0:
            return []
        if n == 1:
            return [snap_sym_grid(w / 2.0)]
        span = min(w - 2.0, (n - 1) * 1.25)
        x0 = w / 2.0 - span / 2.0
        step = span / (n - 1)
        return [snap_sym_grid(x0 + i * step) for i in range(n)]

    for (pn, dr), tx in zip(top_pins, _x_spread(len(top_pins))):
        pts[pn] = (tx, y_top_pin)
        dirs[pn] = dr
    for (pn, dr), bx in zip(bot_pins, _x_spread(len(bot_pins))):
        pts[pn] = (bx, y_bot_pin)
        dirs[pn] = dr

    bbox = (xl, y_body_bot, xr, y_body_top)
    lbl_h = 0.105 if pitch <= 0.25 else 0.125
    body_w = xr - xl
    inner_w = max(1.25, body_w - 0.5 - 0.25 * name_len)
    words = title_str.split()
    if body_h >= 2.25 and len(words) >= 2:
        if len(words) >= 4:
            title_lines = [" ".join(words[:2]), words[2], " ".join(words[3:])]
        elif len(words) == 3:
            title_lines = [words[0], words[1], words[2]]
        else:
            title_lines = [words[0], words[1]]
    else:
        title_lines = [title_str]
    max_ch = max(len(ln) for ln in title_lines)
    max_h_w = inner_w / (0.96 * max(1, max_ch))
    max_h_h = ((body_h - 1.1) / max(1.0, 1.45 * len(title_lines))) if body_h >= 2.25 else (body_h * 0.45)
    target_h = 0.72 if body_h >= 8.0 else (0.40 if body_h >= 4.0 else 0.28)
    title_h = round(max(0.16, min(target_h, max_h_w, max_h_h)), 3)

    cmds = [sym_rect(*bbox)]
    xm = (xl + xr) / 2.0
    ym = (y_body_bot + y_body_top) / 2.0
    if emblem == "mux_cmp":
        cmds.append(sym_poly([(xm - 1.5, ym + 0.8), (xm - 0.4, ym + 0.45), (xm - 0.4, ym - 0.45), (xm - 1.5, ym - 0.8)]))
        cmds.append(sym_label("MUX", xm - 0.95, ym, "centerCenter", 0.11))
        cmds.append(sym_line([(xm - 0.4, ym + 0.15), (xm + 0.15, ym + 0.15)]))
        cmds.append(sym_line([(xm - 0.4, ym - 0.15), (xm + 0.15, ym - 0.15)]))
        cmds.append(sym_poly([(xm + 0.15, ym + 0.65), (xm + 0.15, ym - 0.65), (xm + 1.55, ym)]))
        cmds += _plus_minus(xm + 0.35, ym + 0.22, ym - 0.22, 0.08)
        cmds.append(sym_label(title_str, xm, ym + 1.35, "centerCenter", 0.17))
    elif emblem == "bridge":
        cmds.append(sym_line([(xm - 1.2, ym + 0.7), (xm + 1.2, ym + 0.7)]))
        cmds.append(sym_line([(xm - 1.2, ym - 0.7), (xm + 1.2, ym - 0.7)]))
        cmds.append(sym_line([(xm - 0.8, ym + 0.7), (xm - 0.8, ym - 0.7)]))
        cmds.append(sym_line([(xm + 0.8, ym + 0.7), (xm + 0.8, ym - 0.7)]))
        cmds.append(sym_line([(xm - 0.8, ym), (xm + 0.8, ym)]))
        cmds.append(sym_label("BRIDGE", xm, ym + 1.10, "centerCenter", 0.14))
        cmds.append(sym_label(title_str, xm, ym - 1.10, "centerCenter", 0.15))
    elif emblem == "sar_dac":
        cmds.append(sym_line([(xm - 1.2, ym + 0.35), (xm + 0.2, ym + 0.35)]))
        for cx in (xm - 1.0, xm - 0.55, xm - 0.1):
            cmds.append(sym_line([(cx, ym + 0.35), (cx, ym + 0.05)]))
            cmds.append(sym_line([(cx - 0.14, ym + 0.05), (cx + 0.14, ym + 0.05)]))
            cmds.append(sym_line([(cx - 0.14, ym - 0.07), (cx + 0.14, ym - 0.07)]))
            cmds.append(sym_line([(cx, ym - 0.07), (cx, ym - 0.35)]))
        cmds.append(sym_poly([(xm + 0.4, ym + 0.55), (xm + 0.4, ym - 0.55), (xm + 1.45, ym)]))
        cmds.append(sym_label(title_str, xm, ym + 1.15, "centerCenter", 0.17))
    else:
        line_step = round(title_h * 1.45, 4)
        y0_txt = ym + (len(title_lines) - 1) * line_step / 2.0
        for li, ltxt in enumerate(title_lines):
            cmds.append(sym_label(ltxt, xm, round(y0_txt - li * line_step, 4), "centerCenter", title_h))

    for pn, dr in left_pins:
        _, y = pts[pn]
        cmds += sym_pin(pn, 0.0, y, dr, (xl, y), xl + 0.10, y, "centerLeft", lbl_h)
    for pn, dr in right_pins:
        _, y = pts[pn]
        cmds += sym_pin(pn, w, y, dr, (xr, y), xr - 0.10, y, "centerRight", lbl_h)
    for pn, dr in top_pins:
        x, _ = pts[pn]
        cmds += sym_pin(pn, x, y_top_pin, dr, (x, y_body_top), x, y_body_top - 0.14, "upperCenter", min(0.12, lbl_h))
    for pn, dr in bot_pins:
        x, _ = pts[pn]
        cmds += sym_pin(pn, x, y_bot_pin, dr, (x, y_body_bot), x, y_body_bot + 0.14, "lowerCenter", min(0.12, lbl_h))
    cmds += _footer(
        list(pts.keys()), xl, y_body_top + 0.12, "lowerLeft", xr, y_body_bot - 0.12, "upperRight",
        bbox, min(0.18, max(0.12, title_h * 0.7)), min(0.15, max(0.10, title_h * 0.6)),
    )
    drawing = _build_drawing(cell, f"block_{emblem or 'std'}", pts, dirs, bbox, cmds, title_str, lib)
    drawing.max_hw = max_hw
    return drawing


# Read-only SKILL helper to inspect a live OA symbol's terminals, semantic labels, selectionBoxes, and pin order
OA_READ_SYMBOL_PORTS_SKILL = r'''
procedure(_schKitReadSymbolPorts(lib cell @optional (view "symbol"))
  let((cv terms labels sboxes res)
    cv = dbOpenCellViewByType(lib cell view nil "r")
    unless(cv error("Cannot open %s/%s/%s" lib cell view))
    unwindProtect(progn(
    terms = mapcar(lambda((tm) list(tm~>name tm~>direction tm~>numBits)) cv~>terminals)
    labels = nil
    sboxes = nil
    foreach(sh cv~>shapes
      when(sh~>objType == "label"
        labels = cons(list(sh~>theLabel sh~>labelType sh~>layerName sh~>purpose sh~>xy) labels))
      when(sh~>objType == "rect" && sh~>layerName == "instance" && sh~>purpose == "drawing"
        sboxes = cons(sh~>bBox sboxes)))
    res = list(
      list("pinOrder" schGetPinOrder(cv))
      list("terms" terms)
      list("portOrder" cv~>portOrder)
      list("termOrder" cv~>termOrder)
      list("selectionBoxes" reverse(sboxes))
      list("labels" reverse(labels)))
    res)
    dbClose(cv))))
'''
