"""Ports of the user's AutoLISP tools: area labels (A1/A2/A3), AV, AD, SD, EQCALC, ENZ contours."""
import math
import re

from avmkcad.core import geometry as G

CENT = G.CENT_M2
ACRE = G.ACRE_M2


# ------------------------------------------------------------------ geometry helpers
def point_in_poly(pt, verts):
    x, y = pt
    inside = False
    j = len(verts) - 1
    for i in range(len(verts)):
        xi, yi = verts[i]
        xj, yj = verts[j]
        if (yi > y) != (yj > y) and x < xi + (xj - xi) / (yj - yi) * (y - yi):
            inside = not inside
        j = i
    return inside


def signed_area(pts):
    s = 0.0
    for i in range(len(pts)):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % len(pts)]
        s += x1 * y2 - x2 * y1
    return s / 2.0


def is_convex(pts):
    n = len(pts)
    sign = 0
    for i in range(n):
        a, b, c = pts[i], pts[(i + 1) % n], pts[(i + 2) % n]
        cr = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        if abs(cr) < 1e-12:
            continue
        s = 1 if cr > 0 else -1
        if sign and s != sign:
            return False
        sign = s
    return True


def clip_rect(poly, xmin, ymin, xmax, ymax):
    for n, t in (((-1, 0), -xmin), ((1, 0), xmax), ((0, -1), -ymin), ((0, 1), ymax)):
        if len(poly) < 3:
            return []
        poly = G.clip_halfplane(poly, n, t)
    return poly


def clip_convex(subject, clip):
    """Clip polygon `subject` to convex polygon `clip`."""
    c = list(clip)
    if signed_area(c) < 0:
        c.reverse()
    out = list(subject)
    for i in range(len(c)):
        a, b = c[i], c[(i + 1) % len(c)]
        if not out:
            return []
        inp, out = out, []
        s = inp[-1]
        for e in inp:
            fs = (b[0] - a[0]) * (s[1] - a[1]) - (b[1] - a[1]) * (s[0] - a[0])
            fe = (b[0] - a[0]) * (e[1] - a[1]) - (b[1] - a[1]) * (e[0] - a[0])
            if fe >= 0:
                if fs < 0:
                    out.append(_isect(s, e, fs, fe))
                out.append(e)
            elif fs >= 0:
                out.append(_isect(s, e, fs, fe))
            s = e
    return out


def _isect(s, e, fs, fe):
    t = fs / (fs - fe)
    return (s[0] + t * (e[0] - s[0]), s[1] + t * (e[1] - s[1]))


def segment_clip(p, q, poly):
    """Parts of segment p-q that lie inside polygon."""
    rx, ry = q[0] - p[0], q[1] - p[1]
    ts = [0.0, 1.0]
    n = len(poly)
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        sx, sy = b[0] - a[0], b[1] - a[1]
        den = rx * sy - ry * sx
        if abs(den) < 1e-14:
            continue
        t = ((a[0] - p[0]) * sy - (a[1] - p[1]) * sx) / den
        u = ((a[0] - p[0]) * ry - (a[1] - p[1]) * rx) / den
        if 0.0 <= t <= 1.0 and 0.0 <= u <= 1.0:
            ts.append(t)
    ts = sorted(set(round(t, 12) for t in ts))
    out = []
    for t0, t1 in zip(ts[:-1], ts[1:]):
        if t1 - t0 < 1e-10:
            continue
        tm = (t0 + t1) / 2
        m = (p[0] + tm * rx, p[1] + tm * ry)
        if point_in_poly(m, poly):
            out.append(((p[0] + t0 * rx, p[1] + t0 * ry), (p[0] + t1 * rx, p[1] + t1 * ry)))
    return out


# ------------------------------------------------------------------ A1 / A2 / A3 area labels
def area_label(sqm, choice="SQM"):
    c = (choice or "SQM").upper()
    if c == "CENT":
        return f"{sqm / CENT:.2f} cents"
    if c == "ACRE":
        return f"{sqm / ACRE:.6f} acres"
    if c == "ALL":
        return f"{sqm:.3f} Sq.m  |  {sqm / CENT:.2f} cents  |  {sqm / ACRE:.6f} acres"
    return f"{sqm:.3f} Sq.m"


# ------------------------------------------------------------------ AV (avg / min / max)
_FLOAT = re.compile(r"[-+]?\d*\.?\d+")


def text_number(s):
    s = (s or "").strip()
    try:
        return float(s)
    except ValueError:
        m = _FLOAT.search(s)
        return float(m.group()) if m else None


def av_stats(values):
    if not values:
        return None
    return {"count": len(values), "min": min(values), "max": max(values),
            "avg": sum(values) / len(values), "sum": sum(values)}


