"""Writes fab/<variant>/README.md for each carrier board: which part goes in which spot, a shopping list, and the parts
that go with the board but are not soldered to it; and fab/<variant>/SOLDER.md: only a table of each reference and
its value, to print and keep beside the board while soldering. The spots come from the finished board file
(fab/<variant>/carrier-<variant>.kicad_pcb, a text file: no KiCad needed), the JLCPCB assembly list from the SMD
boards' carrier-<variant>-jlc-bom.csv. What each spot is for comes from the table below, taken from README.md; a
reference or footprint that table does not know stops the script, so a change to the board can't leave a blank row.

  python3 parts_readme.py                 # all 16 variants
  python3 parts_readme.py tht din-smd-ain # just these
  python3 parts_readme.py --check         # write nothing; exit 1 and name the folders whose README is out of date"""
import csv
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
VARIANTS = [f"{lay}{parts}{ain}{term}" for ain in ("", "-ain") for term in ("", "-508")
            for lay in ("", "din-") for parts in ("tht", "smd")]
VARIANTS.sort(key=lambda v: ("-ain" in v, "-508" in v, "din-" in v, "smd" in v))
PORTS = {"P1": "GPIO33", "P2": "GPIO27", "P3": "GPIO23", "P4": "GPIO21",
         "P5": "GPIO32", "P6": "GPIO26", "P7": "GPIO22", "P8": "GPIO20"}     # build_board.py PORTS (a test checks)
SIZES = {("box", False): "100 × 60 mm", ("box", True): "118 × 60 mm", ("din", False): "111.5 × 88 mm",
         ("din", True): "127.5 × 88 mm"}
GROUPS = ["ESP board sockets", "Probe ports P1 to P8", "Call for heat", "Pump current clamps", "Display and button",
          "Sensor header", "Spare header", "Analog inputs", "Surge protection", "24 V supply", "Mounting holes"]


def natural(ref):
    return [int(s) if s.isdigit() else s for s in re.split(r"(\d+)", ref)]


