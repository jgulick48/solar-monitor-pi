// Screw hole test for M2 screws: the plate of screw-hole-test.scad with the posts that hold the OLED under the covers.
//
// Each post is a copy of an OLED post (boiler-probes-box.scad and boiler-probes-din.scad): 4.2 mm across, 3 mm tall
// on a 2 mm plate, with a 4 mm deep hole that stops 1 mm short of the far face, as in the cover. The holes run from
// 1.4 to 2.5 mm as drawn. Print it flat with the settings you use for the cover, try an M2 x 5 screw in each post,
// then set the size that holds it as oled_screw_d in both case files.
//
//   openscad -o screw-hole-test-m2.stl screw-hole-test-m2.scad

include <screw-hole-test.scad>

// these replace the values of screw-hole-test.scad
d_from = 1.4;              // 1.4 to 2.5 mm; the cases use 1.9
post_d = 4.2;              // oled_post_d
post_h = 3.0;              // oled_post_h
hole_depth = 4.0;          // oled_post_h + top_t - oled_skin: through the post and into the plate
