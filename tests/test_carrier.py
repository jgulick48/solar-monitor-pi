"""The carrier board's circuit diagram (esphome/carrier/schematic.svg) against the board's own build script."""
import ast
import importlib.util
import os
import re
import unittest
import xml.etree.ElementTree as ET

CARRIER = os.path.join(os.path.dirname(__file__), "..", "esphome", "carrier")


def read(name):
    with open(os.path.join(CARRIER, name), encoding="utf-8") as f:
        return f.read()


def schematic():
    spec = importlib.util.spec_from_file_location("carrier_schematic", os.path.join(CARRIER, "schematic.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Schematic(unittest.TestCase):
    def test_file_is_current_and_valid(self):
        """schematic.svg is what schematic.py draws now (run `python3 schematic.py` after changing it)."""
        svg = read("schematic.svg")
        self.assertEqual(svg, schematic().build())
        ET.fromstring(svg)

    def test_every_part_is_named(self):
        texts = " | ".join(e.text for e in ET.fromstring(read("schematic.svg")).iter("{http://www.w3.org/2000/svg}text"))
        for ref in ["U1", "C1", "C2", "C3"] + [f"R{i}" for i in range(1, 13)] + [f"J{i}" for i in range(1, 17)] + ["J22"]:
            self.assertRegex(texts, rf"\b{ref}\b", ref)            # P2 to P8's blocks and pull-ups: in the ports table
        self.assertIn("README.md", os.listdir(CARRIER))
        self.assertIn("](schematic.svg)", read("README.md"))

    def test_agrees_with_the_board(self):
        """The ports' GPIOs, the optocoupler's pins and the values are the ones build_board.py gives the board."""
        board = read("build_board.py")
        mod = schematic()
        for layout in ("PORTS", "DIN_PORTS"):
            block = re.search(rf"^{layout} = \[(.*?)\]$", board, re.S | re.M).group(1)
            self.assertEqual(re.findall(r'\("(P\d)", "\w+", \d+, "(GPIO\d+)"\)', block), mod.PORTS, layout)
        svg = read("schematic.svg")
        for i, (name, gpio) in enumerate(mod.PORTS):
            self.assertIn(f"{name:<6}{'J' + str(3 + i):<7}{gpio:<8}R{1 + i}", svg)
        # U1: LEDs on pins 1 and 2 (through R9 from J11 pin 1, and J11 pin 3), collector on 4, emitter on 3
        self.assertEqual(board.count('{"1": "HC_LED", "2": "HC_B", "3": "GND", "4": "HEAT_GPIO46"}'), 4)
        self.assertEqual(board.count('{"1": "HC_A", "3": "HC_B"}'), 2)
        self.assertEqual(len(re.findall(r'resistor\("R9", "10k", [^"\n]+"HC_A", "HC_LED"', board)), 4)
        self.assertEqual(len(re.findall(r'resistor\("R10", "47k", [^"\n]+"HEAT_GPIO46", "3V3"', board)), 4)
        self.assertEqual(len(re.findall(r'capacitor\("C1", "1uF", [^"\n]+"HEAT_GPIO46", "GND"', board)), 4)
        self.assertEqual(len(re.findall(r'resistor\("R11", "10k", [^"\n]+"3V3", "BIAS"', board)), 4)
        self.assertEqual(len(re.findall(r'resistor\("R12", "10k", [^"\n]+"BIAS", "GND"', board)), 4)
        self.assertEqual(len(re.findall(r'capacitor\("C2", "10uF", [^"\n]+"BIAS", "GND"', board)), 4)
        self.assertEqual(len(re.findall(r'capacitor\("C3", "100nF", [^"\n]+"3V3", "GND"', board)), 4)
        self.assertEqual(board.count('{"S": gpio, "T": "BIAS"}'), 2)
        # the OLED's header on both layouts, and the sensor header J22: the same four nets in the same order
        self.assertEqual(board.count('nets={"1": "GND", "2": "3V3", "3": "SCL_GPIO8", "4": "SDA_GPIO7"}'), 3)
        self.assertEqual(board.count('"PinHeader_1x04_P2.54mm_Vertical", "J22", "SENS", x, y, rot=90,'), 1)
        self.assertEqual(board.count('self.header_labels("J22", "SENS", ("G", "V", "SCL", "SDA"))'), 1)
        self.assertEqual(len(re.findall(r"self\.sensor_header\(\d", board)), 2)             # box and DIN
        self.assertEqual(board.count('for ref in ("J13", "J14", "J15", "J22"):'), 2)     # kept clear of the ESP board
        self.assertIn("J22  SENS", svg)
        self.assertEqual(board.count('nets={"1": "BTN_GPIO47", "2": "GND"}'), 2)
        self.assertEqual(board.count('nets={"1": "3V3", "2": "GND", "3": "GPIO48", "4": "GPIO19", "5": "GPIO18", "6": "GPIO15"}'), 2)
        for value in ("R9  10 kΩ", "R10  47 kΩ", "C1  1 µF", "R1  4.7 kΩ", "R11  10 kΩ", "R12  10 kΩ", "C2  10 µF",
                      "C3  100 nF", "PC814", "GPIO46", "GPIO16", "GPIO17", "GPIO8  SCL", "GPIO7  SDA", "GPIO47"):
            self.assertIn(value, svg)


class AnalogOption(unittest.TestCase):
    """The analog option (the -ain boards): the drawing against build_board.py's ANALOG parts."""

    def setUp(self):
        self.board = read("build_board.py")
        self.mod = schematic()
        self.svg = read("schematic.svg")
        self.texts = " | ".join(e.text for e in ET.fromstring(self.svg).iter("{http://www.w3.org/2000/svg}text"))

    def constant(self, name):
        return ast.literal_eval(re.search(rf"^{name} = (.+?)(?:\s+#.*)?$", self.board, re.M).group(1))

    def test_every_part_is_named(self):
        for ref in ["J17", "J18", "J19", "U2"] + ["J20", "J21"] + [f"R{i}" for i in range(13, 19)] + [f"C{i}" for i in range(4, 8)] + ["D1", "D2", "D3"]:
            self.assertRegex(self.texts, rf"\b{ref}\b", ref)
        self.assertIn("only on the -ain boards", self.texts)

    def test_socket_and_module_agree(self):
        """J19's nets in order, and U2's pin numbers and nets."""
        self.assertEqual(tuple(self.mod.ADS_PINS), self.constant("ADS_PINS"))
        self.assertEqual(tuple(self.mod.SIP_PINS), self.constant("SIP_PINS"))
        self.assertEqual(self.constant("SIP_PINS"), (("1", 0.0, "5V"), ("2", 2.54, "GND"), ("4", 7.62, "GND"), ("6", 12.7, "24V")))
        self.assertEqual(self.constant("ADS_LABELS"), ("V", "G", "SCL", "SDA", "AD", "AL", "A0", "A1", "A2", "A3"))
        for net in self.mod.ADS_PINS:
            self.assertIn(self.mod.ADS_SHOWN[net], self.texts)
        for name in self.mod.ADS_NAMES:
            self.assertIn(name, self.texts)
        self.assertEqual(self.mod.ADS_NAMES, ("VDD", "GND", "SCL", "SDA", "ADDR", "ALRT", "A0", "A1", "A2", "A3"))
        for num, _dx, _net in self.mod.SIP_PINS:
            self.assertIn(self.mod.SIP_NAMES[num], self.texts)

    def test_ports_and_values_agree(self):
        board = self.board
        self.assertEqual(self.constant("AIN_PORTS")[0][3], "AIN1")
        self.assertEqual([p[3] for p in self.constant("AIN_PORTS")], ["AIN1", "AIN2"])
        self.assertEqual([p[7] for p in self.mod.AIN_PORTS], ["AIN1", "AIN2"])
        # J17 and J18: G, IN, 24
        self.assertEqual(board.count('{"1": "GND", "2": net, "3": "24V"}'), 1)
        self.assertEqual(board.count('f"J{17 + i}"'), 2)
        self.assertEqual(board.count('f"ADC{i}"'), 1)
        # the shunt: 150 ohm 0.1 %, through-hole on every board, from IN to the jumper's "mA" net (not to ground)
        self.assertEqual(board.count('"150R 0.1%"'), 1)
        self.assertEqual(board.count('self.shunt(f"R{13 + i}", *parts[f"R{13 + i}"], net, ma)'), 1)
        # the divider's 2.2k, from the ADC node to the jumper's "10V" net
        self.assertEqual(board.count('self.analog_resistor(f"R{17 + i}", "2.2k", *parts[f"R{17 + i}"], adc, v10, "C17520")'), 1)
        self.assertEqual(board.count('adc, ma, v10 = f"ADC{i}", f"{name}_MA", f"{name}_10V"'), 1)
        # the jumper: pin 1 "mA", pin 2 (middle) ground, pin 3 "10V"
        self.assertEqual(board.count('{"1": ma, "2": "GND", "3": v10}'), 1)
        self.assertEqual(board.count('f"J{20 + i}"'), 2)
        self.assertIn('{"1": "mA", "3": "10V"}', board)
        self.assertIn("PinHeader_1x03_P2.54mm_Vertical", board)
        self.assertEqual(board.count('self.analog_resistor(f"R{15 + i}", "4.7k", *parts[f"R{15 + i}"], net, adc, "C17673")'), 1)
        self.assertEqual(board.count('self.capacitor(f"C{4 + i}", "100nF", *parts[f"C{4 + i}"], adc, "GND",'), 1)
        self.assertEqual(board.count('(("C6", "10uF", "5V", "C15850"), ("C7", "1uF", "24V", "C28323"))'), 1)   # U2's capacitors
        self.assertEqual(board.count('self.capacitor(ref, value, cx, cy, net, "GND",'), 1)
        for value in ("R13  150 Ω 0.1 %", "R15  4.7 kΩ", "2.2 kΩ", "1  mA", "3  10V", "C4  100 nF", "C6  10 µF", "C7  1 µF", "U2  B0524S-2WR3", "0x48", "83 mA"):
            self.assertIn(value, self.texts)
        for i, (shunt, series, div, cap, jmp, pin) in enumerate((("R13", "R15", "R17", "C4", "J20", "A0"),
                                                                  ("R14", "R16", "R18", "C5", "J21", "A1"))):
            name, block, s, r, v, c, j, _net, _adc, p = self.mod.AIN_PORTS[i]
            self.assertEqual((s, r, v, c, j, p), (shunt, series, div, cap, jmp, pin))
            self.assertIn(f"{name:<6}{block:<7}{s:<7}{r:<8}{v:<9}{c:<6}{j:<8}{p}", self.svg)
        # the three ranges, as the drawing states them
        for text in ("Cap on 1-2 (mA)", "0.6 to 3.0 V", "Cap on 2-3 (10V)", "0-10 V", "0-3.19 V", "6.9 kΩ load",
                     "No cap: 0-3.3 V straight in"):
            self.assertIn(text, self.texts)
        self.assertNotIn("Fit R13", self.texts)
        self.assertEqual(self.constant("ADS_PINS")[6:8], ("ADC0", "ADC1"))

    def test_surge_diodes(self):
        """A TVS to ground from each input and from the 24 V: cathode (pad 1) on the line. It stands off more than
        the unregulated 24 V, and what it clamps to stays under the ADS1115's 10 mA through the 4.7k."""
        board = self.board
        self.assertEqual(board.count('for ref, net in (("D1", ports[0][3]), ("D2", ports[1][3]), ("D3", "24V")):'), 1)
        self.assertEqual(board.count('nets = {"1": net, "2": "GND"}'), 1)
        self.assertEqual(board.count('"Diode_SMD", "D_SMA", ref, "SMAJ28A", x, y, rot, nets, lcsc="C840756"'), 1)
        self.assertIn('"D_DO-41_SOD81_P7.62mm_Horizontal", ref, "P4KE33A"', board)
        for ref in ("D1", "D2", "D3"):          # placed on both layouts; on the box, apart for THT and SMD
            self.assertEqual(board.count(f'"{ref}": ('), 3, ref)
        clamp, vdd, series = 45.4, 3.3, 4700     # SMAJ28A's clamping voltage (P4KE33A: 45.7 V)
        self.assertLess((clamp - vdd - 0.3) / series, 0.010)
        for text in ("SMAJ28A", "P4KE33A", "28 V stand-off", "works the same without them"):
            self.assertIn(text, self.texts)

    def test_five_volts_comes_from_header_pin_40(self):
        """The 5 V pin is an empty slot of RESET_ROW, position 19 of J1's row (header pin 21 + 19 = 40)."""
        row = ast.literal_eval(re.search(r"^RESET_ROW = (\[.*?\])", self.board, re.S | re.M).group(1))
        pin = self.constant("AIN_5V_PIN")
        self.assertEqual(pin, 19)
        self.assertEqual(row[pin], "")
        self.assertEqual(21 + pin, 40)
        self.assertEqual(self.board.count('self.repin("J1", AIN_5V_PIN, "5V")'), 1)
        self.assertIn("header pin 40", self.texts)


if __name__ == "__main__":
    unittest.main()