def spots():
    """ref -> (group, what it is for, sort key); the knowledge that is not in the board file."""
    t = {"J1": ("ESP board sockets", "Socket row on the RESET side of the ESP32-P4-ETH"),
         "J2": ("ESP board sockets", "Socket row on the BOOT side of the ESP32-P4-ETH"),
         "C3": ("ESP board sockets", "3.3 V decoupling"),
         "J11": ("Call for heat", "HEAT: the thermostat's 24 VAC call for heat, on the outer two pins"),
         "U1": ("Call for heat", "Optocoupler that isolates the 24 VAC call for heat from the board"),
         "R9": ("Call for heat", "Limits U1's LED current to about 3 mA at the peak"),
         "R10": ("Call for heat", "Pull-up on GPIO46, which reads low while the call is on"),
         "C1": ("Call for heat", "Holds GPIO46 low through the zero crossings (smooths the 120 Hz ripple)"),
         "J12": ("Pump current clamps", "CT1 jack (GPIO16), for an SCT-013 clamp"),
         "J16": ("Pump current clamps", "CT2 jack (GPIO17), for an SCT-013 clamp"),
         "R11": ("Pump current clamps", "Bias divider for the clamps, 3.3 V side"),
         "R12": ("Pump current clamps", "Bias divider for the clamps, GND side"),
         "C2": ("Pump current clamps", "Bias capacitor on the divider's midpoint (BIAS, half of 3.3 V)"),
         "J13": ("Display and button", "OLED: GND, VCC, SCL (GPIO8), SDA (GPIO7)"),
         "J14": ("Display and button", "BTN: GPIO47 and GND, for the push button on the lid"),
         "J22": ("Sensor header", "SENS: the OLED's four pins on the same I²C bus, for a sensor lead outside the case"),
         "J15": ("Spare header", "SPARE: 3V3, GND, GPIO48, GPIO19, GPIO18, GPIO15"),
         "J19": ("Analog inputs", "Socket for the ADS1115 module (address 0x48, on the OLED's I²C bus)"),
         "U2": ("24 V supply", "5 V to 24 V isolated DC-DC module, from the ESP board's 5 V (header pin 40)"),
         "C6": ("24 V supply", "U2's input capacitor"), "C7": ("24 V supply", "U2's output capacitor"),
         "D1": ("Surge protection", "TVS diode to GND on A1's IN"),
         "D2": ("Surge protection", "TVS diode to GND on A2's IN"),
         "D3": ("Surge protection", "TVS diode to GND on the 24 V at the ports")}
    sort = {}
    for i, (name, gpio) in enumerate(PORTS.items(), 1):
        t[f"J{2 + i}"] = ("Probe ports P1 to P8", f"{name} probe port, {gpio}: G, D, V")
        t[f"R{i}"] = ("Probe ports P1 to P8", f"Pull-up for {name}")
        sort[f"J{2 + i}"], sort[f"R{i}"] = (i, 0), (i, 1)
    for i, name in enumerate(("A1", "A2")):
        t[f"J{17 + i}"] = ("Analog inputs", f"{name} analog port: G, IN, 24")
        t[f"J{20 + i}"] = ("Analog inputs",
                           f"Range jumper for {name}: cap on 1-2 for mA, 2-3 for 10V, none for 0-3.3 V")
        t[f"R{13 + i}"] = ("Analog inputs", f"150 Ω shunt for {name}, used on the mA setting")
        t[f"R{15 + i}"] = ("Analog inputs", f"Series resistor from {name} to the ADS1115")
        t[f"R{17 + i}"] = ("Analog inputs", f"Divider resistor for {name}, used on the 10V setting")
        t[f"C{4 + i}"] = ("Analog inputs", f"Input filter for {name}")
    for i in range(1, 6):
        t[f"H{i}"] = ("Mounting holes", "M3 mounting hole for the enclosure's standoff")
    order = "JUDRCH"                                        # connectors first, then the parts around them
    return {r: (g, what, sort.get(r, (order.index(r[0]), int(r[1:])))) for r, (g, what) in t.items()}


SPOTS = spots()
VOLTS = {"C1": "≥ 16 V", "C2": "≥ 10 V", "C6": "≥ 10 V", "C7": "50 V"}      # README: capacitor ratings
BLOCK = {"3.81": "3-pin 3.81 mm pluggable header, horizontal (15EDG-3.81 or Phoenix MC 1,5/3-G-3.81 or compatible) "
                 "with its plug (MC 1,5/3-ST-3,81 or compatible)",
         "5.08": "3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such "
                 "as MSTBA are wider than the port spacing) with its plug"}


def value(v):
    """'4.7k' -> '4.7 kΩ', '150R 0.1%' -> '150 Ω, 0.1 %', '10uF' -> '10 µF'."""
    m = re.fullmatch(r"([\d.]+)([kR]?)(?: ([\d.]+)%)?", v)
    if m:
        return f"{m[1]} {m[2].replace('R', '')}Ω" + (f", {m[3]} %" if m[3] else "")
    m = re.fullmatch(r"([\d.]+)([un])F", v)
    return f"{m[1]} {'µ' if m[2] == 'u' else 'n'}F" if m else v


