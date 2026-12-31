"""Empirical Analog Schematic Motif Miner & Statistical Priors Trainer.

Trains data-driven layout/routing priors and a k-NN topology retrieval index directly
from the local Analog Canvas human-drawn schematic corpus (`analog_canvas_gold` +
`analog_canvas_corpus`):

  1. Parses EVERY schematic's placed instances (`coordinate`, `mirror`, `rotation`),
     physical continuous wire graph (`routes` + `connections.contacts`), and SPICE netlist
     (`M/Q/R/C/L` pin connectivity).
  2. Automatically mines 7 real analog subcircuit motifs from connectivity + geometry:
     - `diff_pair`          : same-type MOS sharing non-rail Source, distinct G & D
     - `current_mirror`     : same-type MOS sharing Gate & Source (with >=1 diode or bank)
     - `cascode_stack`      : same-type MOS stacked D-to-S on degree-2 internal node
     - `cross_coupled_pair` : same-type MOS with M1.G==M2.D and M2.G==M1.D
     - `cmos_inverter`      : PMOS + NMOS sharing Gate and Drain
     - `bjt_pair`           : two BJTs sharing Base or Emitter
     - `res_divider`        : two series resistors sharing a non-rail tap node
  3. Computes empirical distributions (P10/P25/Median/P75/P90) per motif & per category
     and converts normalized device-height (`H=40`) spacings to Virtuoso inches.
  4. Emits lightweight, Git-tracked trained artifacts (NO raw third-party schematics):
     - `scripts/sch_kit/learned_priors.json`
     - `scripts/sch_kit/corpus_index.json`
"""
from __future__ import annotations

import json
import math
import re
import statistics
import tempfile
from datetime import date
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

BASE_ROOT = Path(__file__).resolve().parents[2]
GOLD_DIR = BASE_ROOT / "data" / "analog_canvas_gold"
CORPUS_DIR = BASE_ROOT / "data" / "analog_canvas_corpus"
OUT_PRIORS = Path(__file__).resolve().parent / "learned_priors.json"
OUT_INDEX = Path(__file__).resolve().parent / "corpus_index.json"

POWER_TYPES = {
    "vdd", "vss", "gnd", "ground", "supply", "power", "port", "port-filled",
    "label", "net-label", "probe", "vsource", "isource", "vdc", "idc", "vpulse", "vsin",
}
RAIL_NAMES = {"0", "gnd", "gnd!", "vss", "vdd", "avdd", "avss", "dvdd", "dvss", "vcc", "vee", "vbat", "vin_pwr", "vline"}
AC_H = 40.0       # Analog Canvas MOS body height
AC_P = 60.0       # Analog Canvas standard device pitch (1.5 H)
VIRT_H_IN = 0.75  # Effective Virtuoso spacing height unit (includes CDF label room -> 1P = 1.125-1.5in)


def _quantiles(vals: Sequence[float]) -> Dict[str, float]:
    if not vals:
        return {"n": 0, "p10": 0.0, "p25": 0.0, "median": 0.0, "p75": 0.0, "p90": 0.0, "mean": 0.0}
    s = sorted(float(v) for v in vals)
    n = len(s)

    def pct(p: float) -> float:
        idx = p * (n - 1)
        lo = int(math.floor(idx))
        hi = min(n - 1, lo + 1)
        frac = idx - lo
        return s[lo] + frac * (s[hi] - s[lo])

    return {
        "n": n,
        "p10": round(pct(0.10), 2),
        "p25": round(pct(0.25), 2),
        "median": round(pct(0.50), 2),
        "p75": round(pct(0.75), 2),
        "p90": round(pct(0.90), 2),
        "mean": round(statistics.mean(s), 2),
    }


