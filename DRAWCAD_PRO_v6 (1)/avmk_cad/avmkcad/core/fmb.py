"""FMB ladder table (CSV / Excel / typed table) -> station layout by triangulation.
Port of the FMBX AutoLISP routine, extended for the way the real FMB sheet is written.

Table layout (header row optional):  ROW, L1, L2, C, R1, R2
  L1 = left label, L2 = left offset, C = chainage or station letter, R1 = right offset, R2 = right label.
Ladder is read BOTTOM-UP: start letter, chainages..., length, end letter.
"""
import csv
import math
import re

_NUM = re.compile(r"^\(?\s*([+-]?(?:\d+\.?\d*|\.\d+))\s*\)?$")


def num(s):
    """Number from a cell. Brackets as written on the sheet, e.g. (692.2), are accepted."""
    m = _NUM.match((s or "").strip())
    return float(m.group(1)) if m else None


def offval(s):
    """Offset cell: a number, or the word 'line' / 'on' (point lies on the chain line = offset 0)."""
    v = num(s)
    if v is not None:
        return v
    return 0.0 if (s or "").strip().lower() in ("line", "on", "on line") else None


def polar(p, a, d):
    return (p[0] + d * math.cos(a), p[1] + d * math.sin(a))


def angle(a, b):
    return math.atan2(b[1] - a[1], b[0] - a[0]) % (2 * math.pi)


def readable_rot(ang):
    """Keep text readable (never upside down). Returns radians."""
    tw = 2 * math.pi
    r = ang % tw
    if math.pi / 2 + 1e-6 < r <= 1.5 * math.pi + 1e-6:
        r += math.pi
    return r % tw


def _norm_rows(raw):
    """raw rows of cells -> (L1, L2, C, R1, R2); skips a header row such as ROW, L1, L2, C, R1, R2."""
    rows = []
    for i, p in enumerate(raw):
        p = ["" if v is None else str(v).strip() for v in p]
        while len(p) < 6:
            p.append("")
        if i == 0 and (p[0].upper() == "ROW" or p[3].upper() == "C"):
            continue  # header row (ROW, L1, L2, C, R1, R2)
        if not any(p):
            continue
        rows.append((p[1], p[2], p[3], p[4], p[5]))
    return rows


def read_table(path):
    """Read a ladder file: .csv or .xlsx (columns ROW, L1, L2, C, R1, R2). Returns rows for parse()."""
    if path.lower().endswith((".xlsx", ".xlsm")):
        import openpyxl
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        ws = wb.active
        raw = []
        for r in ws.iter_rows(values_only=True):
            raw.append([(str(int(v)) if isinstance(v, float) and v == int(v) else v) for v in r[:6]])
        return _norm_rows(raw)
    with open(path, newline="", encoding="utf-8-sig", errors="ignore") as f:
        return _norm_rows(list(csv.reader(f)))


read_csv = read_table


def example_rows():
    """A small ladder typed the way the FMB sheet is written (rows as printed, top to bottom):
    junction letters written once, lengths in brackets, left label + offset, 'line' point,
    and a length row that carries its own offset. Rows: [ROW, L1, L2, C, R1, R2]."""
    T = {"A": (0, 0), "B": (20, 0), "C": (25, 15), "D": (3, 14)}
    ln = lambda a, b: math.dist(T[a], T[b])
    seq = [
        "A", (5, "1", "2.0", "", ""), (12, "", "", "1.5", "2"), ("len", ln("A", "B"), True, "", ""), "B",
        (6, "3", "1.2", "", ""), ("len", ln("B", "C"), True, "", ""), "C",
        (10, "", "", "line", "4"), ("len", ln("C", "D"), True, "", ""), "D",
        ("len", ln("D", "A"), False, "2.0", "5"), "A",
        ("len", ln("A", "C"), True, "", ""), "C",
    ]
    rows = []
    for it in seq:
        if isinstance(it, str):
            rows.append(("", "", it, "", ""))
        elif it[0] == "len":
            v = f"{it[1]:.1f}"
            rows.append(("", "", f"({v})" if it[2] else v, it[3], it[4]))
        else:
            c, l1, l2, r1, r2 = it
            rows.append((l1, l2, str(c), r1, r2))
    rows.reverse()
    return [[str(i)] + list(r) for i, r in enumerate(rows, 1)]


def _rowpts(r):
    c = num(r[2])
    out = []
    if c is not None and offval(r[1]) is not None and r[0] != "":
        out.append((c, "L", offval(r[1]), r[0].upper()))
    if c is not None and offval(r[3]) is not None and r[4] != "":
        out.append((c, "R", offval(r[3]), r[4].upper()))
    return out


