"""The carrier board's circuit diagram (esphome/carrier/schematic.svg) against the board's own build script."""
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
        for ref in ["U1", "C1", "C2", "C3"] + [f"R{i}" for i in range(1, 13)] + [f"J{i}" for i in range(1, 17)]:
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
        self.assertEqual(board.count('nets={"1": "GND", "2": "3V3", "3": "SCL_GPIO8", "4": "SDA_GPIO7"}'), 2)
        self.assertEqual(board.count('nets={"1": "BTN_GPIO47", "2": "GND"}'), 2)
        self.assertEqual(board.count('nets={"1": "3V3", "2": "GND", "3": "GPIO48", "4": "GPIO19", "5": "GPIO18", "6": "GPIO15"}'), 2)
        for value in ("R9  10 kΩ", "R10  47 kΩ", "C1  1 µF", "R1  4.7 kΩ", "R11  10 kΩ", "R12  10 kΩ", "C2  10 µF",
                      "C3  100 nF", "PC814", "GPIO46", "GPIO16", "GPIO17", "GPIO8  SCL", "GPIO7  SDA", "GPIO47"):
            self.assertIn(value, svg)


if __name__ == "__main__":
    unittest.main()
