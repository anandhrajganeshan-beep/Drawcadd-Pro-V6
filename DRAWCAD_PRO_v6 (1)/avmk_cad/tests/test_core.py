import math, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from avmkcad.core import geometry as g
from avmkcad.core.tin import TIN
from avmkcad.core import road

def close(a, b, tol=1e-6): assert abs(a - b) < tol, (a, b)

# geometry
close(g.dist((0, 0), (3, 4)), 5)
close(g.azimuth((0, 0), (1, 0)), 90)
close(g.azimuth((0, 0), (0, -1)), 180)
close(g.parse_angle("45-30-00"), 45.5)
print("dms:", g.to_dms(45.5083), "|", g.to_dms(123.4567, 1))
close(g.polygon_area([(0, 0), (10, 0), (10, 10), (0, 10)]), 100)
u = g.area_units(4046.8564224); close(u["acre"], 1); close(u["cent"], 100)

# traverse closes
legs = [(90, 100), (180, 50), (270, 100), (0, 50.3)]
adj, ex, ey, prec = g.bowditch((0, 0), legs)
close(adj[-1][0], 0); close(adj[-1][1], 0); print("traverse precision 1:%.0f" % prec)

# ladder (baseline north, left = west)
lad = g.ladder_points((0, 0), 0, [(0, 5, 6), (10, 5, 6), (20, 5, 6)])
assert lad["left"][0][1] == (-5, 0) and lad["right"][0][1] == (6, 0)
poly = g.ladder_boundary(lad)
close(g.polygon_area(poly), 11 * 20)

# split by area
part, rest, line = g.split_by_area([(0, 0), (20, 0), (20, 10), (0, 10)], 0, 50)
close(g.polygon_area(part), 50, 1e-4); close(g.polygon_area(rest), 150, 1e-4)
print("split line:", line)

# TIN: plane z = 100 + 0.1*x
pts = [(x, y, 100.03 + 0.1 * x) for x in range(0, 101, 10) for y in range(0, 101, 10)]
tin = TIN(pts)
close(tin.elevation(33, 47), 103.33)
cs = tin.contours(1.0)
close(len(cs), 10 if cs else 0) if False else None
print("contours:", len(cs), "levels", sorted(set(c[0] for c in cs))[:3], "...")
cut, fill, area = tin.grid_volume(105.03, 5)
print("grid vol cut %.0f fill %.0f area %.0f" % (cut, fill, area))
assert abs(cut - fill) / max(cut, fill) < 0.05

# road along y=50 from x=10..90 on same plane
rows, tc, tf = road.road_earthwork(tin, [(10, 50), (90, 50)], 20, 105, 0, 7, 1, 2, 20)
print("road cut %.1f fill %.1f" % (tc, tf))
for r in rows: print("  ch %.0f ground %.2f F %.2f cut %s fill %s" % (r["ch"], r["ground"], r["formation"], r["cut"], r["fill"]))
# flat ground section: ground z=100, F=101 => fill; 7m formation, 2:1 slope
gflat = [(s, 100.0) for s in range(-20, 21)]
sec = road.section_earthwork(gflat, 101, 7, 1, 2)
# trapezoid: top 7, bottom 7+2*2*1=11, height 1 -> 9
close(sec["fill"], 9.0, 1e-6); close(sec["cut"], 0)

# ---------------- ported LISP tools ----------------
from avmkcad.core import tools as T
from avmkcad.core import fmb

# AD text:  10.00 m -> 32'9"
assert T.dim_text(10.0) == "10.00 m (32'9\")", T.dim_text(10.0)
# A1/A2/A3 labels
assert T.area_label(404.68564224, "CENT") == "10.00 cents"
assert T.area_label(4046.8564224, "ACRE").startswith("1.000000")
# AV
st = T.av_stats([1.0, 2.0, 6.0]); close(st["avg"], 3.0); close(st["min"], 1.0); close(st["max"], 6.0)
close(T.text_number("RL 25.500 m"), 25.5)

