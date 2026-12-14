"""Pure helpers for the eSurvey-style utility commands (text, polyline, measure, interpolate, convert)."""
import math
import re

from avmkcad.core import geometry as G

LINK_M = 0.201168          # 1 link  = 0.201168 m
CHAIN_M = 20.1168          # 1 chain = 100 links = 20.1168 m
CONVERT = {"M2F": 3.280839895, "FTOM": 0.3048, "SMTSF": 10.7639104167, "SM2SY": 1.19599004630,
           "LTMT": LINK_M, "CTMT": CHAIN_M}
_NUM = re.compile(r"^\s*[-+]?(?:\d+\.?\d*|\.\d+)\s*$")


# ---------------------------------------------------------------- text
def is_number(s):
    return bool(_NUM.match(s or ""))


def set_precision(s, n):
    return f"{float(s):.{n}f}" if is_number(s) else None


def round_step(x, step=0.005):
    return round(round(x / step) * step, 6)


def change_case(s, mode):
    m = mode.lower()
    if m.startswith("i"):
        return s.title()
    if m.startswith("c"):
        return s.upper()
    return s.lower()


def convert_value(s, key):
    return f"{float(s) * CONVERT[key.upper()]:.3f}" if is_number(s) else None


def add_value(s, v):
    if not is_number(s):
        return None
    dec = len(s.strip().split(".")[1]) if "." in s.strip() else 0
    return f"{float(s) + v:.{max(dec, 0)}f}"


def split_text(s):
    return [t for t in re.split(r"[\s,;]+", s.strip()) if t]


# ---------------------------------------------------------------- polylines
def reverse(pts):
    return list(pts)[::-1]


def join_lines(segs, tol=1e-6):
    """segs = [(a, b)] -> [(pts, closed)] by joining end points."""
    key = lambda p: (round(p[0] / tol), round(p[1] / tol)) if tol > 0 else p
    ends = {}
    for i, (a, b) in enumerate(segs):
        ends.setdefault(key(a), []).append((i, 0))
        ends.setdefault(key(b), []).append((i, 1))
    used = [False] * len(segs)
    out = []

    def walk(i, forward):
        a, b = segs[i]
        pts = [a, b] if forward else [b, a]
        used[i] = True
        while True:
            nxt = None
            for j, side in ends.get(key(pts[-1]), []):
                if not used[j]:
                    nxt = (j, side)
                    break
            if not nxt:
                break
            j, side = nxt
            used[j] = True
            pts.append(segs[j][1] if side == 0 else segs[j][0])
        return pts

    deg = lambda p: len(ends.get(key(p), []))
    order = [i for i, (a, b) in enumerate(segs) if deg(a) == 1 or deg(b) == 1] + list(range(len(segs)))
    for i in order:
        if used[i]:
            continue
        a, b = segs[i]
        pts = walk(i, deg(a) == 1 or deg(b) != 1)
        closed = len(pts) > 2 and key(pts[0]) == key(pts[-1])
        if closed:
            pts = pts[:-1]
        out.append((pts, closed))
    return out


def poly_length(pts, closed=False):
    return G.perimeter(pts, closed)


def segment_info(pts, closed=False):
    """[(mid, length, angle_rad, cumulative_end)]"""
    out, cum = [], 0.0
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        d = math.dist(a, b)
        cum += d
        out.append((((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), d, math.atan2(b[1] - a[1], b[0] - a[0]), cum))
    return out


def ch_label(ch):
    km = int(ch // 1000)
    return f"{km}+{ch - km * 1000:06.2f}"


def chainage_marks(pts, interval, start=0.0, closed=False):
    """[(chainage, point, angle_rad)] every `interval` along the polyline (first = start)."""
    segs = segment_info(pts, closed)
    total = segs[-1][3] if segs else 0.0
    out = []
    first = math.ceil(start / interval) * interval
    c = first
    while c - start <= total + 1e-9:
        s = c - start
        prev = 0.0
        for i, (mid, d, ang, cum) in enumerate(segs):
            if s <= cum + 1e-9:
                a = pts[i]
                t = 0 if d == 0 else (s - prev) / d
                out.append((c, (a[0] + t * d * math.cos(ang), a[1] + t * d * math.sin(ang)), ang))
                break
            prev = cum
        c += interval
    return out


def nearest_on_poly(pts, p, closed=False):
    """(distance, point, segment index, chainage_from_start)"""
    best = None
    cum = 0.0
    n = len(pts)
    for i in range(n if closed else n - 1):
        a, b = pts[i], pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L2 = dx * dx + dy * dy
        t = 0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2))
        q = (a[0] + t * dx, a[1] + t * dy)
        d = math.dist(p, q)
        if best is None or d < best[0]:
            best = (d, q, i, cum + t * math.sqrt(L2))
        cum += math.sqrt(L2)
    return best


