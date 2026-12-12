// Enclosure for the boiler probe board: the carrier PCB (../carrier/) with the Waveshare ESP32-P4-ETH and its PoE
// module plugged into it (esphome/boiler-probes.yaml).
//
// Two parts, split at the top of the port windows: the BASE (floor, standoffs, lower walls; the port windows, the
// RJ45 notch and the USB tunnel are slots open at the top, so the carrier drops straight in with its plugs) and the
// COVER (upper walls and top in one piece: OLED window, vents, labels). Four ears outside the front and back walls
// hold them together with M3 screws from the top.
// Print in PETG, 0.2 mm layers, 3 walls, no supports: base open side up, cover top face down.
// Render one part at a time: set PART below, F6, then File > Export > STL.
//
// The ESP32 board's sizes come from Waveshare's outline drawing (ESP32-P4-ETH.zip, outline PDF of 2025-12-19): 78 x 21
// mm, 1.6 mm PCB, RJ45 16 wide x 13.3 high and 0.8 past the edge, USB-C 9 x 3.2, BOOT and RESET 18 from the RJ45 end.
// The carrier's come from ../carrier/build_board.py. Values marked MEASURE are placeholders until measured.
//
// Box coordinates: x from the outside of the RJ45 end wall, y from the outside of the front (RESET side) wall, z up
// from the bottom. The carrier's front (P1-P4, RESET) is toward y = 0, as on its silkscreen.

PART = "base";             // "base", "base-text", "cover", "cover-text" (the -text parts: lettering for a second colour), "both"

/* [Carrier PCB, from ../carrier/build_board.py] */
car_l = 100.0;
car_w = 60.0;
car_t = 1.6;
car_holes = [[4, 56], [4, 4], [96, 54], [30, 30]];     // M3, in carrier coordinates (x, y from the front edge): HOLES
                                                       // in build_board.py, whose y runs from the back edge
car_under = 5.0;           // standoff height: room for the through-hole pins under the carrier
// The ESP board's RJ45 edge sits at carrier x = -1.9, its front edge at carrier y = 19.5 (centred, 21 wide)
esp_x = -1.9;
esp_y = 19.5;
// Probe ports: 4 along the front edge, 4 along the back, centred at these carrier x; HEAT and the CT jacks on the right edge
port_x = [32, 48, 64, 80];
term = 3.81;               // the carrier's port blocks: 3.81 (the default) or 5.08 mm pitch. Render the base with
                           // -D term=5.08 for the 5.08 mm boards (base-508.stl); the cover is the same for both
term_w = term == 5.08 ? 15.6 : 12.9;   // a 3-pin block's width
term_win = 0.5;            // room each side of a block in its window
term_h = 13.0;             // MEASURE: the mated plug's height above the carrier
term_out = 0.6;            // the header's face, past the carrier's edge
// The analog option (-D ain=true, boards built with build_board.py's "ain"): the carrier is ain_dx longer at its
// right end, which moves HEAT, the CT jacks and the right-hand standoff out with it, and adds a fifth port on the
// front (A1) and back (A2) edges at ain_port_x. Its cover differs from the standard one (the longer box), so print
// base-ain / cover-ain as a set.
ain = false;
ain_dx = 18.0;             // AIN_DX in build_board.py
ain_port_x = 96.0;         // AIN_PORTS' x there: on the same 16 mm pitch as the probe ports
// The pump clamps' 3.5 mm jacks (PJ-307 or CUI SJ1-3523N; the collar stands 2 mm past the carrier's right edge, into
// this wall's hole), carrier y from the
// front edge: CT1 and CT2
ct_jack_y = [41.0, 28.0];
ct_axis_h = 2.5;           // the jack's bore centre above the carrier (half its 5 mm body)
ct_hole_d = 8.5;           // the plug's moulded body reaches 2.7 mm into the wall (a round hole prints fine this size)
ct_label_size = 2.6;       // CT1 and CT2, under the holes: they must fit between the screw tab's top and the hole (3.85 mm)
heat_c = 10.0;             // HEAT block's centre, carrier y

