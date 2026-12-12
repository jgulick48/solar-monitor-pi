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

    def test_ct_labels_clear_the_screw_tab(self):
        """CT1 and CT2 are engraved in the right end wall under the jacks' holes, above the screw tab that joins
        that wall up to tab_t: the letters fit between the tab's top and the hole, with room to spare."""
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
            case = f.read()
        hole_bottom = scad("floor_t") + scad("car_under") + scad("car_t") + scad("ct_axis_h") - scad("ct_hole_d") / 2
        self.assertIn("car_z = floor_t + car_under;", case)
        centre, size = (scad("tab_t") + hole_bottom) / 2, scad("ct_label_size")
        self.assertGreaterEqual(centre - size / 2 - scad("tab_t"), 0.4)
        self.assertGreaterEqual(hole_bottom - (centre + size / 2), 0.4)
        self.assertGreaterEqual(size, 2.5)                          # still readable
        self.assertEqual(case.count('(tab_t + car_z + car_t + ct_axis_h - ct_hole_d / 2) / 2, "right", ct_label_size);'), 1)

    def test_corner_ledge(self):
        """The ledge under the front right corner (the one without a mounting hole) is as tall as the standoffs and
        stops short of HEAT's solder pads, for both block sizes. The pads are 3.6 mm long, across the board's edge."""
        c = self.c
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
            case = f.read()
        self.assertIs(re.search(r"^ledge = (\w+);", case, re.M).group(1) == "true", True)
        self.assertFalse(any(x > 90 and y > 50 for x, y in c["HOLES"]))       # no hole in that corner (board y: from the back)
        term_in, term_508_in = c["TERM_BODY"][3] - 0.6, c["TERM_508_BODY"][3] - 0.6       # TERM_IN, TERM_508_IN
        pad_end = max(c["W"] - term_in, c["W"] - term_508_in + c["BOX_HEAT_OUT_508"]) + 3.6 / 2
        self.assertGreaterEqual(c["W"] - scad("ledge_in") - pad_end, 1.0)
        self.assertGreaterEqual(scad("ledge_in"), 3.0)              # enough to rest on
        self.assertGreaterEqual(scad("ledge_len"), 8.0)
        self.assertEqual(case.count("if (ledge) translate([car_x0 + car_le - ledge_in, wall - 0.01, floor_t - 0.01])\n"
                                    "                cube([ledge_in + gap + 0.02, gap + ledge_len + 0.01, car_under + 0.01]);"), 1)

    def test_sensor_lead_slot(self):
        """The slot for the SENS header's lead is in the RJ45 end wall, level with the OLED and SENS headers, in
        solid wall beside the RJ45 slot, open to the split, and labelled on the cover."""
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
            case = f.read()
        oled_y = float(re.search(r'"J13", "OLED", 5\.0, ([\d.]+), rot=90', self.src).group(1))
        sens_y = float(re.search(r"self\.sensor_header\(5\.0, ([\d.]+)\)", self.src).group(1))
        y, w, h = scad("sens_y"), scad("sens_w"), scad("sens_h")
        self.assertIs(re.search(r"^sens = (\w+);", case, re.M).group(1) == "true", True)
        self.assertLess(self.H - sens_y, y)                         # between the two headers (case y = 60 - board y)
        self.assertLess(y, self.H - oled_y)
        rj45_slot_end = scad("esp_y") + scad("board_w") + 0.5       # the base's slot for the ESP board's end
        self.assertGreaterEqual(y - w / 2 - rj45_slot_end, 2.4)     # wall left between the two slots
        self.assertGreaterEqual(self.H - (y + w / 2), 5.0)          # and to the back corner
        self.assertGreaterEqual(w, 4 * 1.3)                         # four jumper wires side by side
        self.assertGreaterEqual(h, 3.0)
        self.assertEqual(case.count("if (sens) translate([-1, car_y0 + sens_y - sens_w / 2, split - sens_h]) "
                                    "cube([wall + 2, sens_w, sens_h + 0.01]);"), 1)
        self.assertEqual(case.count('if (sens) engrave("SENS", 0, car_y0 + sens_y, split + 3.5, "left", 2.8);'), 1)
        self.assertIn('if (side == "left") translate([0.6, y, z]) rotate([90, 0, -90])', case)


