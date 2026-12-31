"""Data-Driven Topology & SPICE Netlist k-NN Reference Retriever.

Loads the trained statistical priors (`learned_priors.json`) and structural motif
index (`corpus_index.json`) mined from hundreds of human-drawn Analog Canvas circuits,
and retrieves the closest reference layouts + Virtuoso spacing recipes for
either:
  - A natural-language circuit query (Chinese or English), e.g.:
      `python -m sch_kit.retriever "折叠共源共栅运放 CMFB"`
  - A raw SPICE netlist file (`--spice path/to/dut.scs`) using structural device +
    motif vector similarity (`n_nmos, n_pmos, diff_pairs, mirrors, cascodes, latches...`).
"""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .train_priors import _is_rail, parse_spice_devices

KIT_DIR = Path(__file__).resolve().parent
PRIORS_PATH = KIT_DIR / "learned_priors.json"
INDEX_PATH = KIT_DIR / "corpus_index.json"

# Bilingual Chinese -> English analog IC keyword expansion table
ZH_EN_EXPANSION: Dict[str, List[str]] = {
    "带隙": ["bandgap", "bgr", "ptat", "ctat", "reference", "bjt"],
    "基准": ["bandgap", "reference", "bgr", "voltage", "current"],
    "偏置": ["bias", "current", "mirror", "beta-multiplier", "wide-swing", "cascode", "startup"],
    "电流镜": ["current", "mirror", "wide-swing", "cascode"],
    "启动": ["startup", "start-up", "bandgap", "bias"],
    "共模反馈": ["cmfb", "common-mode", "feedback", "differential"],
    "全差分": ["differential", "cmfb", "folded", "cascode", "ota"],
    "折叠共源共栅": ["folded", "cascode", "folded-cascode", "opamp", "ota"],
    "折叠": ["folded", "cascode", "folded-cascode"],
    "共源共栅": ["cascode", "telescopic", "wide-swing"],
    "套筒": ["telescopic", "cascode", "ota"],
    "运放": ["opamp", "op-amp", "amplifier", "two-stage", "miller", "ota"],
    "两级": ["two-stage", "miller", "nulling", "compensation", "op-amp"],
    "密勒": ["miller", "compensation", "two-stage", "nulling"],
    "跨导": ["ota", "transconductance", "amplifier", "gm-c"],
    "跨阻": ["transimpedance", "tia", "amplifier"],
    "缓冲": ["buffer", "source", "follower", "class-ab"],
    "比较器": ["comparator", "latch", "latched", "preamplifier", "strongarm", "double-tail"],
    "锁存": ["latch", "latched", "double-tail", "strongarm", "cross-coupled"],
    "滞回": ["hysteresis", "schmitt", "comparator", "cross-coupled"],
    "施密特": ["schmitt", "trigger", "hysteresis", "ramp"],
    "双尾": ["double-tail", "latched", "comparator"],
    "稳压": ["ldo", "regulator", "pass", "series-pass"],
    "调整管": ["ldo", "pass", "regulator", "pmos"],
    "电荷泵": ["charge", "pump", "charge-pump", "flying-capacitor", "bootstrapped"],
    "开关电容": ["switched-capacitor", "switched", "capacitor", "integrator", "sample"],
    "开关": ["switch", "bootstrapped", "transmission", "gate", "charge-pump"],
    "电平移位": ["level", "shifter", "driver"],
    "振荡器": ["oscillator", "vco", "ring", "relaxation", "multivibrator", "lc"],
    "环形": ["ring", "current-starved", "delay", "oscillator"],
    "压控": ["vco", "voltage-controlled", "current-starved", "oscillator"],
    "锁相环": ["pll", "phase", "detector", "pfd", "vco", "charge-pump"],
    "延时": ["delay", "current-starved", "inverter", "stages"],
    "上电复位": ["por", "power-on", "reset", "ramp", "schmitt", "timeout"],
    "模数": ["adc", "sar", "sigma-delta", "comparator", "sample"],
    "数模": ["dac", "r-2r", "current-steering", "ladder"],
    "采样保持": ["sample-and-hold", "sample", "hold", "bootstrapped", "track-and-hold"],
    "滤波器": ["filter", "gm-c", "biquad", "sallen-key", "active", "integrator"],
    "低噪声": ["lna", "low-noise", "cascode", "rf"],
    "混频器": ["mixer", "gilbert", "rf", "modulator"],
    "功放": ["pa", "power", "amplifier", "class-ab", "rf"],
}