# ------------------------------------------------------------------ AD (automatic dimension)
def feet_inches(mm):
    total = int(mm / 25.4)
    return f"{total // 12}'{total - (total // 12) * 12}\""


def dim_text(length_m):
    return f"{length_m:.2f} m ({feet_inches(length_m * 1000.0)})"


def readable_rot(ang):
    tw = 2 * math.pi
    r = ang % tw
    if math.pi / 2 + 1e-6 < r <= 1.5 * math.pi + 1e-6:
        r += math.pi
    return r % tw


def segment_dims(pts, closed, h):
    """[(position, rotation_rad, text)] one per straight segment, text just outside the figure."""
    n = len(pts)
    rng = n if closed else n - 1
    outward_right = closed and signed_area(pts) > 0  # CCW polygon: outside is to the right
    out = []
    for i in range(rng):
        a, b = pts[i], pts[(i + 1) % n]
        d = math.dist(a, b)
        if d < 1e-9:
            continue
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        side = ang - math.pi / 2 if outward_right else ang + math.pi / 2
        mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        pos = (mid[0] + math.cos(side) * h * 0.9, mid[1] + math.sin(side) * h * 0.9)
        out.append((pos, readable_rot(ang), dim_text(d)))
    return out


# ------------------------------------------------------------------ SD (subdivision into equal plots)
def _cut_segments(poly, axis, value):
    """Segments of the line x=value (axis 'X') or y=value (axis 'Y') inside polygon."""
    xs = []
    n = len(poly)
    k = 0 if axis == "X" else 1
    o = 1 - k
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        fa, fb = a[k] - value, b[k] - value
        if (fa < 0 <= fb) or (fb < 0 <= fa):
            t = fa / (fa - fb)
            xs.append(a[o] + t * (b[o] - a[o]))
    xs.sort()
    segs = []
    for i in range(0, len(xs) - 1, 2):
        if xs[i + 1] - xs[i] > 1e-9:
            if axis == "X":
                segs.append(((value, xs[i]), (value, xs[i + 1])))
            else:
                segs.append(((xs[i], value), (xs[i + 1], value)))
    return segs


def subdivide_equal(poly, target_m2, start="LEFT", max_plots=500):
    """Cut a polygon into plots of target area with straight cut lines, sweeping from one side.
    start: LEFT, RIGHT, BOTTOM or TOP. Returns (plots, cut_lines, balance_plot_index)."""
    start = start.upper()
    axis = "X" if start in ("LEFT", "RIGHT") else "Y"
    k = 0 if axis == "X" else 1
    from_low = start in ("LEFT", "BOTTOM")
    cur = list(poly)
    plots, lines = [], []
    tol = max(0.01, target_m2 * 0.001)
    while len(plots) < max_plots:
        rem = G.polygon_area(cur)
        if rem <= target_m2 + tol:
            plots.append(cur)
            break
        vals = [p[k] for p in cur]
        lo, hi = min(vals), max(vals)
        for _ in range(70):
            mid = (lo + hi) / 2
            if from_low:
                a = G.polygon_area(_side(cur, k, mid, True))
                if a < target_m2:
                    lo = mid
                else:
                    hi = mid
            else:
                a = G.polygon_area(_side(cur, k, mid, False))
                if a > target_m2:
                    lo = mid
                else:
                    hi = mid
        cut = (lo + hi) / 2
        piece = _side(cur, k, cut, from_low)
        nxt = _side(cur, k, cut, not from_low)
        if len(piece) < 3 or len(nxt) < 3 or G.polygon_area(piece) < 1e-6:
            plots.append(cur)
            break
        lines += _cut_segments(cur, axis, cut)
        plots.append(piece)
        cur = nxt
    return plots, lines


def _side(poly, k, value, low_side):
    n = [0.0, 0.0]
    if low_side:
        n[k] = 1.0
        return G.clip_halfplane(poly, tuple(n), value)
    n[k] = -1.0
    return G.clip_halfplane(poly, tuple(n), -value)


# ------------------------------------------------------------------ EQCALC (grid earthwork)
def idw(x, y, pts):
    """Inverse-distance-squared from up to four nearest (x, y, z) points."""
    import heapq
    ranked = heapq.nsmallest(4, [((x - p[0]) ** 2 + (y - p[1]) ** 2, i, p) for i, p in enumerate(pts)])
    if not ranked:
        return None
    ranked = [(d2, p) for d2, _, p in ranked]
    if ranked[0][0] < 1e-12:
        return ranked[0][1][2]
    num = den = 0.0
    for d2, p in ranked[:4]:
        d2 = max(1e-12, d2)
        num += p[2] / d2
        den += 1.0 / d2
    return num / den if den > 0 else None


