# Boiler probes (ESPHome)

`boiler-probes.yaml` turns a **Waveshare ESP32-P4-ETH** (with its PoE module), plugged into the **carrier board**
(`carrier/`), into the temperature board for the boiler module: up to eight DS18B20 probes, each on its own port,
plus the wired call for heat, two pump current clamps and a small display, all powered and connected by a single
Ethernet cable (PoE). It joins Home Assistant through Home Assistant's ESPHome integration; the solar monitor box
reads the readings from Home Assistant. The wiki's *Boiler, propane and notifications* page has the design.

## Parts

| Part | Notes |
| --- | --- |
| Waveshare ESP32-P4-ETH with the PoE module | ESP32-P4 with IP101 Ethernet; 2 × 20 header pins underneath, which plug into the carrier |
| Carrier board | `carrier/`: 8 pluggable probe ports with their pull-ups, the heat-call and clamp inputs, OLED and button headers; Gerbers for a through-hole and an SMD version, and the through-hole parts list in its README |
| Enclosure (3D printed) | `enclosure/`: base and cover for the carrier and the board, with the ports in its walls and an OLED window (some sizes still to be measured) |
| DIN-rail version | The same circuit on a board laid out for a DIN rail (`carrier/`, the `din-tht` and `din-smd` boards) and a case that clips onto a 35 mm rail (`enclosure/boiler-probes-din.scad`): ports up and down, nothing on the sides. Same pins, same firmware |
| PoE switch port or injector | 802.3af |
| 3 to 8 × DS18B20 waterproof probes | Stainless sleeve with **silicone** cable (rated to about 125 °C); 6 mm sleeves fit most wells |
| 9 × 3-pin 3.81 mm pluggable terminal blocks (15EDG-3.81 or Phoenix MC 1,5/3) | 8 probe ports and HEAT |
| 2 × 3.5 mm stereo jacks, PJ-307 or CUI SJ1-3523N (through-hole, right-angle) | The pump clamps plug straight in |
| Optional: analog inputs | The carrier's `-ain` boards (`carrier/`) have two analog inputs for 4-20 mA or voltage sensors, with a 24 V supply for the loops, an ADS1115 module in a socket and a longer case (`enclosure/`). See *Analog inputs* below |
| Optional: 0.96" SSD1306 I²C OLED module and a 12 mm panel-mount momentary button | The display in the top, and the WAKE button beside it |
| Optional: 2 × SCT-013 current clamps (1 V output) | Boiler and floor pump current, with their 3.5 mm plugs as they come; the bias parts are on the carrier |
| Thermal paste, pipe clamps, pipe insulation | For the pipe-mounted probes |

## Probes

Each probe plugs into its own port, and each port is its own 1-Wire bus (with its own 4.7 kΩ pull-up on the
carrier), so there are **no addresses to find**: a probe is the port it's plugged into, and a damaged cable only
takes out its own probe. Three probes are the minimum; each further one adds accuracy or a reading. A port with no
probe reads *unknown* in Home Assistant.

| Port | GPIO | Name in Home Assistant | Needed? | What it gives the boiler module | Where | Read every |
| --- | --- | --- | --- | --- | --- | --- |
| P1 | 33 | Floor supply | **Required** | With P2: the heat delivered to the floor (the manifold's flow × the temperature difference) | Manifold supply well, with paste | 15 s |
| P2 | 27 | Floor return | **Required** | See P1 | Manifold return well, with paste | 15 s |
| P3 | 23 | Boiler supply | **Required** | Whether the boiler fires and how hot; the outdoor-reset check; the restart test | Metal fitting at the boiler outlet, clamped with paste, insulated over | 15 s |
| P4 | 21 | Boiler return | Optional | Whether the boiler condenses (return under about 130 °F), and the boiler loop's own difference | Boiler return fitting, as P3 | 15 s |
| P5 | 32 | Hot water outlet | Optional | Tells a hot-water draw from heating straight away; without it, the water pump's plug does | The combi's domestic hot-water outlet pipe, as P3 | 5 s |
| P6 | 26 | Slab near boiler | Optional | How the floor itself responds and lags | A sensor conduit in the slab if one was poured (mid-floor, between two tubes), else the floor surface in an inside spot out of the sun | 60 s |
| P7 | 22 | Slab far | Optional | With P6: how evenly the slab heats | As P6, at the far end of the floor's loops | 60 s |
| P8 | 20 | Probe P8 | Spare | Anything else: an outdoor or room temperature | | 60 s |

P1–P4 are along the enclosure's front (the RESET side), P5–P8 along the back.

The names are only what Home Assistant shows. The boiler module's setup has a picker for each role that lists
Home Assistant's temperature sensors, with the three required roles marked; a probe can go in another port and be
picked there, and a sensor from another device can fill a role. The module shows what each missing optional role
would add.

The board also reports **Floor difference** (supply minus return), its uptime, IP address and status. The box
applies its own learned offsets to each pair, zeroed while the pumps are off, since each DS18B20 is ±0.5 °C.

## Wiring

Every block is a 3-pin pluggable terminal: the screw plug goes on the cable, and it plugs into the port from
outside the enclosure.

| Block | Pin | Wire |
| --- | --- | --- |
| Probe ports P1–P8 | **G** | Black (GND) |
| | **D** | Yellow (DATA) |
| | **V** | Red (3.3 V) |
| HEAT | outer two pins | The 24 VAC call for heat (either way round); the middle pin stays empty |
| CT1, CT2 | 3.5 mm jacks | The boiler pump's and the floor pump's SCT-013 clamps, plugged straight in |

The pins are labelled on the carrier (G D V on top, 24VAC underneath) and on the enclosure.
The probe ports and HEAT plug in from outside the enclosure; so do the clamps, through the holes marked CT1 and CT2.

- **Probe cables:** three wires, not "parasite power". To extend a probe, Cat5 works for tens of metres: one pair for
  3.3 V and GND, one wire of another pair for DATA. For a run over about 30 m, swap that port's 4.7 kΩ for about
  2.2 kΩ.
- **Call for heat:** connect HEAT across a point that has 24 VAC **only while the thermostat calls**. Find that point
  with a meter, thermostat calling and not: across the thermostat's own terminals it is the other way round (24 VAC
  while *not* calling), and the SR501's end switch to the boiler carries the boiler's own voltage, not the SR501's.
  The carrier's optocoupler keeps the 24 VAC isolated from the board. If in doubt, leave it unconnected: the pump
  clamps show the same thing (the pumps run on every call) without touching the controls.