/* [ESP32-P4-ETH, from Waveshare's drawing] */
board_l = 78.0;
board_w = 21.0;
pcb_t = 1.6;
sock_h = 8.5 + 2.5;        // MEASURE: female header 8.5 mm + the male header's spacer: the ESP board's bottom above the carrier
rj45_w = 16.0;
rj45_y = 2.5;              // from the ESP board's front edge
rj45_h = 13.3;
rj45_overhang = 0.8;
usbc_w = 9.0;
usbc_h = 3.2;

/* [PoE module (B), stacked on the ESP board] */
poe_x = 19.0;              // MEASURE: its RJ45-end edge, from the ESP board's RJ45 edge
poe_l = 52.0;              // MEASURE
poe_w = 27.0;              // MEASURE: it overhangs the ESP board's back edge
poe_y = 0.0;               // MEASURE: its front edge, from the ESP board's front edge
poe_top = 14.0;            // MEASURE: above the ESP board's top
top_h = max(rj45_h, poe_top);

/* [RESET and BOOT: side-press buttons under the ESP board's long edges] */
btn_x = 18.0;              // from the ESP board's RJ45 edge
btn_z = -1.5;              // MEASURE: centre height from the ESP board's bottom
btn_hole_d = 3.5;

/* [OLED in the top: SSD1306 0.96" I2C module, screen facing out through a window] */
oled = true;
oled_pcb = [27.3, 27.8];   // MEASURE: module board, across (x) and along the pins' direction (y)
oled_holes = [23.3, 23.8]; // MEASURE: mounting hole spacing (M2), centred on the board
oled_view = [23.0, 12.5];  // the window: the 21.7 x 10.9 mm active area plus a margin
oled_view_dy = 1.5;        // window centre from the board centre, toward the pin edge (+y = pin edge, the top of
                           // the picture and of the lettering): the display's lit area is in the glass's top half
oled_glass_h = 1.8;        // MEASURE: from the module board's face to the glass front
oled_post_h = 3.0;         // the posts: taller than the glass, so the board is tight on them and the screws have depth
oled_post_d = 4.2;         // across, on the display's side
oled_post_out = 1.2;       // and this much more outward, away from the display, for a thicker wall round the screw
oled_screw_d = 1.9;        // M2 self-tapping: the size that held on the printed test plate (screw-hole-test-m2.scad)
oled_skin = 1.0;           // top left solid over each screw hole (the hole runs up into the top)
oled_depth = 6.0;          // MEASURE: from the glass front to the back of the module and its wires
oled_pos = [0, 0];         // offset of the module from its default place (toward the USB-C end, centred across)

/* [Wake button in the top, in front of the OLED: a panel-mount momentary button on the carrier's BTN header] */
wake = true;
wake_d = 12.2;             // hole for a 12 mm panel-mount button (16.2 for a 16 mm one)
wake_depth = 18.0;         // MEASURE: the button's body and lugs below the top (preview only; about 21 mm is free there)
wake_dy = 0;               // offset from its default place (centred under the OLED window, toward the front)

/* [Opening for a sensor's lead (the carrier's SENS header, J22): a slot in the RJ45 end wall, open to the split] */
sens = true;
sens_y = 47.0;             // its centre, carrier y from the front edge: between the OLED and SENS headers (49.5 and 44)
sens_w = 6.0;              // four jumper wires side by side, or a round cable up to 4 mm
sens_h = 4.0;              // down from the split: the lead is laid in from above, plugs and all, and the cover closes it

/* [Support under the carrier's front right corner: the one corner with no mounting hole (HEAT's block fills it)] */
ledge = true;
ledge_in = 4.2;            // how far it reaches under the carrier from its right edge: 1.4 mm short of HEAT's solder pads
ledge_len = 10.0;          // along the right edge, from the front corner

/* [Speaker plug: under the ESP board at its network jack end; a notch below the jack's slot in the base lets it through] */
spk = true;
spk_w = 9.0;               // the notch, centred under the jack
spk_h = 5.0;               // below the ESP board's bottom
spk_dy = 0;                // its centre from the jack's centre, along the wall

