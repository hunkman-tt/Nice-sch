"""Offline regressions for portability, OA validation and generated source."""
import tempfile
import unittest
import json
import re
from dataclasses import replace
from pathlib import Path

import sch_kit as k
from sch_kit.demo import build_demo, expected_divider
from sch_kit.skill_io import balanced


class Portability(unittest.TestCase):
    def test_examples(self):
        for name in k.__all__:
            if not name.startswith("build_"):
                continue
            with self.subTest(example=name):
                cv = getattr(k, name)()
                snap = cv.to_snapshot()
                self.assertFalse(k.check_collisions_offline(snap))
                self.assertTrue(k.evaluate_readability(snap).passed)
                self.assertTrue(balanced(cv.emit_standalone_il("scratch", backup_view="bak")))

    def test_three_terminal_custom_mos(self):
        sp = k.symbol_spec_from_oa_query({"lib":"PDK", "cell":"nch",
             "pins":{"g":(0,0), "d":(.375,.25), "s":(.375,-.25)}})
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"pdk.json"
            k.save_pdk_profile({"nch":sp}, path)
            cv = k.SchematicCanvas("custom", pdk_preset="generic", pdk_profile=k.load_pdk_profile(path))
        dp = k.place_diff_pair(cv, 0, 0, "nch", "M1", "M2", "1u", "100n", tail_name="M0")
        self.assertEqual(dp["tail"].pin("D")[0], 0)
        self.assertFalse(sp.has_role("B"))
        self.assertIn('list("d")', cv.emit_skill())

    def test_resistor_numeric_terminals(self):
        sp = k.symbol_spec_from_oa_query({"lib":"PDK", "cell":"rx",
             "pins":{"1":(0,.375), "2":(0,-.375)}}, kind="res", roles={"PLUS":"1","MINUS":"2"})
        cv = k.SchematicCanvas("div", pdk_preset="generic", pdk_profile={"rx":sp})
        r = cv.place_inst("rx", "R1", (0, 0))
        self.assertEqual(r.pin("PLUS"), (0, .375))
        self.assertEqual(r.pin("MINUS"), (0, -.375))

    def test_off_grid(self):
        with self.assertRaises(ValueError):
            sp = k.symbol_spec_from_oa_query({"lib":"PDK", "cell":"rx",
                 "pins":{"1":(0,.381), "2":(0,-.375)}}, kind="res")
            cv = k.SchematicCanvas("div", pdk_preset="generic", pdk_profile={"rx":sp})
            cv.place_inst("rx", "R1", (0, 0))

    def test_typed_cdf(self):
        cv = k.SchematicCanvas("custom", pdk_preset="generic")
        k.place_vertical_branch(cv, 0, 0, [{"name":"M1","master":"nmos4","cdf":[("nf",2),("on",True)]}])
        self.assertIn('list("nf" 2) list("on" t)', cv.emit_skill())

    def test_short_via_unnamed_wire(self):
        cv = k.SchematicCanvas("short")
        cv.add_wire([(0,0),(1,0)], net="a")
        cv.add_wire([(1,0),(1,1)])
        cv.add_wire([(1,1),(2,1)], net="b")
        with self.assertRaises(ValueError):
            cv.emit_standalone_il("scratch")

    def test_duplicate_port(self):
        with self.assertRaises(ValueError):
            k.make_and_nand("duplicate", ["A","A"]).emit_skill()

    def test_no_supplies(self):
        gate = k.make_and_nand("NAND4", list("ABCD"), vdd_pin=None, vss_pin=None)
        self.assertEqual(set(gate.pin_dirs), set("ABCDY"))
        self.assertFalse(gate.validate())
        self.assertTrue(balanced(gate.emit_standalone_il("scratch")))

    def test_large_symbol(self):
        sym = k.make_balanced_block("digital", [(f"in{i}","input") for i in range(20)],
                                    [(f"out{i}","output") for i in range(20)])
        self.assertFalse(sym.validate(max_hw=1.8))
        self.assertEqual(len(sym.port_order), 40)
        self.assertTrue(balanced(sym.emit_standalone_il("scratch")))

    def test_fresh_demo_and_write_guards(self):
        cv, sym = build_demo()
        for obj in (cv, sym):
            self.assertTrue(balanced(obj.emit_standalone_il("scratch")))
            with self.assertRaises(ValueError):
                obj.emit_standalone_il("bad\nlib")
            with self.assertRaises(ValueError):
                obj.emit_standalone_il("scratch", backup_view="schematic" if obj is cv else "symbol")

    def test_divider_readback(self):
        raw = [["ports", [[n, [d, 1, n]] for n, d in
                         (("VDD","inputOutput"), ("VSS","inputOutput"), ("VOUT","output"))]],
               ["instances", [[ref, "analogLib", "res", [["PLUS", a], ["MINUS", b]],
                               [["@view","symbol"], ["@numInst","1"], ["r",'"10k"']]]
                              for ref, a, b in [("R1","VDD","VOUT"), ("R2","VOUT","VSS")]]]]
        self.assertEqual(k.oa_to_manifest(raw), expected_divider())

    def test_oa_arrays(self):
        raw = [["instances", [["R1","PDK","rx",[0,0],"R0",[[-1,-2],[1,2]],[["1",[0,1]]]]]]]
        row = k.normalize_oa_readability(raw)["instances"][0]
        self.assertEqual(row["bbox"], [-1,-2,1,2])
        self.assertEqual(row["pins"], {"1":[0,1]})

    def test_missing_required_on_both_sides(self):
        raw = [["ports", [["P",["input",1,"P"]]]],
               ["instances", [["R1","PDK","rx",[["1","P"],["2","VSS"]],
                                [["@numInst","1"],["@view","symbol"],["r",'"10k"']]]]]]
        self.assertFalse(k.compare_oa_connectivity(raw, raw, cdf_keys={"PDK/rx":["r"]}))
        self.assertTrue(k.compare_oa_connectivity(raw, raw, cdf_keys={"PDK/rx":["length"]}))
        rec = k.oa_to_manifest(raw)
        self.assertEqual(rec["instances"][0]["params"], {"r":"10k"})
        self.assertEqual(rec["pins"]["P"]["net"], "P")


