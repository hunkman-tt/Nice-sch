"""Offline Unit Test Suite for Nice-sch (`sch_kit`: Multi-PDK Pin Math, Motifs, Router, Symbols, SKILL, Lint).

Run with (from `Nice-sch/scripts/`):
  python -m unittest sch_kit.test_sch_kit -v
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from sch_kit import (
    BULK_PIN_NAMES,
    GENERIC_ANALOGLIB_SYMBOLS,
    LintThresholds,
    OA_QUERY_LIBRARY_SYMBOLS_SKILL,
    OA_QUERY_SYMBOL_PINS_SKILL,
    OA_READ_SYMBOL_PORTS_SKILL,
    PDK_PRESETS,
    SchematicCanvas,
    SymbolSpec,
    TeachingAnnotator,
    TopologyRetriever,
    assert_stick_ascii,
    build_5t_ota_example,
    build_banba_bgr_core_example,
    build_folded_cascode_example,
    build_hyst_comparator_example,
    build_two_stage_miller_example,
    check_collisions_offline,
    compare_oa_connectivity,
    evaluate_readability,
    extract_connectivity_skill,
    format_lint_report,
    load_learned_priors,
    load_pdk_profile,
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
    min_legible_height,
    place_cross_coupled_latch,
    place_current_mirror,
    place_diff_pair,
    place_divider_chain,
    place_vertical_branch,
    px_per_inch,
    save_pdk_profile,
    symbol_spec_from_oa_query,
    thresholds_for_category,
    transform_point,
)


class TestPinTransforms(unittest.TestCase):
    def test_generic_mos_mirror_and_body(self):
        for cell in ("nmos4", "pmos4"):
            sp = GENERIC_ANALOGLIB_SYMBOLS[cell]
            self.assertEqual(sp.world_pin((1, 2), "MY", "G"), (1, 2))
            self.assertEqual(sp.world_pin((1, 2), "MY", "B"), (0.75, 2))
            for role in ("D", "S"):
                x, y = sp.world_pin((1, 2), "R0", role)
                self.assertEqual(sp.world_pin((1, 2), "MY", role), (2-x, y))

    def test_all_oa_orientations_on_asymmetric_point(self):
        expected = {"R0":(1,2), "R90":(-2,1), "R180":(-1,-2), "R270":(2,-1),
                    "MX":(1,-2), "MY":(-1,2), "MXR90":(2,1), "MYR90":(-2,-1)}
        for orient, point in expected.items():
            self.assertEqual(transform_point((0,0), (1,2), orient), point)


class TestFourPitchStubGuard(unittest.TestCase):
    def test_rejects_local_stub_abuse(self):
        cv = SchematicCanvas("stub_guard_test")
        m1 = cv.place_mos("nmos4", "M1", (0.0, 0.0))
        m2 = cv.place_mos("nmos4", "M2", (2.0, 0.0))
        cv.distant_stub(m1.pin_ref("G"), "VBIAS")
        with self.assertRaises(ValueError):
            # Only 2.0 in apart (<= 4 * 1.5 = 6.0 in) -> MUST be rejected!
            cv.distant_stub(m2.pin_ref("G"), "VBIAS")

    def test_allows_distant_cross_block_stub(self):
        cv = SchematicCanvas("stub_distant_ok")
        m1 = cv.place_mos("nmos4", "M1", (0.0, 0.0))
        m2 = cv.place_mos("nmos4", "M2", (8.0, 0.0))
        cv.distant_stub(m1.pin_ref("G"), "CLK_GLOBAL")
        seg = cv.distant_stub(m2.pin_ref("G"), "CLK_GLOBAL")
        self.assertTrue(seg.is_stub)


class TestGoldMotifExamplesPassLint(unittest.TestCase):
    def test_5t_ota_passes_all_gates_and_emits_skill(self):
        cv = build_5t_ota_example("ota_5t_test")
        rep = evaluate_readability(cv.to_snapshot())
        self.assertTrue(rep.passed, format_lint_report(rep))
        self.assertEqual(rep.metrics["direct_wire_pct"], 100.0)
        self.assertEqual(rep.metrics["island_mos_count"], 0)
        self.assertEqual(rep.metrics["four_way_crossings"], 0)
        self.assertEqual(rep.metrics["wire_through_symbol"], 0)
        self.assertEqual(rep.metrics["port_on_junction"], 0)
        self.assertGreaterEqual(rep.metrics["area_utilization_pct"], 36.0)
        self.assertGreater(rep.metrics["mirrored_mos"], 0)

        skill = cv.emit_skill()
        self.assertIn("_schKitCreateDevice", skill)
        self.assertIn("schCreateWire", skill)
        self.assertIn('list("text" "drawing")', skill)
        self.assertEqual(skill.count("("), skill.count(")"))

    def test_two_stage_miller_passes_all_gates(self):
        cv = build_two_stage_miller_example("miller_opamp_test")
        rep = evaluate_readability(cv.to_snapshot())
        self.assertTrue(rep.passed, format_lint_report(rep))
        self.assertEqual(rep.metrics["direct_wire_pct"], 100.0)
        self.assertEqual(rep.metrics["island_mos_count"], 0)
        self.assertEqual(rep.metrics["four_way_crossings"], 0)
        self.assertEqual(rep.metrics["wire_through_symbol"], 0)
        self.assertEqual(rep.metrics["port_on_junction"], 0)
        self.assertGreaterEqual(rep.metrics["area_utilization_pct"], 36.0)
        self.assertLessEqual(rep.metrics["aspect_ratio"], 3.5)

    def test_cross_coupled_latch_and_divider_zero_four_way(self):
        cv = SchematicCanvas("latch_div_test")
        ml, mr = place_cross_coupled_latch(cv, cx=0.0, y=0.5, master="nmos4", left_name="ML", right_name="MR")
        cv.rail("VSS", y=-0.5, pins=[ml.pin_ref("S"), mr.pin_ref("S")], port_side="left")
        res = place_divider_chain(
            cv, x=3.0, top_y=1.75,
            res_specs=[{"master": "res", "name": "R1"}, {"master": "res", "name": "R2"}],
            tap_names=["VFB"],
        )
        cv.connect(res[0].pin_ref("PLUS"), (3.0, 2.375), net="VOUT")
        cv.add_port("VOUT", (3.0, 2.375), direction="output", orient="R90")
        cv.connect(res[1].pin_ref("MINUS"), (3.0, -0.5), net="VSS")
        cv.connect((ml.pin("S")[0], -0.5), (3.0, -0.5), net="VSS")
        rep = evaluate_readability(cv.to_snapshot())
        self.assertEqual(rep.metrics["four_way_crossings"], 0)
        self.assertEqual(rep.metrics["wire_through_symbol"], 0)
        self.assertEqual(rep.metrics["island_mos_count"], 0)


class TestNegativeLintRegressions(unittest.TestCase):
    def test_catches_floating_stub_island_mos(self):
        """Reproduces a legacy stub-only floating island anti-pattern -> MUST FAIL."""
        cv = SchematicCanvas("bad_stub_island_circuit")
        for i in range(6):
            m = cv.place_mos("nmos4", f"M{i+1}", (i * 3.0, 0.0), orient="R0")
            cv.distant_stub(m.pin_ref("G"), f"G_{i}", allow_short=True, reason="intentional lint fixture")
            cv.distant_stub(m.pin_ref("D"), f"D_{i}", allow_short=True, reason="intentional lint fixture")
            cv.distant_stub(m.pin_ref("S"), f"S_{i}", allow_short=True, reason="intentional lint fixture")
        rep = evaluate_readability(cv.to_snapshot())
        self.assertFalse(rep.passed)
        codes = {f.code for f in rep.findings}
        self.assertIn("LOW_DIRECT_WIRE_RATIO", codes)
        self.assertIn("ISLAND_MOS_DETECTED", codes)
        self.assertIn("NO_MIRROR_SYMMETRY", codes)
        self.assertEqual(rep.metrics["direct_wire_pct"], 0.0)
        self.assertEqual(rep.metrics["island_mos_count"], 6)

    def test_catches_four_way_crossing(self):
        cv = SchematicCanvas("bad_four_way")
        cv.add_wire([(0.0, 0.0), (2.0, 0.0)], net="N1")
        cv.add_wire([(1.0, -1.0), (1.0, 1.0)], net="N1")
        # Split creates explicit 4-way intersection at (1.0, 0.0) when an endpoint lands there
        cv.add_wire([(1.0, 0.0), (1.0, 1.0)], net="N1")
        rep = evaluate_readability(cv.to_snapshot(), LintThresholds(min_direct_wire_pct=0.0, min_area_utilization_pct=0.0))
        self.assertFalse(rep.passed)
        self.assertIn("FOUR_WAY_CROSSING", {f.code for f in rep.findings})

    def test_catches_wire_through_symbol_and_port_on_junction(self):
        cv = SchematicCanvas("bad_pierce_and_port")
        m1 = cv.place_mos("nmos4", "M1", (0.0, 0.0))
        # Horizontal wire piercing straight across M1 interior body!
        cv.add_wire([(-1.0, 0.0625), (1.0, 0.0625)], net="ROGUE")
        # Formal port sitting directly on a 3-way T-junction at (2.0, 1.0)
        cv.add_wire([(1.0, 1.0), (3.0, 1.0)], net="TRUNK")
        cv.add_wire([(2.0, 1.0), (2.0, 0.0)], net="TRUNK")
        cv.add_port("BAD_PORT", (2.0, 1.0), direction="input")
        rep = evaluate_readability(cv.to_snapshot(), LintThresholds(min_direct_wire_pct=0.0, min_area_utilization_pct=0.0, max_island_mos=10))
        codes = {f.code for f in rep.findings}
        self.assertIn("WIRE_THROUGH_SYMBOL", codes)
        self.assertIn("VISUAL_PORT_ON_JUNCTION", codes)


class TestExpandedMotifsAndTrainedPriors(unittest.TestCase):
    def test_folded_cascode_bgr_and_hyst_cmp_pass_all_gates(self):
        cases = [
            (build_folded_cascode_example("fc_ota_test"), "3_opamp_ota_amp"),
            (build_banba_bgr_core_example("bgr_core_test"), "1_bgr_bias"),
            (build_hyst_comparator_example("hyst_cmp_test"), "4_comparator_latch"),
        ]
        for cv, cat in cases:
            th = thresholds_for_category(cat, strict=False)
            rep = evaluate_readability(cv.to_snapshot(), th)
            self.assertTrue(rep.passed, format_lint_report(rep))
            self.assertEqual(rep.metrics["direct_wire_pct"], 100.0)
            self.assertEqual(rep.metrics["island_mos_count"], 0)
            self.assertEqual(rep.metrics["four_way_crossings"], 0)
            self.assertEqual(rep.metrics["wire_through_symbol"], 0)
            self.assertEqual(rep.metrics["port_on_junction"], 0)

    def test_trained_priors_and_motif_mining_coverage(self):
        priors = load_learned_priors()
        self.assertGreaterEqual(priors["corpus_size"], 400)
        self.assertEqual(priors["categories_covered"], 8)
        mp = priors["motif_priors"]
        for key in ("diff_pair", "current_mirror", "cascode_stack", "cross_coupled_pair", "cmos_inverter", "bjt_pair", "res_divider"):
            self.assertIn(key, mp)
            self.assertGreater(mp[key]["samples"], 30)
        # Verify empirical human conventions learned directly from data
        self.assertGreater(mp["diff_pair"]["mirrored_pair_pct"], 70.0)
        self.assertGreater(mp["cross_coupled_pair"]["mirrored_pair_pct"], 85.0)
        self.assertAlmostEqual(mp["cascode_stack"]["dy_in_H"], 1.5, places=1)

    def test_retriever_bilingual_and_spice_knn(self):
        ret = TopologyRetriever()
        self.assertGreaterEqual(ret.n_docs, 400)
        hits_zh = ret.search_by_text("折叠共源共栅 共模反馈", top_k=5)
        self.assertEqual(len(hits_zh), 5)
        self.assertTrue(any(h["category"] in ("2_cmfb_diff", "3_opamp_ota_amp") for h in hits_zh))

        # Feed a real 2-stage Miller opamp SPICE netlist and verify structural k-NN retrieves opamps/OTAs
        miller_spice = """
        .subckt dut VDD VSS VINP VINN VOUT
        XM1 n_mir VINP vtail VSS nmos4
        XM2 n_stg1 VINN vtail VSS nmos4
        XM3 n_mir n_mir VDD VDD pmos4
        XM4 n_stg1 n_mir VDD VDD pmos4
        XM5 vtail vbias VSS VSS nmos4
        XM6 VOUT n_stg1 VDD VDD pmos4
        XM7 VOUT vbias VSS VSS nmos4
        XM8 vbias vbias VSS VSS nmos4
        R1 n_stg1 n_mil 1k
        C1 n_mil VOUT 5p
        .ends dut
        """
        rec = ret.recommend_layout_recipe(spice_text=miller_spice, top_k=5)
        self.assertEqual(rec["spice_fingerprint"]["diff_pair"], 1)
        self.assertGreaterEqual(rec["spice_fingerprint"]["current_mirror"], 2)
        self.assertEqual(len(rec["top_references"]), 5)
        self.assertGreater(rec["top_references"][0]["score"], 0.70)


class TestGenericAndCustomPdk(unittest.TestCase):
    def test_public_preset_is_self_contained(self):
        cv = SchematicCanvas("preset_check")
        self.assertEqual(cv.pdk_preset, "generic")
        self.assertEqual(set(PDK_PRESETS), {"generic"})
        self.assertEqual(set(cv.symbols), set(GENERIC_ANALOGLIB_SYMBOLS))
        self.assertEqual({sp.lib for sp in cv.symbols.values()}, {"analogLib", "basic"})
        with self.assertRaises(ValueError):
            SchematicCanvas("unknown", pdk_preset="unregistered")

    def test_default_mos_uses_master_parameters(self):
        cv = SchematicCanvas("unsized")
        m = cv.place_mos("nmos4", "M0", (0,0))
        self.assertEqual(m.params, {})
        with self.assertRaises(ValueError):
            cv.place_mos("pmos4", "M1", (1,0), w="1u")

    def test_generic_decap_exempt_from_island_count(self):
        cv = build_5t_ota_example("ota_plus_moscap")
        # Add standalone MOSCAP decap (D=S=GND, G=VDD via short local stubs)
        mcap = cv.place_mos("nmos4", "M_DECAP", (3.5, -0.75), orient="R0")
        cv.add_wire([mcap.pin("D"), (mcap.pin("D")[0] + 0.375, mcap.pin("D")[1]), (mcap.pin("S")[0] + 0.375, mcap.pin("S")[1]), mcap.pin("S")], net="GND", label="GND")
        cv.distant_stub(mcap.pin_ref("G"), "VDD_DECAP", allow_short=True, reason="intentional lint fixture")
        cv.body_tie("M_DECAP")
        rep = evaluate_readability(cv.to_snapshot(), LintThresholds(min_direct_wire_pct=75.0))
        self.assertEqual(rep.metrics["island_mos_count"], 0)
        self.assertEqual(rep.metrics["decap_or_dummy_mos_count"], 1)

    def test_all_examples_use_only_generic_symbols(self):
        for demo in (build_5t_ota_example, build_two_stage_miller_example,
                     build_folded_cascode_example, build_banba_bgr_core_example,
                     build_hyst_comparator_example):
            with self.subTest(demo=demo.__name__):
                cv = demo()
                rep = evaluate_readability(cv.to_snapshot())
                self.assertTrue(rep.passed, format_lint_report(rep))
                il = cv.emit_standalone_il("demoLib")
                for inst in cv.instances.values():
                    self.assertIs(inst.spec, GENERIC_ANALOGLIB_SYMBOLS[inst.spec.cell])
                    if inst.spec.kind in ("pmos", "nmos"):
                        self.assertEqual(inst.params, {})
                    self.assertIn(f'_schKitCreateDevice(cv "{inst.spec.lib}" "{inst.spec.cell}"', il)

    def test_custom_auxiliary_pin_opt_in(self):
        sp = symbol_spec_from_oa_query({
            "lib": "local", "cell": "r_demo", "pins": {"P": (0,.5), "N": (0,-.5), "guard": (.5,0)},
            "roles": {"SUB": "guard"}}, "res")
        cv = SchematicCanvas("tie", pdk_profile={"rx": sp})
        cv.place_res("RX", (0,0), master="rx")
        self.assertFalse(cv.wires)
        with self.assertRaises(ValueError):
            cv.iso_ties("RX", ties={"SUB":"VSS", "P":"VDD"})
        self.assertFalse(cv.wires)
        wire, = cv.iso_ties("RX", ties={"SUB":"VSS"})
        self.assertEqual(wire.net, "VSS")
        self.assertEqual(wire.points[0], (.5,0))
        self.assertEqual(evaluate_readability(cv.to_snapshot()).metrics["sig_pins"], 2)

    def test_profile_does_not_mutate_generic_registry(self):
        alt = symbol_spec_from_oa_query({"lib":"example","cell":"r_local",
                                        "pins":{"1":(0,0),"2":(0,-1)}}, "res")
        custom = SchematicCanvas("local", pdk_profile={"res":alt})
        default = SchematicCanvas("default")
        self.assertIs(custom.place_res("X", (0,0)).spec, alt)
        self.assertIs(default.place_res("X", (0,0)).spec, GENERIC_ANALOGLIB_SYMBOLS["res"])

    def test_mixed_branch_preserves_local_defaults(self):
        sp = symbol_spec_from_oa_query({"lib":"example","cell":"nch",
                                        "pins":{"g":(0,0),"d":(.5,.25),"s":(.5,-.25)}}, "nmos")
        cv = SchematicCanvas("mix", pdk_profile={"nch":sp})
        upper, lower = place_vertical_branch(cv, channel_x=0, top_y=1, dy=2,
            specs=[{"master":"pmos4","name":"P1"}, {"master":"nch","name":"N1"}])
        self.assertEqual(upper.pin("D")[0], lower.pin("d")[0])
        self.assertEqual(lower.params, {})
        self.assertIn('_schKitCreateDevice(cv "example" "nch"', cv.emit_skill())


class TestTeachingV3FirstPass(unittest.TestCase):
    def test_ic617_anti_culling_font_scaling(self):
        # 236x118 in large FSM sheet: width dominates -> ppi = 1728 / 236 = 7.322 px/in
        self.assertAlmostEqual(px_per_inch(236.0, 118.0), 1728.0 / 236.0, places=3)
        h_body = min_legible_height(236.0, 118.0, min_px=5.5)
        self.assertGreaterEqual(h_body * px_per_inch(236.0, 118.0), 5.5)
        # Compact 24x16 in analog sheet: height dominates -> ppi = 990 / 16 = 61.875 px/in
        h_small = min_legible_height(24.0, 16.0, min_px=5.5)
        self.assertGreaterEqual(h_small * px_per_inch(24.0, 16.0), 5.5)

    def test_strict_ascii_blocks_unicode_dropped_by_stick_font(self):
        self.assertEqual(assert_stick_ascii("V_ov +/- 10mV -> <= 5uA"), "V_ov +/- 10mV -> <= 5uA")
        for bad in ("CLK‾", "10±2%", "A→B", "5µA", "V≤Vmax", "foo—bar"):
            with self.assertRaises(ValueError):
                assert_stick_ascii(bad)

    def test_teaching_annotator_emits_balanced_skill(self):
        ann = TeachingAnnotator(sheet_w=120.0, sheet_h=70.0)
        ann.title(0.0, 20.0, "DEMO | v3 Teaching Sheet", "Single Band Top VDD / Bot VSS")
        ann.box(2.0, -10.0, 40.0, 15.0, "[1] Input Stage")
        ann.flow_arrow(40.5, 43.5, 16.0)
        ann.box(44.0, -10.0, 90.0, 15.0, "[2] Output Stage")
        ann.feedback_arrow([(85.0, 17.0), (85.0, 18.5), (10.0, 18.5), (10.0, 17.0)], label="Feedback Bus")
        ann.sub_banner(3.0, 12.0, "(1A) Mirror MY<->R0")
        ann.guide_grid_2x2(
            0.0, -12.0, 90.0, -32.0,
            [
                ("GUIDE 1: TRUTH", ["A B | Y", "0 1 | 1"]),
                ("GUIDE 2: FLOW", ["Step 1 -> Step 2"]),
                ("GUIDE 3: WAVE", ["CLK: ___/---\\___"]),
                ("GUIDE 4: RISKS", ["Check the M15 model limits"]),
            ],
        )
        skill = ann.emit_skill()
        self.assertIn('list("text" "drawing1")', skill)
        self.assertIn('list("annotate" "drawing4")', skill)
        self.assertIn('list("text" "drawing")', skill)
        self.assertEqual(skill.count("("), skill.count(")"))

    def test_offline_collision_detector_clean_and_shorted(self):
        cv_ok = build_5t_ota_example("ota_clean_coll")
        self.assertEqual(check_collisions_offline(cv_ok.to_snapshot()), [])

        cv_bad = SchematicCanvas("coll_bad")
        m1 = cv_bad.place_mos("nmos4", "M1", (0.0, 0.0))
        cv_bad.add_wire([m1.pin("G"), (-1.0, 0.0)], net="NET_A")
        cv_bad.add_wire([(-0.5, -1.0), (-0.5, 0.0)], net="NET_B")  # endpoint lands directly on NET_A!
        hits = check_collisions_offline(cv_bad.to_snapshot())
        self.assertGreater(len(hits), 0)
        self.assertTrue(any("END_COLLISION" in h for h in hits))

    def test_compare_oa_connectivity_exact_and_diffs(self):
        orig = {
            "ports": {"IN": "input", "OUT": "output"},
            "instances": {
                "M1": {"master": "analogLib/nmos4", "terms": {"G": "IN", "D": "OUT", "S": "VSS", "B": "VSS"}, "props": {"w": '"w_nom"', "l": '"l_nom"'}},
                "X_FF": {"master": "dut/dff", "terms": {"D": "IN", "Q": "OUT", "QN": "net42"}, "props": {}},
                "NC_QN": {"master": "basic/noConn", "terms": {"noConn": "net42"}, "props": {}},
            },
        }
        same_renamed_nc = {
            "ports": {"IN": "input", "OUT": "output"},
            "instances": {
                "M1": {"master": "analogLib/nmos4", "terms": {"G": "IN", "D": "OUT", "S": "VSS", "B": "VSS"}, "props": {"w": '"w_nom"', "l": '"l_nom"'}},
                "X_FF": {"master": "dut/dff", "terms": {"D": "IN", "Q": "OUT", "QN": "net99"}, "props": {}},
                "NC_QN": {"master": "basic/noConn", "terms": {"noConn": "net99"}, "props": {}},
            },
        }
        self.assertEqual(compare_oa_connectivity(orig, same_renamed_nc), [])
        bad = {
            "ports": {"IN": "input", "OUT": "output"},
            "instances": {
                "M1": {"master": "analogLib/nmos4", "terms": {"G": "WRONG", "D": "OUT", "S": "VSS", "B": "VSS"}, "props": {"w": '"w_alt"', "l": '"l_nom"'}},
                "X_FF": {"master": "dut/dff", "terms": {"D": "IN", "Q": "OUT", "QN": "net99"}, "props": {}},
                "NC_QN": {"master": "basic/noConn", "terms": {"noConn": "net99"}, "props": {}},
            },
        }
        diffs = compare_oa_connectivity(orig, bad)
        self.assertEqual(len(diffs), 2)
        sk = extract_connectivity_skill("mylib", "mycell", "schematic")
        self.assertEqual(sk.count("("), sk.count(")"))


class TestMultiPdkAndStandaloneIl(unittest.TestCase):
    def test_oa_query_conversion_and_pdk_profile_roundtrip(self):
        # Simulated bridge-decoded SKILL association list from _schKitQuerySymbolPins("customPdk" "nch_demo")
        oa_assoc = [
            ["lib", "customPdk"],
            ["cell", "nch_demo"],
            ["bBox", [[0.0, -0.1875], [0.25, 0.1875]]],
            [
                "pins",
                [
                    ["G", "input", [0.0, 0.0]],
                    ["D", "inputOutput", [0.25, 0.1875]],
                    ["S", "inputOutput", [0.25, -0.1875]],
                    ["B", "inputOutput", [0.25, 0.0]],
                ],
            ],
        ]
        nch = symbol_spec_from_oa_query(oa_assoc)
        self.assertEqual(nch.lib, "customPdk")
        self.assertEqual(nch.kind, "nmos")
        self.assertEqual(nch.world_pin((1.0, 2.0), "MY", "D"), (0.75, 2.1875))

        pch = symbol_spec_from_oa_query({
            "lib": "customPdk",
            "cell": "pch_demo",
            "bBox": [0.03125, -0.15625, 0.28125, 0.15625],
            "pins": {"G": [0.0, 0.0], "S": [0.25, 0.1875], "D": [0.25, -0.1875], "B": [0.25, 0.0]},
        })
        self.assertEqual(pch.kind, "pmos")

        with tempfile.TemporaryDirectory() as tmpdir:
            prof = Path(tmpdir) / "custom_pdk.json"
            save_pdk_profile({"nch_demo": nch, "pch_demo": pch}, prof)
            loaded = load_pdk_profile(prof)
            self.assertEqual(set(loaded.keys()), {"nch_demo", "pch_demo"})

            # Build a complete 5T OTA on the custom PDK
            cv = SchematicCanvas("custom_pdk_ota", pdk_preset="generic", pdk_profile=prof)
            dp = place_diff_pair(cv, cx=0.0, y=0.0, master="nch_demo", left_name="MN1", right_name="MN2",
                                 tail_name="MN0")
            load = place_current_mirror(cv, x0=-1.25, y=1.5, master="pch_demo", names=["MP1", "MP2"],
                                        dx=2.0, gate_net="VGP", diode_index=0)
            cv.connect(dp["left"].pin_ref("D"), load[0].pin_ref("D"), net="VGP")
            cv.connect(dp["right"].pin_ref("D"), load[1].pin_ref("D"), net="VOUT")
            cv.rail("VDD", y=2.5, pins=[load[0].pin_ref("S"), load[1].pin_ref("S")], port_side="left")
            cv.rail("VSS", y=-2.25, pins=[dp["tail"].pin_ref("S")], port_side="left")
            cv.add_port("VINP", (-2.25, dp["left"].pin("G")[1]), direction="input", lead_to=dp["left"].pin("G"))
            cv.add_port("VINN", (2.25, dp["right"].pin("G")[1]), direction="input", orient="MY", lead_to=dp["right"].pin("G"))
            cv.add_port("VBN", (-2.25, dp["tail"].pin("G")[1]), direction="input", lead_to=dp["tail"].pin("G"))
            cv.add_port("VOUT", (2.25, 0.75), direction="output", orient="MY", lead_to=(load[1].pin("D")[0], 0.75))

            self.assertEqual(check_collisions_offline(cv.to_snapshot()), [])
            rep = evaluate_readability(cv.to_snapshot(), thresholds_for_category("3_opamp_ota_amp"))
            self.assertTrue(rep.passed, format_lint_report(rep))

            il = cv.emit_standalone_il("demoLib", "custom_pdk_ota", backup_view="schematic_bak_orig")
            self.assertIn('_schKitCreateDevice(cv "customPdk" "nch_demo"', il)
            self.assertIn('_schKitCreateDevice(cv "customPdk" "pch_demo"', il)
            self.assertIn("schCheck(cv)", il)
            self.assertEqual(il.count("("), il.count(")"))

    def test_custom_pdk_vertical_branch_and_skill_helpers_balanced(self):
        cv = SchematicCanvas("generic_branch", pdk_preset="generic")
        cv.place_inst("vdc", "V0", (0.0, 0.0), params={"cdf": [("vdc", "1.8"), ("m", 1), ("enable", True)]})
        st = place_vertical_branch(
            cv, channel_x=2.0, top_y=1.0,
            specs=[
                {"master": "pmos4", "name": "MP0"},
                {"master": "nmos4", "name": "MN0"},
            ],
            node_nets=["OUT"],
        )
        self.assertEqual(len(st), 2)
        sk = cv.emit_skill()
        self.assertIn('list("m" 1)', sk)
        self.assertIn('list("enable" t)', sk)
        self.assertIn('"analogLib" "pmos4"', sk)
        self.assertEqual(sk.count("("), sk.count(")"))
        self.assertEqual(OA_QUERY_SYMBOL_PINS_SKILL.count("("), OA_QUERY_SYMBOL_PINS_SKILL.count(")"))
        self.assertEqual(OA_QUERY_LIBRARY_SYMBOLS_SKILL.count("("), OA_QUERY_LIBRARY_SYMBOLS_SKILL.count(")"))
        self.assertIn("generic", PDK_PRESETS)
        self.assertIn("nmos4", GENERIC_ANALOGLIB_SYMBOLS)

    def test_compare_oa_connectivity_custom_pdk_prefix(self):
        bad = {
            "ports": {"IN": "input"},
            "instances": {
                "M1": {"master": "customPdk/nch", "terms": {"G": "IN", "D": "IN", "S": "VSS", "B": "VSS"}, "props": {}},
            },
        }
        diffs = compare_oa_connectivity(bad, bad, require_params_prefixes=("customPdk/",))
        self.assertTrue(any("INCOMPLETE" in d and "missing device parameters" in d for d in diffs))


class TestIndustryStandardSymbols(unittest.TestCase):
    def test_all_16_symbol_families_validate_and_emit_balanced_skill(self):
        drawings = [
            make_inv_buf("INV1", inverted=True),
            make_inv_buf("BUF1", inverted=False, tag="4x"),
            make_and_nand("NAND2", ("A", "B"), inverted=True),
            make_and_nand("AND3", ("A", "B", "C"), inverted=False),
            make_and_nand("NAND4", ("A", "B", "C", "D"), inverted=True),
            make_or_nor("NOR2", ("A", "B"), inverted=True),
            make_or_nor("OR3", ("A", "B", "C"), inverted=False),
            make_or_nor("NOR4", ("A", "B", "C", "D"), inverted=True),
            make_aoi_oai("AOI21_CELL", "AOI21"),
            make_aoi_oai("OAI21_CELL", "OAI21"),
            make_aoi_oai("AOI22_CELL", "AOI22"),
            make_aoi_oai("OAI22_CELL", "OAI22"),
            make_aoi_oai("AOI211_CELL", "AOI211"),
            make_aoi_oai("OAI211_CELL", "OAI211"),
            make_schmitt("SCH_INV", inverted=True, tag="HYST"),
            make_schmitt("SCH_BUF", inverted=False),
            make_dff("DFF_STD"),
            make_dff("DFF_FULL", qn_pin="QN", rst_pin="RST_N", set_pin="SET_N"),
            make_sr_latch("SR_LATCH"),
            make_triangle_amp("OTA_1", out_pins=(("VOUT", 0.0),), badge="OTA"),
            make_triangle_amp("CMP_DIFF", out_pins=(("VOP", 0.375), ("VON", -0.375)),
                              top_pins=(("VDD", "inputOutput", 1.25), ("CLK", "input", 2.0)),
                              bot_pins=(("VSS", "inputOutput", 1.25), ("EN", "input", 2.0)), badge="CMP"),
            make_switch_blade("SW_LS", top_pin="SW", bot_pin="VSS", ctrl_pin="G_N", right_pin="WELL"),
            make_switch_tgate("TG_SW", top_pins=(("EN", "input", 1.625),), bot_pins=(("ENB", "input", 1.625),)),
            make_level_shifter("LS_UP", step_up=True, badge="LV>HV"),
            make_level_shifter("LS_DN", step_up=False, vdd_hi=None, badge="HV>LV"),
            make_hv_level_shifter("HV_LS", clamp_pin="VCLAMP"),
            make_waveform_icon("DLY_10N", mode="dly", badge="10ns"),
            make_waveform_icon("RISE_DET", mode="rise", badge="RISE"),
            make_waveform_icon("FALL_DET", mode="fall", badge="FALL"),
            make_waveform_icon("OSC_CLK", mode="clk", in_pin="RUN", out_pin="CLK", bias_pin="VBIAS", badge="OSC"),
            make_selector_trapezoid("WELL_MAX2", ("A", "B"), "W_HI", top_label="MAX", badge="WELL"),
            make_selector_trapezoid("MUX4", ("D0", "D1", "D2", "D3"), "Y", top_label="MUX", badge="4:1"),
            make_analog_icon_block("IBIAS_GEN", "ibias", [("EN", "input")], [("IBN_100N", "output")], badge="IBIAS"),
            make_analog_icon_block("VCLAMP_REF", "vclamp", [("VIN", "inputOutput")], [("VOUT", "inputOutput")], badge="CLAMP"),
            make_analog_icon_block("NONOV_GEN", "nonov", [("CLK", "input")], [("PH1", "output"), ("PH2", "output")], badge="NONOV"),
            make_analog_icon_block("DRV_4X", "driver", [("IN", "input")], [("OUT", "output")], badge="DRV"),
            make_analog_icon_block("VX_DET", "vx", [("VSENSE", "input")], [("TRIP", "output")], badge="DET"),
            make_balanced_block(
                "BIG_FSM_20PIN",
                left_pins=[(f"in_{i}", "input") for i in range(20)],
                right_pins=[(f"out_{i}", "output") for i in range(20)],
                top_pins=[("VDD", "inputOutput"), ("VDDH", "inputOutput")],
                bot_pins=[("VSS", "inputOutput")],
                title="CONTROL FSM CORE",
                max_hw=1.8,
            ),
            make_balanced_block("PWR_BRIDGE", [("G1", "input"), ("G2", "input")], [("SW", "inputOutput")],
                                [("PVDD", "inputOutput")], [("PGND", "inputOutput")], title="PWR BRIDGE", emblem="bridge"),
            make_balanced_block("ZCD_SUB", [("VINP", "input"), ("VINN", "input")], [("TRIP", "output")],
                                [("VDD", "inputOutput")], [("VSS", "inputOutput")], title="ZCD MUX", emblem="mux_cmp"),
            make_balanced_block("SAR_SUB", [("VIN", "input"), ("CLK", "input")], [("DOUT", "output")],
                                [("VDD", "inputOutput")], [("VSS", "inputOutput")], title="10B SAR", emblem="sar_dac"),
        ]
        for d in drawings:
            errs = d.validate()
            self.assertEqual(errs, [], f"{d.cell} failed validate(): {errs}")
            self.assertLessEqual(d.height_to_width(), 2.2, f"{d.cell} too tall: H/W={d.height_to_width()}")
            il = d.emit_standalone_il("demoLib", backup_view="symbol_bak_orig")
            self.assertIn("schSymbolToPinList", il)
            self.assertEqual(il.count("("), il.count(")"))
        self.assertEqual(OA_READ_SYMBOL_PORTS_SKILL.count("("), OA_READ_SYMBOL_PORTS_SKILL.count(")"))

    def test_symbol_to_parent_schematic_parallel_bus_integration(self):
        # Build two adjacent blocks with 1:1 matching pin Y coordinates for straight horizontal buses
        bus_ys = {"d0": 0.75, "d1": 0.25, "d2": -0.25, "d3": -0.75}
        blk_a = make_balanced_block(
            "BLK_TX",
            left_pins=[("clk", "input"), ("en", "input")],
            right_pins=[(k, "output") for k in bus_ys],
            top_pins=[("VDD", "inputOutput")],
            bot_pins=[("VSS", "inputOutput")],
            right_y_override=bus_ys,
            title="TX BLOCK",
        )
        blk_b = make_balanced_block(
            "BLK_RX",
            left_pins=[(k, "input") for k in bus_ys],
            right_pins=[("done", "output")],
            top_pins=[("VDD", "inputOutput")],
            bot_pins=[("VSS", "inputOutput")],
            left_y_override=bus_ys,
            title="RX BLOCK",
        )
        cv = SchematicCanvas("top_parallel_bus", pdk_preset="generic")
        cv.register_symbol("BLK_TX", blk_a.to_symbol_spec("myLib"))
        cv.register_symbol("BLK_RX", blk_b.to_symbol_spec("myLib"))
        x_tx = cv.place_inst("BLK_TX", "X_TX", (0.0, 0.0))
        x_rx = cv.place_inst("BLK_RX", "X_RX", (8.0, 0.0))
        for sig in bus_ys:
            p1 = x_tx.pin(sig)
            p2 = x_rx.pin(sig)
            self.assertAlmostEqual(p1[1], p2[1], places=4)
            cv.connect(x_tx.pin_ref(sig), x_rx.pin_ref(sig), net=sig, label=sig)
        cv.rail("VDD", y=2.5, pins=[x_tx.pin_ref("VDD"), x_rx.pin_ref("VDD")], port_side="left")
        cv.rail("VSS", y=-2.5, pins=[x_tx.pin_ref("VSS"), x_rx.pin_ref("VSS")], port_side="left")
        self.assertEqual(check_collisions_offline(cv.to_snapshot()), [])

    def test_symbol_validator_catches_offgrid_and_tall_aspect(self):
        inv = make_inv_buf("BAD_SYM")
        inv.pins["A"] = (0.01, 0.0)
        errs = inv.validate()
        self.assertTrue(any("PIN_OFF_GRID" in e for e in errs))
        tall = make_balanced_block(
            "TALL_SYM",
            left_pins=[(f"p{i}", "input") for i in range(16)],
            right_pins=[("y", "output")],
            min_w=2.0,
            max_hw=10.0,
        )
        self.assertTrue(any("ASPECT_RATIO_TALL" in e for e in tall.validate(max_hw=2.2)))


if __name__ == "__main__":
    unittest.main()