/* [Lettering] */
label_font = "DejaVu Sans:style=Bold";     // a bold face: a regular one's strokes are thinner than a 0.4 mm nozzle's line
label_grow = 0.1;          // every stroke made this much fatter each side

/* [Keys: tongues on the cover's rim in notches of the base's rim, so the halves line up before the screws go in] */
key_len = 8.0;
key_h = 2.5;               // how far a tongue reaches below the split
key_fit = 0.2;             // room around a tongue
key_x = 9.0;               // their centres from each end, on the front and back walls: between the corner and the
                           // RESET/BOOT hole at one end, past the last port window at the other

/* [Box] */
wall = 2.4;                // 3 perimeters at 0.4 mm nozzle x 2
floor_t = 2.0;
top_t = 2.0;
gap = 0.3;                 // carrier to the inside of the walls
corner_r = 2.0;
vent = true;               // slots in the top over the PoE module

/* [Ears joining base and cover: M3 x 12 self-tapping screws from the top] */
ear_w = 10.0;              // along the wall
ear_p = 8.0;               // out from the wall
ear_t = [6.0, 4.0];        // thickness: base ear (the screw bites into it), cover ear
ear_x = 6.0;               // ear centres from each end (clear of the RESET and BOOT labels)
ear_hole = [2.9, 3.0];     // as drawn: base (the screw bites into it), cover (it passes through). Found with
                           // screw-hole-test.scad on a printed plate; printed holes come out smaller than drawn
standoff_hole = 2.9;       // the carrier standoffs' hole, as drawn
ear_head_d = 7.0;          // bore in the cover ear's gusset, for the screw head and driver

/* [Screw tabs] */
tab_l = 14.0;
tab_t = 3.0;
tab_slot_w = 4.5;          // #8 / 4 mm wood screws
tab_slot_l = 8.0;

$fn = 48;

// ----------------------------------------------------------------- derived sizes
car_le = ain ? car_l + ain_dx : car_l;     // the carrier's length as built
car_holes_e = ain ? [for (h = car_holes) h[0] > 90 ? [h[0] + ain_dx, h[1]] : h] : car_holes;   // the right-hand one moves out
port_xe = ain ? concat(port_x, [ain_port_x]) : port_x;     // the last one is A1 (front) and A2 (back)
car_x0 = rj45_overhang - esp_x;            // the carrier's RJ45 edge: the jack ends flush with the outside
car_y0 = wall + gap;
car_z = floor_t + car_under;               // carrier bottom
esp_x0 = car_x0 + esp_x;                   // the ESP board's RJ45 edge (= rj45_overhang)
esp_y0 = car_y0 + esp_y;
esp_z = car_z + car_t + sock_h;            // the ESP board's bottom
out_l = car_x0 + car_le + gap + wall;
out_w = car_y0 + car_w + gap + wall;
in_l = out_l - 2 * wall;
in_w = out_w - 2 * wall;
in_h = esp_z + pcb_t + top_h + 2 + (oled ? oled_depth + oled_post_h - oled_glass_h : 0) - floor_t;
out_h = floor_t + in_h + top_t;
term_z = [car_z + car_t - 0.5, car_z + car_t + term_h + 0.5]; // port windows, bottom and top
split = term_z[1];                         // base below, cover above
btn_xb = esp_x0 + btn_x;
btn_zb = esp_z + btn_z;
jack_top = esp_z + pcb_t + rj45_h + 0.4;
oled_c = [out_l - wall - 4 - oled_pcb[0] / 2 + oled_pos[0], out_w / 2 + oled_pos[1]];
// between the front wall and the OLED module's board, 2 mm clear of the module
wake_c = [oled_c[0], (wall + oled_c[1] - oled_pcb[1] / 2) / 2 + wake_dy];
ears = [for (x = [ear_x, out_l - ear_x], s = [-1, 1]) [x, s]];   // s = -1: front wall, +1: back wall

module rbox(l, w, h, r) {
    hull() for (x = [r, l - r], y = [r, w - r]) translate([x, y, 0]) cylinder(r = r, h = h);
}