def poly_avg_level(poly, pts):
    """Area-weighted average ground level over a fan triangulation of the clipped cell."""
    if len(poly) < 3:
        return None
    p0 = poly[0]
    total = weighted = 0.0
    z0 = idw(p0[0], p0[1], pts)
    for i in range(1, len(poly) - 1):
        q, r = poly[i], poly[i + 1]
        area = abs((q[0] - p0[0]) * (r[1] - p0[1]) - (q[1] - p0[1]) * (r[0] - p0[0])) / 2.0
        z1, z2 = idw(q[0], q[1], pts), idw(r[0], r[1], pts)
        if None not in (z0, z1, z2) and area > 1e-12:
            weighted += area * (z0 + z1 + z2) / 3.0
            total += area
    return weighted / total if total > 1e-12 else None


def _inside_fully(boundary, x, y, dx, dy):
    """True when the whole cell lies inside the boundary (corners inside, no boundary vertex inside the cell)."""
    for cx, cy in ((x, y), (x + dx, y), (x + dx, y + dy), (x, y + dy)):
        if not point_in_poly((cx, cy), boundary):
            return False
    return not any(x < px < x + dx and y < py < y + dy for px, py in boundary)


def earthwork_grid(boundary, gl_pts, flevel, dx, dy, origin, method="TIN", sub=4, detail=False):
    """Grid earthwork inside a boundary.
    Each cell is clipped to the boundary and split into sub x sub pieces; the ground level of a piece is read
    at its centroid (TIN = linear interpolation of the survey points, IDW = inverse distance of the 4 nearest
    points as in the AutoLISP version). Cell ground level = area-weighted average.
    detail=False : cell is CUT or FILL by the sign of its average level (grid / average-depth method)
    detail=True  : cut and fill are summed piece by piece inside the cell
    Returns (rows, totals)."""
    tin = None
    if str(method).upper().startswith("T"):
        try:
            from avmkcad.core.tin import TIN
            tin = TIN(gl_pts)
        except Exception:
            tin = None

    def gl_at(px, py):
        z = tin.elevation(px, py) if tin else None
        return z if z is not None else idw(px, py, gl_pts)

    xs = [p[0] for p in boundary]
    ys = [p[1] for p in boundary]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    ox, oy = origin
    x = ox + int((minx - ox) / dx) * dx
    if x > minx:
        x -= dx
    sub = max(1, int(sub))
    sx, sy = dx / sub, dy / sub
    rows, serial = [], 0
    tc = tf = 0.0
    full = part = 0
    while x < maxx:
        y = oy + int((miny - oy) / dy) * dy
        if y > miny:
            y -= dy
        while y < maxy:
            inside = _inside_fully(boundary, x, y, dx, dy)
            A = W = cut_d = fill_d = 0.0
            for i in range(sub):
                for j in range(sub):
                    x0, y0 = x + i * sx, y + j * sy
                    if inside:
                        a, c = sx * sy, (x0 + sx / 2, y0 + sy / 2)
                    else:
                        sp = clip_rect(boundary, x0, y0, x0 + sx, y0 + sy)
                        if len(sp) < 3:
                            continue
                        a = G.polygon_area(sp)
                        if a < 1e-12:
                            continue
                        c = G.centroid(sp)
                    z = gl_at(c[0], c[1])
                    if z is None:
                        continue
                    A += a
                    W += a * z
                    cut_d += a * max(0.0, z - flevel)
                    fill_d += a * max(0.0, flevel - z)
            if A > 1e-10:
                agl = W / A
                if detail:
                    cut, fill = cut_d, fill_d
                else:
                    cut, fill = A * max(0.0, agl - flevel), A * max(0.0, flevel - agl)
                serial += 1
                tc += cut
                tf += fill
                if abs(A - dx * dy) < 1e-7 * max(1.0, dx * dy):
                    full += 1
                else:
                    part += 1
                cell = clip_rect(boundary, x, y, x + dx, y + dy) if not inside else \
                    [(x, y), (x + dx, y), (x + dx, y + dy), (x, y + dy)]
                rows.append({"no": serial, "x": x, "y": y, "gl": agl, "fl": flevel, "area": A,
                             "cut": cut, "fill": fill, "net": cut - fill, "poly": cell,
                             "centroid": G.centroid(cell) if len(cell) >= 3 else (x + dx / 2, y + dy / 2)})
            y += dy
        x += dx
    return rows, {"cut": tc, "fill": tf, "net": tc - tf, "cells": serial, "full": full, "partial": part,
                  "area": sum(r["area"] for r in rows)}


# ------------------------------------------------------------------ ENZ contours
def _levels(minz, maxz, steps):
    levs = []
    for step in steps:
        if step <= 0:
            continue
        first = step * int(minz / step)
        count = 1 + int((maxz - first) / step)
        for i in range(count):
            lv = first + i * step
            if not any(abs(v - lv) < 1e-7 for v in levs):
                levs.append(lv)
    return sorted(levs)


