#!/usr/bin/env python3
"""Draws the carrier board's circuit diagram: schematic.svg, shown in README.md.

The board itself is built by build_board.py straight from a list of parts and nets, with no KiCad schematic, so
this drawing is the only picture of the circuit. It is drawn by hand here (plain SVG, no libraries): when a net
or a value changes in build_board.py, change it here too and run `python3 schematic.py`. tests/test_carrier.py
fails when schematic.svg is out of date or disagrees with build_board.py on the ports and the optocoupler's pins.
"""
import os
from xml.sax.saxutils import escape

W, H = 1280, 1570
# probe ports as in build_board.py (PORTS and DIN_PORTS): J3..J10, R1..R8
PORTS = [("P1", "GPIO33"), ("P2", "GPIO27"), ("P3", "GPIO23"), ("P4", "GPIO21"),
         ("P5", "GPIO32"), ("P6", "GPIO26"), ("P7", "GPIO22"), ("P8", "GPIO20")]
# the analog option as in build_board.py (AIN_PORTS, ADS_PINS, SIP_PINS): the -ain boards only
AIN_PORTS = [("A1", "J17", "R13", "R15", "R17", "C4", "J20", "AIN1", "ADC0", "A0"),
             ("A2", "J18", "R14", "R16", "R18", "C5", "J21", "AIN2", "ADC1", "A1")]
ADS_PINS = ("3V3", "GND", "SCL_GPIO8", "SDA_GPIO7", "GND", "", "ADC0", "ADC1", "", "")
ADS_NAMES = ("VDD", "GND", "SCL", "SDA", "ADDR", "ALRT", "A0", "A1", "A2", "A3")     # the module's pins, in order
ADS_SHOWN = {"3V3": "3V3", "GND": "GND", "SCL_GPIO8": "GPIO8  SCL", "SDA_GPIO7": "GPIO7  SDA", "": "not connected",
             "ADC0": "ADC0  (port A1)", "ADC1": "ADC1  (port A2)"}
SIP_PINS = (("1", 0.0, "5V"), ("2", 2.54, "GND"), ("4", 7.62, "GND"), ("6", 12.7, "24V"))
SIP_NAMES = {"1": "Vin", "2": "GND", "4": "0V", "6": "+Vo"}