module engrave(s, x, y, z, side, size = 3.5) {
    // text 0.6 mm into a wall's outside face; side: "front" (y = 0), "back" (y = out_w), "left" (x = 0), "right" (x = out_l)
    if (side == "front") translate([x, 0.6, z]) rotate([90, 0, 0]) linear_extrude(1) label(s, size);
    if (side == "back") translate([x, out_w - 0.6, z]) rotate([90, 0, 180]) linear_extrude(1) label(s, size);
    if (side == "left") translate([0.6, y, z]) rotate([90, 0, -90]) linear_extrude(1) label(s, size);
    if (side == "right") translate([out_l - 0.6, y, z]) rotate([90, 0, 90]) linear_extrude(1) label(s, size);
}

module label(s, size, halign = "center") {
    offset(delta = label_grow) text(s, size = size, font = label_font, halign = halign, valign = "center");
}

// A key: the inner half of the front or back wall's thickness, key_h below the split. key_cut() is the notch in the
// base's rim, key_tab() the cover's tongue in it, with a bevel on its leading edges.
module key_cut(xc, back) {
    translate([xc - key_len / 2, back ? out_w - wall - 0.01 : wall / 2, split - key_h]) cube([key_len, wall / 2 + 0.01, key_h + 0.01]);
}

module key_tab(xc, back) {
    w = wall / 2 - key_fit;
    ya = back ? out_w - wall : wall / 2 + key_fit;
    hull() {
        translate([xc - key_len / 2 + key_fit, ya, split - key_h + key_fit + 0.5]) cube([key_len - 2 * key_fit, w, key_h - key_fit - 0.5 + 0.01]);
        translate([xc - key_len / 2 + key_fit + 0.4, back ? ya : ya + 0.4, split - key_h + key_fit]) cube([key_len - 2 * key_fit - 0.8, w - 0.4, 0.01]);
    }
}

module keys(cut) {
    for (x = [key_x, out_l - key_x], back = [false, true]) if (cut) key_cut(x, back); else key_tab(x, back);
}

module button_hole(side) {
    y = side == "front" ? -1 : out_w + 1;
    translate([btn_xb, y, btn_zb]) rotate([side == "front" ? -90 : 90, 0, 0]) {
        cylinder(d = btn_hole_d, h = wall + 2);
        cylinder(d1 = btn_hole_d + 3, d2 = btn_hole_d, h = 2.2);              // countersink guides a paperclip
    }
}

