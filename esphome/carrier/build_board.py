"""Builds the boiler probe carrier board (KiCad 9) from this script: placement, nets and labels.
Routing is done by Freerouting afterwards (see build.sh); this script's `finish` step adds the ground pours.

  python3 build_board.py place <tht|smd> out.kicad_pcb [box|din] [3.81|5.08] [ain]   # placed and netted -> export DSN
  python3 build_board.py finish in.kicad_pcb routes.ses out.kicad_pcb [box|din] [ain]   # import the routes, GND pours
  python3 build_board.py clean in.kicad_pcb out.kicad_pcb   # remove dangling track ends (run before the DRC)

Two layouts: "box" (100 x 60 mm, for ../enclosure/boiler-probes-box.scad) and "din" (111.5 x 88 mm, for the
DIN-rail case ../enclosure/boiler-probes-din.scad). Same circuit, same pins, same firmware.
"ain" builds the analog option of either layout: a longer board with two analog inputs (see ANALOG below).

The Waveshare ESP32-P4-ETH (with its PoE module on top) plugs into two 1x20 sockets. Its pins, from the
pinout drawing, by position k = 0 at the RJ45 end to 19 at the USB-C end:"""
import csv
import os
import sys

import pcbnew

RESET_ROW = ["GPIO48", "GPIO47", "GND", "GPIO46", "GPIO33", "GPIO32", "GPIO27", "GND", "GPIO26", "",
             "GPIO23", "GPIO22", "GND", "GPIO21", "GPIO20", "3V3", "", "GND", "", ""]      # RUN, EN, VSYS, VBUS unused
BOOT_ROW = ["", "", "GND", "GPIO7", "GPIO8", "", "GPIO3", "GND", "GPIO4", "GPIO5",
            "GPIO6", "GPIO14", "GND", "GPIO15", "GPIO16", "GPIO17", "GPIO18", "GND", "GPIO19", "GPIO54"]

# Probe ports: name, side, centre x, GPIO. Front (RESET side) P1-P4, back (BOOT side) P5-P8, in GPIO order along
# the row so their tracks don't cross.
PORTS = [("P1", "front", 32, "GPIO33"), ("P2", "front", 48, "GPIO27"), ("P3", "front", 64, "GPIO23"),
         ("P4", "front", 80, "GPIO21"), ("P5", "back", 32, "GPIO32"), ("P6", "back", 48, "GPIO26"),
         ("P7", "back", 64, "GPIO22"), ("P8", "back", 80, "GPIO20")]

BOX_HEAT_Y = 50.0              # HEAT block's centre, on the right edge
BOX_W, BOX_H = 100.0, 60.0
W, H = 100.0, 60.0             # board; y = 0 is the back (BOOT) edge, y = 60 the front (RESET) edge; x = 0 the RJ45 end
HOLES = ((4.0, 4.0), (4.0, 56.0), (96.0, 6.0), (30.0, 30.0))   # M3 mounting holes (the enclosure's standoffs: car_holes)
ESP_X0 = -1.9                  # the ESP board's RJ45 edge (its jack ends flush with the enclosure's outside)
ESP_Y0, ESP_W = 19.5, 21.0     # its back edge, width
ROW_BOOT = ESP_Y0 + 1.61       # header rows 17.78 apart, centred on the 21 mm board
ROW_RESET = ESP_Y0 + ESP_W - 1.61
PIN0_X = ESP_X0 + 25.07        # first header pin from the ESP's RJ45 edge, then 2.54 mm pitch

# ---- DIN-rail layout. The board stands on the rail: x runs along the rail, y = 0 is the top edge, y = DIN_H the
# bottom edge. Everything plugs in from above or below, nothing from the sides (other modules sit there).
# The ESP board stands on end at the left, its RJ45 jack pointing down and flush with the case's bottom, USB-C up;
# its BOOT side (and the PoE module's overhang) is toward the left edge.
DIN_W, DIN_H = 111.5, 88.0
DIN_ESP_X0 = 7.0               # the ESP board's BOOT-side edge; it is ESP_W wide
DIN_ESP_END = DIN_H + 1.9      # its RJ45 edge, past the bottom edge like ESP_X0 in the box layout
DIN_ROW_BOOT = DIN_ESP_X0 + 1.61
DIN_ROW_RESET = DIN_ESP_X0 + ESP_W - 1.61
DIN_PIN0_Y = DIN_ESP_END - 25.07       # first header pin, then 2.54 mm pitch toward the top
# probe ports: P1-P4 along the top edge, P5-P8 along the bottom; the same GPIOs as the box layout
DIN_PORTS = [("P1", "top", 43, "GPIO33"), ("P2", "top", 59, "GPIO27"), ("P3", "top", 75, "GPIO23"),
             ("P4", "top", 91, "GPIO21"), ("P5", "bottom", 39, "GPIO32"), ("P6", "bottom", 55, "GPIO26"),
             ("P7", "bottom", 71, "GPIO22"), ("P8", "bottom", 87, "GPIO20")]
DIN_HEAT_X = 103.0             # HEAT block's centre, on the bottom edge
DIN_JACKS = (("J12", "CT1", 6.5, "CT1_GPIO16"), ("J16", "CT2", 19.5, "CT2_GPIO17"))    # on the top edge, centre x
DIN_HOLES = ((3.3, 18.0), (3.3, 74.5), (105.5, 8.0), (107.0, 37.5), (36.0, 44.0))      # M3, the case's standoffs
# Cut-outs in the edge for the case's pillars (the screws that join its two halves): x0, y0, x1, y1
DIN_NOTCHES = ((26.1, 0.0, 35.1, 8.2), (103.3, 19.5, DIN_W, 28.5), (103.3, 46.0, DIN_W, 55.0),
               (0.0, 78.8, 6.2, DIN_H))

# Port and HEAT blocks: 3-pin pluggable headers, 3.81 mm (the default) or 5.08 mm, on the same 16 mm port centres.
# From pad 1: the block runs TERM_BODY[0]..[1] along the pins and [2] (back) .. [3] (plug face) across them. The pin
# row sits TERM_IN from the board's edge, so the plug face is 0.6 mm past the edge (the enclosures' term_out).
#   3.81: Phoenix MC 1,5/3-G-3,81 footprint (15EDG-3.81 clones). 12.9 mm wide: about 3 mm between neighbours.
#   5.08: Phoenix MSTBA 2,5/3-G-5,08 footprint (2EDG clones). Only OPEN-ended headers (2EDGR: no side walls,
#         15.24 mm wide) take two plugs side by side; closed-ended ones (2EDGRC, Phoenix: 16.6 to 17.2 mm) do not.
TERM_PITCH = 3.81
TERM_BODY = (-2.65, 10.27, -1.25, 8.05)
TERM_IN = TERM_BODY[3] - 0.6
TERM_FP = ("Connector_Phoenix_MC", "PhoenixContact_MC_1,5_3-G-3.81_1x03_P3.81mm_Horizontal")
TERM_508_PITCH = 5.08
TERM_508_BODY = (-2.72, 12.88, -2.5, 10.6)
TERM_508_IN = TERM_508_BODY[3] - 0.6
TERM_508_FP = ("Connector_Phoenix_MSTB", "PhoenixContact_MSTBA_2,5_3-G-5,08_1x03_P5.08mm_Horizontal")
TERM_NAME = "3.81"
BOX_HEAT_OUT_508 = 0.5


def use_terminals(name):
    """Point TERM_* at the block size being built: "3.81" or "5.08"."""
    global TERM_PITCH, TERM_BODY, TERM_IN, TERM_FP, TERM_NAME
    if name == "5.08":
        TERM_PITCH, TERM_BODY, TERM_IN, TERM_FP = TERM_508_PITCH, TERM_508_BODY, TERM_508_IN, TERM_508_FP
    elif name != "3.81":
        raise SystemExit(f"unknown terminal pitch: {name}")
    TERM_NAME = name


