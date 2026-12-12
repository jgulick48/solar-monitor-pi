// Screw hole test: a small plate of the cases' standoffs, each with a different hole, to find the size that prints
// right for your screws on your printer and filament.
//
// Each post is a copy of a carrier standoff (boiler-probes-box.scad and boiler-probes-din.scad): 6.5 mm across, 5 mm
// tall, on a 2 mm floor, with a blind hole from the top. The number in front of a post is its hole's diameter as
// drawn; printed holes come out smaller than drawn, which is what this finds. Print it flat, as the base prints, with
// the settings you use for the case. Try the screw in each post, then set the size that holds it in the case files:
//   box: standoff_hole and ear_hole;  DIN: screw_pilot and screw_cover.
//
//   openscad -o screw-hole-test.stl screw-hole-test.scad
//
// screw-hole-test-m2.scad is the same plate for the M2 screws of the OLED's posts.

d_from = 2.4;              // the first hole's diameter
d_step = 0.1;              // each next hole is this much bigger
cols = 6;
rows = 2;                  // cols x rows holes: 2.4 to 3.5 mm as set here

/* [The post: as the carrier standoffs in the cases] */
post_d = 6.5;
post_h = 5.0;
hole_depth = 0;            // how deep the hole goes from the post's top; 0: the post's height, down to the floor
floor_t = 2.0;

/* [The plate] */
pitch = 9.5;               // post to post along a row
cell = 13.0;               // row to row: a post and its number
edge = 2.0;
label_size = 3.2;
label_h = 0.6;             // the numbers stand this far up from the plate
label_font = "DejaVu Sans:style=Bold";     // as the cases' lettering
label_grow = 0.1;

$fn = 48;

function hole_d(i) = d_from + i * d_step;
// a diameter as text with one or two decimals ("2.6", "2.65")
function d_text(d) = let(c = round(d * 100), w = floor(c / 100), f = c - w * 100)
    str(w, ".", f % 10 == 0 ? str(f / 10) : (f < 10 ? str("0", f) : str(f)));

plate_l = cols * pitch + 2 * edge;
plate_w = rows * cell + 2 * edge;

module plate() {
    r = 2;
    hull() for (x = [r, plate_l - r], y = [r, plate_w - r]) translate([x, y, 0]) cylinder(r = r, h = floor_t);
}

module post(d) {
    difference() {
        cylinder(d = post_d, h = floor_t + post_h);
        depth = hole_depth > 0 ? hole_depth : post_h;
        translate([0, 0, floor_t + post_h - depth]) cylinder(d = d, h = depth + 1);
    }
}

plate();
for (i = [0 : cols * rows - 1]) {
    x = edge + (i % cols + 0.5) * pitch;
    y = plate_w - edge - floor(i / cols) * cell;        // the row's back edge
    translate([x, y - post_d / 2 - 0.5, 0]) post(hole_d(i));
    translate([x, y - cell + 2.6, floor_t - 0.01]) linear_extrude(label_h + 0.01)
        offset(delta = label_grow) text(d_text(hole_d(i)), size = label_size, font = label_font,
                                        halign = "center", valign = "center");
}