// The whole box as one closed shell with every opening; base() and cover() are its two halves.
module shell() {
    difference() {
        union() {
            difference() {
                rbox(out_l, out_w, out_h, corner_r);
                translate([wall, wall, floor_t]) rbox(in_l, in_w, in_h, max(corner_r - wall, 0.5));
            }
            // carrier standoffs, M3 self-tapping
            for (h = car_holes_e) translate([car_x0 + h[0], car_y0 + h[1], floor_t - 0.01]) difference() {
                cylinder(d = 6.5, h = car_under + 0.01);
                cylinder(d = standoff_hole, h = car_under + 1);
            }
            // the ledge under the front right corner: the carrier rests on it (no screw), level with the standoffs
            if (ledge) translate([car_x0 + car_le - ledge_in, wall - 0.01, floor_t - 0.01])
                cube([ledge_in + gap + 0.02, gap + ledge_len + 0.01, car_under + 0.01]);
            // OLED posts under the top: the module's board screws to their ends, its glass behind the window (M2 x 5 self-tapping screws)
            if (oled)
                for (sx = [-1, 1], sy = [-1, 1])
                    translate([oled_c[0] + sx * oled_holes[0] / 2, oled_c[1] + sy * oled_holes[1] / 2, out_h - top_t - oled_post_h])
                        hull() for (o = [0, oled_post_out]) translate([sx * o, sy * o, 0]) cylinder(d = oled_post_d, h = oled_post_h + 0.01);
        }
        // RJ45 end: below the split, a slot as wide as the ESP board from just below it; above, a U around the jack
        // (open at the cover's bottom edge). The jack's front is flush with the outside.
        // (the slot runs just past the split: ending exactly at it left a paper-thin skin across its top)
        translate([-1, esp_y0 - 0.5, esp_z - 0.5]) cube([wall + 2, board_w + 1, split - esp_z + 0.51]);
        translate([-1, esp_y0 + rj45_y - 0.4, esp_z]) cube([wall + 2, rj45_w + 0.8, jack_top - esp_z]);
        // the speaker plug's notch, below that slot
        if (spk) translate([-1, esp_y0 + rj45_y + rj45_w / 2 + spk_dy - spk_w / 2, esp_z - spk_h]) cube([wall + 2, spk_w, spk_h]);
        // the sensor lead's slot, beside the RJ45 slot (3 mm of wall between them)
        if (sens) translate([-1, car_y0 + sens_y - sens_w / 2, split - sens_h]) cube([wall + 2, sens_w, sens_h + 0.01]);
        // probe port windows, open to the split: one per port, front (P1-P4) and back (P5-P8), each just wider than
        // its block. 3.81 mm blocks leave a 2.1 mm post between windows; 5.08 mm ones are wider than the port
        // spacing, so their windows run together into one.
        for (x = port_xe, y = [-1, out_w - wall - 1])
            translate([car_x0 + x - term_w / 2 - term_win, y, term_z[0]])
                cube([term_w + 2 * term_win, wall + 2, split - term_z[0] + 0.01]);
        // right end: the HEAT window, the CT jacks' holes and a tunnel for a USB-C plug (for flashing; it's 26 mm in).
        // With ain the jack is 44 mm in and the cover's end wall is in the way: a plug goes in from above with the cover off.
        translate([out_l - wall - 1, car_y0 + heat_c - term_w / 2 - term_win, term_z[0]])
            cube([wall + 2, term_w + 2 * term_win, split - term_z[0] + 0.01]);
        for (y = ct_jack_y)
            translate([out_l - wall - 1, car_y0 + y, car_z + car_t + ct_axis_h]) rotate([0, 90, 0])
                cylinder(d = ct_hole_d, h = wall + 2);
        translate([out_l - wall - 1, esp_y0 + board_w / 2 - 7, esp_z + pcb_t + usbc_h / 2 - 4]) cube([wall + 2, 14, 8]);
        button_hole("front");
        button_hole("back");
        // vents over the PoE module, clear of the OLED
        if (vent)
            for (i = [0 : floor((poe_l - 8) / 4)])
                let (x = esp_x0 + poe_x + 4 + i * 4)
                if (!oled || x + 2 < oled_c[0] - oled_pcb[0] / 2 - 2 || x > oled_c[0] + oled_pcb[0] / 2 + 2)
                    translate([x, esp_y0 + poe_y + 3, out_h - top_t - 1]) cube([2, poe_w - 6, top_t + 2]);
        // OLED window, chamfered 45 degrees on the outside
        if (oled) {
            for (sx = [-1, 1], sy = [-1, 1])
                translate([oled_c[0] + sx * oled_holes[0] / 2, oled_c[1] + sy * oled_holes[1] / 2, out_h - top_t - oled_post_h - 1])
                    cylinder(d = oled_screw_d, h = oled_post_h + top_t - oled_skin + 1);
            c = [oled_c[0], oled_c[1] + oled_view_dy];
            translate([c[0] - oled_view[0] / 2, c[1] - oled_view[1] / 2, out_h - top_t - 1]) cube([oled_view[0], oled_view[1], top_t + 2]);
            hull() {
                translate([c[0] - oled_view[0] / 2, c[1] - oled_view[1] / 2, out_h - top_t / 2]) cube([oled_view[0], oled_view[1], 0.01]);
                translate([c[0] - oled_view[0] / 2 - top_t / 2 - 0.5, c[1] - oled_view[1] / 2 - top_t / 2 - 0.5, out_h + 0.01])
                    cube([oled_view[0] + top_t + 1, oled_view[1] + top_t + 1, 0.01]);
            }
        }
        if (wake) translate([wake_c[0], wake_c[1], out_h - top_t - 1]) cylinder(d = wake_d, h = top_t + 2);
        labels();
    }
}

