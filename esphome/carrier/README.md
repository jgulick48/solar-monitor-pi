# Carrier board for the boiler probes

A 100 × 60 mm two-layer PCB that the Waveshare ESP32-P4-ETH (with its PoE module) plugs into. It gives the board
eight probe ports and the boiler module's other inputs, and fits the enclosure in `../enclosure/`. A longer version
of each board (the `-ain` boards, 118 × 60 mm) also has two analog inputs for 4-20 mA or voltage sensors; see
[Analog option](#analog-option--ain-boards).

| THT (hand-soldered) | SMD (factory-assembled resistors and capacitors) |
| --- | --- |
| ![](fab/tht/render-top.png) | ![](fab/smd/render-top.png) |

## What's on it

| Part | Where | Connects to |
| --- | --- | --- |
| 2 × 1×20 female headers (J1, J2) | middle | The ESP32-P4-ETH's header pins; its RJ45 end overhangs the board's left edge by 1.9 mm so the jack ends flush with the enclosure |
| 8 probe ports P1–P8 (J3–J10) | P1–P4 along the front (RESET side), P5–P8 along the back | One 1-Wire bus per port: P1 GPIO33, P2 GPIO27, P3 GPIO23, P4 GPIO21, P5 GPIO32, P6 GPIO26, P7 GPIO22, P8 GPIO20, each with its own 4.7 kΩ pull-up. Pins G (GND), D (data), V (3.3 V) |
| HEAT (J11) | right edge, front | The thermostat's 24 VAC call for heat on the outer two pins (middle empty), isolated by a PC814 / EL814 AC-input optocoupler through 10 kΩ. GPIO46 reads low while the call is on (47 kΩ pull-up, 1 µF to smooth the 120 Hz ripple) |
| CT1, CT2 (J12, J16) | right edge, back and middle | Two 3.5 mm stereo jacks (PJ-307 style, or CUI SJ1-3523N) for SCT-013 1 V current clamps, plugged straight in. Each jack's collar stands 2 mm past the board's edge, over a small notch, so it reaches into the case wall. The SCT-013's plug uses tip and sleeve only: sleeve to GPIO16 (CT1) or GPIO17 (CT2), tip to BIAS (half of 3.3 V from 2 × 10 kΩ and 10 µF), ring and the PJ-307's two switch contacts not connected (OpenEnergyMonitor's wiring) |
| OLED (J13) | back left | GND, VCC (3.3 V), SCL (GPIO8), SDA (GPIO7): the pin order of the common 0.96" SSD1306 modules. The ESP board already has I²C pull-ups |
| SENS (J22) | back left, below OLED | The same four pins as OLED, on the same I²C bus: for a temperature and humidity sensor module (SHT4x, SHT31: address 0x44, clear of the OLED's 0x3C and the ADS1115's 0x48) on a lead **outside the case**, where the boards' own heat does not reach it. Both cases have a slot for the lead, marked SENS (see `../enclosure/`). The firmware has nothing for it yet |
| BTN (J14) | front left | GPIO47 and GND, for a push button on the lid (use the internal pull-up) |
| SPARE (J15) | front left | 3V3, GND, GPIO48, GPIO19, GPIO18, GPIO15 |
| 4 × M3 holes | corners | The enclosure's standoffs |

The `-ain` boards add these (see [Analog option](#analog-option--ain-boards)):

| Part | Where | Connects to |
| --- | --- | --- |
| 2 analog ports A1, A2 (J17, J18) | Right end: A1 front and A2 back (box); A1 top and A2 bottom (DIN) | The probe ports' 3-pin block: G (GND), IN (the signal, AIN1 / AIN2) and 24 (the 24 V supply for the sensor). Then 4.7 kΩ (R15, R16) and 100 nF to the ADS1115's A0 (A1) or A1 (A2). A 3-pin range jumper (J20, J21) with a cap sets the range: a 150 Ω shunt (R13, R14) from IN to GND, a 2.2 kΩ divider resistor (R17, R18) to GND, or neither (see below) |
| ADS1115 socket (J19) | Near the analog ports | A 1×10 female socket for the purple ADS1115 module: 3V3, GND, SCL (GPIO8), SDA (GPIO7) on its first four pins, ADDR to GND (address 0x48), A0 and A1 to the two inputs. It shares the OLED's I²C bus |
| 24 V supply (U2) | Near J19 | A 5 V to 24 V isolated DC-DC module (B0524S-2WR3), from the ESP board's header pin 40 (its 5 V: the PoE module's output, or USB's). It feeds the "24" pins |

## Circuit

![Circuit diagram of the carrier board](schematic.svg)

The same circuit is on all four standard boards, and on the `-ain` boards with the analog option added (the dashed part at the bottom of the picture). There is no KiCad schematic: `build_board.py` builds each board from a list
of parts and nets, and `schematic.py` draws this picture of them (`python3 schematic.py` after a change;
`tests/test_carrier.py` checks the two agree).

**The call-for-heat input and AC.** U1 must be an **AC-input** optocoupler: PC814, EL814 or another "814". It has
two LEDs back to back, so one conducts on each half of the 24 VAC cycle, and it needs no rectifier or protection
diode. The very common PC817 / EL817 looks the same and has the same pins but only one LED: on AC it would see half
the cycle, and the other half would put about 34 V across an LED rated for a few volts in reverse. Don't substitute
it. R9 (10 kΩ) limits the LED current to about 3 mA at the peak; the transistor side pulls GPIO46 low against R10,
and C1 holds it there through the zero crossings (the firmware also waits 2 s before it believes a change).

R10 is 47 kΩ and not 10 kΩ for margin. The LEDs get about 2 mA on average, and an 814 of the lowest rank passes as
little as 20% of that to the transistor side (the "A" rank on the SMD boards passes at least 50%). Pulling 10 kΩ low
takes 0.33 mA, which the lowest rank could only just manage; 47 kΩ takes 0.07 mA. A board already built with 10 kΩ
works with most parts: if its heat call never reads on, swap R10 for 47 kΩ.

RESET and BOOT on the ESP board stay reachable through the enclosure's side holes: nothing tall sits in line with
them (x = 16.1 mm).

The probe ports and the HEAT input use 3-pin **pluggable** terminal blocks (right-angle header on the board, screw
plug on the cable). Nine sets are needed (eleven on the `-ain` boards). Every board (the `-ain` ones too, `tht-ain-508` and so on) comes in two versions, for two block sizes on the same 16 mm
port spacing; the size is printed on the back with the version (box v3, DIN v3):

| Blocks | Boards (`fab/`) | Header to buy | Footprint |
| --- | --- | --- | --- |
| **3.81 mm** (the default) | `tht`, `smd`, `din-tht`, `din-smd` | 15EDG-3.81, or Phoenix MC 1,5/3-G-3,81 with the MC 1,5/3-ST-3,81 plug. Any of them fits: a block is 12.9 mm wide, about 3 mm clear of its neighbour | KiCad's Phoenix MC 1,5/3-G-3,81, 1.2 mm holes |
| **5.08 mm** | `tht-508`, `smd-508`, `din-tht-508`, `din-smd-508` | **Open-ended** headers only: 2EDGR (no side walls, 15.24 mm wide). Closed-ended ones (2EDGRC, Phoenix MSTBA: 16.6 to 17.2 mm) are wider than the port spacing, so two plugs will not go in side by side | KiCad's Phoenix MSTBA 2,5/3-G-5,08, 1.4 mm holes |

Check that the headers' pins fit the holes before ordering. The earlier boards (box v2, DIN v1) were 5.08 mm only,
which is how the closed-ended headers' problem was found.

**The clamp jacks** use the PJ-307 hole pattern: five pins and five plastic pegs. The CUI SJ1-3523N, SJ1-3524N and
SJ1-3525N have the same pattern (the 3523N without the two switch pins), so any of them fits. The jack's collar is
6 mm across on a 5 mm high body and hangs about 0.5 mm below the board's top, which is why the board has a notch
under each one; the earlier boards had the jacks 1.8 mm further in, with no notch and the CUI part's narrower slots.

## Through-hole parts (THT version)

Each board's own folder, `fab/<variant>/README.md`, lists the part for every spot on that variant, with a shopping list; `parts_readme.py` generates it from the board file. Beside it, `fab/<variant>/SOLDER.md` is only a table of each reference and its value, to print and keep by the board while soldering.

Soldered to the board (checked against `fab/tht/carrier-tht.kicad_pcb`):

| Ref | Qty | Part | Notes |
| --- | --- | --- | --- |
| J1, J2 | 2 | 1×20 female pin header, 2.54 mm, 8.5 mm tall | Sockets for the ESP32-P4-ETH |
| J3–J10 | 8 | 3-pin pluggable terminal block (right-angle header + screw plug): 3.81 mm, or open-ended 5.08 mm on the `-508` boards (see above) | Probe ports P1–P8 |
| J11 | 1 | 3-pin pluggable terminal block, as above | HEAT (24 VAC on the outer pins) |
| J12, J16 | 2 | 3.5 mm stereo jack, through-hole, right-angle: PJ-307 (5-pin), or CUI SJ1-3523N / SJ1-3525N | Pump clamps CT1, CT2. The holes are the PJ-307 pattern; other 3.5 mm jacks (PJ-320, PJ-313) do not fit |
| J13 | 1 | 1×4 male pin header, 2.54 mm | OLED lead |
| J22 | 1 | 1×4 male pin header, 2.54 mm | Sensor lead (optional): G, V, SCL, SDA, as J13 |
| J14 | 1 | 1×2 male pin header, 2.54 mm | WAKE button lead |
| J15 | 1 | 2×3 male pin header, 2.54 mm | Spare GPIOs (optional): 3V3, GPIO48, GPIO18 on the row with the square pad; GND, GPIO19, GPIO15 on the other |
| R1–R8 | 8 | 4.7 kΩ, ¼ W, axial (6.3 mm body) | Probe pull-ups; holes 10.16 mm (0.4") apart |
| R9 | 1 | 10 kΩ, ¼ W, axial | Heat-call input (24 VAC side) |
| R10 | 1 | 47 kΩ, ¼ W, axial | Heat-call pull-up (GPIO46). 47 kΩ, not 10 kΩ, so that a PC814 of the lowest rank still pulls it low |
| R11, R12 | 2 | 10 kΩ, ¼ W, axial | Clamp bias divider |
| U1 | 1 | PC814 optocoupler, DIP-4 (AC input) | EL814 works too; a DIP-4 socket is optional |
| C1 | 1 | 1 µF ceramic, 5 mm lead spacing, ≥ 16 V | Heat-call smoothing |
| C2 | 1 | 10 µF ceramic, 5 mm lead spacing, ≥ 10 V | Clamp bias. A radial MLCC fits the holes; a small electrolytic needs its legs bent to 5 mm, + toward BIAS |
| C3 | 1 | 100 nF ceramic, 5 mm lead spacing | 3.3 V decoupling |

In short: 2 female 1×20 headers, 9 pluggable 3-pin blocks, 2 jacks, 8 × 4.7 kΩ, 3 × 10 kΩ, 1 × 47 kΩ, 1 PC814, 3 capacitors
(1 µF, 10 µF, 100 nF) and 3 small male headers. If the ESP32-P4-ETH came without headers: 2 × 1×20 male headers,
soldered with the pins pointing down into the sockets.

To go with it (enclosure and wiring):

| Qty | Part | For |
| --- | --- | --- |
| 1 | Waveshare ESP32-P4-ETH with its PoE module (B) | The board itself |
| 1 | 0.96" SSD1306 I²C OLED module, 4 pins (GND VCC SCL SDA) | Display behind the top's window |
| 1 | 4-wire female-female Dupont lead, about 15 cm | OLED to J13 |
| 1 | 12 mm panel-mount momentary push button, normally open | WAKE, in the top |
| 1 | 2-wire lead with a 2-pin female Dupont housing | WAKE button to J14 |
| 4 | M3 × 6 self-tapping screws | Carrier onto the enclosure's standoffs |
| 4 | M3 × 12 self-tapping screws | Joining base and cover |
| 4 | M2 × 4 self-tapping screws | OLED onto its posts |
| 2 | 4 mm (#8) screws | The enclosure's mounting tabs |
| 3–8 | DS18B20 waterproof probes, silicone cable | One per port (G, D, V) |
| 0–2 | SCT-013 current clamps, 1 V output | CT1, CT2: plug straight in |

## DIN-rail version

The same circuit on a 111.5 × 88 mm board for the DIN-rail case (`../enclosure/boiler-probes-din.scad`). It uses
the same pins as the board above, so the firmware (`../boiler-probes.yaml`) and the parts list are the same.

| THT | SMD |
| --- | --- |
| ![](fab/din-tht/render-top.png) | ![](fab/din-smd/render-top.png) |

On the rail, everything plugs in from above or below and nothing from the sides, so other modules can sit against it:

| Where | What |
| --- | --- |
| Top edge | CT1 and CT2 (left), then P1–P4. The ESP board's USB-C jack is above CT2, reached through the case's top |
| Bottom edge | The ESP board's RJ45 jack (left), then P5–P8 and HEAT |
| Left | The ESP32-P4-ETH on end: RJ45 down, USB-C up, its BOOT side and the PoE module's overhang toward the left edge |
| Middle | OLED, SENS (above OLED), BTN and SPARE headers, in the open, where their leads have the case's full height |
| Four notches in the edge | Top (between CT2 and P1), two on the right, bottom left: the case's pillars stand in them |
| 5 × M3 holes | The case's standoffs |

What differs from the box board:

- **RESET** is on the ESP board's inner edge and can't be reached from outside the case; BOOT can, through the left
  wall. To flash over USB, hold BOOT while plugging the network (PoE) cable in, or take the cover off.
- **The clamp jacks sit under the ESP board's USB end** (they are 5 mm high, the ESP board is 11 mm up).
- **HEAT** is an ordinary bottom-edge port (24 VAC on its outer two pins, as before).
- **Two of the case's latch screws are under P6 and P7.** Their heads sit on the case's back, beside those ports'
  pin tails (3.3 mm centre to centre). Use pan-head M3 × 6 screws there, and trim P6's and P7's pin tails if a
  head touches one. Every block's face is 0.6 mm past the board's edge, as on the box board.

Not built or tested. The routed boards' DRC is clean, or lists only ground pads that join the pour through fewer
thermal spokes than KiCad likes; nothing is unconnected.

## Analog option (`-ain` boards)

Two analog inputs for sensors that give a current or a voltage: a tank's level, a pressure. The usual one is a
**4-20 mA** sensor on a 2-wire loop, which the board powers with 24 V. An ADS1115 module (a 16-bit converter, bought
ready-made on a small board) reads them over the same I²C bus as the OLED; the firmware has the readings commented
out until a board has the option (`../boiler-probes.yaml`).

| Variant | Folders under `fab/` | Size |
| --- | --- | --- |
| Box, through-hole | `tht-ain`, `tht-ain-508` | 118 × 60 mm (the standard box board: 100 × 60) |
| Box, SMD | `smd-ain`, `smd-ain-508` | 118 × 60 mm |
| DIN rail, through-hole | `din-tht-ain`, `din-tht-ain-508` | 127.5 × 88 mm (the standard DIN board: 111.5 × 88) |
| DIN rail, SMD | `din-smd-ain`, `din-smd-ain-508` | 127.5 × 88 mm |

Each folder has the same files as the standard ones (`carrier-<variant>.kicad_pcb`, `carrier-<variant>-gerbers.zip`,
`drc.rpt`, the renders, and for SMD the JLCPCB BOM and placement files). The `-ain` boards are longer at the right end
only: the jacks, HEAT and the right-hand mounting holes move out with it, and everything else stays where it was. The
cases have their own `-ain` parts in `../enclosure/` (`base-ain.stl`, `cover-ain.stl`, the `din-` ones; see its
README): the standard case does not fit.

On the SMD boards R15 to R18 and C4 to C7 are 0805 and the surge diodes D1 to D3 are SMA, all assembled by the factory; the shunts R13 and R14, the jumpers
J20 and J21, U2 and J19 are through-hole on every variant, to be soldered by hand.

**Range jumper.** Each input has a 1×3 pin header with a jumper cap (J20 for A1, J21 for A2). Pin 1 is marked "mA",
pin 2 (the middle one) is GND, pin 3 is marked "10V".

| Cap on | Circuit | For | The ADS1115 reads |
| --- | --- | --- | --- |
| pins 1-2 ("mA") | R13 / R14 (150 Ω, 0.1 %) from IN to GND | 2-wire 4-20 mA sensor | 0.6 to 3.0 V for 4 to 20 mA |
| pins 2-3 ("10V") | R17 / R18 (2.2 kΩ) to GND, a divider with R15 / R16 (4.7 kΩ) | 0-10 V sensor | 0 to 3.19 V for 0 to 10 V (2.2 / 6.9) |
| no cap | IN goes straight in through R15 / R16 | 0-3.3 V sensor | the sensor's volts |

The 10V setting loads the sensor with 6.9 kΩ (1.45 mA at 10 V): check that the sensor's minimum load resistance is
6.9 kΩ or lower. In the no-cap setting the signal must stay within 0 to 3.3 V: more than about 3.6 V on IN damages the
converter. Set the cap before connecting the sensor.

On the DIN boards the two jumpers stand to the left of the ADS1115 module, in the open, and can be moved with the module
in place. On the box boards they are under the module (the header with its cap is about 8.5 mm tall, under the module's
11 mm), so pull the module out of J19 to move them. On the through-hole boards R13 to R18 are fitted with their legs bent
7.62 mm apart (not the 10.16 mm of the other resistors), because the room under the module is short. On the box boards
P8's pull-up R8 sits under the ESP board, to make room (no electrical change).

**Wiring a sensor.** The three pins of A1 and A2 are G (GND), IN and 24.

- **2-wire 4-20 mA sensor** (jumper on "mA"): the sensor's + goes to **24**, its - to **IN**, nothing on G. The loop
  current runs through the 150 Ω shunt, so 4 to 20 mA reads 0.6 to 3.0 V, inside the ADS1115's range on its 3.3 V supply.
- **3-wire 0-10 V sensor** (jumper on "10V"): its supply to **24** if it runs on 24 V (or use its own), its signal to
  **IN**, its common to **G**. The sensor's minimum load resistance must be 6.9 kΩ or lower.
- **3-wire 0-3.3 V sensor** (no cap): the same wiring; the signal must stay within 0 to 3.3 V.
- R15 and R16 (4.7 kΩ) are there for the wrong wire: with 24 V put on IN and no cap on, they hold the current into the
  ADS1115's input protection diodes to about 4.4 mA (about 2.7 mA with the cap on 10V), and the chip allows 10 mA. C4 and
  C5 (100 nF) filter the reading.

**The 24 V supply.** U2 makes 24 V from the ESP board's 5 V (header pin 40: the PoE module's output, or USB's, which
is unused on the standard boards). It gives **83 mA in all** (2 W) for both loops together, and survives a short
circuit; a 4-20 mA loop uses 20 mA at most. It is an isolated module, but its 0V pin is tied to GND here, because the
shunt and the divider measure against the board's ground, so the supply is not isolated in use. C6 (10 µF, input) and C7 (1 µF,
output) are the values its datasheet asks for.

**Surge diodes.** D1 (A1's IN), D2 (A2's IN) and D3 (the 24 V at the ports) are 400 W TVS diodes to GND, for a sensor
on a long cable (a tank's level sensor at the end of a buried Cat 6 run): they take what the cable picks up between
its wires and the board's ground from lightning nearby. They are SMAJ28A on the SMD boards and P4KE33A (DO-41) on the
through-hole ones: they stand off 28 V, above what U2 gives into a light load (it is unregulated, so more than 24 V)
and above a shorted sensor putting all of it on IN, and they clamp near 45 V, which R15 and R16 turn into about 9 mA at
the ADS1115 (it allows 10 mA). Fit them with the band (the cathode) as printed: on the pad away from GND. The diodes
do nothing in normal use: **the board works the same with any of them left out**, without that protection. They do
not replace a surge protector with an earth connection where a long outdoor cable enters the building: the carrier
has no earth terminal, so a surge on the whole cable against earth is not theirs to stop.

On the DIN boards D1 and D3 are below P4's pull-up and D2 is above port A2. On the box boards there is less room: on
the through-hole ones D1 lies by A1's pins with D3 **standing on end** next to it (one leg bent back down, 3.81 mm
apart) and D2 lies left of the module; on the SMD ones D2 is under the module and D1 and D3 are in a column left of it.

**The ADS1115 module** is the common purple one, 27 × 17 mm, pin order VDD GND SCL SDA ADDR ALRT A0 A1 A2 A3, with its
straight pin header soldered on the **underside** so it plugs into J19. It lies flat 11 mm above the carrier, over the
input parts. The module has its own 10 kΩ I²C pull-ups, and ADDR is tied to GND on the carrier (address 0x48). Check
a module's pin order against the table before plugging it in: some boards differ.

**USB on the box board.** The module sits in the way of a USB-C plug, and the ESP board's USB jack is 18 mm further
inside the case than on the standard box. Flash with the cover off and the module pulled out of J19 (or flash over
the network, once the first install is done).

Extra through-hole parts for the `-ain` boards (on top of the list above; the shunts, the jumpers, U2 and J19 are
through-hole on the SMD boards too):

| Ref | Qty | Part | Notes |
| --- | --- | --- | --- |
| J17, J18 | 2 | 3-pin pluggable terminal block, as the probe ports | Analog ports A1, A2 |
| J19 | 1 | 1×10 female pin header (socket), 2.54 mm | The ADS1115 module's socket |
| U2 | 1 | Mornsun B0524S-2WR3, or an equivalent 5 V to 24 V, 2 W SIP module with the same pinout | Pins 1 Vin, 2 GND, 4 0V, 6 +Vo on the 2.54 mm grid. **Check the pinout against the footprint** (pins 1, 2, 4, 6; the board marks 5V and 24V) before soldering: other makers' modules differ |
| J20, J21 | 2 | 1×3 male pin header, 2.54 mm, with a 2.54 mm jumper cap each | Range jumpers (two caps in all) |
| R13, R14 | 2 | 150 Ω, 0.1 %, ¼ W, axial | Shunts, always fitted; holes 7.62 mm apart (bend the legs to 7.62 mm) |
| R15, R16 | 2 | 4.7 kΩ, ¼ W, axial (0805 on the SMD boards) | Series resistors to the ADS1115; on the through-hole boards bend the legs to 7.62 mm |
| R17, R18 | 2 | 2.2 kΩ, ¼ W, axial (0805, LCSC C17520, on the SMD boards) | Dividers for the 10V setting; on the through-hole boards bend the legs to 7.62 mm |
| D1, D2, D3 | 3 | P4KE33A, DO-41, one-way (SMAJ28A, SMA, LCSC C840756, on the SMD boards) | Surge diodes, optional; band as printed. Holes 7.62 mm apart; on the box board D3 stands on end, 3.81 mm |
| C4, C5 | 2 | 100 nF ceramic, 5 mm lead spacing (0805 on the SMD boards) | Input filters |
| C6 | 1 | 10 µF ceramic, 5 mm lead spacing (0805 on the SMD boards), ≥ 10 V | U2's input |
| C7 | 1 | 1 µF ceramic, 5 mm lead spacing (0805 on the SMD boards), 50 V | U2's output |
| (module) | 1 | ADS1115 module, purple, 27 × 17 mm | With its straight pin header on the underside |

## Files

| File | What |
| --- | --- |
| `build_board.py` | Builds the board in KiCad 9's Python: parts, placement, nets, labels; then imports the routes and adds the ground pours |
| `build.sh` | The whole build in Docker: place, route with [Freerouting](https://github.com/freerouting/freerouting) 2.1.0, ground pours, DRC, Gerbers, drill files, renders, and for SMD the JLCPCB files. Variants: `tht`, `smd`, `din-tht`, `din-smd` with 3.81 mm blocks, and the same four with `-508` for 5.08 mm blocks, and each of the eight with `-ain` after the parts (`tht-ain`, `din-smd-ain-508`) for the analog option (all sixteen by default) |
| `schematic.py`, `schematic.svg` | The circuit diagram above and the script that draws it (plain Python, no KiCad needed) |
| `jlc_files.py` | JLCPCB's BOM and placement (CPL) files for the SMD version |
| `parts_readme.py` | Writes `fab/<variant>/README.md`: which part goes in each spot of that board, a shopping list and the parts that are not soldered (plain Python, no KiCad needed; `--check` reports out-of-date files). `build.sh` runs it |
| `fab/<variant>/README.md` | The build sheet for that board, generated: do not edit by hand |
| `fab/<variant>/SOLDER.md` | A printable table of each reference and its value for that board, generated by `parts_readme.py` too |
| `fab/<variant>/carrier-*.kicad_pcb` | The routed board, to open in KiCad |
| `fab/<variant>/carrier-*-gerbers.zip` | **Upload this to the PCB maker**: Gerbers and drill files |
| `fab/smd*/` and `fab/din-smd*/`: `carrier-*-jlc-bom.csv`, `-cpl.csv` | For JLCPCB's assembly service (top side) |
| `fab/<variant>/drc.rpt` | KiCad's design rule check |

## Status

- **Both boards route completely** (0 unconnected pads; `build.sh` re-routes until KiCad agrees). The DRC's remaining items are silkscreen ones (outlines
  running past the board edge where the pluggable headers overhang it on purpose, labels touching outlines) and, on
  the SMD board, a ground pad joined to the pour by one thermal spoke instead of two. None affect the board.
- **Not built or tested yet.** Check before ordering:
  - the pluggable headers' pin size against the 1.2 mm holes, and that a jack seats flat with its collar over the notch;
  - JLCPCB's placement preview, especially U1's pin 1 (the KiCad coordinates have Y negative; JLCPCB reads KiCad
    files that way);
  - LCSC parts: C17673 (4.7 kΩ), C17414 (10 kΩ), C17713 (47 kΩ) and C49678 (100 nF) are JLCPCB basic parts; C15850 (10 µF),
    C28323 (1 µF) and C500388 (EL814S1(A)(TU)-V, SOP-4) were not confirmed as basic and may add an extended-part fee.
- **The ESPHome configuration** (`../boiler-probes.yaml`) uses this pinout: a bus per port, the heat call on
  GPIO46, the clamps on GPIO16/17, the OLED and the button.

## Building

On a machine with Docker, put `freerouting.jar` (v2.1.0 from the Freerouting releases page) in this folder and run
`./build.sh` (or name the variants: `./build.sh tht`, `./build.sh din-tht din-smd-508`). It builds all sixteen by default. Freerouting's routes differ a little from run to run.
