"""Road design helpers: stations, cross-sections, cut/fill areas, end-area volumes."""
import math


def stations(pts, interval):
    """Chainage stations along polyline. Returns [(ch, x, y, azimuth)]."""
    seg = []
    total = 0.0
    for i in range(len(pts) - 1):
        d = math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
        az = math.degrees(math.atan2(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])) % 360
        seg.append((total, d, az, pts[i]))
        total += d
    chs = []
    c = 0.0
    while c < total - 1e-9:
        chs.append(c)
        c += interval
    chs.append(total)
    out = []
    for ch in chs:
        for s0, d, az, p in seg:
            if ch <= s0 + d + 1e-9 or (s0, d, az, p) == seg[-1]:
                t = min(max(ch - s0, 0), d)
                r = math.radians(az)
                out.append((ch, p[0] + t * math.sin(r), p[1] + t * math.cos(r), az))
                break
    return out


def section_ground(tin, x, y, az, half_width, step=1.0):
    """Ground profile across the road. s positive = right of centreline. Returns [(s, z)]."""
    r = math.radians(az)
    rx, ry = math.cos(r), -math.sin(r)
    prof = []
    n = int(half_width / step)
    for k in range(-n, n + 1):
        s = k * step
        z = tin.elevation(x + rx * s, y + ry * s)
        if z is not None:
            prof.append((s, z))
    return prof


def _interp(poly, x):
    if x <= poly[0][0]:
        return poly[0][1]
    if x >= poly[-1][0]:
        return poly[-1][1]
    for i in range(len(poly) - 1):
        x0, z0 = poly[i]; x1, z1 = poly[i + 1]
        if x0 <= x <= x1:
            return z0 if x1 == x0 else z0 + (z1 - z0) * (x - x0) / (x1 - x0)
    return poly[-1][1]


def _catch(ground, x0, F, s_cut, s_fill):
    """Right-hand side slope catch point. ground sorted ascending. Returns (x, z, found)."""
    g0 = _interp(ground, x0)
    if abs(g0 - F) < 1e-9:
        return x0, F, True
    cut = g0 > F
    line = (lambda x: F + (x - x0) / s_cut) if cut else (lambda x: F - (x - x0) / s_fill)
    xs = [x0] + [p[0] for p in ground if p[0] > x0]
    d_prev = _interp(ground, xs[0]) - line(xs[0])
    for i in range(1, len(xs)):
        d = _interp(ground, xs[i]) - line(xs[i])
        if d_prev * d <= 0:
            t = d_prev / (d_prev - d) if d_prev != d else 0
            x = xs[i - 1] + t * (xs[i] - xs[i - 1])
            return x, line(x), True
        d_prev = d
    return xs[-1], line(xs[-1]), False


def section_earthwork(ground, F, width, s_cut=1.0, s_fill=2.0):
    """ground=[(s,z)] ; F = formation RL ; returns dict(cut, fill, xl, xr, design, ok)."""
    if len(ground) < 2 or ground[0][0] > -width / 2 or ground[-1][0] < width / 2:
        return None
    half = width / 2
    xr, zr, okr = _catch([p for p in ground], half, F, s_cut, s_fill)
    rg = [(-s, z) for s, z in reversed(ground)]
    xl, zl, okl = _catch(rg, half, F, s_cut, s_fill)
    design = [(-xl, zl), (-half, F), (half, F), (xr, zr)]
    lo, hi = -xl, xr
    gpts = [(lo, _interp(ground, lo))] + [p for p in ground if lo < p[0] < hi] + [(hi, _interp(ground, hi))]
    xs = sorted(set([p[0] for p in gpts] + [p[0] for p in design]))
    cut = fill = 0.0
    for a, b in zip(xs[:-1], xs[1:]):
        da = _interp(design, a) - _interp(gpts, a)
        db = _interp(design, b) - _interp(gpts, b)
        w = b - a
        if da * db >= 0:
            area = (abs(da) + abs(db)) / 2 * w
            if da + db >= 0:
                fill += area
            else:
                cut += area
        else:
            t = da / (da - db)
            a1 = abs(da) * t * w / 2
            a2 = abs(db) * (1 - t) * w / 2
            if da > 0:
                fill += a1; cut += a2
            else:
                cut += a1; fill += a2
    return {"cut": cut, "fill": fill, "xl": xl, "xr": xr, "design": design,
            "ground": gpts, "ok": okl and okr}


def road_earthwork(tin, align_pts, interval, start_rl, grade_pct, width,
                   s_cut=1.0, s_fill=2.0, half_width=30.0):
    rows = []
    prev = None
    tot_cut = tot_fill = 0.0
    for ch, x, y, az in stations(align_pts, interval):
        g = section_ground(tin, x, y, az, half_width)
        gl = tin.elevation(x, y)
        F = start_rl + grade_pct / 100.0 * ch
        sec = section_earthwork(g, F, width, s_cut, s_fill)
        row = {"ch": ch, "x": x, "y": y, "ground": gl, "formation": F, "sec": sec,
               "cut": sec["cut"] if sec else None, "fill": sec["fill"] if sec else None,
               "cut_vol": 0.0, "fill_vol": 0.0}
        if prev and sec and prev["sec"]:
            L = ch - prev["ch"]
            row["cut_vol"] = (sec["cut"] + prev["sec"]["cut"]) / 2 * L
            row["fill_vol"] = (sec["fill"] + prev["sec"]["fill"]) / 2 * L
            tot_cut += row["cut_vol"]; tot_fill += row["fill_vol"]
        rows.append(row)
        prev = row
    return rows, tot_cut, tot_fill
