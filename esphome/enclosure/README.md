# Enclosure for the boiler probe board

A 3D-printed box for the **carrier board** (`../carrier/`) with the **Waveshare ESP32-P4-ETH and its PoE module**
plugged into it (`../boiler-probes.yaml`). Outside: 105.4 × 65.4 × 45.2 mm, plus a 14 mm screw tab on each end and
8 mm ears on the front and back.

It's in **two parts, split at the top of the port windows**, so the carrier drops into the base with its plugs:

- **`base.stl`:** floor, standoffs and the lower walls. The port windows, the RJ45 slot, the HEAT window and
  the lower half of the USB tunnel are slots open at the top.
- **`cover.stl`:** the upper walls and the top in one piece, with the OLED window, vents and labels. Its lower edge
  closes the slots; the RJ45 passes through a U open at its bottom edge.
- Four **ears** outside the front and back walls, at the split, hold them together with M3 screws from the top.
- Four **keys** line the halves up before the screws go in: tongues 8 mm long on the cover's rim, near each corner of
  the front and back walls, drop 2.5 mm into notches in the base's rim. They are the inner half of the wall's
  thickness, so they take no room inside (`key_fit`, 0.2 mm, is the room around each).
- **`base-text.stl`, `cover-text.stl`:** each part's lettering on its own, for a second colour (see *Printing*).

![Base and cover, front](images/both-front.png)

| Top: OLED, WAKE button | Back: P5–P8, BOOT | USB-C end: HEAT, USB, CT1, CT2 | Base, front | Base from above | Base, RJ45 end | Base, USB-C end | Cover: inside | Cover: outside |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| ![](images/both-top.png) | ![](images/both-back.png) | ![](images/both-usb.png) | ![](images/base-front.png) | ![](images/base-top.png) | ![](images/base-rj45-face.png) | ![](images/base-usb.png) | ![](images/cover-inside.png) | ![](images/cover-outside.png) |

In the box images the boards show see-through: the carrier, its port blocks, the sockets, the ESP board, its jacks,
buttons and the PoE module. They're in OpenSCAD's preview only, never in the STL, to check that nothing is in the way.

## How it fits together