def _classify_title(title: str, tags: Sequence[str], fallback: str = "9_other_analog") -> str:
    t = (title + " " + " ".join(tags)).lower()
    if any(k in t for k in ("cmfb", "common-mode feedback", "共模反馈")):
        return "2_cmfb_diff"
    if any(k in t for k in ("bandgap", "bgr", "ptat", "ctat", "current mirror", "current reference", "beta-multiplier", "wide-swing", "self-biased current", "start-up", "constant-transconductance", "bias circuit", "bias generator", "voltage reference", "带隙", "基准", "电流镜", "偏置")):
        if not any(k in t for k in ("two-stage op", "op-amp", "opamp", "folded-cascode", "folded cascode", "ldo", "comparator", "运放")):
            return "1_bgr_bias"
    if any(k in t for k in ("comparator", "strongarm", "double-tail", "latched", "hysteresis", "schmitt", "比较器", "滞回", "施密特")):
        return "4_comparator_latch"
    if any(k in t for k in ("ldo", "regulator", "charge pump", "charge-pump", "buck", "boost", "dc-dc", "switched-capacitor", "switched capacitor", "bootstrapped", "level shifter", "power switch", "gate driver", "rectifier", "clamp", "esd", "pass device", "稳压", "电荷泵", "电平")):
        return "5_ldo_pwr_cp_sw"
    if any(k in t for k in ("op-amp", "opamp", "op amp", "ota", "folded-cascode", "folded cascode", "telescopic", "differential amplifier", "cascode amplifier", "two-stage amplifier", "miller", "class-ab", "class ab", "rail-to-rail", "instrumentation amplifier", "transimpedance", "tia", "buffer", "source follower", "unfolded-cascode", "运放", "放大器", "共源共栅")):
        return "3_opamp_ota_amp"
    if any(k in t for k in ("oscillator", "vco", "pll", "dll", "ring", "relaxation", "multivibrator", "delay", "clock", "por", "power-on", "ramp", "timer", "divider", "prescaler", "phase detector", "pfd", "current-starved", "振荡", "锁相", "延时")):
        return "6_osc_vco_pll_clk"
    if any(k in t for k in ("adc", "dac", "sar", "sample-and-hold", "sample and hold", "track-and-hold", "s&h", "integrator", "sigma-delta", "delta-sigma", "gm-c", "filter", "biquad", "sallen-key", "active filter", "采样", "滤波", "积分")):
        return "7_data_conv_filter"
    if any(k in t for k in ("lna", "mixer", "gilbert", "power amplifier", "rf ", "cascode lna", "balun", "modulator", "demodulator", "attenuator", "混频", "低噪")):
        return "8_rf_lna_mixer"
    return fallback


def _is_rail(net: str) -> bool:
    nl = net.strip().lower()
    return nl in RAIL_NAMES or nl.startswith("vdd") or nl.startswith("vss") or nl.startswith("gnd") or nl.startswith("vcc")


def parse_spice_devices(spice_text: str, skipped: Optional[List[str]] = None) -> Dict[str, Dict[str, Any]]:
    """Parse DUT SPICE instances (M/XM, Q/XQ, R/XR, C/XC, L/XL) across both top-level and `.subckt dut`."""
    joined_lines: List[str] = []
    for raw_line in (spice_text or "").splitlines():
        s = raw_line.strip()
        if not s or s.startswith(("*","//",";")):
            continue
        if s.startswith("+") and joined_lines:
            joined_lines[-1] += " " + s[1:].strip()
        else:
            joined_lines.append(s)

    # Split into top-level lines and named .subckt blocks; pick DUT subckt (last non-icm_ subckt) or top-level
    top_lines: List[str] = []
    subckts: List[Tuple[str, List[str]]] = []
    cur_name: Optional[str] = None
    cur_body: List[str] = []
    for line in joined_lines:
        low = line.lower()
        if low.startswith((".subckt ", "subckt ")):
            toks = line.replace("(", " ").replace(")", " ").split()
            cur_name = toks[1] if len(toks) > 1 else "anon"
            cur_body = []
        elif low.startswith((".ends","ends")):
            if cur_name is not None:
                subckts.append((cur_name, cur_body))
                cur_name = None
                cur_body = []
        elif cur_name is not None:
            cur_body.append(line)
        else:
            top_lines.append(line)

    # Prefer explicit `dut`/`Main` subckt, else last non-behavioral `icm_*` subckt, else top-level
    target_lines: List[str] = []
    non_icm = [(nm, b) for nm, b in subckts if not nm.lower().startswith("icm_")]
    if non_icm:
        # Prefer block named 'dut' or 'main' if present, else merge all non-icm blocks (or last)
        named_dut = [b for nm, b in non_icm if nm.lower() in ("dut", "main", "top")]
        target_lines = named_dut[-1] if named_dut else non_icm[-1][1]
    else:
        target_lines = top_lines

    devs: Dict[str, Dict[str, Any]] = {}
    for line in target_lines:
        low = line.lower()
        if low.startswith((".", "simulator ", "parameters ", "include ", "global ", "model ")):
            continue
        toks = line.replace("(", " ").replace(")", " ").split()
        if len(toks) < 3:
            continue
        raw_name = toks[0]
        up = raw_name.upper()
        if raw_name in devs:
            raise ValueError(f"Duplicate instance name {raw_name}")
        # Match model tokens with explicit node counts. Do not turn XM1 into M1.
        nodes = re.match(r"^\S+\s*\(([^()]*)\)\s*(\S+)", line)
        arity = len(nodes.group(1).split()) if nodes else 4
        if not nodes and len(toks) >= 5 and (len(toks) == 5 or "=" in toks[5]):
            arity = 3
        model = toks[arity + 1].lower() if arity in (3,4) and len(toks) >= arity+2 else ""
        is_p = model.startswith("p") or any(token in model for token in ("pmos", "pfet", "pch"))
        is_n = model.startswith("n") or any(token in model for token in ("nmos", "nfet", "nch"))
        if (up.startswith(("M", "XM", "I", "X")) and model and (is_p != is_n)
                and not model.startswith(("isource", "port", "pulse", "pwl"))):
            rec = {"kind": "pmos" if is_p else "nmos", "D": toks[1], "G": toks[2], "S": toks[3], "model": model}
            if arity == 4:
                rec["B"] = toks[4]
            devs[raw_name] = rec
        elif up.startswith(("XQ", "Q")) and len(toks) >= 5:
            devs[raw_name] = {"kind": "bjt", "C": toks[1], "B": toks[2], "E": toks[3]}
        elif up.startswith(("R","XR","C","XC","L","XL")) and len(toks) >= 4:
            k = {"R":"res","C":"cap","L":"ind"}[up[1] if up.startswith("X") else up[0]]
            devs[raw_name] = {"kind": k, "N1": toks[1], "N2": toks[2]}
        elif skipped is not None:
            skipped.append(raw_name)
    return devs