// Every label, as the solid that's cut 0.6 mm into the outside. base_text() and cover_text() are the same
// lettering as separate parts that fill those cuts exactly, flush, to print in another colour.
module labels() {
    if (wake) translate([wake_c[0] - wake_d / 2 - 2, wake_c[1], out_h - 0.6])
        linear_extrude(1) label("WAKE", 3.5, "right");
    engrave("RESET", btn_xb, 0, split + 3.5, "front", 2.8);    // on the cover, above the hole in the base
    engrave("BOOT", btn_xb, 0, split + 3.5, "back", 2.8);
    for (i = [0 : 3]) {
        engrave(str("P", i + 1), car_x0 + port_x[i], 0, split + 3.5, "front", 3.5);
        engrave(str("P", i + 5), car_x0 + port_x[i], 0, split + 3.5, "back", 3.5);
    }
    if (ain) {
        engrave("A1", car_x0 + ain_port_x, 0, split + 3.5, "front", 3.5);
        engrave("A2", car_x0 + ain_port_x, 0, split + 3.5, "back", 3.5);
    }
    for (i = [0 : 1])                                           // under each CT jack's hole, on the base: half way
        engrave(["CT1", "CT2"][i], 0, car_y0 + ct_jack_y[i],    // between the screw tab's top and the hole's bottom
                (tab_t + car_z + car_t + ct_axis_h - ct_hole_d / 2) / 2, "right", ct_label_size);
    engrave("HEAT", 0, car_y0 + heat_c, split + 3.5, "right", 3.5);
    engrave("USB", 0, esp_y0 + board_w / 2, split + 9, "right", 3);
    if (sens) engrave("SENS", 0, car_y0 + sens_y, split + 3.5, "left", 2.8);    // on the cover, above the slot in the base
    engrave("BOILER PROBES", out_l / 2 + 6, 0, out_h - 7, "front", 4);
}

// An ear outside the front (s = -1) or back (s = +1) wall at x, its flat face at the split; `up` puts it on the
// cover (above the split) with its 45 degree gusset above it, otherwise on the base with the gusset below.
module ear(x, s, up) {
    t = up ? ear_t[1] : ear_t[0];
    y0 = s < 0 ? -ear_p : out_w;                 // the ear's outer part
    yw = s < 0 ? 0 : out_w - 0.01;               // the wall face
    z0 = up ? split : split - t;
    difference() {
        hull() {
            translate([x - ear_w / 2, min(y0, yw), z0]) cube([ear_w, ear_p + 0.01, t]);
            // the gusset meets the wall ear_p further from the split, so its underside (or top) is at 45 degrees
            translate([x - ear_w / 2, s < 0 ? -0.01 : out_w - 0.01, up ? z0 + t + ear_p : z0 - ear_p]) cube([ear_w, 0.02, 0.01]);
        }
        hy = s < 0 ? -ear_p / 2 : out_w + ear_p / 2;
        if (up) {
            translate([x, hy, z0 - 1]) cylinder(d = ear_hole[1], h = t + 2);
            translate([x, hy, z0 + t]) cylinder(d = ear_head_d, h = ear_p + 2);    // room for the head and driver
        } else {
            translate([x, hy, z0 - ear_p - 1]) cylinder(d = ear_hole[0], h = t + ear_p + 2);
        }
    }
}

module tabs() {
    for (end = [0, 1]) translate([end ? out_l - corner_r : -tab_l, 0, 0]) difference() {
        rbox(tab_l + corner_r, out_w, tab_t, corner_r);
        translate([end ? corner_r + tab_l / 2 : tab_l / 2, out_w / 2, -1])
            hull() for (dy = [-tab_slot_l / 2, tab_slot_l / 2]) translate([0, dy, 0]) cylinder(d = tab_slot_w, h = tab_t + 2);
    }
}

big = 1000;

module base() {
    difference() {
        intersection() { shell(); translate([-big / 2, -big / 2, -1]) cube([big, big, split + 1]); }
        keys(true);
    }
    tabs();
    for (e = ears) ear(e[0], e[1], false);
}

