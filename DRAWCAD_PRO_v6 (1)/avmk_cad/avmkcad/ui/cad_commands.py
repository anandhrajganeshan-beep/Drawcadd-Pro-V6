"""AutoCAD-style command line + draw / modify commands (LINE, PLINE, MOVE, TRIM ...).

Every command is a Python generator that yields requests (point, number, text, selection ...)
and receives the answer, so one small engine drives mouse clicks and typed input."""
import copy
import inspect
import math

from avmkcad.core import cadgeom as C
from avmkcad.core import geometry as G

ALIASES = {
    "L": "LINE", "LINE": "LINE", "PL": "PLINE", "PLINE": "PLINE", "POLYLINE": "PLINE",
    "REC": "RECTANG", "RECT": "RECTANG", "RECTANG": "RECTANG", "RECTANGLE": "RECTANG",
    "C": "CIRCLE", "CIRCLE": "CIRCLE", "A": "ARC", "ARC": "ARC", "POL": "POLYGON", "POLYGON": "POLYGON",
    "T": "TEXT", "DT": "TEXT", "TEXT": "TEXT", "DIM": "DIM", "DLI": "DIM", "DIMALIGNED": "DIM",
    "E": "ERASE", "ERASE": "ERASE", "DEL": "ERASE", "M": "MOVE", "MOVE": "MOVE",
    "CO": "COPY", "CP": "COPY", "COPY": "COPY", "RO": "ROTATE", "ROTATE": "ROTATE",
    "SC": "SCALE", "SCALE": "SCALE", "MI": "MIRROR", "MIRROR": "MIRROR", "O": "OFFSET", "OFFSET": "OFFSET",
    "TR": "TRIM", "TRIM": "TRIM", "EX": "EXTEND", "EXTEND": "EXTEND", "F": "FILLET", "FILLET": "FILLET",
    "X": "EXPLODE", "EXPLODE": "EXPLODE", "DI": "DIST", "DIST": "DIST", "ID": "ID",
    "AA": "AREA", "AREA": "AREA", "Z": "ZOOM", "ZOOM": "ZOOM", "LA": "LAYER", "LAYER": "LAYER",
    "U": "UNDO", "UNDO": "UNDO", "REDO": "REDO", "ORTHO": "ORTHO", "OSNAP": "OSNAP", "OS": "OSNAP",
    "ALL": "SELALL", "SELALL": "SELALL", "SELECT": "SELECT", "SEL": "SELECT",
    "POINT": "POINT", "PO": "POINT", "REGEN": "REGEN", "RE": "REGEN", "SAVE": "SAVE", "QSAVE": "SAVE",
    "SAVEAS": "SAVEAS", "OPEN": "OPEN", "NEW": "NEW", "FMBD": "FMBD", "FMB2": "FMBD", "FMB1": "FMBX",
    # the user's own LISP command names
    "FMBX": "FMBX", "FMB": "FMBX", "A1": "A1", "A2": "A1", "A3": "A3", "AD": "AD", "AV": "AV",
    "SD": "SD", "EQCALC": "EQCALC", "ENZCONTOUR": "ENZCONTOUR",
}
MODIFY = {"ERASE", "MOVE", "COPY", "ROTATE", "SCALE", "MIRROR", "EXPLODE"}


class Req:
    def __init__(self, kind, prompt, base=None, kw=(), default=None, rubber=None, angle=False):
        self.kind, self.prompt, self.base, self.kw = kind, prompt, base, tuple(kw)
        self.default, self.rubber, self.angle = default, rubber, angle


def Pt(prompt, base=None, kw=(), rubber=None):
    return Req("pt", prompt, base=base, kw=kw, rubber=rubber)


def Num(prompt, default=None, base=None, kw=(), angle=False, rubber=None):
    return Req("num", prompt, default=default, base=base, kw=kw, angle=angle, rubber=rubber)


def Txt(prompt, default=None):
    return Req("txt", prompt, default=default)


def Sel(prompt):
    return Req("sel", prompt)


def One(prompt):
    return Req("one", prompt)


def Kw(prompt, kw, default=None):
    return Req("kw", prompt, kw=kw, default=default)