def break_at(pts, p):
    """Split an open polyline at the point nearest to p -> (first_pts, second_pts)."""
    d, q, i, _ = nearest_on_poly(pts, p)
    first = list(pts[:i + 1]) + [q]
    second = [q] + list(pts[i + 1:])
    return first, second


def direction_arrow(a, b, size):
    ang = math.atan2(b[1] - a[1], b[0] - a[0])
    m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    left = (m[0] - size * math.cos(ang - 0.45), m[1] - size * math.sin(ang - 0.45))
    right = (m[0] - size * math.cos(ang + 0.45), m[1] - size * math.sin(ang + 0.45))
    return [left, m, right]


def bearing_cw(a, b):
    return G.azimuth(a, b)


def bearing_acw(a, b):
    return (360.0 - G.azimuth(a, b)) % 360.0


# ---------------------------------------------------------------- interpolate / statistics
def interp_at(p1, v1, p2, v2, p):
    L2 = (p2[0] - p1[0]) ** 2 + (p2[1] - p1[1]) ** 2
    t = 0.0 if L2 == 0 else ((p[0] - p1[0]) * (p2[0] - p1[0]) + (p[1] - p1[1]) * (p2[1] - p1[1])) / L2
    return v1 + (v2 - v1) * t


def interp_n(p1, v1, p2, v2, n):
    return [((p1[0] + (p2[0] - p1[0]) * i / (n + 1), p1[1] + (p2[1] - p1[1]) * i / (n + 1)),
             v1 + (v2 - v1) * i / (n + 1)) for i in range(1, n + 1)]


def interp_dist(p1, v1, p2, v2, d):
    L = math.dist(p1, p2)
    t = 0.0 if L == 0 else d / L
    return ((p1[0] + (p2[0] - p1[0]) * t, p1[1] + (p2[1] - p1[1]) * t), v1 + (v2 - v1) * t)


def stats(values):
    n = len(values)
    if not n:
        return None
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / n
    return {"count": n, "min": min(values), "max": max(values), "sum": sum(values), "mean": mean,
            "std": math.sqrt(var), "range": max(values) - min(values)}


# ---------------------------------------------------------------- polygons
def scale_polygon(pts, f):
    c = G.centroid(pts)
    return [(c[0] + (x - c[0]) * f, c[1] + (y - c[1]) * f) for x, y in pts]


def divide_polygon(poly, az, areas):
    """Cut a polygon into parts of the given areas with lines parallel to azimuth az (sweeping one way).
    areas = list of target areas (the last part gets the remainder). Returns (parts, cut_lines)."""
    parts, lines, cur = [], [], list(poly)
    for a in areas[:-1]:
        part, rest, line = G.split_by_area(cur, az, a)
        parts.append(part)
        if line:
            lines.append(line)
        cur = rest
    parts.append(cur)
    return parts, lines


def box_around(pos, text, h, pad=0.3):
    w = len(text) * h * 0.6
    x0, y0 = pos[0] - w / 2 - pad * h, pos[1] - h / 2 - pad * h
    return [(x0, y0), (x0 + w + 2 * pad * h, y0), (x0 + w + 2 * pad * h, y0 + h + 2 * pad * h), (x0, y0 + h + 2 * pad * h)]


def snap_to_grid(p, step):
    return (round(p[0] / step) * step, round(p[1] / step) * step)


def rect_from_3pts(p1, p2, p3):
    """Rectangle with one side p1-p2 and width = distance of p3 from that side."""
    dx, dy = p2[0] - p1[0], p2[1] - p1[1]
    L = math.hypot(dx, dy)
    if L == 0:
        return None
    nx, ny = -dy / L, dx / L
    w = (p3[0] - p1[0]) * nx + (p3[1] - p1[1]) * ny
    return [p1, p2, (p2[0] + nx * w, p2[1] + ny * w), (p1[0] + nx * w, p1[1] + ny * w)]


def triangle_from_sides(p0, a, b, c):
    """Base triangle: side c from p0 towards east, apex found from sides a (to apex from end) and b."""
    A = p0
    B = (p0[0] + c, p0[1])
    x = (b * b + c * c - a * a) / (2 * c)
    h2 = b * b - x * x
    if h2 < 0:
        return None
    return [A, B, (p0[0] + x, p0[1] + math.sqrt(h2))]
