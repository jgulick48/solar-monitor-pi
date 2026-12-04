"""The DIN-rail case (esphome/enclosure/boiler-probes-din.scad) against the DIN carrier board it holds
(esphome/carrier/build_board.py, the DIN_* layout): standoffs under the mounting holes, ports, jacks, HEAT, the ESP
board's place, and the case's pillars inside the board's notches. Both are read as source.

The case's sizes are in board coordinates (x along the rail, y down from the board's top edge), so they compare
directly. Run: python3 -m unittest discover -s tests -v"""
import ast
import os
import re
import unittest

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "esphome")


def board():
    """The board script's module-level constants, worked out in order (they refer to each other)."""
    with open(os.path.join(ROOT, "carrier", "build_board.py")) as f:
        tree = ast.parse(f.read())
    consts = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        try:
            value = eval(compile(ast.Expression(node.value), "build_board.py", "eval"), {"__builtins__": {}}, dict(consts))
        except Exception:
            continue                      # needs KiCad (pcbnew.FromMM and the like): not a size
        t = node.targets[0]
        if isinstance(t, ast.Name):
            consts[t.id] = value
        elif isinstance(t, ast.Tuple):
            for n, v in zip(t.elts, value):
                consts[n.id] = v
    return consts


def scad(name):
    with open(os.path.join(ROOT, "enclosure", "boiler-probes-din.scad")) as f:
        m = re.search(rf"^{name} = (.+?);", f.read(), re.M)
    assert m, name
    return ast.literal_eval(m.group(1))


