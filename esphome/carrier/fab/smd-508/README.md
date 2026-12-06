# Carrier board `smd-508`: what goes where

This is the box board (100 × 60 mm) with surface-mount parts that JLCPCB assembles (the "Fitted by" column says which) and through-hole parts you solder by hand, 5.08 mm terminal blocks and no analog option. The circuit and the pinout are in the [carrier README](../../README.md).

![Top side](render-top.png)

![Bottom side](render-bottom.png)

## Part for each spot

### ESP board sockets

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J1 | Socket row on the RESET side of the ESP32-P4-ETH | 1×20 female pin header, 2.54 mm, 8.5 mm tall | by hand |
| J2 | Socket row on the BOOT side of the ESP32-P4-ETH | 1×20 female pin header, 2.54 mm, 8.5 mm tall | by hand |
| C3 | 3.3 V decoupling | 100 nF capacitor, 0805 | JLCPCB, LCSC C49678 |

### Probe ports P1 to P8

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J3 | P1 probe port, GPIO33: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R1 | Pull-up for P1 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J4 | P2 probe port, GPIO27: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R2 | Pull-up for P2 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J5 | P3 probe port, GPIO23: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R3 | Pull-up for P3 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J6 | P4 probe port, GPIO21: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R4 | Pull-up for P4 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J7 | P5 probe port, GPIO32: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R5 | Pull-up for P5 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J8 | P6 probe port, GPIO26: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R6 | Pull-up for P6 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J9 | P7 probe port, GPIO22: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R7 | Pull-up for P7 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| J10 | P8 probe port, GPIO20: G, D, V | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| R8 | Pull-up for P8 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |

### Call for heat

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J11 | HEAT: the thermostat's 24 VAC call for heat, on the outer two pins | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| U1 | Optocoupler that isolates the 24 VAC call for heat from the board | EL814S1(A)(TU)-V AC-input optocoupler, SOP-4 ("A" rank) | JLCPCB, LCSC C500388 |
| R9 | Limits U1's LED current to about 3 mA at the peak | 10 kΩ resistor, 0805 | JLCPCB, LCSC C17414 |
| R10 | Pull-up on GPIO46, which reads low while the call is on | 47 kΩ resistor, 0805 | JLCPCB, LCSC C17713 |
| C1 | Holds GPIO46 low through the zero crossings (smooths the 120 Hz ripple) | 1 µF capacitor, 0805, ≥ 16 V | JLCPCB, LCSC C28323 |

### Pump current clamps

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J12 | CT1 jack (GPIO16), for an SCT-013 clamp | 3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3524N / SJ1-3525N (PJ-320 and PJ-313 do not fit) | by hand |
| J16 | CT2 jack (GPIO17), for an SCT-013 clamp | 3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3524N / SJ1-3525N (PJ-320 and PJ-313 do not fit) | by hand |
| R11 | Bias divider for the clamps, 3.3 V side | 10 kΩ resistor, 0805 | JLCPCB, LCSC C17414 |
| R12 | Bias divider for the clamps, GND side | 10 kΩ resistor, 0805 | JLCPCB, LCSC C17414 |
| C2 | Bias capacitor on the divider's midpoint (BIAS, half of 3.3 V) | 10 µF capacitor, 0805, ≥ 10 V | JLCPCB, LCSC C15850 |

### Display and button

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J13 | OLED: GND, VCC, SCL (GPIO8), SDA (GPIO7) | 1×4 male pin header, 2.54 mm | by hand |
| J14 | BTN: GPIO47 and GND, for the push button on the lid | 1×2 male pin header, 2.54 mm | by hand |

### Sensor header

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J22 | SENS: the OLED's four pins on the same I²C bus, for a sensor lead outside the case | 1×4 male pin header, 2.54 mm | by hand |

### Spare header

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J15 | SPARE: 3V3, GND, GPIO48, GPIO19, GPIO18, GPIO15 | 2×3 male pin header, 2.54 mm | by hand |

### Mounting holes

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| H1 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H2 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H3 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H4 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |

## Shopping list

**JLCPCB assembles:**

- 4.7 kΩ resistor, 0805 ×8: R1–R8 (LCSC C17673)
- EL814S1(A)(TU)-V AC-input optocoupler, SOP-4 ("A" rank) ×1: U1 (LCSC C500388)
- 10 kΩ resistor, 0805 ×3: R9, R11, R12 (LCSC C17414)
- 47 kΩ resistor, 0805 ×1: R10 (LCSC C17713)
- 1 µF capacitor, 0805, ≥ 16 V ×1: C1 (LCSC C28323)
- 10 µF capacitor, 0805, ≥ 10 V ×1: C2 (LCSC C15850)
- 100 nF capacitor, 0805 ×1: C3 (LCSC C49678)

**Solder by hand:**

- 1×20 female pin header, 2.54 mm, 8.5 mm tall ×2: J1, J2
- 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug ×9: J3–J11
- 3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3524N / SJ1-3525N (PJ-320 and PJ-313 do not fit) ×2: J12, J16
- 1×4 male pin header, 2.54 mm ×2: J13, J22
- 1×2 male pin header, 2.54 mm ×1: J14
- 2×3 male pin header, 2.54 mm ×1: J15

LCSC C15850, C28323, C500388 were not confirmed as JLCPCB basic parts and may add an extended-part fee.

## Parts that go with the board but are not soldered spots

| Qty | Part | For |
| --- | --- | --- |
| 1 | Waveshare ESP32-P4-ETH with its PoE module (B) | The board itself; it plugs into J1 and J2. If it came without headers, solder 2 × 1×20 male headers to it, pins pointing down |
| 9 | Matching 5.08 mm screw plugs | Plugs for the pluggable headers (one for each port) |
| 1 | 0.96" SSD1306 I²C OLED module, 4 pins (GND VCC SCL SDA) | Display; a 4-wire female-female Dupont lead (about 15 cm) joins it to J13 |
| 1 | 12 mm panel-mount momentary push button, normally open | WAKE, in the top; a 2-wire lead with a 2-pin female Dupont housing joins it to J14 |
| 0 to 2 | SCT-013 current clamps, 1 V output | Plug straight into J12 (CT1) and J16 (CT2) |
| 3 to 8 | DS18B20 waterproof probes, silicone cable | One per probe port (G, D, V) |
| 4 | M3 × 6 self-tapping screws | Carrier onto the enclosure's standoffs |
| 4 | M3 × 12 self-tapping screws | Joining base and cover |
| 4 | M2 × 4 self-tapping screws | OLED onto its posts |
| 2 | 4 mm (#8) screws | The enclosure's mounting tabs |

## Spots you can leave empty

- U1, R9, R10 and C1 are only for the call-for-heat input. Leave them and the HEAT block J11 empty if you do not use it; the call for heat is then not read. U1 must be an AC-input optocoupler (PC814 or EL814), not a PC817.
- R11, R12 and C2 (the clamps' bias) and the jacks J12 and J16 are only for the SCT-013 clamps. Without them the pump current inputs do not work.
- J22 (SENS) is for a temperature and humidity sensor lead outside the case. The firmware has no support for it yet.
- J15 (SPARE) is optional: it only brings out spare GPIOs.
- A probe port you do not use can stay empty, with or without its header and pull-up resistor: each port is its own bus, so the other ports are not affected.

---

This file is generated by `esphome/carrier/parts_readme.py` from the board file and the JLCPCB BOM. Do not edit it by hand.