def part(ref, val, fp):
    """The buyable description of what goes in this spot, from its value and footprint name."""
    pitch = (re.search(r"_P([\d.]+)mm", fp) or [0, ""])[1]
    if fp.startswith("PhoenixContact_MC_") or fp.startswith("PhoenixContact_MSTBA_"):
        return BLOCK["3.81" if "MC_" in fp else "5.08"]
    if fp == "PinSocket_1x20_P2.54mm_Vertical":
        return "1×20 female pin header, 2.54 mm, 8.5 mm tall"
    if fp == "PinSocket_1x10_P2.54mm_Vertical":
        return "1×10 female pin header (socket), 2.54 mm"
    if m := re.fullmatch(r"PinHeader_(\d)x0?(\d)_P2.54mm_Vertical", fp):
        cap = ", with a 2.54 mm jumper cap" if ref in ("J20", "J21") else ""
        return f"{m[1]}×{m[2]} male pin header, 2.54 mm{cap}"
    if fp.startswith("Jack_3.5mm_CUI_SJ1-3525N"):
        return ("3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3524N / "
                "SJ1-3525N (PJ-320 and PJ-313 do not fit)")
    if fp.startswith("R_Axial_DIN0207"):
        legs = f"holes {pitch} mm apart" + (", bend the legs to 7.62 mm" if pitch == "7.62" else "")
        return f"{value(val)} resistor, ¼ W, axial (6.3 mm body), {legs}"
    if fp == "R_0805_2012Metric":
        return f"{value(val)} resistor, 0805"
    if fp.startswith("C_Disc_D5.0mm"):
        return f"{value(val)} ceramic capacitor, 5 mm lead spacing" + (f", {VOLTS[ref]}" if ref in VOLTS else "")
    if fp == "C_0805_2012Metric":
        return f"{value(val)} capacitor, 0805" + (f", {VOLTS[ref]}" if ref in VOLTS else "")
    if fp == "DIP-4_W7.62mm" and val == "PC814":
        return "PC814 AC-input optocoupler, DIP-4 (EL814 works too; not a PC817); a DIP-4 socket is optional"
    if fp == "SO-4_4.4x3.6mm_P2.54mm" and val == "EL814S1(A)(TU)-V":
        return "EL814S1(A)(TU)-V AC-input optocoupler, SOP-4 (\"A\" rank)"
    if fp.startswith("D_DO-41") and val == "P4KE33A":
        return ("P4KE33A TVS diode (400 W, one-way), DO-41, " + ("standing on end, 3.81 mm, one leg bent back down"
                if "Vertical" in fp else "holes 7.62 mm apart") + "; band (cathode) as printed")
    if fp == "D_SMA" and val == "SMAJ28A":
        return "SMAJ28A TVS diode (400 W, one-way), SMA; band (cathode) as printed"
    if fp == "carrier:DCDC_SIP_B0524S-2WR3" and val == "B0524S-2WR3":
        return ("Mornsun B0524S-2WR3 (5 V to 24 V, 2 W SIP), or an equivalent with the same pinout (pins 1 Vin, 2 GND, "
                "4 0V, 6 +Vo on the 2.54 mm grid); check the pinout against the footprint before soldering")
    if fp == "MountingHole_3.2mm_M3":
        return "none: a bare 3.2 mm hole"
    raise SystemExit(f"{ref}: no part description for value {val!r}, footprint {fp!r}: add it to parts_readme.py")


def short(ref, val, fp):
    """The few words that say what to pick up for this spot: its value, or the connector's kind and label."""
    fp = fp.split(":")[-1]
    if fp.startswith("PhoenixContact_"):
        return f"{val}: 3-pin {'3.81' if 'MC_' in fp else '5.08'} mm block"
    if m := re.fullmatch(r"PinSocket_1x(\d+)_P2.54mm_Vertical", fp):
        return f"1×{m[1]} socket ({'ADS1115 module' if ref == 'J19' else 'ESP board'})"
    if m := re.fullmatch(r"PinHeader_(\d)x0?(\d)_P2.54mm_Vertical", fp):
        return f"{val}: {m[1]}×{m[2]} pin header" + (" + jumper cap" if ref in ("J20", "J21") else "")
    if fp.startswith("Jack_3.5mm"):
        return f"{val}: 3.5 mm jack"
    if ref[0] == "R":
        return value(val)
    if ref[0] == "C":
        return value(val) + (f", {VOLTS[ref]}" if ref in VOLTS else "")
    if ref[0] == "D":
        return f"{val} TVS diode, band as printed"
    if ref[0] == "U":
        return f"{val} {'optocoupler' if ref == 'U1' else 'DC-DC module'}"
    raise SystemExit(f"{ref}: no short name for value {val!r}, footprint {fp!r}: add it to parts_readme.py")


