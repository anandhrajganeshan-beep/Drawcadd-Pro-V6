"""eSurvey-style utility commands (text, polyline, measure, area, interpolate, layers, convert, geo ...).
Every command is a generator for the DrawCAD PRO command engine (type the short name in the command line)."""
import csv
import fnmatch
import math
import os

from avmkcad.core import cadgeom as C
from avmkcad.core import estools as E
from avmkcad.core import geo
from avmkcad.core import geometry as G
from avmkcad.core.tools import readable_rot
from avmkcad.ui.cad_commands import Kw, Num, One, Pt, Sel, Txt

LT_NAME = {"CEN": "CENTER", "CONT": "CONTINUOUS", "DAS": "DASHED", "DOT": "DASHDOT", "HID": "HIDDEN"}
CONVERT_CMDS = ("M2F", "FTOM", "SMTSF", "SM2SY", "LTMT", "CTMT")
FACTORY = [f"T{n}" for n in range(1, 5)] + [f"UN{n}" for n in range(0, 5)] + list(LT_NAME) + list(CONVERT_CMDS)
GENERATORS = [
    "RPL", "PJ", "MRKD", "PLD", "MCH", "MSE", "MCD", "MEN", "BCW", "BAW", "ETE", "BRK",
    "RTC", "CCA", "CJ", "ALT", "ALP", "ITX", "CPT", "ADT", "DVT", "SQN", "INR", "ADV", "RND", "APT", "TMT", "STC", "RTB",
    "MAX", "MIN", "TTL", "STAT", "AMO", "AE", "REAR", "ASE", "SCEN", "ATMP", "DIVA", "DIVP", "DIVN", "DIVM",
    "ISM", "ISP", "ISN", "ISD", "ITGP", "CEP", "CC", "EW", "MW",
    "OFN", "ON", "FRN", "THN", "LKN", "ULN", "OF", "FR", "LK", "UL", "SLO", "MCL", "LSET", "LC", "DSL", "QL", "RN", "BY",
    "ZE", "ZP", "ZW", "ZC", "ZS", "Z8", "LDXF", "DGRID", "SNP", "CIT", "BXT", "PLL", "EN", "MDI", "2PR", "3PR", "CRTR", "DRS",
    "SDS", "FLL", "MLL", "MCR",
]
INSTANT = ["ELT", "ONN", "OFF", "FRR", "THH", "LKK", "ULL", "CET", "UB", "OS0", "QY", "KMLE", "KMLI", "ESD",
           "EXP1", "EXP2", "EXP3", "IMP1", "IMP2", "IMP3", "QCR", "OCR"]
ES_COMMANDS = sorted(set(FACTORY + GENERATORS + INSTANT))


