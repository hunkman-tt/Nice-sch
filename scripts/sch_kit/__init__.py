"""Nice-sch (`sch_kit`) — Multi-PDK Analog/Mixed-Signal Schematic & Industry-Standard Symbol Engine.

Pure Python standard library (zero third-party pip dependencies). Supports both:
  - Mode A: Live Cadence Virtuoso automation via `virtuoso-bridge-lite` (MIT)
  - Mode B: Standalone `.il` SKILL generation via `emit_standalone_il()` for direct CIW `load()`

Key modules:
  - `pins.py`     : OA orientation transforms (R0..MYR90), `generic` preset and custom profiles,
                    live OA symbol pin query & JSON PDK profile save/load
  - `builder.py`  : `SchematicCanvas` continuous-wire builder, 4-pitch stub guard, multi-PDK SKILL emitter
  - `motifs.py`   : 6 generic topology motifs + 5 reference examples
  - `symbols.py`  : 16 industry-standard IEEE & Analog IC graphic symbol builders + offline validator
  - `teaching.py` : `TeachingAnnotator` (IC617 anti-culling + ASCII), offline collision & OA connectivity diff
  - `lint.py`     : Pre-flight & live Virtuoso OA readability hard lint gate calibrated on 460 circuits
  - `retriever.py`: Bilingual topic & SPICE structural k-NN retriever over 460 human-drawn circuits
"""
from .builder import SchematicCanvas, WireSegment
from .lint import (
    BULK_PIN_NAMES,
    LintReport,
    LintThresholds,
    OA_EXTRACT_READABILITY_SKILL,
    evaluate_readability,
    format_lint_report,
    load_learned_priors,
    normalize_oa_readability,
    thresholds_for_category,
)
from .motifs import (
    build_5t_ota_example,
    build_banba_bgr_core_example,
    build_folded_cascode_example,
    build_hyst_comparator_example,
    build_two_stage_miller_example,
    place_cross_coupled_latch,
    place_current_mirror,
    place_diff_pair,
    place_divider_chain,
    place_miller_rc,
    place_vertical_branch,
)
from .pins import (
    ALL_CAP_MASTERS,
    ALL_MOS_MASTERS,
    ALL_RES_MASTERS,
    GENERIC_ANALOGLIB_SYMBOLS,
    OA_QUERY_LIBRARY_SYMBOLS_SKILL,
    OA_QUERY_SYMBOL_PINS_SKILL,
    PDK_PRESETS,
    SymbolSpec,
    infer_departures,
    infer_device_kind,
    load_pdk_profile,
    save_pdk_profile,
    snap_grid,
    symbol_spec_from_oa_query,
    transform_bbox,
    transform_point,
)


def __getattr__(name):
    # Do not import a CLI entry point before runpy executes it.
    if name in ("TopologyRetriever", "extract_spice_feature_vec"):
        from . import retriever
        return getattr(retriever, name)
    raise AttributeError(name)


from .symbols import (
    OA_READ_SYMBOL_PORTS_SKILL,
    SYM_GRID,
    SymbolDrawing,
    arc_pts,
    make_analog_icon_block,
    make_and_nand,
    make_aoi_oai,
    make_balanced_block,
    make_dff,
    make_hv_level_shifter,
    make_inv_buf,
    make_level_shifter,
    make_or_nor,
    make_schmitt,
    make_selector_trapezoid,
    make_sr_latch,
    make_switch_blade,
    make_switch_tgate,
    make_triangle_amp,
    make_waveform_icon,
    qbez_pts,
    snap_sym_grid,
    sym_circle,
    sym_instance_label,
    sym_label,
    sym_line,
    sym_logical_label,
    sym_pin,
    sym_poly,
    sym_port_order,
    sym_rect,
    sym_selection_box,
)
from .teaching import (
    STICK_CHAR_WIDTH_RATIO,
    TeachingAnnotator,
    assert_stick_ascii,
    check_collisions_offline,
    compare_oa_connectivity,
    extract_connectivity_skill,
    oa_to_manifest,
    min_legible_height,
    px_per_inch,
)

__all__ = [
    "ALL_CAP_MASTERS",
    "ALL_MOS_MASTERS",
    "ALL_RES_MASTERS",
    "BULK_PIN_NAMES",
    "GENERIC_ANALOGLIB_SYMBOLS",
    "LintReport",
    "LintThresholds",
    "OA_EXTRACT_READABILITY_SKILL",
    "OA_QUERY_LIBRARY_SYMBOLS_SKILL",
    "OA_QUERY_SYMBOL_PINS_SKILL",
    "OA_READ_SYMBOL_PORTS_SKILL",
    "PDK_PRESETS",
    "STICK_CHAR_WIDTH_RATIO",
    "SYM_GRID",
    "SchematicCanvas",
    "SymbolDrawing",
    "SymbolSpec",
    "TeachingAnnotator",
    "TopologyRetriever",
    "WireSegment",
    "arc_pts",
    "assert_stick_ascii",
    "build_5t_ota_example",
    "build_banba_bgr_core_example",
    "build_folded_cascode_example",
    "build_hyst_comparator_example",
    "build_two_stage_miller_example",
    "check_collisions_offline",
    "compare_oa_connectivity",
    "evaluate_readability",
    "extract_connectivity_skill",
    "normalize_oa_readability",
    "oa_to_manifest",
    "extract_spice_feature_vec",
    "format_lint_report",
    "infer_departures",
    "infer_device_kind",
    "load_learned_priors",
    "load_pdk_profile",
    "make_analog_icon_block",
    "make_and_nand",
    "make_aoi_oai",
    "make_balanced_block",
    "make_dff",
    "make_hv_level_shifter",
    "make_inv_buf",
    "make_level_shifter",
    "make_or_nor",
    "make_schmitt",
    "make_selector_trapezoid",
    "make_sr_latch",
    "make_switch_blade",
    "make_switch_tgate",
    "make_triangle_amp",
    "make_waveform_icon",
    "min_legible_height",
    "place_cross_coupled_latch",
    "place_current_mirror",
    "place_diff_pair",
    "place_divider_chain",
    "place_miller_rc",
    "place_vertical_branch",
    "px_per_inch",
    "qbez_pts",
    "save_pdk_profile",
    "snap_grid",
    "snap_sym_grid",
    "sym_circle",
    "sym_instance_label",
    "sym_label",
    "sym_line",
    "sym_logical_label",
    "sym_pin",
    "sym_poly",
    "sym_port_order",
    "sym_rect",
    "sym_selection_box",
    "symbol_spec_from_oa_query",
    "thresholds_for_category",
    "transform_bbox",
    "transform_point",
]