def solder(v):
    """SOLDER.md: reference -> value, resistors first, in number order. Mounting holes are left out."""
    fab = HERE / "fab" / v
    assembled = jlc(fab / f"carrier-{v}-jlc-bom.csv") if "smd" in v else {}
    fps = sorted((f for f in footprints(fab / f"carrier-{v}.kicad_pcb") if not f[0].startswith("H")),
                 key=lambda f: ("RCDUJ".index(f[0][0]), int(f[0][1:])))
    L = [f"# Carrier board `{v}`: soldering list", ""]
    for title, mine in (("", [f for f in fps if f[0] not in assembled]),
                        ("Already fitted by JLCPCB", [f for f in fps if f[0] in assembled])):
        if mine:
            L += ([f"## {title}", ""] if title else []) + ["| Ref | Value |", "| --- | --- |"]
            L += [f"| {ref} | {short(ref, val, fp)}{' (on the back)' if side == 'B.Cu' else ''} |"
                  for ref, val, fp, side in mine] + [""]
    return "\n".join(L)


def footprints(path):
    """[(ref, value, footprint name, side)] of the board file."""
    text = path.read_text(encoding="utf-8")
    starts = [m.start() for m in re.finditer(r'\n\t\(footprint "', text)] + [len(text)]
    out = []
    for a, b in zip(starts, starts[1:]):
        seg = text[a:b]
        name = re.match(r'\n\t\(footprint "([^"]+)"', seg)[1]
        prop = lambda k: re.search(rf'\(property "{k}" "([^"]*)"', seg)[1]
        out.append((prop("Reference"), prop("Value"), name, re.search(r'\(layer "([^"]+)"\)', seg)[1]))
    return out


def jlc(path):
    """ref -> (value, footprint, LCSC number) of the parts the factory places."""
    out = {}
    for r in csv.DictReader(path.open(encoding="utf-8", newline="")):
        for ref in r["Designator"].split(","):
            out[ref] = (r["Comment"], r["Footprint"], r["LCSC Part #"])
    return out


def refs_text(refs):
    """['R1', 'R2', 'R3', 'R15'] -> 'R1–R3, R15': runs of three or more as a range."""
    refs = sorted(refs, key=natural)
    out, i = [], 0
    while i < len(refs):
        j = i
        while j + 1 < len(refs) and refs[j + 1][0] == refs[i][0] and int(refs[j + 1][1:]) == int(refs[j][1:]) + 1:
            j += 1
        out += [f"{refs[i]}–{refs[j]}"] if j - i >= 2 else refs[i:j + 1]
        i = j + 1
    return ", ".join(out)