def _orient_tag(inst: Dict[str, Any]) -> str:
    mir = inst.get("mirror")
    rot = inst.get("rotation") or 0
    is_my = mir in ("horizontal", "x", "MY", True)
    is_mx = mir in ("vertical", "y", "MX")
    if is_my:
        return "MY"
    if is_mx:
        return "MX"
    if rot in (90, -270, "90"):
        return "R90"
    if rot in (180, -180, "180"):
        return "R180"
    if rot in (270, -90, "270"):
        return "R270"
    return "R0"


def _resolve_inst_lookup(doc: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    lut: Dict[str, Dict[str, Any]] = {}
    for ins in doc.get("instances") or []:
        for k in (ins.get("name"), ins.get("id")):
            if k:
                lut[str(k)] = ins
                lut[str(k).upper()] = ins
    return lut


def _match_inst(spice_name: str, lut: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if spice_name in lut:
        return lut[spice_name]
    su = spice_name.upper()
    if su in lut:
        return lut[su]
    # Analog Canvas SPICE exporter sometimes prepends M/R/C/Q to names like "M_M1" or "MM1"
    if len(spice_name) > 1 and spice_name[1:] in lut:
        return lut[spice_name[1:]]
    if len(su) > 1 and su[1:] in lut:
        return lut[su[1:]]
    return None


def analyze_and_mine_circuit(raw: Dict[str, Any], fallback_cat: str, cid: str) -> Optional[Dict[str, Any]]:
    inner = raw.get("result") if isinstance(raw.get("result"), dict) and "projectCode" in raw.get("result") else raw
    ent = inner.get("entry") or {}
    pc = inner.get("projectCode")
    if isinstance(pc, str):
        try:
            pc = json.loads(pc)
        except Exception:
            return None
    if not isinstance(pc, dict):
        return None
    doc = pc["documents"][0] if "documents" in pc and pc["documents"] else pc
    if not isinstance(doc, dict):
        return None

    insts = doc.get("instances") or []
    routes = doc.get("routes") or []
    conns = doc.get("connections") or {}
    contacts = conns.get("contacts") or [] if isinstance(conns, dict) else []
    junctions = doc.get("junctions") or []
    nets = doc.get("nets") or []

    parts, mos_parts = [], []
    n_nmos = n_pmos = n_bjt = n_res = n_cap = n_ind = 0
    for ins in insts:
        t = (ins.get("type") or "").lower()
        is_pwr = any(pt == t or t.startswith(pt + "-") or t.endswith("-" + pt) for pt in POWER_TYPES)
        if not is_pwr:
            parts.append(ins)
        if "nmos" in t or "nfet" in t:
            mos_parts.append(ins)
            n_nmos += 1
        elif "pmos" in t or "pfet" in t:
            mos_parts.append(ins)
            n_pmos += 1
        elif "npn" in t or "pnp" in t or "bjt" in t:
            n_bjt += 1
        elif "res" in t:
            n_res += 1
        elif "cap" in t:
            n_cap += 1
        elif "ind" in t:
            n_ind += 1

    if len(parts) < 3:
        return None

    # Physical continuous-wire graph (routes + pin contacts)
    parent: Dict[Tuple[str, ...], Tuple[str, ...]] = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    def ep_key(obj):
        if not isinstance(obj, dict):
            return None
        if "terminal" in obj and isinstance(obj["terminal"], list) and len(obj["terminal"]) >= 2:
            return ("T", str(obj["terminal"][0]), str(obj["terminal"][1]))
        if "junction" in obj:
            return ("J", str(obj["junction"]))
        return None

    wired_terms = set()
    route_count = 0
    for rt in routes:
        eps = [k for k in (ep_key(c) for c in ([rt.get("start"), rt.get("end")] + list(rt.get("legs") or []))) if k]
        if len(eps) >= 2:
            route_count += 1
            for k in eps[1:]:
                union(eps[0], k)
            for k in eps:
                if k[0] == "T":
                    wired_terms.add((k[1], k[2]))
    for grp in contacts:
        if isinstance(grp, list):
            eps = [e for e in (ep_key(x) for x in grp) if e]
            if len(eps) >= 2:
                for k in eps[1:]:
                    union(eps[0], k)
                for k in eps:
                    if k[0] == "T":
                        wired_terms.add((k[1], k[2]))

    comp_terms = defaultdict(set)
    for k in list(parent.keys()):
        if k[0] == "T":
            comp_terms[find(k)].add((k[1], k[2]))

    mos_ids = {ins.get("id") or ins.get("name") for ins in mos_parts}
    sig_pins = direct_pins = island_mos = 0
    for ins in parts:
        iid = ins.get("id") or ins.get("name")
        my_pins = [p for (i, p) in wired_terms if i == iid and p.upper() != "B"]
        if not my_pins:
            if iid in mos_ids:
                island_mos += 1
            continue
        linked = 0
        for p in my_pins:
            sig_pins += 1
            r = find(("T", iid, p))
            if any(i2 != iid for (i2, _) in comp_terms[r]):
                direct_pins += 1
                linked += 1
        if iid in mos_ids and linked == 0:
            island_mos += 1

    direct_wire_pct = (100.0 * direct_pins / sig_pins) if sig_pins > 0 else 0.0
    coords = [(float(ins["coordinate"][0]), float(ins["coordinate"][1])) for ins in parts if isinstance(ins.get("coordinate"), list) and len(ins["coordinate"]) >= 2]
    if len(coords) < 2:
        return None
    xs, ys = [c[0] for c in coords], [c[1] for c in coords]
    bw, bh = max(xs) - min(xs), max(ys) - min(ys)
    util_pct = 100.0 * (len(coords) * 3600.0) / ((bw + 80.0) * (bh + 80.0))
    aspect = max(bw + 80.0, bh + 80.0) / max(1.0, min(bw + 80.0, bh + 80.0))
    med_nn = statistics.median(
        min(math.hypot(x1 - x2, y1 - y2) for j, (x2, y2) in enumerate(coords) if i != j)
        for i, (x1, y1) in enumerate(coords)
    )
    mirrored_mos = sum(1 for m in mos_parts if _orient_tag(m) == "MY")

    # ---- SPICE Subcircuit Motif Mining ----
    nl = inner.get("netlist")
    spice_text = nl.get("text", "") if isinstance(nl, dict) else str(nl or "")
    devs = parse_spice_devices(spice_text)
    lut = _resolve_inst_lookup(doc)

    # Map each SPICE device to placed coordinate + orientation
    placed_devs: Dict[str, Dict[str, Any]] = {}
    node_degree: Counter = Counter()
    for dname, info in devs.items():
        ins = _match_inst(dname, lut)
        if not ins and dname.upper().startswith("X") and dname[1:] not in devs:
            ins = _match_inst(dname[1:], lut)
        for pk in ("D", "G", "S", "C", "B", "E", "N1", "N2"):
            if pk in info:
                node_degree[info[pk]] += 1
        if ins and isinstance(ins.get("coordinate"), list) and len(ins["coordinate"]) >= 2:
            t_inst = (ins.get("type") or "").lower()
            kind = info["kind"]
            if "pmos" in t_inst or "pfet" in t_inst:
                kind = "pmos"
            elif "nmos" in t_inst or "nfet" in t_inst:
                kind = "nmos"
            placed_devs[dname] = {
                **info,
                "kind": kind,
                "x": float(ins["coordinate"][0]),
                "y": float(ins["coordinate"][1]),
                "orient": _orient_tag(ins),
            }

    mos_list = [(k, v) for k, v in placed_devs.items() if v["kind"] in ("nmos", "pmos")]
    res_list = [(k, v) for k, v in placed_devs.items() if v["kind"] == "res"]
    bjt_list = [(k, v) for k, v in placed_devs.items() if v["kind"] == "bjt"]

    mined: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Pairwise MOS motif detection
    for i in range(len(mos_list)):
        n1, d1 = mos_list[i]
        for j in range(i + 1, len(mos_list)):
            n2, d2 = mos_list[j]
            dx = abs(d2["x"] - d1["x"])
            dy = abs(d2["y"] - d1["y"])
            # Order left->right for orientation pair analysis
            left_d, right_d = (d1, d2) if d1["x"] <= d2["x"] else (d2, d1)
            opair = f"{left_d['orient']}+{right_d['orient']}"

            if d1["kind"] == d2["kind"]:
                # 1. Cross-coupled regenerative pair: M1.G == M2.D & M2.G == M1.D
                if d1["G"] == d2["D"] and d2["G"] == d1["D"] and d1["G"] != d2["G"]:
                    mined["cross_coupled_pair"].append({"dx": dx, "dy": dy, "opair": opair, "kind": d1["kind"]})
                    continue
                # 2. Differential pair: shared non-rail source, distinct gates & drains
                if d1["S"] == d2["S"] and not _is_rail(d1["S"]) and d1["G"] != d2["G"] and d1["D"] != d2["D"]:
                    # Filter out accidental distant matches
                    if dx <= 360 and dy <= 80:
                        mined["diff_pair"].append({"dx": dx, "dy": dy, "opair": opair, "kind": d1["kind"]})
                    continue
                # 3. Current mirror: shared gate & shared source, distinct drains (or one diode)
                if d1["G"] == d2["G"] and d1["S"] == d2["S"] and d1["D"] != d2["D"]:
                    has_diode = (d1["G"] == d1["D"]) or (d2["G"] == d2["D"])
                    if dx <= 360 and dy <= 80:
                        mined["current_mirror"].append({"dx": dx, "dy": dy, "opair": opair, "has_diode": has_diode, "kind": d1["kind"]})
                    continue
                # 4. Cascode / vertical series stack: D-to-S connection on low-degree node
                if (d1["S"] == d2["D"] and not _is_rail(d1["S"]) and node_degree[d1["S"]] <= 3) or (
                    d2["S"] == d1["D"] and not _is_rail(d2["S"]) and node_degree[d2["S"]] <= 3
                ):
                    if dy <= 240 and dx <= 120:
                        mined["cascode_stack"].append({"dx": dx, "dy": dy, "coaxial": dx <= 10.0, "kind": d1["kind"]})
                    continue
            else:
                # 5. CMOS Inverter / push-pull stage: PMOS & NMOS sharing Gate and Drain
                if d1["G"] == d2["G"] and d1["D"] == d2["D"] and dx <= 120 and dy <= 240:
                    mined["cmos_inverter"].append({"dx": dx, "dy": dy, "coaxial": dx <= 10.0, "opair": f"{d1['orient']}+{d2['orient']}"})

    # 6. BJT pair (Bandgap Q1/Q2 or diff BJT pair)
    for i in range(len(bjt_list)):
        _, q1 = bjt_list[i]
        for j in range(i + 1, len(bjt_list)):
            _, q2 = bjt_list[j]
            if (q1["B"] == q2["B"] or (q1["E"] == q2["E"] and not _is_rail(q1["E"]))) and abs(q2["x"] - q1["x"]) <= 360 and abs(q2["y"] - q1["y"]) <= 100:
                left_q, right_q = (q1, q2) if q1["x"] <= q2["x"] else (q2, q1)
                mined["bjt_pair"].append({"dx": abs(q2["x"] - q1["x"]), "dy": abs(q2["y"] - q1["y"]), "opair": f"{left_q['orient']}+{right_q['orient']}"})

    # 7. Series resistor divider
    for i in range(len(res_list)):
        _, r1 = res_list[i]
        for j in range(i + 1, len(res_list)):
            _, r2 = res_list[j]
            shared = ({r1["N1"], r1["N2"]} & {r2["N1"], r2["N2"]}) - RAIL_NAMES
            if shared and all(not _is_rail(sn) for sn in shared):
                dx = abs(r2["x"] - r1["x"])
                dy = abs(r2["y"] - r1["y"])
                if dx <= 240 and dy <= 240:
                    mined["res_divider"].append({"dx": dx, "dy": dy, "vertical": dx <= 15.0 and dy >= 30.0})

    # Map legacy v1 gold category names cleanly into the 8 canonical categories
    legacy_map = {
        "2_opamp_ota_cmfb": "3_opamp_ota_amp",
        "3_comparator_latch": "4_comparator_latch",
        "4_ldo_pwr_sw_cp": "5_ldo_pwr_cp_sw",
        "5_osc_clk_por": "6_osc_vco_pll_clk",
    }
    fb = legacy_map.get(fallback_cat, fallback_cat)
    title = ent.get("name") or ent.get("title") or doc.get("name") or cid
    tags = ent.get("tags") or []
    cat = _classify_title(title, tags, fb)
    return {
        "id": cid,
        "category": cat,
        "title": title,
        "tags": tags,
        "n_parts": len(parts),
        "n_mos": len(mos_parts),
        "n_nmos": n_nmos,
        "n_pmos": n_pmos,
        "n_bjt": n_bjt,
        "n_res": n_res,
        "n_cap": n_cap,
        "n_ind": n_ind,
        "mirrored_mos": mirrored_mos,
        "has_mirror": mirrored_mos > 0,
        "n_routes": route_count,
        "n_junctions": len(junctions),
        "n_net_labels": len(nets),
        "direct_wire_pct": round(direct_wire_pct, 1),
        "island_mos": island_mos,
        "util_pct": round(util_pct, 1),
        "aspect": round(aspect, 2),
        "med_nn": round(med_nn, 1),
        "med_nn_pitch": round(med_nn / AC_P, 2),
        "routes_per_part": round(route_count / max(1, len(parts)), 2),
        "labels_per_part": round(len(nets) / max(1, len(parts)), 2),
        "motif_counts": {k: len(v) for k, v in mined.items()},
        "mined_motifs": dict(mined),
    }


def _tokenize(text: str) -> List[str]:
    return sorted(set(re.findall(r"[a-z0-9][a-z0-9_-]{1,}", text.lower())))


def _publish(priors: dict, index: dict) -> None:
    """Stage the pair, preserve a recoverable previous generation, roll back on I/O failure."""
    entries = index["entries"]
    ids = {e["id"] for e in entries}
    counts = Counter(e["category"] for e in entries)
    if (not entries or len(ids) != len(entries) or not all(ids)
            or len(entries) != index["corpus_size"] or len(entries) != priors["corpus_size"]
            or counts != {k: v["count"] for k, v in priors["category_priors"].items()}
            or any(len(e["vec"]) != len(index["vec_fields"]) for e in entries)):
        raise ValueError("Invalid, empty or inconsistent topology corpus")
    if OUT_INDEX.exists() != OUT_PRIORS.exists():
        raise ValueError("Incomplete installed pair. Restore both files before training.")
    old = {}
    if OUT_INDEX.exists():
        old = {p: p.read_bytes() for p in (OUT_PRIORS, OUT_INDEX)}
        previous = json.loads(old[OUT_INDEX])
        baseline = json.loads(old[OUT_PRIORS])
        missing = {e["id"] for e in previous["entries"]} - ids
        lost = set(baseline["category_priors"]) - counts.keys()
        motifs = set(baseline["motif_priors"]) - priors["motif_priors"].keys()
        if (missing or lost or motifs or len(entries) < max(previous["corpus_size"], baseline["corpus_size"])):
            raise ValueError(f"Incomplete corpus: {len(missing)} missing IDs, lost categories {lost}, motifs {motifs}")
    with tempfile.TemporaryDirectory(dir=OUT_PRIORS.parent) as tmp:
        stage = Path(tmp)
        for target, data in ((OUT_PRIORS, priors), (OUT_INDEX, index)):
            candidate = stage / target.name
            candidate.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False,
                                            indent=2 if target == OUT_PRIORS else None), encoding="utf-8")
            if json.loads(candidate.read_bytes()) != data:
                raise ValueError(f"Staged JSON mismatch: {target}")
        for path, payload in old.items():
            backup = stage / (path.name + ".bak")
            backup.write_bytes(payload)
            backup.replace(path.with_name(backup.name))
        (stage / OUT_PRIORS.name).replace(OUT_PRIORS)
        try:
            (stage / OUT_INDEX.name).replace(OUT_INDEX)
        except OSError:
            if old:
                rollback = stage / OUT_PRIORS.name
                rollback.write_bytes(old[OUT_PRIORS])
                rollback.replace(OUT_PRIORS)
            else:
                OUT_PRIORS.unlink()
            raise