# Clamp jacks: 3.5 mm stereo, the PJ-307 hole pattern (5 pins, 5 pegs), which the CUI SJ1-3523N/3524N/3525N share
# (the 3523N just has no switch pins). The collar the plug enters is 6 mm across on a 5 mm high body, so it hangs
# about 0.5 mm below the board's top: the jack's S pin sits JACK_EDGE from the board's edge, with a notch in the
# edge under the collar, as the makers' drawings show. The collar then stands 2 mm past the edge, into the case wall.
JACK_EDGE = 4.5                # S pin to the board's edge
JACK_NOTCH = (2.2, 1.4)        # the notch under the collar: half its width, its depth (PJ-307: 4.0 x 1.2; CUI: 4.4 x 1.4)
JACK_BODY = (6.0, 7.7)         # the body: half its width, and how far it reaches back from the S pin
JACK_SILK = 6.3                # half the width of its printed outline: clear of the widened T and R pads
BOX_JACKS = (("J12", "CT1", 19.0, "CT1_GPIO16"), ("J16", "CT2", 32.0, "CT2_GPIO17"))    # on the right edge, centre y

# ---- The analog option ("ain"): two inputs for 4-20 mA or voltage sensors (a tank's level, a pressure), read by an
# ADS1115 module in a socket, with a 5 V to 24 V DC-DC module for the sensors' loop supply. The board is AIN_DX
# (box) or DIN_AIN_DX (DIN) longer at its right end: the jacks, HEAT (box), the right-hand mounting holes and the
# DIN case's right-hand pillars move out by that much, and everything else stays where it is.
#   Ports A1, A2 (J17, J18): the probe ports' 3-pin block: G, IN, 24 (ground, signal, the 24 V supply).
#   Per input: 4.7k and 100 nF from IN to the ADS1115's A0 (A1) or A1 (A2), and a 3-pin jumper (J20 for A1, J21 for
#     A2) that sets the range. Its middle pin is ground:
#       on "mA":   a 150 ohm 0.1 % shunt from IN to ground: 4-20 mA reads 0.6-3.0 V
#       on "10V":  2.2k from the ADC's side of the 4.7k to ground: a divider, 0-10 V reads 0-3.19 V (it loads the
#                  sensor with 6.9k)
#       off:       0-3.3 V, straight in
#     The 4.7k also keeps a wire put on the wrong pin (24 V on IN, jumper off) to 4.4 mA into the ADS1115's input
#     diodes, which take 10 mA.
#   J19: a 1x10 socket for the purple ADS1115 module (VDD GND SCL SDA ADDR ALRT A0 A1 A2 A3; its own 10k pull-ups;
#     ADDR to ground: address 0x48), on the OLED's I2C bus. The module lies flat 11 mm up, component side up, over
#     the input parts, toward the board's back (box) or its left (DIN).
#   U2: Mornsun B0524S-2WR3 (or the same SIP from another maker): 19.65 x 7.05 x 10.16 mm, pins on a 2.54 mm grid
#     at positions 1 Vin, 2 GND, 4 0V, 6 +Vo; 24 V at up to 83 mA, short-circuit proof. Its 0V is tied to GND (the
#     shunts measure against the board's ground). C6 10 uF on its input, C7 1 uF on its output, as its datasheet asks.
#   D1, D2, D3: surge diodes (TVS, 400 W, one-way) to ground from A1's IN, A2's IN and the 24 V at the ports, for
#     what a long cable picks up from lightning nearby: SMAJ28A (SMD) or P4KE33A (through-hole, DO-41). They stand
#     off 28 V: U2 is unregulated and gives more than 24 V into a light load, and a shorted sensor puts all of it
#     on IN. They clamp at about 45 V, which the 4.7k turns into 9 mA at the ADS1115's input diodes.
#   5 V: the ESP board's header pin 40 (VCC1_5V: the PoE module's 5 V, or USB's), RESET_ROW position 19.
ANALOG = False
AIN_DX = 18.0                  # box: 100 -> 118 mm
DIN_AIN_DX = 16.0              # DIN: 111.5 -> 127.5 mm
AIN_PORTS = [("A1", "front", 96, "AIN1"), ("A2", "back", 96, "AIN2")]
DIN_AIN_PORTS = [("A1", "top", 107, "AIN1"), ("A2", "bottom", 119, "AIN2")]
AIN_5V_PIN = 19                # RESET_ROW position of the 5 V pin (header pin 40)
ADS_PINS = ("3V3", "GND", "SCL_GPIO8", "SDA_GPIO7", "GND", "", "ADC0", "ADC1", "", "")
ADS_LABELS = ("V", "G", "SCL", "SDA", "AD", "AL", "A0", "A1", "A2", "A3")
ADS_BOARD = (27.0, 17.0, 1.3)  # the module: along its pins, across them, and its pin row from its edge
BOX_ADS = (80.5, 31.0)         # J19 pin 1 (VDD); the pins run toward +x, the module lies toward the back (-y)
DIN_ADS = (114.0, 52.36)       # J19 pin 1; the pins run toward -y, the module lies toward the left (-x)
SIP_BODY = (-2.21, -0.9, 17.44, 6.15)      # U2's body from pin 1: the pins run along +x, the body toward +y
SIP_PINS = (("1", 0.0, "5V"), ("2", 2.54, "GND"), ("4", 7.62, "GND"), ("6", 12.7, "24V"))
BOX_SIP = (87.0, 36.5)         # U2 pin 1: 3.7 mm from J19's pins, the way through for the two 24 VAC tracks
DIN_SIP = (101.4, 15.5)


def use_analog(on=True):
    global ANALOG
    ANALOG = bool(on)


def right(x, layout="box"):
    """An x at the board's right end, moved out on the analog option."""
    return x + ((DIN_AIN_DX if layout == "din" else AIN_DX) if ANALOG else 0.0)


def box_holes():
    return tuple((right(x) if x > 90 else x, y) for x, y in HOLES)


def din_holes():
    return tuple((right(x, "din") if x > 100 else x, y) for x, y in DIN_HOLES)


def din_notches():
    return tuple((right(x0, "din") if x0 > 100 else x0, y0, right(x1, "din") if x1 > 100 else x1, y1)
                 for x0, y0, x1, y1 in DIN_NOTCHES)


FP = "/usr/share/kicad/footprints/"
MM = pcbnew.FromMM