def build(v):
    lay, parts, ain, mm = ("din" if v.startswith("din-") else "box"), ("smd" if "smd" in v else "tht"), "-ain" in v, \
        "5.08" if v.endswith("-508") else "3.81"
    fab = HERE / "fab" / v
    fps = footprints(fab / f"carrier-{v}.kicad_pcb")
    assembled = jlc(fab / f"carrier-{v}-jlc-bom.csv") if parts == "smd" else {}
    rows = {}
    for ref, val, fp, side in fps:
        if ref not in SPOTS:
            raise SystemExit(f"{v}: {ref} (value {val!r}, footprint {fp!r}) has no description in parts_readme.py")
        what = part(ref, val, fp) + (" Mounted on the back." if side == "B.Cu" else "")
        who = ""
        if parts == "smd":
            if ref in assembled:
                if assembled[ref][:2] != (val, fp.split(":")[-1]):
                    raise SystemExit(f"{v}: {ref} is {val} {fp} on the board, {assembled[ref][:2]} in the JLCPCB BOM")
                who = f"JLCPCB, LCSC {assembled[ref][2]}"
            else:
                who = "nothing to fit" if ref.startswith("H") else "by hand"
        rows[ref] = (what, who, val, fp)
    missing = set(assembled) - set(rows)
    if missing:
        raise SystemExit(f"{v}: in the JLCPCB BOM but not on the board: {sorted(missing, key=natural)}")
    blocks = [r for r, (w, *_x) in rows.items() if w.startswith(("3-pin 3.81", "3-pin 5.08"))]
    L = [f"# Carrier board `{v}`: what goes where", ""]
    size = SIZES[lay, ain]
    L.append(f"This is the {'DIN-rail' if lay == 'din' else 'box'} board ({size}) with "
             + ("through-hole parts, all soldered by hand" if parts == "tht" else
                "surface-mount parts that JLCPCB assembles (the \"Fitted by\" column says which) and through-hole "
                "parts you solder by hand")
             + f", {mm} mm terminal blocks and "
             + ("the analog option (two analog inputs, an ADS1115 socket and a 24 V supply)."
                if ain else "no analog option.")
             + " The circuit and the pinout are in the [carrier README](../../README.md)"
             + (", and the analog option in its [Analog option](../../README.md#analog-option--ain-boards) section."
                if ain else "."))
    L += ["", "![Top side](render-top.png)", "", "![Bottom side](render-bottom.png)", "", "## Part for each spot", ""]
    cols = ["Ref", "Used for", "Part to fit"] + (["Fitted by"] if parts == "smd" else [])
    for g in GROUPS:
        mine = sorted((r for r in rows if SPOTS[r][0] == g), key=lambda r: SPOTS[r][2])
        if mine:
            L += [f"### {g}", "", "| " + " | ".join(cols) + " |", "|" + " --- |" * len(cols)]
            L += [f"| {r} | {SPOTS[r][1]} | {rows[r][0]} |" + (f" {rows[r][1]} |" if parts == "smd" else "")
                  for r in mine]
            L.append("")
    L += ["## Shopping list", ""]
    for who in (["JLCPCB assembles", "Solder by hand"] if parts == "smd" else [""]):
        groups = {}
        for r, (what, w, val, fp) in rows.items():
            if SPOTS[r][0] != "Mounting holes" and (not who or (who == "JLCPCB assembles") == w.startswith("JLCPCB")):
                groups.setdefault((what, w), []).append(r)
        if who:
            L += [f"**{who}:**", ""]
        for (what, w), refs in sorted(groups.items(), key=lambda kv: SPOTS[min(kv[1], key=lambda r: SPOTS[r][2])][2]):
            lcsc = f" ({w.split(', ')[1]})" if w.startswith("JLCPCB") else ""
            L.append(f"- {what} ×{len(refs)}: {refs_text(refs)}{lcsc}")
        L.append("")
    if parts == "smd":
        slow = sorted({a[2] for a in assembled.values()} & {"C15850", "C28323", "C500388"})
        if slow:
            L += [f"LCSC {', '.join(slow)} were not confirmed as JLCPCB basic parts and may add an extended-part fee.",
                  ""]
    n_holes = sum(1 for r in rows if r.startswith("H"))
    nb = len(blocks)
    L += ["## Parts that go with the board but are not soldered spots", "",
          "| Qty | Part | For |", "| --- | --- | --- |",
          "| 1 | Waveshare ESP32-P4-ETH with its PoE module (B) | The board itself; it plugs into J1 and J2. If it "
          "came without headers, solder 2 × 1×20 male headers to it, pins pointing down |",
          f"| {nb} | " + ("Matching 3.81 mm screw plugs (Phoenix MC 1,5/3-ST-3,81 or compatible)" if mm == "3.81" else
                          "Matching 5.08 mm screw plugs") + " | Plugs for the pluggable headers (one for each port) |"]
    if ain:
        L += ["| 1 | ADS1115 module, purple, 27 × 17 mm, with its straight pin header soldered on the underside | "
              "Plugs into J19 (check its pin order: VDD GND SCL SDA ADDR ALRT A0 A1 A2 A3) |",
              "| 2 | 2.54 mm jumper caps | One on J20 and one on J21; set them before connecting a sensor |"]
    L += ["| 1 | 0.96\" SSD1306 I²C OLED module, 4 pins (GND VCC SCL SDA) | Display; a 4-wire female-female Dupont "
          "lead (about 15 cm) joins it to J13 |",
          "| 1 | 12 mm panel-mount momentary push button, normally open | WAKE, in the top; a 2-wire lead with a 2-pin "
          "female Dupont housing joins it to J14 |",
          "| 0 to 2 | SCT-013 current clamps, 1 V output | Plug straight into J12 (CT1) and J16 (CT2) |",
          "| 3 to 8 | DS18B20 waterproof probes, silicone cable | One per probe port (G, D, V) |"]
    if lay == "box":
        L += [f"| {n_holes} | M3 × 6 self-tapping screws | Carrier onto the enclosure's standoffs |",
              "| 4 | M3 × 12 self-tapping screws | Joining base and cover |",
              "| 4 | M2 × 4 self-tapping screws | OLED onto its posts |",
              "| 2 | 4 mm (#8) screws | The enclosure's mounting tabs |"]
    L += ["", "## Spots you can leave empty", ""]
    notes = ["U1, R9, R10 and C1 are only for the call-for-heat input. Leave them and the HEAT block J11 empty if "
             "you do not use it; the call for heat is then not read. U1 must be an AC-input optocoupler (PC814 or EL814), "
             "not a PC817.",
             "R11, R12 and C2 (the clamps' bias) and the jacks J12 and J16 are only for the SCT-013 clamps. Without "
             "them the pump current inputs do not work.",
             "J22 (SENS) is for a temperature and humidity sensor lead outside the case. The firmware has no support "
             "for it yet.", "J15 (SPARE) is optional: it only brings out spare GPIOs.",
             "A probe port you do not use can stay empty, with or without its header and pull-up resistor: each port is "
             "its own bus, so the other ports are not affected."]
    if ain:
        notes += ["The surge diodes D1 to D3 are protection only. The board works the same with any of them left out, "
                  "without that protection.",
                  "The analog inputs, J19 and the 24 V supply U2 (with C6 and C7) are only needed if you connect "
                  "analog sensors. Without the ADS1115 module in J19 nothing reads them.",
                  "The range jumpers J20 and J21 are " + (
                      "under the ADS1115 module; pull the module out of J19 to move them." if lay == "box" else
                      "left of the ADS1115 module and can be moved with it in place.")]
    L += [f"- {n}" for n in notes] + ["", "---", "",
          "This file is generated by `esphome/carrier/parts_readme.py` from the board file"
          + (" and the JLCPCB BOM" if parts == "smd" else "") + ". Do not edit it by hand."]
    return "\n".join(L) + "\n"


def main(argv):
    check = "--check" in argv
    names = [a for a in argv if a != "--check"] or VARIANTS
    bad = [n for n in names if n not in VARIANTS]
    if bad:
        raise SystemExit(f"unknown variant: {bad}")
    stale = []
    for v in names:
        for name, new in (("README.md", build(v)), ("SOLDER.md", solder(v))):
            out = HERE / "fab" / v / name
            if check:
                if (not out.exists() or out.read_text(encoding="utf-8") != new) and v not in stale:
                    stale.append(v)
            else:
                out.write_text(new, encoding="utf-8")
                print(f"{v}: {name}")
    if stale:
        print(f"out of date (run python3 parts_readme.py): {' '.join(stale)}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