class AnalogOption(unittest.TestCase):
    """The case's `ain` option against the board's ANALOG one: the right end moves out by AIN_DX, and a fifth port
    window each side sits at the A1/A2 blocks."""

    def setUp(self):
        _src, self.c = board()
        with open(os.path.join(ROOT, "enclosure", "boiler-probes-box.scad")) as f:
            self.case = f.read()

    def test_defaults_unchanged(self):
        self.assertEqual(scad("car_l"), 100.0)
        self.assertEqual(scad("port_x"), [32, 48, 64, 80])
        self.assertEqual(scad("car_holes"), [[4, 56], [4, 4], [96, 54], [30, 30]])
        self.assertEqual(self.case.count("ain = false;"), 1)

    def test_longer_by_the_boards_amount(self):
        self.assertEqual(scad("ain_dx"), self.c["AIN_DX"])
        self.assertIn("car_le = ain ? car_l + ain_dx : car_l;", self.case)

    def test_fifth_window_at_the_analog_ports(self):
        xs = {x for _n, _s, x, _g in self.c["AIN_PORTS"]}
        self.assertEqual(xs, {scad("ain_port_x")})
        self.assertEqual({s for _n, s, _x, _g in self.c["AIN_PORTS"]}, {"front", "back"})
        self.assertIn("concat(port_x, [ain_port_x])", self.case)
        self.assertEqual(scad("ain_port_x") - scad("port_x")[-1], scad("port_x")[1] - scad("port_x")[0])   # same pitch
        self.assertIn('engrave("A1"', self.case)
        self.assertIn('engrave("A2"', self.case)

    def test_standoff_moves_like_the_hole(self):
        dx = self.c["AIN_DX"]
        want = sorted([x + dx if x > 90 else x, round(self.c["H"] - y, 3)] for x, y in self.c["HOLES"])
        have = sorted([h[0] + scad("ain_dx") if h[0] > 90 else h[0], h[1]] for h in scad("car_holes"))
        self.assertEqual(have, want)
        self.assertIn("h[0] > 90 ? [h[0] + ain_dx, h[1]] : h", self.case)


def din(name):
    with open(os.path.join(ROOT, "enclosure", "boiler-probes-din.scad")) as f:
        m = re.search(r"^%s = ([^;]+);" % name, f.read(), re.M)
    return ast.literal_eval(m.group(1))


class TestPrintFeedback(unittest.TestCase):
    """From the first print: fatter lettering, a notch for the speaker plug, and keys that line the halves up."""

    def test_lettering_is_bold_in_both_cases(self):
        for name in ("boiler-probes-box.scad", "boiler-probes-din.scad"):
            with open(os.path.join(ROOT, "enclosure", name)) as f:
                src = f.read()
            self.assertIn("Bold", re.search(r'^label_font = "([^"]+)"', src, re.M).group(1))
            self.assertEqual(len(re.findall(r"(?<![a-z_])text\(", src)), 1, name)      # every label goes through label()
            self.assertIn("offset(delta = label_grow) text(", src)

    def test_speaker_notch_is_under_the_jack(self):
        for get in (scad, din):
            self.assertLessEqual(get("spk_w"), get("rj45_w"))
            self.assertTrue(0 < get("spk_h") < 8.5)             # it stays above the carrier (the sockets are 8.5 + 2.5 high)

    def test_box_keys_clear_the_windows_and_button_holes(self):
        half, kx = scad("key_len") / 2, scad("key_x")
        car_x0 = scad("rj45_overhang") - scad("esp_x")
        btn = scad("rj45_overhang") + scad("btn_x")
        self.assertLess(kx + half, btn - (scad("btn_hole_d") + 3) / 2)             # the countersink's edge
        self.assertGreater(kx - half, scad("wall"))                                 # past the corner
        for ain, term_w in ((False, 12.9), (False, 15.6), (True, 12.9), (True, 15.6)):
            car = scad("car_l") + (scad("ain_dx") if ain else 0)
            out_l = car_x0 + car + scad("gap") + scad("wall")
            ports = scad("port_x") + ([scad("ain_port_x")] if ain else [])
            last = car_x0 + max(ports) + term_w / 2 + scad("term_win")
            first = car_x0 + min(ports) - term_w / 2 - scad("term_win")
            self.assertGreater(out_l - kx - half, last + 1, (ain, term_w))
            self.assertLess(kx + half, first)

    def test_din_keys_clear_the_pillars_and_boot(self):
        half = din("key_len") / 2
        boot = din("car_w") + din("esp_end") - din("btn_x")
        self.assertTrue(all(abs(y - boot) > half + 4 for y in din("key_left")))
        for keys, wall_x in ((din("key_left"), 0), (din("key_right"), din("car_l"))):
            for y in keys:
                self.assertTrue(half < y < din("car_w") - half)
                for x0, y0, x1, y1 in din("pillars"):
                    if x0 <= wall_x <= x1:                                           # a pillar on this wall
                        self.assertTrue(y + half < y0 - 0.8 or y - half > y1 + 0.8, (y, y0, y1))


