"""TIN (Delaunay), elevation lookup, contours and grid volume. Pure Python (scipy used if present)."""
import math


def _in_circle(a, b, c, p):
    ax, ay = a[0] - p[0], a[1] - p[1]
    bx, by = b[0] - p[0], b[1] - p[1]
    cx, cy = c[0] - p[0], c[1] - p[1]
    det = ((ax * ax + ay * ay) * (bx * cy - cx * by)
           - (bx * bx + by * by) * (ax * cy - cx * ay)
           + (cx * cx + cy * cy) * (ax * by - bx * ay))
    orient = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return det * orient > 0


def delaunay(pts):
    """pts: list of (x,y) -> list of (i,j,k) index triangles."""
    try:
        import numpy as np
        from scipy.spatial import Delaunay
        tri = Delaunay(np.array(pts))
        return [tuple(int(i) for i in t) for t in tri.simplices]
    except Exception:
        pass
    n = len(pts)
    minx = min(p[0] for p in pts); maxx = max(p[0] for p in pts)
    miny = min(p[1] for p in pts); maxy = max(p[1] for p in pts)
    dmax = max(maxx - minx, maxy - miny) or 1.0
    mx, my = (minx + maxx) / 2, (miny + maxy) / 2
    P = [(p[0] - mx, p[1] - my) for p in pts]
    P += [(-20 * dmax, -dmax), (0, 20 * dmax), (20 * dmax, -dmax)]
    tris = [(n, n + 1, n + 2)]
    for i in range(n):
        p = P[i]
        bad = [t for t in tris if _in_circle(P[t[0]], P[t[1]], P[t[2]], p)]
        edges = {}
        for t in bad:
            for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                k = (min(e), max(e))
                edges[k] = edges.get(k, 0) + 1
        bad_set = set(bad)
        tris = [t for t in tris if t not in bad_set]
        for (a, b), c in edges.items():
            if c == 1:
                tris.append((a, b, i))
    return [t for t in tris if max(t) < n]


class TIN:
    def __init__(self, pts3d, max_edge=None):
        seen = {}
        for x, y, z in pts3d:
            seen[(round(x, 4), round(y, 4))] = (x, y, z)
        self.pts = list(seen.values())
        if len(self.pts) < 3:
            raise ValueError("At least 3 points with levels are required")
        tris = delaunay([(p[0], p[1]) for p in self.pts])
        self.tris = []
        for t in tris:
            a, b, c = (self.pts[i] for i in t)
            area2 = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(area2) < 1e-9:
                continue
            if max_edge:
                e = max(math.hypot(a[0] - b[0], a[1] - b[1]), math.hypot(b[0] - c[0], b[1] - c[1]),
                        math.hypot(c[0] - a[0], c[1] - a[1]))
                if e > max_edge:
                    continue
            self.tris.append(t)
        self.zmin = min(p[2] for p in self.pts)
        self.zmax = max(p[2] for p in self.pts)
        self._bbox = []
        for t in self.tris:
            xs = [self.pts[i][0] for i in t]; ys = [self.pts[i][1] for i in t]
            self._bbox.append((min(xs), max(xs), min(ys), max(ys)))

    def _build_index(self):
        xs = [p[0] for p in self.pts]
        ys = [p[1] for p in self.pts]
        self._ix0, self._iy0 = min(xs), min(ys)
        w, h = max(xs) - self._ix0, max(ys) - self._iy0
        n = max(1, int(math.sqrt(max(len(self.tris), 1))))
        self._cs = max(w / n, h / n, 1e-9)
        self._bins = {}
        for k, (x0, x1, y0, y1) in enumerate(self._bbox):
            for ix in range(int((x0 - self._ix0) / self._cs), int((x1 - self._ix0) / self._cs) + 1):
                for iy in range(int((y0 - self._iy0) / self._cs), int((y1 - self._iy0) / self._cs) + 1):
                    self._bins.setdefault((ix, iy), []).append(k)

    def elevation(self, x, y):
        if not hasattr(self, "_bins"):
            self._build_index()
        cand = self._bins.get((int((x - self._ix0) // self._cs), int((y - self._iy0) // self._cs)), ())
        for k in cand:
            t = self.tris[k]
            x0, x1, y0, y1 = self._bbox[k]
            if x < x0 or x > x1 or y < y0 or y > y1:
                continue
            a, b, c = (self.pts[i] for i in t)
            d = (b[1] - c[1]) * (a[0] - c[0]) + (c[0] - b[0]) * (a[1] - c[1])
            l1 = ((b[1] - c[1]) * (x - c[0]) + (c[0] - b[0]) * (y - c[1])) / d
            l2 = ((c[1] - a[1]) * (x - c[0]) + (a[0] - c[0]) * (y - c[1])) / d
            l3 = 1 - l1 - l2
            if min(l1, l2, l3) >= -1e-9:
                return l1 * a[2] + l2 * b[2] + l3 * c[2]
        return None

    def contour_segments(self, level):
        segs = []
        for t in self.tris:
            v = [self.pts[i] for i in t]
            pts = []
            for i in range(3):
                a, b = v[i], v[(i + 1) % 3]
                za, zb = a[2] - level, b[2] - level
                if za == 0:
                    za = 1e-9
                if zb == 0:
                    zb = 1e-9
                if za * zb < 0:
                    s = za / (za - zb)
                    pts.append((a[0] + s * (b[0] - a[0]), a[1] + s * (b[1] - a[1])))
            if len(pts) == 2:
                segs.append((pts[0], pts[1]))
        return segs

    def contours(self, interval, base=0.0):
        """Returns list of (level, [polyline pts])."""
        out = []
        k = math.ceil((self.zmin - base) / interval)
        lvl = base + k * interval
        while lvl <= self.zmax + 1e-9:
            for line in join_segments(self.contour_segments(lvl)):
                out.append((round(lvl, 6), line))
            lvl += interval
        return out

    def grid_volume(self, level, cell):
        xs = [p[0] for p in self.pts]; ys = [p[1] for p in self.pts]
        cut = fill = 0.0
        area = 0.0
        x = min(xs) + cell / 2
        while x < max(xs):
            y = min(ys) + cell / 2
            while y < max(ys):
                z = self.elevation(x, y)
                if z is not None:
                    d = z - level
                    area += cell * cell
                    if d > 0:
                        cut += d * cell * cell
                    else:
                        fill += -d * cell * cell
                y += cell
            x += cell
        return cut, fill, area


def join_segments(segs):
    key = lambda p: (round(p[0], 6), round(p[1], 6))
    adj = {}
    for i, (a, b) in enumerate(segs):
        adj.setdefault(key(a), []).append(i)
        adj.setdefault(key(b), []).append(i)
    used = [False] * len(segs)
    lines = []
    for i in range(len(segs)):
        if used[i]:
            continue
        used[i] = True
        line = [segs[i][0], segs[i][1]]
        for direction in (0, 1):
            while True:
                end = line[-1] if direction == 0 else line[0]
                nxt = next((j for j in adj.get(key(end), []) if not used[j]), None)
                if nxt is None:
                    break
                used[nxt] = True
                a, b = segs[nxt]
                other = b if key(a) == key(end) else a
                if direction == 0:
                    line.append(other)
                else:
                    line.insert(0, other)
        lines.append(line)
    return lines