class DinCaseFitsDinCarrier(unittest.TestCase):
    def setUp(self):
        self.c = board()

    def test_size_and_esp_board(self):
        c = self.c
        self.assertEqual((scad("car_l"), scad("car_w")), (c["DIN_W"], c["DIN_H"]))
        self.assertEqual(scad("esp_x"), c["DIN_ESP_X0"])
        self.assertAlmostEqual(scad("esp_end"), c["DIN_ESP_END"] - c["DIN_H"])
        # the ESP board and the PoE module's overhang (6 mm past its BOOT-side edge) stay on the carrier
        self.assertGreaterEqual(c["DIN_ESP_X0"] - 6, 0)

    def test_standoffs_under_the_mounting_holes(self):
        self.assertEqual(sorted(scad("car_holes")), sorted([x, y] for x, y in self.c["DIN_HOLES"]))

    def test_ports_jacks_and_heat(self):
        c = self.c
        self.assertEqual(scad("port_top_x"), [x for _n, s, x, _g in c["DIN_PORTS"] if s == "top"])
        self.assertEqual(scad("port_bottom_x"), [x for _n, s, x, _g in c["DIN_PORTS"] if s == "bottom"])
        self.assertEqual(scad("heat_x"), c["DIN_HEAT_X"])
        self.assertEqual(scad("ct_jack_x"), [x for _r, _l, x, _g in c["DIN_JACKS"]])

    def test_same_pins_as_the_box_board(self):
        """One firmware for both boards: every port is on the GPIO it has on the box layout."""
        self.assertEqual({n: g for n, _s, _x, g in self.c["DIN_PORTS"]}, {n: g for n, _s, _x, g in self.c["PORTS"]})

    def test_pillars_stand_in_the_notches(self):
        notches = sorted(self.c["DIN_NOTCHES"])
        pillars = sorted(scad("pillars"))
        self.assertEqual(len(pillars), len(notches))
        W, H = self.c["DIN_W"], self.c["DIN_H"]
        for (nx0, ny0, nx1, ny1), (px0, py0, px1, py1), (sx, sy) in zip(notches, pillars, sorted(scad("pillar_screw"))):
            for edge, n, p in ((0, nx0, px0), (0, ny0, py0), (W, nx1, px1), (H, ny1, py1)):
                if n == edge:                       # open side: the pillar runs on into the wall
                    self.assertEqual(p, edge)
                else:                               # 0.5 mm of room to the notch's side
                    self.assertAlmostEqual(abs(p - n), 0.5)
            self.assertTrue(px0 + 2 <= sx <= px1 - 2 and py0 + 2 <= sy <= py1 - 2, (sx, sy))

    def test_latch_screws_clear_the_port_pins(self):
        """The latch's anchor screws come through the floor under the bottom ports. Their heads (M3 pan, 2.8 mm
        radius) stay beside the ports' pin tails (0.5 mm), not under them: 3.3 mm centre to centre. build_din() puts
        the pins TERM_IN from the bottom edge, TERM_PITCH apart. The heads also stay off the wall."""
        c = self.c
        gap, wall = scad("gap"), scad("wall")
        self.assertGreaterEqual(scad("anchor_screw_y") - wall, 2.8 + 0.5)
        for p, inset in ((c["TERM_PITCH"], c["TERM_IN"]), (c["TERM_508_PITCH"], c["TERM_508_IN"])):   # both block sizes
            row = c["DIN_H"] - inset
            pins = [(x + d, row) for _n, s, x, _g in c["DIN_PORTS"] if s == "bottom" for d in (-p, 0, p)]
            pins += [(c["DIN_HEAT_X"] + d, row) for d in (-p, p)]
            for d in (-1, 1):
                sx = scad("latch_x") + d * scad("anchor_screw_dx") - wall - gap         # case x -> board x
                sy = c["DIN_H"] - (scad("anchor_screw_y") - wall - gap)                 # case y (up) -> board y (down)
                self.assertGreaterEqual(min(((sx - px) ** 2 + (sy - py) ** 2) ** 0.5 for px, py in pins), 3.3)

    def test_nothing_sits_in_a_notch(self):
        """Ports, jacks, HEAT and mounting holes stay clear of the cut-outs."""
        c = self.c
        hw = (c["TERM_508_BODY"][1] - c["TERM_508_BODY"][0]) / 2      # the wider of the two block sizes
        things = [(x - hw, 0, x + hw, 12.5) for _n, s, x, _g in c["DIN_PORTS"] if s == "top"]
        things += [(x - hw, c["DIN_H"] - 12.5, x + hw, c["DIN_H"]) for _n, s, x, _g in c["DIN_PORTS"] if s == "bottom"]
        things += [(c["DIN_HEAT_X"] - hw, c["DIN_H"] - 12.5, c["DIN_HEAT_X"] + hw, c["DIN_H"])]
        jw, jback = c["JACK_BODY"]
        things += [(x - jw, 0, x + jw, c["JACK_EDGE"] + jback) for _r, _l, x, _g in c["DIN_JACKS"]]
        things += [(x - 2.8, y - 2.8, x + 2.8, y + 2.8) for x, y in c["DIN_HOLES"]]
        for ax0, ay0, ax1, ay1 in things:
            self.assertTrue(0 <= ax0 and ax1 <= c["DIN_W"] and 0 <= ay0 and ay1 <= c["DIN_H"], (ax0, ay0, ax1, ay1))
            for nx0, ny0, nx1, ny1 in c["DIN_NOTCHES"]:
                self.assertFalse(ax0 < nx1 and nx0 < ax1 and ay0 < ny1 and ny0 < ay1, ((ax0, ay0, ax1, ay1), (nx0, ny0)))

    def test_corner_ledge(self):
        """The ledge under the bottom right corner is as tall as the standoffs and stops short of the solder pads of
        the block at that end (HEAT, or A2 on the analog board), for both block sizes: the pads are 3.6 mm long,
        toward the edge. No standoff or pillar is in its way."""
        c = self.c
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-din.scad")) as f:
            case = f.read()
        self.assertIs(re.search(r"^ledge = (\w+);", case, re.M).group(1) == "true", True)
        pad_end = max(c["DIN_H"] - c["TERM_IN"], c["DIN_H"] - c["TERM_508_IN"]) + 3.6 / 2
        self.assertGreaterEqual(c["DIN_H"] - scad("ledge_in") - pad_end, 1.0)
        self.assertGreaterEqual(scad("ledge_in"), 3.0)
        self.assertGreaterEqual(scad("ledge_len"), 8.0)
        x0, y0 = c["DIN_W"] - scad("ledge_len"), c["DIN_H"] - scad("ledge_in")
        for x, y in c["DIN_HOLES"]:
            self.assertFalse(x > x0 - 4 and y > y0 - 4)
        for _px0, _py0, px1, py1 in scad("pillars"):
            self.assertFalse(px1 > x0 and py1 > y0)
        self.assertEqual(case.count("if (ledge) translate([bx(car_len - ledge_len), wall - 0.01, floor_t - 0.01])\n"
                                    "                cube([ledge_len + gap + 0.01, gap + ledge_in + 0.01, car_under + 0.01]);"), 1)

    def test_sensor_lead_slot(self):
        """The slot for the SENS header's lead is in the top wall right of the last port's window (P4's, or A1's with
        the analog option, where it moves out with the board's end), in solid wall, and labelled on the front."""
        c = self.c
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-din.scad")) as f:
            case = f.read()
        x, w, h = scad("sens_x"), scad("sens_w"), scad("sens_h")
        half_window = 15.6 / 2 + scad("term_win")                   # a 5.08 mm block's, the wider one
        self.assertGreaterEqual(x - w / 2 - (max(scad("port_top_x")) + half_window), 1.6)
        self.assertLessEqual(x + w / 2, c["DIN_W"] - 2.0)           # inside the corner
        self.assertGreater(x, 100)                                  # mv() moves it with the analog board's end
        self.assertGreaterEqual(x + c["DIN_AIN_DX"] - w / 2 - (scad("ain_top_x") + half_window), 1.6)
        self.assertLessEqual(x + c["DIN_AIN_DX"] + w / 2, c["DIN_W"] + c["DIN_AIN_DX"] - 2.0)
        for x0, y0, x1, _y1 in scad("pillars"):                     # no pillar stands against the top wall there
            if y0 == 0:
                self.assertTrue(x1 < x - w / 2 or x0 > x + w / 2)
        self.assertGreaterEqual(w, 4 * 1.3)
        self.assertGreaterEqual(h, 3.0)
        self.assertEqual(case.count("if (sens) translate([bx(mv(sens_x)) - sens_w / 2, out_w - wall - 1, split - sens_h]) "
                                    "cube([sens_w, wall + 2, sens_h + 0.01]);"), 1)
        self.assertEqual(case.count('if (sens) front_text("SENS", bx(mv(sens_x)), out_w - 5.5, 2.6);'), 1)