class CadenceAndPdk(unittest.TestCase):
    @staticmethod
    def alt(cell, kind, pins, **kwargs):
        return k.symbol_spec_from_oa_query({"lib":"alt","cell":cell,"pins":pins,**kwargs},kind)

    def test_custom_profile_inherits_generic(self):
        cv = k.SchematicCanvas("local", pdk_profile={"myR":k.GENERIC_ANALOGLIB_SYMBOLS["res"]})
        self.assertEqual(cv.pdk_preset, "generic")
        cv.place_res("R", (0,0), cdf={"r":"22k"})
        cv.place_cap("C", (1,0), cdf={"c":"1p"})
        cv.place_pnp("Q", (2,0))
        il = cv.emit_standalone_il("scratch")
        self.assertEqual(il.count('_schKitCreateDevice(cv "analogLib"'), 3)
        self.assertNotIn('list("m" "1")', il)
        self.assertIn('list("r" "22k")', il)

    def test_single_query_and_body_bbox(self):
        raw = [["lib","alt"],["cell","demo_nmos"],
               ["bBox",[[-1,-1],[1,1]]], ["body_bbox",[[.0625,-.125],[.25,.125]]],
               ["pins",[["g","input",[0,0]],["d","inputOutput",[.25,.25]],["s","inputOutput",[.25,-.25]]]]]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"single.json"
            path.write_text(json.dumps(raw),encoding="utf8")
            sp = k.load_pdk_profile(path)["demo_nmos"]
        self.assertEqual(sp.kind, "nmos")
        self.assertEqual(sp.body_bbox, (.0625,-.125,.25,.125))
        with self.assertRaises(ValueError):
            replace(sp, roles={"G":"d"})

    def test_passive_b_is_not_always_bulk(self):
        sp = self.alt("poly","res",{"A":(0,0),"B":(0,-.625)},roles={"PLUS":"A","MINUS":"B"})
        cv,_ = build_demo(sp, {"resistance":"10k"})
        with self.assertRaises(ValueError):
            cv.iso_ties("R1", ties={"B":"VSS"})
        self.assertEqual(k.evaluate_readability(cv.to_snapshot()).metrics["sig_pins"],4)

    def test_rotated_divider(self):
        sp = self.alt("poly","res",{"1":(0,0),"2":(0,-.75)})
        for o1 in ("R0","MX","R180","MY"):
            for o2 in ("R0","MX","R180","MY"):
                cv = k.SchematicCanvas("div",pdk_profile={"poly":sp})
                k.place_divider_chain(cv,1,1,[dict(name="R1",master="poly",orient=o1),
                                             dict(name="R2",master="poly",orient=o2)], ["tap"])
                wire, tap = cv.wires
                self.assertLess(wire.points[-1][1],tap.points[0][1])
                self.assertLess(tap.points[0][1],wire.points[0][1])

    def test_miller_geometry_and_parameters(self):
        r = self.alt("poly","res",{"1":(0,0),"2":(0,.625)},cdf_map={"width":"width","length":"length","segments":"n"})
        c = self.alt("mim","cap",{"P":(.25,.125),"N":(1,.125)})
        cv = k.SchematicCanvas("mill",pdk_profile={"rx":r,"cx":c})
        a,b = k.place_miller_rc(cv,(-3,1),(3,1),0,"R1","C1",r_master="rx",c_master="cx",
                                r_seg_w="1u",r_seg_l="8u",r_segs=2,c_cdf={"value":"800f"})
        self.assertEqual(a.orient,"R270")
        self.assertEqual(b.orient,"R0")
        self.assertIn('list("n" 2)',cv.emit_skill())
        self.assertIn('list("value" "800f")',cv.emit_skill())
        with self.assertRaises(ValueError):
            cv.place_cap("bad",(0,0),w="2u",l="2u",master="cx",cdf={"value":"1p"})

    def test_mapped_custom_resistor_without_default_geometry(self):
        r = self.alt("r_local", "res", {"A":(0,0), "B":(0,-1)},
                     roles={"PLUS":"A", "MINUS":"B"},
                     cdf_map={"width":"scale_x", "length":"scale_y", "segments":"copies"},
                     cdf_types={"copies":"int"}, cdf_order=("copies","scale_y","scale_x"))
        cv = k.SchematicCanvas("mapped", pdk_profile={"r":r})
        cv.place_res("R1", (0,0), master="r", seg_w="x", seg_l="y", segs=3)
        self.assertIn('list("copies" 3) list("scale_y" "y") list("scale_x" "x")', cv.emit_skill())
        with self.assertRaises(ValueError):
            cv.place_res("R2", (1,0), seg_w="x", seg_l="y")

    def test_native_params_survive_vertical_stack(self):
        sp = self.alt("nch","nmos",{"D":(.25,.25), "G":(0,0), "S":(.25,-.25)},
                      cdf_order=["enable","fingers","wf"],cdf_map={"nf":"fingers"},
                      cdf_types={"fingers":"int","enable":"boolean"},cdf_readonly=["area"])
        cv = k.SchematicCanvas("stack", pdk_profile={"n":sp})
        k.place_vertical_branch(cv,0,0,[dict(master="n",name="M1",wf="9u",nf="3",enable=True)])
        il = cv.emit_skill()
        self.assertIn('list("enable" t) list("fingers" 3) list("wf" "9u")', il)
        self.assertEqual(set(cv.instances["M1"].params), {"wf", "nf", "enable"})
        cv.place_inst("n","M2",(2,0),params={"area":"1u"})
        with self.assertRaises(ValueError):
            cv.emit_skill()

    def test_terminal_is_not_an_unconnected_crossing(self):
        cv = k.SchematicCanvas("cross",pdk_preset="generic")
        cv.place_inst("res","R1",(0,0))
        cv.add_wire([(-1,0),(1,0)],net="A")
        cv.add_wire([(0,-.125),(0,.125)],net="B")
        with self.assertRaisesRegex(ValueError,"SHORT"):
            cv.emit_skill()
        cv.add_port("A",(2,2))
        with self.assertRaises(ValueError):
            cv.add_port("B",(2,2))

    def test_boolean_readback(self):
        raw = [["ports",[]],["instances",[["X1","alt","cell",[["A","in"]],
               [["@numInst","1"],["@view","symbol"],["@bool/on","boolean"],["on","nil"],["text",'"nil"']]]]]]
        p = k.oa_to_manifest(raw)["instances"][0]["params"]
        self.assertIs(p["on"],False)
        self.assertEqual(p["text"],"nil")

    def test_ciw_compatibility_guards(self):
        cv,sym = build_demo()
        il = cv.emit_standalone_il("scratch")
        self.assertIn("cdfgForm = nil",il)
        self.assertIn("effective = cdfGetInstCDF(inst)",il)
        self.assertIn("_schKitVerifyPlaced(_schKitCreateDevice",il)
        self.assertLess(il.index("schCheck(cv)"),il.index('_schKitCheckNet(cv "R1"'))
        self.assertLess(il.index('_schKitCheckNet(cv "R2"'),il.index("dbSave(cv)"))
        sy = sym.emit_standalone_il("scratch")
        self.assertIn('"device label" "[@partName]"',sy)
        self.assertNotIn("cv~>termOrder =",sy)
        self.assertIn("schGetPinOrder(cv)",sy)
        self.assertIn("pinList->ports",sy)
        for key in k.__all__:
            if key.startswith("OA_"):
                self.assertTrue(balanced(getattr(k,key)),key)

    def test_custom_divider_geometry(self):
        for span in (.125,.25,.375,.5,.5625,.625,.75,.875,1.,1.25,1.5):
            for x,y in ((0,span),(0,-span),(span,0),(-span,0)):
                sp = self.alt("rx","res",{"1":(.125,0),"2":(.125+x,y)})
                cv,_ = build_demo(sp,{"value":"10k"})
                a,b = cv.instances.values()
                self.assertTrue(a.pin("1")[1] > a.pin("2")[1] > 0 > b.pin("1")[1] > b.pin("2")[1])
                self.assertEqual(a.pin("1")[0],0)
                self.assertEqual(expected_divider(sp,{"value":"10k"})["instances"][0]["terms"],
                                 {"1":"VDD","2":"VOUT"})

    def test_call_arity(self):
        # Only check the argument forms emitted by these generators. This is not a CIW parser.
        expected = dict(schCreateSymbolLabel=9, dbOpenCellViewByType=5, schCreatePin=7,
                        schCreateWire=7, schCreateWireLabel=9, dbCreatePin=4, dbCreateTerm=3,
                        schCheck=1, schSymbolToPinList=3, dbCopyCellView=7, dbCreateInst=5)
        sources = [getattr(k,f)().emit_standalone_il("scratch",backup_view="bak")
                   for f in k.__all__ if f.startswith("build_")]
        sources.append(k.make_and_nand("nand").emit_standalone_il("scratch"))
        seen = set()
        for source in sources:
            flat = re.sub(r'"(?:\\.|[^"\\])*"|;[^\n]*', 'STR',source)
            while "(" in flat:
                def replace_call(m):
                    func,args = m.groups()
                    if func in expected:
                        seen.add(func)
                        self.assertEqual(len(args.split()),expected[func],(func,args))
                    return "expr"
                flat, n = re.subn(r"([A-Za-z_]\w*|')?\(([^()]*)\)",replace_call,flat)
                self.assertTrue(n)
        self.assertEqual(seen,set(expected))


if __name__ == "__main__":
    unittest.main()