def pt(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


def din_outline():
    """The DIN board's outline, clockwise from the top left, with the pillar notches cut out of its edges."""
    (tx0, _, tx1, ty1), (rx0, ra0, _, ra1), (_, rb0, _, rb1), (_, by0, bx1, _) = din_notches()
    hw, d = JACK_NOTCH
    jacks = [c for _r, _l, x, _g in sorted(DIN_JACKS, key=lambda j: j[2])
             for c in ((x - hw, 0), (x - hw, d), (x + hw, d), (x + hw, 0))]
    return [(0, 0)] + jacks + [(tx0, 0), (tx0, ty1), (tx1, ty1), (tx1, 0), (W, 0),
            (W, ra0), (rx0, ra0), (rx0, ra1), (W, ra1), (W, rb0), (rx0, rb0), (rx0, rb1), (W, rb1),
            (W, DIN_H), (bx1, DIN_H), (bx1, by0), (0, by0)]


def box_outline():
    """The box board's outline, clockwise from the top left, with the notches under the jacks' collars."""
    hw, d = JACK_NOTCH
    jacks = [c for _r, _l, y, _g in sorted(BOX_JACKS, key=lambda j: j[2])
             for c in ((W, y - hw), (W - d, y - hw), (W - d, y + hw), (W, y + hw))]
    return [(0, 0), (W, 0)] + jacks + [(W, H), (0, H)]


def use_layout(layout):
    """Point the module's W, H at the layout being built (terminal() and finish() read them)."""
    global W, H
    if layout == "din":
        W, H = right(DIN_W, "din"), DIN_H
    elif layout == "box":
        W, H = right(BOX_W), BOX_H
    else:
        raise SystemExit(f"unknown layout: {layout}")


class Board:
    def __init__(self, variant, layout="box"):
        self.variant = variant
        self.layout = layout
        use_layout(layout)
        self.b = pcbnew.BOARD()
        self.nets = {}
        self.bom = []          # (ref, value, footprint, lcsc)
        ds = self.b.GetDesignSettings()
        ds.SetCopperLayerCount(2)
        ds.m_TrackMinWidth = MM(0.2)
        ds.m_MinClearance = MM(0.2)
        ds.m_ViasMinSize = MM(0.6)
        ds.m_MinThroughDrill = MM(0.3)
        ns = ds.m_NetSettings
        nc = ns.GetDefaultNetclass()
        nc.SetTrackWidth(MM(0.3)); nc.SetClearance(MM(0.25)); nc.SetViaDiameter(MM(0.7)); nc.SetViaDrill(MM(0.35))
        pw = pcbnew.NETCLASS("Power")
        pw.SetTrackWidth(MM(0.6)); pw.SetClearance(MM(0.25)); pw.SetViaDiameter(MM(0.8)); pw.SetViaDrill(MM(0.4))
        ac = pcbnew.NETCLASS("AC24")
        ac.SetTrackWidth(MM(0.4)); ac.SetClearance(MM(0.8)); ac.SetViaDiameter(MM(0.8)); ac.SetViaDrill(MM(0.4))
        ns.SetNetclass("Power", pw)
        ns.SetNetclass("AC24", ac)
        ns.SetNetclassPatternAssignment("GND", "Power")
        ns.SetNetclassPatternAssignment("3V3", "Power")
        for n in ("5V", "24V"):
            ns.SetNetclassPatternAssignment(n, "Power")
        for n in ("HC_A", "HC_B", "HC_LED"):
            ns.SetNetclassPatternAssignment(n, "AC24")
        self.outline()

    def net(self, name):
        if not name:
            return None
        if name not in self.nets:
            n = pcbnew.NETINFO_ITEM(self.b, name)
            self.b.Add(n)
            self.nets[name] = n
        return self.nets[name]

    def outline(self):
        corners = din_outline() if self.layout == "din" else box_outline()
        for (x1, y1), (x2, y2) in zip(corners, corners[1:] + corners[:1]):
            s = pcbnew.PCB_SHAPE(self.b)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(pt(x1, y1)); s.SetEnd(pt(x2, y2))
            s.SetLayer(pcbnew.Edge_Cuts); s.SetWidth(MM(0.1))
            self.b.Add(s)

    def add(self, lib, name, ref, value, x, y, rot=0, nets=None, lcsc="", crtyd=None):
        """Place a library footprint with pad 1 at (x, y), rotated `rot` degrees; nets: {pad number: net name}.
        crtyd: (left, top, right, bottom) relative to pad 1 before rotation, replacing the library's courtyard."""
        fp = pcbnew.FootprintLoad(FP + lib + ".pretty", name)
        if fp is None:
            raise SystemExit(f"footprint not found: {lib}:{name}")
        fp.SetReference(ref)
        fp.SetValue(value)
        if crtyd:
            for g in list(fp.GraphicalItems()):
                if g.GetLayer() in (pcbnew.F_CrtYd, pcbnew.B_CrtYd):
                    fp.Remove(g)
            r = pcbnew.PCB_SHAPE(fp)
            r.SetShape(pcbnew.SHAPE_T_RECT)
            r.SetStart(pt(crtyd[0], crtyd[1])); r.SetEnd(pt(crtyd[2], crtyd[3]))
            r.SetLayer(pcbnew.F_CrtYd); r.SetWidth(MM(0.05))
            fp.Add(r)
        self.b.Add(fp)
        fp.SetOrientationDegrees(rot)
        p1 = next((p for p in fp.Pads() if p.GetNumber() == "1"), None)
        off = (p1.GetPosition() - fp.GetPosition()) if p1 else pcbnew.VECTOR2I(0, 0)
        fp.SetPosition(pt(x, y) - off)
        for p in fp.Pads():
            n = (nets or {}).get(p.GetNumber())
            if n:
                p.SetNet(self.net(n))
        fp.Reference().SetVisible(True)
        fp.Value().SetVisible(False)
        self.bom.append((ref, value, f"{lib}:{name}", lcsc))
        return fp

    def text(self, s, x, y, size=1.2, layer=pcbnew.F_SilkS, rot=0, bold=False):
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(s)
        t.SetPosition(pt(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(size * (0.2 if bold else 0.15)))
        t.SetTextAngleDegrees(rot)
        if layer == pcbnew.B_SilkS:
            t.SetMirrored(True)
        self.b.Add(t)

    # ------------------------------------------------------------------ parts
    def resistor(self, ref, value, x, y, n1, n2, rot=0, lcsc=""):
        """A resistor from pad 1 at (x, y), along x (rot 0) or y (rot 90 = up)."""
        if self.variant == "tht":
            fp = self.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal", ref, value, x, y, rot,
                          {"1": n1, "2": n2})
            self.ref_inside(fp)
            return fp
        return self.add("Resistor_SMD", "R_0805_2012Metric", ref, value, x, y, rot, {"1": n1, "2": n2}, lcsc)

    def capacitor(self, ref, value, x, y, n1, n2, rot=0, lcsc=""):
        if self.variant == "tht":
            fp = self.add("Capacitor_THT", "C_Disc_D5.0mm_W2.5mm_P5.00mm", ref, value, x, y, rot, {"1": n1, "2": n2})
            self.ref_inside(fp)
            return fp
        return self.add("Capacitor_SMD", "C_0805_2012Metric", ref, value, x, y, rot, {"1": n1, "2": n2}, lcsc)

    def terminal(self, ref, label, x, y, side, nets):
        """A 3-pin pluggable header of the size use_terminals() chose, pad 1 at (x, y), its plug face toward `side`
        (front: +y, back: -y, right: +x; on the right side its pins run toward -y from pad 1)."""
        rot = {"front": 0, "back": 180, "right": 90}[side]
        a0, a1, c0, c1 = TERM_BODY      # the block from pad 1: along the pins, and across (back to plug face)
        fp = self.add(TERM_FP[0], TERM_FP[1], ref, label, x, y, rot, nets, crtyd=(a0, c0, a1, c1))
        fp.Reference().SetVisible(False)          # the port label names it
        # The library's silkscreen has a pin-1 triangle that sat in the "G": instead, a plain outline of the block,
        # kept inside the board's edge.
        for g in fp.GraphicalItems():            # moved to the fabrication drawing, not printed (removing them from a
            if g.GetLayer() in (pcbnew.F_SilkS, pcbnew.B_SilkS):   # footprint on the board upsets KiCad's Python)
                g.SetLayer(pcbnew.F_Fab)
        c0 = min(c0, -2.35)      # the printed outline's back line: behind the pads, which are longer than the body is deep
        bx0, by0, bx1, by1 = {"front": (x + a0, y + c0, x + a1, y + c1),
                              "back": (x - a1, y - c1, x - a0, y - c0),
                              "right": (x + c0, y - a1, x + c1, y - a0)}[side]
        x0, y0 = max(bx0 + 0.15, 0.2), max(by0 + 0.15, 0.2)
        x1, y1 = min(bx1 - 0.15, W - 0.2), min(by1 - 0.15, H - 0.2)
        r = pcbnew.PCB_SHAPE(self.b)
        r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetStart(pt(x0, y0)); r.SetEnd(pt(x1, y1))
        r.SetLayer(pcbnew.F_SilkS); r.SetWidth(MM(0.12))
        self.b.Add(r)
        return fp

    def ref_inside(self, fp, size=0.8):
        """Put a part's reference inside its own body outline (the middle of its pads), small: it can't collide."""
        pads = [p.GetPosition() for p in fp.Pads()]
        cx = sum(p.x for p in pads) // len(pads)
        cy = sum(p.y for p in pads) // len(pads)
        t = fp.Reference()
        t.SetPosition(pcbnew.VECTOR2I(cx, cy))
        t.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
        t.SetTextThickness(MM(size * 0.15))
        t.SetTextAngleDegrees(0)

    def pin_labels(self, ref, labels, dx, dy, layer=pcbnew.F_SilkS, size=1.0):
        """A label beside each pad of `ref` (pad 1 first), offset (dx, dy) from the pad."""
        fp = next(f for f in self.b.GetFootprints() if f.GetReference() == ref)
        for p in fp.Pads():
            t = labels[int(p.GetNumber()) - 1]
            if t:
                self.text(t, pcbnew.ToMM(p.GetPosition().x) + dx, pcbnew.ToMM(p.GetPosition().y) + dy, size, layer)

    def header_labels(self, ref, name, labels, size=0.8):
        """A pin header's labels, each centred on its own pin (one string beside the row drifts off the pins): above
        the pins of a single row; on a 2 x 3 header, below the odd pins' row and above the even pins'. The header's
        name goes above the labels."""
        fp = next(f for f in self.b.GetFootprints() if f.GetReference() == ref)
        pads = {int(p.GetNumber()): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in fp.Pads()}
        ys = sorted({round(y, 2) for _x, y in pads.values()})
        for n, (x, y) in pads.items():
            below = len(ys) == 2 and round(y, 2) == ys[1]
            self.text(labels[n - 1], x, y + (2.1 if below else -2.1), size)
        if name:
            xs = [x for x, _y in pads.values()]
            self.text(name, (min(xs) + max(xs)) / 2, ys[0] - 3.5, 0.8)

    def sensor_header(self, x, y):
        """J22 "SENS": a second header on the OLED's I2C bus, in the OLED header's pin order, for a temperature and
        humidity sensor (an SHT4x or SHT31 module) on a lead outside the case: inside, the boards' own heat would
        spoil its reading. Pin 1 (G) at (x, y), the pins toward +x."""
        self.add("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J22", "SENS", x, y, rot=90,
                 nets={"1": "GND", "2": "3V3", "3": "SCL_GPIO8", "4": "SDA_GPIO7"}).Reference().SetVisible(False)
        self.header_labels("J22", "SENS", ("G", "V", "SCL", "SDA"))

    # ------------------------------------------------------------------ the analog option
    def shunt(self, ref, x, y, n1, n2):
        """An input's shunt: a through-hole 0.1 % part on every board (its legs bent 7.62 mm apart)."""
        fp = self.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", ref, "150R 0.1%", x, y, 0,
                      {"1": n1, "2": n2})
        self.ref_inside(fp)
        return fp

    def analog_resistor(self, ref, value, x, y, n1, n2, lcsc):
        """The inputs' other resistors: 0805 on the SMD boards, else through-hole at 7.62 mm like the shunts (the
        room under the ADS1115 module is short)."""
        if self.variant != "tht":
            return self.resistor(ref, value, x, y, n1, n2, lcsc=lcsc)
        fp = self.add("Resistor_THT", "R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal", ref, value, x, y, 0,
                      {"1": n1, "2": n2})
        self.ref_inside(fp)
        return fp

    def tvs(self, ref, x, y, rot, net, upright=False, ref_d=None):
        """A surge diode from `net` to ground, its cathode (pad 1) at (x, y), toward +x (rot 0), down (-90) or -x
        (180). upright: a through-hole one standing on end, where there is no room for it lying down. ref_d: where
        its name goes, from pad 1 (default: inside a through-hole part's outline)."""
        nets = {"1": net, "2": "GND"}
        if self.variant != "tht":
            fp = self.add("Diode_SMD", "D_SMA", ref, "SMAJ28A", x, y, rot, nets, lcsc="C840756")
        else:
            fp = self.add("Diode_THT", "D_DO-41_SOD81_P3.81mm_Vertical_KathodeUp" if upright else
                          "D_DO-41_SOD81_P7.62mm_Horizontal", ref, "P4KE33A", x, y, rot, nets)
            for g in list(fp.GraphicalItems()):     # the library's own "K" beside pad 1: the band shows it already
                if g.GetClass() == "PCB_TEXT" and g.GetLayer() == pcbnew.F_SilkS:
                    fp.Remove(g)
                elif upright and g.GetLayer() == pcbnew.F_SilkS and g.GetShape() == pcbnew.SHAPE_T_CIRCLE:
                    g.SetRadius(MM(1.4))            # the library draws it 1.75 mm: into U2's outline and the pin letters
            if not ref_d:
                self.ref_inside(fp)
        if ref_d:
            t = fp.Reference()
            t.SetPosition(pt(x + ref_d[0], y + ref_d[1]))
            t.SetTextSize(pcbnew.VECTOR2I(MM(0.8), MM(0.8)))
            t.SetTextThickness(MM(0.12))
            t.SetTextAngleDegrees(0)
        return fp

    def range_jumper(self, ref, name, x, y, rot, labels_d, name_d, nets):
        """An input's range jumper, pin 1 ("mA") at (x, y): pins along +y (rot 0) or +x (rot 90). labels_d: the
        labels' offset from their pins; None: past the row's two ends."""
        fp = self.add("Connector_PinHeader_2.54mm", "PinHeader_1x03_P2.54mm_Vertical", ref, "range " + name, x, y, rot, nets)
        fp.Reference().SetVisible(False)
        for p in fp.Pads():
            t = {"1": "mA", "3": "10V"}.get(p.GetNumber())
            d = labels_d or (0, -2.1 if p.GetNumber() == "1" else 2.1)
            if t:
                self.text(t, pcbnew.ToMM(p.GetPosition().x) + d[0], pcbnew.ToMM(p.GetPosition().y) + d[1], 0.8)
        self.text(name, x + name_d[0], y + name_d[1], 0.8, bold=True)
        return fp

    def sip_dcdc(self, ref, x, y):
        """U2, the 5 V to 24 V module, pin 1 at (x, y): drawn here, as KiCad's library has no footprint for it."""
        fp = pcbnew.FOOTPRINT(self.b)
        fp.SetReference(ref)
        fp.SetValue("B0524S-2WR3")
        fp.SetFPID(pcbnew.LIB_ID("carrier", "DCDC_SIP_B0524S-2WR3"))     # Freerouting's result needs a named footprint
        fp.SetPosition(pt(x, y))
        self.b.Add(fp)
        for num, dx, net in SIP_PINS:
            pad = pcbnew.PAD(fp)
            pad.SetNumber(num)
            pad.SetAttribute(pcbnew.PAD_ATTRIB_PTH)
            pad.SetShape(pcbnew.PAD_SHAPE_RECT if num == "1" else pcbnew.PAD_SHAPE_CIRCLE)
            pad.SetSize(pcbnew.VECTOR2I(MM(1.8), MM(1.8)))
            pad.SetDrillSize(pcbnew.VECTOR2I(MM(1.0), MM(1.0)))
            pad.SetLayerSet(pcbnew.PAD.PTHMask())
            pad.SetPosition(pt(x + dx, y))
            pad.SetNet(self.net(net))
            fp.Add(pad)
        x0, y0, x1, y1 = SIP_BODY
        for layer, grow, width in ((pcbnew.F_SilkS, 0.12, 0.12), (pcbnew.F_Fab, 0.0, 0.1), (pcbnew.F_CrtYd, 0.25, 0.05)):
            r = pcbnew.PCB_SHAPE(fp)
            r.SetShape(pcbnew.SHAPE_T_RECT)
            r.SetStart(pt(x + x0 - grow, y + y0 - grow)); r.SetEnd(pt(x + x1 + grow, y + y1 + grow))
            r.SetLayer(layer); r.SetWidth(MM(width))
            fp.Add(r)
        t = fp.Reference()
        t.SetVisible(True)
        t.SetPosition(pt(x + (x0 + x1) / 2, y + 3.4))
        t.SetTextSize(pcbnew.VECTOR2I(MM(0.8), MM(0.8)))
        t.SetTextThickness(MM(0.12))
        fp.Value().SetVisible(False)
        self.text("5V", x - 0.2, y + 1.9, 0.8)
        self.text("24V", x + 12.7, y + 1.9, 0.8)
        self.bom.append((ref, "B0524S-2WR3", "SIP 19.65x7.05mm, pins 1 2 4 6", ""))
        return fp

    def ads_socket(self, x, y, rot, label_d, name_at):
        """J19, the ADS1115 module's socket, pin 1 (VDD) at (x, y); label_d: each pin's label, from its pad;
        name_at: (x, y, turned, layer) of the module's name. Draws the module's outline: where it lies, 11 mm up."""
        fp = self.add("Connector_PinSocket_2.54mm", "PinSocket_1x10_P2.54mm_Vertical", "J19", "ADS1115 module", x, y,
                      rot, {str(i + 1): n for i, n in enumerate(ADS_PINS)})
        fp.Reference().SetVisible(False)
        pads = {int(p.GetNumber()): (pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)) for p in fp.Pads()}
        for n, (px, py) in pads.items():
            self.text(ADS_LABELS[n - 1], px + label_d[0], py + label_d[1], 0.8)
        along, across, edge = ADS_BOARD
        (ax, ay), (bx, by) = pads[1], pads[10]
        m = (along - 9 * 2.54) / 2
        if abs(ay - by) < 0.01:         # pins along x (pin 1 at the left): the module toward -y
            if bx < ax:
                raise SystemExit("J19 runs the wrong way")
            box = (ax - m, ay + edge - across, bx + m, ay + edge)
        else:                           # pins along y (pin 1 at the bottom): the module toward -x
            if by > ay:
                raise SystemExit("J19 runs the wrong way")
            box = (ax + edge - across, by - m, ax + edge, ay + m)
        r = pcbnew.PCB_SHAPE(self.b)
        r.SetShape(pcbnew.SHAPE_T_RECT)
        r.SetStart(pt(box[0], box[1])); r.SetEnd(pt(box[2], box[3]))
        r.SetLayer(pcbnew.F_Fab); r.SetWidth(MM(0.1))
        self.b.Add(r)
        self.text("ADS1115", name_at[0], name_at[1], 0.8, layer=name_at[3], rot=name_at[2])
        return box

    def analog(self, ports, edge_in, sip, ads, ads_rot, label_d, name_at, parts, smd_ref=None):
        """The analog option's parts. ports: (name, side, centre, net); edge_in: side -> (pad 1 offset along the
        edge, the pin row's place across it, the terminal's side, the port text's place, the pin labels' offset);
        parts: ref -> (x, y) of pad 1 (the jumpers J20, J21: x, y, rot, the pin labels' offset, the name's offset;
        the surge diodes D1 to D3: tvs()'s arguments after the name);
        smd_ref: where an SMD part's name goes, from its pad 1 (default: above it)."""
        for i, (name, side, c, net) in enumerate(ports):
            d1, row, tside, ty, ly = edge_in[side]
            self.terminal(f"J{17 + i}", name, c + d1, row, tside, {"1": "GND", "2": net, "3": "24V"})
            self.text(f"{name}  analog", c, ty, 1.2)
            self.pin_labels(f"J{17 + i}", ("G", "IN", "24"), 0, ly)
            adc, ma, v10 = f"ADC{i}", f"{name}_MA", f"{name}_10V"
            self.shunt(f"R{13 + i}", *parts[f"R{13 + i}"], net, ma)
            made = [self.analog_resistor(f"R{15 + i}", "4.7k", *parts[f"R{15 + i}"], net, adc, "C17673"),
                    self.analog_resistor(f"R{17 + i}", "2.2k", *parts[f"R{17 + i}"], adc, v10, "C17520"),
                    self.capacitor(f"C{4 + i}", "100nF", *parts[f"C{4 + i}"], adc, "GND", lcsc="C49678")]
            if smd_ref and self.variant != "tht":
                for fp, ref in zip(made, (f"R{15 + i}", f"R{17 + i}", f"C{4 + i}")):
                    fp.Reference().SetPosition(pt(parts[ref][0] + smd_ref[0], parts[ref][1] + smd_ref[1]))
            jx, jy, jrot, jlab, jname = parts[f"J{20 + i}"]
            self.range_jumper(f"J{20 + i}", name, jx, jy, jrot, jlab, jname, {"1": ma, "2": "GND", "3": v10})
        for ref, value, net, lcsc in (("C6", "10uF", "5V", "C15850"), ("C7", "1uF", "24V", "C28323")):
            cx, cy, *crot = parts[ref]
            self.capacitor(ref, value, cx, cy, net, "GND", rot=crot[0] if crot else 0, lcsc=lcsc)
        for ref, net in (("D1", ports[0][3]), ("D2", ports[1][3]), ("D3", "24V")):
            dx, dy, drot, *more = parts[ref]
            self.tvs(ref, dx, dy, drot, net, *more)
        self.sip_dcdc("U2", *sip)
        self.ads_socket(ads[0], ads[1], ads_rot, label_d, name_at)
        if RESET_ROW[AIN_5V_PIN]:
            raise SystemExit("the 5 V pin is in use")
        self.repin("J1", AIN_5V_PIN, "5V")

    # ------------------------------------------------------------------ layout
    def jack(self, ref, label, x, y, rot, nets, box):
        """A 3.5 mm jack with its S pin at (x, y); box: its body's outline on the board (x0, y0, x1, y1). The CUI
        SJ1-3525N footprint is the PJ-307 pattern; its S, T and R slots are widened to the PJ-307's 1.5 x 0.8 mm
        so either maker's part goes in."""
        jk = self.add("Connector_Audio", "Jack_3.5mm_CUI_SJ1-3525N_Horizontal", ref, label, x, y, rot, nets)
        jk.Reference().SetVisible(False)
        for p in jk.Pads():
            if p.GetNumber() in ("S", "T", "R"):
                along_x = p.GetDrillSize().x > p.GetDrillSize().y
                p.SetDrillSize(pcbnew.VECTOR2I(MM(1.5 if along_x else 0.8), MM(0.8 if along_x else 1.5)))
                p.SetSize(pcbnew.VECTOR2I(MM(2.5 if along_x else 1.6), MM(1.6 if along_x else 2.5)))
        for g in list(jk.GraphicalItems()):      # the library footprint draws its own piece of board edge: the
            if g.GetLayer() == pcbnew.Edge_Cuts:  # outline has the notch already
                jk.Remove(g)
        for g in jk.GraphicalItems():            # its silkscreen runs past the edge: to the fabrication drawing,
            if g.GetLayer() == pcbnew.F_SilkS:   # and a plain outline instead
                g.SetLayer(pcbnew.F_Fab)
        # three sides only: a line along the edge would run over the front pegs' holes and the notch
        x0, y0, x1, y1 = box
        u = {90: [(x1, y0), (x0, y0), (x0, y1), (x1, y1)], 180: [(x0, y0), (x0, y1), (x1, y1), (x1, y0)]}[rot]
        for a, b in zip(u, u[1:]):
            s = pcbnew.PCB_SHAPE(self.b)
            s.SetShape(pcbnew.SHAPE_T_SEGMENT)
            s.SetStart(pt(*a)); s.SetEnd(pt(*b))
            s.SetLayer(pcbnew.F_SilkS); s.SetWidth(MM(0.12))
            self.b.Add(s)

    def build(self):
        if self.layout == "din":
            return self.build_din()
        return self.build_box()

    def build_din(self):
        tht = self.variant == "tht"
        # ESP32-P4-ETH sockets: pad 1 at k = 0 (RJ45 end, at the bottom), pads toward the top
        for ref, row, x in (("J1", RESET_ROW, DIN_ROW_RESET), ("J2", BOOT_ROW, DIN_ROW_BOOT)):
            self.add("Connector_PinSocket_2.54mm", "PinSocket_1x20_P2.54mm_Vertical", ref, "ESP32-P4-ETH",
                     x, DIN_PIN0_Y, rot=180, nets={str(k + 1): n for k, n in enumerate(row)})
        j1 = next(f for f in self.b.GetFootprints() if f.GetReference() == "J1")
        p2 = next(p for p in j1.Pads() if p.GetNumber() == "2")
        if abs(pcbnew.ToMM(p2.GetPosition().y) - (DIN_PIN0_Y - 2.54)) > 0.01:
            raise SystemExit("socket orientation is wrong")
        # probe ports and their pull-ups: plug faces up along the top edge, down along the bottom edge
        for i, (name, side, cx, gpio) in enumerate(DIN_PORTS):
            n = f"{name}_{gpio}"
            if side == "bottom":
                self.terminal(f"J{3 + i}", name, cx - TERM_PITCH, H - TERM_IN, "front", {"1": "GND", "2": n, "3": "3V3"})
                ry = H - 15.5
            else:
                self.terminal(f"J{3 + i}", name, cx + TERM_PITCH, TERM_IN, "back", {"1": "GND", "2": n, "3": "3V3"})
                ry = 15.5
            if tht:
                self.resistor(f"R{1 + i}", "4.7k", cx - 5.08, ry, n, "3V3")
            else:
                r = self.resistor(f"R{1 + i}", "4.7k", cx - 1.0, ry, n, "3V3", lcsc="C17673")
                if side == "top":
                    r.Reference().SetPosition(pt(cx, ry + 1.7))
            self.text(f"{name}  {gpio}", cx, H - 2.8 if side == "bottom" else 2.6, 1.2)
            self.pin_labels(f"J{3 + i}", ("G", "D", "V"), 0, -3.4 if side == "bottom" else 3.4)
        # heat call (24 VAC, isolated) on the bottom edge: outer pins, PC814 (AC input)
        self.terminal("J11", "HEAT", DIN_HEAT_X - TERM_PITCH, H - TERM_IN, "front", {"1": "HC_A", "3": "HC_B"})
        self.pin_labels("J11", ("AC", "", "AC"), 0, -3.4, size=0.8)
        self.text("HEAT", DIN_HEAT_X, H - 2.8, 1.2)
        # pump current clamps: two 3.5 mm jacks on the top edge, beside each other, their collars past the edge.
        # They are 5 mm high: CT2 and the socket ends sit under the ESP board's USB end, 11 mm up.
        for ref, label, x, gpio in DIN_JACKS:
            self.jack(ref, label, x, JACK_EDGE, 180, {"S": gpio, "T": "BIAS"},
                      (x - JACK_SILK, 0.3, min(x + JACK_SILK, din_notches()[0][0] - 0.3),
                       JACK_EDGE + JACK_BODY[1] - 0.1))
            self.text(label, x, 16.0 if label == "CT1" else 15.6, 1.0, layer=pcbnew.B_SilkS, bold=True)
        hx = DIN_HEAT_X
        if tht:
            self.resistor("R10", "47k", 32.5, 57.2, "HEAT_GPIO46", "3V3")
            self.capacitor("C1", "1uF", 32.5, 61.0, "HEAT_GPIO46", "GND")
            self.capacitor("C2", "10uF", 15.0, 18.5, "BIAS", "GND")          # these four sit between the sockets,
            self.resistor("R11", "10k", 12.4, 22.5, "3V3", "BIAS")           # under the ESP board
            self.resistor("R12", "10k", 12.4, 25.5, "BIAS", "GND")
            self.capacitor("C3", "100nF", 15.0, 29.5, "3V3", "GND")
            self.ref_inside(self.add("Package_DIP", "DIP-4_W7.62mm", "U1", "PC814", hx - 6.0, 60.5, 0,
                                     {"1": "HC_LED", "2": "HC_B", "3": "GND", "4": "HEAT_GPIO46"}))
            self.resistor("R9", "10k", hx - 7.0, 68.5, "HC_A", "HC_LED")
        else:
            self.resistor("R10", "47k", 33.0, 57.2, "HEAT_GPIO46", "3V3", lcsc="C17713")
            self.capacitor("C1", "1uF", 37.0, 57.2, "HEAT_GPIO46", "GND", lcsc="C28323")
            self.capacitor("C2", "10uF", 16.5, 18.5, "BIAS", "GND", lcsc="C15850")
            self.resistor("R11", "10k", 14.5, 22.5, "3V3", "BIAS", lcsc="C17414")
            self.resistor("R12", "10k", 18.5, 22.5, "BIAS", "GND", lcsc="C17414")
            self.capacitor("C3", "100nF", 16.5, 29.5, "3V3", "GND", lcsc="C49678")
            self.add("Package_SO", "SO-4_4.4x3.6mm_P2.54mm", "U1", "EL814S1(A)(TU)-V", hx - 4.0, 61.5, 0,
                     {"1": "HC_LED", "2": "HC_B", "3": "GND", "4": "HEAT_GPIO46"}, lcsc="C500388")
            self.resistor("R9", "10k", hx - 5.0, 68.5, "HC_A", "HC_LED", lcsc="C17414")
        # OLED, lid button and spare GPIOs: in the open middle, where the leads have the case's full height
        self.add("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J13", "OLED", 50.0, 40.0, rot=90,
                 nets={"1": "GND", "2": "3V3", "3": "SCL_GPIO8", "4": "SDA_GPIO7"}).Reference().SetVisible(False)
        self.header_labels("J13", "OLED", ("G", "V", "SCL", "SDA"))
        self.sensor_header(50.0, 30.0)          # above the OLED's (and the title on the back): left of the OLED module
        self.add("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "J14", "BTN", 50.0, 48.5, rot=90,
                 nets={"1": "BTN_GPIO47", "2": "GND"}).Reference().SetVisible(False)
        self.header_labels("J14", "BTN", ("47", "G"))
        self.add("Connector_PinHeader_2.54mm", "PinHeader_2x03_P2.54mm_Vertical", "J15", "SPARE", 66.0, 47.04, rot=90,
                 nets={"1": "3V3", "2": "GND", "3": "GPIO48", "4": "GPIO19", "5": "GPIO18", "6": "GPIO15"}).Reference().SetVisible(False)
        self.header_labels("J15", "", ("3V3", "GND", "48", "19", "18", "15"))
        for ref in ("J13", "J14", "J15", "J22"):       # Dupont leads are taller than the room under the ESP board
            fp = next(f for f in self.b.GetFootprints() if f.GetReference() == ref)
            for pad in fp.Pads():
                if pcbnew.ToMM(pad.GetPosition().x) < DIN_ESP_X0 + ESP_W + 2 + 1.27:
                    raise SystemExit(f"{ref} pad {pad.GetNumber()} is under (or too near) the ESP board")
        for k, n in ((3, "HEAT_GPIO46"), (1, "BTN_GPIO47"), (0, "GPIO48")):
            self.repin("J1", k, n)
        for k, n in ((14, "CT1_GPIO16"), (15, "CT2_GPIO17"), (4, "SCL_GPIO8"), (3, "SDA_GPIO7")):
            self.repin("J2", k, n)
        for name, side, cx, gpio in DIN_PORTS:
            row = "J1" if gpio in RESET_ROW else "J2"
            k = (RESET_ROW if row == "J1" else BOOT_ROW).index(gpio)
            self.repin(row, k, f"{name}_{gpio}")
        if ANALOG:
            # the module lies over x 98.3-115.3, y 27.4-54.4, with the inputs' parts under it; U2 is top right
            self.analog(DIN_AIN_PORTS,
                        {"top": (TERM_PITCH, TERM_IN, "back", 2.6, 3.4),
                         "bottom": (-TERM_PITCH, H - TERM_IN, "front", H - 2.8, -3.4)},
                        DIN_SIP, DIN_ADS, 180, (2.5, 0), (112.0, 41.0, 90, pcbnew.F_SilkS),
                        # the jumpers stand left of the module, in the open: they can be moved with it in place
                        {"J20": (95.5, 29.5, 0, (-2.9, 0), (0, -2.3)), "J21": (95.5, 41.5, 0, (-2.9, 0), (0, -2.3)),
                         "R13": (101.2, 27.5), "R14": (101.2, 40.5), "C6": (101.0, 24.3),
                         # the surge diodes: A1's and the 24 V's below P4's pull-up, A2's above its port (clear of the
                         # way down past the notch for the 24 V and A2's tracks)
                         "D1": (94.1, 20.0, 180, False, None if tht else (-6.4, 0)),
                         "D3": (94.1, 23.9, 180, False, None if tht else (-6.4, 0)),
                         "D2": (117.0, 63.0, 180, False, None if tht else (-6.4, 0)), **(
                            {"R15": (101.2, 30.5), "R17": (101.2, 33.5), "C4": (102.5, 36.5),
                             "R16": (101.2, 43.5), "R18": (101.2, 46.5), "C5": (102.5, 49.5),
                             "C7": (109.0, 24.3)} if tht else
                            {"R15": (101.0, 31.8), "C4": (105.0, 31.8), "R17": (101.0, 35.2),
                             "R16": (101.0, 44.8), "C5": (105.0, 44.8), "R18": (101.0, 48.2),
                             "C7": (105.0, 24.3)})})
        for i, (x, y) in enumerate(din_holes()):
            self.add("MountingHole", "MountingHole_3.2mm_M3", f"H{i + 1}", "M3", x, y).Reference().SetVisible(False)
        self.text("Boiler probe carrier, DIN rail  ESP32-P4-ETH  " + ("THT" if tht else "SMD") + "  v3  " + TERM_NAME + " mm", 62.0, 33.0,
                  1.2, layer=pcbnew.B_SilkS, bold=True)
        if ANALOG:
            self.text("analog", 62.0, 35.6, 1.2, layer=pcbnew.B_SilkS, bold=True)
        self.text("USB", DIN_ESP_X0 + ESP_W / 2, 34.0, 0.9)
        self.text("RJ45", DIN_ESP_X0 + ESP_W / 2, 68.5, 0.9)

    def build_box(self):
        tht = self.variant == "tht"
        # ESP32-P4-ETH sockets: pad 1 at k = 0 (RJ45 end), pads along +x
        for ref, row, y in (("J1", RESET_ROW, ROW_RESET), ("J2", BOOT_ROW, ROW_BOOT)):
            self.add("Connector_PinSocket_2.54mm", "PinSocket_1x20_P2.54mm_Vertical", ref, "ESP32-P4-ETH",
                     PIN0_X, y, rot=90, nets={str(k + 1): n for k, n in enumerate(row)})
        # check the socket runs the right way
        j1 = next(f for f in self.b.GetFootprints() if f.GetReference() == "J1")
        p2 = next(p for p in j1.Pads() if p.GetNumber() == "2")
        if abs(pcbnew.ToMM(p2.GetPosition().x) - (PIN0_X + 2.54)) > 0.01:
            raise SystemExit("socket orientation is wrong")
        # probe ports and their pull-ups
        for i, (name, side, cx, gpio) in enumerate(PORTS):
            n = f"{name}_{gpio}"
            if side == "front":
                self.terminal(f"J{3 + i}", name, cx - TERM_PITCH, H - TERM_IN, "front", {"1": "GND", "2": n, "3": "3V3"})
                ry = 44.5
            else:
                self.terminal(f"J{3 + i}", name, cx + TERM_PITCH, TERM_IN, "back", {"1": "GND", "2": n, "3": "3V3"})
                ry = 15.5
            if ANALOG and name == "P8":         # A2's jumper is where P8's pull-up was: it goes under the ESP board
                if tht:
                    self.resistor("R8", "4.7k", 38.0, 35.0, n, "3V3", rot=90)
                else:
                    self.resistor("R8", "4.7k", 64.0, 35.8, n, "3V3", lcsc="C17673")
            elif tht:   # the back row sits 1.6 mm further left, clear of the CT1 jack
                self.resistor(f"R{1 + i}", "4.7k", cx - (5.08 if side == "front" else 6.7), ry, n, "3V3")
            else:
                r = self.resistor(f"R{1 + i}", "4.7k", cx - 1.0, ry, n, "3V3", lcsc="C17673")
                if side == "back":              # its name below it, clear of the pin letters above
                    r.Reference().SetPosition(pt(cx, ry + 1.7))
            ty = 57.2 if side == "front" else 2.6
            self.text(f"{name}  {gpio}", cx, ty, 1.2)
            self.pin_labels(f"J{3 + i}", ("G", "D", "V"), 0, -3.4 if side == "front" else 3.4)
        # heat call (24 VAC, isolated): J11 pins 1 and 3, PC814 (AC input). The circuit sits between the ESP sockets,
        # R10, the pull-up, is 47k: R9 gives the LEDs about 2 mA on average, and a PC814 of the lowest rank passes
        # as little as 20% of that, which could not pull 10k (0.33 mA) low with any margin; 47k needs 0.07 mA.
        # under the ESP board (11 mm above: room for low parts).
        # a 5.08 mm HEAT block sits 0.5 mm further out (its face 1.1 mm past the edge), clear of P4's block
        self.terminal("J11", "HEAT", W - TERM_IN + (BOX_HEAT_OUT_508 if TERM_NAME == "5.08" else 0), BOX_HEAT_Y + TERM_PITCH,
                      "right", {"1": "HC_A", "3": "HC_B"})
        self.pin_labels("J11", ("AC", "", "AC"), -3.0, 0, pcbnew.B_SilkS, 0.8)    # 24 VAC, on the outer pins
        if ANALOG and tht:                      # C7 is where the label was
            self.text("HEAT", W - 4.0, 58.9, 0.9)
        else:
            self.text("HEAT", W - 4.0, 41.0, 0.9)
        # pump current clamps: two 3.5 mm jacks on the right edge, their collars past the edge. The SCT-013's plug
        # uses tip and sleeve only: sleeve to the ADC input, tip to BIAS (OpenEnergyMonitor's convention); ring and
        # the PJ-307's two switch contacts are not connected.
        for ref, label, y, gpio in BOX_JACKS:
            self.jack(ref, label, W - JACK_EDGE, y, 90, {"S": gpio, "T": "BIAS"},
                      (W - JACK_EDGE - JACK_BODY[1] + 0.1, y - JACK_SILK, W - 0.3, y + JACK_SILK))
            if ANALOG:                          # beside its jack, below A1's jumper (CT2: by its jack's back)
                self.text(label, 101.9, 26.9 if label == "CT1" else 28.6, 1.0, bold=True)
            else:
                self.text(label, 81.5, y, 1.0, bold=True)
        if tht:
            self.resistor("R10", "47k", 44.5, 25.0, "HEAT_GPIO46", "3V3")
            self.capacitor("C1", "1uF", 44.5, 28.5, "HEAT_GPIO46", "GND")
            self.capacitor("C2", "10uF", 52.5, 28.5, "BIAS", "GND")
            self.resistor("R11", "10k", 44.5, 32.0, "3V3", "BIAS")
            self.resistor("R12", "10k", 44.5, 35.5, "BIAS", "GND")
            self.ref_inside(self.add("Package_DIP", "DIP-4_W7.62mm", "U1", "PC814", 61.0, 27.0, 0,
                                     {"1": "HC_LED", "2": "HC_B", "3": "GND", "4": "HEAT_GPIO46"}))
            self.resistor("R9", "10k", 58.5, 34.5, "HC_A", "HC_LED")
            self.capacitor("C3", "100nF", 72.0, 27.0, "3V3", "GND", rot=-90)
        else:
            self.resistor("R10", "47k", 45.0, 25.5, "HEAT_GPIO46", "3V3", lcsc="C17713")
            self.capacitor("C1", "1uF", 49.0, 25.5, "HEAT_GPIO46", "GND", lcsc="C28323")
            self.capacitor("C2", "10uF", 53.0, 25.5, "BIAS", "GND", lcsc="C15850")
            self.resistor("R11", "10k", 45.0, 31.0, "3V3", "BIAS", lcsc="C17414")
            self.resistor("R12", "10k", 49.0, 31.0, "BIAS", "GND", lcsc="C17414")
            self.add("Package_SO", "SO-4_4.4x3.6mm_P2.54mm", "U1", "EL814S1(A)(TU)-V", 60.0, 28.0, 0,
                     {"1": "HC_LED", "2": "HC_B", "3": "GND", "4": "HEAT_GPIO46"}, lcsc="C500388")
            self.resistor("R9", "10k", 58.0, 34.5, "HC_A", "HC_LED", lcsc="C17414")
            self.capacitor("C3", "100nF", 72.0, 30.0, "3V3", "GND", lcsc="C49678")
        # OLED (SSD1306 module order GND VCC SCL SDA), lid button, spare GPIOs: beside the ESP board, clear of the
        # RESET/BOOT paperclip paths at x = 16.1
        self.add("Connector_PinHeader_2.54mm", "PinHeader_1x04_P2.54mm_Vertical", "J13", "OLED", 5.0, 10.5, rot=90,
                 nets={"1": "GND", "2": "3V3", "3": "SCL_GPIO8", "4": "SDA_GPIO7"}).Reference().SetVisible(False)
        self.header_labels("J13", "OLED", ("G", "V", "SCL", "SDA"))
        self.sensor_header(5.0, 16.0)           # below the OLED's
        self.add("Connector_PinHeader_2.54mm", "PinHeader_1x02_P2.54mm_Vertical", "J14", "BTN", 10.5, 53.0, rot=90,
                 nets={"1": "BTN_GPIO47", "2": "GND"}).Reference().SetVisible(False)
        self.header_labels("J14", "BTN", ("47", "G"))
        self.add("Connector_PinHeader_2.54mm", "PinHeader_2x03_P2.54mm_Vertical", "J15", "SPARE", 2.5, 48.04, rot=90,
                 nets={"1": "3V3", "2": "GND", "3": "GPIO48", "4": "GPIO19", "5": "GPIO18", "6": "GPIO15"}).Reference().SetVisible(False)
        # rotated, the header's odd pins (1 = 3V3, square) are the lower row and its even pins the upper row
        self.header_labels("J15", "", ("3V3", "GND", "48", "19", "18", "15"))
        # the headers take Dupont leads, taller than the 11 mm under the ESP board: keep them 2 mm clear of its outline
        for ref in ("J13", "J14", "J15", "J22"):
            fp = next(f for f in self.b.GetFootprints() if f.GetReference() == ref)
            for pad in fp.Pads():
                py = pcbnew.ToMM(pad.GetPosition().y)
                if ESP_Y0 - 2 - 1.27 < py < ESP_Y0 + ESP_W + 2 + 1.27:
                    raise SystemExit(f"{ref} pad {pad.GetNumber()} at y={py:.2f} is under (or too near) the ESP board")
        # socket-side nets that go to the extras
        for k, n in ((3, "HEAT_GPIO46"), (1, "BTN_GPIO47"), (0, "GPIO48")):
            self.repin("J1", k, n)
        for k, n in ((14, "CT1_GPIO16"), (15, "CT2_GPIO17"), (4, "SCL_GPIO8"), (3, "SDA_GPIO7")):
            self.repin("J2", k, n)
        for name, side, cx, gpio in PORTS:
            row = "J1" if gpio in RESET_ROW else "J2"
            k = (RESET_ROW if row == "J1" else BOOT_ROW).index(gpio)
            self.repin(row, k, f"{name}_{gpio}")
        # mounting holes (M3) in the corners left free
        if ANALOG:
            # the module lies over x 78.4-105.4, y 15.3-32.3 (and the jacks' backs), the inputs' parts under it; U2
            # and its capacitors are in front of it
            self.analog(AIN_PORTS,
                        {"front": (-TERM_PITCH, H - TERM_IN, "front", 57.2, -3.2),     # A1's letters: clear of D1 and D3
                         "back": (TERM_PITCH, TERM_IN, "back", 2.6, 3.4)},
                        BOX_SIP, BOX_ADS, 90, (0, 2.0), (92.0, 33.3, 0, pcbnew.B_SilkS),
                        # under the module: two columns of parts, A2's jumper at the back left and A1's on the right
                        {"J21": (80.65, 16.9, 90, (0, -2.1), (-2.2, 0)), "J20": (101.9, 18.0, 0, None, (2.6, 2.54)),
                         "R14": (90.45, 15.5), "R13": (80.65, 23.2), **(
                            # the surge diodes: A1's and the 24 V's (on end) by A1's pins, A2's left of the module
                            {"D1": (95.3, 44.55, 180), "D3": (102.3, 44.55, 180, True, (2.3, 0)), "D2": (76.1, 19.5, -90),
                             "R16": (90.45, 18.5), "R18": (90.45, 21.5), "R15": (90.45, 24.5), "R17": (90.45, 27.5),
                             "C5": (81.9, 20.2), "C4": (81.9, 26.2),
                             "C6": (81.5, 41.0, 90), "C7": (107.0, 40.6)} if tht else
                            # A2's under the module, A1's and the 24 V's in a column left of it
                            {"D2": (98.3, 18.6, -90, False, (0, 6.4)), "D3": (76.6, 25.0, -90, False, (0, -2.4)),
                             "D1": (76.6, 33.6, -90, False, (0, -2.4)),
                             "R16": (90.5, 18.5), "R18": (90.5, 21.5), "R15": (90.5, 24.5), "R17": (90.5, 27.5),
                             "C5": (81.5, 20.2), "C4": (81.5, 26.2),
                             "C6": (88.0, 45.3), "C7": (92.0, 45.3)})}, smd_ref=(4.3, 0))
        for i, (x, y) in enumerate(box_holes()):
            self.add("MountingHole", "MountingHole_3.2mm_M3", f"H{i + 1}", "M3", x, y).Reference().SetVisible(False)
        self.text("Boiler probe carrier  ESP32-P4-ETH  " + ("THT" if tht else "SMD") + "  v3  " + TERM_NAME + " mm"
                  + ("  analog" if ANALOG else ""), 52.0, 57.0, 1.2,
                  layer=pcbnew.B_SilkS, bold=True)
        self.text("RESET >", 16.1, 41.8, 0.8)
        self.text("< BOOT", 16.1, 18.2, 0.8)

    def repin(self, ref, k, net):
        fp = next(f for f in self.b.GetFootprints() if f.GetReference() == ref)
        next(p for p in fp.Pads() if p.GetNumber() == str(k + 1)).SetNet(self.net(net))