# Structural vector feature weights emphasizing analog topology identity
VEC_WEIGHTS = [
    0.6,  # n_parts
    1.2,  # n_nmos
    1.2,  # n_pmos
    1.6,  # n_bjt
    1.0,  # n_res
    1.0,  # n_cap
    1.8,  # n_ind
    2.5,  # diff_pair
    2.0,  # current_mirror
    2.2,  # cascode_stack
    2.8,  # cross_coupled_pair
    1.8,  # cmos_inverter
    1.6,  # res_divider
]


def load_priors(path: Path = PRIORS_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def load_corpus_index(path: Path = INDEX_PATH) -> Dict[str, Any]:
    if not path.exists():
        return {"entries": [], "corpus_size": 0}
    index = json.loads(path.read_text(encoding="utf-8"))
    # Public indexes omit local file metadata. Preserve the Python result schema.
    for entry in index.get("entries") or []:
        entry.setdefault("local_json", None)
        entry.setdefault("local_render", None)
    return index


def _local_asset(value: str | None) -> str | None:
    """Resolve legacy relative metadata without rewriting the installed training set."""
    if not value:
        return None
    relative = Path(value.replace("references/local/analog_canvas_", "data/analog_canvas_"))
    base = KIT_DIR.parents[1]
    candidate = (base / relative).resolve()
    if not candidate.is_relative_to(base / "data") or not candidate.is_file():
        return None
    return candidate.relative_to(base).as_posix()


def _expand_query_tokens(query: str) -> List[str]:
    q_low = query.lower()
    toks = set(re.findall(r"[a-z0-9][a-z0-9_-]{1,}", q_low))
    for zh, en_list in ZH_EN_EXPANSION.items():
        if zh in query:
            toks.update(en_list)
    # Split hyphenated tokens too
    extra = set()
    for t in list(toks):
        if "-" in t:
            extra.update(p for p in t.split("-") if len(p) >= 2)
    toks.update(extra)
    return sorted(toks)


def extract_spice_feature_vec(spice_text: str) -> Tuple[List[int], Dict[str, int]]:
    """Extract the exact 13-dim structural + motif feature vector from raw SPICE text."""
    skipped = []
    devs = parse_spice_devices(spice_text, skipped=skipped)
    node_deg: Counter = Counter()
    for info in devs.values():
        for pk in ("D", "G", "S", "C", "B", "E", "N1", "N2"):
            if pk in info:
                node_deg[info[pk]] += 1

    n_nmos = sum(1 for d in devs.values() if d["kind"] == "nmos")
    n_pmos = sum(1 for d in devs.values() if d["kind"] == "pmos")
    n_bjt = sum(1 for d in devs.values() if d["kind"] == "bjt")
    n_res = sum(1 for d in devs.values() if d["kind"] == "res")
    n_cap = sum(1 for d in devs.values() if d["kind"] == "cap")
    n_ind = sum(1 for d in devs.values() if d["kind"] == "ind")
    n_parts = n_nmos + n_pmos + n_bjt + n_res + n_cap + n_ind

    mos_items = [(k, v) for k, v in devs.items() if v["kind"] in ("nmos", "pmos")]
    res_items = [(k, v) for k, v in devs.items() if v["kind"] == "res"]

    dp = mir = casc = xcpl = inv = rdiv = 0
    for i in range(len(mos_items)):
        _, d1 = mos_items[i]
        for j in range(i + 1, len(mos_items)):
            _, d2 = mos_items[j]
            if d1["kind"] == d2["kind"]:
                if d1["G"] == d2["D"] and d2["G"] == d1["D"] and d1["G"] != d2["G"]:
                    xcpl += 1
                elif d1["S"] == d2["S"] and not _is_rail(d1["S"]) and d1["G"] != d2["G"] and d1["D"] != d2["D"]:
                    dp += 1
                elif d1["G"] == d2["G"] and d1["S"] == d2["S"] and d1["D"] != d2["D"]:
                    mir += 1
                elif (d1["S"] == d2["D"] and not _is_rail(d1["S"]) and node_deg[d1["S"]] <= 3) or (
                    d2["S"] == d1["D"] and not _is_rail(d2["S"]) and node_deg[d2["S"]] <= 3
                ):
                    casc += 1
            else:
                if d1["G"] == d2["G"] and d1["D"] == d2["D"]:
                    inv += 1

    for i in range(len(res_items)):
        _, r1 = res_items[i]
        for j in range(i + 1, len(res_items)):
            _, r2 = res_items[j]
            shared = {r1["N1"], r1["N2"]} & {r2["N1"], r2["N2"]}
            if shared and all(not _is_rail(s) for s in shared):
                rdiv += 1

    vec = [n_parts, n_nmos, n_pmos, n_bjt, n_res, n_cap, n_ind, dp, mir, casc, xcpl, inv, rdiv]
    counts = {
        "n_parts": n_parts, "n_nmos": n_nmos, "n_pmos": n_pmos, "n_bjt": n_bjt,
        "n_res": n_res, "n_cap": n_cap, "n_ind": n_ind,
        "diff_pair": dp, "current_mirror": mir, "cascode_stack": casc,
        "cross_coupled_pair": xcpl, "cmos_inverter": inv, "res_divider": rdiv,
    }
    counts["unrecognized"] = len(skipped)
    return vec, counts


def _vec_similarity(v1: Sequence[float], v2: Sequence[float]) -> float:
    """Weighted log1p cosine similarity + magnitude proximity in [0, 1]."""
    w1 = [math.log1p(max(0.0, float(a))) * w for a, w in zip(v1, VEC_WEIGHTS)]
    w2 = [math.log1p(max(0.0, float(b))) * w for b, w in zip(v2, VEC_WEIGHTS)]
    dot = sum(a * b for a, b in zip(w1, w2))
    n1 = math.sqrt(sum(a * a for a in w1))
    n2 = math.sqrt(sum(b * b for b in w2))
    if n1 < 1e-9 or n2 < 1e-9:
        return 0.0
    cos = dot / (n1 * n2)
    l2 = math.sqrt(sum((a - b) ** 2 for a, b in zip(w1, w2)))
    mag = 1.0 / (1.0 + 0.18 * l2)
    return 0.72 * cos + 0.28 * mag


class TopologyRetriever:
    """Fast pure-Python IDF + structural k-NN analog reference retriever."""

    def __init__(self, index_path: Path = INDEX_PATH, priors_path: Path = PRIORS_PATH):
        self.index_data = load_corpus_index(index_path)
        self.priors = load_priors(priors_path)
        self.entries: List[Dict[str, Any]] = self.index_data.get("entries") or []
        self.df: Counter = Counter()
        for e in self.entries:
            for t in set(e.get("tokens") or []):
                self.df[t] += 1
        self.n_docs = len(self.entries)
        if not self.n_docs or self.n_docs != self.index_data.get("corpus_size"):
            raise ValueError("Missing or inconsistent corpus_index.json")
        if self.priors and self.priors.get("corpus_size") != self.n_docs:
            raise ValueError("Index and priors have different corpus sizes")

    def _idf(self, tok: str) -> float:
        df = self.df.get(tok, 0)
        return math.log((self.n_docs - df + 0.5) / (df + 0.5) + 1.0)

    def search_by_text(
        self,
        query: str,
        category: Optional[str] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        q_toks = _expand_query_tokens(query)
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for e in self.entries:
            if category and e.get("category") != category:
                continue
            doc_toks = set(e.get("tokens") or [])
            title_low = (e.get("title") or "").lower()
            score = 0.0
            for t in q_toks:
                if t in doc_toks:
                    score += self._idf(t)
                elif len(t) >= 4 and t in title_low:
                    score += 0.65 * self._idf(t)
            if score <= 0.0:
                continue
            # Slight quality boost for high direct-wire ratio, zero island MOS, and available PNG render
            m = e.get("metrics") or {}
            qual = 0.005 * float(m.get("direct_wire_pct", 0.0)) + (0.15 if _local_asset(e.get("local_render")) else 0.0)
            if m.get("island_mos", 0) == 0:
                qual += 0.10
            scored.append((round(score + qual, 3), e))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [{"score": sc, **ent} for sc, ent in scored[:top_k]]

    def search_by_spice(
        self,
        spice_text: str,
        category: Optional[str] = None,
        top_k: int = 5,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
        qvec, qcounts = extract_spice_feature_vec(spice_text)
        if not qcounts["n_parts"]:
            raise ValueError("No recognized devices. Check the input netlist and supported model names.")
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for e in self.entries:
            if category and e.get("category") != category:
                continue
            sim = _vec_similarity(qvec, e.get("vec") or [])
            m = e.get("metrics") or {}
            if m.get("island_mos", 0) == 0 and m.get("direct_wire_pct", 0) >= 85.0:
                sim += 0.02
            scored.append((round(sim, 4), e))
        scored.sort(key=lambda x: x[0], reverse=True)
        return ([{"score": sc, **ent} for sc, ent in scored[:top_k]], qcounts)

    def recommend_layout_recipe(
        self,
        query: Optional[str] = None,
        spice_text: Optional[str] = None,
        category: Optional[str] = None,
        top_k: int = 5,
    ) -> Dict[str, Any]:
        """Return top-K closest human reference circuits + trained category lint gates & motif spacings."""
        spice_counts = None
        if spice_text is not None:
            hits, spice_counts = self.search_by_spice(spice_text, category=category, top_k=top_k)
        elif query:
            hits = self.search_by_text(query, category=category, top_k=top_k)
        else:
            hits = self.entries[:top_k]

        inferred_cat = category or (Counter(h["category"] for h in hits).most_common(1)[0][0] if hits else None)
        cat_prior = (self.priors.get("category_priors") or {}).get(inferred_cat) if inferred_cat else None
        motif_priors = self.priors.get("motif_priors") or {}

        return {
            "query": query,
            "inferred_category": inferred_cat,
            "spice_fingerprint": spice_counts,
            "corpus_size": self.n_docs,
            "recommended_lint_gates": (cat_prior or {}).get("calibrated_lint") or (self.priors.get("global_stats") or {}).get("calibrated_lint"),
            "motif_spacing_priors": {
                k: {
                    "samples": v.get("samples"),
                    "dx_in_H": v.get("dx_in_H"),
                    "dy_in_H": v.get("dy_in_H"),
                    "virtuoso_dx_in": v.get("virtuoso_recommended_dx_in"),
                    "virtuoso_dy_in": v.get("virtuoso_recommended_dy_in"),
                    "mirrored_pair_pct": v.get("mirrored_pair_pct"),
                    "coaxial_align_pct": v.get("coaxial_align_pct"),
                }
                for k, v in motif_priors.items()
            },
            "top_references": [
                {
                    "score": h.get("score"),
                    "id": h["id"],
                    "category": h["category"],
                    "title": h["title"],
                    "summary": h["summary"],
                    "metrics": h["metrics"],
                    "local_json": _local_asset(h.get("local_json")),
                    "local_render": _local_asset(h.get("local_render")),
                }
                for h in hits
            ],
        }


def main(argv: Sequence[str]) -> int:
    ap = argparse.ArgumentParser(description="Retrieve closest human-drawn analog schematic references & layout priors")
    ap.add_argument("query", nargs="?", default="", help="Chinese or English circuit description")
    ap.add_argument("--spice", type=str, default=None, help="Path to SPICE/Spectre netlist for structural k-NN match")
    ap.add_argument("--category", type=str, default=None, help="Filter by category (e.g. 3_opamp_ota_amp)")
    ap.add_argument("-k", "--top-k", type=int, default=5)
    args = ap.parse_args(argv[1:])

    if args.top_k < 1:
        ap.error("top-k must be positive")
    try:
        ret = TopologyRetriever()
        if args.category and args.category not in ret.priors.get("category_priors", {}):
            ap.error("Unknown category")
        spice_txt = Path(args.spice).read_text(encoding="utf-8-sig") if args.spice else None
        rec = ret.recommend_layout_recipe(query=args.query or None, spice_text=spice_txt,
                                          category=args.category, top_k=args.top_k)
    except (OSError, ValueError) as exc:
        ap.error(str(exc))
    skipped = (rec.get("spice_fingerprint") or {}).get("unrecognized", 0)
    if skipped:
        print(f"Skipped {skipped} unrecognized device line(s). Check model and pin order.", file=sys.stderr)
    print(f"=== Analog Schematic Retriever (corpus={rec['corpus_size']} circuits | category={rec['inferred_category']}) ===")
    if rec.get("recommended_lint_gates"):
        print("Calibrated Lint Gates:", json.dumps(rec["recommended_lint_gates"], ensure_ascii=False))
    for i, ref in enumerate(rec["top_references"], 1):
        m = ref["metrics"]
        print(
            f"  {i}. [{ref['id']}] ({ref['category']}) score={ref['score']} | "
            f"util={m['util_pct']}% dir={m['direct_wire_pct']}% asp={m['aspect']} | {ref['title']}"
        )
        print(f"     {ref['summary']}")
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main(sys.argv))