class AnalogOption(unittest.TestCase):
    """The case's `ain` option against the board's ANALOG option (DIN_AIN_DX, DIN_AIN_PORTS, and the rule that holes
    and notches right of x = 100 move out by DIN_AIN_DX)."""

    def setUp(self):
        self.c = board()
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-din.scad")) as f:
            self.src = f.read()

    def test_off_by_default_and_same_shift_as_the_board(self):
        self.assertRegex(self.src, r"(?m)^ain = false;")
        self.assertEqual(scad("ain_dx"), self.c["DIN_AIN_DX"])
        self.assertRegex(self.src, r"(?m)^shift = ain \? ain_dx : 0;")
        self.assertRegex(self.src, r"(?m)^car_len = car_l \+ shift;")

    def test_new_ports_at_the_boards_x(self):
        ports = {n: (s, x) for n, s, x, _g in self.c["DIN_AIN_PORTS"]}
        self.assertEqual(ports["A1"][0], "top")
        self.assertEqual(ports["A2"][0], "bottom")
        self.assertEqual(scad("ain_top_x"), ports["A1"][1])
        self.assertEqual(scad("ain_bottom_x"), ports["A2"][1])
        # one window each, in the wall on the port's side, and its label
        self.assertRegex(self.src, r"(?m)^top_x = ain \? concat\(port_top_x, \[ain_top_x\]\) : port_top_x;")
        self.assertRegex(self.src, r"(?m)^bottom_x = ain \? concat\(port_bottom_x, \[heat_x, ain_bottom_x\]\) : ")
        self.assertIn("for (x = top_x) translate([bx(x) - term_w / 2 - term_win, out_w - wall - 1", self.src)
        self.assertIn("for (x = bottom_x) translate([bx(x) - term_w / 2 - term_win, -1", self.src)
        self.assertRegex(self.src, r'front_text\("A1", bx\(ain_top_x\), out_w - ')
        self.assertRegex(self.src, r'front_text\("A2", bx\(ain_bottom_x\), ')

    def test_moved_standoffs_and_pillars_follow_the_board(self):
        """The case applies the board's rule (x > 100 moves by DIN_AIN_DX) to the same constants."""
        self.assertRegex(self.src, r"(?m)^function mv\(x\) = x > 100 \? x \+ shift : x;")
        dx = self.c["DIN_AIN_DX"]
        mv = lambda x: x + dx if x > 100 else x
        # standoffs = the board's moved holes
        holes = sorted([mv(x), y] for x, y in scad("car_holes"))
        self.assertEqual(holes, sorted([x + (dx if x > 100 else 0), y] for x, y in self.c["DIN_HOLES"]))
        self.assertEqual(sum(h[0] > 100 + 1e-9 for h in holes), 2)
        self.assertRegex(self.src, r"use_holes = \[for \(h = car_holes\) \[mv\(h\[0\]\), h\[1\]\]\];")
        # pillars = 0.5 mm inside the board's moved notches, running on into the new right wall
        notches = sorted((mv(x0), y0, mv(x1), y1) for x0, y0, x1, y1 in self.c["DIN_NOTCHES"])
        pillars = sorted((mv(x0), y0, mv(x1), y1) for x0, y0, x1, y1 in scad("pillars"))
        W = self.c["DIN_W"] + dx
        self.assertEqual(W, 127.5)
        for (nx0, ny0, nx1, ny1), (px0, py0, px1, py1) in zip(notches, pillars):
            if nx1 == W:                            # a right-hand notch: x0 moved, runs to the new edge
                self.assertAlmostEqual(px0 - nx0, 0.5)
                self.assertEqual(px1, W)
            self.assertAlmostEqual(abs(py0 - ny0) if ny0 else py0, 0.5 if ny0 else 0)
        self.assertEqual(sorted(mv(x) for x in scad("pillar_cover_x1"))[-2:], [W, W])
        self.assertRegex(self.src, r"use_pillars = \[for \(p = pillars\) \[mv\(p\[0\]\), p\[1\], mv\(p\[2\]\), p\[3\]\]\];")
        self.assertRegex(self.src, r"use_screws = \[for \(c = pillar_screw\) \[mv\(c\[0\]\), c\[1\]\]\];")
        # the pillar screws stay inside their moved pillars
        for (sx, sy), (px0, py0, px1, py1) in zip(sorted(scad("pillar_screw")), sorted(scad("pillars"))):
            self.assertTrue(mv(px0) + 2 <= mv(sx) <= mv(px1) - 2, (sx, sy))

    def test_defaults_unchanged(self):
        """Without ain the plain names are the ones used: the old values are all still there."""
        self.assertEqual((scad("car_l"), scad("car_w")), (111.5, 88.0))
        self.assertEqual(scad("port_top_x"), [43, 59, 75, 91])
        self.assertEqual(scad("port_bottom_x"), [39, 55, 71, 87])
        self.assertEqual(scad("car_holes")[2:4], [[105.5, 8.0], [107.0, 37.5]])
        self.assertEqual(scad("pillar_screw")[1:3], [[107.8, 24.0], [107.8, 50.5]])
        self.assertIn("out_l = car_x0 + car_len + gap + wall;", self.src)

    def test_new_parts_stay_off_the_cover_fittings(self):
        """On the analog case the ADS1115 (board x 98.3-115.3, y 27.4-54.4, 14.6 mm up) and the DC-DC module (x
        99.2-118.85, y 14.6-21.65) are clear of the OLED, WAKE button and the moved pillars, in plan."""
        c = self.c
        ox, oy = scad("oled_at")
        ow, oh = scad("oled_pcb")
        wx, wy = scad("wake_at")
        wd = scad("wake_d")
        ads = (98.3, 27.4, 98.3 + c["ADS_BOARD"][1], 27.4 + c["ADS_BOARD"][0])
        sip = (99.2, 14.6, 99.2 + 19.65, 14.6 + 7.05)
        fittings = [(ox - ow / 2, oy - oh / 2, ox + ow / 2, oy + oh / 2), (wx - wd / 2, wy - wd / 2, wx + wd / 2, wy + wd / 2)]
        dx = c["DIN_AIN_DX"]
        for x0, y0, x1, y1 in c["DIN_NOTCHES"]:
            if x0 > 100:
                fittings.append((x0 + dx, y0, x1 + dx, y1))
        for ax0, ay0, ax1, ay1 in (ads, sip):
            for bx0, by0, bx1, by1 in fittings:
                self.assertFalse(ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1, ((ax0, ay0), (bx0, by0)))


if __name__ == "__main__":
    unittest.main()