class CadCommands:
    def register_es(self):
        """Make the eSurvey-style command names (es_commands.py) available in the command line."""
        from avmkcad.ui.es_commands import ES_COMMANDS, INSTANT
        for n in ES_COMMANDS:
            ALIASES.setdefault(n, n)
        for n in INSTANT:
            fn = getattr(self, "es_" + n.lower(), None)
            if fn:
                self.cmd_table[n] = fn

    # ------------------------------------------------------------------ setup
    def init_cad(self):
        self.cmd = None
        self.ortho = False
        self.cur_layer = "0"
        self.undo_stack = []
        self.redo_stack = []
        self.last_cmd = None
        self.sel_win = None
        self.offset_dist = 1.0
        self.fillet_r = 0.0
        self.text_h = None
        self.prec = 3
        self.last_pt = None
        self.prev_sel = []
        self.sel_remove = False
        self.sel_force = None   # "W" window / "C" crossing typed at a Select objects prompt
        self.cmd_table = {
            "FMBX": self.fmb_ladder_table, "A1": self.area_inside_tool, "A3": self.area_bulk_tool,
            "AD": self.ad_tool, "AV": self.av_tool, "SD": self.sd_dialog, "EQCALC": self.eq_dialog,
            "ENZCONTOUR": self.enz_dialog, "UNDO": self.undo, "REDO": self.redo, "ORTHO": self.toggle_ortho,
            "OSNAP": self.toggle_osnap, "SELALL": self.select_all, "REGEN": lambda: self.refresh(),
            "SAVE": lambda: self.save_drawing(False), "SAVEAS": lambda: self.save_drawing(True),
            "OPEN": self.open_drawing, "NEW": self.new_doc, "FMBD": self.fmb_draw2,
        }
        self.register_es()

    # ------------------------------------------------------------------ undo / redo
    def snapshot(self):
        return copy.deepcopy((self.doc.points, self.doc.entities, self.doc.layer_colors, self.doc.layer_state))

    def _state_equal(self, snap):
        return snap == (self.doc.points, self.doc.entities, self.doc.layer_colors, self.doc.layer_state)

    def push_undo(self, snap=None):
        self.undo_stack.append(snap if snap is not None else self.snapshot())
        self.redo_stack.clear()
        del self.undo_stack[:-60]

    def _restore(self, snap):
        self.doc.points, self.doc.entities, self.doc.layer_colors, self.doc.layer_state = copy.deepcopy(snap)
        self.doc.selection = []
        self.doc.tin = None
        self.refresh()

    def undo(self):
        if not self.undo_stack:
            self.log("Nothing to undo.")
            return
        self.redo_stack.append(self.snapshot())
        self._restore(self.undo_stack.pop())
        self.log("Undo")

    def redo(self):
        if not self.redo_stack:
            self.log("Nothing to redo.")
            return
        self.undo_stack.append(self.snapshot())
        self._restore(self.redo_stack.pop())
        self.log("Redo")

    # ------------------------------------------------------------------ toggles / selection
    def toggle_ortho(self):
        self.ortho = not self.ortho
        self.update_status()
        self.log(f"Ortho {'ON' if self.ortho else 'OFF'}")

    def toggle_osnap(self):
        self.canvas.osnap = not self.canvas.osnap
        self.update_status()
        self.log(f"Object snap {'ON' if self.canvas.osnap else 'OFF'}")

    def select_all(self):
        self.doc.selection = list(self.doc.entities)
        self.refresh()
        self.log(f"{len(self.doc.selection)} objects selected.")

    def clear_selection(self):
        if self.doc.selection:
            self.doc.selection = []
            self.refresh()

    def _is_sel(self, e):
        return any(e is s for s in self.doc.selection)

    def _add_sel(self, ents, remove=False):
        for e in ents:
            have = self._is_sel(e)
            if remove and have:
                self.doc.selection = [s for s in self.doc.selection if s is not e]
            elif not remove and not have:
                self.doc.selection.append(e)

    def sel_click(self, x, y):
        remove = self.sel_remove or self.canvas.last_shift
        if self.sel_force is None:
            tol = 8.0 * self.canvas.pixel_size()
            hit = C.pick(self.doc.selectable_entities(), (x, y), tol)
            if hit is not None:
                self.sel_win = None
                self._add_sel([hit], remove)
                self.refresh()
                return
        if self.sel_win is None:
            self.sel_win = (x, y)
            self.statusBar().showMessage("Specify opposite corner:")
            return
        x0, y0 = self.sel_win
        self.sel_win = None
        win = (min(x0, x), min(y0, y), max(x0, x), max(y0, y))
        crossing = (self.sel_force == "C") if self.sel_force else (x < x0)
        self.sel_force = None
        self._add_sel(C.window_select(self.doc.selectable_entities(), win, crossing=crossing), remove)
        self.refresh()
        self.statusBar().clearMessage()

    def box_select(self, x0, y0, x1, y1, crossing):
        """Drag-box selection (blue = window, green = crossing). Shift removes."""
        self._add_sel(C.window_select(self.doc.selectable_entities(), (x0, y0, x1, y1), crossing),
                      remove=self.sel_remove or self.canvas.last_shift)
        self.sel_win = None
        self.refresh()
        self.log(f"{len(self.doc.selection)} objects selected.")

    def on_box(self, x0, y0, x1, y1, crossing):
        if self.cmd:
            if self.cmd["req"] is not None and self.cmd["req"].kind == "sel":
                self.box_select(x0, y0, x1, y1, crossing)
            return
        if self.tool:
            return
        self.box_select(x0, y0, x1, y1, crossing)

    # ------------------------------------------------------------------ command line input
    def set_prompt(self, text):
        self.prompt_lbl.setText(text)
        self.statusBar().showMessage(text)

    def _text_prompt(self):
        return bool(self.cmd and self.cmd["req"] is not None and self.cmd["req"].kind == "txt")

    def on_typed(self, txt):
        if txt == " ":
            if self._text_prompt():
                self.cmd_edit.setFocus()
                self.cmd_edit.setText(self.cmd_edit.text() + " ")
            else:
                self.on_enter_key()       # Space = Enter, like AutoCAD
            return
        self.cmd_edit.setFocus()
        self.cmd_edit.setText(self.cmd_edit.text() + txt)

    def on_cmdline_return(self):
        text = self.cmd_edit.text()
        self.cmd_edit.clear()
        self.cmd_enter(text)

    def on_enter_key(self):
        self.cmd_enter(self.cmd_edit.text())
        self.cmd_edit.clear()

    def on_escape(self):
        self.cmd_edit.clear()
        self.sel_win = None
        if self.cmd:
            self.cancel_cmd()
            self.log("*Cancel*")
        elif self.tool:
            self.end_tool()
        else:
            self.clear_selection()

    def on_hotkey(self, key):
        if key == "ORTHO":
            self.toggle_ortho()
        elif key == "OSNAP":
            self.toggle_osnap()
        elif key == "DEL" and not self.cmd and self.doc.selection:
            self.run_command("ERASE")

    def cmd_enter(self, text):
        text = text.strip()
        if not self.cmd:
            if not text:
                if self.last_cmd:
                    self.run_command(self.last_cmd)
                return
            self.log("Command: " + text)
            self.run_command(text)
            return
        if text:
            self.log(text)
        req = self.cmd["req"]
        if req is None:
            return
        self._safe(lambda: self._feed_text(req, text))

    def _match_kw(self, req, text):
        t = text.lower()
        for k in req.kw:
            if k.lower().startswith(t) and t:
                return k
        return None

    def _feed_text(self, req, text):
        k = req.kind
        if k == "sel":
            t = text.upper()
            if t == "ALL":
                self.select_all()
            elif t in ("P", "PREVIOUS"):
                self._add_sel([e for e in self.prev_sel if any(e is x for x in self.doc.entities)])
                self.refresh()
                self.log(f"{len(self.doc.selection)} objects selected.")
            elif t in ("L", "LAST"):
                if self.doc.entities:
                    self._add_sel([self.doc.entities[-1]])
                    self.refresh()
            elif t in ("R", "REMOVE"):
                self.sel_remove = True
                self.set_prompt("Remove objects (click / window), A = back to Add, Enter = done:")
            elif t in ("A", "ADD"):
                self.sel_remove = False
                self.set_prompt(self.cmd["req"].prompt)
            elif t in ("W", "WINDOW"):
                self.sel_force, self.sel_win = "W", None
                self.set_prompt("Window: specify first corner:")
            elif t in ("C", "CROSSING"):
                self.sel_force, self.sel_win = "C", None
                self.set_prompt("Crossing: specify first corner:")
            elif t == "":
                self.sel_remove = False
                self._advance(list(self.doc.selection))
            else:
                self.log("Options: ALL, P (previous), L (last), W (window), C (crossing), R (remove), A (add)")
        elif k == "one":
            if not text:
                self._advance(None)
        elif k == "kw":
            if not text:
                self._advance(req.default)
                return
            m = self._match_kw(req, text)
            if m:
                self._advance(m)
            else:
                self.log("Invalid option.")
        elif k == "txt":
            self._advance(text if text else req.default)
        elif k == "num":
            if not text:
                self._advance(req.default)
                return
            m = self._match_kw(req, text)
            if m:
                self._advance(m)
                return
            try:
                self._advance(float(text))
            except ValueError:
                self.log("Requires a number.")
        elif k == "pt":
            if not text:
                self._advance(None)
                return
            m = self._match_kw(req, text)
            if m:
                self._advance(m)
                return
            base = req.base or self.last_pt
            p = C.parse_point(text, base)
            if p is None:
                try:
                    d = float(text)
                except ValueError:
                    self.log("Point or option expected.")
                    return
                if not req.base:
                    self.log("Point expected.")
                    return
                cur = self.canvas.last_mouse
                a = C.ang(req.base, cur) if C.dist(req.base, cur) > 1e-9 else 0.0
                if self.ortho:
                    a = round(a / (math.pi / 2)) * (math.pi / 2)
                p = C.polar(req.base, a, d)
            self.last_pt = p
            self._advance(p)

    # ------------------------------------------------------------------ mouse input
    def _ortho_pt(self, base, p):
        dx, dy = p[0] - base[0], p[1] - base[1]
        return (p[0], base[1]) if abs(dx) >= abs(dy) else (base[0], p[1])

    def cmd_pick(self, x, y):
        req = self.cmd["req"] if self.cmd else None
        if req is None:
            return
        k = req.kind
        if k == "sel":
            self.sel_click(x, y)
        elif k == "one":
            hit = C.pick(self.doc.selectable_entities(), (x, y), 8.0 * self.canvas.pixel_size())
            if hit is None:
                self.log("Nothing found at that point.")
            else:
                self._advance((hit, (x, y)))
        elif k == "pt":
            if self.ortho and req.base and not self.canvas.last_snapped:
                x, y = self._ortho_pt(req.base, (x, y))
            self.last_pt = (x, y)
            self._advance((x, y))
        elif k == "num":
            if req.base:
                if req.angle:
                    self._advance(math.degrees(C.ang(req.base, (x, y))) % 360)
                else:
                    self._advance(C.dist(req.base, (x, y)))
            else:
                self.log("Type a number and press Enter.")
        else:
            self.log("Type your answer in the command line.")

    def cmd_move(self, x, y):
        if not self.cmd or not self.cmd["req"]:
            return
        req = self.cmd["req"]
        cur = (x, y)
        if req.kind in ("pt", "num") and req.base is not None and self.ortho and req.kind == "pt" \
                and not self.canvas.last_snapped:
            cur = self._ortho_pt(req.base, cur)
        polys = None
        if req.rubber:
            polys = req.rubber(cur)
        elif req.kind == "pt" and req.base is not None:
            polys = [[req.base, cur]]
        self.canvas.set_temp_multi(polys or [])

    # ------------------------------------------------------------------ driver
    def run_command(self, key):
        name = ALIASES.get(key.strip().upper())
        if not name:
            from avmkcad.core import es_catalog
            info = es_catalog.lookup(key.strip().upper())
            if info:
                self.log(f"{key.upper()} = {info[2]}  [{info[0]}]  - planned for a later DrawCAD PRO version.")
            else:
                self.log(f"Unknown command: {key}")
            return
        self.cancel_cmd()
        if self.tool:
            self.end_tool()
        self.last_cmd = name
        if name in self.cmd_table:
            if name in ("UNDO", "REDO", "UB"):      # these manage the undo stacks themselves
                self._safe(self.cmd_table[name])
                return
            snap = self.snapshot()
            self._safe(self.cmd_table[name])
            if not self._state_equal(snap):
                self.push_undo(snap)
            return
        fn = getattr(self, "c_" + name.lower(), None)
        if fn is None:
            self.log(f"Command not available: {name}")
            return
        if not inspect.isgeneratorfunction(fn):
            self._safe(fn)
            return
        self.start_gen(name, fn())

    def start_gen(self, name, gen):
        self.cmd = {"name": name, "gen": gen, "req": None, "snap": self.snapshot(), "pre_used": False}
        self.canvas.tool_active = True
        self._advance(None, first=True)

    def _advance(self, value=None, first=False):
        c = self.cmd
        if c is None:
            return
        try:
            req = next(c["gen"]) if first else c["gen"].send(value)
        except StopIteration:
            self._end_cmd()
            return
        except Exception as ex:
            self._end_cmd()
            self.err(ex)
            return
        if c["req"] is not None and c["req"].kind == "sel" and value:
            self.prev_sel = list(value)
        c["req"] = req
        self.sel_win = None
        self.sel_force = None
        self.sel_remove = False
        self.canvas.set_temp_multi([])
        if req.kind == "sel" and self.doc.selection and not c["pre_used"]:
            c["pre_used"] = True
            self._advance(list(self.doc.selection))
            return
        self.set_prompt(req.prompt)

    def _end_cmd(self):
        c = self.cmd
        self.cmd = None
        self.canvas.tool_active = False
        self.canvas.set_temp_multi([])
        self.sel_win = None
        if c:
            if not self._state_equal(c["snap"]):
                self.push_undo(c["snap"])
            if c["name"] in MODIFY:
                self.doc.selection = []
        self.refresh()
        self.set_prompt("Command:")
        self.statusBar().clearMessage()

    def cancel_cmd(self):
        if self.cmd:
            try:
                self.cmd["gen"].close()
            except Exception:
                pass
            self._end_cmd()

    # ------------------------------------------------------------------ helpers for commands
    def _add_line(self, a, b):
        return self.doc.add_poly([a, b], self.cur_layer, False)

    def _poly_rubber(self, pts_fn):
        return lambda cur: [pts_fn(cur)]

    def _prev_ents(self, sel, fn):
        if len(sel) > 150:
            return []
        out = []
        for e in sel:
            n = C.clone(e)
            fn(n)
            if n["kind"] == "text":
                continue
            pts, closed = C.ent_points(n)
            out.append(list(pts) + ([pts[0]] if closed and pts else []))
        return out

    def _index_of(self, e):
        for i, x in enumerate(self.doc.entities):
            if x is e:
                return i
        return -1

    def _replace(self, e, new_list):
        i = self._index_of(e)
        if i >= 0:
            self.doc.entities[i:i + 1] = new_list
        else:
            self.doc.entities += new_list

    def _need_sel(self, sel):
        if not sel:
            self.log("No objects selected.")
            return False
        return True

    def c_select(self):
        sel = yield Sel("SELECT Select objects (Enter to finish):")
        self.log(f"{len(sel)} objects selected.")
        self.doc.selection = list(sel)

    def c_point(self):
        while True:
            p = yield Pt("POINT Specify a point (Enter to finish):")
            if p is None or isinstance(p, str):
                return
            z = yield Num("Level (RL) at this point <0>:", default=0.0)
            pt = self.doc.add_point(p[0], p[1], z or 0.0)
            self.log(f"Point {pt['no']}: E={p[0]:.3f} N={p[1]:.3f} Z={(z or 0.0):.3f}")
            self.refresh()

    # ------------------------------------------------------------------ DRAW commands
    def c_line(self):
        p1 = yield Pt("LINE Specify first point:")
        if p1 is None:
            return
        pts, made = [p1], []
        while True:
            p = yield Pt("Specify next point or [Undo/Close]:", base=pts[-1], kw=("Undo", "Close"))
            if p is None:
                return
            if p == "Undo":
                if made:
                    e = made.pop()
                    self.doc.entities = [x for x in self.doc.entities if x is not e]
                    pts.pop()
                    self.refresh()
                continue
            if p == "Close":
                if len(pts) >= 3:
                    self._add_line(pts[-1], pts[0])
                    self.refresh()
                return
            made.append(self._add_line(pts[-1], p))
            pts.append(p)
            self.refresh()

    def c_pline(self):
        p1 = yield Pt("PLINE Specify start point:")
        if p1 is None:
            return
        pts = [p1]
        closed = False
        while True:
            p = yield Pt("Specify next point or [Undo/Close]:", base=pts[-1], kw=("Undo", "Close"),
                         rubber=lambda cur, l=pts: [l + [cur]])
            if p is None:
                break
            if p == "Undo":
                if len(pts) > 1:
                    pts.pop()
                continue
            if p == "Close":
                closed = len(pts) >= 3
                break
            pts.append(p)
        if len(pts) >= 2:
            self.doc.add_poly(pts, self.cur_layer, closed)
            self.refresh()

    def c_rectang(self):
        p1 = yield Pt("RECTANG Specify first corner point:")
        if p1 is None:
            return
        rub = lambda c, a=p1: [[a, (c[0], a[1]), c, (a[0], c[1]), a]]
        p2 = yield Pt("Specify other corner point:", base=p1, rubber=rub)
        if p2 is None or isinstance(p2, str):
            return
        if abs(p2[0] - p1[0]) < 1e-9 or abs(p2[1] - p1[1]) < 1e-9:
            self.log("Rectangle has zero size.")
            return
        self.doc.add_poly([p1, (p2[0], p1[1]), p2, (p1[0], p2[1])], self.cur_layer, True)
        self.refresh()

    def c_circle(self):
        c = yield Pt("CIRCLE Specify center point:")
        if c is None:
            return
        rub = lambda cur, a=c: [C.circle_points(a, max(C.dist(a, cur), 1e-9)) + [C.circle_points(a, max(C.dist(a, cur), 1e-9))[0]]]
        r = yield Num("Specify radius or [Diameter]:", base=c, kw=("Diameter",), rubber=rub)
        if r == "Diameter":
            r = yield Num("Specify diameter:", base=c, rubber=rub)
            r = r / 2 if r else None
        if not r or r <= 0:
            return
        self.doc.add_circle(c, r, self.cur_layer)
        self.refresh()

    def c_arc(self):
        p1 = yield Pt("ARC Specify start point:")
        if p1 is None:
            return
        p2 = yield Pt("Specify second point on arc:", base=p1)
        if p2 is None or isinstance(p2, str):
            return

        def rub(cur):
            a = C.arc_from_3pts(p1, p2, cur)
            return [C.arc_points(a["c"], a["r"], a["a0"], a["a1"])] if a else [[p1, p2, cur]]
        p3 = yield Pt("Specify end point:", base=p2, rubber=rub)
        if p3 is None or isinstance(p3, str):
            return
        a = C.arc_from_3pts(p1, p2, p3)
        if not a:
            self.log("The three points are in a straight line.")
            return
        self.doc.add_arc(a["c"], a["r"], a["a0"], a["a1"], self.cur_layer)
        self.refresh()

    def c_polygon(self):
        n = yield Num("POLYGON Enter number of sides <4>:", default=4.0)
        n = int(n) if n else 4
        if n < 3 or n > 200:
            self.log("Sides must be 3 to 200.")
            return
        cen = yield Pt("Specify center of polygon:")
        if cen is None or isinstance(cen, str):
            return
        rp = yield Pt("Specify radius (corner point, inscribed in circle):", base=cen,
                      rubber=lambda cur: [C.regular_polygon(cen, n, cur) + [C.regular_polygon(cen, n, cur)[0]]]
                      if C.dist(cen, cur) > 1e-9 else [])
        if rp is None or isinstance(rp, str) or C.dist(cen, rp) < 1e-9:
            return
        self.doc.add_poly(C.regular_polygon(cen, n, rp), self.cur_layer, True)
        self.refresh()

    def c_text(self):
        p = yield Pt("TEXT Specify start point of text:")
        if p is None or isinstance(p, str):
            return
        h0 = self.text_h or self.doc.text_height()
        h = yield Num(f"Specify height <{h0:.2f}>:", default=h0)
        h = h or h0
        self.text_h = h
        rot = yield Num("Specify rotation angle <0>:", default=0.0)
        s = yield Txt("Enter text:")
        if s:
            self.doc.add_text(p, s, self.cur_layer, h=h, rot=math.radians(rot or 0.0))
            self.refresh()

    def c_dim(self):
        p1 = yield Pt("DIM Specify first extension line origin:")
        if p1 is None or isinstance(p1, str):
            return
        p2 = yield Pt("Specify second extension line origin:", base=p1)
        if p2 is None or isinstance(p2, str):
            return
        L = C.dist(p1, p2)
        if L < 1e-9:
            return
        u = ((p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L)
        n = (-u[1], u[0])

        def pts_for(loc):
            d = (loc[0] - p1[0]) * n[0] + (loc[1] - p1[1]) * n[1]
            return d, (p1[0] + n[0] * d, p1[1] + n[1] * d), (p2[0] + n[0] * d, p2[1] + n[1] * d)
        loc = yield Pt("Specify dimension line location:", base=p1,
                       rubber=lambda cur: [[p1, pts_for(cur)[1], pts_for(cur)[2], p2]])
        if loc is None or isinstance(loc, str):
            return
        d, q1, q2 = pts_for(loc)
        h = self.text_h or self.doc.text_height()
        ext = h * 0.5 * (1 if d >= 0 else -1)
        for a, q in ((p1, q1), (p2, q2)):
            self._ent_dim([a, (q[0] + n[0] * ext, q[1] + n[1] * ext)])
        self._ent_dim([q1, q2])
        mid = ((q1[0] + q2[0]) / 2, (q1[1] + q2[1]) / 2)
        rot = C.ang(p1, p2)
        tp = C.polar(mid, rot + math.pi / 2 if d >= 0 else rot - math.pi / 2, h * 0.9)
        from avmkcad.core.tools import readable_rot
        self.doc.add_text(tp, f"{L:.2f}", "DIM", h=h, rot=readable_rot(rot), center=True)
        self.refresh()

    def _ent_dim(self, pts):
        self.doc.add_poly(pts, "DIM", False)

    # ------------------------------------------------------------------ MODIFY commands
    def c_erase(self):
        sel = yield Sel("ERASE Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        ids = {id(e) for e in sel}
        self.doc.entities = [e for e in self.doc.entities if id(e) not in ids]
        self.doc.selection = []
        self.log(f"{len(sel)} objects erased.")

    def c_move(self):
        sel = yield Sel("MOVE Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return
        rub = lambda cur: [[b, cur]] + self._prev_ents(sel, lambda n: C.translate(n, cur[0] - b[0], cur[1] - b[1]))
        p = yield Pt("Specify second point:", base=b, rubber=rub)
        if p is None or isinstance(p, str):
            return
        for e in sel:
            C.translate(e, p[0] - b[0], p[1] - b[1])

    def c_copy(self):
        sel = yield Sel("COPY Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return
        rub = lambda cur: [[b, cur]] + self._prev_ents(sel, lambda n: C.translate(n, cur[0] - b[0], cur[1] - b[1]))
        while True:
            p = yield Pt("Specify second point (Enter to finish):", base=b, rubber=rub)
            if p is None or isinstance(p, str):
                return
            for e in sel:
                n = C.clone(e)
                C.translate(n, p[0] - b[0], p[1] - b[1])
                self.doc.entities.append(n)
            self.refresh()

    def c_rotate(self):
        sel = yield Sel("ROTATE Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return

        def rub(cur):
            a = math.degrees(C.ang(b, cur))
            return [[b, cur]] + self._prev_ents(sel, lambda n: C.rotate(n, b, a))
        a = yield Num("Specify rotation angle in degrees (or click):", base=b, angle=True, rubber=rub)
        if a is None or isinstance(a, str):
            return
        for e in sel:
            C.rotate(e, b, a)

    def c_scale(self):
        sel = yield Sel("SCALE Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        b = yield Pt("Specify base point:")
        if b is None or isinstance(b, str):
            return
        f = yield Num("Specify scale factor:")
        if not f or f <= 0 or isinstance(f, str):
            return
        for e in sel:
            C.scale(e, b, f)

    def c_mirror(self):
        sel = yield Sel("MIRROR Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        a = yield Pt("Specify first point of mirror line:")
        if a is None or isinstance(a, str):
            return
        rub = lambda cur: [[a, cur]] + (self._prev_ents(sel, lambda n: C.mirror(n, a, cur))
                                       if C.dist(a, cur) > 1e-9 else [])
        b = yield Pt("Specify second point of mirror line:", base=a, rubber=rub)
        if b is None or isinstance(b, str) or C.dist(a, b) < 1e-9:
            return
        erase = yield Kw("Erase source objects? [Yes/No] <No>:", ("Yes", "No"), default="No")
        new = []
        for e in sel:
            n = C.clone(e)
            C.mirror(n, a, b)
            new.append(n)
        if erase == "Yes":
            ids = {id(e) for e in sel}
            self.doc.entities = [e for e in self.doc.entities if id(e) not in ids]
        self.doc.entities += new

    def c_offset(self):
        d = yield Num(f"OFFSET Specify offset distance <{self.offset_dist:g}>:", default=self.offset_dist)
        if not d or d <= 0 or isinstance(d, str):
            return
        self.offset_dist = d
        while True:
            r = yield One("Select object to offset (Enter to exit):")
            if r is None:
                return
            e, _ = r
            side = yield Pt("Specify point on side to offset:")
            if side is None or isinstance(side, str):
                return
            new = C.offset_entity(e, d, side)
            if new is None:
                self.log("Cannot offset that object (too small or unsupported).")
                continue
            self.doc.entities.append(new)
            self.refresh()

    def _line_for(self, e, pk):
        """Return a 2-point line entity from e (exploding polylines in place)."""
        if self._index_of(e) < 0:   # already exploded earlier in this command
            e = C.pick(self.doc.selectable_entities(), pk, 8.0 * self.canvas.pixel_size())
            if e is None:
                return None
        if e["kind"] != "poly":
            return None
        if len(e["pts"]) == 2 and not e.get("closed"):
            return e
        parts = C.explode(e)
        self._replace(e, parts)
        return min(parts, key=lambda q: C.dist_to_entity(q, pk))

    def c_trim(self):
        self.log("TRIM: cutting edges = all objects. Click the part of a line to remove. Enter to finish.")
        while True:
            r = yield One("Select object to trim (Enter to finish):")
            if r is None:
                return
            e, pk = r
            ln = self._line_for(e, pk)
            if ln is None:
                self.log("TRIM works on lines and polylines.")
                continue
            pieces = C.trim_line(ln, self.doc.entities, pk)
            if pieces is None:
                self.log("No cutting edge crosses that line there.")
                continue
            news = []
            for a, b in pieces:
                n = C.clone(ln)
                n["pts"] = [a, b]
                news.append(n)
            self._replace(ln, news)
            self.refresh()

    def c_extend(self):
        self.log("EXTEND: boundaries = all objects. Click near the end to extend. Enter to finish.")
        while True:
            r = yield One("Select object to extend (Enter to finish):")
            if r is None:
                return
            e, pk = r
            if e["kind"] != "poly" or e.get("closed"):
                self.log("EXTEND works on lines and open polylines.")
                continue
            pts = e["pts"]
            if len(pts) == 2:
                new = C.extend_line(e, self.doc.entities, pk)
                if new is None:
                    self.log("No boundary found in that direction.")
                    continue
                e["pts"] = new
            else:
                first = C.dist(pk, pts[0]) < C.dist(pk, pts[-1])
                tmp = {"kind": "poly", "pts": [pts[1], pts[0]] if first else [pts[-2], pts[-1]],
                       "closed": False, "layer": e["layer"]}
                new = C.extend_line(tmp, self.doc.entities, pk)
                if new is None:
                    self.log("No boundary found in that direction.")
                    continue
                if first:
                    pts[0] = new[1]
                else:
                    pts[-1] = new[1]
            self.refresh()

    def c_fillet(self):
        r = yield Num(f"FILLET Specify fillet radius <{self.fillet_r:g}>:", default=self.fillet_r)
        if r is None or isinstance(r, str) or r < 0:
            return
        self.fillet_r = r
        a = yield One("Select first line:")
        if a is None:
            return
        b = yield One("Select second line:")
        if b is None:
            return
        e1 = self._line_for(*a) if len(a[0]["pts"] if a[0]["kind"] == "poly" else []) >= 2 else None
        e2 = self._line_for(*b) if len(b[0]["pts"] if b[0]["kind"] == "poly" else []) >= 2 else None
        if not e1 or not e2 or e1 is e2:
            self.log("Select two different lines.")
            return
        res = C.fillet_lines(e1, e2, a[1], b[1], r)
        if not res:
            self.log("Lines are parallel - cannot fillet.")
            return
        e1["pts"], e2["pts"] = res[0], res[1]
        if res[2]:
            res[2]["layer"] = e1["layer"]
            self.doc.entities.append(res[2])

    def c_explode(self):
        sel = yield Sel("EXPLODE Select objects (Enter to finish):")
        if not self._need_sel(sel):
            return
        n = 0
        for e in sel:
            if e["kind"] == "poly" and len(e["pts"]) > 2:
                self._replace(e, C.explode(e))
                n += 1
        self.log(f"{n} polylines exploded.")

    # ------------------------------------------------------------------ FMBD (port of the FMBDRAW.lsp routine)
    def c_fmbd(self, lines, th, flip, showch, closeb):
        from avmkcad.core import fmb as F
        fnum = lambda x: (f"{x:.2f}".rstrip("0").rstrip(".") if "." in f"{x:.2f}" else f"{x:.2f}")
        p0 = yield Pt(f"Start point of station {lines[0][0]} <0,0>:")
        p = p0 if isinstance(p0, tuple) else (0.0, 0.0)
        self.doc.remove_layers(["FMB-"])
        add = self.doc.add_poly
        defa, pts, first = 0.0, {}, True

        def station(q, name, ang, t):
            self.doc.add_circle(q, 0.5 * t, "FMB-STN")
            if name:
                self.doc.add_text(C.polar(q, ang, 2.2 * t), name, "FMB-STN", h=1.3 * t, center=True)

        for (s1, s2, ln, offs) in lines:
            d = yield Num(f"Direction of line {s1}-{s2} (length {fnum(ln)})  <{defa:g}>:", default=defa, base=p,
                          angle=True, rubber=lambda cur, q=p, L=ln: [[q, C.polar(q, C.ang(q, cur), L)]])
            if d is None or isinstance(d, str):
                d = defa
            defa = d
            a = math.radians(d)
            p1 = C.polar(p, a, ln)
            add([p, p1], "FMB-CHAIN")
            if first:
                station(p, s1, a + 0.75 * math.pi, th)
            station(p1, s2, a + 0.25 * math.pi, th)
            first = False
            done = set()
            for (ch, side, off, pn) in offs:
                if flip:
                    side = -side
                f = C.polar(p, a, ch)
                pa = a + side * math.pi / 2
                e = C.polar(f, pa, off)
                add([f, e], "FMB-OFFSET")
                self.doc.add_circle(e, 0.3 * th, "FMB-OFFSET")
                rot = F.readable_rot(pa)
                self.doc.add_text(C.polar(C.polar(f, pa, off / 2), rot + math.pi / 2, 0.2 * th), fnum(off),
                                  "FMB-TEXT", h=th, rot=rot, center=True)
                if pn > 0:
                    self.doc.add_text(C.polar(e, pa, 1.3 * th), str(pn), "FMB-PTNO", h=th, center=True)
                    pts.setdefault(pn, e)
                if showch and ch not in done:
                    done.add(ch)
                    self.doc.add_text(C.polar(f, a - side * math.pi / 2, 1.1 * th), fnum(ch), "FMB-TEXT",
                                      h=0.8 * th, rot=F.readable_rot(a), center=True)
            p = p1
            self.refresh()
        if len(pts) >= 2:
            seq = [pts[k] for k in sorted(pts)]
            add(seq, "FMB-BOUNDARY", bool(closeb and len(seq) >= 3))
        self.refresh()
        self.canvas.zoom_extents()
        self.log(f"FMB drawing completed.  Lines: {len(lines)}   Points: {len(pts)}")
        if len(pts) >= 3 and closeb:
            self.log("Boundary area: " + G.area_text(G.polygon_area([pts[k] for k in sorted(pts)])))

    # ------------------------------------------------------------------ INQUIRY / VIEW / LAYER
    def c_dist(self):
        a = yield Pt("DIST Specify first point:")
        if a is None or isinstance(a, str):
            return
        b = yield Pt("Specify second point:", base=a)
        if b is None or isinstance(b, str):
            return
        az = G.azimuth(a, b)
        self.log(f"Distance = {C.dist(a, b):.4f}, angle in XY plane = {math.degrees(C.ang(a, b)) % 360:.4f}, "
                 f"dX = {b[0]-a[0]:.4f}, dY = {b[1]-a[1]:.4f}, bearing = {G.to_dms(az)}")

    def c_id(self):
        p = yield Pt("ID Specify point:")
        if p is None or isinstance(p, str):
            return
        self.log(f"X = {p[0]:.4f}  Y = {p[1]:.4f}")

    def c_area(self):
        pts = []
        while True:
            p = yield Pt("AREA Specify next corner point (Enter to finish):" if pts else "AREA Specify first corner point:",
                         base=pts[-1] if pts else None, kw=("Object",) if not pts else (),
                         rubber=lambda cur, l=pts: [l + [cur, l[0]]] if l else [])
            if p is None:
                break
            if p == "Object":
                r = yield One("Select a closed polyline:")
                if r and r[0]["kind"] == "poly" and len(r[0]["pts"]) >= 3:
                    pts = list(r[0]["pts"])
                elif r and r[0]["kind"] == "circle":
                    a = math.pi * r[0]["r"] ** 2
                    self.log(f"Area = {a:.4f}   Circumference = {2 * math.pi * r[0]['r']:.4f}")
                    return
                break
            pts.append(p)
        if len(pts) >= 3:
            self.log(f"Area = {G.polygon_area(pts):.4f}   Perimeter = {G.perimeter(pts):.4f}")
            self.log("  " + G.area_text(G.polygon_area(pts)))

    def c_zoom(self):
        k = yield Kw("ZOOM [Extents/Window] <Extents>:", ("Extents", "Window"), default="Extents")
        if k == "Window":
            a = yield Pt("Specify first corner:")
            if a is None or isinstance(a, str):
                return
            b = yield Pt("Specify opposite corner:", base=a,
                         rubber=lambda cur: [[a, (cur[0], a[1]), cur, (a[0], cur[1]), a]])
            if b is None or isinstance(b, str):
                return
            self.canvas.push_view()
            self.canvas.zoom_window(a[0], a[1], b[0], b[1])
        else:
            self.canvas.push_view()
            self.canvas.zoom_extents()

    def c_layer(self):
        name = yield Txt(f"LAYER Enter layer name (new or existing) <{self.cur_layer}>:", default=self.cur_layer)
        name = "".join("_" if ch in '<>/\\":;?*|=`,' else ch for ch in (name or self.cur_layer)).strip() or "0"
        existing = name in self.doc.layer_names()
        col = yield Num(f"Color number 1-7 (1 red 2 yellow 3 green 4 cyan 5 blue 6 magenta 7 white) <keep>:")
        if col and not isinstance(col, str) and 1 <= int(col) <= 7:
            self.doc.layer_colors[name] = int(col)
        self.cur_layer = name
        self.update_status()
        self.log(f"Current layer: {name}" + ("" if existing else " (new)"))

    # ------------------------------------------------------------------ menus / toolbar / status
    def update_status(self):
        self.mode_lbl.setText(f"Layer: {self.cur_layer}    ORTHO {'ON' if self.ortho else 'off'}    "
                              f"OSNAP {'ON' if self.canvas.osnap else 'off'}")
        if hasattr(self, "_act_ortho"):
            self._act_ortho.setChecked(self.ortho)
            self._act_osnap.setChecked(self.canvas.osnap)

    def _cmd_action(self, menu, text, cmd, key=None):
        from PySide6.QtGui import QAction, QKeySequence
        a = QAction(text, self)
        if key:
            a.setShortcut(QKeySequence(key))
        a.triggered.connect(lambda _=False, c=cmd: (self.run_command(c), self.canvas.setFocus()))
        menu.addAction(a)
        return a

    def build_cad_menus(self):
        mb = self.menuBar()
        e = mb.addMenu("&Edit")
        self._cmd_action(e, "Undo", "UNDO", "Ctrl+Z")
        self._cmd_action(e, "Redo", "REDO", "Ctrl+Y")
        e.addSeparator()
        self._cmd_action(e, "Select all", "SELALL", "Ctrl+A")
        d = mb.addMenu("&Draw")
        for text, cmd in (("Line  (L)", "LINE"), ("Polyline  (PL)", "PLINE"), ("Rectangle  (REC)", "RECTANG"),
                          ("Circle  (C)", "CIRCLE"), ("Arc - 3 points  (A)", "ARC"), ("Polygon  (POL)", "POLYGON"),
                          ("Text  (T)", "TEXT"), ("Dimension - aligned  (DIM)", "DIM")):
            self._cmd_action(d, text, cmd)
        m = mb.addMenu("&Modify")
        for text, cmd in (("Erase  (E)", "ERASE"), ("Move  (M)", "MOVE"), ("Copy  (CO)", "COPY"),
                          ("Rotate  (RO)", "ROTATE"), ("Scale  (SC)", "SCALE"), ("Mirror  (MI)", "MIRROR"),
                          ("Offset  (O)", "OFFSET"), ("Trim  (TR)", "TRIM"), ("Extend  (EX)", "EXTEND"),
                          ("Fillet  (F)", "FILLET"), ("Explode  (X)", "EXPLODE")):
            self._cmd_action(m, text, cmd)
        q = mb.addMenu("&Inquiry")
        for text, cmd in (("Distance  (DI)", "DIST"), ("Area  (AA)", "AREA"), ("Point coordinates  (ID)", "ID")):
            self._cmd_action(q, text, cmd)
        q.addSeparator()
        self._cmd_action(q, "Zoom  (Z)", "ZOOM")
        self._cmd_action(q, "Layer  (LA)", "LAYER")
        self._cmd_action(q, "Ortho  (F8)", "ORTHO")
        self._cmd_action(q, "Object snap  (F3)", "OSNAP")

    def build_toolbar(self):
        from PySide6.QtGui import QAction
        for title, items in (("Draw", (("Line", "LINE"), ("Pline", "PLINE"), ("Rect", "RECTANG"), ("Circle", "CIRCLE"),
                                       ("Arc", "ARC"), ("Polygon", "POLYGON"), ("Text", "TEXT"), ("Dim", "DIM"))),
                             ("Modify", (("Erase", "ERASE"), ("Move", "MOVE"), ("Copy", "COPY"), ("Rotate", "ROTATE"),
                                         ("Scale", "SCALE"), ("Mirror", "MIRROR"), ("Offset", "OFFSET"),
                                         ("Trim", "TRIM"), ("Extend", "EXTEND"), ("Fillet", "FILLET"),
                                         ("Explode", "EXPLODE")))):
            tb = self.addToolBar(title)
            for label, cmd in items:
                a = tb.addAction(label)
                a.triggered.connect(lambda _=False, c=cmd: (self.run_command(c), self.canvas.setFocus()))
            self.addToolBarBreak() if title == "Draw" else None
        tb = self.addToolBar("View")
        for label, cmd in (("Undo", "UNDO"), ("Redo", "REDO"), ("Layer", "LAYER"), ("Zoom", "ZOOM"), ("Dist", "DIST"),
                           ("Area", "AREA")):
            a = tb.addAction(label)
            a.triggered.connect(lambda _=False, c=cmd: (self.run_command(c), self.canvas.setFocus()))
        self._act_ortho = tb.addAction("ORTHO")
        self._act_ortho.setCheckable(True)
        self._act_ortho.triggered.connect(lambda _=False: self.toggle_ortho())
        self._act_osnap = tb.addAction("OSNAP")
        self._act_osnap.setCheckable(True)
        self._act_osnap.triggered.connect(lambda _=False: self.toggle_osnap())