class Drawing:
    def __init__(self):
        self.out = []

    def add(self, s):
        self.out.append(s)

    def wire(self, *pts):
        self.add('<polyline class="w" points="' + " ".join(f"{x:g},{y:g}" for x, y in pts) + '"/>')

    def dot(self, x, y):
        self.add(f'<circle class="dot" cx="{x:g}" cy="{y:g}" r="3.2"/>')

    def terminal(self, x, y):
        """A screw terminal: an open circle. Wires start 4 px to its right."""
        self.add(f'<circle class="term" cx="{x:g}" cy="{y:g}" r="4"/>')

    def text(self, x, y, s, cls="t", anchor="start"):
        self.add(f'<text class="{cls}" x="{x:g}" y="{y:g}" text-anchor="{anchor}" xml:space="preserve">{escape(s)}</text>')

    def resistor_h(self, x1, x2, y, label):
        s = (x1 + x2) / 2 - 18
        zig = [(s + dx, y + dy) for dx, dy in ((0, 0), (3, -6), (9, 6), (15, -6), (21, 6), (27, -6), (33, 6), (36, 0))]
        self.wire((x1, y), *zig, (x2, y))
        self.text((x1 + x2) / 2, y - 14, label, anchor="middle")

    def resistor_v(self, x, y1, y2, label):
        s = (y1 + y2) / 2 - 18
        zig = [(x + dx, s + dy) for dy, dx in ((0, 0), (3, -6), (9, 6), (15, -6), (21, 6), (27, -6), (33, 6), (36, 0))]
        self.wire((x, y1), *zig, (x, y2))
        if label:
            self.text(x + 14, (y1 + y2) / 2 + 4, label)

    def cap_v(self, x, y1, y2, label):
        c = (y1 + y2) / 2
        self.wire((x, y1), (x, c - 4))
        self.wire((x, c + 4), (x, y2))
        self.add(f'<line class="plate" x1="{x - 12:g}" y1="{c - 4:g}" x2="{x + 12:g}" y2="{c - 4:g}"/>')
        self.add(f'<line class="plate" x1="{x - 12:g}" y1="{c + 4:g}" x2="{x + 12:g}" y2="{c + 4:g}"/>')
        self.text(x + 18, c + 4, label)

    def gnd(self, x, y):
        self.wire((x, y), (x, y + 8))
        for i, half in enumerate((12, 8, 4)):
            self.add(f'<line class="w" x1="{x - half:g}" y1="{y + 8 + 5 * i:g}" x2="{x + half:g}" y2="{y + 8 + 5 * i:g}"/>')

    def pwr(self, x, y, name="3V3"):
        self.wire((x, y), (x, y - 10))
        self.add(f'<line class="plate" x1="{x - 10:g}" y1="{y - 10:g}" x2="{x + 10:g}" y2="{y - 10:g}"/>')
        self.text(x, y - 16, name, cls="net", anchor="middle")

    def led_v(self, x, y1, y2, down):
        """A diode between y1 (top) and y2: conducting downward, or upward."""
        c = (y1 + y2) / 2
        a, k = (c - 10, c + 10) if down else (c + 10, c - 10)      # anode side (the triangle's base), cathode (the bar)
        self.wire((x, y1), (x, c - 10))
        self.wire((x, c + 10), (x, y2))
        self.add(f'<polygon class="sym" points="{x - 10:g},{a:g} {x + 10:g},{a:g} {x:g},{k:g}"/>')
        self.add(f'<line class="plate" x1="{x - 10:g}" y1="{k:g}" x2="{x + 10:g}" y2="{k:g}"/>')

    def tvs_v(self, x, y1, y2, label):
        """A surge diode (TVS) between y1 (top, its cathode) and y2: led_v()'s diode with a zener's hooked bar."""
        self.led_v(x, y1, y2, down=False)
        k = (y1 + y2) / 2 - 10
        self.wire((x - 10, k), (x - 10, k + 5))
        self.wire((x + 10, k), (x + 10, k - 5))
        self.text(x + 14, k + 14, label)

    def arrow_h(self, x1, x2, y):
        self.wire((x1, y), (x2 - 5, y))
        self.add(f'<polygon class="fill" points="{x2:g},{y:g} {x2 - 7:g},{y - 3.5:g} {x2 - 7:g},{y + 3.5:g}"/>')

    def flag(self, x, y, name, note=""):
        """The end of a wire that goes to the ESP board: an arrowhead, the GPIO's name and what it carries."""
        self.add(f'<polygon class="fill" points="{x + 8:g},{y:g} {x:g},{y - 4.5:g} {x:g},{y + 4.5:g}"/>')
        self.text(x + 14, y + 4, name, cls="net")
        if note:
            self.text(x + 14, y + 20, note, cls="s")

    def socket(self, x, y, title, pins):
        """The ADS1115 module's socket: like connector(), but its pins come in from the left. pins: (name, net)."""
        self.text(x, y - 8, title, cls="net")
        self.add(f'<rect class="sym" x="{x:g}" y="{y:g}" width="30" height="{24 * len(pins):g}"/>')
        for i, (name, net) in enumerate(pins):
            py = y + 12 + 24 * i
            self.text(x + 15, py + 4, str(i + 1), anchor="middle")
            self.wire((x - 28, py), (x, py))
            self.text(x + 38, py + 4, name, cls="s")
            self.text(x + 92, py + 4, net)

    def connector(self, x, y, title, pins):
        """A pin header: a box with one row per pin, each with its number and the net it carries."""
        self.text(x, y - 8, title, cls="net")
        self.add(f'<rect class="sym" x="{x:g}" y="{y:g}" width="30" height="{24 * len(pins):g}"/>')
        for i, net in enumerate(pins):
            py = y + 12 + 24 * i
            self.text(x + 15, py + 4, str(i + 1), anchor="middle")
            self.wire((x + 30, py), (x + 58, py))
            self.text(x + 66, py + 4, net)


