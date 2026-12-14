import csv
import math
import os
import sys

from PySide6.QtCore import Qt, QEvent
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QMainWindow, QDockWidget, QPlainTextEdit, QFileDialog, QMessageBox,
                               QInputDialog, QLabel, QLineEdit, QWidget, QHBoxLayout)

import shutil

from avmkcad import APP_NAME
from avmkcad.core import dwgio

from avmkcad.core import geometry as G
from avmkcad.core import model as M
from avmkcad.core import road as R
from avmkcad.core.tin import TIN
from avmkcad.core.tools import enz_contours as T_enz_contours
from avmkcad.ui.canvas import Canvas
from avmkcad.ui.dialogs import FormDialog, TableDialog, ProfileDialog
from avmkcad.ui.cad_commands import CadCommands
from avmkcad.ui.extras import ExtraTools
from avmkcad.ui.es_commands import ESCommands

HELP = f"""{APP_NAME}  -  quick guide
SELECT  : click an object, or drag a box: left-to-right = WINDOW (blue, objects fully inside),
          right-to-left = CROSSING (green, objects touched). Shift = remove. Esc = deselect. Ctrl+A = all.
          At a "Select objects" prompt type: ALL, P (previous), L (last), W / C (window / crossing by 2 clicks),
          R (remove mode), A (add mode), then Enter.  Select first, then run a command - it uses the selection.
MOUSE   : wheel = zoom, middle-drag = pan, right-click = Enter.  Enter OR Space = Enter (repeat last command).
COMMANDS (type in the command line at the bottom):
  DRAW  : L line, PL polyline, REC rectangle, C circle, A arc, POL polygon, T text, PO point, DIM dimension
  MODIFY: E erase, M move, CO copy, RO rotate, SC scale, MI mirror, O offset, TR trim, EX extend, F fillet, X explode
  OTHER : U undo, REDO, Z zoom, LA layer, DI distance, AA area, ID point, F8 ortho, F3 object snap,
          SAVE / SAVEAS / OPEN / NEW
  Points: click, or type x,y  or  @dx,dy  or  @distance<angle  (or a distance in the cursor direction)
  Your LISP names also work: FMBX (draw 1), FMBD (draw 2), A1, A3, AD, AV, SD, EQCALC, ENZCONTOUR
  eSurvey-style short names (menu "Survey Utilities"): RPL PJ MRKD MCH MSE MCD BRK  T1-T4 ADV RND SQN CEP CET ISP ISN
          AMO AE REAR DIVA DIVP DIVN  M2F FTOM LTMT CTMT  OFN ONN FRN LKN ULL  DAS CEN HID  UN0-UN4  ZE ZP ZW ZC  DRS  FLL KMLE ...
FILE    : Save = DWG (needs the free ODA File Converter, installed once). DXF and .dcp project also available.
SURVEY  : FMB draw 1 (stations from chain lengths) and draw 2 (direction of each chain), area labels cent/sqm/acre,
          auto dimension m+ft, AVG/MIN/MAX, equal plots, ENZ contours + band areas, EQCALC earthwork grid,
          traverse, road cut/fill, profile, cross-sections, stake-out
"""


