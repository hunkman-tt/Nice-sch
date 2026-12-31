"""v3 Teaching-Grade First-Pass Schematic Primitives & Verification Guards (`sch_kit/teaching.py`).

Provides Cadence Virtuoso IC617/IC618-safe teaching annotation builders and pre-flight / OA
connectivity verification helpers so every new schematic is built right on Pass #1:
  1. `min_legible_height()`   : Exact IC617 1920x1100 Zoom-Fit anti-culling (<5 px) font sizing.
  2. `assert_stick_ascii()`   : Rejects non-ASCII glyphs silently dropped by IC617 `stick` font.
  3. `TeachingAnnotator`      : One-line builders for white dashed boxes (`text/drawing1`),
                                yellow titles/flow arrows/sub-row banners (`annotate/drawing4`),
                                overhead dashed feedback arrows, and 2x2 bottom Study Guide panels.
  4. `check_collisions_offline()` : <5 ms pre-flight detector for pin shorts & wire-end collisions.
  5. `extract_connectivity_skill()` & `compare_oa_connectivity()` : OA terminals, effective CDF and
                                    `noConn` partner equivalence verifier vs `schematic_bak_orig`.
"""
from __future__ import annotations

import math
import json
import re
from typing import Any, Iterable, Sequence, Mapping
from .skill_io import name as oa_name, quote, number

# IC617 stick font average glyph advance width as a fraction of text height
STICK_CHAR_WIDTH_RATIO = 0.94


def px_per_inch(
    sheet_w: float,
    sheet_h: float,
    img_w: int = 1920,
    img_h: int = 1100,
    zoom_margin: float = 0.90,
) -> float:
    """Return rendered pixels per schematic inch under IC617 `schZoomFit(1.0 zoom_margin)`."""
    if sheet_w <= 0 or sheet_h <= 0:
        raise ValueError(f"sheet_w and sheet_h must be positive, got ({sheet_w}, {sheet_h})")
    return min((img_w * zoom_margin) / float(sheet_w), (img_h * zoom_margin) / float(sheet_h))