def _is_mult(level, step):
    return step > 0 and abs(level / step - round(level / step)) < 1e-6


def enz_contours(tin, boundary, minor, major, custom=0.0):
    """Returns [(level, kind, [polyline, ...])]; kind = MAJOR / MINOR / CUSTOM. Clipped to boundary."""
    from avmkcad.core.tin import join_segments
    levs = _levels(tin.zmin, tin.zmax, [minor, major] + ([custom] if custom > 0 else []))
    out = []
    for level in levs:
        if _is_mult(level, major):
            kind = "MAJOR"
        elif custom > 0 and _is_mult(level, custom):
            kind = "CUSTOM"
        else:
            kind = "MINOR"
        segs = []
        for t in tin.tris:
            a, b, c = (tin.pts[i] for i in t)
            ips = []
            for e1, e2 in ((a, b), (b, c), (c, a)):
                if min(e1[2], e2[2]) <= level < max(e1[2], e2[2]):
                    s = (level - e1[2]) / (e2[2] - e1[2])
                    ips.append((e1[0] + s * (e2[0] - e1[0]), e1[1] + s * (e2[1] - e1[1])))
            if len(ips) == 2:
                if boundary:
                    segs += segment_clip(ips[0], ips[1], boundary)
                else:
                    segs.append((ips[0], ips[1]))
        if segs:
            out.append((level, kind, join_segments(segs)))
    return out


def contour_labels(line, spacing, min_len=0.0):
    """[(pos, rot)] label positions along a polyline.
    spacing <= 0: one label in the middle of the line; otherwise one every `spacing` (first at half spacing).
    Lines shorter than min_len get no label."""
    if len(line) < 2:
        return []
    segs = []
    tot = 0.0
    for a, b in zip(line[:-1], line[1:]):
        d = math.dist(a, b)
        segs.append((a, b, d, tot))
        tot += d
    if tot < 1e-9 or tot < min_len:
        return []
    if spacing <= 0:
        marks = [tot / 2]
    else:
        marks = [spacing / 2 + i * spacing for i in range(int(max(0.0, tot - spacing / 2) / spacing) + 1)]
        marks = [m for m in marks if m <= tot]
        if not marks:
            marks = [tot / 2]
    out = []
    for m in marks:
        for a, b, d, s0 in segs:
            if m <= s0 + d + 1e-9:
                t = 0 if d == 0 else (m - s0) / d
                ang = math.atan2(b[1] - a[1], b[0] - a[0])
                out.append(((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])), readable_rot(ang)))
                break
    return out


def spot_levels(tin, boundary, step):
    xs = [p[0] for p in boundary]
    ys = [p[1] for p in boundary]
    out = []
    x = step * int(min(xs) / step)
    while x <= max(xs):
        y = step * int(min(ys) / step)
        while y <= max(ys):
            if point_in_poly((x, y), boundary):
                z = tin.elevation(x, y)
                if z is not None:
                    out.append((x, y, z))
            y += step
        x += step
    return out


def _clip_z(poly, z0, above):
    if not poly:
        return []
    inside = (lambda p: p[2] >= z0) if above else (lambda p: p[2] <= z0)
    out = []
    s = poly[-1]
    for e in poly:
        if inside(e):
            if not inside(s):
                out.append(_zint(s, e, z0))
            out.append(e)
        elif inside(s):
            out.append(_zint(s, e, z0))
        s = e
    return out


def _zint(a, b, z0):
    t = (z0 - a[2]) / (b[2] - a[2])
    return (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), z0)


def band_areas(tin, boundary, interval):
    """Area between successive levels inside the boundary. Exact for convex boundaries,
    centroid-in-boundary estimate otherwise. Returns [(low, high, area, method)]."""
    convex = is_convex(boundary)
    out = []
    low = interval * int(tin.zmin / interval)
    if low > tin.zmin:
        low -= interval
    while low < tin.zmax:
        high = low + interval
        area = 0.0
        for t in tin.tris:
            tri = [tin.pts[i] for i in t]
            poly = _clip_z(_clip_z(list(tri), low, True), high, False)
            if len(poly) < 3:
                continue
            p2 = [(p[0], p[1]) for p in poly]
            if convex:
                p2 = clip_convex(p2, boundary)
                if len(p2) >= 3:
                    area += G.polygon_area(p2)
            else:
                c = G.centroid(p2)
                if point_in_poly(c, boundary):
                    area += G.polygon_area(p2)
        out.append((low, high, area, "Exact (convex boundary)" if convex else "Centroid boundary estimate"))
        low = high
    return out