- **Carrier board:** sits on four M3 standoffs (5 mm, for the through-hole pins underneath). Its front right corner
  has no mounting hole (HEAT's block fills it), so a **ledge** in the base, as tall as the standoffs, holds that
  corner up when a plug is pushed into HEAT or the port beside it. The carrier only rests on it: no screw.
- **Sensor lead:** a slot 6 mm wide and 4 mm deep in the base's RJ45 end wall, open at the top and marked SENS on
  the cover above it, lets out the lead of a temperature and humidity sensor on the carrier's SENS header (J22),
  which is just inside. Lay the lead in before fitting the cover, which closes the slot; it takes four jumper wires
  side by side or a round cable up to 4 mm. Leave it empty if there is no sensor (set `sens = false` and render
  again for a case without it).
- **ESP32 board:** plugs into the carrier's sockets 11 mm above it. Its **RJ45 jack's front is flush with the
  outside** of the end wall, so the latch can be pressed to unplug it: the board's end sits in the base's slot, and
  the cover's end wall fits around the jack.
- **Speaker plug:** the ESP board's speaker socket is under it at the network jack end. A notch 9 mm wide, reaching
  5 mm below the board, in the base's wall under the jack's slot, lets its plug through (`spk_w`, `spk_h`; `spk_dy`
  moves it along the wall, and `spk = false` leaves it out). The DIN case has the same notch in its bottom wall.
- **Probe ports:** the pluggable blocks' faces are at the carrier's edges, each in its own window in the front
  (P1–P4) and back (P5–P8) walls, so probes plug and unplug from outside. A window is 0.5 mm wider than the block
  each side, with a 2.1 mm post between neighbours; the windows are open-topped slots in the base, closed by the
  cover. That is for the 3.81 mm boards. **For a 5.08 mm board print `base-508.stl`** (or `din-base-508.stl`): its
  blocks are wider than the port spacing, so each row has one long window. The cover and every other part are the
  same for both. The **HEAT** block is behind a window in the USB-C end
  wall, and the pump clamps' plugs go into the carrier's 3.5 mm jacks through two round 8.5 mm holes below the USB
  opening, labelled **CT1** and **CT2**. Each port's name is engraved
  above or below it.
- **USB-C:** a 14 × 8 mm tunnel in the end wall, for flashing. The jack is 26 mm in, so it takes a plug with a slim,
  long body; day to day the board updates over the network.
- **RESET and BOOT:** countersunk holes in the front and back walls in line with the buttons, for a paperclip
  (labelled). BOOT is held while pressing RESET to flash over USB.
- **Joining the halves:** four ears at the split, outside the front and back walls, each with a 45° gusset so no
  supports are needed. An M3 × 12 self-tapping screw goes down through each cover ear (its gusset has a bore for the
  head and driver) into the base ear. The top has vents over the PoE module.
- **OLED:** a 0.96" SSD1306 module screws to four posts under the top, its glass behind a chamfered window, toward the
  USB-C end. A short 4-wire lead goes to the carrier's OLED header (GND, VCC, SCL, SDA). Set `oled = false` to leave it
  out (the box is then 7.2 mm lower).
  The module goes in with its **pin header toward the back** (the top of the lettering), which puts the picture the
  same way up as the labels. The posts are 3 mm tall and thickened on their outer sides, and the screw holes run
  1 mm into the top, 4 mm deep in all: an M2 × 5 screw through the module's board uses 3.4 mm of it.
- **Wake button:** a 12.2 mm hole in the top, in front of the OLED window, labelled WAKE, for a 12 mm panel-mount
  momentary button held by its nut (`wake_d = 16.2` for a 16 mm one). Below it there's about 21 mm free above the
  HEAT block and port P4 for its body and lugs. Two wires go to the carrier's BTN header (GPIO47 and GND); pressing it
  turns the OLED on for 5 minutes.

The ESP board's sizes come from Waveshare's outline drawing (`ESP32-P4-ETH.zip` on their wiki): 78 × 21 mm, RJ45
16 × 13.3 mm and 0.8 mm past the edge, USB-C 9 × 3.2 mm, BOOT and RESET 18 mm from the RJ45 end. The photo
`images/poe_board.png` shows the PoE module (B) stacked on top, components down, overhanging the back edge.

![The board with the PoE module fitted, and the two apart](images/poe_board.png)

## DIN-rail version

`boiler-probes-din.scad` is a case for the **DIN carrier board** (`../carrier/`, the `din-tht` and `din-smd`
boards) that clips onto a 35 mm top-hat rail (TS35 × 7.5). Outside: 116.9 mm along the rail (under seven 17.5 mm
modules), 93.4 mm high, 45.2 mm deep, plus 5.5 mm behind for the rail.

![Base, cover, hooks and latch](images/din-both-front.png)

| From behind: two hooks and the sliding latch on the rail | Base from the front |
| --- | --- |
| ![](images/din-both-back.png) | ![](images/din-base-top.png) |

| Latch, as printed | Latch guide, as printed | Hook, as printed |
| --- | --- | --- |
| ![](images/din-latch.png) | ![](images/din-latch-guide.png) | ![](images/din-hook.png) |

- **Parts:** `din-base.stl` (the back), `din-cover.stl` (walls and front), `din-cover-text.stl` (the lettering, for a
  second colour), `din-hook.stl` (print two), `din-latch.stl` and `din-latch-guide.stl`.
- **Sensor lead:** the same 6 × 4 mm slot is in the top wall, right of P4's window (right of A1's on the analog
  case), marked SENS on the front, for the lead from the carrier's SENS header (J22). The sides stay closed, so
  other modules can still sit against the case.
- **Corner ledge:** the carrier's bottom right corner is far from any standoff, so a ledge in the base holds it up
  under HEAT's block (A2's on the analog case). The carrier only rests on it.
- **Analog option:** for the DIN carrier built with the analog option (the `din-*-ain` boards, 127.5 mm long, with
  ports A1 on top and A2 on the bottom, an ADS1115 module and the DC-DC module), print the base and cover whose
  names have `-ain`: `din-base-ain.stl` (or `din-base-ain-508.stl` for 5.08 mm blocks), `din-cover-ain.stl` and, for
  a second colour, `din-cover-ain-text.stl`. The case is 132.9 mm along the rail (16 mm more) by 93.4 mm high and
  45.2 mm deep, plus 5.5 mm behind for the rail. It has two more port windows (A1 in the top wall after P4, A2 in the
  bottom wall after HEAT) with their labels, and its two right-hand standoffs and pillars are 16 mm further out, with
  the board's holes and notches. The hooks, latch and latch guide are the standard ones. Render with `-D ain=true`.

| Analog option, front | Back | Base from above |
| --- | --- | --- |
| ![](images/din-both-front-ain.png) | ![](images/din-both-back-ain.png) | ![](images/din-base-top-ain.png) |

- **What faces where:** CT1, CT2, USB and P1–P4 face up; the network jack, P5–P8 and HEAT face down. The OLED, the
  WAKE button and every label are on the front. Nothing is on the right side; the left side has only the BOOT hole.
- **Joining the halves:** four M3 × 12 self-tapping screws from the front, down bores in the cover into pillars in
  the base. The pillars stand in four notches of the carrier's edge, so they take no room along the walls.
