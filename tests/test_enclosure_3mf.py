"""esphome/enclosure/make_3mf.py: the 3MF files that hold a case's body and lettering together.
Run: python3 -m unittest discover -s tests -v"""
import importlib.util
import os
import struct
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "esphome", "enclosure")
spec = importlib.util.spec_from_file_location("make_3mf", os.path.join(DIR, "make_3mf.py"))
m3 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m3)
NS = {"m": "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"}
TETRA = [((0, 0, 0), (0, 1, 0), (1, 0, 0)), ((0, 0, 0), (1, 0, 0), (0, 0, 1)),
         ((0, 0, 0), (0, 0, 1), (0, 1, 0)), ((1, 0, 0), (0, 1, 0), (0, 0, 1))]


def ascii_stl(path, move=(0, 0, 0)):
    with open(path, "w") as f:
        f.write("solid t\n")
        for t in TETRA:
            f.write(" facet normal 0 0 0\n  outer loop\n")
            for v in t:
                f.write("   vertex %g %g %g\n" % tuple(a + b for a, b in zip(v, move)))
            f.write("  endloop\n endfacet\n")
        f.write("endsolid t\n")


class Test3mf(unittest.TestCase):
    def test_ascii_and_binary_stl_read_the_same(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.stl"), os.path.join(d, "b.stl")
            ascii_stl(a)
            with open(b, "wb") as f:
                f.write(b"\0" * 80 + struct.pack("<I", len(TETRA)))
                for t in TETRA:
                    f.write(struct.pack("<12fH", 0, 0, 0, *[c for v in t for c in v], 0))
            verts, tris = m3.read_stl(a)
            self.assertEqual((len(verts), len(tris)), (4, 4))
            self.assertEqual(m3.read_stl(b), (verts, tris))

    def test_body_and_lettering_are_one_object_in_two_materials(self):
        with tempfile.TemporaryDirectory() as d:
            body, text, other = (os.path.join(d, n) for n in ("body.stl", "text.stl", "other.stl"))
            ascii_stl(body, (5, 5, 0))
            ascii_stl(text, (5, 5, 0))
            ascii_stl(other, (-3, 2, 1))
            out = os.path.join(d, "case.3mf")
            m3.write_3mf(out, [[("Cover", body, text), ("Hook 1", other, None), ("Hook 2", other, None)]])
            with zipfile.ZipFile(out) as z:
                self.assertEqual(set(z.namelist()), {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"})
                root = ET.fromstring(z.read("3D/3dmodel.model"))
        objs = {o.get("id"): o for o in root.find("m:resources", NS).findall("m:object", NS)}
        meshes = {o.get("name"): o for o in objs.values() if o.find("m:mesh", NS) is not None}
        self.assertEqual(set(meshes), {"Cover body", "Cover lettering", "Hook"})        # the hook's mesh is shared
        self.assertEqual([meshes[n].get("pindex") for n in ("Cover body", "Cover lettering")], ["0", "1"])
        items = root.find("m:build", NS).findall("m:item", NS)
        self.assertEqual([objs[i.get("objectid")].get("name") for i in items], ["Cover", "Hook 1", "Hook 2"])
        cover = objs[items[0].get("objectid")].find("m:components", NS)
        self.assertEqual([c.get("objectid") for c in cover], [meshes["Cover body"].get("id"),
                                                             meshes["Cover lettering"].get("id")])
        self.assertTrue(all(c.get("transform") is None for c in cover))                # so they stay lined up
        # each part sits on the plate (z = 0) and they're laid out side by side with a gap
        moves = [[float(v) for v in i.get("transform").split()[9:]] for i in items]
        self.assertEqual(moves, [[-5, -5, 0], [1 + m3.GAP + 3, -2, -1], [2 * (1 + m3.GAP) + 3, -2, -1]])

    def test_every_case_names_stl_files_that_exist(self):
        self.assertEqual(len(m3.CASES), 8)
        for rows in m3.CASES.values():
            for row in rows:
                for _, body, text in row:
                    for f in filter(None, (body, text)):
                        self.assertTrue(os.path.exists(os.path.join(DIR, f)), f)


if __name__ == "__main__":
    unittest.main()