class ESCommands:
    # ------------------------------------------------------------------ helpers
    def _h(self):
        return self.text_h or self.doc.text_height()

    def _t(self, pos, txt, layer="ES_TEXT", rot=0.0, h=None):
        return self.doc.add_text(pos, txt, layer, h=h or self._h(), rot=rot, center=True)

    def _texts(self, sel):
        return [e for e in sel if e["kind"] == "text"]

    def _polys(self, sel):
        return [e for e in sel if e["kind"] == "poly" and len(e["pts"]) >= 2]

    def _closed(self, e):
        return e["kind"] == "poly" and len(e["pts"]) >= 3 and (e.get("closed") or e["pts"][0] == e["pts"][-1])

    def _pts_of(self, e):
        pts = list(e["pts"])
        if len(pts) > 1 and pts[0] == pts[-1] and not e.get("closed"):
            pass
        return pts

    def _val(self, e):
        return float(e["text"]) if E.is_number(e["text"]) else None

    def _remove(self, ents):
        ids = {id(x) for x in ents}
        self.doc.entities = [e for e in self.doc.entities if id(e) not in ids]
        self.doc.selection = [e for e in self.doc.selection if id(e) not in ids]

    def _need(self, sel, what="objects"):
        if not sel:
            self.log(f"No {what} selected.")
            return False
        return True

    # ------------------------------------------------------------------ polylines / lines
    def c_rpl(self):
        sel = yield Sel("RPL Select polylines to reverse:")
        for e in self._polys(sel):
            e["pts"] = E.reverse(e["pts"])
        self.log("Direction reversed.")

    def c_pj(self):
        sel = yield Sel("PJ Select connected lines to join into polylines:")
        lines = [e for e in sel if e["kind"] == "poly" and len(e["pts"]) == 2]
        if not self._need(lines, "lines"):
            return
        layer = lines[0]["layer"]
        res = E.join_lines([(e["pts"][0], e["pts"][1]) for e in lines], 1e-6)
        self._remove(lines)
        for pts, closed in res:
            self.doc.add_poly(pts, layer, closed)
        self.log(f"{len(lines)} lines joined into {len(res)} polylines.")

    def c_mrkd(self):
        sel = yield Sel("MRKD Select polylines to mark direction:")
        h = self._h()
        for e in self._polys(sel):
            pts = e["pts"]
            for a, b in zip(pts[:-1], pts[1:]):
                self.doc.add_poly(E.direction_arrow(a, b, h * 1.2), "ES_DIR", False)

    c_pld = c_mrkd

    def c_mch(self):
        r = yield One("MCH Select polyline to mark chainages:")
        if r is None or r[0]["kind"] != "poly":
            return
        e = r[0]
        iv = yield Num("Chainage interval <20>:", default=20.0)
        iv = iv or 20.0
        st = yield Num("Starting chainage <0>:", default=0.0)
        h = self._h()
        for ch, p, ang in E.chainage_marks(e["pts"], iv, st or 0.0, bool(e.get("closed"))):
            n = ang + math.pi / 2
            self.doc.add_poly([C.polar(p, n, -h * 0.6), C.polar(p, n, h * 0.6)], "ES_CHAINAGE", False)
            self._t(C.polar(p, n, h * 1.6), E.ch_label(ch), "ES_CHAINAGE", readable_rot(ang), h)

    def c_mse(self):
        sel = yield Sel("MSE Select polylines - length of each segment:")
        for e in self._polys(sel):
            for mid, d, ang, _ in E.segment_info(e["pts"], bool(e.get("closed"))):
                self._t(C.polar(mid, ang + math.pi / 2, self._h()), f"{d:.2f}", "ES_MEASURE", readable_rot(ang))

    def c_mcd(self):
        sel = yield Sel("MCD Select polylines - cumulative distance:")
        for e in self._polys(sel):
            pts = e["pts"]
            self._t(C.polar(pts[0], 0.8, self._h()), "0.00", "ES_MEASURE")
            for i, (mid, d, ang, cum) in enumerate(E.segment_info(pts, bool(e.get("closed")))):
                end = pts[(i + 1) % len(pts)]
                self._t(C.polar(end, ang + math.pi / 2, self._h()), f"{cum:.2f}", "ES_MEASURE", readable_rot(ang))

    def c_men(self):
        sel = yield Sel("MEN Select polylines - mark each node:")
        for e in self._polys(sel):
            for i, p in enumerate(e["pts"], 1):
                self.doc.add_circle(p, self._h() * 0.3, "ES_NODE")
                self._t(C.polar(p, 0.8, self._h() * 1.2), str(i), "ES_NODE")

    def _bearing(self, acw):
        r = yield One("Select line / polyline segment:")
        if r is None or r[0]["kind"] != "poly":
            return
        e, pk = r
        _, _, i, _ = E.nearest_on_poly(e["pts"], pk)
        a, b = e["pts"][i], e["pts"][(i + 1) % len(e["pts"])]
        az = E.bearing_acw(a, b) if acw else E.bearing_cw(a, b)
        ang = math.atan2(b[1] - a[1], b[0] - a[0])
        self._t(C.polar(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ang + math.pi / 2, self._h()), G.to_dms(az),
                "ES_MEASURE", readable_rot(ang))

    def c_bcw(self):
        yield from self._bearing(False)

    def c_baw(self):
        yield from self._bearing(True)

    def c_ete(self):
        sel = yield Sel("ETE Select lines / polylines - total length:")
        tot = sum(E.poly_length(e["pts"], bool(e.get("closed"))) for e in self._polys(sel))
        self.log(f"Total length = {tot:.3f}")

    def c_brk(self):
        r = yield One("BRK Select polyline to break:")
        if r is None or r[0]["kind"] != "poly":
            return
        e = r[0]
        p = yield Pt("Specify break point:")
        if p is None or isinstance(p, str):
            return
        a, b = E.break_at(e["pts"], p)
        n1, n2 = C.clone(e), C.clone(e)
        n1["pts"], n1["closed"], n2["pts"], n2["closed"] = a, False, b, False
        self._replace(e, [n1, n2])

    # ------------------------------------------------------------------ text
    def c_rtc(self):
        sel = yield Sel("RTC Select texts to make readable:")
        for t in self._texts(sel):
            t["rot"] = readable_rot(t.get("rot", 0.0))

    def c_cca(self):
        sel = yield Sel("CCA Select texts:")
        m = yield Kw("Case [Initial/Capital/Small] <Initial>:", ("Initial", "Capital", "Small"), default="Initial")
        for t in self._texts(sel):
            t["text"] = E.change_case(t["text"], m)

    def c_cj(self):
        sel = yield Sel("CJ Select texts:")
        m = yield Kw("Justification [Left/Center] <Center>:", ("Left", "Center"), default="Center")
        for t in self._texts(sel):
            t["center"] = (m == "Center")

    def c_alt(self):
        sel = yield Sel("ALT Select texts to align:")
        r = yield One("Select reference text:")
        if r and r[0]["kind"] == "text":
            for t in self._texts(sel):
                t["rot"] = r[0].get("rot", 0.0)

    def c_alp(self):
        sel = yield Sel("ALP Select texts to align:")
        r = yield One("Select line to be parallel to:")
        if r and r[0]["kind"] == "poly":
            e, pk = r
            _, _, i, _ = E.nearest_on_poly(e["pts"], pk)
            a, b = e["pts"][i], e["pts"][(i + 1) % len(e["pts"])]
            for t in self._texts(sel):
                t["rot"] = readable_rot(math.atan2(b[1] - a[1], b[0] - a[0]))

    def c_itx(self):
        a = yield One("ITX Select first text:")
        if not a:
            return
        b = yield One("Select second text:")
        if b and a[0]["kind"] == b[0]["kind"] == "text":
            a[0]["text"], b[0]["text"] = b[0]["text"], a[0]["text"]

    def c_cpt(self):
        r = yield One("CPT Select reference text:")
        if not r or r[0]["kind"] != "text":
            return
        sel = yield Sel("Select texts to receive the value:")
        for t in self._texts(sel):
            t["text"] = r[0]["text"]

    def c_adt(self):
        sel = yield Sel("ADT Select texts to combine:")
        p = yield Pt("Specify position of the new text:")
        if p is None or isinstance(p, str):
            return
        self._t(p, " ".join(t["text"] for t in self._texts(sel)), "ES_TEXT")

    def c_dvt(self):
        r = yield One("DVT Select text to divide:")
        if not r or r[0]["kind"] != "text":
            return
        t = r[0]
        parts = E.split_text(t["text"])
        for i, s in enumerate(parts):
            self._t((t["p"][0], t["p"][1] - i * self._h() * 1.6), s, t["layer"], t.get("rot", 0.0))
        self._remove([t])

    def c_sqn(self):
        a = yield Num("SQN Starting number <1>:", default=1.0)
        st = yield Num("Increment <1>:", default=1.0)
        v, st = (a if a is not None else 1.0), (st if st is not None else 1.0)
        while True:
            p = yield Pt("Pick position (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            self._t(p, f"{v:g}", "ES_TEXT")
            v += st
            self.refresh()

    def c_inr(self):
        sel = yield Sel("INR Select texts in the order to be numbered:")
        a = yield Num("Starting number <1>:", default=1.0)
        st = yield Num("Increment <1>:", default=1.0)
        v = a if a is not None else 1.0
        for t in self._texts(sel):
            t["text"] = f"{v:g}"
            v += st if st is not None else 1.0

    def c_adv(self):
        sel = yield Sel("ADV Select texts (numeric):")
        v = yield Num("Value to add:")
        if v is None or isinstance(v, str):
            return
        for t in self._texts(sel):
            n = E.add_value(t["text"], v)
            if n is not None:
                t["text"] = n

    def c_rnd(self):
        sel = yield Sel("RND Select elevation texts - round to 0.005:")
        for t in self._texts(sel):
            if E.is_number(t["text"]):
                t["text"] = f"{E.round_step(float(t['text'])):.3f}"

    def c_apt(self):
        sel = yield Sel("APT Select texts:")
        pre = yield Txt("Prefix <none>:", default="")
        suf = yield Txt("Suffix <none>:", default="")
        for t in self._texts(sel):
            t["text"] = f"{pre or ''}{t['text']}{suf or ''}"

    def c_tmt(self):
        sel = yield Sel("TMT Select texts to trim spaces:")
        for t in self._texts(sel):
            t["text"] = " ".join(t["text"].split())

    def c_stc(self):
        sel = yield Sel("STC Select texts to scale:")
        f = yield Num("Scale factor:")
        if f and not isinstance(f, str) and f > 0:
            for t in self._texts(sel):
                t["h"] = t.get("h", self._h()) * f

    def c_rtb(self):
        sel = yield Sel("RTB Select texts to rotate:")
        a = yield Num("Rotation angle (degrees) <0>:", default=0.0)
        for t in self._texts(sel):
            t["rot"] = math.radians(a or 0.0)

    # ------------------------------------------------------------------ maths / statistics
    def _nums(self, sel):
        return [v for v in (self._val(t) for t in self._texts(sel)) if v is not None]

    def _threshold(self, sel, above):
        v = yield Num("Threshold value:")
        if v is None or isinstance(v, str):
            return
        hit = [t for t in self._texts(sel) if self._val(t) is not None and
               ((self._val(t) > v) if above else (self._val(t) < v))]
        self.doc.selection = hit
        self.log(f"{len(hit)} texts {'above' if above else 'below'} {v:g} are selected.")

    def c_max(self):
        sel = yield Sel("MAX Select texts:")
        yield from self._threshold(sel, True)

    def c_min(self):
        sel = yield Sel("MIN Select texts:")
        yield from self._threshold(sel, False)

    def c_ttl(self):
        sel = yield Sel("TTL Select numeric texts - total:")
        self.log(f"Total = {sum(self._nums(sel)):.3f}  ({len(self._nums(sel))} values)")

    def c_stat(self):
        sel = yield Sel("STAT Select numeric texts:")
        s = E.stats(self._nums(sel))
        if s:
            self.log("Count %d  Min %.3f  Max %.3f  Sum %.3f  Mean %.3f  Std %.3f  Range %.3f" %
                     (s["count"], s["min"], s["max"], s["sum"], s["mean"], s["std"], s["range"]))

    # ------------------------------------------------------------------ area
    def c_amo(self):
        sel = yield Sel("AMO Select closed polylines - area of multiple objects:")
        tot = 0.0
        for i, e in enumerate([x for x in sel if self._closed(x)], 1):
            a = G.polygon_area(e["pts"])
            tot += a
            self.log(f"  {i}: {a:.3f} sq.m  ({a / G.CENT_M2:.3f} cents)")
        self.log("TOTAL: " + G.area_text(tot))

    def c_ae(self):
        r = yield One("AE Select closed polyline:")
        if r and self._closed(r[0]):
            a = G.polygon_area(r[0]["pts"])
            self._t(G.centroid(r[0]["pts"]), f"{a:.3f}", "ES_AREA")
            self.log(G.area_text(a))

    def c_rear(self):
        r = yield One("REAR Select closed polyline:")
        if r and self._closed(r[0]):
            a, u = G.polygon_area(r[0]["pts"]), None
            u = G.area_units(a)
            c = G.centroid(r[0]["pts"])
            for i, s in enumerate((f"{u['sq.m']:.2f} sq.m", f"{u['sq.ft']:.2f} sq.ft", f"{u['cent']:.3f} cent",
                                   f"{u['acre']:.4f} acre", f"{u['hectare']:.4f} ha")):
                self._t((c[0], c[1] - i * self._h() * 1.5), s, "ES_AREA")

    def c_ase(self):
        sel = yield Sel("ASE Select closed polylines - sort by area:")
        items = sorted(((G.polygon_area(e["pts"]), e) for e in sel if self._closed(e)), key=lambda t: t[0])
        for i, (a, e) in enumerate(items, 1):
            self.log(f"  {i}: {a:.3f} sq.m at ({G.centroid(e['pts'])[0]:.1f}, {G.centroid(e['pts'])[1]:.1f})")

    def c_scen(self):
        sel = yield Sel("SCEN Select closed polylines:")
        f = yield Num("Scale factor about the centroid:")
        if f and not isinstance(f, str) and f > 0:
            for e in sel:
                if self._closed(e):
                    e["pts"] = E.scale_polygon(e["pts"], f)

    def c_atmp(self):
        sel = yield Sel("ATMP Select closed polylines for the area table:")
        p = yield Pt("Specify table position (top left):")
        if p is None or isinstance(p, str):
            return
        h = self._h()
        self.doc.add_text(p, "No   Area sq.m   Cent", "ES_TABLE", h=h)
        tot = 0.0
        rows = [e for e in sel if self._closed(e)]
        for i, e in enumerate(rows, 1):
            a = G.polygon_area(e["pts"])
            tot += a
            self.doc.add_text((p[0], p[1] - i * h * 1.6), f"{i:<4} {a:>10.2f}   {a / G.CENT_M2:.3f}", "ES_TABLE", h=h)
        self.doc.add_text((p[0], p[1] - (len(rows) + 1) * h * 1.6), f"TOTAL {tot:.2f}   {tot / G.CENT_M2:.3f}", "ES_TABLE", h=h)

    def _divide(self, mode):
        r = yield One("Select the polygon to divide:")
        if not r or not self._closed(r[0]):
            return
        e = r[0]
        total = G.polygon_area(e["pts"])
        if mode == "A":
            v = yield Num(f"Area of each part (sq.m) <total {total:.2f}>:")
            if not v or isinstance(v, str) or v <= 0:
                return
            n = max(1, int(total // v))
            areas = [v] * n + ([total - v * n] if total - v * n > 1e-6 else [])
        elif mode == "P":
            v = yield Num("Percentage of the first part (0-100):")
            if not v or isinstance(v, str) or not 0 < v < 100:
                return
            areas = [total * v / 100.0, total * (1 - v / 100.0)]
        else:
            v = yield Num("Number of equal divisions:")
            if not v or isinstance(v, str) or v < 2:
                return
            areas = [total / int(v)] * int(v)
        az = yield Num("Direction of dividing lines (bearing, degrees) <0>:", default=0.0)
        parts, lines = E.divide_polygon(e["pts"], az or 0.0, areas)
        for i, p_ in enumerate(parts, 1):
            self.doc.add_poly(p_, "ES_DIVIDE", True)
            ar = G.polygon_area(p_)
            self._t(G.centroid(p_), f"{i}: {ar:.2f} ({ar / G.CENT_M2:.2f} c)", "ES_DIVIDE")
        for l in lines:
            self.doc.add_poly(list(l), "ES_DIVIDE", False)
        self.log(f"Polygon divided into {len(parts)} parts.")

    def c_diva(self):
        yield from self._divide("A")

    def c_divp(self):
        yield from self._divide("P")

    def c_divn(self):
        yield from self._divide("N")

    c_divm = c_divn

    # ------------------------------------------------------------------ interpolate / elevate
    def _two_texts(self):
        a = yield One("Select first elevation text:")
        if not a or a[0]["kind"] != "text" or self._val(a[0]) is None:
            self.log("Select a numeric text.")
            return None
        b = yield One("Select second elevation text:")
        if not b or b[0]["kind"] != "text" or self._val(b[0]) is None:
            self.log("Select a numeric text.")
            return None
        return a[0], b[0]

    def c_ism(self):
        pair = yield from self._two_texts()
        if pair:
            a, b = pair
            mid = ((a["p"][0] + b["p"][0]) / 2, (a["p"][1] + b["p"][1]) / 2)
            self._t(mid, f"{(self._val(a) + self._val(b)) / 2:.3f}", "ES_INTERP")

    def c_isp(self):
        pair = yield from self._two_texts()
        if pair:
            a, b = pair
            p = yield Pt("Specify point:")
            if p is not None and not isinstance(p, str):
                self._t(p, f"{E.interp_at(a['p'], self._val(a), b['p'], self._val(b), p):.3f}", "ES_INTERP")

    def c_isn(self):
        pair = yield from self._two_texts()
        if pair:
            a, b = pair
            n = yield Num("Number of intermediate values:")
            if n and not isinstance(n, str) and n >= 1:
                for p, v in E.interp_n(a["p"], self._val(a), b["p"], self._val(b), int(n)):
                    self._t(p, f"{v:.3f}", "ES_INTERP")

    def c_isd(self):
        pair = yield from self._two_texts()
        if pair:
            a, b = pair
            d = yield Num("Distance from the first text:")
            if d is not None and not isinstance(d, str):
                p, v = E.interp_dist(a["p"], self._val(a), b["p"], self._val(b), d)
                self._t(p, f"{v:.3f}", "ES_INTERP")

    def c_itgp(self):
        from avmkcad.core.tin import TIN
        pts = self.doc.tin_points()
        if len(pts) < 3:
            self.log("Need at least 3 survey points with levels.")
            return
        tin = TIN(pts)
        while True:
            p = yield Pt("ITGP Pick point to read the TIN level (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            z = tin.elevation(*p)
            if z is None:
                self.log("Point is outside the surveyed area.")
            else:
                self._t(p, f"{z:.3f}", "ES_INTERP")
                self.log(f"Level = {z:.3f}")

    def c_cep(self):
        sel = yield Sel("CEP Select elevation texts - create survey points:")
        n = 0
        for t in self._texts(sel):
            v = self._val(t)
            if v is not None:
                self.doc.add_point(t["p"][0], t["p"][1], v)
                n += 1
        self.log(f"{n} survey points created from elevation texts.")

    def es_cet(self):
        n = 0
        for p in self.doc.points:
            if p.get("code") != "FMB":
                self._t((p["x"], p["y"]), f"{p['z']:.3f}", "ES_ELEV")
                n += 1
        self.refresh()
        self.log(f"{n} elevation texts created from survey points.")

    # ------------------------------------------------------------------ window macros
    def _window(self, crossing):
        a = yield Pt("Specify first corner:")
        if a is None or isinstance(a, str):
            return None
        b = yield Pt("Specify opposite corner:", base=a,
                     rubber=lambda cur: [[a, (cur[0], a[1]), cur, (a[0], cur[1]), a]])
        if b is None or isinstance(b, str):
            return None
        win = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        return C.window_select(self.doc.selectable_entities(), win, crossing)

    def c_cc(self):
        ents = yield from self._window(True)
        if not self._need(ents):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return
        p = yield Pt("Specify second point:", base=b)
        if p is None or isinstance(p, str):
            return
        for e in ents:
            n = C.clone(e)
            C.translate(n, p[0] - b[0], p[1] - b[1])
            self.doc.entities.append(n)

    def c_ew(self):
        ents = yield from self._window(False)
        if self._need(ents):
            self._remove(ents)
            self.log(f"{len(ents)} objects erased.")

    def c_mw(self):
        ents = yield from self._window(False)
        if not self._need(ents):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return
        p = yield Pt("Specify second point:", base=b)
        if p is not None and not isinstance(p, str):
            for e in ents:
                C.translate(e, p[0] - b[0], p[1] - b[1])

    # ------------------------------------------------------------------ layers
    def _names(self, text):
        out = []
        pats = [t.strip() for t in (text or "").replace(";", ",").split(",") if t.strip()]
        for lay in self.doc.layer_names():
            if any(fnmatch.fnmatch(lay.upper(), p.upper()) for p in pats):
                out.append(lay)
        return out

    def _set_layers(self, layers, key, value):
        for l in layers:
            self.doc.set_layer_flag(l, key, value)
        self.refresh()
        self.log(f"{len(layers)} layer(s): {key} = {value}")

    def _by_name(self, key, value, prompt):
        t = yield Txt(prompt + " (names, * allowed, comma separated):")
        names = self._names(t)
        if not names:
            self.log("No matching layer.")
            return
        self._set_layers(names, key, value)

    def _by_pick(self, key, value):
        r = yield One("Select an object on the layer:")
        if r:
            self._set_layers([r[0]["layer"]], key, value)

    def c_ofn(self):
        yield from self._by_name("off", True, "OFN Layers to switch OFF")

    def c_on(self):
        yield from self._by_name("off", False, "ON Layers to switch ON")

    def c_frn(self):
        yield from self._by_name("frozen", True, "FRN Layers to FREEZE")

    def c_thn(self):
        yield from self._by_name("frozen", False, "THN Layers to THAW")

    def c_lkn(self):
        yield from self._by_name("locked", True, "LKN Layers to LOCK")

    def c_uln(self):
        yield from self._by_name("locked", False, "ULN Layers to UNLOCK")

    def c_of(self):
        yield from self._by_pick("off", True)

    def c_fr(self):
        yield from self._by_pick("frozen", True)

    def c_lk(self):
        yield from self._by_pick("locked", True)

    def c_ul(self):
        yield from self._by_pick("locked", False)

    def es_onn(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "off", False)
        self.refresh()

    def es_off(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "off", l != self.cur_layer)
        self.refresh()

    def es_frr(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "frozen", l != self.cur_layer)
        self.refresh()

    def es_thh(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "frozen", False)
        self.refresh()

    def es_lkk(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "locked", True)
        self.refresh()

    def es_ull(self):
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "locked", False)
        self.refresh()

    def c_slo(self):
        sel = yield Sel("SLO Select objects - keep their layers ON, switch the rest OFF:")
        keep = {e["layer"] for e in sel}
        for l in self.doc.layer_names():
            self.doc.set_layer_flag(l, "off", l not in keep)
        self.refresh()

    def c_mcl(self):
        t = yield Txt("MCL Layer name to make current:")
        names = self._names(t)
        if names:
            self.cur_layer = names[0]
            self.update_status()
            self.log(f"Current layer: {names[0]}")

    def c_lset(self):
        r = yield One("LSET Select an object - its layer becomes current:")
        if r:
            self.cur_layer = r[0]["layer"]
            self.update_status()
            self.log(f"Current layer: {self.cur_layer}")

    def c_lc(self):
        sel = yield Sel("LC Select objects to move to the current layer:")
        for e in sel:
            e["layer"] = self.cur_layer

    def c_dsl(self):
        r = yield One("DSL Select an object - all objects on its layer will be deleted:")
        if r:
            lay = r[0]["layer"]
            gone = [e for e in self.doc.entities if e["layer"] == lay]
            self._remove(gone)
            self.log(f"{len(gone)} objects deleted from layer {lay}.")

    def c_ql(self):
        t = yield Txt("QL New layer name:")
        if t:
            t = "".join("_" if ch in '<>/\\":;?*|=`,' else ch for ch in t).strip()
            self.doc.set_layer_flag(t, "off", False)
            self.cur_layer = t
            self.update_status()
            self.log(f"Layer {t} created and made current.")

    def c_rn(self):
        old = yield Txt("RN Layer to rename:")
        if not old:
            return
        new = yield Txt("New name:")
        if new:
            for e in self.doc.entities:
                if e["layer"] == old:
                    e["layer"] = new
            if old in self.doc.layer_state:
                self.doc.layer_state[new] = self.doc.layer_state.pop(old)
            if old in self.doc.layer_colors:
                self.doc.layer_colors[new] = self.doc.layer_colors.pop(old)
            if self.cur_layer == old:
                self.cur_layer = new
            self.update_status()

    def c_by(self):
        sel = yield Sel("BY Select objects - set properties ByLayer:")
        for e in sel:
            e.pop("lt", None)

    # ------------------------------------------------------------------ view
    def c_ze(self):
        self.canvas.push_view()
        self.canvas.zoom_extents()
        yield from ()

    def c_zp(self):
        if not self.canvas.zoom_previous():
            self.log("No previous view.")
        yield from ()

    def c_zw(self):
        a = yield Pt("ZW First corner:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Opposite corner:", base=a, rubber=lambda cur: [[a, (cur[0], a[1]), cur, (a[0], cur[1]), a]])
        if b is not None and not isinstance(b, str):
            self.canvas.push_view()
            self.canvas.zoom_window(a[0], a[1], b[0], b[1])

    def c_zc(self):
        c = yield Pt("ZC Center point:")
        if c is None or isinstance(c, str):
            return
        h = yield Num("Height of the view:")
        if h and not isinstance(h, str):
            self.canvas.zoom_center(c[0], c[1], h)

    def c_zs(self):
        f = yield Num("ZS Scale factor (2 = zoom in x2, 0.5 = out):")
        if f and not isinstance(f, str) and f > 0:
            self.canvas.zoom_factor(f)

    def c_z8(self):
        self.canvas.zoom_factor(0.5)
        yield from ()

    # ------------------------------------------------------------------ misc / survey utilities
    def c_ldxf(self):
        r = yield One("LDXF Select an object:")
        if r:
            e = r[0]
            self.log("  " + ", ".join(f"{k}={v}" for k, v in e.items() if k != "pts") +
                     (f", vertices={len(e['pts'])}" if "pts" in e else ""))

    def c_dgrid(self):
        step = yield Num("DGRID Grid interval:")
        if not step or isinstance(step, str) or step <= 0:
            return
        a = yield Pt("First corner:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Opposite corner:", base=a, rubber=lambda cur: [[a, (cur[0], a[1]), cur, (a[0], cur[1]), a]])
        if b is None or isinstance(b, str):
            return
        x0, x1 = sorted((a[0], b[0]))
        y0, y1 = sorted((a[1], b[1]))
        x0, y0 = math.floor(x0 / step) * step, math.floor(y0 / step) * step
        xs = [x0 + i * step for i in range(int((x1 - x0) / step) + 2)]
        ys = [y0 + i * step for i in range(int((y1 - y0) / step) + 2)]
        if len(xs) * len(ys) > 40000:
            self.log("Too many grid lines - use a bigger interval.")
            return
        for x in xs:
            self.doc.add_poly([(x, ys[0]), (x, ys[-1])], "ES_GRID", False)
            self._t((x, ys[0] - self._h()), f"{x:g}", "ES_GRID")
        for y in ys:
            self.doc.add_poly([(xs[0], y), (xs[-1], y)], "ES_GRID", False)
            self._t((xs[0] - self._h() * 2, y), f"{y:g}", "ES_GRID")

    def c_snp(self):
        sel = yield Sel("SNP Select texts to snap to the grid:")
        step = yield Num("Grid spacing:")
        if step and not isinstance(step, str) and step > 0:
            for t in self._texts(sel):
                t["p"] = E.snap_to_grid(t["p"], step)

    def c_cit(self):
        sel = yield Sel("CIT Select texts - circle around each:")
        for t in self._texts(sel):
            self.doc.add_circle(t["p"], max(len(t["text"]), 2) * t.get("h", self._h()) * 0.45, "ES_MARK")

    def c_bxt(self):
        sel = yield Sel("BXT Select texts - box around each:")
        for t in self._texts(sel):
            self.doc.add_poly(E.box_around(t["p"], t["text"], t.get("h", self._h())), "ES_MARK", True)

    def c_pll(self):
        while True:
            p = yield Pt("PLL Pick point for the leader (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            q = yield Pt("Pick text position:", base=p)
            if q is None or isinstance(q, str):
                return
            self.doc.add_poly([p, q], "ES_LEADER", False)
            self._t((q[0], q[1] + self._h()), f"E = {p[0]:.3f}", "ES_LEADER")
            self._t((q[0], q[1] - self._h() * 0.4), f"N = {p[1]:.3f}", "ES_LEADER")

    def c_en(self):
        while True:
            p = yield Pt("EN Pick point (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            self._t((p[0], p[1] + self._h()), f"{p[0]:.3f}, {p[1]:.3f}", "ES_EN")

    def c_mdi(self):
        while True:
            a = yield Pt("MDI First point (Enter to finish):")
            if a is None or isinstance(a, str):
                return
            b = yield Pt("Second point:", base=a)
            if b is None or isinstance(b, str):
                return
            ang = C.ang(a, b)
            self._t(C.polar(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), ang + math.pi / 2, self._h()),
                    f"{math.dist(a, b):.2f}", "ES_MEASURE", readable_rot(ang))

    def c_mcr(self):
        yield from self.c_mdi()

    def c_2pr(self):
        a = yield Pt("2PR First corner:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Opposite corner:", base=a, rubber=lambda cur: [[a, (cur[0], a[1]), cur, (a[0], cur[1]), a]])
        if b is not None and not isinstance(b, str):
            self.doc.add_poly([a, (b[0], a[1]), b, (a[0], b[1])], self.cur_layer, True)

    def c_3pr(self):
        a = yield Pt("3PR First point:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Second point (one side):", base=a)
        if b is None or isinstance(b, str):
            return
        c = yield Pt("Third point (width):", base=b, rubber=lambda cur: [E.rect_from_3pts(a, b, cur) + [a]]
                     if E.rect_from_3pts(a, b, cur) else [])
        r = E.rect_from_3pts(a, b, c) if c is not None and not isinstance(c, str) else None
        if r:
            self.doc.add_poly(r, self.cur_layer, True)

    def c_crtr(self):
        s = yield Pt("CRTR Start point of the base triangle <0,0>:")
        p0 = s if isinstance(s, tuple) else (0.0, 0.0)
        c = yield Num("Length of side 1 (base):")
        if not c or isinstance(c, str):
            return
        a = yield Num("Length of side 2:")
        if not a or isinstance(a, str):
            return
        b = yield Num("Length of side 3:")
        if not b or isinstance(b, str):
            return
        tri = E.triangle_from_sides(p0, a, b, c)
        if not tri:
            self.log("These three lengths cannot form a triangle.")
            return
        self.doc.add_poly(tri, "ES_TRIANGLE", True)
        for i, (p, q) in enumerate(((tri[0], tri[1]), (tri[1], tri[2]), (tri[2], tri[0]))):
            ang = C.ang(p, q)
            self._t(C.polar(((p[0] + q[0]) / 2, (p[1] + q[1]) / 2), ang + math.pi / 2, self._h()),
                    f"{math.dist(p, q):.2f}", "ES_TRIANGLE", readable_rot(ang))
        self.log("Triangle area = " + G.area_text(G.polygon_area(tri)))

    def c_drs(self):
        from avmkcad.core.tin import TIN
        pts = self.doc.tin_points()
        if len(pts) < 3:
            self.log("Need at least 3 survey points with levels.")
            return
        a = yield Pt("DRS Section start point:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Section end point:", base=a)
        if b is None or isinstance(b, str):
            return
        iv = yield Num("Station interval <5>:", default=5.0)
        ve = yield Num("Vertical exaggeration <1>:", default=1.0)
        o = yield Pt("Where to draw the section (origin):")
        if o is None or isinstance(o, str):
            return
        tin = TIN(pts)
        L = math.dist(a, b)
        iv, ve = (iv or 5.0), (ve or 1.0)
        n = max(1, int(L / iv))
        stations = [min(i * iv, L) for i in range(n + 1)] + ([L] if L - n * iv > 1e-6 else [])
        prof = []
        for s in stations:
            x, y = a[0] + (b[0] - a[0]) * s / L, a[1] + (b[1] - a[1]) * s / L
            z = tin.elevation(x, y)
            if z is not None:
                prof.append((s, z))
        if len(prof) < 2:
            self.log("The section line is outside the surveyed area.")
            return
        zmin = min(z for _, z in prof)
        base = math.floor(zmin) - 1
        self.doc.add_poly([(o[0] + s, o[1] + (z - base) * ve) for s, z in prof], "ES_SECTION", False)
        self.doc.add_poly([(o[0], o[1]), (o[0] + L, o[1])], "ES_SECTION", False)
        for s, z in prof:
            self.doc.add_poly([(o[0] + s, o[1]), (o[0] + s, o[1] + (z - base) * ve)], "ES_SECTION", False)
            self._t((o[0] + s, o[1] - self._h() * 2), f"{s:.1f}", "ES_SECTION", math.pi / 2)
            self._t((o[0] + s, o[1] + (z - base) * ve + self._h()), f"{z:.2f}", "ES_SECTION", math.pi / 2)
        self._last_section = prof
        self.log(f"Section drawn: {len(prof)} stations, length {L:.2f}, datum {base}. Use ESD to export it to CSV.")

    def es_esd(self):
        from PySide6.QtWidgets import QFileDialog
        prof = getattr(self, "_last_section", None)
        if not prof:
            raise ValueError("Draw a section first (DRS).")
        path, _ = QFileDialog.getSaveFileName(self, "Export section data", "section.csv", "CSV (*.csv)")
        if path:
            with open(path, "w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["Chainage", "Ground level"])
                w.writerows((f"{s:.3f}", f"{z:.3f}") for s, z in prof)
            self.log(f"Section data saved: {path}")

    # ------------------------------------------------------------------ geo (UTM <-> lat/long, KML)
    def c_sds(self):
        z = yield Num(f"SDS UTM zone number (1-60) <{getattr(self, 'utm_zone', 44)}>:", default=float(getattr(self, "utm_zone", 44)))
        h = yield Kw("Hemisphere [North/South] <North>:", ("North", "South"), default="North")
        if z and 1 <= int(z) <= 60:
            self.utm_zone, self.utm_north = int(z), (h != "South")
            self.log(f"Datum: WGS84 UTM zone {self.utm_zone}{'N' if self.utm_north else 'S'}")

    def c_fll(self):
        while True:
            p = yield Pt("FLL Pick a point for latitude / longitude (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            lat, lon = geo.utm_to_latlon(p[0], p[1], getattr(self, "utm_zone", 44), getattr(self, "utm_north", True))
            self.log(f"Lat {lat:.8f}  Long {lon:.8f}   ({geo.dms(lat)}  {geo.dms(lon, False)})")
            self._t((p[0], p[1] + self._h() * 1.2), f"{lat:.6f}, {lon:.6f}", "ES_LATLONG")

    def c_mll(self):
        r = yield One("MLL Select a line / polyline:")
        if r and r[0]["kind"] == "poly":
            for p in r[0]["pts"]:
                lat, lon = geo.utm_to_latlon(p[0], p[1], getattr(self, "utm_zone", 44), getattr(self, "utm_north", True))
                self._t((p[0], p[1] + self._h()), f"{lat:.6f}, {lon:.6f}", "ES_LATLONG")

    def es_kmle(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Export to KML", "drawing.kml", "KML (*.kml)")
        if not path:
            return
        z, n = getattr(self, "utm_zone", 44), getattr(self, "utm_north", True)
        ll = lambda p: tuple(reversed(geo.utm_to_latlon(p[0], p[1], z, n)))
        feats = []
        for e in self.doc.visible_entities():
            if e["kind"] == "poly":
                feats.append(("line", e["layer"], [ll(p) for p in e["pts"]], bool(e.get("closed"))))
            elif e["kind"] == "text":
                feats.append(("point", e["text"], [ll(e["p"])], False))
        for p in self.doc.points:
            feats.append(("point", str(p["no"]), [ll((p["x"], p["y"]))], False))
        geo.kml_write(path, feats)
        self.log(f"{len(feats)} features exported to KML: {path}  (UTM zone {z}{'N' if n else 'S'})")

    def es_kmli(self):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Import KML", "", "KML (*.kml)")
        if not path:
            return
        z, n = getattr(self, "utm_zone", 44), getattr(self, "utm_north", True)
        xy = lambda c: geo.latlon_to_utm(c[1], c[0], z, n)[:2]
        cnt = 0
        for kind, name, coords, closed in geo.kml_read(path):
            if kind == "point":
                x, y = xy(coords[0])
                self.doc.add_point(x, y, 0.0, name)
            else:
                self.doc.add_poly([xy(c) for c in coords], "KML", closed)
            cnt += 1
        self.refresh(True)
        self.log(f"{cnt} KML features imported (UTM zone {z}{'N' if n else 'S'}).")

    # ------------------------------------------------------------------ CSV exchange
    def _export_csv(self, mode):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getSaveFileName(self, "Export to CSV", "points.csv", "CSV (*.csv)")
        if not path:
            return
        sel = self.doc.selection or self.doc.entities
        rows = []
        for e in sel:
            if e["kind"] == "text":
                x, y = e["p"]
                z = e["text"] if (mode in (2, 3) and E.is_number(e["text"])) else ""
                code = "" if (mode in (2, 3) and E.is_number(e["text"])) else e["text"]
                rows.append([f"{x:.3f}", f"{y:.3f}"] + ([z] if mode >= 2 else []) + [code])
        if not self.doc.selection:
            for p in self.doc.points:
                rows.append([f"{p['x']:.3f}", f"{p['y']:.3f}"] + ([f"{p['z']:.3f}"] if mode >= 2 else []) + [p["code"]])
        with open(path, "w", newline="") as f:
            csv.writer(f).writerows(rows)
        self.log(f"{len(rows)} rows exported: {path}")

    def _import_csv(self, mode):
        from PySide6.QtWidgets import QFileDialog
        path, _ = QFileDialog.getOpenFileName(self, "Import CSV as text", "", "CSV/TXT (*.csv *.txt)")
        if not path:
            return
        n = 0
        with open(path, encoding="utf-8-sig", errors="ignore") as f:
            for row in csv.reader(f):
                try:
                    x, y = float(row[0]), float(row[1])
                except (ValueError, IndexError):
                    continue
                label = row[2] if mode == 1 else (row[2] if mode == 2 else row[2])
                if mode >= 2 and len(row) > 3 and row[3].strip():
                    label = f"{row[2]} {row[3]}".strip()
                self.doc.add_text((x, y), label if len(row) > 2 else "", "ES_IMPORT", h=self._h())
                n += 1
        self.refresh(True)
        self.log(f"{n} texts imported.")

    def es_exp1(self): self._export_csv(1)
    def es_exp2(self): self._export_csv(2)
    def es_exp3(self): self._export_csv(3)
    def es_imp1(self): self._import_csv(1)
    def es_imp2(self): self._import_csv(2)
    def es_imp3(self): self._import_csv(3)

    # ------------------------------------------------------------------ menu + command list
    ES_MENU = [
        ("Prepare drawings / polylines", ["RPL", "PJ", "MRKD", "MCH", "BRK", "MSE", "MCD", "MEN", "BCW", "BAW", "ETE", "ELT"]),
        ("Text", ["RTC", "CCA", "CJ", "ALT", "ALP", "ITX", "CPT", "ADT", "DVT", "SQN", "INR", "ADV", "RND", "APT", "TMT",
                  "STC", "RTB", "T1", "T2", "T3", "T4"]),
        ("Maths and statistics", ["MAX", "MIN", "TTL", "STAT"]),
        ("Interpolate / elevate", ["ISM", "ISP", "ISN", "ISD", "ITGP", "CEP", "CET", "DRS", "ESD"]),
        ("Area / divide", ["AMO", "AE", "REAR", "ASE", "SCEN", "ATMP", "DIVA", "DIVP", "DIVN", "DIVM"]),
        ("Convert units", ["M2F", "FTOM", "SMTSF", "SM2SY", "LTMT", "CTMT"]),
        ("Layers", ["OFN", "ON", "OF", "OFF", "ONN", "SLO", "FRN", "THN", "FR", "FRR", "THH", "LKN", "ULN", "LK", "UL",
                    "LKK", "ULL", "MCL", "LSET", "LC", "DSL", "QL", "RN", "BY"]),
        ("Linetype and units", ["CEN", "CONT", "DAS", "DOT", "HID", "UN0", "UN1", "UN2", "UN3", "UN4"]),
        ("Zoom and view", ["ZE", "ZP", "ZW", "ZC", "ZS", "Z8"]),
        ("Select macros", ["CC", "EW", "MW"]),
        ("Survey utilities", ["DGRID", "SNP", "CIT", "BXT", "PLL", "EN", "MDI", "2PR", "3PR", "CRTR", "LDXF", "OS0", "UB"]),
        ("Lat / long and KML", ["SDS", "FLL", "MLL", "KMLE", "KMLI"]),
        ("CSV exchange", ["EXP1", "EXP2", "EXP3", "IMP1", "IMP2", "IMP3"]),
    ]

    def build_es_menu(self):
        from avmkcad.core import es_catalog
        m = self.menuBar().addMenu("Survey &Utilities")
        for title, cmds in self.ES_MENU:
            sub = m.addMenu(title)
            for sc in cmds:
                row = es_catalog.lookup(sc)
                self._cmd_action(sub, f"{row[2] if row else sc}  ({sc})", sc)
        m.addSeparator()
        self.act(m, "Command list - what is available / planned", self.show_command_list)

    def show_command_list(self):
        from avmkcad.core import es_catalog
        self.log("=== Survey Utilities - type the short name in the command line ===")
        for title, cmds in self.ES_MENU:
            self.log(f"{title}: " + "  ".join(cmds))
        sm = es_catalog.summary()
        tot = {"Done": 0, "Partial": 0, "Planned": 0, "Not needed": 0}
        for d in sm.values():
            for k, v in d.items():
                tot[k] = tot.get(k, 0) + v
        self.log(f"Reference list: {sum(tot.values())} commands - done {tot['Done']}, partial {tot['Partial']}, "
                 f"planned {tot['Planned']}, not needed {tot['Not needed']}.  Typing a planned command shows its name.")

    # ------------------------------------------------------------------ small instant commands
    def es_elt(self):
        if self.doc.entities:
            self.doc.entities.pop()
            self.refresh()

    def es_ub(self):
        self.undo()

    def es_os0(self):
        self.canvas.osnap = False
        self.update_status()

    def es_qy(self):
        self.close()

    def es_qcr(self):
        self.show_command_list()

    es_ocr = es_qcr


# ---------------------------------------------------------------- generated commands
def _make_prec(n):
    def gen(self):
        sel = yield Sel(f"T{n} Select numeric texts - {n} decimal place(s):")
        for t in self._texts(sel):
            r = E.set_precision(t["text"], n)
            if r is not None:
                t["text"] = r
    return gen


def _make_unit(n):
    def gen(self):
        self.prec = n
        self.update_status()
        self.log(f"Display precision set to {n} decimals.")
        yield from ()
    return gen


def _make_lt(name):
    def gen(self):
        sel = yield Sel(f"Select objects to set the {name.title()} linetype:")
        for e in sel:
            if name == "CONTINUOUS":
                e.pop("lt", None)
            else:
                e["lt"] = name
    return gen


def _make_conv(key):
    def gen(self):
        sel = yield Sel(f"{key} Select texts holding the value to convert:")
        n = 0
        for t in self._texts(sel):
            r = E.convert_value(t["text"], key)
            if r is not None:
                t["text"] = r
                n += 1
        self.log(f"{n} texts converted ({key}).")
    return gen


for _n in range(1, 5):
    setattr(ESCommands, f"c_t{_n}", _make_prec(_n))
for _n in range(0, 5):
    setattr(ESCommands, f"c_un{_n}", _make_unit(_n))
for _k, _v in LT_NAME.items():
    setattr(ESCommands, f"c_{_k.lower()}", _make_lt(_v))
for _k in CONVERT_CMDS:
    setattr(ESCommands, f"c_{_k.lower()}", _make_conv(_k))