- **Keys:** two tongues 10 mm long on the cover's rim on each side wall drop 2.5 mm into notches in the base's rim, so
  the halves line up before the screws go in. They are the inner half of the wall's thickness; the sides stay flat
  outside.
- **On the rail:** the two hooks hang on the rail's top edge. The latch is a slider that moves up and down in a
  guide on the back, with a tooth at its top that goes behind the rail's bottom edge. Its spring is printed with it:
  a zigzag inside the slider, between the slider and an anchor block that is screwed to the case. Pushing the case
  onto the rail presses the tooth down over the edge, and the spring snaps it back. To take the case off, pull the
  latch's tab (it shows below the case) down about 3 mm with a screwdriver and swing the bottom out.
- **Fitting the latch:** screw the guide on, push the slider in from the bottom end until its shoulders stop, then
  push the anchor block up 1.5 mm against the spring so its holes line up, and screw it down.
- **Hooks, guide and anchor** screw to the back with eight M3 × 6 self-tapping screws **from inside**, before the
  carrier goes in. Their heads sit under the carrier, at least 5 mm from any solder pin.
- **RESET** can't be reached with the cover on (see the carrier's README); BOOT is behind a hole in the left wall.

Print the base open side up and the cover front face down, as for the box. Print the hooks, the latch and its guide
as the STLs lie; none needs supports. The latch's spring is 1.2 mm thick with 1.2 mm gaps: print it with three walls
and check that the gaps come out open.

Not printed or tested. Besides the measurements below, which this case shares with the box, check on a first
print: that the hooks and tooth fit your rail (`rail_lip` is 1.0 mm; some heavy rails are 1.5), that the latch
slides freely (`latch_fit`) and its spring is neither limp nor stiff (`spring_t`, `spring_n`), and that the carrier's notches clear the pillars.

Render it like the box, with `boiler-probes-din.scad` and `PART` set to `base`, `cover`, `cover-text`, `hook`,
`latch` or `latch-guide`.

## Still to measure

> **Not ready to print yet.** These are placeholders in `boiler-probes-box.scad`:

| Parameter | Now | What to measure |
| --- | --- | --- |
| `term` | 3.81 | The carrier's block size, 3.81 or 5.08: sets the windows' width. `-D term=5.08` renders the `-508` bases |
| `term_h` | 13 mm | Height of a pluggable block with its plug in, above the carrier (sets the port windows). Made for the 5.08 mm blocks; a 3.81 mm plug is lower, so its windows have room above it |
| `ain`, `ain_dx` | false, 18 mm | The analog option (below): `-D ain=true` makes the box 18 mm longer for the longer carrier |
| `ct_axis_h` | 2.5 mm | The 3.5 mm jacks' bore centre above the carrier (sets the CT holes); from the jacks' drawings, not measured |
| `poe_x`, `poe_l`, `poe_w`, `poe_y` | 19, 52, 27, 0 mm | The PoE module's footprint on the ESP board |
| `poe_top` | 14 mm | ESP board top to the PoE module's top |
| `btn_z` | −1.5 mm | RESET and BOOT's centre height from the ESP board's bottom |
| `sock_h` | 11 mm | ESP board bottom above the carrier: the female headers' height plus the male headers' spacer |
| `oled_pcb`, `oled_holes` | 27.3 × 27.8, 23.3 × 23.8 mm | The OLED module's board and M2 hole spacing (these modules vary) |
| `oled_view_dy`, `oled_glass_h`, `oled_depth` | +1.5, 1.8, 6 mm | The display's offset from the module's centre (toward the pin edge), its glass height, and the module's depth with its wires |
| `oled_post_h`, `oled_post_d`, `oled_post_out`, `oled_screw_d` | 3, 4.2, 1.2, 1.9 mm | The OLED's posts: height, width, extra thickness on the outer side, and screw hole |

## Analog option (box)

For the carrier built with `build_board.py ... ain` (two analog inputs, an ADS1115 module and a DC-DC module), render
with `-D ain=true`: the box is **123.4 × 65.4 × 45.2 mm** outside (the standard one is 105.4), with the carrier 118 mm
long. Print `base-ain.stl` (or `base-ain-508.stl` for 5.08 mm blocks) and `cover-ain.stl`, plus `base-ain-text.stl`
and `cover-ain-text.stl` for coloured lettering. **The cover is not the standard one**: it is longer, so the standard
cover does not fit. HEAT, CT1, CT2 and the right-hand standoff move 18 mm out with the carrier's right end, and the
front and back walls get a fifth window each, at the carrier's x = 96 on the same 16 mm pitch, labelled **A1** (front)
and **A2** (back). The OLED and the WAKE button follow the longer box; the ADS1115 module's top is 14 mm below the
OLED module, and the WAKE button's body (2 mm above it) is in front of it, over the port plugs with 3.6 mm to spare, so
neither moved.

