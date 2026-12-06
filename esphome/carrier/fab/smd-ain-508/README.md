# Carrier board `smd-ain-508`: what goes where

This is the box board (118 × 60 mm) with surface-mount parts that JLCPCB assembles (the "Fitted by" column says which) and through-hole parts you solder by hand, 5.08 mm terminal blocks and the analog option (two analog inputs, an ADS1115 socket and a 24 V supply). The circuit and the pinout are in the [carrier README](../../README.md), and the analog option in its [Analog option](../../README.md#analog-option--ain-boards) section.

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

### Analog inputs

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| J17 | A1 analog port: G, IN, 24 | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| J18 | A2 analog port: G, IN, 24 | 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug | by hand |
| J19 | Socket for the ADS1115 module (address 0x48, on the OLED's I²C bus) | 1×10 female pin header (socket), 2.54 mm | by hand |
| J20 | Range jumper for A1: cap on 1-2 for mA, 2-3 for 10V, none for 0-3.3 V | 1×3 male pin header, 2.54 mm, with a 2.54 mm jumper cap | by hand |
| J21 | Range jumper for A2: cap on 1-2 for mA, 2-3 for 10V, none for 0-3.3 V | 1×3 male pin header, 2.54 mm, with a 2.54 mm jumper cap | by hand |
| R13 | 150 Ω shunt for A1, used on the mA setting | 150 Ω, 0.1 % resistor, ¼ W, axial (6.3 mm body), holes 7.62 mm apart, bend the legs to 7.62 mm | by hand |
| R14 | 150 Ω shunt for A2, used on the mA setting | 150 Ω, 0.1 % resistor, ¼ W, axial (6.3 mm body), holes 7.62 mm apart, bend the legs to 7.62 mm | by hand |
| R15 | Series resistor from A1 to the ADS1115 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| R16 | Series resistor from A2 to the ADS1115 | 4.7 kΩ resistor, 0805 | JLCPCB, LCSC C17673 |
| R17 | Divider resistor for A1, used on the 10V setting | 2.2 kΩ resistor, 0805 | JLCPCB, LCSC C17520 |
| R18 | Divider resistor for A2, used on the 10V setting | 2.2 kΩ resistor, 0805 | JLCPCB, LCSC C17520 |
| C4 | Input filter for A1 | 100 nF capacitor, 0805 | JLCPCB, LCSC C49678 |
| C5 | Input filter for A2 | 100 nF capacitor, 0805 | JLCPCB, LCSC C49678 |

### Surge protection

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| D1 | TVS diode to GND on A1's IN | SMAJ28A TVS diode (400 W, one-way), SMA; band (cathode) as printed | JLCPCB, LCSC C840756 |
| D2 | TVS diode to GND on A2's IN | SMAJ28A TVS diode (400 W, one-way), SMA; band (cathode) as printed | JLCPCB, LCSC C840756 |
| D3 | TVS diode to GND on the 24 V at the ports | SMAJ28A TVS diode (400 W, one-way), SMA; band (cathode) as printed | JLCPCB, LCSC C840756 |

### 24 V supply

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| U2 | 5 V to 24 V isolated DC-DC module, from the ESP board's 5 V (header pin 40) | Mornsun B0524S-2WR3 (5 V to 24 V, 2 W SIP), or an equivalent with the same pinout (pins 1 Vin, 2 GND, 4 0V, 6 +Vo on the 2.54 mm grid); check the pinout against the footprint before soldering | by hand |
| C6 | U2's input capacitor | 10 µF capacitor, 0805, ≥ 10 V | JLCPCB, LCSC C15850 |
| C7 | U2's output capacitor | 1 µF capacitor, 0805, 50 V | JLCPCB, LCSC C28323 |

### Mounting holes

| Ref | Used for | Part to fit | Fitted by |
| --- | --- | --- | --- |
| H1 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H2 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H3 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |
| H4 | M3 mounting hole for the enclosure's standoff | none: a bare 3.2 mm hole | nothing to fit |

## Shopping list

**JLCPCB assembles:**

- 4.7 kΩ resistor, 0805 ×10: R1–R8, R15, R16 (LCSC C17673)
- EL814S1(A)(TU)-V AC-input optocoupler, SOP-4 ("A" rank) ×1: U1 (LCSC C500388)
- SMAJ28A TVS diode (400 W, one-way), SMA; band (cathode) as printed ×3: D1–D3 (LCSC C840756)
- 10 kΩ resistor, 0805 ×3: R9, R11, R12 (LCSC C17414)
- 47 kΩ resistor, 0805 ×1: R10 (LCSC C17713)
- 2.2 kΩ resistor, 0805 ×2: R17, R18 (LCSC C17520)
- 1 µF capacitor, 0805, ≥ 16 V ×1: C1 (LCSC C28323)
- 10 µF capacitor, 0805, ≥ 10 V ×2: C2, C6 (LCSC C15850)
- 100 nF capacitor, 0805 ×3: C3–C5 (LCSC C49678)
- 1 µF capacitor, 0805, 50 V ×1: C7 (LCSC C28323)

**Solder by hand:**

- 1×20 female pin header, 2.54 mm, 8.5 mm tall ×2: J1, J2
- 3-pin 5.08 mm pluggable header, horizontal, open-ended (2EDGR, no side walls; closed-ended ones such as MSTBA are wider than the port spacing) with its plug ×11: J3–J11, J17, J18
- 3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3524N / SJ1-3525N (PJ-320 and PJ-313 do not fit) ×2: J12, J16
- 1×4 male pin header, 2.54 mm ×2: J13, J22
- 1×2 male pin header, 2.54 mm ×1: J14
- 2×3 male pin header, 2.54 mm ×1: J15
- 1×10 female pin header (socket), 2.54 mm ×1: J19
- 1×3 male pin header, 2.54 mm, with a 2.54 mm jumper cap ×2: J20, J21
- Mornsun B0524S-2WR3 (5 V to 24 V, 2 W SIP), or an equivalent with the same pinout (pins 1 Vin, 2 GND, 4 0V, 6 +Vo on the 2.54 mm grid); check the pinout against the footprint before soldering ×1: U2
- 150 Ω, 0.1 % resistor, ¼ W, axial (6.3 mm body), holes 7.62 mm apart, bend the legs to 7.62 mm ×2: R13, R14

LCSC C15850, C28323, C500388 were not confirmed as JLCPCB basic parts and may add an extended-part fee.

## Parts that go with the board but are not soldered spots

| Qty | Part | For |
| --- | --- | --- |
| 1 | Waveshare ESP32-P4-ETH with its PoE module (B) | The board itself; it plugs into J1 and J2. If it came without headers, solder 2 × 1×20 male headers to it, pins pointing down |
| 11 | Matching 5.08 mm screw plugs | Plugs for the pluggable headers (one for each port) |
| 1 | ADS1115 module, purple, 27 × 17 mm, with its straight pin header soldered on the underside | Plugs into J19 (check its pin order: VDD GND SCL SDA ADDR ALRT A0 A1 A2 A3) |
| 2 | 2.54 mm jumper caps | One on J20 and one on J21; set them before connecting a sensor |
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
- The surge diodes D1 to D3 are protection only. The board works the same with any of them left out, without that protection.
- The analog inputs, J19 and the 24 V supply U2 (with C6 and C7) are only needed if you connect analog sensors. Without the ADS1115 module in J19 nothing reads them.
- The range jumpers J20 and J21 are under the ADS1115 module; pull the module out of J19 to move them.

---

This file is generated by `esphome/carrier/parts_readme.py` from the board file and the JLCPCB BOM. Do not edit it by hand.