def train() -> Dict[str, Any]:
    # Collect deduplicated JSON files (prefer corpus, include all gold)
    files_by_id: Dict[str, Tuple[str, Path, str]] = {}
    for folder, tag in [(GOLD_DIR / "json", "gold"), (CORPUS_DIR / "json", "corpus")]:
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.json")):
            if "__" in p.name:
                cat, rest = p.name.split("__", 1)
                cid = rest.replace(".json", "")
            else:
                cat, cid = "9_other_analog", p.stem
            files_by_id[cid] = (cat, p, tag)

    if not files_by_id:
        raise ValueError("No source JSON in data/analog_canvas_{gold,corpus}/json. Existing indexes preserved.")
    records: List[Dict[str, Any]] = []
    motif_pool: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    by_cat: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for cid, (fcat, path, src_tag) in sorted(files_by_id.items()):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"Unreadable topology record: {path}") from exc
        rec = analyze_and_mine_circuit(raw, fcat, cid)
        if not rec:
            continue
        # Keep valid netlistable human-readable circuits (drop empty/unwired skeletons)
        if rec["n_routes"] < 3:
            continue
        # Attach local relative paths for retrieval
        png_cand_corp = CORPUS_DIR / "renders" / f"{fcat}__{cid}.png"
        render_rel = None
        for gp in (GOLD_DIR / "renders").glob(f"*__{cid}.png") if (GOLD_DIR / "renders").exists() else []:
            render_rel = gp.relative_to(BASE_ROOT).as_posix()
            break
        if not render_rel and png_cand_corp.exists():
            render_rel = png_cand_corp.relative_to(BASE_ROOT).as_posix()
        rec["local_json"] = path.relative_to(BASE_ROOT).as_posix()
        rec["local_render"] = render_rel
        rec["source_pool"] = src_tag

        for mk, mlist in rec["mined_motifs"].items():
            motif_pool[mk].extend(mlist)
        records.append(rec)
        by_cat[rec["category"]].append(rec)

    if not records:
        raise ValueError("No valid wired circuits. Existing indexes preserved.")

    # Aggregate global & per-category empirical statistics
    def agg_group(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
        mos_rows = [r for r in rows if r["n_mos"] >= 2]
        util_q = _quantiles([r["util_pct"] for r in rows])
        dir_q = _quantiles([r["direct_wire_pct"] for r in rows])
        asp_q = _quantiles([r["aspect"] for r in rows])
        nn_q = _quantiles([r["med_nn"] for r in rows])
        rtp_q = _quantiles([r["routes_per_part"] for r in rows])
        lbl_q = _quantiles([r["labels_per_part"] for r in rows])
        parts_q = _quantiles([r["n_parts"] for r in rows])
        return {
            "count": len(rows),
            "mos_circuits": len(mos_rows),
            "mirror_usage_pct": round(100.0 * sum(1 for r in mos_rows if r["has_mirror"]) / max(1, len(mos_rows)), 1),
            "total_island_mos": sum(r["island_mos"] for r in rows),
            "n_parts": parts_q,
            "util_pct": util_q,
            "direct_wire_pct": dir_q,
            "aspect_ratio": asp_q,
            "med_nn_grid": nn_q,
            "med_nn_pitch_median": round(nn_q["median"] / AC_P, 2),
            "routes_per_part": rtp_q,
            "labels_per_part": lbl_q,
            # Calibrated Lint Gate thresholds for this category (data-driven P10/P90 with safe engineering bounds)
            "calibrated_lint": {
                "min_direct_wire_pct": round(max(80.0, min(92.0, dir_q["p10"])), 1),
                "min_area_utilization_pct": round(max(26.0, min(36.0, util_q["p10"])), 1),
                "target_util_iqr": [util_q["p25"], util_q["p75"]],
                "max_aspect_ratio": round(min(3.8, max(2.8, asp_q["p90"] + 0.5)), 2),
                "max_island_mos": 0,
            },
        }

    cat_priors = {cat: agg_group(rows) for cat, rows in sorted(by_cat.items()) if rows}
    global_priors = agg_group(records)

    # Aggregate mined motif geometry & orientation priors
    motif_priors: Dict[str, Any] = {}
    for mk, items in sorted(motif_pool.items()):
        dx_q = _quantiles([x["dx"] for x in items])
        dy_q = _quantiles([x["dy"] for x in items])
        entry: Dict[str, Any] = {
            "samples": len(items),
            "dx_grid": dx_q,
            "dy_grid": dy_q,
            "dx_in_H": round(dx_q["median"] / AC_H, 2),
            "dy_in_H": round(dy_q["median"] / AC_H, 2),
            # Mapped directly to Virtuoso inches (snapped to 0.125 in step)
            "virtuoso_recommended_dx_in": round(round((dx_q["median"] / AC_H) * VIRT_H_IN / 0.125) * 0.125, 3),
            "virtuoso_recommended_dy_in": round(round((dy_q["median"] / AC_H) * VIRT_H_IN / 0.125) * 0.125, 3),
        }
        if any("opair" in x for x in items):
            oc = Counter(x["opair"] for x in items if "opair" in x)
            tot = sum(oc.values())
            entry["orientation_pair_dist"] = {k: round(100.0 * v / tot, 1) for k, v in oc.most_common(6)}
            mir_cnt = sum(v for k, v in oc.items() if "MY" in k)
            entry["mirrored_pair_pct"] = round(100.0 * mir_cnt / max(1, tot), 1)
        if any("coaxial" in x for x in items):
            entry["coaxial_align_pct"] = round(100.0 * sum(1 for x in items if x.get("coaxial")) / len(items), 1)
        if any("vertical" in x for x in items):
            entry["vertical_stack_pct"] = round(100.0 * sum(1 for x in items if x.get("vertical")) / len(items), 1)
        if mk in ("diff_pair", "current_mirror", "cross_coupled_pair", "bjt_pair"):
            entry["horizontal_align_pct"] = round(100.0 * sum(1 for x in items if x["dy"] <= 10.0) / len(items), 1)
        motif_priors[mk] = entry

    trained = {
        "version": "2.0",
        "trained_date": date.today().isoformat(),
        "source": "Analog Canvas Public Gallery (human-drawn non-AI netlistable corpus)",
        "corpus_size": len(records),
        "categories_covered": len(cat_priors),
        "global_stats": global_priors,
        "category_priors": cat_priors,
        "motif_priors": motif_priors,
    }

    # Build lightweight Git-tracked k-NN retrieval index (metadata + structural fingerprints ONLY)
    index_rows = []
    for r in records:
        mc = r["motif_counts"]
        summary_bits = []
        if r["n_mos"]:
            summary_bits.append(f"MOS={r['n_mos']}(N={r['n_nmos']}/P={r['n_pmos']},MY={r['mirrored_mos']})")
        if r["n_bjt"]:
            summary_bits.append(f"BJT={r['n_bjt']}")
        if r["n_res"]:
            summary_bits.append(f"R={r['n_res']}")
        if r["n_cap"]:
            summary_bits.append(f"C={r['n_cap']}")
        if r["n_ind"]:
            summary_bits.append(f"L={r['n_ind']}")
        for k, lbl in [("diff_pair", "DP"), ("current_mirror", "MIR"), ("cascode_stack", "CASC"), ("cross_coupled_pair", "XCPL"), ("cmos_inverter", "INV")]:
            if mc.get(k):
                summary_bits.append(f"{lbl}={mc[k]}")
        index_rows.append({
            "id": r["id"],
            "category": r["category"],
            "title": r["title"],
            "tokens": _tokenize(r["title"] + " " + " ".join(r["tags"]) + " " + r["category"]),
            "vec": [
                sum(r[k] for k in ("n_nmos","n_pmos","n_bjt","n_res","n_cap","n_ind")),
                r["n_nmos"], r["n_pmos"], r["n_bjt"], r["n_res"], r["n_cap"], r["n_ind"],
                mc.get("diff_pair", 0), mc.get("current_mirror", 0), mc.get("cascode_stack", 0),
                mc.get("cross_coupled_pair", 0), mc.get("cmos_inverter", 0), mc.get("res_divider", 0),
            ],
            "metrics": {
                "util_pct": r["util_pct"],
                "direct_wire_pct": r["direct_wire_pct"],
                "aspect": r["aspect"],
                "med_nn_pitch": r["med_nn_pitch"],
                "mirrored_mos": r["mirrored_mos"],
                "island_mos": r["island_mos"],
            },
            "summary": " | ".join(summary_bits),
            "local_json": r["local_json"],
            "local_render": r["local_render"],
        })

    _publish(trained, {
        "version": "2.1", "corpus_size": len(index_rows), "entries": index_rows,
        "vec_fields": ["n_parts", "n_nmos", "n_pmos", "n_bjt", "n_res", "n_cap", "n_ind",
                       "diff_pair", "current_mirror", "cascode_stack", "cross_coupled_pair",
                       "cmos_inverter", "res_divider"],
    })

    print("=" * 92)
    print(f"TRAINING COMPLETE: {len(records)} human-drawn circuits across {len(cat_priors)} categories!")
    print("=" * 92)
    print(f"GLOBAL: util={global_priors['util_pct']['median']}% (IQR {global_priors['util_pct']['p25']}-{global_priors['util_pct']['p75']}%), "
          f"direct={global_priors['direct_wire_pct']['median']}% (P10={global_priors['direct_wire_pct']['p10']}%), "
          f"aspect={global_priors['aspect_ratio']['median']} (P90={global_priors['aspect_ratio']['p90']}), "
          f"mirror={global_priors['mirror_usage_pct']}%, island_mos={global_priors['total_island_mos']}")
    print("\nPER-CATEGORY EMPIRICAL PRIORS:")
    for cat, cp in cat_priors.items():
        cl = cp["calibrated_lint"]
        print(f"  {cat:<22} n={cp['count']:3d} | util={cp['util_pct']['median']:4.1f}% | dir={cp['direct_wire_pct']['median']:5.1f}% (P10={cp['direct_wire_pct']['p10']:4.1f}%) | "
              f"asp={cp['aspect_ratio']['median']:.2f} | mir={cp['mirror_usage_pct']:5.1f}% | isl={cp['total_island_mos']:2d} | lint_dir>={cl['min_direct_wire_pct']}%")
    print("\nMINED SUBCIRCUIT MOTIF PRIORS (from real SPICE connectivity + human coordinates):")
    for mk, mp in motif_priors.items():
        extra = []
        if "mirrored_pair_pct" in mp:
            extra.append(f"MY={mp['mirrored_pair_pct']}%")
        if "horizontal_align_pct" in mp:
            extra.append(f"h_align={mp['horizontal_align_pct']}%")
        if "coaxial_align_pct" in mp:
            extra.append(f"coaxial={mp['coaxial_align_pct']}%")
        if "orientation_pair_dist" in mp:
            top2 = list(mp["orientation_pair_dist"].items())[:2]
            extra.append("top_ori=" + ",".join(f"{k}:{v}%" for k, v in top2))
        print(f"  {mk:<20} N={mp['samples']:4d} | dx={mp['dx_grid']['median']:5.1f} ({mp['dx_in_H']:.2f}H -> {mp['virtuoso_recommended_dx_in']:.3f}in) | "
              f"dy={mp['dy_grid']['median']:5.1f} ({mp['dy_in_H']:.2f}H -> {mp['virtuoso_recommended_dy_in']:.3f}in) | {' '.join(extra)}")
    print(f"\nWrote {OUT_PRIORS.name} ({OUT_PRIORS.stat().st_size//1024} KB) and {OUT_INDEX.name} ({OUT_INDEX.stat().st_size//1024} KB)")
    return trained


if __name__ == "__main__":
    train()
