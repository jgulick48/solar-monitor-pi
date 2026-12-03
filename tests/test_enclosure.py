"""The enclosure (esphome/enclosure/boiler-probes-box.scad) against the carrier board it holds
(esphome/carrier/build_board.py): the standoffs under the mounting holes, the port windows, the jacks' holes, HEAT and
the ESP board's place. Both are read as source (OpenSCAD and KiCad's Python aren't needed).

The board's y runs from its back (BOOT) edge; the case's carrier y from its front (RESET) edge: y_case = 60 - y_board.
Run: python3 -m unittest discover -s tests -v"""
import ast
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "esphome")


def board():
    with open(os.path.join(ROOT, "carrier", "build_board.py")) as f:
        src = f.read()
    consts = {}
    for node in ast.parse(src).body:
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    try:
                        consts[t.id] = ast.literal_eval(node.value)
                    except ValueError:
                        pass
                elif isinstance(t, ast.Tuple) and isinstance(node.value, ast.Tuple):
                    for n, v in zip(t.elts, node.value.elts):
                        try:
                            consts[n.id] = ast.literal_eval(v)
                        except ValueError:
                            pass
    return src, consts


def scad(name):
    with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
        m = re.search(rf"^{name} = (.+?);", f.read(), re.M)
    assert m, name
    return ast.literal_eval(m.group(1))


class EnclosureFitsCarrier(unittest.TestCase):
    def setUp(self):
        self.src, self.c = board()
        self.H = self.c["H"]

    def test_size_and_esp_board(self):
        self.assertEqual((scad("car_l"), scad("car_w")), (self.c["W"], self.H))
        self.assertEqual(scad("esp_x"), self.c["ESP_X0"])
        self.assertAlmostEqual(scad("esp_y"), self.H - (self.c["ESP_Y0"] + self.c["ESP_W"]))   # its front edge

    def test_standoffs_under_the_mounting_holes(self):
        want = sorted([x, round(self.H - y, 3)] for x, y in self.c["HOLES"])
        self.assertEqual(sorted(scad("car_holes")), want)

    def test_port_windows(self):
        self.assertEqual(scad("port_x"), sorted({x for _n, _s, x, _g in self.c["PORTS"]}))

    def test_jacks_and_heat(self):
        c = self.c                                                 # the DIN layout has its own jacks (DIN_JACKS)
        self.assertEqual(scad("ct_jack_y"), [self.H - y for _r, _l, y, _g in sorted(c["BOX_JACKS"], key=lambda j: j[1])])
        mid, pitch = self.H - c["BOX_HEAT_Y"], c["TERM_PITCH"]
        self.assertEqual([round(v, 2) for v in scad("heat_y")], [round(mid - pitch, 2), round(mid + pitch, 2)])
        self.assertIn('self.terminal("J11", "HEAT", W - TERM_IN, BOX_HEAT_Y + TERM_PITCH, "right"', self.src)

    def test_terminal_blocks_and_jacks(self):
        """The case's block width is the header's, and the jack's collar reaches the wall: it stands
        (collar front - JACK_EDGE) past the board's edge, more than the gap between the board and the wall."""
        c = self.c
        a0, a1, _c0, c1 = c["TERM_BODY"]
        self.assertAlmostEqual(scad("term_w"), round(a1 - a0, 1), places=1)
        self.assertAlmostEqual(a0 + a1, 2 * c["TERM_PITCH"])        # the block is centred on its middle pin
        self.assertAlmostEqual(scad("term_out"), 0.6)
        self.assertIn("TERM_IN = TERM_BODY[3] - 0.6", self.src)
        self.assertGreater(6.3 - c["JACK_EDGE"], scad("gap") + 1.0)
        self.assertLess(6.5 - c["JACK_EDGE"], scad("gap") + scad("wall"))       # and not past the outside
        self.assertGreaterEqual(scad("ct_hole_d"), 6.0 + 1.0)
        self.assertEqual(scad("ct_axis_h"), 2.5)


if __name__ == "__main__":
    unittest.main()
