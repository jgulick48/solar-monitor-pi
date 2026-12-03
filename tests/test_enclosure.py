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
        self.assertEqual(scad("heat_c"), self.H - c["BOX_HEAT_Y"])
        self.assertIn('BOX_HEAT_Y + TERM_PITCH,', self.src)          # the block is centred on BOX_HEAT_Y

    def test_terminal_blocks_and_jacks(self):
        """The case's block width is the header's, and the jack's collar reaches the wall: it stands
        (collar front - JACK_EDGE) past the board's edge, more than the gap between the board and the wall."""
        c = self.c
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
            case = f.read()
        self.assertEqual(scad("term"), c["TERM_PITCH"])             # the default case is for the default board
        for body, pitch in ((c["TERM_BODY"], c["TERM_PITCH"]), (c["TERM_508_BODY"], c["TERM_508_PITCH"])):
            a0, a1, _c0, _c1 = body
            self.assertIn(f"{round(a1 - a0, 1)}", re.search(r"^term_w = (.+?);", case, re.M).group(1))
            self.assertAlmostEqual(a0 + a1, 2 * pitch)              # the block is centred on its middle pin
        self.assertAlmostEqual(scad("term_out"), 0.6)
        self.assertIn("TERM_IN = TERM_BODY[3] - 0.6", self.src)
        self.assertIn("TERM_508_IN = TERM_508_BODY[3] - 0.6", self.src)
        # 3.81 mm blocks get a window each, with a post between them at least 1.6 mm wide (four 0.4 mm lines)
        ports = sorted(scad("port_x"))
        self.assertGreaterEqual(min(b - a for a, b in zip(ports, ports[1:])) - 12.9 - 2 * scad("term_win"), 1.6)
        self.assertGreater(6.3 - c["JACK_EDGE"], scad("gap") + 1.0)
        self.assertLess(6.5 - c["JACK_EDGE"], scad("gap") + scad("wall"))       # and not past the outside
        self.assertGreaterEqual(scad("ct_hole_d"), 6.0 + 1.0)
        self.assertEqual(scad("ct_axis_h"), 2.5)


if __name__ == "__main__":
    unittest.main()