def parse(rows):
    """rows -> chains [(start, end, length, [(c, side, off, label)])] in bottom-up order.

    Sheet conventions understood:
      * ladder is read bottom-up: start letter, chainages (with offsets), chain length, end letter;
      * a junction letter written ONCE ends one chain and starts the next (A-B then B-C);
        two letters in a row = the chain ended, a NEW chain starts at the second letter;
      * the chain length may carry offsets itself (point at the end of the chain);
      * lengths may be written in brackets."""
    chains = []
    st = None
    carry = None
    pend = None
    pts = []
    for r in reversed(rows):
        cv = r[2].strip()
        if cv == "":
            continue
        if num(cv) is None:  # station letter / symbol
            name = cv.upper()
            if st is None:
                st, pts, pend, carry = name, [], None, None
            else:
                if pend is not None:
                    allp = []
                    for p in pts:
                        allp += _rowpts(p)
                    allp += _rowpts(pend)
                    chains.append((st, name, num(pend[2]), allp))
                    carry = name
                else:
                    carry = None
                st, pend, pts = None, None, []
        else:
            if st is None and carry is not None:
                st, pts, pend = carry, [], None
                carry = None
            if st is not None:
                if pend is not None:
                    pts.append(pend)
                pend = r
    return chains


class Ladder:
    def __init__(self, chains):
        self.chains = chains
        self.D = {}
        self.names = []
        for ch in chains:
            self.D[(ch[0], ch[1])] = ch[2]
            for n in (ch[0], ch[1]):
                if n not in self.names:
                    self.names.append(n)
        self.mirror = False

    def dd(self, a, b):
        if (a, b) in self.D:
            return self.D[(a, b)]
        return self.D.get((b, a))

    @staticmethod
    def _tri(p1, d1, p2, d2, s):
        d = math.dist(p1, p2)
        a = (d1 * d1 - d2 * d2 + d * d) / (2 * d)
        h = math.sqrt(max(0.0, d1 * d1 - a * a))
        u = angle(p1, p2)
        b = polar(p1, u, a)
        return polar(b, u + s * math.pi / 2, h)

    def offpt(self, S, ch, c, side, off):
        A1, B1 = S[ch[0]], S[ch[1]]
        u = angle(A1, B1)
        sg = 1.0 if ((side == "L") == (not self.mirror)) else -1.0
        return polar(polar(A1, u, c), u + sg * math.pi / 2, off)

    def tiegap(self, S, s):
        tot, n = 0.0, 0
        for ch in self.chains:
            if ch[0] in S and ch[1] in S:
                for (c, side, off, label) in ch[3]:
                    if label in S and (label == s or ch[0] == s or ch[1] == s):
                        tot += math.dist(self.offpt(S, ch, c, side, off), S[label])
                        n += 1
        return tot, n

    def place(self, b1, b2, p0, flip=()):
        """Returns (S_list newest-first [(name, pt)], notes)."""
        notes = []
        if self.dd(b1, b2) is None:
            raise ValueError(f"No chain {b1}-{b2} in ladder.")
        S = [(b1, p0), (b2, (p0[0] + self.dd(b1, b2), p0[1]))]
        self.mirror = False
        prog = True
        while prog:
            prog = False
            for s in self.names:
                Sd = dict(S)
                if s in Sd:
                    continue
                refs = []
                for q, _ in S:
                    if self.dd(s, q) is not None:
                        refs.insert(0, q)
                if len(refs) < 2:
                    continue
                r1, r2 = refs[0], refs[1]
                p1, p2 = Sd[r1], Sd[r2]
                c1 = self._tri(p1, self.dd(s, r1), p2, self.dd(s, r2), 1.0)
                c2 = self._tri(p1, self.dd(s, r1), p2, self.dd(s, r2), -1.0)
                g1 = self.tiegap({**Sd, s: c1}, s)
                g2 = self.tiegap({**Sd, s: c2}, s)
                how = ""
                if g1[1] > 0:
                    a1, a2 = g1[0] / g1[1], g2[0] / g2[1]
                if g1[1] > 0 and min(a1, a2) < 3.0 and abs(a1 - a2) > 2.0:
                    pick, how = (c1 if a1 < a2 else c2), "tie"
                else:
                    cx = sum(p[0] for _, p in S) / len(S)
                    cy = sum(p[1] for _, p in S) / len(S)
                    cr = (p2[0] - p1[0]) * (cy - p1[1]) - (p2[1] - p1[1]) * (cx - p1[0])
                    pick, how = (c1 if cr < 0 else c2), "away-from-others"
                if s in flip:
                    pick = c2 if math.dist(pick, c1) < 1e-6 else c1
                    how += ", flipped"
                S.insert(0, (s, pick))
                notes.append(f"Station {s} placed (side by {how})")
                prog = True
        return S, notes