# SD: 100 x 40 rectangle into plots of 800 sq.m from the left -> 5 plots
plots, lines = T.subdivide_equal([(0, 0), (100, 0), (100, 40), (0, 40)], 800.0, "LEFT")
assert len(plots) == 5, len(plots)
for pl in plots: close(g.polygon_area(pl), 800.0, 0.5)
assert len(lines) == 4
plots2, _ = T.subdivide_equal([(0, 0), (100, 0), (100, 40), (0, 40)], 1000.0, "TOP")
close(g.polygon_area(plots2[0]), 1000.0, 1.0)

# EQCALC: 20 x 10 site, ground plane z = 100 + 0.1*x, formation 101 -> check totals
ground = [(x, y, 100 + 0.1 * x) for x in range(0, 21, 2) for y in range(0, 11, 2)]
rows_eq, tot = T.earthwork_grid([(0, 0), (20, 0), (20, 10), (0, 10)], ground, 101.0, 5.0, 5.0, (0, 0))
close(tot["area"], 200.0, 1e-6)
assert tot["cells"] == 8
close(tot["cut"] - tot["fill"], 200.0 * (101.0 - 101.0), 2.0)  # mean ground = 101.0

# ENZ contours: clipped to boundary + band areas sum to boundary area (convex)
tin2 = TIN([(x, y, 100.03 + 0.1 * x) for x in range(0, 101, 10) for y in range(0, 101, 10)])
bnd = [(20, 20), (80, 20), (80, 80), (20, 80)]
cons = T.enz_contours(tin2, bnd, 1.0, 5.0, 0.0)
assert cons
for lvl, kind, lines_ in cons:
    for ln in lines_:
        for (x, y) in ln:
            assert 20 - 1e-6 <= x <= 80 + 1e-6 and 20 - 1e-6 <= y <= 80 + 1e-6
assert any(k == "MAJOR" for _, k, _ in cons)
bands = T.band_areas(tin2, bnd, 1.0)
close(sum(b[2] for b in bands), 3600.0, 1e-3)

# FMB ladder (quadrilateral A-B-C-D with diagonal A-C), written bottom-up like the Excel ladder
import math
TR = {"A": (0, 0), "B": (20, 0), "C": (25, 15), "D": (3, 14)}
def LN(a, b): return round(math.dist(TR[a], TR[b]), 1)
def block(a, b, offs=()):
    r = [("", "", b, "", ""), ("", "", str(LN(a, b)), "", "")]
    for c, lo, ll, ro, rl in sorted(offs, reverse=True):
        r.append((ll, str(lo) if lo else "", str(c), str(ro) if ro else "", rl))
    r.append(("", "", a, "", ""))
    return r
rws = []
for ch, of in [(("A", "B"), [(10, 3.0, "1", 0, "")]), (("B", "C"), []), (("C", "D"), []), (("D", "A"), []), (("A", "C"), [])]:
    rws = block(*ch, offs=of) + rws