def min_legible_height(
    sheet_w: float,
    sheet_h: float,
    min_px: float = 5.5,
    img_w: int = 1920,
    img_h: int = 1100,
    zoom_margin: float = 0.90,
) -> float:
    """Minimum schematic `stick` text height (inches) that avoids IC617 <5 px Zoom-Fit culling."""
    ppi = px_per_inch(sheet_w, sheet_h, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
    # Round up cleanly to 0.01 in so generated SKILL stays readable
    return math.ceil(100 * min_px / ppi) / 100


def assert_stick_ascii(text: str) -> str:
    """Ensure `text` uses printable ASCII only (IC617 `stick` font silently drops Unicode)."""
    bad = [ch for ch in text if ord(ch) < 32 or ord(ch) > 126]
    if bad:
        uniq = "".join(sorted(set(bad)))
        raise ValueError(
            f"Non-ASCII character(s) {uniq!r} in Virtuoso stick label {text!r}. "
            "IC617 stick font silently drops Unicode (e.g., overline, +/-, ->, <=, u); use pure ASCII."
        )
    return text


class TeachingAnnotator:
    """Composable non-electrical annotation emitter for v3 Teaching-Grade Virtuoso schematics.

    Layer / purpose mapping (check against the target display.drf):
      - Dashed functional boxes & overhead feedback arrows : `text/drawing1`
      - Yellow titles, block headers, arrows & sub-banners : `annotate/drawing4`
      - Body notes, truth tables, equations & ASCII waves  : `text/drawing`
    """

    def __init__(
        self,
        sheet_w: float,
        sheet_h: float,
        strict_ascii: bool = True,
        img_w: int = 1920,
        img_h: int = 1100,
        zoom_margin: float = 0.90,
    ) -> None:
        self.sheet_w = float(sheet_w)
        self.sheet_h = float(sheet_h)
        self.strict_ascii = strict_ascii
        self.ppi = px_per_inch(sheet_w, sheet_h, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
        self.h_banner = min_legible_height(sheet_w, sheet_h, min_px=5.5, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
        self.h_body = min_legible_height(sheet_w, sheet_h, min_px=5.5, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
        self.h_box_title = min_legible_height(sheet_w, sheet_h, min_px=6.0, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
        self.h_title = min_legible_height(sheet_w, sheet_h, min_px=7.2, img_w=img_w, img_h=img_h, zoom_margin=zoom_margin)
        self._lines: list[str] = []

    def _clean(self, text: str) -> str:
        return assert_stick_ascii(text) if self.strict_ascii else text

    def _enforce_height(self, height: float | None, default: float) -> float:
        h = default if height is None else float(height)
        return max(h, self.h_body)

    def label(self, layer: str, purpose: str, x: float, y: float, text: str, height: float | None = None) -> None:
        clean = self._clean(text)
        h = self._enforce_height(height, self.h_body)
        esc = quote(clean)
        self._lines.append(
            f'dbCreateLabel(cv list({oa_name(layer)} {oa_name(purpose)}) list({number(x)} {number(y)}) {esc} "lowerLeft" "R0" "stick" {number(h)})'
        )

    def rect_dashed(self, x0: float, y0: float, x1: float, y1: float) -> None:
        self._lines.append(
            f'dbCreateRect(cv list("text" "drawing1") list(list({x0:g} {y0:g}) list({x1:g} {y1:g})))'
        )

    def line(self, layer: str, purpose: str, pts: Sequence[tuple[float, float]]) -> None:
        pstr = " ".join(f"list({number(x)} {number(y)})" for x, y in pts)
        self._lines.append(f'dbCreateLine(cv list({oa_name(layer)} {oa_name(purpose)}) list({pstr}))')

    def title(self, x: float, y: float, main_text: str, sub_text: str | None = None,
              h_main: float | None = None, h_sub: float | None = None) -> None:
        hm = self._enforce_height(h_main, self.h_title)
        self.label("annotate", "drawing4", x, y, main_text, height=hm)
        if sub_text:
            hs = self._enforce_height(h_sub, self.h_body)
            self.label("text", "drawing", x, round(y - hm * 1.95, 4), sub_text, height=hs)

    def box(
        self,
        x0: float,
        y0: float,
        x1: float,
        y1: float,
        title: str | None = None,
        title_y: float | None = None,
        title_dx: float = 0.40,
        h_title: float | None = None,
    ) -> None:
        """Draw a white dashed functional box (`text/drawing1`) with optional yellow header."""
        self.rect_dashed(x0, y0, x1, y1)
        if title:
            ht = self._enforce_height(h_title, self.h_box_title)
            ty = round(y1 + ht * 0.45, 4) if title_y is None else title_y
            self.label("annotate", "drawing4", x0 + title_dx, ty, title, height=ht)

    def flow_arrow(self, x0: float, x1: float, y: float, head: float | None = None,
                   layer: str = "annotate", purpose: str = "drawing4") -> None:
        """Draw a horizontal forward signal-flow arrow between functional boxes."""
        hd = round(max(0.25, self.h_box_title * 0.85), 3) if head is None else float(head)
        self.line(layer, purpose, [(x0, y), (x1, y)])
        sgn = 1.0 if x1 >= x0 else -1.0
        self.line(layer, purpose, [(x1 - sgn * hd, y + hd * 0.55), (x1, y), (x1 - sgn * hd, y - hd * 0.55)])

    def feedback_arrow(
        self,
        pts: Sequence[tuple[float, float]],
        label: str | None = None,
        label_xy: tuple[float, float] | None = None,
        head: float | None = None,
        layer: str = "text",
        purpose: str = "drawing1",
    ) -> None:
        """Draw an overhead/under-rail orthogonal feedback arrow with arrowhead & optional label."""
        if len(pts) < 2:
            raise ValueError("feedback_arrow requires at least 2 points")
        hd = round(max(0.30, self.h_box_title * 0.90), 3) if head is None else float(head)
        self.line(layer, purpose, pts)
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        if abs(x1 - x0) >= abs(y1 - y0):
            sgn = 1.0 if x1 >= x0 else -1.0
            self.line(layer, purpose, [(x1 - sgn * hd, y1 + hd * 0.55), (x1, y1), (x1 - sgn * hd, y1 - hd * 0.55)])
        else:
            sgn = 1.0 if y1 >= y0 else -1.0
            self.line(layer, purpose, [(x1 - hd * 0.55, y1 - sgn * hd), (x1, y1), (x1 + hd * 0.55, y1 - sgn * hd)])
        if label:
            lx, ly = label_xy if label_xy is not None else ((pts[0][0] + pts[-1][0]) / 2.0, max(p[1] for p in pts))
            self.label("text", "drawing", lx, ly, label, height=self.h_banner)

    def sub_banner(self, x: float, y: float, text: str, height: float | None = None) -> None:
        """Place an in-circuit yellow sub-row banner `(1A)..(5D)` above a gate/device row."""
        self.label("annotate", "drawing4", x, y, text, height=self._enforce_height(height, self.h_banner))

    def guide_panel(
        self,
        x0: float,
        y_top: float,
        x1: float,
        y_bot: float,
        title: str,
        body_lines: Sequence[str],
        h_title: float | None = None,
        h_body: float | None = None,
        line_pitch: float | None = None,
    ) -> None:
        """Draw a structured Study Guide panel with header rule and anti-culling body lines."""
        ht = self._enforce_height(h_title, self.h_box_title)
        hb = self._enforce_height(h_body, self.h_body)
        pitch = round(hb * 2.25, 4) if line_pitch is None else float(line_pitch)
        pad_x = round(max(0.35, hb * 1.4), 3)

        self.rect_dashed(x0, y_bot, x1, y_top)
        self.label("annotate", "drawing4", x0 + pad_x, round(y_top - ht * 1.95, 4), title, height=ht)
        sep_y = round(y_top - ht * 2.55, 4)
        self.line("text", "drawing1", [(x0 + pad_x * 0.5, sep_y), (x1 - pad_x * 0.5, sep_y)])

        y_cursor = round(sep_y - hb * 1.75, 4)
        for row in body_lines:
            self.label("text", "drawing", x0 + pad_x, y_cursor, row, height=hb)
            y_cursor = round(y_cursor - pitch, 4)

    def guide_grid_2x2(
        self,
        x0: float,
        y_top: float,
        x1: float,
        y_bot: float,
        panels: Sequence[tuple[str, Sequence[str]]],
        gap_x: float = 2.0,
        gap_y: float = 1.5,
        h_title: float | None = None,
        h_body: float | None = None,
    ) -> None:
        """Draw 4 panels in a balanced 2x2 grid below VSS: [TL, TR, BL, BR]."""
        if len(panels) != 4:
            raise ValueError(f"guide_grid_2x2 expects exactly 4 panels, got {len(panels)}")
        xm = round((x0 + x1) / 2.0, 4)
        ym = round((y_top + y_bot) / 2.0, 4)
        gx = gap_x / 2.0
        gy = gap_y / 2.0
        coords = [
            (x0, y_top, xm - gx, ym + gy),
            (xm + gx, y_top, x1, ym + gy),
            (x0, ym - gy, xm - gx, y_bot),
            (xm + gx, ym - gy, x1, y_bot),
        ]
        for (px0, pyt, px1, pyb), (ptitle, plines) in zip(coords, panels):
            self.guide_panel(px0, pyt, px1, pyb, ptitle, plines, h_title=h_title, h_body=h_body)

    def emit_skill(self) -> str:
        return "\n".join(self._lines)


def check_collisions_offline(snap: dict[str, Any], tol: float = 1e-3) -> list[str]:
    """Fast (<5 ms) pre-flight check catching pin shorts and wire-endpoint collisions on different nets."""
    segs = [
        (w["points"][i], w["points"][i + 1], w.get("net"))
        for w in snap.get("wires", [])
        for i in range(len(w["points"]) - 1)
    ]

    def on_seg(p: Sequence[float], a: Sequence[float], b: Sequence[float]) -> bool:
        return (
            (abs(a[0] - b[0]) < tol and abs(p[0] - a[0]) < tol and min(a[1], b[1]) - tol <= p[1] <= max(a[1], b[1]) + tol)
            or (abs(a[1] - b[1]) < tol and abs(p[1] - a[1]) < tol and min(a[0], b[0]) - tol <= p[0] <= max(a[0], b[0]) + tol)
        )

    hits: list[str] = []
    for ins in snap.get("instances", []):
        for pn, pt in ins.get("pins", {}).items():
            nets = {n for a, b, n in segs if n is not None and on_seg(pt, a, b)}
            if len(nets) > 1:
                hits.append(f"PIN_COLLISION {ins['name']}.{pn} at {tuple(pt)}: {sorted(nets)}")
    for p1, p2, n1 in segs:
        if n1 is None:
            continue
        for p in (p1, p2):
            for a, b, n2 in segs:
                if n2 is not None and n2 != n1 and on_seg(p, a, b):
                    hits.append(f"END_COLLISION {tuple(p)} ({n1}) hits ({n2}) [{tuple(a)}->{tuple(b)}]")
    conflicts, _ = wire_components(snap, tol)
    return list(dict.fromkeys(hits + conflicts))


def wire_components(snap, tol=1e-3):
    """Join wire ends, overlaps and T taps, never unmarked interior crossings."""
    from .lint import _pt_on_segment
    wires = snap.get("wires") or []
    parent = list(range(len(wires)))
    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    segments = [(i, a, b) for i, w in enumerate(wires)
                for a, b in zip(w["points"], w["points"][1:])]
    errors = []
    for i, a, b in segments:
        if abs(a[0]-b[0]) >= tol and abs(a[1]-b[1]) >= tol:
            errors.append(f"DIAGONAL_WIRE {a}->{b}")
        for j, c, d in segments:
            if i != j and (_pt_on_segment(a,c,d,tol) or _pt_on_segment(b,c,d,tol)):
                parent[find(i)] = find(j)
    # A terminal at an otherwise unconnected crossing contacts BOTH wires.
    contacts = {tuple(p) for ins in snap.get("instances") or [] for p in ins.get("pins", {}).values()}
    for pt in contacts:
        touched = [i for i,a,b in segments if _pt_on_segment(pt, a, b, tol)]
        for idx in touched[1:]:
            parent[find(idx)] = find(touched[0])
    names, physical = {}, set()
    for i, w in enumerate(wires):
        comp = find(i)
        names.setdefault(comp, set()).update(x for x in (w.get("net"), w.get("label")) if x)
        if w.get("label"):
            physical.add(comp)
    for port in snap.get("ports") or []:
        for i, a, b in segments:
            if _pt_on_segment(port["xy"], a,b,tol):
                names[find(i)].add(port["name"])
                physical.add(find(i))
    seen, auto_labels = {}, {}
    for comp, nets in names.items():
        if len(nets) > 1:
            errors.append(f"COMPONENT_SHORT wire {comp}: {sorted(nets)}")
        elif nets:
            net = next(iter(nets))
            if net in seen and (comp not in physical or seen[net] not in physical):
                errors.append(f"DISCONNECTED_NET {net}: use a continuous wire or explicit remote labels")
            seen[net] = comp
            if comp not in physical:
                auto_labels[comp] = net
    return errors, auto_labels


def extract_connectivity_skill(lib: str, cell: str, view: str) -> str:
    """Return read-only SKILL snippet extracting ports, instances, pin nets, and PAS CDF properties."""
    lib, cell, view = map(oa_name, (lib, cell, view))
    return f"""
    let((cv insts ports)
      cv = dbOpenCellViewByType({lib} {cell} {view} nil "r")
      unless(cv error("Cannot open %s/%s/%s" {lib} {cell} {view}))
      unwindProtect(progn(
      insts = nil
      foreach(inst cv~>instances
        unless(inst~>pin
        let((terms props cdf)
          terms = nil
          foreach(it inst~>instTerms
            terms = cons(list(it~>term~>name if(it~>net it~>net~>name "")) terms)
          )
          props = nil
          cdf = cdfGetInstCDF(inst)
          when(cdf
            foreach(param cdf~>parameters
              props = cons(list(param~>name sprintf(nil "%L" param~>value)) props)
              when(param~>paramType == "boolean"
                props = cons(list(strcat("@bool/" param~>name) "boolean") props))))
          foreach(p '("w" "l" "nf" "fingers" "m" "dc" "ac" "ampl" "freq" "r" "c" "value")
            let((v) v = dbGetPropByName(inst p)
              when(v && !assoc(p props) props = cons(list(p sprintf(nil "%L" v~>value)) props))
            )
          )
          props = cons(list("@view" inst~>viewName) props)
          props = cons(list("@numInst" sprintf(nil "%L" inst~>numInst)) props)
          insts = cons(list(inst~>name inst~>libName inst~>cellName terms props) insts)
        ))
      )
      ports = mapcar(lambda((tm) list(tm~>name list(tm~>direction tm~>numBits tm~>net~>name))) cv~>terminals)
      list(list("ports" ports) list("instances" insts)))
      dbClose(cv))
    )
    """


def _pairs(rows):
    if rows is None:  # SKILL nil
        return {}
    data = {}
    for name, value in rows:
        if name in data:
            raise ValueError(f"duplicate OA key {name}")
        data[name] = value
    return data


def _oa_snapshot(snapshot, require_params_prefixes: Sequence[str] | None = None):
    """Accept both bridge-decoded SKILL association lists and legacy dictionaries."""
    if isinstance(snapshot, (list, tuple)):
        fields = _pairs(snapshot)
        instances = {}
        for name, lib, cell, terms, props in fields["instances"] or []:
            if not lib or not cell or name in instances:
                raise ValueError(f"invalid or duplicate instance {name}")
            instances[name] = dict(master=f"{lib}/{cell}", terms=_pairs(terms), props=_pairs(props))
        snapshot = {"ports": _pairs(fields["ports"]), "instances": instances}
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get("ports"), dict):
        raise ValueError("missing ports map")
    if not isinstance(snapshot.get("instances"), dict) or not snapshot["instances"]:
        raise ValueError("missing or empty instance map")
    for pn, port in snapshot["ports"].items():
        if isinstance(port, (list, tuple)):
            if len(port) != 3 or not all(port):
                raise ValueError(f"missing port direction, width or net on {pn}")
        elif isinstance(port, dict):
            if not all(port.get(k) for k in ("direction","numBits","net")):
                raise ValueError(f"incomplete port {pn}")
        elif not isinstance(port, str) or not port:
            raise ValueError(f"missing port direction on {pn}")
    must_read = tuple(require_params_prefixes) if require_params_prefixes is not None else (
        "analogLib/vdc", "analogLib/idc", "analogLib/vpulse", "analogLib/ipulse",
    )
    for name, rec in snapshot["instances"].items():
        if (not isinstance(name, str) or not name or not isinstance(rec, dict) or not rec.get("master")
                or not isinstance(rec.get("terms"), dict) or not rec["terms"]
                or not isinstance(rec.get("props"), dict)):
            raise ValueError(f"invalid instance {name}")
        if any(not isinstance(pin, str) or not pin or not isinstance(net, str) or not net
               for pin, net in rec["terms"].items()):
            raise ValueError(f"missing terminal or net on {name}")
        if rec["master"] == "basic/noConn" and not rec["terms"].get("noConn"):
            raise ValueError(f"missing noConn net on {name}")
        if any(not isinstance(key, str) or not key for key in rec["props"]):
            raise ValueError(f"invalid parameter name on {name}")
        if must_read and rec["master"].startswith(must_read) and not any(
                not key.startswith("@") for key in rec["props"]):
            raise ValueError(f"missing device parameters on {name}")
    return snapshot


def compare_oa_connectivity(
    orig: dict[str, Any] | list,
    new: dict[str, Any] | list,
    cdf_keys: Iterable[str] | Mapping[str, Iterable[str]] | None = None,
    require_params_prefixes: Sequence[str] | None = None,
) -> list[str]:
    """Compare two extracted OA schematic connectivity snapshots (ports, instances, terms, noConn, CDF)."""
    try:
        orig = _oa_snapshot(orig, require_params_prefixes=require_params_prefixes)
        new = _oa_snapshot(new, require_params_prefixes=require_params_prefixes)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        return [f"INCOMPLETE: {exc}"]
    diffs: list[str] = []
    if orig.get("ports") != new.get("ports"):
        diffs.append(f"PORT_DIFF: orig={orig.get('ports')} new={new.get('ports')}")

    o_insts = orig.get("instances", {})
    n_insts = new.get("instances", {})
    orig_names, new_names = set(o_insts.keys()), set(n_insts.keys())
    if orig_names != new_names:
        diffs.append(f"INST_SET_DIFF: missing={sorted(orig_names - new_names)}, extra={sorted(new_names - orig_names)}")

    def noconn_partners(cmap: dict[str, Any]) -> dict[str, list[tuple[str, str]]]:
        out: dict[str, list[tuple[str, str]]] = {}
        for nm, rec in cmap.items():
            if rec.get("master") == "basic/noConn":
                net = rec.get("terms", {}).get("noConn")
                partners = [
                    (onm, tk)
                    for onm, orec in cmap.items()
                    if onm != nm
                    for tk, tn in orec.get("terms", {}).items()
                    if tn == net
                ]
                out[nm] = sorted(partners)
        return out

    if noconn_partners(o_insts) != noconn_partners(n_insts):
        diffs.append(f"NOCONN_DIFF: orig={noconn_partners(o_insts)} new={noconn_partners(n_insts)}")

    nc_nets_orig = {rec.get("terms", {}).get("noConn") for rec in o_insts.values() if rec.get("master") == "basic/noConn"}
    nc_nets_new = {rec.get("terms", {}).get("noConn") for rec in n_insts.values() if rec.get("master") == "basic/noConn"}

    required_keys = cdf_keys if isinstance(cdf_keys, Mapping) else tuple(cdf_keys or ())
    for name in sorted(orig_names & new_names):
        o, n = o_insts[name], n_insts[name]
        for field in ("view", "numInst"):
            if o.get(field) != n.get(field):
                diffs.append(f"{name}.{field}: {o.get(field)} != {n.get(field)}")
        if o.get("master") != n.get("master"):
            diffs.append(f"{name}: master {o.get('master')} != {n.get('master')}")
        if o.get("master") != "basic/noConn":
            o_terms, n_terms = o.get("terms", {}), n.get("terms", {})
            for tk in sorted(set(o_terms) | set(n_terms)):
                ov, nv = o_terms.get(tk), n_terms.get(tk)
                if (ov in nc_nets_orig and nv in nc_nets_new
                        and re.fullmatch(r"net[0-9]+", ov) and re.fullmatch(r"net[0-9]+", nv)):
                    continue
                if ov != nv:
                    diffs.append(f"{name}.{tk}: {ov} != {nv}")
        o_props, n_props = o.get("props", {}), n.get("props", {})
        # A caller-supplied list cannot silently suppress other changed parameters.
        required = set(required_keys.get(o["master"], ()) if isinstance(required_keys, Mapping) else required_keys)
        for key in sorted(required):
            for side, props in (("orig", o_props), ("new", n_props)):
                if key not in props or props[key] is None:
                    diffs.append(f"INCOMPLETE: {side} {name}.{key} required")
        for pk in sorted(o_props.keys() | n_props.keys()):
            if (pk in o_props) != (pk in n_props) or type(o_props.get(pk)) is not type(n_props.get(pk)) or o_props.get(pk) != n_props.get(pk):
                diffs.append(f"{name}.{pk}: {o_props.get(pk)} != {n_props.get(pk)}")
    return diffs


def oa_to_manifest(snapshot):
    """Convert the enriched OA extractor result to the independent CLI format."""
    snap = _oa_snapshot(snapshot)
    pins, instances = {}, []
    for name, row in snap["ports"].items():
        if isinstance(row, dict):
            pins[name] = dict(row)
        elif isinstance(row, (list,tuple)) and len(row) == 3:
            pins[name] = dict(zip(("direction", "numBits", "net"), row))
        else:
            raise ValueError(f"{name}: need direction, numBits and net from the current extractor")
    for name, rec in snap["instances"].items():
        lib, cell = rec["master"].split("/", 1)
        params = dict(rec["props"])
        view = params.pop("@view", rec.get("view"))
        count = params.pop("@numInst", rec.get("numInst"))
        if not isinstance(view, str) or not view or not re.fullmatch(r"[1-9][0-9]*", str(count)):
            raise ValueError(f"{name}: missing OA view or multiplicity")
        for marker in [key for key in params if key.startswith("@bool/")]:
            key = marker[6:]
            if params.pop(marker) != "boolean" or params.get(key) not in ("t","nil"):
                raise ValueError(f"{name}: invalid OA boolean {key}")
            params[key] = params[key] == "t"
        for key, val in params.items():
            if isinstance(val, str) and val.startswith('"') and val.endswith('"'):
                params[key] = json.loads(val)
        instances.append(dict(name=name, lib=lib, cell=cell, view=view, numInst=int(count),
                              params=params, terms=rec["terms"]))
    return {"instances": instances, "pins": pins}