module cover() {
    intersection() { shell(); translate([-big / 2, -big / 2, split]) cube([big, big, big]); }
    keys(false);
    for (e = ears) ear(e[0], e[1], true);
}

module base_text() {
    intersection() { labels(); rbox(out_l, out_w, out_h, corner_r); translate([-big / 2, -big / 2, -1]) cube([big, big, split + 1]); }
}

module cover_text() {
    intersection() { labels(); rbox(out_l, out_w, out_h, corner_r); translate([-big / 2, -big / 2, split]) cube([big, big, big]); }
}

// The cover prints top face down: turned over (a rotation, not a mirror, so the lettering still reads right).
module print_flip() { translate([0, out_w, out_h]) rotate([180, 0, 0]) children(); }

// The boards, see-through in the preview (F5) only: never part of an STL.
module boards_ghost() {
    %union() {
        translate([car_x0, car_y0, car_z]) cube([car_le, car_w, car_t]);                                 // carrier
        for (x = port_xe, y = [-term_out, car_w - 10.5 + term_out])                                      // probe ports
            translate([car_x0 + x - term_w / 2, car_y0 + y, car_z + car_t]) cube([term_w, 10.5, term_h]);
        translate([car_x0 + car_le - 10.5 + term_out, car_y0 + heat_c - term_w / 2, car_z + car_t])
            cube([10.5, term_w, term_h]);                                                                // HEAT
        for (y = ct_jack_y) translate([car_x0 + car_le - 12.2, car_y0 + y - 6, car_z + car_t]) {               // CT jacks
            cube([12.2, 12, 5]);
            translate([12.2, 6, 2.5]) rotate([0, 90, 0]) cylinder(d = 6, h = 2);
        }
        translate([esp_x0, esp_y0, car_z + car_t]) {
            for (y = [0.3, board_w - 2.8]) translate([23, y, 0]) cube([51, 2.5, sock_h]);                // sockets
            translate([0, 0, sock_h]) cube([board_l, board_w, pcb_t]);                                    // ESP board
            translate([-rj45_overhang, rj45_y, sock_h + pcb_t]) cube([22.26 - 2, rj45_w, rj45_h]);       // RJ45
            translate([board_l - 7.5, (board_w - usbc_w) / 2, sock_h + pcb_t]) cube([8, usbc_w, usbc_h]); // USB-C
            translate([poe_x, poe_y, sock_h + pcb_t]) cube([poe_l, poe_w, poe_top]);                      // PoE module
            for (y = [-1, board_w - 0.5]) translate([btn_x - 2, y, sock_h + btn_z - 1.5]) cube([4, 1.5, 3]); // buttons
        }
        if (ain) {      // ADS1115 module (board x 78.4-105.4, y 15.3-32.3, from the back edge) 11 mm up, and the DC-DC module
            translate([car_x0 + 78.4, car_y0 + car_w - 32.3, car_z + car_t + 11]) cube([27, 17, 1.6]);
            translate([car_x0 + 84.79, car_y0 + car_w - 42.65, car_z + car_t]) cube([19.65, 7.05, 10.16]);
        }
        if (wake) translate([wake_c[0], wake_c[1], out_h - top_t - wake_depth]) cylinder(d = wake_d - 0.4, h = wake_depth);
        if (oled) translate([oled_c[0] - oled_pcb[0] / 2, oled_c[1] - oled_pcb[1] / 2, out_h - top_t - oled_post_h + oled_glass_h - oled_depth])
            cube([oled_pcb[0], oled_pcb[1], oled_depth]);                                               // OLED module
    }
}

if (PART == "base") { base(); boards_ghost(); }
else if (PART == "base-text") base_text();
else if (PART == "cover") print_flip() cover();
else if (PART == "cover-text") print_flip() cover_text();
else { color("#3a9da0") base(); color("black") render() base_text(); boards_ghost(); translate([0, 0, 25]) { color("#3a9da0") cover(); color("black") render() cover_text(); } }

echo(str("outside: ", out_l, " x ", out_w, " x ", out_h, " mm (plus ", tab_l, " mm tabs each end and ", ear_p,
         " mm ears front and back); split at ", split, " mm"));