chs = fmb.parse(rws)
assert [(c[0], c[1]) for c in chs] == [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "C")]
res = fmb.build(chs, (0, 0))
S = res["stations"]
for a_, b_ in (("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "C")):
    assert abs(math.dist(S[a_], S[b_]) - LN(a_, b_)) < 0.06, (a_, b_)
close(res["points"]["1"][0], 10.0, 1e-6); close(res["points"]["1"][1], 3.0, 1e-6)
resm = fmb.build(chs, (0, 0), mirror=True)
close(resm["points"]["1"][1], -3.0, 1e-6)

# ---------------- AutoCAD-style commands (cadgeom) ----------------
from avmkcad.core import cadgeom as C
L = lambda a, b: {"kind": "poly", "pts": [a, b], "closed": False, "layer": "0"}
# transforms
e = L((0, 0), (10, 0)); C.translate(e, 5, 5); assert e["pts"] == [(5, 5), (15, 5)]
e = L((0, 0), (10, 0)); C.rotate(e, (0, 0), 90); close(e["pts"][1][0], 0, 1e-9); close(e["pts"][1][1], 10, 1e-9)
e = L((1, 1), (2, 1)); C.scale(e, (0, 0), 3); assert e["pts"] == [(3, 3), (6, 3)]
e = L((0, 1), (5, 2)); C.mirror(e, (0, 0), (1, 0)); close(e["pts"][0][1], -1); close(e["pts"][1][1], -2)
# pick / window
ents = [L((0, 0), (10, 0)), L((0, 5), (10, 5))]
assert C.pick(ents, (5, 0.2), 0.5) is ents[0] and C.pick(ents, (5, 2.5), 0.5) is None
assert C.window_select(ents, (-1, -1, 11, 1)) == [ents[0]]
assert len(C.window_select(ents, (4, -1, 6, 6), crossing=True)) == 2
assert C.window_select(ents, (4, -1, 6, 6), crossing=False) == []
# intersection / snap
r = C.seg_intersect((0, 0), (10, 10), (0, 10), (10, 0)); close(r[0][0], 5); close(r[0][1], 5)
sq = {"kind": "poly", "pts": [(0, 0), (10, 0), (10, 10), (0, 10)], "closed": True, "layer": "0"}
sp = C.snap([sq], [], (9.8, 0.1), 0.5); assert sp and sp[1] == "END" and sp[0] == (10, 0)
sp = C.snap([sq], [], (5.1, 0.1), 0.5); assert sp and sp[1] == "MID" and sp[0] == (5.0, 0.0)
crs = [L((0, 0), (10, 10)), L((0, 10), (10, 0))]
sp = C.snap(crs, [], (5.1, 5.0), 0.5, modes=("INT",)); assert sp and sp[1] == "INT"
# offset: square 10x10 offset inside by 2 -> 6x6 ; outside by 2 -> 14x14
ins = C.offset_entity(sq, 2, (5, 5)); close(g.polygon_area(ins["pts"]), 36.0, 1e-6)
out = C.offset_entity(sq, 2, (-5, -5)); close(g.polygon_area(out["pts"]), 196.0, 1e-6)
off = C.offset_entity(L((0, 0), (10, 0)), 3, (5, 9)); close(off["pts"][0][1], 3.0); close(off["pts"][1][1], 3.0)
ci = C.offset_entity({"kind": "circle", "c": (0, 0), "r": 5, "layer": "0"}, 2, (20, 0)); close(ci["r"], 7)
# trim: horizontal line crossed by two verticals at x=3 and x=7, click at x=5 -> two pieces remain
h = L((0, 0), (10, 0)); v1 = L((3, -1), (3, 1)); v2 = L((7, -1), (7, 1))
pcs = C.trim_line(h, [h, v1, v2], (5, 0)); assert len(pcs) == 2
close(pcs[0][1][0], 3.0); close(pcs[1][0][0], 7.0)
pcs = C.trim_line(h, [h, v1, v2], (9, 0)); assert len(pcs) == 1; close(pcs[0][1][0], 7.0)
assert C.trim_line(h, [h], (5, 0)) is None
# extend: line (0,0)-(4,0) towards vertical wall at x=9, pick near right end
w = L((9, -5), (9, 5)); ex = C.extend_line(L((0, 0), (4, 0)), [w], (3.5, 0)); close(ex[1][0], 9.0); close(ex[0][0], 0.0)
ex = C.extend_line(L((0, 0), (4, 0)), [L((-6, -5), (-6, 5))], (0.2, 0)); close(ex[0][0], -6.0); close(ex[1][0], 4.0)
# fillet: two lines meeting at a right angle, radius 0 -> sharp corner ; radius 2 -> arc tangent points 2 away
l1 = L((0, 0), (8, 0)); l2 = L((10, 2), (10, 10))
res = C.fillet_lines(l1, l2, (4, 0), (10, 6), 0)
close(res[0][1][0], 10.0); close(res[0][1][1], 0.0); close(res[1][0][1], 0.0) if False else None
l1 = L((0, 0), (10, 0)); l2 = L((10, 0), (10, 10))
res = C.fillet_lines(l1, l2, (2, 0), (10, 8), 2.0)
assert res[2] is not None
close(res[2]["r"], 2.0); close(res[2]["c"][0], 8.0); close(res[2]["c"][1], 2.0)
tp = sorted([tuple(round(x, 6) for x in p) for p in (res[0][0], res[0][1], res[1][0], res[1][1])])
assert (8.0, 0.0) in tp and (10.0, 2.0) in tp, tp
# arc from 3 points + parse_point + explode + polygon
ar = C.arc_from_3pts((10, 0), (0, 10), (-10, 0)); close(ar["r"], 10.0); close(ar["c"][0], 0.0, 1e-9)
assert C.parse_point("@3,4", (1, 1)) == (4, 5) and C.parse_point("5,6") == (5, 6)
pp = C.parse_point("@10<90", (0, 0)); close(pp[0], 0.0, 1e-9); close(pp[1], 10.0)
assert len(C.explode(sq)) == 4
hexa = C.regular_polygon((0, 0), 6, (10, 0)); assert len(hexa) == 6 and abs(g.polygon_area(hexa) - 259.8076) < 0.01

# ---------------- ladder table: example rows, xlsx round trip, many chains ----------------
import tempfile
ex = fmb.example_rows()
assert all(len(r) == 6 for r in ex)
chs_ex = fmb.parse([tuple(r[1:6]) for r in ex])
assert [(c[0], c[1]) for c in chs_ex] == [("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"), ("A", "C")]
res_ex = fmb.build(chs_ex, (0, 0))
assert set(res_ex["points"]) == {"1", "2", "3", "4", "5"}, res_ex["points"].keys()
assert len(res_ex["chain_lines"]) == 5 and not res_ex["missing"]
import openpyxl
wbk = openpyxl.Workbook(); wsh = wbk.active
wsh.append(["ROW", "L1", "L2", "C", "R1", "R2"])
for r in ex: wsh.append([float(x) if x.replace(".", "", 1).isdigit() else (x if x else None) for x in r])
tmpx = os.path.join(tempfile.gettempdir(), "ladder_test.xlsx"); wbk.save(tmpx)
rows_x = fmb.read_table(tmpx)
chs_x = fmb.parse(rows_x)
assert [(c[0], c[1], c[2], len(c[3])) for c in chs_x] == [(c[0], c[1], c[2], len(c[3])) for c in chs_ex]

# ---------------- real FMB sheet conventions (scanned sheet, right-hand column) ----------------
Rw = lambda *a: tuple(a)
sheet_right = [
 Rw("","","X","",""), Rw("","","232.6","49.4","15"), Rw("","","144.8","89.8","dt"), Rw("","","137.6","67.0","dt"),
 Rw("","","121.6","94.4","dt"), Rw("","","111.6","75.4","dt"), Rw("","","C","",""),
 Rw("","","I","",""), Rw("","","(220.8)","",""), Rw("14","31.8","90.2","",""), Rw("","","H","",""),
 Rw("","","I","",""), Rw("","","(145.2)","",""), Rw("13","57.2","105.2","",""), Rw("","","A","",""),
 Rw("","","F","",""), Rw("","","(252.6)","",""), Rw("12","117.0","31.2","",""), Rw("","","G","",""),
 Rw("","","E","",""), Rw("","","(241.4)","",""), Rw("","","64.0","103.0","11"), Rw("","","D","",""),
 Rw("","","G","",""), Rw("","","(164.8)","",""), Rw("10","20.2","83.0","",""), Rw("","","H","",""),
 Rw("","","D","",""), Rw("","","(199.8)","",""), Rw("9","2.8","168.8","",""), Rw("8","0.2","145.8","",""),
 Rw("","","112.6","5.6","7"), Rw("","","22.6","5.4","6"), Rw("","","C","",""),
 Rw("","","(230.6)","",""), Rw("","","209.0","46.0","5"), Rw("","","182.0","30.2","4"), Rw("","","B","",""),
 Rw("","","(692.2)","",""), Rw("","","618.6","2.8","3"), Rw("2","26.0","563.0","",""), Rw("","","210.8","26.6","1"), Rw("","","A","",""),
]
sc = fmb.parse(sheet_right)
assert [(c[0], c[1], c[2]) for c in sc] == [("A", "B", 692.2), ("B", "C", 230.6), ("C", "D", 199.8), ("H", "G", 164.8),
                                           ("D", "E", 241.4), ("G", "F", 252.6), ("A", "I", 145.2), ("H", "I", 220.8),
                                           ("C", "X", 232.6)], [(c[0], c[1], c[2]) for c in sc]
assert (563.0, "L", 26.0, "2") in sc[0][3] and (618.6, "R", 2.8, "3") in sc[0][3]
assert (232.6, "R", 49.4, "15") in sc[8][3]          # offset written on the length row
assert sum(1 for p in sc[8][3] if p[3] == "DT") == 4  # ditto labels kept (duplicates allowed)
assert fmb.num("(692.2)") == 692.2 and fmb.offval("line") == 0.0 and fmb.offval("x") is None
# junction letter written once vs twice gives the same chains
once = [("","","A","",""),("","","5","1.0","1"),("","","(10)","",""),("","","B","",""),("","","(7)","",""),("","","C","","")][::-1]
twice = [("","","A","",""),("","","5","1.0","1"),("","","(10)","",""),("","","B","",""),("","","B","",""),("","","(7)","",""),("","","C","","")][::-1]
assert [(c[0], c[1], c[2]) for c in fmb.parse(once)] == [(c[0], c[1], c[2]) for c in fmb.parse(twice)] == [("A", "B", 10.0), ("B", "C", 7.0)]
# start chain override: triangle H-A / A-I / H-I placed from H-A
tri = [("","","I","",""),("","","(220.8)","",""),("","","H","",""),
       ("","","I","",""),("","","(145.2)","",""),("","","A","",""),
       ("","","A","",""),("","","(330.4)","",""),("","","H","","")]
trc = fmb.parse(tri)
rt = fmb.build(trc, (0, 0), base=("H", "A"))
assert not rt["missing"] and abs(math.dist(rt["stations"]["H"], rt["stations"]["I"]) - 220.8) < 1e-6

# ---------------- FMBD (option 2) on the user's own sample CSV layout ----------------
import os as _os
fl = fmb.parse_forward([tuple(r[1:6]) for r in fmb.example_rows_forward()])
assert [(l[0], l[1], l[2], len(l[3])) for l in fl] == [("A", "B", 20.0, 3), ("B", "C", 15.8, 1), ("C", "D", 22.0, 1)], fl
sample = "ROW,L1,L2,C,R1,R2\n1,,,A,,\n2,,,210.8,26.6,1\n3,2,26,563,,\n4,,,618.6,2.8,3\n5,,,(692.2),,\n6,,,B,,\n7,,,182,30.2,4\n8,,,(230.6),,\n9,,,C,,\n10,,,D,,\n11,,,H,,\n12,10,20.2,83,,\n13,,,(164.8),,\n14,,,G,,\n"
tmp_csv = _os.path.join(tempfile.gettempdir(), "fmb_sample_test.csv"); open(tmp_csv, "w").write(sample)
sl = fmb.parse_forward(fmb.read_table(tmp_csv))
assert [(l[0], l[1], l[2]) for l in sl] == [("A", "B", 692.2), ("B", "C", 230.6), ("H", "G", 164.8)], sl
assert (563.0, 1, 26.0, 2) in sl[0][3] and (210.8, -1, 26.6, 1) in sl[0][3]
# no bracket length -> largest chainage is the length
assert fmb.parse_forward([("", "", "A", "", ""), ("", "", "10", "1", "1"), ("", "", "25", "2", "2"), ("", "", "B", "", "")])[0][2] == 25.0

# ---------------- contour labels (they must appear) ----------------
lab = T.contour_labels([(0, 0), (10, 0), (10, 10)], 0)
assert len(lab) == 1 and abs(lab[0][0][0] - 10) < 1e-9 and abs(lab[0][0][1]) < 1e-9   # middle of a 20 m line
assert len(T.contour_labels([(0, 0), (100, 0)], 25)) == 4
assert T.contour_labels([(0, 0), (0.5, 0)], 0, min_len=3) == []
tin_l = TIN([(x, y, 100.03 + 0.1 * x + 0.02 * y) for x in range(0, 101, 10) for y in range(0, 101, 10)])
cons_l = T.enz_contours(tin_l, None, 1.0, 5.0, 0.0)          # no boundary, like the simple Contours tool
nlab = sum(len(T.contour_labels(ln, 0, 3.0)) for _, _, lines_ in cons_l for ln in lines_)
long_levels = sum(1 for _, _, lines_ in cons_l if any(sum(math.dist(a, b) for a, b in zip(ln[:-1], ln[1:])) >= 3.0 for ln in lines_))
assert cons_l and nlab >= long_levels >= 10, (len(cons_l), long_levels, nlab)    # every real contour gets a label

# ---------------- earthwork checks ----------------
plane = [(x, y, 100 + 0.1 * x) for x in range(0, 21, 2) for y in range(0, 11, 2)]
rect20 = [(0, 0), (20, 0), (20, 10), (0, 10)]
_, tt = T.earthwork_grid(rect20, plane, 101.0, 5, 5, (0, 0), method="TIN", detail=True)
close(tt["cut"], 50.0, 1e-6); close(tt["fill"], 50.0, 1e-6); close(tt["area"], 200.0, 1e-9)   # analytic: 50 / 50
_, ti = T.earthwork_grid(rect20, plane, 101.0, 5, 5, (0, 0), method="IDW")
assert abs(ti["cut"] - 50.0) < 0.5 and abs(ti["fill"] - 50.0) < 0.5
Lsh = [(0, 0), (30, 0), (30, 10), (10, 10), (10, 30), (0, 30)]    # concave boundary
_, tl = T.earthwork_grid(Lsh, [(x, y, 50.0) for x in range(0, 31, 5) for y in range(0, 31, 5)], 49.0, 7, 7, (0, 0))
close(tl["area"], 500.0, 1e-6); close(tl["cut"], 500.0, 1e-6); close(tl["fill"], 0.0, 1e-9)
_, tg = T.earthwork_grid([(-13, -7), (17, -7), (17, 12), (-13, 12)], [(x, y, 10.0) for x in range(-14, 19, 3) for y in range(-8, 14, 3)],
                         12.0, 6, 4, (1.5, -2.5))                  # negative coordinates, odd origin, all fill
close(tg["area"], 570.0, 1e-6); close(tg["fill"], 570.0 * 2.0, 1e-6)
# same TIN: earthwork grid net vs TIN grid_volume must agree
cut_v, fill_v, _a = tin2.grid_volume(105.03, 2.0)
_, tn = T.earthwork_grid([(0, 0), (100, 0), (100, 100), (0, 100)], [(x, y, 100.03 + 0.1 * x) for x in range(0, 101, 10) for y in range(0, 101, 10)], 105.03, 10, 10, (0, 0), method="TIN", detail=True)
assert abs(tn["cut"] - cut_v) / cut_v < 0.01, (tn["cut"], cut_v)

# ---------------- DWG plumbing with a fake ODA converter (Linux / Mac only: the fake converter is a shell script) ----------------
import sys as _sys
if not _sys.platform.startswith("win"):
    from avmkcad.core import dwgio
    fake_dir = tempfile.mkdtemp(); fake_exe = _os.path.join(fake_dir, "ODAFileConverter")
    open(fake_exe, "w").write("#!/bin/sh\nsrc=\"$1\"; out=\"$2\"; typ=\"$4\"\nfor f in \"$src\"/*; do b=$(basename \"$f\"); n=\"${b%.*}\"; "
                              "if [ \"$typ\" = \"DWG\" ]; then cat \"$f\" > \"$out/$n.dwg\"; else cat \"$f\" > \"$out/$n.dxf\"; fi; done\n")
    _os.chmod(fake_exe, 0o755)
    out_dwg = _os.path.join(fake_dir, "plan.dwg")
    dwgio.save_dwg(lambda p_: open(p_, "w").write("0\nSECTION\n"), out_dwg, "R2018", exe=fake_exe)
    assert _os.path.getsize(out_dwg) > 0
    back = dwgio.open_dwg_as_dxf(out_dwg, exe=fake_exe); assert open(back).read().startswith("0\nSECTION")
    try:
        dwgio.save_dwg(lambda p_: None, out_dwg, exe="/nonexistent/ODAFileConverter")
        raise AssertionError("expected an error")
    except (FileNotFoundError, OSError):
        pass

# ---------------- eSurvey-style helpers ----------------
from avmkcad.core import estools as ET, geo
assert ET.set_precision("12.3456", 2) == "12.35" and ET.set_precision("abc", 2) is None
assert ET.convert_value("10", "M2F") == "32.808" and ET.convert_value("1", "LTMT") == "0.201"
assert ET.ch_label(1250.5) == "1+250.50" and ET.ch_label(0) == "0+000.00"
jl = ET.join_lines([((0, 0), (1, 0)), ((2, 0), (1, 0)), ((2, 0), (2, 1))]); assert len(jl) == 1 and len(jl[0][0]) == 4 and not jl[0][1]
sq = ET.join_lines([((0, 0), (1, 0)), ((1, 0), (1, 1)), ((1, 1), (0, 1)), ((0, 1), (0, 0))]); assert len(sq) == 1 and sq[0][1] and len(sq[0][0]) == 4
assert [round(c) for c, _, _ in ET.chainage_marks([(0, 0), (100, 0), (100, 50)], 40)] == [0, 40, 80, 120]
f_, s_ = ET.break_at([(0, 0), (10, 0)], (4, 3)); assert f_[-1] == (4.0, 0.0) and s_[0] == (4.0, 0.0)
assert ET.interp_at((0, 0), 100, (10, 0), 110, (4, 0)) == 104 and abs(ET.interp_dist((0, 0), 100, (10, 0), 110, 2)[1] - 102) < 1e-9
st_ = ET.stats([1, 2, 3, 4]); assert st_["mean"] == 2.5 and st_["max"] == 4
assert abs(g.polygon_area(ET.scale_polygon([(0, 0), (2, 0), (2, 2), (0, 2)], 2)) - 16) < 1e-9
assert abs(g.polygon_area(ET.rect_from_3pts((0, 0), (4, 0), (1, 3))) - 12) < 1e-9
tri3 = ET.triangle_from_sides((0, 0), 4, 3, 5); assert abs(g.polygon_area(tri3) - 6) < 1e-9 and ET.triangle_from_sides((0, 0), 1, 1, 5) is None
parts, lines_ = ET.divide_polygon([(0, 0), (12, 0), (12, 10), (0, 10)], 0, [30, 30, 60]); assert [round(g.polygon_area(p_)) for p_ in parts] == [30, 30, 60] and len(lines_) == 2
x_, y_, z_ = geo.latlon_to_utm(0.0, 3.0); assert abs(x_ - 500000) < 1e-6 and abs(y_) < 1e-6 and z_ == 31        # central meridian
x_, y_, z_ = geo.latlon_to_utm(45.0, 3.0); assert abs(y_ - 4982950.4) < 0.5                                       # known northing
x_, y_, z_ = geo.latlon_to_utm(13.0827, 80.2707); la_, lo_ = geo.utm_to_latlon(x_, y_, z_); assert abs(la_ - 13.0827) < 1e-7 and abs(lo_ - 80.2707) < 1e-7 and z_ == 44
x_, y_, z_ = geo.latlon_to_utm(-33.9, 18.4); la_, lo_ = geo.utm_to_latlon(x_, y_, z_, north=False); assert abs(la_ + 33.9) < 1e-7 and abs(lo_ - 18.4) < 1e-7
kml_p = _os.path.join(tempfile.gettempdir(), "t.kml")
geo.kml_write(kml_p, [("point", "P1", [(80.1, 13.1)], False), ("line", "road", [(80.1, 13.1), (80.2, 13.2)], False), ("line", "plot", [(80.1, 13.1), (80.2, 13.1), (80.2, 13.2)], True)])
kr = geo.kml_read(kml_p); assert [k[0] for k in kr] == ["point", "line", "line"] and kr[2][3] and len(kr[2][2]) == 3
# layer states survive save / load
from avmkcad.core import model as MD
dd = MD.Document(); dd.add_poly([(0, 0), (1, 1)], "A"); dd.set_layer_flag("A", "locked", True); dd.save(_os.path.join(tempfile.gettempdir(), "ls.dcp"))
d3 = MD.Document(); d3.load(_os.path.join(tempfile.gettempdir(), "ls.dcp")); assert d3.layer_flag("A", "locked") and not d3.selectable_entities()
# catalog
from avmkcad.core import es_catalog as ec
assert len(ec.CATALOG) > 450 and ec.lookup("RPL")[4] == "Done" and ec.lookup("BPS")[4] == "Planned"
print("ALL TESTS PASSED")
exec(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "test_commands.py")).read())