| Front: P1–P4, A1 | Back: P5–P8, A2 | Base from above, with the boards |
| --- | --- | --- |
| ![](images/both-front-ain.png) | ![](images/both-back-ain.png) | ![](images/base-top-ain.png) |

**USB:** with the longer carrier the ESP board's USB-C jack is about 44 mm in, so a plug no longer reaches it through
the end wall's tunnel with the cover on. The tunnel stays: with the cover off, the base's half lets a plug be dropped in
from above. Flash before closing the box, or over the network.

## Printing

- **PETG** (it sits in a warm boiler room; PLA softens at about 55 °C). For PLA, set `fit = 0.15`.
- 0.2 mm layers, 3 perimeters, 20% infill, no supports.
- Base: open side up. Cover: top face down (`cover.stl` is already turned over, by a rotation, so its lettering reads
  the right way).
- **Lettering** is in a bold face (DejaVu Sans Bold) with every stroke 0.1 mm fatter each side, so the smallest
  labels' strokes are about 0.7 mm wide: a regular face's were thinner than one 0.4 mm line and did not all print.
  `label_font` and `label_grow` set it. OpenSCAD falls back to another font if DejaVu Sans isn't installed; the
  `openscad/openscad` image has it.
- **Coloured lettering** (multi-colour printers): the labels are 0.6 mm recesses in the cover, and `cover-text.stl` is
  the lettering that fills them exactly, flush with the surface, in the same position as `cover.stl` (the same for
  `base.stl` and `base-text.stl`, which has CT1 and CT2). In the slicer, load `cover.stl`, then add `cover-text.stl`
  to it as a part of the same object (PrusaSlicer/OrcaSlicer: right-click
  → *Add part* → *Load*; Bambu Studio: *Add part*), and give the text part its own filament. Printed in one colour,
  the cover alone shows the lettering as recesses.
- **Ready-made 3MF files:** `box.3mf`, `box-ain.3mf`, `din.3mf` and `din-ain.3mf` (and each with `-508` for the
  5.08 mm base) hold a whole case on one plate, with each lettered part already one object of two parts, body and
  lettering, in two materials. Open one in the slicer and give the lettering its filament; nothing has to be added or
  lined up. The DIN files have the two hooks, the latch and its guide as well. `python3 make_3mf.py` builds them again
  from the STLs.
- Hardware: 4 × M3 × 6 self-tapping screws for the carrier, 4 × M3 × 12 self-tapping screws to join base and cover,
  4 × M2 × 5 self-tapping screws for the OLED, a 12 mm panel-mount momentary push button (normally open), and 2 × 4 mm screws through the tabs.
- A cheap fit check first: print only the RJ45 end of the base (cut the STL in the slicer about 25 mm from that end).
- **Screw hole test:** `screw-hole-test.stl` is a 61 × 30 mm plate of twelve standoffs like the cases' own, with holes
  drawn from 2.4 to 3.5 mm in 0.1 mm steps and each one's size beside it. Printed holes come out smaller than drawn,
  by an amount that depends on the printer and filament, so print this first with the case's settings, try your
  screws, and put the size that holds them in the case file: `standoff_hole` and `ear_hole` in the box,
  `screw_pilot` and `screw_cover` in the DIN case. They are now drawn at **2.9 mm in the base** (where a screw bites) and
  **3.0 mm in the cover** (where it passes through), from a printed plate. 
- **M2 screw hole test:** `screw-hole-test-m2.stl` is the same plate for the OLED's M2 screws. Its twelve posts are
  copies of the posts under the cover (4.2 mm across, 3 mm tall, a 4 mm deep hole), with holes drawn from 1.4 to
  2.5 mm. Try an M2 × 5 screw in each and put the size that holds it in `oled_screw_d` in both case files (now **1.9**, from a printed plate).

![The screw hole test plate](images/screw-hole-test.png)

![The M2 screw hole test plate](images/screw-hole-test-m2.png)

## Rendering

In OpenSCAD: open the `.scad`, set `PART` to `"base"`, `"base-text"`, `"cover"` or `"cover-text"` at the top, render (F6) and export STL. Without
OpenSCAD installed, the official image works:

```
docker run --rm -v "$PWD":/w -w /w openscad/openscad:dev \
  openscad -D 'PART="base"' --backend=manifold -o base.stl boiler-probes-box.scad
```

For the analog option add `-D ain=true` and name the files `base-ain.stl`, `base-ain-508.stl` (also `-D term=5.08`),
`base-ain-text.stl`, `cover-ain.stl` and `cover-ain-text.stl`.

Add `--imgsize=1400,900 --viewall --autocenter --camera=0,0,0,35,0,210,0 -o box.png` for a preview image (with
`--render` it leaves out the see-through boards).
