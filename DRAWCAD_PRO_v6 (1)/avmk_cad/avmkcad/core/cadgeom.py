"""Geometry for the AutoCAD-style draw / modify commands (pure Python, no GUI).

Entity kinds (dicts):
  poly   : pts [(x,y)...], closed
  text   : p, text, h, rot (rad), center
  circle : c, r
  arc    : c, r, a0, a1 (degrees, counter-clockwise from a0 to a1)
Every entity also has: layer.
"""
import copy
import math

EPS = 1e-9


def dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def ang(a, b):
    return math.atan2(b[1] - a[1], b[0] - a[0])


def polar(p, a, d):
    return (p[0] + d * math.cos(a), p[1] + d * math.sin(a))


# ------------------------------------------------------------------ tessellation / segments
def arc_points(c, r, a0, a1, n=None):
    a0 = math.radians(a0)
    a1 = math.radians(a1)
    while a1 <= a0:
        a1 += 2 * math.pi
    sweep = a1 - a0
    n = n or max(8, int(sweep / (2 * math.pi) * 72))
    return [(c[0] + r * math.cos(a0 + sweep * i / n), c[1] + r * math.sin(a0 + sweep * i / n)) for i in range(n + 1)]


def circle_points(c, r, n=72):
    return [(c[0] + r * math.cos(2 * math.pi * i / n), c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n)]


def ent_points(e):
    """Vertices describing the entity as a polyline (arcs / circles tessellated). Returns (pts, closed)."""
    k = e["kind"]
    if k == "poly":
        return e["pts"], bool(e.get("closed"))
    if k == "circle":
        return circle_points(e["c"], e["r"]), True
    if k == "arc":
        return arc_points(e["c"], e["r"], e["a0"], e["a1"]), False
    return [], False


def ent_segments(e):
    pts, closed = ent_points(e)
    n = len(pts)
    out = [(pts[i], pts[i + 1]) for i in range(n - 1)]
    if closed and n > 2:
        out.append((pts[-1], pts[0]))
    return out