def finish(path_in, ses, path_out, layout="box", analog=False):
    use_analog(analog)
    use_layout(layout)
    b = pcbnew.LoadBoard(path_in)
    if not pcbnew.ImportSpecctraSES(b, ses):
        raise SystemExit("SES import failed")
    gnd = b.FindNet("GND")
    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        z = pcbnew.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(gnd)
        ol = z.Outline()
        ol.NewOutline()
        for x, y in ((0.5, 0.5), (W - 0.5, 0.5), (W - 0.5, H - 0.5), (0.5, H - 0.5)):
            ol.Append(MM(x), MM(y))
        z.SetLocalClearance(MM(0.3))
        z.SetMinThickness(MM(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(MM(0.4))
        z.SetThermalReliefSpokeWidth(MM(0.5))
        b.Add(z)
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())
    b.Save(path_out)


def clean(path_in, path_out):
    """Take off the short stubs Freerouting now and then leaves ending in mid-air (nothing hangs on them). Its own
    step, in its own process: removing things from a board upsets KiCad's Python for whatever comes after."""
    b = pcbnew.LoadBoard(path_in)
    b.BuildConnectivity()
    conn = b.GetConnectivity()
    stubs = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_TRACE_T and conn.TestTrackEndpointDangling(t, False)]
    for t in stubs:
        b.Remove(t)
    pcbnew.SaveBoard(path_out, b)
    print("removed", len(stubs), "dangling track ends")


if __name__ == "__main__":
    if sys.argv[1] == "place":
        use_analog("ain" in sys.argv[6:])
        use_terminals(sys.argv[5] if len(sys.argv) > 5 else "3.81")
        brd = Board(sys.argv[2], sys.argv[4] if len(sys.argv) > 4 else "box")
        brd.build()
        brd.b.Save(sys.argv[3])
        with open(os.path.splitext(sys.argv[3])[0] + "-bom-raw.csv", "w", newline="") as f:
            csv.writer(f).writerows([("ref", "value", "footprint", "lcsc")] + brd.bom)
        if not pcbnew.ExportSpecctraDSN(brd.b, os.path.splitext(sys.argv[3])[0] + ".dsn"):
            raise SystemExit("DSN export failed")
        print("placed", len(brd.b.GetFootprints()), "footprints,", len(brd.nets), "nets")
    elif sys.argv[1] == "clean":
        clean(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == "finish":
        finish(sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5] if len(sys.argv) > 5 else "box", "ain" in sys.argv[6:])
