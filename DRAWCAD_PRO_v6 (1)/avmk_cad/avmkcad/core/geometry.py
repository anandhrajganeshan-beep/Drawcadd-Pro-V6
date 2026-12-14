"""Basic survey geometry: distance, bearing, area, traverse, FMB ladder, plot division."""
import math

ACRE_M2 = 4046.8564224
CENT_M2 = ACRE_M2 / 100.0
SQFT_M2 = 0.09290304


def dist(a, b):
    return math.hypot(b[0] - a[0], b[1] - a[1])


def azimuth(a, b):
    """Whole-circle bearing (0-360, from North clockwise). Points are (Easting, Northing)."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1])) % 360.0


def point_by_bearing(p, az, d):
    r = math.radians(az)
    return (p[0] + d * math.sin(r), p[1] + d * math.cos(r))


def to_dms(deg, secs_dec=0):
    deg %= 360.0
    total = round(deg * 3600, secs_dec)
    d = int(total // 3600)
    m = int((total - d * 3600) // 60)
    s = total - d * 3600 - m * 60
    s_txt = f"{s:0{3 + secs_dec if secs_dec else 2}.{secs_dec}f}"
    return f"{d}\u00b0{m:02d}'{s_txt}\""


def parse_angle(text):
    """'123-45-30', '123:45:30' or decimal degrees -> decimal degrees."""
    t = str(text).strip().replace(":", "-").replace(" ", "-")
    if "-" in t:
        parts = [float(x) for x in t.split("-") if x != ""]
        while len(parts) < 3:
            parts.append(0.0)
        return parts[0] + parts[1] / 60.0 + parts[2] / 3600.0
    return float(t)


def polygon_area(pts):
    s = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return abs(s) / 2.0


def perimeter(pts, closed=True):
    n = len(pts)
    rng = n if closed else n - 1
    return sum(dist(pts[i], pts[(i + 1) % n]) for i in range(rng))


def centroid(pts):
    a = 0.0
    cx = cy = 0.0
    n = len(pts)
    for i in range(n):
        x1, y1 = pts[i]
        x2, y2 = pts[(i + 1) % n]
        c = x1 * y2 - x2 * y1
        a += c
        cx += (x1 + x2) * c
        cy += (y1 + y2) * c
    if abs(a) < 1e-12:
        return (sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    return (cx / (3 * a), cy / (3 * a))


def area_units(m2):
    acres = m2 / ACRE_M2
    ac = int(acres)
    cents = (acres - ac) * 100.0
    return {
        "sq.m": m2,
        "sq.ft": m2 / SQFT_M2,
        "cent": m2 / CENT_M2,
        "acre": acres,
        "hectare": m2 / 10000.0,
        "acre-cent": f"{ac} acre {cents:.2f} cent",
    }


def area_text(m2):
    u = area_units(m2)
    return (f"{u['sq.m']:.2f} sq.m | {u['sq.ft']:.2f} sq.ft | {u['cent']:.3f} cent | "
            f"{u['acre']:.4f} acre ({u['acre-cent']}) | {u['hectare']:.4f} ha")


# ---------------- Traverse ----------------
def traverse(start, legs):
    """legs = [(azimuth_deg, distance)] -> list of points (len = legs+1)."""
    pts = [tuple(start)]
    for az, d in legs:
        pts.append(point_by_bearing(pts[-1], az, d))
    return pts


def bowditch(start, legs):
    """Closed traverse (last leg returns to start). Returns (adjusted_pts, ex, ey, precision)."""
    raw = traverse(start, legs)
    ex = raw[-1][0] - start[0]
    ey = raw[-1][1] - start[1]
    total = sum(d for _, d in legs)
    mis = math.hypot(ex, ey)
    adj = [raw[0]]
    cum = 0.0
    for i, (_, d) in enumerate(legs):
        cum += d
        x, y = raw[i + 1]
        adj.append((x - ex * cum / total, y - ey * cum / total))
    prec = (total / mis) if mis > 1e-12 else float("inf")
    return adj, ex, ey, prec


# ---------------- FMB ladder / chain survey ----------------
def ladder_points(base_start, base_az, rows):
    """rows = [(chainage, left_offset, right_offset)]; offsets 0/None = no point.
    Returns dict(base=[...], left=[(ch,pt)...], right=[(ch,pt)...])."""
    r = math.radians(base_az)
    ux, uy = math.sin(r), math.cos(r)       # along baseline
    lx, ly = -uy, ux                         # left normal
    out = {"base": [], "left": [], "right": []}
    for ch, lo, ro in sorted(rows, key=lambda t: t[0]):
        bx, by = base_start[0] + ux * ch, base_start[1] + uy * ch
        out["base"].append((ch, (bx, by)))
        if lo:
            out["left"].append((ch, (bx + lx * lo, by + ly * lo)))
        if ro:
            out["right"].append((ch, (bx - lx * ro, by - ly * ro)))
    return out


def ladder_boundary(lad):
    """Build closed boundary polygon from ladder offsets (left ascending + right descending;
    if only one side has offsets the baseline closes the figure)."""
    left = [p for _, p in lad["left"]]
    right = [p for _, p in lad["right"]]
    base = [p for _, p in lad["base"]]
    if left and right:
        return left + right[::-1]
    side = left or right
    if not side or len(base) < 2:
        return side
    return side + [base[-1], base[0]]


# ---------------- Plot division ----------------
def clip_halfplane(poly, n, t):
    """Keep part of polygon where p.n <= t (Sutherland-Hodgman)."""
    out = []
    m = len(poly)
    for i in range(m):
        a, b = poly[i], poly[(i + 1) % m]
        fa = a[0] * n[0] + a[1] * n[1] - t
        fb = b[0] * n[0] + b[1] * n[1] - t
        if fa <= 0:
            out.append(a)
        if (fa < 0 < fb) or (fb < 0 < fa):
            s = fa / (fa - fb)
            out.append((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])))
    return out


def split_by_area(poly, line_az, target_area):
    """Divide polygon with a line parallel to azimuth `line_az` so one part has target_area.
    Returns (part, remainder, (p1, p2) dividing line)."""
    r = math.radians(line_az)
    d = (math.sin(r), math.cos(r))
    n = (math.cos(r), -math.sin(r))
    proj = [p[0] * n[0] + p[1] * n[1] for p in poly]
    lo, hi = min(proj), max(proj)
    total = polygon_area(poly)
    if not (0 < target_area < total):
        raise ValueError("Target area must be between 0 and total area")
    for _ in range(80):
        mid = (lo + hi) / 2
        a = polygon_area(clip_halfplane(poly, n, mid)) if len(clip_halfplane(poly, n, mid)) >= 3 else 0
        if a < target_area:
            lo = mid
        else:
            hi = mid
    t = (lo + hi) / 2
    part = clip_halfplane(poly, n, t)
    rest = clip_halfplane(poly, (-n[0], -n[1]), -t)
    # dividing line end points: intersections of the line p.n = t with polygon
    pts = []
    m = len(poly)
    for i in range(m):
        a, b = poly[i], poly[(i + 1) % m]
        fa = a[0] * n[0] + a[1] * n[1] - t
        fb = b[0] * n[0] + b[1] * n[1] - t
        if (fa < 0 <= fb) or (fb < 0 <= fa):
            s = fa / (fa - fb)
            pts.append((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])))
    line = (pts[0], pts[-1]) if len(pts) >= 2 else None
    return part, rest, line
