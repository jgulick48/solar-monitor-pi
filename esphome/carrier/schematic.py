#!/usr/bin/env python3
"""Draws the carrier board's circuit diagram: schematic.svg, shown in README.md.

The board itself is built by build_board.py straight from a list of parts and nets, with no KiCad schematic, so
this drawing is the only picture of the circuit. It is drawn by hand here (plain SVG, no libraries): when a net
or a value changes in build_board.py, change it here too and run `python3 schematic.py`. tests/test_carrier.py
fails when schematic.svg is out of date or disagrees with build_board.py on the ports and the optocoupler's pins.
"""
import os
from xml.sax.saxutils import escape

W, H = 1280, 880
# probe ports as in build_board.py (PORTS and DIN_PORTS): J3..J10, R1..R8
PORTS = [("P1", "GPIO33"), ("P2", "GPIO27"), ("P3", "GPIO23"), ("P4", "GPIO21"),
         ("P5", "GPIO32"), ("P6", "GPIO26"), ("P7", "GPIO22"), ("P8", "GPIO20")]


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

    def arrow_h(self, x1, x2, y):
        self.wire((x1, y), (x2 - 5, y))
        self.add(f'<polygon class="fill" points="{x2:g},{y:g} {x2 - 7:g},{y - 3.5:g} {x2 - 7:g},{y + 3.5:g}"/>')

    def flag(self, x, y, name, note=""):
        """The end of a wire that goes to the ESP board: an arrowhead, the GPIO's name and what it carries."""
        self.add(f'<polygon class="fill" points="{x + 8:g},{y:g} {x:g},{y - 4.5:g} {x:g},{y + 4.5:g}"/>')
        self.text(x + 14, y + 4, name, cls="net")
        if note:
            self.text(x + 14, y + 20, note, cls="s")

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
    d.text(40, 62, "The same circuit on all four boards (box and DIN rail, through-hole and SMD). "
                   "Drawn by schematic.py; the nets are those in build_board.py.", cls="s")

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
    d.connector(300, 722, "J14  BTN", ["GPIO47", "GND"])
    d.connector(520, 722, "J15  SPARE", ["3V3", "GND", "GPIO48", "GPIO19", "GPIO18", "GPIO15"])
    d.pwr(800, 740)
    d.cap_v(800, 740, 800, "C3  100 nF")
    d.gnd(800, 800)
    for i, line in enumerate((
            "J1, J2: two 1×20 sockets for the Waveshare",
            "ESP32-P4-ETH. The ESP board supplies 3V3 and GND",
            "and carries every GPIO named on this page.",
            "The carrier has no power supply of its own.")):
        d.text(930, 730 + 18 * i, line, cls="s")
    d.add("</svg>")
    return "\n".join(d.out) + "\n"


def path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "schematic.svg")


if __name__ == "__main__":
    with open(path(), "w", encoding="utf-8") as f:
        f.write(build())
    print("wrote", path())