class TestScrewHoleTest(unittest.TestCase):
    """screw-hole-test.scad: its posts are the cases' standoffs, and its holes span the sizes the cases use."""

    def setUp(self):
        with open(os.path.join(ROOT, "enclosure", "screw-hole-test.scad")) as f:
            self.src = f.read()

    def val(self, name):
        return float(re.search(r"^%s\s*=\s*([0-9.]+)\s*;" % name, self.src, re.M).group(1))

    def test_posts_are_the_cases_standoffs(self):
        for case in ("boiler-probes-box.scad", "boiler-probes-din.scad"):
            with open(os.path.join(ROOT, "enclosure", case)) as f:
                src = f.read()
            m = re.search(r"cylinder\(d = ([0-9.]+), h = car_under \+ 0\.01\);\s*cylinder\(d = (\w+),", src)
            self.assertIsNotNone(m, case)
            hole = float(re.search(r"^%s = ([0-9.]+);" % m.group(2), src, re.M).group(1))
            self.assertEqual(float(m.group(1)), self.val("post_d"), case)
            self.assertEqual(float(re.search(r"^car_under = ([0-9.]+)", src, re.M).group(1)), self.val("post_h"))
            self.assertEqual(float(re.search(r"^floor_t = ([0-9.]+)", src, re.M).group(1)), self.val("floor_t"))
            first = self.val("d_from")
            last = first + (self.val("cols") * self.val("rows") - 1) * self.val("d_step")
            self.assertTrue(first < hole < last, case)                       # the size in use, with room either side
            self.assertGreaterEqual(last, 3.4)                               # up to an M3 clearance hole

    def test_sizes_found_with_the_plate(self):
        """As drawn, from a printed plate: 2.9 mm where an M3 screw bites (the base), 3.0 where it passes (the cover)."""
        self.assertEqual(scad("standoff_hole"), 2.9)
        self.assertEqual(scad("ear_hole"), [2.9, 3.0])
        self.assertEqual((din("screw_pilot"), din("screw_cover")), (2.9, 3.0))
        self.assertGreater(scad("ear_head_d"), 5.6 + 1)                 # an M3 pan head still has its bore


    def test_m2_plate_has_the_oled_posts(self):
        """screw-hole-test-m2.scad: the same plate with the OLED's posts, and holes either side of the size in use."""
        with open(os.path.join(ROOT, "enclosure", "screw-hole-test-m2.scad")) as f:
            m2 = f.read()
        self.assertIn("include <screw-hole-test.scad>", m2)

        def val(name):
            return float(re.search(r"^%s\s*=\s*([0-9.]+)\s*;" % name, m2, re.M).group(1))
        for get in (scad, din):
            self.assertEqual(val("post_d"), get("oled_post_d"))
            self.assertEqual(val("post_h"), get("oled_post_h"))
            self.assertEqual(val("hole_depth"), get("oled_post_h") + get("top_t") - get("oled_skin"))
            last = val("d_from") + (self.val("cols") * self.val("rows") - 1) * self.val("d_step")
            self.assertTrue(val("d_from") < get("oled_screw_d") < last)
            self.assertGreaterEqual(last, 2.4)                               # up to an M2 clearance hole
        self.assertEqual(self.val("hole_depth"), 0)                          # the M3 plate: holes down to the floor
        self.assertLess(val("hole_depth"), val("post_h") + self.val("floor_t"))     # a blind hole


class TestOledMount(unittest.TestCase):
    """The OLED module in both cases: the right way up for the lettering, on posts that hold an M2 x 5 screw."""

    def test_window_is_toward_the_pin_edge(self):
        # +y is the module's pin edge and the top of the top's lettering; the lit area is in the glass's top half
        self.assertGreater(scad("oled_view_dy"), 0)
        self.assertGreater(din("oled_view_dy"), 0)

    def test_posts_hold_the_board_tight_and_the_screw(self):
        for get in (scad, din):
            self.assertGreater(get("oled_post_h"), get("oled_glass_h"))          # the board seats before the glass
            depth = get("oled_post_h") + get("top_t") - get("oled_skin")
            self.assertGreaterEqual(depth, 5 - 1.6 + 0.4)                        # M2 x 5 through a 1.6 mm board
            self.assertGreaterEqual(get("oled_skin"), 0.8)                       # nothing shows on the outside
            wall_in = (get("oled_post_d") - get("oled_screw_d")) / 2
            self.assertGreaterEqual(wall_in + get("oled_post_out"), 2.0)         # the thick side
            self.assertEqual(get("oled_screw_d"), 1.9)                           # found with the M2 test plate
            self.assertGreaterEqual(wall_in, 1.0)                                # and the thin side still has a wall


if __name__ == "__main__":
    unittest.main()