def build(chains, p0, mirror=False, flip=(), base=None):
    """Full layout. Returns dict with stations, points, lines and texts (all in world coords).
    base = (A, B): chain used as the starting base line (default: the first / bottom chain)."""
    lad = Ladder(chains)
    first = chains[0]
    if base:
        for ch in chains:
            if (ch[0], ch[1]) == tuple(base) or (ch[1], ch[0]) == tuple(base):
                first = ch
                break
        else:
            raise ValueError(f"Start chain {base[0]}-{base[1]} not found in the ladder.")
    S, notes = lad.place(first[0], first[1], p0, [f.upper() for f in flip])
    if mirror:
        S = [(n, (p[0], 2.0 * p0[1] - p[1])) for n, p in S]
    lad.mirror = mirror
    Sd = dict(S)
    miss = []
    for ch in chains:
        for n in (ch[0], ch[1]):
            if n not in Sd and n not in miss:
                miss.append(n)
    out = {"stations": {n: Sd[n] for n in lad.names if n in Sd}, "points": {}, "chain_lines": [],
           "offset_lines": [], "len_texts": [], "ties": [], "missing": miss, "notes": notes,
           "point_list": []}
    P = dict(out["stations"])
    for ch in chains:
        if ch[0] in Sd and ch[1] in Sd:
            P1, P2 = Sd[ch[0]], Sd[ch[1]]
            u = angle(P1, P2)
            out["chain_lines"].append((P1, P2, f"{ch[0]}-{ch[1]}"))
            out["len_texts"].append((polar(P1, u, ch[2] / 2.0), f"({ch[2]:.1f})", u))
            for (c, side, off, label) in ch[3]:
                p = lad.offpt(Sd, ch, c, side, off)
                out["offset_lines"].append((polar(P1, u, c), p))
                if label in Sd:
                    out["ties"].append((label, f"{ch[0]}-{ch[1]}", math.dist(p, Sd[label])))
                else:
                    P[label] = p
                    out["points"].setdefault(label, p)
                    out["point_list"].append((label, p))
    out["all"] = P
    return out


def parse_forward(rows):
    """FMBD (draw option 2). Rows are typed in reading order (start station first).
    Returns lines [(start, end, length, [(chainage, side, offset, pointNo)])]; side 1 = left, -1 = right.
    A station name closes the previous line and starts the next; a bracket value (692.2) is the line length;
    without a bracket the largest chainage is used."""
    lines = []
    cstart, coffs, clen = None, [], 0.0

    def ptno(s):
        try:
            return int(float(s))
        except (TypeError, ValueError):
            return 0

    for r in rows:
        l1, l2, cf, r1, r2 = [(c or "").strip() for c in r[:5]]
        if cf == "":
            continue
        if cf[0] in "(-" and num(cf.replace("-", "", 1) if cf[0] == "-" else cf) is not None:
            clen = abs(num(cf.replace("-", "", 1) if cf[0] == "-" else cf))
        elif num(cf) is not None:
            ch = num(cf)
            lo, ro = num(l2), num(r1)
            if lo is not None and lo > 0:
                coffs.append((ch, 1, lo, ptno(l1)))
            if ro is not None and ro > 0:
                coffs.append((ch, -1, ro, ptno(r2)))
        else:
            if coffs or clen > 0:
                length = clen if clen > 0 else max(o[0] for o in coffs)
                lines.append((cstart or "?", cf.upper(), length, list(coffs)))
            cstart, coffs, clen = cf.upper(), [], 0.0
    if coffs or clen > 0:
        length = clen if clen > 0 else max(o[0] for o in coffs)
        lines.append((cstart or "?", "", length, list(coffs)))
    return lines


def example_rows_forward():
    """Small ladder typed in reading order for FMBD (option 2): [ROW, L1, L2, C, R1, R2]."""
    rows = [("", "", "A", "", ""), ("2", "2.0", "5", "1.0", "1"), ("", "", "12", "1.5", "3"),
            ("", "", "(20.0)", "", ""), ("", "", "B", "", ""), ("4", "1.2", "6", "", ""),
            ("", "", "(15.8)", "", ""), ("", "", "C", "", ""), ("", "", "10", "1.0", "5"),
            ("", "", "(22.0)", "", ""), ("", "", "D", "", "")]
    return [[str(i)] + list(r) for i, r in enumerate(rows, 1)]
