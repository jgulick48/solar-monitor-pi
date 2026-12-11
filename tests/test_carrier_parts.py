"""The per-board build sheets, esphome/carrier/fab/<variant>/README.md, against the board files they are made from.
Run: python3 -m unittest tests.test_carrier_parts -v"""
import csv
import importlib.util
import os
import re
import unittest
from unittest import mock

CARRIER = os.path.join(os.path.dirname(__file__), "..", "esphome", "carrier")


def load():
    spec = importlib.util.spec_from_file_location("carrier_parts_readme", os.path.join(CARRIER, "parts_readme.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = load()
AIN_ONLY = [f"J{i}" for i in range(17, 22)] + ["U2", "D1", "D2", "D3"] + [f"R{i}" for i in range(13, 19)] + \
           [f"C{i}" for i in range(4, 8)]


def path(v, name):
    return os.path.join(CARRIER, "fab", v, name)


def readme(v):
    with open(path(v, "README.md"), encoding="utf-8") as f:
        return f.read()


def table_refs(text):
    return set(re.findall(r"^\| ([A-Z]+\d+) \|", text, re.M))


class Readmes(unittest.TestCase):
    def test_sixteen_variants(self):
        self.assertEqual(len(MOD.VARIANTS), 16)
        self.assertEqual(len(set(MOD.VARIANTS)), 16)
        for v in MOD.VARIANTS:
            self.assertTrue(os.path.isdir(path(v, "")), v)

    def test_up_to_date(self):
        """--check passes: every README is what parts_readme.py makes of the board now."""
        self.assertEqual(MOD.main(["--check"]), 0)

    def test_soldering_list_has_every_part_once(self):
        """SOLDER.md: one row per reference with its value, nothing else; mounting holes are not parts."""
        import pathlib
        for v in MOD.VARIANTS:
            with open(path(v, "SOLDER.md"), encoding="utf-8") as f:
                text = f.read()
            rows = [line.split(" | ") for line in text.splitlines() if line.startswith("| ") and "---" not in line
                    and not line.startswith("| Ref")]
            refs = [r[0].strip("| ") for r in rows]
            on_board = {r for r, *_ in MOD.footprints(pathlib.Path(path(v, f"carrier-{v}.kicad_pcb"))) if r[0] != "H"}
            self.assertEqual(sorted(refs), sorted(on_board), v)
            self.assertTrue(all(len(r) == 2 and r[1].strip(" |") for r in rows), v)
            self.assertEqual("## Already fitted by JLCPCB" in text, "smd" in v, v)
            self.assertIn("| R1 | 4.7 kΩ |", text)
            self.assertIn(f"| J3 | P1: 3-pin {'5.08' if v.endswith('-508') else '3.81'} mm block |", text)
            if "smd" in v:                                  # the factory's parts are below the heading, the rest above
                by_hand = text.split("## Already fitted by JLCPCB")[0]
                self.assertNotIn("| R1 |", by_hand)
                self.assertIn("| J1 |", by_hand)

    def test_every_footprint_has_a_row(self):
        for v in MOD.VARIANTS:
            boards = MOD.footprints(__import__("pathlib").Path(path(v, f"carrier-{v}.kicad_pcb")))
            self.assertGreater(len(boards), 30, v)
            self.assertEqual({r for r, *_ in boards}, table_refs(readme(v)), v)

    def test_smd_names_the_lcsc_numbers(self):
        for v in MOD.VARIANTS:
            if "smd" not in v:
                continue
            text = readme(v)
            with open(path(v, f"carrier-{v}-jlc-bom.csv"), newline="", encoding="utf-8") as f:
                bom = list(csv.DictReader(f))
            self.assertGreater(len(bom), 5, v)
            for line in bom:
                for ref in line["Designator"].split(","):
                    self.assertRegex(text, rf"(?m)^\| {ref} \|.*\| JLCPCB, LCSC {line['LCSC Part #']} \|$", f"{v} {ref}")
            by_hand = {r for r in table_refs(text) if re.search(rf"(?m)^\| {r} \|.*\| by hand \|$", text)}
            self.assertIn("J1", by_hand, v)
            self.assertFalse(by_hand & {r for line in bom for r in line["Designator"].split(",")}, v)

    def test_tht_has_no_assembly_column(self):
        for v in MOD.VARIANTS:
            if "tht" in v:
                self.assertNotIn("LCSC", readme(v), v)
                self.assertNotIn("JLCPCB", readme(v), v)

    def test_analog_parts_only_on_ain_boards(self):
        for v in MOD.VARIANTS:
            refs = table_refs(readme(v))
            if "-ain" in v:
                self.assertTrue(set(AIN_ONLY) <= refs, v)
                self.assertIn("ADS1115", readme(v), v)
            else:
                self.assertFalse(set(AIN_ONLY) & refs, v)
                self.assertNotIn("ADS1115", readme(v), v)

    def test_block_pitch(self):
        for v in MOD.VARIANTS:
            text = readme(v)
            yes, no = ("5.08", "3.81") if v.endswith("-508") else ("3.81", "5.08")
            self.assertIn(f"{yes} mm terminal blocks", text, v)
            self.assertIn(f"3-pin {yes} mm pluggable header", text, v)
            self.assertNotIn(f"{no} mm terminal blocks", text, v)         # D3's 3.81 mm leg spacing is not a block
            self.assertNotIn(f"3-pin {no} mm", text, v)

    def test_layout_and_links(self):
        for v in MOD.VARIANTS:
            text = readme(v)
            self.assertIn("DIN-rail board" if v.startswith("din-") else "box board", text, v)
            self.assertIn("(../../README.md)", text)
            for img in ("render-top.png", "render-bottom.png"):
                self.assertIn(f"]({img})", text)
            self.assertTrue(text.rstrip().endswith("Do not edit it by hand."), v)
            self.assertIn("`esphome/carrier/parts_readme.py`", text)

    def test_mounting_holes(self):
        for v in MOD.VARIANTS:
            n = len([r for r in table_refs(readme(v)) if r.startswith("H")])
            self.assertEqual(n, 5 if v.startswith("din-") else 4, v)


class Script(unittest.TestCase):
    def test_unknown_reference_fails_loudly(self):
        spots = {k: v for k, v in MOD.SPOTS.items() if k != "R10"}
        with mock.patch.object(MOD, "SPOTS", spots):
            with self.assertRaises(SystemExit) as cm:
                MOD.build("tht")
        self.assertIn("R10", str(cm.exception))

    def test_unknown_footprint_fails_loudly(self):
        with self.assertRaises(SystemExit) as cm:
            MOD.part("R5", "4.7k", "R_1206_3216Metric")
        self.assertIn("R5", str(cm.exception))

    def test_unknown_variant(self):
        with self.assertRaises(SystemExit):
            MOD.main(["tht-nope"])

    def test_deterministic_order(self):
        self.assertEqual(MOD.refs_text(["R10", "R2", "R1", "R3", "R15"]), "R1–R3, R10, R15")
        self.assertEqual(MOD.refs_text(["J12", "J16"]), "J12, J16")
        self.assertEqual(MOD.build("tht"), MOD.build("tht"))

    def test_ports_agree_with_build_script(self):
        with open(os.path.join(CARRIER, "build_board.py"), encoding="utf-8") as f:
            board = f.read()
        block = re.search(r"^PORTS = \[(.*?)\]$", board, re.S | re.M).group(1)
        self.assertEqual(dict(re.findall(r'\("(P\d)", "\w+", \d+, "(GPIO\d+)"\)', block)), MOD.PORTS)


if __name__ == "__main__":
    unittest.main()