def build():
    d = Drawing()
    d.add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" '
          'font-family="Helvetica, Arial, sans-serif">')
    d.add("<title>Carrier board for the boiler probes: circuit diagram</title>")
    d.add("<style>"
          ".w{fill:none;stroke:#111;stroke-width:1.6;stroke-linejoin:round;stroke-linecap:round}"
          ".plate{stroke:#111;stroke-width:2.4;stroke-linecap:round}"
          ".sym{fill:#fff;stroke:#111;stroke-width:1.6;stroke-linejoin:round}"
          ".fill{fill:#111;stroke:none}.dot{fill:#111}.term{fill:#fff;stroke:#111;stroke-width:1.6}"
          ".box{fill:none;stroke:#555;stroke-width:1.2;stroke-dasharray:6 4}"
          ".rule{stroke:#bbb;stroke-width:1}"
          ".t{font-size:12.5px;fill:#111}.s{font-size:12px;fill:#444}.net{font-size:12.5px;font-weight:bold;fill:#111}"
          ".h{font-size:15px;font-weight:bold;fill:#111}.title{font-size:20px;font-weight:bold;fill:#111}"
          ".m{font-size:12.5px;fill:#111;font-family:DejaVu Sans Mono, Menlo, Consolas, monospace}"
          "</style>")
    d.add(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#fff"/>')
    d.text(40, 40, "Carrier board for the boiler probes: circuit", cls="title")
    d.text(40, 62, "The same circuit on the four standard boards (box and DIN rail, through-hole and SMD); the analog "
                   "inputs at the bottom are only on the -ain boards. The nets are those in build_board.py.", cls="s")


    # ---- the call for heat: 24 VAC in, isolated by an AC-input optocoupler
    d.text(40, 100, "Call for heat (HEAT, J11): 24 VAC in, isolated", cls="h")
    for y, name in ((160, "J11 pin 1  AC"), (210, "J11 pin 2  not connected"), (260, "J11 pin 3  AC")):
        d.terminal(190, y)
        d.text(178, y + 4, name, anchor="end")
    d.wire((194, 160), (220, 160))
    d.resistor_h(220, 280, 160, "R9  10 kΩ")
    d.wire((280, 160), (325, 160))
    d.wire((194, 260), (325, 260))
    # U1: pins 1 and 2 on the left (the two LEDs, back to back), 4 and 3 on the right (the transistor)
    d.add('<rect class="box" x="325" y="130" width="170" height="160"/>')
    d.text(410, 122, "U1  PC814 (AC-input optocoupler)", cls="net", anchor="middle")
    d.text(319, 154, "1", anchor="end")
    d.text(319, 254, "2", anchor="end")
    d.text(501, 154, "4")
    d.text(501, 254, "3")
    d.wire((325, 160), (410, 160))
    d.wire((325, 260), (410, 260))
    d.led_v(360, 160, 260, down=True)
    d.led_v(410, 160, 260, down=False)
    d.dot(360, 160)
    d.dot(360, 260)
    d.arrow_h(426, 446, 200)
    d.arrow_h(426, 446, 216)
    d.add('<line class="plate" x1="460" y1="192" x2="460" y2="228"/>')               # the phototransistor's base
    d.wire((460, 202), (480, 182), (480, 160), (495, 160))                            # collector, to pin 4
    d.wire((460, 218), (480, 238), (480, 260), (495, 260))                            # emitter, to pin 3
    d.add('<polygon class="fill" points="480,238 470.8,234.4 476.4,228.8"/>')        # the emitter's arrow
    d.text(260, 316, "24 VAC side", cls="s", anchor="middle")
    d.text(600, 316, "3.3 V side (no connection between the two)", cls="s", anchor="middle")
    # output: pulled up to 3.3 V, pulled low while either LED is lit
    d.wire((495, 160), (800, 160))
    d.dot(580, 160)
    d.dot(660, 160)
    d.resistor_v(580, 110, 160, "R10  47 kΩ")
    d.pwr(580, 110)
    d.cap_v(660, 160, 220, "C1  1 µF")
    d.gnd(660, 220)
    d.wire((495, 260), (540, 260))
    d.gnd(540, 260)
    d.flag(800, 160, "GPIO46", "low while the thermostat calls for heat")
    for i, line in enumerate((
            "U1 has two LEDs back to back: one conducts on each half",
            "of the AC cycle. An EL814 is the same part. A PC817 has",
            "a single LED and must not be used here.",
            "R9 limits the LED current to about 3 mA at the peak",
            "(24 VAC peaks at 34 V). R10 pulls GPIO46 up; C1 holds",
            "it low through the zero crossings.")):
        d.text(814, 214 + 18 * i, line, cls="s")
    d.add(f'<line class="rule" x1="40" y1="348" x2="{W - 40}" y2="348"/>')

    # ---- probe ports: one 1-Wire bus each, with its own pull-up
    d.text(40, 386, "Probe ports P1 to P8 (J3 to J10): one 1-Wire bus per port. P1 shown.", cls="h")
    for y, name in ((440, "J3 pin 3  V"), (490, "J3 pin 2  D"), (540, "J3 pin 1  G")):
        d.terminal(150, y)
        d.text(138, y + 4, name, anchor="end")
    d.wire((154, 440), (330, 440))
    d.pwr(330, 440)
    d.resistor_v(250, 440, 490, "R1  4.7 kΩ")
    d.dot(250, 440)
    d.dot(250, 490)
    d.wire((154, 490), (400, 490))
    d.flag(400, 490, "GPIO33", "1-Wire data")
    d.wire((154, 540), (250, 540))
    d.gnd(250, 540)
    d.text(40, 590, "DS18B20 probes: V is 3.3 V, D is data, G is ground.", cls="s")
    d.text(520, 430, f"{'Port':<6}{'Block':<7}{'GPIO':<8}Pull-up", cls="m")
    for i, (name, gpio) in enumerate(PORTS):
        d.text(520, 450 + 18 * i, f"{name:<6}{'J' + str(3 + i):<7}{gpio:<8}R{1 + i}", cls="m")

    # ---- pump current clamps: the clamp's signal rides on half the supply
    d.text(740, 386, "Pump current clamps CT1, CT2 (J12, J16)", cls="h")
    d.pwr(790, 440)
    d.resistor_v(790, 440, 500, "R11  10 kΩ")
    d.dot(790, 500)
    d.resistor_v(790, 500, 560, "R12  10 kΩ")
    d.gnd(790, 560)
    d.wire((790, 500), (980, 500))
    d.text(935, 490, "BIAS (1.65 V)", cls="net", anchor="middle")
    d.dot(890, 500)
    d.cap_v(890, 500, 550, "C2  10 µF")
    d.gnd(890, 550)
    d.add('<rect class="sym" x="980" y="470" width="160" height="100"/>')
    d.text(1060, 462, "3.5 mm jack", cls="net", anchor="middle")
    d.text(988, 504, "T  tip")
    d.text(988, 532, "R  ring: not connected")
    d.text(1132, 558, "sleeve  S", anchor="end")
    d.wire((1140, 554), (1170, 554))
    d.flag(1170, 554, "GPIO16", "")
    d.text(1184, 574, "(CT2: GPIO17)", cls="s")
    d.text(740, 606, "J12 is CT1 (GPIO16) and J16 is CT2 (GPIO17); both tips share BIAS.", cls="s")
    d.text(740, 624, "An SCT-013 clamp with 1 V output plugs straight in: it uses tip and sleeve only.", cls="s")
    d.add(f'<line class="rule" x1="40" y1="648" x2="{W - 40}" y2="648"/>')

    # ---- headers and decoupling
    d.text(40, 684, "Headers, and the 3.3 V supply", cls="h")
    d.connector(60, 722, "J13  OLED", ["GND", "3V3", "GPIO8  SCL", "GPIO7  SDA"])
    d.connector(230, 722, "J22  SENS", ["GND", "3V3", "GPIO8  SCL", "GPIO7  SDA"])
    d.text(230, 838, "J22: the OLED's bus again, for a temperature", cls="s")
    d.text(230, 856, "and humidity sensor on a lead outside the case.", cls="s")
    d.connector(410, 722, "J14  BTN", ["GPIO47", "GND"])
    d.connector(580, 722, "J15  SPARE", ["3V3", "GND", "GPIO48", "GPIO19", "GPIO18", "GPIO15"])
    d.pwr(800, 740)
    d.cap_v(800, 740, 800, "C3  100 nF")
    d.gnd(800, 800)
    for i, line in enumerate((
            "J1, J2: two 1×20 sockets for the Waveshare",
            "ESP32-P4-ETH. The ESP board supplies 3V3 and GND",
            "and carries every GPIO named on this page.",
            "The standard carrier has no power supply of its own.")):
        d.text(930, 730 + 18 * i, line, cls="s")
    d.add(f'<line class="rule" x1="40" y1="896" x2="{W - 40}" y2="896"/>')

    # ---- the analog option: only on the "-ain" boards (dashed outline)
    d.add(f'<rect class="box" x="30" y="912" width="{W - 60}" height="{H - 912 - 20}"/>')
    d.text(40, 940, "Analog inputs A1 and A2 (J17, J18): only on the -ain boards", cls="h")
    d.text(40, 960, "tht-ain, smd-ain, din-tht-ain, din-smd-ain and the same four with -508. "
                    "The other boards have none of this: no J17 to J19, no U2.", cls="s")
    d.text(40, 992, f"{'Port':<6}{'Block':<7}{'Shunt':<7}{'Series':<8}{'Divider':<9}{'Cap':<6}{'Jumper':<8}ADS1115 pin", cls="m")
    for i, (name, block, shunt, series, div, cap, jmp, _net, _adc, pin) in enumerate(AIN_PORTS):
        d.text(40, 1010 + 18 * i, f"{name:<6}{block:<7}{shunt:<7}{series:<8}{div:<9}{cap:<6}{jmp:<8}{pin}", cls="m")
    d.text(40, 1058, "Port A1 shown; A2 is the same, with the parts in the table.", cls="s")
    # A1: J17 pin 3 (24), pin 2 (IN), pin 1 (G)
    y24, yin, yg, yj = 1106, 1156, 1206, 1250
    for y, name in ((y24, "J17 pin 3  24"), (yin, "J17 pin 2  IN"), (yg, "J17 pin 1  G")):
        d.terminal(150, y)
        d.text(138, y + 4, name, anchor="end")
    d.wire((154, y24), (330, y24))
    d.pwr(330, y24, "24V")
    d.wire((154, yin), (420, yin))
    d.dot(250, yin)
    d.resistor_v(250, yin, yj, "R13  150 Ω 0.1 %")
    d.wire((154, yg), (200, yg))
    d.gnd(200, yg)
    d.dot(200, yin)
    d.tvs_v(200, yin, yg, "D1")
    d.dot(200, yg)
    d.resistor_h(330, 420, yin, "R15  4.7 kΩ")
    d.wire((420, yin), (672, yin))
    d.dot(480, yin)
    d.cap_v(480, yin, yg, "C4  100 nF")
    d.gnd(480, yg)
    d.text(545, yin - 10, "ADC0", cls="net", anchor="middle")
    d.dot(610, yin)
    d.resistor_v(610, yin, yj, "")
    d.text(624, 1193, "R17")
    d.text(624, 1209, "2.2 kΩ")
    # J20: three pins in a row; pin 1 (mA) takes R13, pin 2 is ground, pin 3 (10V) takes R17
    d.wire((250, yj), (368, yj))
    d.wire((472, yj), (610, yj))
    for x, lab in ((372, "1  mA"), (420, "2"), (468, "3  10V")):
        d.terminal(x, yj)
        d.text(x, yj - 10, lab, cls="s", anchor="middle")
    d.wire((420, yj + 4), (420, yj + 14))
    d.gnd(420, yj + 14)
    d.text(330, 1294, "J20  range jumper: a cap on 1-2 or 2-3", cls="s")
    d.socket(700, 1000, "J19  ADS1115 module", [(ADS_NAMES[i], ADS_SHOWN[n]) for i, n in enumerate(ADS_PINS)])
    for i, line in enumerate(("The module shares the OLED's I²C bus, at",
                              "address 0x48 (ADDR to GND), and has its",
                              "own 10 kΩ pull-ups. A2's wire arrives at",
                              "pin 8.")):
        d.text(700, 1262 + 18 * i, line, cls="s")

    # ---- the 24 V supply for the sensors
    d.text(40, 1318, "24 V for the sensors: from the ESP board's 5 V", cls="h")
    d.text(40, 1378, "ESP board header pin 40", cls="net")
    d.text(40, 1398, "(PoE module's 5 V, or USB's)", cls="s")
    d.wire((224, 1384), (390, 1384))
    d.dot(250, 1384)
    d.cap_v(250, 1384, 1434, "C6  10 µF")
    d.gnd(250, 1434)
    d.text(300, 1374, "5V", cls="net", anchor="middle")
    d.add('<rect class="box" x="390" y="1354" width="170" height="100"/>')
    d.text(475, 1346, "U2  B0524S-2WR3", cls="net", anchor="middle")
    d.text(475, 1472, "5 V to 24 V, 2 W; 0V is tied to GND: not isolated", cls="s", anchor="middle")
    for num, _dx, net in SIP_PINS:
        left = num in ("1", "2")
        y = 1384 if num in ("1", "6") else 1424
        d.text(379 if left else 571, y - 6, num, anchor="end" if left else "start")
        d.text(400 if left else 550, y + 4, SIP_NAMES[num], cls="s", anchor="start" if left else "end")
    d.wire((390, 1424), (350, 1424))
    d.gnd(350, 1424)
    d.wire((560, 1424), (600, 1424))
    d.gnd(600, 1424)
    d.wire((560, 1384), (780, 1384))
    d.dot(690, 1384)
    d.cap_v(690, 1384, 1434, "C7  1 µF")
    d.gnd(690, 1434)
    d.dot(640, 1384)
    d.tvs_v(640, 1384, 1434, "D3")
    d.gnd(640, 1434)
    d.pwr(780, 1384, "24V")
    d.text(796, 1388, "to pin 3 of J17 and J18", cls="s")
    for i, line in enumerate((
            "Range jumper J20 (A1), J21 (A2): a 1×3 header",
            "with a cap; pin 2 is GND. The shunts R13, R14",
            "are 150 Ω.",
            "Cap on 1-2 (mA): the shunt is grounded; a",
            "4-20 mA loop reads 0.6 to 3.0 V.",
            "Cap on 2-3 (10V): R17 and R18 (2.2 kΩ) are",
            "grounded, a divider with R15 and R16: 0-10 V",
            "reads 0-3.19 V. The sensor sees a 6.9 kΩ load.",
            "No cap: 0-3.3 V straight in.",
            "R15 and R16 (4.7 kΩ) hold the current into",
            "the ADS1115's input diodes to about 4.4 mA",
            "if 24 V is put on IN with no cap (2.7 mA on",
            "the 10V setting); the chip allows 10 mA.",
            "U2 gives 83 mA in all (2 W) and survives",
            "a short circuit.",
            "U2's 0V is tied to GND: the sensors share",
            "the board's ground (not isolated).")):
        d.text(960, 1010 + 18 * i, line, cls="s")
    for i, line in enumerate((
            "Surge diodes D1 (A1's IN), D2 (A2's IN) and D3 (the 24 V at the ports), each to GND: for what a long cable "
            "picks up from lightning nearby.",
            "SMAJ28A on the SMD boards, P4KE33A on the through-hole ones: 400 W, 28 V stand-off (U2 gives more than 24 V "
            "into a light load), clamping near 45 V,",
            "which R15 and R16 turn into 9 mA at the ADS1115. The board works the same without them, unprotected.")):
        d.text(40, 1506 + 18 * i, line, cls="s")
    d.add("</svg>")
    return "\n".join(d.out) + "\n"


def path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "schematic.svg")


if __name__ == "__main__":
    with open(path(), "w", encoding="utf-8") as f:
        f.write(build())
    print("wrote", path())