class MainWindow(ESCommands, CadCommands, ExtraTools, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME}  -  Drafting | FMB Land Survey | Road | Construction")
        self.resize(1400, 850)
        self.doc = M.Document()
        self.canvas = Canvas(self.doc)
        self.setCentralWidget(self.canvas)
        self.out = QPlainTextEdit(); self.out.setReadOnly(True)
        self.out.setStyleSheet("font-family: Consolas, monospace;")
        dock = QDockWidget("Output", self); dock.setWidget(self.out)
        self.addDockWidget(Qt.BottomDockWidgetArea, dock)
        cw = QWidget()
        cl = QHBoxLayout(cw)
        cl.setContentsMargins(4, 2, 4, 2)
        self.prompt_lbl = QLabel("Command:")
        self.cmd_edit = QLineEdit()
        cl.addWidget(self.prompt_lbl)
        cl.addWidget(self.cmd_edit, 1)
        cdock = QDockWidget("Command line", self)
        cdock.setWidget(cw)
        self.addDockWidget(Qt.BottomDockWidgetArea, cdock)
        self.coord = QLabel("E: -   N: -")
        self.mode_lbl = QLabel("")
        self.statusBar().addPermanentWidget(self.mode_lbl)
        self.statusBar().addPermanentWidget(self.coord)
        self.tool = None
        self.tool_pts = []
        self.tool_cb = None
        self.fmb = None
        self.area_cfg = ("CENT", 1.0)
        self.last_road = None
        self.canvas.mouse_moved.connect(self.on_move)
        self.canvas.picked.connect(self.on_pick)
        self.canvas.finished.connect(self.on_right_click)
        self.canvas.typed.connect(self.on_typed)
        self.canvas.enter_pressed.connect(self.on_enter_key)
        self.canvas.escaped.connect(self.on_escape)
        self.canvas.hotkey.connect(self.on_hotkey)
        self.canvas.box_selected.connect(self.on_box)
        self.cmd_edit.installEventFilter(self)
        self.cmd_edit.returnPressed.connect(self.on_cmdline_return)
        self.init_cad()
        self.build_menu()
        self.build_toolbar()
        self.update_status()
        self.log(HELP)
        self.canvas.setFocus()

    # ------------------------------------------------------------ helpers
    def log(self, text):
        self.out.appendPlainText(text)

    def refresh(self, zoom=False):
        self.canvas.redraw()
        if zoom:
            self.canvas.zoom_extents()

    def err(self, e):
        QMessageBox.warning(self, "Error", str(e))

    def act(self, menu, text, fn, key=None):
        a = QAction(text, self)
        if key:
            a.setShortcut(QKeySequence(key))
        a.triggered.connect(lambda _=False: self._run_action(fn))
        menu.addAction(a)
        return a

    def _run_action(self, fn):
        snap = self.snapshot()
        self._safe(fn)
        if not self._state_equal(snap):
            self.push_undo(snap)

    def eventFilter(self, obj, ev):
        """Space in the command line = Enter (except while typing text)."""
        if obj is self.cmd_edit and ev.type() == QEvent.KeyPress and ev.key() == Qt.Key_Space \
                and not self._text_prompt():
            self.on_cmdline_return()
            return True
        return super().eventFilter(obj, ev)

    def on_right_click(self):
        if self.cmd:
            self.cmd_enter("")
        elif self.tool:
            self.finish_tool()

    def _safe(self, fn):
        try:
            fn()
        except Exception as e:  # keep UI alive
            self.err(e)

    def build_menu(self):
        mb = self.menuBar()
        cmd = self._cmd_action

        f = mb.addMenu("&File")
        self.act(f, "New", self.new_doc, "Ctrl+N")
        self.act(f, "Open...", self.open_drawing, "Ctrl+O")
        self.act(f, "Save  (DWG)", lambda: self.save_drawing(False), "Ctrl+S")
        self.act(f, "Save As...", lambda: self.save_drawing(True), "Ctrl+Shift+S")
        f.addSeparator()
        self.act(f, "Save project (.dcp)...", self.save_proj)
        self.act(f, "Open project (.dcp)...", self.open_proj)
        f.addSeparator()
        imp = f.addMenu("Import")
        self.act(imp, "Survey points (CSV / TXT)...", self.import_points)
        self.act(imp, "DXF / DWG drawing into this drawing...", self.import_dxf)
        exp = f.addMenu("Export")
        self.act(exp, "DXF...", self.export_dxf)
        self.act(exp, "Survey points CSV...", self.export_points)
        self.act(exp, "Last road table CSV...", self.export_road)
        f.addSeparator()
        self.act(f, "DWG converter settings...", self.dwg_settings)
        f.addSeparator()
        self.act(f, "Exit", self.close)

        e = mb.addMenu("&Edit")
        cmd(e, "Undo", "UNDO", "Ctrl+Z")
        cmd(e, "Redo", "REDO", "Ctrl+Y")
        e.addSeparator()
        cmd(e, "Select objects  (SELECT)", "SELECT")
        cmd(e, "Select all  (ALL)", "SELALL", "Ctrl+A")
        self.act(e, "Deselect all  (Esc)", self.clear_selection)
        e.addSeparator()
        cmd(e, "Erase  (E)", "ERASE")

        v = mb.addMenu("&View")
        self.act(v, "Zoom extents", self.canvas.zoom_extents, "Ctrl+E")
        cmd(v, "Zoom window  (Z)", "ZOOM")
        self.act(v, "Redraw / Regen  (RE)", lambda: self.refresh())
        v.addSeparator()
        cmd(v, "Ortho  (F8)", "ORTHO")
        cmd(v, "Object snap  (F3)", "OSNAP")
        v.addSeparator()
        self.act(v, "Show / hide point numbers", lambda: self._toggle("show_pno"))
        self.act(v, "Show / hide point levels", lambda: self._toggle("show_z"))

        ins = mb.addMenu("&Insert")
        cmd(ins, "Text  (T)", "TEXT")
        cmd(ins, "Survey point  (PO)", "POINT")
        self.act(ins, "Survey points from file...", self.import_points)
        self.act(ins, "DXF / DWG drawing...", self.import_dxf)

        fm = mb.addMenu("F&ormat")
        cmd(fm, "Layer  (LA)", "LAYER")

        t = mb.addMenu("&Tools")
        q = t.addMenu("Inquiry")
        cmd(q, "Distance  (DI)", "DIST")
        cmd(q, "Area  (AA)", "AREA")
        cmd(q, "Point coordinates  (ID)", "ID")
        t.addSeparator()
        self.act(t, "Average / min / max of values  (AV)...", self.av_tool)
        self.act(t, "Area labels - click inside boundary  (A1)...", self.area_inside_tool)
        self.act(t, "Area labels - window, bulk  (A3)...", self.area_bulk_tool)
        t.addSeparator()
        self.act(t, "Quick guide / command list", lambda: self.log(HELP))

        d = mb.addMenu("&Draw")
        for text, c in (("Line  (L)", "LINE"), ("Polyline  (PL)", "PLINE"), ("Rectangle  (REC)", "RECTANG"),
                        ("Polygon  (POL)", "POLYGON"), ("Circle  (C)", "CIRCLE"), ("Arc - 3 points  (A)", "ARC"),
                        ("Text  (T)", "TEXT"), ("Point  (PO)", "POINT")):
            cmd(d, text, c)

        dm = mb.addMenu("D&imension")
        cmd(dm, "Aligned dimension  (DIM)", "DIM")
        self.act(dm, "Auto dimension m + ft  (AD)...", self.ad_tool)
        self.act(dm, "Remove auto dimensions", lambda: self._remove(["DIM_AUTO"]))

        m = mb.addMenu("&Modify")
        for text, c in (("Erase  (E)", "ERASE"), ("Copy  (CO)", "COPY"), ("Mirror  (MI)", "MIRROR"),
                        ("Offset  (O)", "OFFSET"), ("Move  (M)", "MOVE"), ("Rotate  (RO)", "ROTATE"),
                        ("Scale  (SC)", "SCALE"), ("Trim  (TR)", "TRIM"), ("Extend  (EX)", "EXTEND"),
                        ("Fillet  (F)", "FILLET"), ("Explode  (X)", "EXPLODE")):
            cmd(m, text, c)

        sv = mb.addMenu("&Survey")
        fmb_m = sv.addMenu("FMB / Land")
        self.act(fmb_m, "FMB draw 1 - stations from chain lengths (table)...", self.fmb_ladder_table)
        self.act(fmb_m, "FMB draw 1 - from CSV / Excel file...", self.fmb_ladder_csv)
        self.act(fmb_m, "FMB draw 1 - adjust: mirror / flip / boundary...", self.fmb_adjust)
        fmb_m.addSeparator()
        self.act(fmb_m, "FMB draw 2 - direction of each chain, FMBD (table)...", self.fmb_draw2)
        self.act(fmb_m, "FMB draw 2 - from CSV / Excel file...", self.fmb_draw2_file)
        fmb_m.addSeparator()
        self.act(fmb_m, "Traverse (bearing / distance)...", self.traverse)
        self.act(fmb_m, "Divide last boundary by area...", self.subdivide)
        self.act(fmb_m, "Sub-division into equal plots  (SD)...", self.sd_dialog)
        self.act(fmb_m, "Area report of last boundary", self.area_report)
        tr = sv.addMenu("Terrain")
        self.act(tr, "ENZ contours + band areas...", self.enz_dialog)
        self.act(tr, "Contours (simple, with labels)...", self.contours)
        self.act(tr, "Grid volume to a level...", self.grid_volume)
        self.act(tr, "Earthwork grid, formation level  (EQCALC)...", self.eq_dialog)
        rd = sv.addMenu("Road")
        self.act(rd, "Draw alignment", lambda: self.start_tool("align", "Pick alignment points, right-click to finish."))
        self.act(rd, "Cut / fill, profile and sections...", self.road)
        self.act(rd, "Export last road table CSV...", self.export_road)
        co = sv.addMenu("Construction")
        self.act(co, "Stake-out table...", self.stakeout)
        sv.addSeparator()
        self.act(sv, "Add survey point (click)",
                 lambda: self.start_tool("addpt", "Click to add points. Right-click to finish."))
        self.act(sv, "Distance and bearing (click)", lambda: self.start_tool("dist", "Pick 2 points."))

        self.build_es_menu()

        h = mb.addMenu("&Help")
        self.act(h, "Quick guide / command list", lambda: self.log(HELP))
        self.act(h, "Survey Utilities command list", self.show_command_list)

    def _toggle(self, attr):
        setattr(self.canvas, attr, not getattr(self.canvas, attr))
        self.refresh()

    # ------------------------------------------------------------ tools
    def start_tool(self, name, msg):
        self.cancel_cmd()
        self.tool, self.tool_pts = name, []
        self.canvas.tool_active = True
        self.canvas.setCursor(Qt.CrossCursor)
        self.statusBar().showMessage(msg)

    def end_tool(self):
        self.tool, self.tool_pts = None, []
        self.canvas.tool_active = False
        self.canvas.setCursor(Qt.CrossCursor)
        self.canvas.set_temp([])
        self.statusBar().clearMessage()

    def on_move(self, x, y):
        self.coord.setText(f"E: {x:.{self.prec}f}   N: {y:.{self.prec}f}")
        if self.cmd:
            self.cmd_move(x, y)
            return
        if self.tool and self.tool_pts:
            self.canvas.set_temp(self.tool_pts, (x, y))

    def on_pick(self, x, y):
        self._safe(lambda: self._pick(x, y))

    def _pick(self, x, y):
        if self.cmd:
            self.cmd_pick(x, y)
            return
        if not self.tool:
            self.sel_click(x, y)
            return
        if self.tool == "addpt":
            z, ok = QInputDialog.getDouble(self, "Level", "RL / Z at this point:", 0.0, -1e6, 1e6, 3)
            if ok:
                self.push_undo()
                p = self.doc.add_point(x, y, z)
                self.log(f"Point {p['no']}: E={x:.3f} N={y:.3f} Z={z:.3f}")
                self.refresh()
            return
        if self.tool == "areain":
            self.area_inside(x, y)
            return
        self.tool_pts.append((x, y))
        self.canvas.set_temp(self.tool_pts)
        if self.tool == "win":
            if len(self.tool_pts) == 2:
                (xa, ya), (xb, yb) = self.tool_pts
                cb = self.tool_cb
                self.end_tool()
                if cb:
                    cb((min(xa, xb), min(ya, yb), max(xa, xb), max(ya, yb)))
            return
        if self.tool == "dist" and len(self.tool_pts) == 2:
            a, b = self.tool_pts
            self.log(f"Distance = {G.dist(a, b):.3f} m | Bearing = {G.to_dms(G.azimuth(a, b))} ({G.azimuth(a, b):.4f}\u00b0)"
                     f" | dE={b[0]-a[0]:.3f} dN={b[1]-a[1]:.3f}")
            self.tool_pts = []
            self.canvas.set_temp([])

    def finish_tool(self):
        tool, pts = self.tool, list(self.tool_pts)
        self.end_tool()
        if tool == "area" and len(pts) >= 3:
            self.log(f"Area: {G.area_text(G.polygon_area(pts))}\nPerimeter: {G.perimeter(pts):.3f} m")
        elif tool == "poly" and len(pts) >= 2:
            closed = False
            if len(pts) >= 3:
                closed = QMessageBox.question(self, "Close?", "Close the boundary?") == QMessageBox.Yes
            self.push_undo()
            self.doc.add_poly(pts, "BOUNDARY", closed)
            if closed:
                self.label_polygon(pts)
            self.refresh()
        elif tool == "align" and len(pts) >= 2:
            self.push_undo()
            self.doc.add_poly(pts, "ALIGNMENT", False)
            self.log(f"Alignment added, length = {G.perimeter(pts, False):.3f} m")
            self.refresh()

    # ------------------------------------------------------------ file
    def new_doc(self):
        self.doc.clear()
        self.out.clear()
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.refresh()

    def open_proj(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open project", "", "DrawCAD project (*.dcp *.avmk *.escad)")
        if path:
            self.doc.load(path)
            self.undo_stack.clear()
            self.refresh(True)

    def save_proj(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save project", "", "DrawCAD project (*.dcp)")
        if path:
            path = path if path.endswith(".dcp") else path + ".dcp"
            self.doc.save(path)
            self.log(f"Project saved: {path}")

    def _import_drawing_file(self, path):
        """DXF directly; DWG through the ODA File Converter. Returns number of entities."""
        ext = os.path.splitext(path)[1].lower()
        if ext == ".dwg":
            dxf = dwgio.open_dwg_as_dxf(path)
            try:
                return M.import_dxf(self.doc, dxf)
            finally:
                shutil.rmtree(os.path.dirname(dxf), ignore_errors=True)
        return M.import_dxf(self.doc, path)

    def _dwg_missing_message(self):
        return ("DWG needs the free ODA File Converter (Open Design Alliance, opendesign.com). Install it once - "
                "DrawCAD PRO finds it automatically - or choose it in File > DWG converter settings.")

    def open_drawing(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open drawing", "",
                                              "Drawings (*.dwg *.dxf *.dcp *.avmk *.escad);;All (*.*)")
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        if ext in (".dcp", ".avmk", ".escad"):
            self.doc.load(path)
        else:
            try:
                self.doc.clear()
                n = self._import_drawing_file(path)
            except FileNotFoundError:
                QMessageBox.information(self, "DWG converter", self._dwg_missing_message())
                return
            self.doc.path = path
            self.log(f"Opened {os.path.basename(path)}: {n} entities")
        self.undo_stack.clear()
        self.redo_stack.clear()
        self.refresh(True)

    def save_drawing(self, as_new=False):
        """Save = DWG (default). DXF and DrawCAD project are also available."""
        path = None if as_new else self.doc.path
        ext = os.path.splitext(path)[1].lower() if path else ""
        if not path or ext not in (".dwg", ".dxf", ".dcp"):
            path, flt = QFileDialog.getSaveFileName(self, "Save drawing", self.doc.path or "",
                                                    "AutoCAD DWG (*.dwg);;AutoCAD DXF (*.dxf);;DrawCAD project (*.dcp)")
            if not path:
                return
            ext = os.path.splitext(path)[1].lower()
            if ext not in (".dwg", ".dxf", ".dcp"):
                ext = ".dxf" if "DXF" in flt else ".dcp" if "project" in flt else ".dwg"
                path += ext
        if ext == ".dcp":
            self.doc.save(path)
        elif ext == ".dxf":
            M.export_dxf(self.doc, path)
        else:
            try:
                dwgio.save_dwg(lambda p: M.export_dxf(self.doc, p), path)
            except FileNotFoundError:
                r = QMessageBox.question(self, "DWG converter not found",
                                         self._dwg_missing_message() + "\n\nSave as DXF now instead? "
                                         "(AutoCAD opens DXF files too)")
                if r != QMessageBox.Yes:
                    return
                path = os.path.splitext(path)[0] + ".dxf"
                M.export_dxf(self.doc, path)
            except Exception as ex:
                raise RuntimeError(f"DWG conversion failed: {ex}")
        self.doc.path = path
        self.log(f"Saved: {path}")

    def dwg_settings(self):
        cur = dwgio.find_converter() or "(not found)"
        dlg = FormDialog(self, "DWG converter", [("p", "ODAFileConverter path", cur if cur != "(not found)" else "")],
                         "DWG files are made by the free ODA File Converter (Open Design Alliance). Install it once; "
                         "DrawCAD PRO looks for it automatically. If it is installed in a special folder, type or "
                         "paste the full path of ODAFileConverter.exe here.\n\nCurrent: " + cur)
        if not dlg.exec():
            return
        p = dlg.values()["p"].strip().strip('"')
        if p:
            if not os.path.isfile(p):
                raise ValueError("That file does not exist.")
            dwgio.set_converter(p)
            self.log(f"DWG converter set: {p}")

    def import_points(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import points", "", "Points (*.csv *.txt *.xyz *.pts);;All (*.*)")
        if not path:
            return
        n = 0
        for p in M.read_points(path):
            self.doc.add_point(p["x"], p["y"], p["z"], p["code"], p["no"])
            n += 1
        self.log(f"Imported {n} points from {os.path.basename(path)}")
        self.refresh(True)

    def import_dxf(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import drawing", "", "DXF / DWG (*.dxf *.dwg)")
        if path:
            try:
                n = self._import_drawing_file(path)
            except FileNotFoundError:
                QMessageBox.information(self, "DWG converter", self._dwg_missing_message())
                return
            self.log(f"Imported {n} entities from {os.path.basename(path)}")
            self.refresh(True)

    def export_dxf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export DXF", "", "DXF (*.dxf)")
        if path:
            M.export_dxf(self.doc, path if path.endswith(".dxf") else path + ".dxf")
            self.log(f"DXF saved: {path}")

    def export_points(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export points", "", "CSV (*.csv)")
        if path:
            M.write_points(path, self.doc.points)

    # ------------------------------------------------------------ FMB / land
    def label_polygon(self, pts, layer="DIM", area_layer="TEXT"):
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            self.doc.add_text(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), f"{G.dist(a, b):.2f}", layer)
        ar = G.polygon_area(pts)
        u = G.area_units(ar)
        self.doc.add_text(G.centroid(pts), f"{ar:.2f} sq.m / {u['cent']:.2f} cent", area_layer)

    def last_boundary(self):
        for e in reversed(self.doc.entities):
            if e["kind"] == "poly" and e["layer"] in ("BOUNDARY", "PLOT", "FMB_BOUNDARY", "FMB-BOUNDARY") and len(e["pts"]) >= 3:
                return e
        raise ValueError("No closed boundary found. Draw/plot one first.")

    def area_report(self):
        e = self.last_boundary()
        self.log(f"Boundary area: {G.area_text(G.polygon_area(e['pts']))}\nPerimeter: {G.perimeter(e['pts']):.3f} m")

    def ladder(self):
        dlg = TableDialog(self, "Ladder / Chain survey (FMB)", ["Chainage", "Left offset", "Right offset"], 20,
                          [("e", "Baseline start E", "0"), ("n", "Baseline start N", "0"),
                           ("az", "Baseline bearing (D-M-S or decimal)", "0")],
                          "Baseline runs along the bearing. Left/right offsets are measured while facing along "
                          "the baseline. Leave 0/blank where there is no offset. You can paste from Excel.")
        if not dlg.exec():
            return
        v = dlg.values()
        rows = []
        for r in dlg.rows():
            f = lambda s: float(s) if s else 0.0
            rows.append((f(r[0]), f(r[1]), f(r[2]) if len(r) > 2 else 0.0))
        start = (float(v["e"]), float(v["n"]))
        lad = G.ladder_points(start, G.parse_angle(v["az"]), rows)
        base = [p for _, p in lad["base"]]
        if len(base) >= 2:
            self.doc.add_poly([base[0], base[-1]], "SECTION", False)
        for side, code in (("left", "L"), ("right", "R")):
            for ch, p in lad[side]:
                b = dict(lad["base"])[ch]
                self.doc.add_poly([b, p], "SECTION", False)
                self.doc.add_point(p[0], p[1], 0.0, f"{code}@{ch:g}")
        poly = G.ladder_boundary(lad)
        if len(poly) >= 3:
            self.doc.add_poly(poly, "BOUNDARY", True)
            self.label_polygon(poly)
            self.log(f"Ladder plot area: {G.area_text(G.polygon_area(poly))}")
        self.refresh(True)

    def traverse(self):
        dlg = TableDialog(self, "Traverse", ["Bearing", "Distance (m)"], 12,
                          [("e", "Start E", "1000"), ("n", "Start N", "1000"),
                           ("closed", "Closed traverse? (yes/no)", "yes")],
                          "One row per leg. For a closed traverse the LAST leg returns to the start; "
                          "misclosure is distributed by the Bowditch rule.")
        if not dlg.exec():
            return
        v = dlg.values()
        legs = [(G.parse_angle(r[0]), float(r[1])) for r in dlg.rows()]
        start = (float(v["e"]), float(v["n"]))
        if v["closed"].lower().startswith("y"):
            pts, ex, ey, prec = G.bowditch(start, legs)
            self.log(f"Traverse misclosure: dE={ex:.4f} dN={ey:.4f}  Linear error={math.hypot(ex, ey):.4f} m  "
                     f"Precision = 1 : {prec:,.0f}")
            pts = pts[:-1]
            self.doc.add_poly(pts, "BOUNDARY", True)
            self.label_polygon(pts)
            self.log(f"Adjusted area: {G.area_text(G.polygon_area(pts))}")
        else:
            pts = G.traverse(start, legs)
            self.doc.add_poly(pts, "BOUNDARY", False)
        for p in pts:
            self.doc.add_point(p[0], p[1], 0.0, "T")
        self.refresh(True)

    def subdivide(self):
        e = self.last_boundary()
        total = G.polygon_area(e["pts"])
        dlg = FormDialog(self, "Divide plot by area",
                         [("a", "Area of first part", f"{total/2:.2f}"), ("u", "Unit (sqm / cent / acre / sqft)", "sqm"),
                          ("az", "Dividing line bearing", "0")],
                         f"Total area = {total:.2f} sq.m. Line is drawn parallel to the bearing you enter.")
        if not dlg.exec():
            return
        v = dlg.values()
        f = {"sqm": 1.0, "cent": G.CENT_M2, "acre": G.ACRE_M2, "sqft": G.SQFT_M2}[v["u"].lower()]
        part, rest, line = G.split_by_area(e["pts"], G.parse_angle(v["az"]), float(v["a"]) * f)
        for poly in (part, rest):
            self.doc.add_poly(poly, "PLOT", True)
            self.label_polygon(poly, "DIM", "TEXT")
        self.log(f"Part 1: {G.area_text(G.polygon_area(part))}\nPart 2: {G.area_text(G.polygon_area(rest))}")
        if line:
            self.log(f"Dividing line length: {G.dist(*line):.3f} m")
        self.refresh()

    # ------------------------------------------------------------ terrain
    def get_tin(self, max_edge=None):
        pts = self.doc.tin_points()
        if len(pts) < 3:
            raise ValueError("Import/add at least 3 points with levels (Z) first.")
        return TIN(pts, max_edge)

    def contours(self):
        dlg = FormDialog(self, "Contours", [("i", "Contour interval (m)", "1.0"), ("m", "Major contour every N", "5"),
                                            ("me", "Max triangle edge (0 = none)", "0"),
                                            ("lh", "Label text height", f"{self.doc.text_height():.2f}"),
                                            ("lab", "Label contours (all / major / none)", "all")],
                         "Every contour gets its level label (all). 'major' labels only every Nth level.")
        if not dlg.exec():
            return
        v = dlg.values()
        interval, major = float(v["i"]), max(int(float(v["m"])), 1)
        tin = self.get_tin(float(v["me"]) or None)
        cons = T_enz_contours(tin, None, interval, interval * major, 0.0)
        self.doc.remove_layers(["ENZ_"])
        self.doc.entities = [e for e in self.doc.entities if e["layer"] not in ("CONTOUR", "CONTOUR_MAJOR")]
        n, nl = self.draw_contours(cons, interval, 0.0, float(v["lh"]), 0.0, v["lab"])
        self.log(f"{n} contour lines, {nl} labels (RL {tin.zmin:.2f} to {tin.zmax:.2f}).")
        self.refresh()

    def grid_volume(self):
        tin = self.get_tin()
        mean = sum(p[2] for p in tin.pts) / len(tin.pts)
        dlg = FormDialog(self, "Grid volume", [("l", "Formation / design level", f"{mean:.2f}"),
                                               ("c", "Grid cell size (m)", "5")])
        if not dlg.exec():
            return
        v = dlg.values()
        cut, fill, area = tin.grid_volume(float(v["l"]), float(v["c"]))
        self.log(f"Level {float(v['l']):.3f} | Area {area:.1f} sq.m | CUT {cut:.2f} cu.m | FILL {fill:.2f} cu.m | "
                 f"Net {cut-fill:+.2f} cu.m")

    # ------------------------------------------------------------ road
    def road(self):
        al = next((e for e in reversed(self.doc.entities) if e["layer"] == "ALIGNMENT"), None)
        if not al:
            raise ValueError("Draw an alignment first (Road > Draw alignment).")
        tin = self.get_tin()
        z0 = tin.elevation(*al["pts"][0])
        dlg = FormDialog(self, "Road cut / fill", [
            ("int", "Station interval (m)", "20"),
            ("rl", "Formation RL at start", f"{z0:.2f}" if z0 is not None else "100"),
            ("gr", "Longitudinal grade (%)", "0"),
            ("w", "Formation width (m)", "7"),
            ("sc", "Cut slope (H : 1V)", "1"),
            ("sf", "Fill slope (H : 1V)", "2"),
            ("hw", "Survey half-width each side (m)", "25"),
            ("xs", "Draw cross-sections? (yes/no)", "yes")],
            "Ground levels are taken from the TIN of your points. Points must cover the road corridor.")
        if not dlg.exec():
            return
        v = dlg.values()
        rows, tc, tf = R.road_earthwork(tin, al["pts"], float(v["int"]), float(v["rl"]), float(v["gr"]),
                                        float(v["w"]), float(v["sc"]), float(v["sf"]), float(v["hw"]))
        self.last_road = rows
        lines = [f"{'Chainage':>9} {'Ground':>8} {'Formn':>8} {'CutArea':>9} {'FillArea':>9} {'CutVol':>10} {'FillVol':>10}"]
        for r in rows:
            f = lambda x, w=9: f"{x:>{w}.2f}" if x is not None else f"{'n/a':>{w}}"
            lines.append(f"{r['ch']:>9.2f} {f(r['ground'], 8)} {f(r['formation'], 8)} {f(r['cut'])} {f(r['fill'])} "
                         f"{f(r['cut_vol'], 10)} {f(r['fill_vol'], 10)}")
        lines.append(f"TOTAL  CUT = {tc:.2f} cu.m   FILL = {tf:.2f} cu.m   NET = {tc-tf:+.2f} cu.m")
        bad = [r["ch"] for r in rows if r["sec"] is None]
        if bad:
            lines.append("WARNING: no/insufficient ground data at chainage " + ", ".join(f"{c:.0f}" for c in bad))
        self.log("\n".join(lines))
        if v["xs"].lower().startswith("y"):
            self.draw_sections(rows, float(v["w"]))
        self._profile = ProfileDialog(self, rows)
        self._profile.show()

    def draw_sections(self, rows, width):
        self.doc.entities = [e for e in self.doc.entities if e["layer"] not in ("SECTION_X",)]
        ex = self.doc.extents()
        ox0, oy0 = ex[0], ex[1] - 40
        cell_w, cell_h, cols = width + 40, 30, 4
        k = 0
        for r in rows:
            s = r["sec"]
            if not s:
                continue
            ox = ox0 + (k % cols) * cell_w + cell_w / 2
            oy = oy0 - (k // cols) * cell_h
            F = r["formation"]
            self.doc.add_poly([(ox + x, oy + (z - F)) for x, z in s["ground"]], "SECTION", False)
            self.doc.add_poly([(ox + x, oy + (z - F)) for x, z in s["design"]], "ROAD", False)
            self.doc.add_text((ox - 5, oy - 8), f"CH {r['ch']:.0f}  Cut {s['cut']:.1f}  Fill {s['fill']:.1f} sq.m", "TEXT")
            k += 1

    def export_road(self):
        if not self.last_road:
            raise ValueError("Run the road calculation first.")
        path, _ = QFileDialog.getSaveFileName(self, "Export road table", "", "CSV (*.csv)")
        if path:
            with open(path, "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["Chainage", "E", "N", "Ground RL", "Formation RL", "Cut area", "Fill area", "Cut vol", "Fill vol"])
                for r in self.last_road:
                    w.writerow([r["ch"], r["x"], r["y"], r["ground"], r["formation"], r["cut"], r["fill"],
                                r["cut_vol"], r["fill_vol"]])

    # ------------------------------------------------------------ construction
    def stakeout(self):
        if len(self.doc.points) < 2:
            raise ValueError("Need at least 2 points (station + backsight).")
        dlg = FormDialog(self, "Stake-out", [("occ", "Occupied station point no.", self.doc.points[0]["no"]),
                                             ("bs", "Backsight point no.", self.doc.points[1]["no"])])
        if not dlg.exec():
            return
        v = dlg.values()
        o, b = self.doc.find_point(v["occ"]), self.doc.find_point(v["bs"])
        if not o or not b:
            raise ValueError("Point number not found.")
        o_xy, b_xy = (o["x"], o["y"]), (b["x"], b["y"])
        az_bs = G.azimuth(o_xy, b_xy)
        self.log(f"STAKE-OUT from {o['no']} backsight {b['no']} (azimuth to BS {G.to_dms(az_bs)})\n"
                 f"{'Pt':>6} {'Azimuth':>14} {'Hor.angle':>14} {'Dist(m)':>10}")
        for p in self.doc.points:
            if p is o or p is b:
                continue
            az = G.azimuth(o_xy, (p["x"], p["y"]))
            self.log(f"{str(p['no']):>6} {G.to_dms(az):>14} {G.to_dms((az - az_bs) % 360):>14} "
                     f"{G.dist(o_xy, (p['x'], p['y'])):>10.3f}")


def main():
    app = QApplication(sys.argv)
    w = MainWindow()
    w.show()
    sys.exit(app.exec())
