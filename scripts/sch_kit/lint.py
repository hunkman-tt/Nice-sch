"""OA Schematic Readability Hard Lint Gate (Pre-flight & Live Virtuoso OA).

Checks both pre-flight `SchematicCanvas.to_snapshot()` dicts and live OA cellviews
extracted via `OA_EXTRACT_READABILITY_SKILL` against quantitative readability rules
calibrated on 460 human-drawn Analog Canvas gold circuits:

  1. `direct_wire_ratio >= 85%`   : non-bulk signal pins physically wired to >= 1 peer instance/port
  2. `island_mos_count == 0`      : zero floating stub-only MOS transistors
  3. `four_way_crossings == 0`    : zero ambiguous 4-way `+` wire junctions
  4. `wire_through_symbol == 0`   : zero wire segments piercing unrelated device symbol interiors
  5. `port_on_junction == 0`      : zero formal Ports sitting directly on a >= 3-way junction
  6. `area_utilization >= 30%`    : compact packing (target 36-45%, normalized layout density)
  7. `aspect_ratio <= 3.5`        : balanced aspect ratio (default ceiling)
  8. `mirror_symmetry_ok`         : multi-MOS analog cells use horizontal mirroring (`MY`)
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

Point = Tuple[float, float]
BBox = Tuple[float, float, float, float]

POWER_KINDS = {"gnd", "vdd", "vss", "power", "port", "noconn"}
MOS_KINDS = {"nmos", "pmos"}
# Exclude substrate and well terminals from signal-wire statistics.
BULK_PIN_NAMES = frozenset({"B", "BULK", "SUB", "WELL", "NW", "NWELL", "DNW", "PWELL", "PW"})


@dataclass(frozen=True)
class LintThresholds:
    min_direct_wire_pct: float = 85.0
    max_island_mos: int = 0
    max_four_way_crossings: int = 0
    max_wire_through_symbol: int = 0
    max_port_on_junction: int = 0
    min_area_utilization_pct: float = 30.0
    max_aspect_ratio: float = 3.5
    require_mirror_for_mos_ge: int = 4
    max_single_page_analog_parts: int = 30


_PRIORS_FILE = Path(__file__).resolve().parent / "learned_priors.json"


def load_learned_priors() -> Dict[str, Any]:
    """Load trained 460-circuit empirical priors from `learned_priors.json`."""
    if not _PRIORS_FILE.exists():
        return {}
    return json.loads(_PRIORS_FILE.read_text(encoding="utf-8"))


def thresholds_for_category(category: str, strict: bool = False) -> LintThresholds:
    """Return data-driven OA readability thresholds calibrated from the trained corpus.

    Args:
        category: One of the 8 canonical categories (e.g. `1_bgr_bias`, `2_cmfb_diff`,
                  `3_opamp_ota_amp`, `4_comparator_latch`, `5_ldo_pwr_cp_sw`,
                  `6_osc_vco_pll_clk`, `7_data_conv_filter`, `8_rf_lna_mixer`).
        strict  : If True, enforce the calibrated thresholds with safety caps;
                  if False (default), keep 85% direct-wire floor for multi-stage Virtuoso blocks.
    """
    priors = load_learned_priors()
    cat_entry = (priors.get("category_priors") or {}).get(category)
    if not cat_entry:
        return LintThresholds()
    cal = cat_entry.get("calibrated_lint") or {}
    min_dir = float(cal.get("min_direct_wire_pct", 85.0)) if strict else max(85.0, min(88.0, float(cal.get("min_direct_wire_pct", 85.0)) - 4.0))
    min_util = float(cal.get("min_area_utilization_pct", 30.0)) if strict else max(28.0, float(cal.get("min_area_utilization_pct", 30.0)) - 2.0)
    max_asp = float(cal.get("max_aspect_ratio", 3.5)) if strict else max(3.2, float(cal.get("max_aspect_ratio", 3.5)))
    mir_req = 4 if float(cat_entry.get("mirror_usage_pct", 85.0)) >= 60.0 else 999
    return LintThresholds(
        min_direct_wire_pct=round(min_dir, 1),
        max_island_mos=0,
        max_four_way_crossings=0,
        max_wire_through_symbol=0,
        max_port_on_junction=0,
        min_area_utilization_pct=round(min_util, 1),
        max_aspect_ratio=round(max_asp, 2),
        require_mirror_for_mos_ge=mir_req,
    )


@dataclass
class LintFinding:
    code: str
    severity: str  # "ERROR" | "WARN"
    message: str


@dataclass
class LintReport:
    cell: str
    passed: bool
    metrics: Dict[str, Any]
    findings: List[LintFinding] = field(default_factory=list)


def _qpt(p: Sequence[float], eps: float = 1e-3) -> Tuple[int, int]:
    return (int(round(float(p[0]) / eps)), int(round(float(p[1]) / eps)))


def _pt_on_segment(pt: Point, a: Point, b: Point, tol: float = 1e-3) -> bool:
    """True if `pt` lies on axis-aligned segment `(a, b)` (inclusive)."""
    x, y = pt
    ax, ay = a
    bx, by = b
    if abs(ax - bx) <= tol:
        return abs(x - ax) <= tol and (min(ay, by) - tol <= y <= max(ay, by) + tol)
    if abs(ay - by) <= tol:
        return abs(y - ay) <= tol and (min(ax, bx) - tol <= x <= max(ax, bx) + tol)
    return False


def _pt_strictly_inside_segment(pt: Point, a: Point, b: Point, tol: float = 1e-3) -> bool:
    if not _pt_on_segment(pt, a, b, tol):
        return False
    return (abs(pt[0] - a[0]) > tol or abs(pt[1] - a[1]) > tol) and (
        abs(pt[0] - b[0]) > tol or abs(pt[1] - b[1]) > tol
    )


def _seg_pierces_bbox(a: Point, b: Point, box: BBox, margin: float = 0.015) -> bool:
    x0, y0, x1, y1 = box[0] + margin, box[1] + margin, box[2] - margin, box[3] - margin
    if x0 >= x1 or y0 >= y1:
        return False
    ax, ay = a
    bx, by = b
    if abs(ax - bx) < 1e-3:
        lo, hi = min(ay, by), max(ay, by)
        return (x0 < ax < x1) and (hi > y0 and lo < y1)
    if abs(ay - by) < 1e-3:
        lo, hi = min(ax, bx), max(ax, bx)
        return (y0 < ay < y1) and (hi > x0 and lo < x1)
    return False


def _explode_segments(wires: Sequence[Dict[str, Any]]) -> List[Tuple[Point, Point, Optional[str], bool]]:
    segs: List[Tuple[Point, Point, Optional[str], bool]] = []
    for w in wires:
        pts = w.get("points") or []
        net = w.get("net") or w.get("label")
        is_stub = bool(w.get("is_stub", False))
        for i in range(len(pts) - 1):
            a = (float(pts[i][0]), float(pts[i][1]))
            b = (float(pts[i + 1][0]), float(pts[i + 1][1]))
            if abs(a[0] - b[0]) > 1e-4 or abs(a[1] - b[1]) > 1e-4:
                segs.append((a, b, net, is_stub))
    return segs


def _split_collinear_and_t_junctions(segs: Sequence[Tuple[Point, Point, Optional[str], bool]]) -> List[Tuple[Point, Point, Optional[str], bool]]:
    """Split segments at any endpoint of another segment landing on their interior (T-joins)."""
    all_endpoints: List[Point] = []
    for a, b, _, _ in segs:
        all_endpoints.append(a)
        all_endpoints.append(b)
    unique_eps = list({_qpt(p): p for p in all_endpoints}.values())

    split_out: List[Tuple[Point, Point, Optional[str], bool]] = []
    for a, b, net, is_stub in segs:
        cuts = [a, b]
        for ep in unique_eps:
            if _pt_strictly_inside_segment(ep, a, b):
                cuts.append(ep)
        if abs(a[0] - b[0]) < 1e-3:
            cuts.sort(key=lambda p: p[1])
        else:
            cuts.sort(key=lambda p: p[0])
        for i in range(len(cuts) - 1):
            p0, p1 = cuts[i], cuts[i + 1]
            if abs(p0[0] - p1[0]) > 1e-4 or abs(p0[1] - p1[1]) > 1e-4:
                split_out.append((p0, p1, net, is_stub))
    return split_out


def normalize_oa_readability(snapshot, profile=None):
    """Decode generated OA association lists, preserving raw instance terminal names."""
    from .pins import infer_device_kind
    if isinstance(snapshot, (list, tuple)):
        snapshot = dict(snapshot)
    if not isinstance(snapshot, dict):
        raise ValueError("Expected OA association list or snapshot object")
    def instance(row):
        if isinstance(row, dict):
            return row
        name, lib, cell, origin, orient, bb, pin_rows = row
        pins = dict(pin_rows or [])
        matches = [sp for sp in (profile or {}).values() if (sp.lib, sp.cell) == (lib, cell)]
        if matches and any(sp != matches[0] for sp in matches):
            raise ValueError(f"Conflicting profiles for {lib}/{cell}")
        spec = matches[0] if matches else None
        if not spec and cell in (profile or {}):
            raise ValueError(f"Profile library mismatch for {name}")
        roles = {r: spec.pin_name(r) for r in ("D","G","S","B","PLUS","MINUS","WELL","SUB") if spec.has_role(r)} if spec else {}
        if len(bb) == 2:
            bb = [*bb[0], *bb[1]]
        return dict(name=name, lib=lib, cell=cell, origin=origin, orient=orient,
                    bbox=bb, pins=pins, roles=roles, kind=spec.kind if spec else infer_device_kind(cell,pins))
    return {**snapshot,
        "instances": [instance(x) for x in snapshot.get("instances") or []],
        "ports": [x if isinstance(x,dict) else dict(name=x[0], xy=x[1]) for x in snapshot.get("ports") or []],
        "wires": [x if isinstance(x,dict) else dict(points=x[0], net=x[1] or None, label=x[2] or None)
                  for x in snapshot.get("wires") or []]}


def evaluate_readability(
    snapshot: Dict[str, Any],
    thresholds: Optional[LintThresholds] = None,
) -> LintReport:
    """Evaluate OA schematic readability against quantitative Analog Canvas benchmarks."""
    snapshot = normalize_oa_readability(snapshot)
    th = thresholds or LintThresholds()
    cell = str(snapshot.get("cell", "unknown"))
    pitch = float(snapshot.get("pitch", 1.50))
    instances = snapshot.get("instances") or []
    wires = snapshot.get("wires") or []
    ports = snapshot.get("ports") or []

    parts = [ins for ins in instances if str(ins.get("kind", "")).lower() not in POWER_KINDS]
    mos_parts = [ins for ins in parts if str(ins.get("kind", "")).lower() in MOS_KINDS]

    raw_segs = _explode_segments(wires)
    atom_segs = _split_collinear_and_t_junctions(raw_segs)

    # 1. Build physical connectivity graph over quantized wire vertices + pin/port attachment points
    parent: Dict[Tuple[int, int], Tuple[int, int]] = {}

    def find(k: Tuple[int, int]) -> Tuple[int, int]:
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a: Tuple[int, int], b: Tuple[int, int]) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    # Track incident directions per vertex for 4-way crossing & port-on-junction detection
    vertex_dirs: Dict[Tuple[int, int], set[str]] = defaultdict(set)
    vertex_nets: Dict[Tuple[int, int], set[str]] = defaultdict(set)
    for a, b, net, _ in atom_segs:
        qa, qb = _qpt(a), _qpt(b)
        union(qa, qb)
        if net:
            vertex_nets[qa].add(net)
            vertex_nets[qb].add(net)
        if abs(a[0] - b[0]) < 1e-3:
            if b[1] > a[1]:
                vertex_dirs[qa].add("N")
                vertex_dirs[qb].add("S")
            else:
                vertex_dirs[qa].add("S")
                vertex_dirs[qb].add("N")
        elif abs(a[1] - b[1]) < 1e-3:
            if b[0] > a[0]:
                vertex_dirs[qa].add("E")
                vertex_dirs[qb].add("W")
            else:
                vertex_dirs[qa].add("W")
                vertex_dirs[qb].add("E")

    # Attach every instance pin & formal port to its physical wire vertex (or interior segment point)
    comp_owners: Dict[Tuple[int, int], set[str]] = defaultdict(set)
    pin_comp: Dict[Tuple[str, str], Optional[Tuple[int, int]]] = {}

    def _find_wire_vertex(pt: Point) -> Optional[Tuple[int, int]]:
        qp = _qpt(pt)
        if qp in parent:
            return find(qp)
        for a, b, _, _ in atom_segs:
            if _pt_on_segment(pt, a, b):
                return find(_qpt(a))
        return None

    for ins in instances:
        iname = str(ins["name"])
        for pname, pxy in (ins.get("pins") or {}).items():
            comp = _find_wire_vertex((float(pxy[0]), float(pxy[1])))
            pin_comp[(iname, pname)] = comp
            if comp is not None:
                comp_owners[comp].add(f"INST:{iname}")

    for prt in ports:
        pxy = prt["xy"]
        comp = _find_wire_vertex((float(pxy[0]), float(pxy[1])))
        if comp is not None:
            comp_owners[comp].add(f"PORT:{prt['name']}")

    # 2. Direct-wire ratio & island MOS count (excludes BULK_PIN_NAMES & MOSCAP/dummy FETs)
    total_sig_pins = 0
    direct_wired_pins = 0
    island_mos_names: List[str] = []
    decap_or_dummy_mos_names: List[str] = []

    def _pin_wire_nets(pt: Point) -> set[str]:
        qp = _qpt(pt)
        if qp in vertex_nets:
            return set(vertex_nets[qp])
        for a, b, net, _ in atom_segs:
            if net and _pt_on_segment(pt, a, b):
                return {net}
        return set()

    for ins in parts:
        iname = str(ins["name"])
        kind = str(ins.get("kind", "")).lower()
        pins = ins.get("pins") or {}
        roles = ins.get("roles", {})
        if kind in MOS_KINDS:
            lookup = {k.upper(): k for k in pins}
            d_name, s_name = (roles.get(r,lookup.get(r,r)) for r in ("D","S"))
        # Deduplicate aliases (e.g. PLUS/1 sharing same coordinate)
        seen_xy: set[Tuple[int, int]] = set()
        peer_linked = 0
        for pname, pxy in pins.items():
            signal_roles = ("D","G","S") if kind in MOS_KINDS else ("PLUS","MINUS")
            if ((kind in MOS_KINDS or kind in {"res", "cap", "diode"}) and
                    not any(pname == roles.get(r) for r in signal_roles) and
                    (pname.upper() in BULK_PIN_NAMES or any(pname == roles.get(r) for r in ("B","WELL","SUB")))):
                continue
            qxy = _qpt(pxy)
            if qxy in seen_xy:
                continue
            seen_xy.add(qxy)
            total_sig_pins += 1
            comp = pin_comp.get((iname, pname))
            if comp is not None:
                other_owners = {o for o in comp_owners[comp] if o != f"INST:{iname}"}
                if other_owners:
                    direct_wired_pins += 1
                    peer_linked += 1
        if kind in MOS_KINDS and peer_linked == 0:
            # exempt standalone MOSCAP decaps (D=S shorted) and matching dummies (D=S=G)
            is_decap_or_dummy = False
            if d_name in pins and s_name in pins:
                comp_d = pin_comp.get((iname, d_name))
                comp_s = pin_comp.get((iname, s_name))
                if comp_d is not None and comp_d == comp_s:
                    is_decap_or_dummy = True
                else:
                    nets_d = _pin_wire_nets((float(pins[d_name][0]), float(pins[d_name][1])))
                    nets_s = _pin_wire_nets((float(pins[s_name][0]), float(pins[s_name][1])))
                    if nets_d and (nets_d & nets_s):
                        is_decap_or_dummy = True
            if is_decap_or_dummy:
                decap_or_dummy_mos_names.append(iname)
            else:
                island_mos_names.append(iname)

    direct_wire_pct = (100.0 * direct_wired_pins / total_sig_pins) if total_sig_pins > 0 else 0.0

    # 3. Four-way crossing detection (vertices with all 4 cardinal N/S/E/W branches)
    four_way_pts = [q for q, dirs in vertex_dirs.items() if len(dirs) >= 4]

    # 4. Port directly on a >= 3-way junction (`VISUAL_PORT_ON_JUNCTION`)
    port_on_junc: List[str] = []
    for prt in ports:
        qp = _qpt(prt["xy"])
        if len(vertex_dirs.get(qp, set())) >= 3:
            port_on_junc.append(str(prt["name"]))

    # 5. Wire-through-symbol check (segment piercing unrelated device interior bbox)
    pierce_hits: List[str] = []
    for a, b, net, _ in raw_segs:
        for ins in parts:
            bb = ins.get("bbox")
            if not bb or len(bb) != 4:
                continue
            # Ignore if segment starts/ends on one of this instance's own pins
            own_pins = [(float(xy[0]), float(xy[1])) for xy in (ins.get("pins") or {}).values()]
            if any(
                (abs(a[0] - px) < 1e-3 and abs(a[1] - py) < 1e-3)
                or (abs(b[0] - px) < 1e-3 and abs(b[1] - py) < 1e-3)
                for px, py in own_pins
            ):
                continue
            if _seg_pierces_bbox(a, b, (float(bb[0]), float(bb[1]), float(bb[2]), float(bb[3]))):
                pierce_hits.append(f"{ins['name']}(net={net})")

    # 6. Area utilization & aspect ratio (normalized to pitch P: N * P^2 / ((W + 1.33P)*(H + 1.33P)))
    coords = [(float(ins["origin"][0]), float(ins["origin"][1])) for ins in parts if ins.get("origin")]
    if len(coords) >= 2:
        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]
        pad = 1.333 * pitch
        bw = max(xs) - min(xs)
        bh = max(ys) - min(ys)
        util_pct = 100.0 * (len(coords) * (pitch ** 2)) / ((bw + pad) * (bh + pad))
        aspect = max(bw + pad, bh + pad) / max(1e-6, min(bw + pad, bh + pad))
    else:
        util_pct = 100.0 if coords else 0.0
        aspect = 1.0

    # 7. Horizontal mirroring check on multi-MOS analog blocks
    mirrored_mos = sum(1 for m in mos_parts if str(m.get("orient", "R0")) in ("MY", "MYR90"))
    mirror_ok = (len(mos_parts) < th.require_mirror_for_mos_ge) or (mirrored_mos > 0)

    n_labels = sum(1 for w in wires if w.get("label"))
    metrics = {
        "n_parts": len(parts),
        "n_mos": len(mos_parts),
        "mirrored_mos": mirrored_mos,
        "sig_pins": total_sig_pins,
        "direct_wired_pins": direct_wired_pins,
        "direct_wire_pct": round(direct_wire_pct, 1),
        "island_mos_count": len(island_mos_names),
        "island_mos_names": island_mos_names,
        "decap_or_dummy_mos_count": len(decap_or_dummy_mos_names),
        "four_way_crossings": len(four_way_pts),
        "wire_through_symbol": len(pierce_hits),
        "port_on_junction": len(port_on_junc),
        "area_utilization_pct": round(util_pct, 1),
        "aspect_ratio": round(aspect, 2),
        "n_wires": len(wires),
        "n_labels": n_labels,
        "labels_per_part": round(n_labels / max(1, len(parts)), 2),
    }

    findings: List[LintFinding] = []
    if direct_wire_pct < th.min_direct_wire_pct:
        findings.append(
            LintFinding(
                "LOW_DIRECT_WIRE_RATIO",
                "ERROR",
                f"Direct continuous-wire ratio {direct_wire_pct:.1f}% < {th.min_direct_wire_pct:.1f}% "
                f"({direct_wired_pins}/{total_sig_pins} signal pins wired to peers). Replace local stubs with wires!",
            )
        )
    if len(island_mos_names) > th.max_island_mos:
        findings.append(
            LintFinding(
                "ISLAND_MOS_DETECTED",
                "ERROR",
                f"Found {len(island_mos_names)} floating/stub-only island MOS device(s): {island_mos_names[:8]}",
            )
        )
    if len(four_way_pts) > th.max_four_way_crossings:
        findings.append(
            LintFinding(
                "FOUR_WAY_CROSSING",
                "ERROR",
                f"Found {len(four_way_pts)} ambiguous 4-way '+' wire crossing(s); use staggered 3-way T-junctions.",
            )
        )
    if len(pierce_hits) > th.max_wire_through_symbol:
        findings.append(
            LintFinding(
                "WIRE_THROUGH_SYMBOL",
                "ERROR",
                f"Found {len(pierce_hits)} wire segment(s) piercing unrelated device bodies: {pierce_hits[:6]}",
            )
        )
    if len(port_on_junc) > th.max_port_on_junction:
        findings.append(
            LintFinding(
                "VISUAL_PORT_ON_JUNCTION",
                "ERROR",
                f"Formal Port(s) placed directly on a wire junction: {port_on_junc}; pull a short stub off the trunk.",
            )
        )
    if util_pct < th.min_area_utilization_pct:
        findings.append(
            LintFinding(
                "LOOSE_LAYOUT_UTILIZATION",
                "ERROR",
                f"Area utilization {util_pct:.1f}% < {th.min_area_utilization_pct:.1f}% (target 36-45%); compact groups.",
            )
        )
    if aspect > th.max_aspect_ratio:
        findings.append(
            LintFinding(
                "EXCESSIVE_ASPECT_RATIO",
                "ERROR",
                f"Aspect ratio {aspect:.2f}:1 > {th.max_aspect_ratio:.1f}:1; fold layout or split into sub-Cells.",
            )
        )
    if not mirror_ok:
        findings.append(
            LintFinding(
                "NO_MIRROR_SYMMETRY",
                "WARN",
                f"Cell has {len(mos_parts)} MOS devices but 0 horizontally mirrored (`MY`) devices; check diff-pair/mirror symmetry.",
            )
        )
    if len(parts) > th.max_single_page_analog_parts:
        findings.append(
            LintFinding(
                "SINGLE_PAGE_COMPLEXITY",
                "WARN",
                f"Cell has {len(parts)} parts (> {th.max_single_page_analog_parts}); consider hierarchical sub-Cell decomposition.",
            )
        )

    passed = not any(f.severity == "ERROR" for f in findings)
    return LintReport(cell=cell, passed=passed, metrics=metrics, findings=findings)


def format_lint_report(rep: LintReport) -> str:
    status = "PASS" if rep.passed else "FAIL"
    m = rep.metrics
    lines = [
        f"[OA Readability Lint] {rep.cell}: {status}",
        f"  Direct Wire : {m['direct_wire_pct']}% ({m['direct_wired_pins']}/{m['sig_pins']} pins) | Island MOS: {m['island_mos_count']}",
        f"  Geometry    : Util={m['area_utilization_pct']}% | Aspect={m['aspect_ratio']}:1 | MOS={m['n_mos']} (MY={m['mirrored_mos']})",
        f"  Topology    : 4-Way={m['four_way_crossings']} | WireThruSym={m['wire_through_symbol']} | PortOnJunc={m['port_on_junction']} | Labels/Part={m['labels_per_part']}",
    ]
    for f in rep.findings:
        lines.append(f"  [{f.severity}] {f.code}: {f.message}")
    return "\n".join(lines)


# Read-only Virtuoso SKILL extractor: dumps live OA schematic geometry using true
# transformed ("device" "drawing") graphic body bBoxes (excluding PAS CDF parameter text blocks!)
OA_EXTRACT_READABILITY_SKILL = r'''
procedure(_schKitExtractReadability(lib cell @optional (view "schematic"))
  let((cv insts wires ports lbl)
    cv = dbOpenCellViewByType(lib cell view nil "r")
    unless(cv error("Cannot open %s/%s/%s" lib cell view))
    unwindProtect(progn(
    insts = nil
    ports = nil
    foreach(inst cv~>instances
      if(inst~>pin then
        ports = cons(list(inst~>pin~>term~>name inst~>xy) ports)
      else
        let((pmap bx0 by0 bx1 by1 hasDev dbb bodyBB)
          pmap = nil
          foreach(tm inst~>master~>terminals
            unless(length(tm~>pins) == 1 && length(car(tm~>pins)~>figs) == 1
              error("Cannot determine a unique pin position for %s.%s" inst~>name tm~>name))
            let((bb lcx lcy wpt)
                bb = car(car(tm~>pins)~>figs)~>bBox
                lcx = (caar(bb) + caadr(bb)) / 2.0
                lcy = (cadar(bb) + cadadr(bb)) / 2.0
                wpt = dbTransformPoint(list(lcx lcy) inst~>transform)
                pmap = cons(list(tm~>name wpt) pmap)))
          bx0 = 1e9 by0 = 1e9 bx1 = -1e9 by1 = -1e9
          hasDev = nil
          when(inst~>master
            foreach(sh inst~>master~>shapes
              when(sh~>layerName == "device" && sh~>purpose == "drawing" && sh~>objType != "label" && sh~>bBox
                dbb = dbTransformBBox(sh~>bBox inst~>transform)
                hasDev = t
                when(caar(dbb) < bx0 bx0 = caar(dbb))
                when(cadar(dbb) < by0 by0 = cadar(dbb))
                when(caadr(dbb) > bx1 bx1 = caadr(dbb))
                when(cadadr(dbb) > by1 by1 = cadadr(dbb)))))
          bodyBB = if(hasDev list(list(bx0 by0) list(bx1 by1)) inst~>bBox)
          insts = cons(list(inst~>name inst~>libName inst~>cellName inst~>xy inst~>orient bodyBB reverse(pmap)) insts))))
    wires = nil
    foreach(sh cv~>shapes
      when(sh~>layerName == "wire" && (sh~>objType == "line" || sh~>objType == "path")
        lbl = nil
        foreach(ch sh~>children
          when(ch~>objType == "label" lbl = ch~>theLabel))
        wires = cons(list(sh~>points sh~>net~>name lbl) wires)))
    let((res)
      res = list(list("cell" cell) list("instances" reverse(insts)) list("wires" reverse(wires)) list("ports" reverse(ports)))
      res))
    dbClose(cv))))
'''


def main(argv: Sequence[str]) -> int:
    if len(argv) < 2:
        print("Usage: python -m sch_kit.lint <snapshot.json>")
        return 2
    snap = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    rep = evaluate_readability(snap)
    print(format_lint_report(rep))
    return 0 if rep.passed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
