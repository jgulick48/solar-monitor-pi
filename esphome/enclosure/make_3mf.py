#!/usr/bin/env python3
"""Pack the enclosure STLs into 3MF files, one per case, ready for a multi-colour slicer.

Each 3MF holds a whole case laid out on the plate. A part with lettering (cover, box base) is ONE object made of two
parts, the body and its text, in the same place, so the slicer loads them together and the text only needs a filament.
The body is material 1 and the lettering material 2.

    python3 make_3mf.py            # writes box.3mf, box-ain.3mf, din.3mf ... beside the STLs

Only the standard library is used. Run it again after rendering new STLs.
"""
import os
import struct
import sys
import zipfile
from xml.sax.saxutils import quoteattr

HERE = os.path.dirname(os.path.abspath(__file__))
GAP = 10.0   # mm between parts on the plate
COLOURS = (("Body", "#3A9DA0"), ("Lettering", "#111111"))

# file name -> rows on the plate; a row is a list of (name, body STL, text STL or None)
CASES = {}
for ain in ("", "-ain"):
    for term in ("", "-508"):
        CASES[f"box{ain}{term}.3mf"] = [
            [("Base", f"base{ain}{term}.stl", f"base{ain}-text.stl")],
            [("Cover", f"cover{ain}.stl", f"cover{ain}-text.stl")],
        ]
        CASES[f"din{ain}{term}.3mf"] = [
            [("Base", f"din-base{ain}{term}.stl", None), ("Hook 1", "din-hook.stl", None),
             ("Hook 2", "din-hook.stl", None)],
            [("Cover", f"din-cover{ain}.stl", f"din-cover{ain}-text.stl"), ("Latch", "din-latch.stl", None),
             ("Latch guide", "din-latch-guide.stl", None)],
        ]


def read_stl(path):
    """An STL file (ASCII or binary) as (vertices, triangles): shared vertices, triangles as index triples."""
    with open(path, "rb") as f:
        data = f.read()
    corners = []
    if data[:5] == b"solid" and b"facet" in data[:1000]:
        for line in data.decode("ascii", "replace").splitlines():
            p = line.split()
            if len(p) == 4 and p[0] == "vertex":
                corners.append((float(p[1]), float(p[2]), float(p[3])))
    else:
        n = struct.unpack_from("<I", data, 80)[0]
        for i in range(n):
            v = struct.unpack_from("<9f", data, 84 + 50 * i + 12)
            corners += [v[0:3], v[3:6], v[6:9]]
    index, verts, tris = {}, [], []
    for i in range(0, len(corners) - 2, 3):
        t = []
        for c in corners[i:i + 3]:
            if c not in index:
                index[c] = len(verts)
                verts.append(c)
            t.append(index[c])
        if len(set(t)) == 3:
            tris.append(tuple(t))
    return verts, tris


def bounds(verts):
    return [min(v[i] for v in verts) for i in range(3)], [max(v[i] for v in verts) for i in range(3)]


def _num(x):
    s = ("%.5f" % x).rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _mesh_xml(oid, name, material, verts, tris):
    out = [f'<object id="{oid}" name={quoteattr(name)} type="model" pid="1" pindex="{material}"><mesh><vertices>']
    out += [f'<vertex x="{_num(x)}" y="{_num(y)}" z="{_num(z)}"/>' for x, y, z in verts]
    out.append("</vertices><triangles>")
    out += [f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in tris]
    out.append("</triangles></mesh></object>")
    return "".join(out)


def model_xml(rows, load=read_stl):
    """The 3D model part of a 3MF for rows of (name, body path, text path or None)."""
    res, build, oid, meshes = [], [], 1, {}

    def mesh(path, name, material):
        nonlocal oid
        if path not in meshes:
            oid += 1
            verts, tris = load(path)
            res.append(_mesh_xml(oid, name, material, verts, tris))
            meshes[path] = (oid, bounds(verts))
        return meshes[path]

    y = 0.0
    for row in rows:
        x, depth = 0.0, 0.0
        for name, body, text in row:
            bid, (lo, hi) = mesh(body, name + " body" if text else name.rstrip(" 0123456789"), 0)
            parts = [bid]
            if text:
                parts.append(mesh(text, name + " lettering", 1)[0])
            oid += 1
            res.append(f'<object id="{oid}" name={quoteattr(name)} type="model"><components>'
                       + "".join(f'<component objectid="{p}"/>' for p in parts) + "</components></object>")
            build.append(f'<item objectid="{oid}" transform="1 0 0 0 1 0 0 0 1 '
                         f'{_num(x - lo[0])} {_num(y - lo[1])} {_num(-lo[2])}"/>')
            x += hi[0] - lo[0] + GAP
            depth = max(depth, hi[1] - lo[1])
        y += depth + GAP
    mats = "".join(f'<base name="{n}" displaycolor="{c}"/>' for n, c in COLOURS)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
            f'<resources><basematerials id="1">{mats}</basematerials>' + "".join(res) + "</resources>"
            "<build>" + "".join(build) + "</build></model>\n")


def write_3mf(path, rows, load=read_stl):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.writestr("[Content_Types].xml",
                   '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
                   "</Types>\n")
        z.writestr("_rels/.rels",
                   '<?xml version="1.0" encoding="UTF-8"?>\n'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
                   'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>\n')
        z.writestr("3D/3dmodel.model", model_xml(rows, load))


def main(out_dir=HERE):
    for name, rows in CASES.items():
        full = [[(n, os.path.join(HERE, b), t and os.path.join(HERE, t)) for n, b, t in row] for row in rows]
        write_3mf(os.path.join(out_dir, name), full)
        print(name, os.path.getsize(os.path.join(out_dir, name)) // 1024, "KB")


if __name__ == "__main__":
    main(*sys.argv[1:2])