def bbox(e):
    if e["kind"] == "text":
        h = e.get("h", 1.0)
        w = len(e["text"]) * h * 0.6
        x, y = e["p"]
        if e.get("center"):
            return (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        return (x, y, x + w, y + h)
    if e["kind"] == "circle":
        c, r = e["c"], e["r"]
        return (c[0] - r, c[1] - r, c[0] + r, c[1] + r)
    pts, _ = ent_points(e)
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


# ------------------------------------------------------------------ transforms (in place)
def _map_pts(e, fn):
    k = e["kind"]
    if k == "poly":
        e["pts"] = [fn(p) for p in e["pts"]]
    elif k == "text":
        e["p"] = fn(e["p"])
    else:
        e["c"] = fn(e["c"])


def translate(e, dx, dy):
    _map_pts(e, lambda p: (p[0] + dx, p[1] + dy))


def _rot(p, base, a):
    c, s = math.cos(a), math.sin(a)
    x, y = p[0] - base[0], p[1] - base[1]
    return (base[0] + x * c - y * s, base[1] + x * s + y * c)


def rotate(e, base, deg):
    a = math.radians(deg)
    _map_pts(e, lambda p: _rot(p, base, a))
    if e["kind"] == "text":
        e["rot"] = (e.get("rot", 0.0) + a) % (2 * math.pi)
    elif e["kind"] == "arc":
        e["a0"] = (e["a0"] + deg) % 360
        e["a1"] = (e["a1"] + deg) % 360


def scale(e, base, f):
    _map_pts(e, lambda p: (base[0] + (p[0] - base[0]) * f, base[1] + (p[1] - base[1]) * f))
    if e["kind"] in ("circle", "arc"):
        e["r"] *= f
    elif e["kind"] == "text":
        e["h"] = e.get("h", 1.0) * f


def _reflect(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
    fx, fy = a[0] + t * dx, a[1] + t * dy
    return (2 * fx - p[0], 2 * fy - p[1])


def mirror(e, a, b):
    _map_pts(e, lambda p: _reflect(p, a, b))
    la = math.degrees(ang(a, b))
    if e["kind"] == "arc":
        n0 = (2 * la - e["a1"]) % 360
        n1 = (2 * la - e["a0"]) % 360
        e["a0"], e["a1"] = n0, n1
    elif e["kind"] == "text":
        e["rot"] = (2 * math.radians(la) - e.get("rot", 0.0)) % (2 * math.pi)


def clone(e):
    return copy.deepcopy(e)


# ------------------------------------------------------------------ distances / picking
def _pt_seg_dist(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 < EPS:
        return dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
    return dist(p, (a[0] + t * dx, a[1] + t * dy))


def _in_arc(a_deg, a0, a1):
    a_deg, a0, a1 = a_deg % 360, a0 % 360, a1 % 360
    if a0 <= a1:
        return a0 - 1e-9 <= a_deg <= a1 + 1e-9
    return a_deg >= a0 - 1e-9 or a_deg <= a1 + 1e-9


def dist_to_entity(e, p):
    k = e["kind"]
    if k == "circle":
        return abs(dist(p, e["c"]) - e["r"])
    if k == "arc":
        a = math.degrees(ang(e["c"], p))
        if _in_arc(a, e["a0"], e["a1"]):
            return abs(dist(p, e["c"]) - e["r"])
        pts = arc_points(e["c"], e["r"], e["a0"], e["a1"], 2)
        return min(dist(p, pts[0]), dist(p, pts[-1]))
    if k == "text":
        x0, y0, x1, y1 = bbox(e)
        dx = max(x0 - p[0], 0, p[0] - x1)
        dy = max(y0 - p[1], 0, p[1] - y1)
        return math.hypot(dx, dy)
    segs = ent_segments(e)
    if not segs:
        return dist(p, e["pts"][0]) if e["pts"] else 1e99
    return min(_pt_seg_dist(p, a, b) for a, b in segs)


def pick(entities, p, tol):
    best, bd = None, tol
    for e in entities:
        d = dist_to_entity(e, p)
        if d <= bd:
            best, bd = e, d
    return best


def window_select(entities, win, crossing=False):
    x0, y0, x1, y1 = win
    out = []
    for e in entities:
        bx0, by0, bx1, by1 = bbox(e)
        if crossing:
            if bx1 >= x0 and bx0 <= x1 and by1 >= y0 and by0 <= y1:
                out.append(e)
        elif bx0 >= x0 and bx1 <= x1 and by0 >= y0 and by1 <= y1:
            out.append(e)
    return out


# ------------------------------------------------------------------ intersections
def seg_intersect(a, b, c, d):
    """Segment-segment intersection. Returns (point, t, u) with t on a-b, u on c-d, or None."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den
    u = ((c[0] - a[0]) * ry - (c[1] - a[1]) * rx) / den
    if -1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9:
        return (a[0] + t * rx, a[1] + t * ry), t, u
    return None


def line_intersect(a, b, c, d):
    """Infinite line - line intersection or None if parallel."""
    rx, ry = b[0] - a[0], b[1] - a[1]
    sx, sy = d[0] - c[0], d[1] - c[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * sy - (c[1] - a[1]) * sx) / den
    return (a[0] + t * rx, a[1] + t * ry)


# ------------------------------------------------------------------ object snap
def snap(entities, points, p, tol, modes=("END", "MID", "CEN", "NODE", "INT")):
    """Nearest object-snap point within tol. Returns (point, kind) or None."""
    cands = []
    near = []
    for e in entities:
        x0, y0, x1, y1 = bbox(e)
        if x0 - tol > p[0] or x1 + tol < p[0] or y0 - tol > p[1] or y1 + tol < p[1]:
            continue
        near.append(e)
        k = e["kind"]
        if k == "poly":
            pts = e["pts"]
            if "END" in modes:
                cands += [(q, "END") for q in pts]
            if "MID" in modes:
                n = len(pts)
                rng = n if e.get("closed") else n - 1
                for i in range(rng):
                    a, b = pts[i], pts[(i + 1) % n]
                    cands.append((((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), "MID"))
        elif k == "circle":
            if "CEN" in modes:
                cands.append((e["c"], "CEN"))
            if "END" in modes:
                c, r = e["c"], e["r"]
                cands += [((c[0] + r, c[1]), "QUA"), ((c[0] - r, c[1]), "QUA"),
                          ((c[0], c[1] + r), "QUA"), ((c[0], c[1] - r), "QUA")]
        elif k == "arc":
            if "CEN" in modes:
                cands.append((e["c"], "CEN"))
            if "END" in modes:
                pp = arc_points(e["c"], e["r"], e["a0"], e["a1"], 2)
                cands += [(pp[0], "END"), (pp[-1], "END")]
        elif k == "text" and "NODE" in modes:
            cands.append((e["p"], "INS"))
    if "NODE" in modes:
        cands += [((q["x"], q["y"]), "NODE") for q in points
                  if abs(q["x"] - p[0]) <= tol and abs(q["y"] - p[1]) <= tol]
    if "INT" in modes and len(near) <= 60:
        segs = [(s, i) for i, e in enumerate(near) for s in ent_segments(e)]
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                if segs[i][1] == segs[j][1]:
                    continue
                r = seg_intersect(segs[i][0][0], segs[i][0][1], segs[j][0][0], segs[j][0][1])
                if r:
                    cands.append((r[0], "INT"))
    best = None
    for q, kind in cands:
        d = dist(q, p)
        if d <= tol and (best is None or d < best[0]):
            best = (d, q, kind)
    return (best[1], best[2]) if best else None


# ------------------------------------------------------------------ offset
def offset_entity(e, d, side_pt):
    """New entity offset by distance d towards side_pt, or None."""
    k = e["kind"]
    if k in ("circle", "arc"):
        r = e["r"] + d if dist(side_pt, e["c"]) > e["r"] else e["r"] - d
        if r <= EPS:
            return None
        n = clone(e)
        n["r"] = r
        return n
    if k != "poly":
        return None
    pts = [p for i, p in enumerate(e["pts"]) if i == 0 or dist(p, e["pts"][i - 1]) > EPS]
    closed = bool(e.get("closed"))
    if closed and len(pts) > 1 and dist(pts[0], pts[-1]) < EPS:
        pts = pts[:-1]
    if len(pts) < 2:
        return None
    n = len(pts)
    segs = [(pts[i], pts[(i + 1) % n]) for i in range(n if closed else n - 1)]
    best = min(segs, key=lambda s: _pt_seg_dist(side_pt, s[0], s[1]))
    cr = (best[1][0] - best[0][0]) * (side_pt[1] - best[0][1]) - (best[1][1] - best[0][1]) * (side_pt[0] - best[0][0])
    sgn = 1.0 if cr > 0 else -1.0
    lines = []
    for a, b in segs:
        L = dist(a, b)
        nx, ny = -(b[1] - a[1]) / L, (b[0] - a[0]) / L
        lines.append(((a[0] + sgn * d * nx, a[1] + sgn * d * ny), (b[0] + sgn * d * nx, b[1] + sgn * d * ny)))
    if closed:
        out = []
        for i in range(n):
            l1, l2 = lines[i - 1], lines[i]
            out.append(line_intersect(l1[0], l1[1], l2[0], l2[1]) or l2[0])
    else:
        out = [lines[0][0]]
        for i in range(1, len(lines)):
            l1, l2 = lines[i - 1], lines[i]
            out.append(line_intersect(l1[0], l1[1], l2[0], l2[1]) or l2[0])
        out.append(lines[-1][1])
    new = clone(e)
    new["pts"] = out
    return new


# ------------------------------------------------------------------ explode / trim / extend / fillet
def explode(e):
    """Polyline -> list of 2-point line entities."""
    if e["kind"] != "poly" or len(e["pts"]) <= 2:
        return [e]
    out = []
    for a, b in ent_segments(e):
        n = clone(e)
        n["pts"] = [a, b]
        n["closed"] = False
        out.append(n)
    return out


def trim_line(e, cutters, pick_pt):
    """Trim a 2-point line at the pick point. cutters = list of entities (e itself is ignored).
    Returns list of remaining (p, q) pieces, or None when there is nothing to trim against."""
    a, b = e["pts"][0], e["pts"][1]
    L = dist(a, b)
    if L < EPS:
        return None
    ts = []
    for c in cutters:
        if c is e:
            continue
        for s0, s1 in ent_segments(c):
            r = seg_intersect(a, b, s0, s1)
            if r and 1e-7 < r[1] < 1 - 1e-7:
                ts.append(r[1])
    if not ts:
        return None
    tp = max(0.0, min(1.0, ((pick_pt[0] - a[0]) * (b[0] - a[0]) + (pick_pt[1] - a[1]) * (b[1] - a[1])) / (L * L)))
    lo = max([t for t in ts if t < tp], default=None)
    hi = min([t for t in ts if t > tp], default=None)
    if lo is None and hi is None:
        return None
    at = lambda t: (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
    pieces = []
    if lo is not None:
        pieces.append((a, at(lo)))
    if hi is not None:
        pieces.append((at(hi), b))
    return pieces


def extend_line(e, boundaries, pick_pt):
    """Extend the end of a 2-point line nearest the pick until it meets a boundary. Returns new pts or None."""
    a, b = e["pts"][0], e["pts"][1]
    end_is_b = dist(pick_pt, b) <= dist(pick_pt, a)
    far, near = (a, b) if end_is_b else (b, a)
    d = (near[0] - far[0], near[1] - far[1])
    L = math.hypot(*d)
    if L < EPS:
        return None
    far_pt = (near[0] + d[0] / L * 1e7, near[1] + d[1] / L * 1e7)
    best = None
    for c in boundaries:
        if c is e:
            continue
        for s0, s1 in ent_segments(c):
            r = seg_intersect(near, far_pt, s0, s1)
            if r:
                dd = dist(near, r[0])
                if dd > 1e-7 and (best is None or dd < best[0]):
                    best = (dd, r[0])
    if not best:
        return None
    return [a, best[1]] if end_is_b else [best[1], b]


def fillet_lines(e1, e2, p1, p2, radius):
    """Fillet two 2-point lines (radius 0 = sharp corner). Returns (pts1, pts2, arc_entity|None) or None."""
    a1, b1 = e1["pts"]
    a2, b2 = e2["pts"]
    P = line_intersect(a1, b1, a2, b2)
    if P is None:
        return None

    def keep_dir(a, b, pk):
        # direction from P towards the picked side of the line
        t = ((pk[0] - P[0]) * (b[0] - a[0]) + (pk[1] - P[1]) * (b[1] - a[1]))
        d = (b[0] - a[0], b[1] - a[1]) if t >= 0 else (a[0] - b[0], a[1] - b[1])
        L = math.hypot(*d)
        return (d[0] / L, d[1] / L)

    u1, u2 = keep_dir(a1, b1, p1), keep_dir(a2, b2, p2)

    def rebuild(a, b, u, T):
        # keep the end lying in direction u from P, replace the other end with T
        kept = a if ((a[0] - P[0]) * u[0] + (a[1] - P[1]) * u[1]) > ((b[0] - P[0]) * u[0] + (b[1] - P[1]) * u[1]) else b
        return [T, kept] if kept is b else [kept, T]

    if radius <= EPS:
        return rebuild(a1, b1, u1, P), rebuild(a2, b2, u2, P), None
    cosang = max(-1.0, min(1.0, u1[0] * u2[0] + u1[1] * u2[1]))
    theta = math.acos(cosang)
    if theta < 1e-6 or abs(theta - math.pi) < 1e-6:
        return None
    t = radius / math.tan(theta / 2)
    T1 = (P[0] + u1[0] * t, P[1] + u1[1] * t)
    T2 = (P[0] + u2[0] * t, P[1] + u2[1] * t)
    bis = (u1[0] + u2[0], u1[1] + u2[1])
    bl = math.hypot(*bis)
    cd = radius / math.sin(theta / 2)
    C = (P[0] + bis[0] / bl * cd, P[1] + bis[1] / bl * cd)
    s1 = math.degrees(ang(C, T1)) % 360
    s2 = math.degrees(ang(C, T2)) % 360
    a0, a1_ = (s1, s2) if ((s2 - s1) % 360) <= 180 else (s2, s1)
    arc = {"kind": "arc", "c": C, "r": radius, "a0": a0, "a1": a1_, "layer": e1["layer"]}
    return rebuild(a1, b1, u1, T1), rebuild(a2, b2, u2, T2), arc


# ------------------------------------------------------------------ construction helpers
def arc_from_3pts(p1, p2, p3):
    """Circle arc through three points. Returns dict(c, r, a0, a1) or None if collinear."""
    ax, ay = p1
    bx, by = p2
    cx, cy = p3
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return None
    ux = ((ax * ax + ay * ay) * (by - cy) + (bx * bx + by * by) * (cy - ay) + (cx * cx + cy * cy) * (ay - by)) / d
    uy = ((ax * ax + ay * ay) * (cx - bx) + (bx * bx + by * by) * (ax - cx) + (cx * cx + cy * cy) * (bx - ax)) / d
    c = (ux, uy)
    r = dist(c, p1)
    a1 = math.degrees(ang(c, p1)) % 360
    a2 = math.degrees(ang(c, p2)) % 360
    a3 = math.degrees(ang(c, p3)) % 360
    ccw = ((a2 - a1) % 360) < ((a3 - a1) % 360)
    return {"c": c, "r": r, "a0": a1, "a1": a3} if ccw else {"c": c, "r": r, "a0": a3, "a1": a1}


def regular_polygon(center, n, radius_pt):
    r = dist(center, radius_pt)
    a0 = ang(center, radius_pt)
    return [polar(center, a0 + 2 * math.pi * i / n, r) for i in range(n)]


def parse_point(text, base=None):
    """'x,y' | '@dx,dy' | 'dist<angle' (or '@dist<angle'). Returns (x, y) or None."""
    t = text.strip().replace(" ", "")
    rel = t.startswith("@")
    if rel:
        t = t[1:]
    try:
        if "<" in t:
            d, a = t.split("<")
            org = base if (rel and base) else (0.0, 0.0)
            return polar(org, math.radians(float(a)), float(d))
        if "," in t:
            x, y = t.split(",")[:2]
            x, y = float(x), float(y)
            if rel and base:
                return (base[0] + x, base[1] + y)
            return (x, y)
    except ValueError:
        return None
    return None