- **Pump current:** SCT-013 clamps with a 1 V output (built-in burden), plugged into the CT1 and CT2 jacks. Their
  plugs use only the tip and sleeve (the ring isn't connected): the jack takes the sleeve to the ADC pin, GPIO16
  (CT1) or GPIO17 (CT2), and the tip to the carrier's bias at half of 3.3 V, so the clamp's AC swings around it. Calibrate each
  against a clamp meter: the `calibrate_linear` lines under `sensor:` in `boiler-probes.yaml`.
  A reading under 0.15 A shows as 0, so a stopped pump doesn't show the clamp's idle noise (about 0.1 A): change
  `pump_idle_amps` at the top of the file if a pump really draws that little.
- **OLED and button:** a 4-wire female-female lead from the carrier's OLED header (G V SCL SDA, the module's pin
  order) to the module in the lid, and the lid button on the BTN header (GPIO47 and GND). The SENS header beside it
  has the same four pins, for a temperature and humidity sensor on a lead outside the case; the firmware does not
  read one yet.

## Analog inputs (optional)

The carrier's `-ain` boards (see `carrier/README.md`) add two analog inputs, A1 and A2, for a 4-20 mA sensor (a tank
level, a pressure) or a voltage sensor (0-10 V, or 0-3.3 V). An ADS1115 module in the carrier's socket reads them over the same I²C bus as the
OLED, and a small DC-DC module makes the 24 V for 2-wire sensors (83 mA in all). The firmware is shared by every board,
so the inputs are **off by default**, and a board without the option needs no change.

To turn them on, choose **With analog inputs** for *Board* in the setup page's *Boiler probe board* section, save, and
install or update the board. The inputs are in their own file, `boiler-probes-ain.yaml`, which the box then adds to
the build; building by hand, uncomment the two `packages:` lines in `boiler-probes.yaml`. Each input has a range jumper (J20 for A1, J21 for A2), and the setup page has a matching **sensor type** for each:

| Jumper cap | Sensor type on the setup page | At the ADS1115 | Reading by default |
|---|---|---|---|
| on "mA" | 4-20 mA | 0.6 to 3.0 V | 0 to 100 % |
| on "10V" | 0-10 V | 0 to 3.19 V (the sensor's volts × 2.2 / 6.9) | 0 to 10 V |
| none | 0-3.3 V | 0 to 3.3 V | 0 to 3.3 V |

Beside the type, *reads from*, *to* and *unit* set what the reading shows at the sensor's lowest and highest signal:
0 to 6 bar for a 0-6 bar pressure sensor, say. Changing the type alone puts these back to that type's own. The settings
take effect when the board is next installed or updated. Both sensors show up in Home Assistant by name, like the
probes. They are not on the OLED. (Building by hand, the same values are the `a1_...` and `a2_...` substitutions at the
top of `boiler-probes-ain.yaml`.)

**Check-up page and tank level.** The box's check-up page shows both inputs' readings, straight from the board. For a
level sensor, the setup page's *Tank level* fields take what the input measures, what it reads when the tank is full
and how much the tank then holds (gallons or litres, by the site's units); the check-up page then also shows how full
the tank is and how much is left: *A1 (Water tank) 62.0 %: 1,162 of 1,500 gal left (78 % full)*, straight away.

**Home Assistant and the box's history.** After the board is next updated, it works the same two values out itself
and Home Assistant gets them as *Analog A1 level* (% full) and *Analog A1 volume* (gallons or litres), beside the plain
*Analog A1* reading. The box keeps all of them in its history (VictoriaMetrics:
`ha_state{entity_id="sensor.boiler_probes_analog_a1_volume"}`), and the *Water* module can use the level or the volume
as its tank sensor. Changing the "full" reading or the tank's size later needs another update of the board for these.

**Water used.** Tick *track water used* for a tank with a size and, after the board's next update, it also counts
what is taken out, from the falling level: *Analog A1 used* (gallons or litres, a total that only goes up), which
Home Assistant accepts as a water meter on its Energy dashboard. The check-up page shows the last 24 hours' use. The
volume is smoothed over about a minute and counted in steps of half a percent of the tank, so small draws show up once
they add up to a step; water used while the tank is being filled is not seen, and the count starts again from 0 when
the board restarts (Home Assistant and the box's history both allow for that).
 An input with a name or a "full" reading that gets no loop current (a 4-20 mA sensor never gives less
than 4 mA) is reported, with what to check; one without is shown as not connected.

- **Sensor cables:** a 4-20 mA sensor can sit at the end of a long cable (Cat 6 works: one pair, + and return), because
  the signal is a current. Outdoors, use cable made for it. The carrier's surge diodes (D1 to D3) take what the cable
  picks up from lightning nearby; for a long buried or overhead run, add a 4-20 mA surge protector with an earth
  terminal where the cable comes indoors.

## The display

The OLED shows the readings a few at a time, changing every 4 seconds: P1–P4 by name, P5–P8, then the call for
heat, the pump currents and the board's IP address. The names are the `p1_name`…`p8_name` substitutions at the
top of the file (the solar monitor's setup page sets its own, below).
Temperatures are in °F (`oled_unit: C` at the top of the file for Celsius). It turns off after 5 minutes
(`oled_on_minutes`), because an OLED left on burns in; the lid button, or a restart, turns it on again.

## Installing from the solar monitor (easiest)

The solar monitor's setup page has a **Boiler probe board** section that does all of this itself:

1. Name the eight ports (they become the sensor names in Home Assistant and on the OLED) and save.
2. Plug the ESP32's USB-C into one of the Pi's USB ports, **with the board's PoE cable unplugged**, and press
   **Install over USB**. The box builds the firmware with ESPHome's own container and its own encryption key and
   update password (kept in `state/secrets.json`); the first build downloads ESPHome and the ESP32 toolchain (about
   2 GB) and takes a while, later ones a few minutes. The log shows on the page as it goes.
3. When it's installed, the box adds the board to its Home Assistant with the key (Home Assistant restarts once),
   so there's nothing to type.
4. Unplug the USB, plug in PoE. From then on **Update over the network** sends a new build to
   `boiler-probes.local`: after renaming ports, or when a box update changes this file.

If the install builds the firmware but can't connect to the board ("Failed to connect", "No serial data
received"), put it in its download mode by hand: hold BOOT, press and release RESET, release BOOT, and install
again. The same if the board doesn't show up on USB.

**Chip revision.** ESP32-P4 chips before revision 3 and from revision 3 on need different firmware, and one built
for the wrong kind never starts: the board resets every second or so and never appears on the network. The firmware
here is built for revision 3 and later, which is what boards sold now have (the install log names it: "ESP32-P4
(revision v3.2)"). For an older chip, tick the box under the port names on the setup page (`old_chip: "true"` when
flashing by hand).

## Flashing by hand

1. Make `secrets.yaml` from `secrets.example.yaml` with a new key and password: the command at the top of the
   example does it in one go (or copy the file and replace both values; `openssl rand -base64 32` makes a key).
   ESPHome won't build with the placeholder key left in. The key is what Home Assistant asks for when it adds the
   board.
2. Flash once over USB, with the Ethernet cable unplugged (the board isn't isolated, so don't feed it PoE and a
   computer's USB at the same time): hold BOOT, press RESET, then `esphome run boiler-probes.yaml`. In the enclosure,
   both buttons are behind the holes marked BOOT and RESET, and the USB-C jack is 26 mm in, so it needs a plug with
   a slim, long body.
3. After that it updates over the network: `esphome run boiler-probes.yaml --device boiler-probes.local`.
4. Home Assistant finds the board by itself (Settings → Devices & services → *Discovered*: ESPHome) and asks for
   the key from `secrets.yaml`.
5. Plug each probe into its port. The board's own page, `http://boiler-probes.local`, shows every reading.

The configuration was checked with ESPHome 2026.11.0 (`esphome config`, and a full `esphome compile`). It hasn't
run on the hardware yet.

Before installing, putting all the probes in one cup of water for a few minutes shows how far apart they read;
the box learns the same offsets on site, but this catches a bad probe early.
