"""Survey tools (FMB ladder, A1/A2/A3, AV, AD, SD, EQCALC, ENZ contours) ported from the user's AutoLISP routines."""
import csv
import math

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from avmkcad.core import fmb
from avmkcad.core import geometry as G
from avmkcad.core import tools as T
from avmkcad.core.tin import TIN
from avmkcad.ui.dialogs import FormDialog, LadderTableDialog


def _yes(s):
    return str(s).strip().lower().startswith("y")


def _words(s):
    return [w.upper() for w in str(s).replace(",", " ").split() if w.strip()]


class ExtraTools:
    # ------------------------------------------------------------------ menu
    def _remove(self, prefixes):
        self.doc.remove_layers(prefixes)
        self.refresh()

    # ------------------------------------------------------------------ window tool
    def start_window(self, msg, cb):
        self.tool_cb = cb
        self.start_tool("win", msg)

    def in_window(self, win):
        x0, y0, x1, y1 = win
        inside = lambda p: x0 <= p[0] <= x1 and y0 <= p[1] <= y1
        polys = [e for e in self.doc.entities if e["kind"] == "poly" and all(inside(q) for q in e["pts"])]
        texts = [e for e in self.doc.entities if e["kind"] == "text" and inside(e["p"])]
        pts = [p for p in self.doc.points if inside((p["x"], p["y"]))]
        return polys, texts, pts

    # ------------------------------------------------------------------ FMBX
    def fmb_ladder_table(self):
        dlg = LadderTableDialog(self)
        if not dlg.exec():
            return
        self._fmb_start(dlg.fmb_rows())

    def fmb_ladder_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select FMB ladder file", "",
                                              "Ladder (*.csv *.xlsx *.xlsm);;All (*.*)")
        if not path:
            return
        self._fmb_start(fmb.read_table(path))

    def _fmb_start(self, rows):
        chains = fmb.parse(rows)
        if not chains:
            raise ValueError("No chain lines found. Check the ladder layout:\nROW, L1, L2, C, R1, R2 (read bottom-up): "
                             "start letter, chainages, length, end letter.")
        self.log(f"{len(chains)} chain lines read:")
        for c in chains:
            self.log(f"  {c[0]}-{c[1]}  {c[2]:.1f}  ({len(c[3])} offsets)")
        a, b = chains[0][0], chains[0][1]
        dlg = FormDialog(self, "FMB ladder", [("e", "Start station position E", "0"),
                                              ("n", "Start station position N", "0"),
                                              ("base", f"Start chain e.g. H-A (blank = {a}-{b}, bottom chain)", ""),
                                              ("th", "Text height", "1.5")],
                         f"The start chain is drawn towards the east; every other station is placed from the chain "
                         f"lengths (each needs two known lengths). If some stations cannot be placed, choose a start "
                         f"chain that belongs to a closed triangle. Use 'FMB adjust' afterwards to mirror / flip "
                         f"stations and to join the boundary.")
        if not dlg.exec():
            return
        v = dlg.values()
        base = tuple(x for x in v["base"].upper().replace("-", " ").split()) or None
        if base and len(base) != 2:
            raise ValueError("Start chain must look like H-A")
        self.fmb = {"chains": chains, "p0": (float(v["e"]), float(v["n"])), "th": float(v["th"]), "base": base,
                    "mirror": False, "flip": [], "bl": [], "close": True, "sub": []}
        self._fmb_draw(True)
        self.log("Check the shape. If it looks wrong: Survey Tools > FMB adjust (Mirror / Flip station).")

    def _fmb_draw(self, zoom=False):
        st = self.fmb
        self.doc.remove_layers(["FMB_"])
        self.doc.remove_fmb_points()
        res = fmb.build(st["chains"], st["p0"], st["mirror"], st["flip"], st.get("base"))
        st["res"] = res
        for n in res["notes"]:
            self.log(n)
        if res["missing"]:
            self.log("WARNING: could not place station(s) " + " ".join(res["missing"]) +
                     ". Each station needs two known chain lengths to stations already placed. Try another start "
                     "chain (FMB adjust > Start chain) or add the missing diagonal / tie chain lengths.")
        for p1, p2, _ in res["chain_lines"]:
            self.doc.add_poly([p1, p2], "FMB_CHAIN")
        for p1, p2 in res["offset_lines"]:
            self.doc.add_poly([p1, p2], "FMB_OFFSET")
        th = st["th"]
        for pos, txt, ang in res["len_texts"]:
            rot = fmb.readable_rot(ang)
            tp = fmb.polar(pos, rot + math.pi / 2, th * 0.7)
            self.doc.add_text(tp, txt, "FMB_TEXT", h=th, rot=rot, center=True)
        for name, p in res["stations"].items():
            self.doc.add_point(p[0], p[1], 0.0, "FMB", no=name)
        for name, p in res["point_list"]:
            self.doc.add_point(p[0], p[1], 0.0, "FMB", no=name)
        for label, chain, gap in res["ties"]:
            self.log(f"TIE {label} on {chain}: gap = {gap:.2f} m")
        if len(st["bl"]) > 1:
            P = res["all"]
            names = [n for n in st["bl"] if n in P]
            for n in st["bl"]:
                if n not in P:
                    self.log(f"{n} not found - ignored.")
            if len(names) >= 2:
                pts = [P[n] for n in names]
                closed = st["close"] and len(pts) >= 3
                self.doc.add_poly(pts, "FMB_BOUNDARY", closed)
                if closed:
                    self.label_polygon(pts, "FMB_TEXT", "FMB_TEXT")
                    self.log(f"Boundary {' '.join(names)}: {G.area_text(G.polygon_area(pts))}")
        for pair in st["sub"]:
            a = pair.split("-")
            P = res["all"]
            if len(a) == 2 and a[0] in P and a[1] in P:
                self.doc.add_poly([P[a[0]], P[a[1]]], "FMB_SUBDIV")
            else:
                self.log(f"Sub-division {pair} skipped.")
        self.refresh(zoom)

    def fmb_adjust(self):
        if not getattr(self, "fmb", None):
            raise ValueError("Run 'FMB ladder from CSV' first.")
        st = self.fmb
        names = " ".join(st["res"]["all"].keys())
        dlg = FormDialog(self, "FMB adjust", [
            ("mirror", "Mirror shape? (yes/no)", "yes" if st["mirror"] else "no"),
            ("flip", "Flip stations e.g. D C", " ".join(st["flip"])),
            ("bl", "Boundary order e.g. A 1 B 2 C", " ".join(st["bl"])),
            ("close", "Close boundary? (yes/no)", "yes" if st["close"] else "no"),
            ("sub", "Sub-division lines e.g. 7-8 11-12", " ".join(st["sub"])),
            ("base", "Start chain e.g. H-A (blank = bottom chain)", "-".join(st.get("base") or ()))],
            f"Points: {names}")
        if not dlg.exec():
            return
        v = dlg.values()
        st["mirror"] = _yes(v["mirror"])
        st["flip"] = _words(v["flip"])
        st["bl"] = _words(v["bl"])
        st["close"] = _yes(v["close"])
        st["sub"] = _words(v["sub"])
        b = _words(v["base"].replace("-", " "))
        if b and len(b) != 2:
            raise ValueError("Start chain must look like H-A")
        st["base"] = tuple(b) if b else None
        self._fmb_draw(False)

    # ------------------------------------------------------------------ A1 / A2 / A3
    def _closed_polys(self, ents=None):
        src = ents if ents is not None else self.doc.entities
        return [e for e in src if e["kind"] == "poly" and len(e["pts"]) >= 3
                and (e.get("closed") or e["pts"][0] == e["pts"][-1])]

    def area_inside_tool(self):
        dlg = FormDialog(self, "Area label", [("u", "Units (SQM / CENT / ACRE / ALL)", "CENT"),
                                              ("h", "Text height", f"{self.doc.text_height():.2f}")],
                         "Click inside a closed boundary to place its area. Right-click to finish.")
        if not dlg.exec():
            return
        v = dlg.values()
        self.area_cfg = (v["u"].upper() or "SQM", float(v["h"]))
        self.start_tool("areain", "Click inside a closed boundary. Right-click to finish.")

    def area_inside(self, x, y):
        hit = [e for e in self._closed_polys() if T.point_in_poly((x, y), e["pts"])]
        if not hit:
            self.log("No closed boundary at that point.")
            return
        e = min(hit, key=lambda e: G.polygon_area(e["pts"]))
        self.push_undo()
        unit, h = self.area_cfg
        ar = G.polygon_area(e["pts"])
        txt = T.area_label(ar, unit)
        self.doc.add_text(G.centroid(e["pts"]), txt, "AREA", h=h, center=True)
        self.log("Area: " + txt)
        self.refresh()

    def area_bulk_tool(self):
        dlg = FormDialog(self, "Area labels (bulk)", [("u", "Units (SQM / CENT / ACRE / ALL)", "CENT"),
                                                      ("h", "Text height", f"{self.doc.text_height():.2f}")])
        if not dlg.exec():
            return
        v = dlg.values()
        unit, h = v["u"].upper() or "SQM", float(v["h"])

        def cb(win):
            polys = self._closed_polys(self.in_window(win)[0])
            self.push_undo()
            for e in polys:
                ar = G.polygon_area(e["pts"])
                self.doc.add_text(G.centroid(e["pts"]), T.area_label(ar, unit), "AREA", h=h, center=True)
            self.log(f"{len(polys)} closed boundaries annotated.")
            self.refresh()
        self.start_window("Pick two corners of a window around the boundaries.", cb)

    # ------------------------------------------------------------------ AV
    def av_tool(self):
        dlg = FormDialog(self, "AVG / MIN / MAX", [("tx", "Use text values? (yes/no)", "yes"),
                                                   ("pt", "Use point levels (Z)? (yes/no)", "yes")])
        if not dlg.exec():
            return
        v = dlg.values()

        def cb(win):
            _, texts, pts = self.in_window(win)
            vals = []
            if _yes(v["tx"]):
                vals += [n for n in (T.text_number(t["text"]) for t in texts) if n is not None]
            if _yes(v["pt"]):
                vals += [p["z"] for p in pts if p.get("code") != "FMB"]
            st = T.av_stats(vals)
            if not st:
                self.log("No numeric values found in the window.")
                return
            msg = (f"AVG = {st['avg']:.3f}   MIN = {st['min']:.3f}   MAX = {st['max']:.3f}   "
                   f"COUNT = {st['count']}   SUM = {st['sum']:.3f}")
            self.log(msg)
            QMessageBox.information(self, "AVG / MIN / MAX", msg.replace("   ", "\n"))
        self.start_window("Pick two corners of a window around the text / points.", cb)

    # ------------------------------------------------------------------ AD
    def ad_tool(self):
        dlg = FormDialog(self, "Auto dimension", [("h", "Text height", f"{self.doc.text_height():.2f}")],
                         "Drawing units = metres. Text shows metres first, then feet-inches, "
                         "e.g. 10.00 m (32'9\").")
        if not dlg.exec():
            return
        h = float(dlg.values()["h"])

        def cb(win):
            polys = [e for e in self.in_window(win)[0] if e["layer"] != "DIM_AUTO" and e["kind"] == "poly"]
            self.push_undo()
            n = 0
            for e in polys:
                closed = bool(e.get("closed")) or e["pts"][0] == e["pts"][-1]
                pts = e["pts"][:-1] if (closed and e["pts"][0] == e["pts"][-1]) else e["pts"]
                for pos, rot, txt in T.segment_dims(pts, closed, h):
                    self.doc.add_text(pos, txt, "DIM_AUTO", h=h, rot=rot, center=True)
                    n += 1
            self.log(f"{n} dimensions added on {len(polys)} lines/polylines.")
            self.refresh()
        self.start_window("Pick two corners of a window around the lines / polylines.", cb)

    # ------------------------------------------------------------------ SD
    def sd_dialog(self):
        e = self.last_boundary()
        total = G.polygon_area(e["pts"])
        dlg = FormDialog(self, "Sub-division into equal plots", [
            ("u", "Area unit (CENTS / SQM)", "CENTS"), ("a", "Target area per plot", "5"),
            ("s", "Start from (LEFT / RIGHT / BOTTOM / TOP)", "LEFT")],
            f"Boundary area = {total:.3f} sq.m ({total / G.CENT_M2:.3f} cents). "
            f"Cut lines are straight and run across from the chosen side.")
        if not dlg.exec():
            return
        v = dlg.values()
        target = float(v["a"]) * (G.CENT_M2 if v["u"].upper().startswith("C") else 1.0)
        if target <= 0:
            raise ValueError("Area must be greater than zero.")
        plots, lines = T.subdivide_equal(e["pts"], target, v["s"])
        self.doc.remove_layers(["SUBDIV"])
        for i, pl in enumerate(plots, 1):
            ar = G.polygon_area(pl)
            self.doc.add_poly(pl, "SUBDIV", True)
            self.doc.add_text(G.centroid(pl), f"{i}: {ar / G.CENT_M2:.2f} cents", "SUBDIV", center=True)
            self.log(f"Plot {i}: {ar:.3f} sq.m ({ar / G.CENT_M2:.3f} cents)  diff from target {ar - target:+.3f} sq.m")
        for a, b in lines:
            self.doc.add_poly([a, b], "SUBDIV")
        self.log(f"Sub-division complete. Plots created: {len(plots)} (last one is the balance plot).")
        self.refresh()

    # ------------------------------------------------------------------ ENZ contours
    def draw_contours(self, cons, minor, custom, lh, spacing, label_mode="all"):
        """Add contour polylines + level labels. Returns (lines, labels)."""
        dec = 1 if (abs(minor * 10 - round(minor * 10)) < 1e-6 and
                    (custom <= 0 or abs(custom * 10 - round(custom * 10)) < 1e-6)) else 2
        mode = str(label_mode).strip().lower()
        n = nl = 0
        for level, kind, lines in cons:
            for ln in lines:
                self.doc.add_poly(ln, "ENZ_" + kind, False, z=level)
                n += 1
                if mode.startswith("n") or (mode.startswith("m") and kind == "MINOR"):
                    continue
                for pos, rot in T.contour_labels(ln, spacing, min_len=lh * 3):
                    self.doc.add_text(pos, f"{level:.{dec}f}", "ENZ_LABEL", h=lh, rot=rot, center=True)
                    nl += 1
        return n, nl

    def enz_dialog(self):
        e = self.last_boundary()
        pts = self.doc.tin_points()
        if len(pts) < 3:
            raise ValueError("Need at least 3 spot levels (points with Z).")
        dlg = FormDialog(self, "ENZ contours", [
            ("mi", "Minor contour interval", "0.50"), ("ma", "Major contour interval", "2.50"),
            ("cu", "Optional custom interval (0 = skip)", "0"),
            ("gs", "Spot-level grid spacing (0 = skip)", "0"),
            ("lh", "Contour label text height", f"{self.doc.text_height():.2f}"),
            ("ls", "Label spacing along contour (0 = one label in the middle)", "0"),
            ("lab", "Label contours (all / major / none)", "all"),
            ("csv", "Save band-area CSV? (yes/no)", "yes")],
            "Contours are clipped to the last boundary polygon. Spot levels come from points with Z.")
        if not dlg.exec():
            return
        v = dlg.values()
        mi, ma, cu, gs = float(v["mi"]), float(v["ma"]), float(v["cu"]), float(v["gs"])
        lh, ls = float(v["lh"]), float(v["ls"])
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            tin = TIN(pts)
            cons = T.enz_contours(tin, e["pts"], mi, ma, cu)
            bands = T.band_areas(tin, e["pts"], mi) if _yes(v["csv"]) else None
        finally:
            QApplication.restoreOverrideCursor()
        self.doc.remove_layers(["ENZ_"])
        n, nl = self.draw_contours(cons, mi, cu, lh, ls, v["lab"])
        if gs > 0:
            for x, y, z in T.spot_levels(tin, e["pts"], gs):
                self.doc.add_text((x, y), f"{z:.2f}", "ENZ_SPOT", h=max(0.15, gs * 0.08), center=True)
        self.log(f"Survey points: {len(tin.pts)} | Min Z {tin.zmin:.3f} | Max Z {tin.zmax:.3f} | "
                 f"TIN triangles: {len(tin.tris)} | contour lines: {n} | labels: {nl}")
        if bands:
            path, _ = QFileDialog.getSaveFileName(self, "Save contour area CSV", "ENZ_CONTOUR_AREA.csv", "CSV (*.csv)")
            if path:
                with open(path, "w", newline="") as f:
                    f.write("From_Level_m,To_Level_m,Area_m2,Method\n")
                    for lo, hi, ar, meth in bands:
                        f.write(f"{lo:.3f},{hi:.3f},{ar:.3f},{meth}\n")
                self.log(f"CSV saved: {path}")
        self.refresh()

    # ------------------------------------------------------------------ EQCALC
    def eq_dialog(self):
        e = self.last_boundary()
        pts = [(p["x"], p["y"], p["z"]) for p in self.doc.points if p.get("code") != "FMB"]
        xs = [p[0] for p in e["pts"]]
        ys = [p[1] for p in e["pts"]]
        mean = (sum(p[2] for p in pts) / len(pts)) if pts else 0.0
        dlg = FormDialog(self, "Earthwork grid (EQCALC)", [
            ("fl", "Formation level (m)", f"{mean:.3f}"), ("dx", "Grid X interval (m)", "10"),
            ("dy", "Grid Y interval (m)", "10"), ("ox", "Grid origin E", f"{min(xs):.3f}"),
            ("oy", "Grid origin N", f"{min(ys):.3f}"), ("h", "Label text height", "0.25"),
            ("src", "Ground levels from (points / texts)", "points" if pts else "texts"),
            ("meth", "Ground level method (TIN / IDW)", "TIN"),
            ("det", "Cut and fill inside each cell separately? (yes/no)", "no"),
            ("csv", "Save CSV for Excel? (yes/no)", "yes")],
            "Cells are clipped to the last boundary. TIN = linear interpolation of the survey points (accurate); "
            "IDW = inverse distance of the 4 nearest points (as in the AutoLISP version). Each cell is split into "
            "4 x 4 pieces and the cell level is the area-weighted average. 'no' = cell is CUT or FILL by the sign "
            "of its average level (grid method).")
        if not dlg.exec():
            return
        v = dlg.values()
        if v["src"].lower().startswith("t"):
            pts = []
            for t in self.doc.entities:
                if t["kind"] == "text":
                    try:
                        pts.append((t["p"][0], t["p"][1], float(t["text"].strip())))
                    except ValueError:
                        pass
        if not pts:
            raise ValueError("No ground levels found.")
        dx, dy = float(v["dx"]), float(v["dy"])
        if dx <= 0 or dy <= 0:
            raise ValueError("Grid intervals must be greater than zero.")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            rows, tot = T.earthwork_grid(e["pts"], pts, float(v["fl"]), dx, dy, (float(v["ox"]), float(v["oy"])),
                                         method=v["meth"], detail=_yes(v["det"]))
        finally:
            QApplication.restoreOverrideCursor()
        self.doc.remove_layers(["EQ_"])
        h = float(v["h"])
        for r in rows:
            self.doc.add_poly(r["poly"], "EQ_GRID", True)
            cx, cy = r["centroid"]
            self.doc.add_text((cx - dx * 0.35, cy + dy * 0.30), str(r["no"]), "EQ_TEXT", h=h)
            self.doc.add_text((cx - dx * 0.35, cy + dy * 0.10), f"GL {r['gl']:.3f}", "EQ_TEXT", h=h)
            self.doc.add_text((cx - dx * 0.35, cy - dy * 0.10), f"FL {r['fl']:.3f}", "EQ_TEXT", h=h)
            if r["cut"] >= r["fill"]:
                self.doc.add_text((cx - dx * 0.35, cy - dy * 0.30), f"CUT {r['cut']:.3f}", "EQ_TEXT", h=h)
            else:
                self.doc.add_text((cx - dx * 0.35, cy - dy * 0.30), f"FILL {r['fill']:.3f}", "EQ_TEXT", h=h)
        barea = G.polygon_area(e["pts"])
        self.log(f"EARTHWORK ({v['meth'].upper()}): {tot['cells']} cells ({tot['full']} full, {tot['partial']} partial) | "
                 f"Area {tot['area']:.3f} sq.m | CUT {tot['cut']:.3f} cu.m | FILL {tot['fill']:.3f} cu.m | "
                 f"NET {tot['net']:+.3f} cu.m")
        if abs(tot["area"] - barea) > max(0.01, barea * 1e-6):
            self.log(f"CHECK: cell areas add up to {tot['area']:.3f} but the boundary area is {barea:.3f} sq.m - "
                     f"some ground levels could not be read inside the boundary (add survey points there).")
        else:
            self.log(f"Check OK: cell areas = boundary area ({barea:.3f} sq.m).")
        if _yes(v["csv"]):
            path, _ = QFileDialog.getSaveFileName(self, "Save Earthwork CSV", "Earthwork_Quantity.csv", "CSV (*.csv)")
            if path:
                with open(path, "w", newline="") as f:
                    w = csv.writer(f)
                    w.writerow(["Box No", "Grid X", "Grid Y", "Ground Avg (m)", "Formation Avg (m)",
                                "Actual Clipped Area (m2)", "Cut Volume (m3)", "Fill Volume (m3)", "Net Cut-Fill (m3)"])
                    for r in rows:
                        w.writerow([r["no"], f"{r['x']:.3f}", f"{r['y']:.3f}", f"{r['gl']:.3f}", f"{r['fl']:.3f}",
                                    f"{r['area']:.3f}", f"{r['cut']:.3f}", f"{r['fill']:.3f}", f"{r['net']:.3f}"])
                    w.writerow(["TOTAL", "", "", "", "", f"{tot['area']:.3f}", f"{tot['cut']:.3f}",
                                f"{tot['fill']:.3f}", f"{tot['net']:.3f}"])
                self.log(f"CSV saved: {path}")
        self.refresh()

    # ------------------------------------------------------------------ FMBD (option 2: direction of each chain)
    def fmb_draw2(self):
        dlg = LadderTableDialog(self, forward=True)
        if not dlg.exec():
            return
        self._fmb2_start(fmb.parse_forward(dlg.fmb_rows()))

    def fmb_draw2_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Select FMB ladder file", "", "Ladder (*.csv *.txt *.xlsx *.xlsm)")
        if path:
            self._fmb2_start(fmb.parse_forward(fmb.read_table(path)))

    def _fmb2_start(self, lines):
        if not lines:
            raise ValueError("No chain line data found. Columns: ROW, L1, L2, C, R1, R2 (typed in reading order).")
        self.log("--- Data read ---")
        for l in lines:
            self.log(f"  Line {l[0]}-{l[1]}   length {l[2]:g}   offsets {len(l[3])}")
        total = sum(l[2] for l in lines)
        dth = max(0.1, int(0.5 + 10.0 * (total / 250.0)) / 10.0)
        dlg = FormDialog(self, "FMB draw - option 2 (FMBD)", [
            ("th", "Text height", f"{dth:g}"), ("flip", "Flip left/right sides? (yes/no)", "no"),
            ("showch", "Show chainage text? (yes/no)", "yes"),
            ("closeb", "Join point numbers as boundary and close it? (yes/no)", "yes")],
            "Rows are typed in reading order (start station first). For every chain line you give the direction: "
            "type an angle in degrees (0 = east, anti-clockwise) or click a direction on the screen. "
            "Enter = same as previous.")
        if not dlg.exec():
            return
        v = dlg.values()
        self.cancel_cmd()
        self.start_gen("FMBD", self.c_fmbd(lines, float(v["th"]) or dth, _yes(v["flip"]), _yes(v["showch"]),
                                            _yes(v["closeb"])))
