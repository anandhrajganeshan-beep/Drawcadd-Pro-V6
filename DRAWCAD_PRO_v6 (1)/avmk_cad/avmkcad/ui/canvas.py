import math

from PySide6.QtCore import Qt, Signal, QRectF, QPointF
from PySide6.QtGui import QPen, QColor, QPainter, QPainterPath, QBrush, QTransform
from PySide6.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsItem,
                               QGraphicsEllipseItem, QGraphicsPathItem, QGraphicsRectItem)

from avmkcad.core import cadgeom as C

LAYER_RGB = {"BOUNDARY": (80, 255, 120), "DIM": (120, 220, 255), "TEXT": (230, 230, 230),
             "CONTOUR": (255, 150, 255), "CONTOUR_MAJOR": (255, 90, 90), "ALIGNMENT": (90, 160, 255),
             "ROAD": (90, 160, 255), "POINTS": (255, 255, 0), "SECTION": (160, 160, 160), "PLOT": (255, 200, 0),
             "FMB_CHAIN": (255, 90, 90), "FMB_OFFSET": (150, 150, 150), "FMB_BOUNDARY": (80, 255, 120),
             "FMB_SUBDIV": (90, 160, 255), "FMB_TEXT": (255, 120, 120), "DIM_AUTO": (255, 200, 80),
             "ENZ_MAJOR": (255, 90, 90), "ENZ_MINOR": (120, 230, 120), "ENZ_CUSTOM": (255, 150, 255),
             "ENZ_SPOT": (230, 230, 120), "ENZ_LABEL": (230, 230, 120), "EQ_GRID": (150, 150, 150),
             "EQ_TEXT": (230, 230, 120), "AREA": (255, 160, 255), "SUBDIV": (80, 255, 120),
             "FMB-CHAIN": (0, 255, 255), "FMB-OFFSET": (60, 255, 60), "FMB-STN": (255, 255, 0),
             "FMB-TEXT": (240, 240, 240), "FMB-PTNO": (255, 80, 255), "FMB-BOUNDARY": (255, 70, 70)}

ACI_RGB = {1: (255, 70, 70), 2: (255, 255, 0), 3: (60, 255, 60), 4: (0, 255, 255), 5: (90, 130, 255),
           6: (255, 80, 255), 7: (240, 240, 240)}
SEL_RGB = (90, 170, 255)
LT_STYLE = {"DASHED": Qt.DashLine, "CENTER": Qt.DashDotLine, "DASHDOT": Qt.DashDotLine, "HIDDEN": Qt.DotLine}


def _pen(rgb, w=0, dash=False):
    p = QPen(QColor(*rgb))
    p.setCosmetic(True)
    p.setWidth(w)
    if dash:
        p.setStyle(Qt.DashLine)
    return p


class Canvas(QGraphicsView):
    mouse_moved = Signal(float, float)
    picked = Signal(float, float)
    finished = Signal()
    typed = Signal(str)
    enter_pressed = Signal()
    escaped = Signal()
    hotkey = Signal(str)
    box_selected = Signal(float, float, float, float, bool)

    def __init__(self, doc):
        super().__init__()
        self.doc = doc
        self.sc = QGraphicsScene(self)
        self.sc.setSceneRect(-1000, -1000, 2000, 2000)
        self.setScene(self.sc)
        self.setRenderHint(QPainter.Antialiasing)
        self.setBackgroundBrush(QColor(20, 24, 30))
        self.scale(1, -1)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.tool_active = False
        self.show_pno = True
        self.show_z = True
        self.osnap = True
        self.last_snapped = False
        self.last_shift = False
        self.last_mouse = (0.0, 0.0)
        self._pan = None
        self._temp = []
        self._press_pos = None
        self._press_scene = None
        self._press_snap = None
        self._rubber = None
        self._dragging = False
        self.setCursor(Qt.CrossCursor)

    # ----- colours -----
    def rgb(self, layer):
        if layer in self.doc.layer_colors:
            return ACI_RGB.get(int(self.doc.layer_colors[layer]), (230, 230, 230))
        return LAYER_RGB.get(layer, (230, 230, 230))

    # ----- drawing -----
    def update_scene_rect(self):
        ex = self.doc.extents()
        if not ex:
            self.sc.setSceneRect(-1000, -1000, 2000, 2000)
            return
        x0, y0, x1, y1 = ex
        s = max(x1 - x0, y1 - y0, 10.0) * 20
        self.sc.setSceneRect(x0 - s, y0 - s, (x1 - x0) + 2 * s, (y1 - y0) + 2 * s)

    def redraw(self):
        self.sc.clear()
        self._temp = []
        self._rubber = None
        self.update_scene_rect()
        selected = {id(e) for e in self.doc.selection}
        for e in self.doc.visible_entities():
            is_sel = id(e) in selected
            rgb = SEL_RGB if is_sel else self.rgb(e["layer"])
            if e["kind"] == "text":
                self._text(e["p"], e["text"], rgb, rot=e.get("rot", 0.0), center=e.get("center", False))
                continue
            pts, closed = C.ent_points(e)
            if not pts:
                continue
            path = QPainterPath()
            path.moveTo(*pts[0])
            for p in pts[1:]:
                path.lineTo(*p)
            if closed:
                path.closeSubpath()
            it = QGraphicsPathItem(path)
            width = 2 if e["layer"] in ("CONTOUR_MAJOR", "ENZ_MAJOR") else 0
            pen = _pen(rgb, width, dash=is_sel)
            if not is_sel and e.get("lt") in LT_STYLE:
                pen.setStyle(LT_STYLE[e["lt"]])
            it.setPen(pen)
            self.sc.addItem(it)
            if is_sel:
                self._grips(e, pts, closed)
        for p in self.doc.points:
            dot = QGraphicsEllipseItem(-3, -3, 6, 6)
            dot.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            dot.setPen(_pen(LAYER_RGB["POINTS"]))
            dot.setPos(p["x"], p["y"])
            self.sc.addItem(dot)
            if self.show_pno:
                self._text((p["x"], p["y"]), str(p["no"]), (255, 255, 255), dx=6, dy=-14)
            if self.show_z and p["z"]:
                self._text((p["x"], p["y"]), f"{p['z']:.2f}", (150, 150, 150), dx=6, dy=2)

    def _grips(self, e, pts, closed):
        """AutoCAD-style blue grip squares on selected objects."""
        spots = []
        if e["kind"] == "poly":
            n = len(e["pts"])
            spots += e["pts"][:300]
            rng = n if closed else n - 1
            for i in range(min(rng, 300)):
                a, b = e["pts"][i], e["pts"][(i + 1) % n]
                spots.append(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
        elif e["kind"] == "circle":
            c, r = e["c"], e["r"]
            spots += [c, (c[0] + r, c[1]), (c[0] - r, c[1]), (c[0], c[1] + r), (c[0], c[1] - r)]
        elif e["kind"] == "arc":
            spots += [e["c"], pts[0], pts[-1], pts[len(pts) // 2]]
        for sp in spots:
            g = QGraphicsRectItem(-3, -3, 6, 6)
            g.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            g.setPen(_pen((30, 90, 220)))
            g.setBrush(QBrush(QColor(60, 130, 255)))
            g.setPos(sp[0], sp[1])
            self.sc.addItem(g)

    def _text(self, pos, text, rgb, dx=4, dy=-12, rot=0.0, center=False):
        t = QGraphicsSimpleTextItem(text)
        t.setBrush(QBrush(QColor(*rgb)))
        t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        t.setPos(pos[0], pos[1])
        if center:
            br = t.boundingRect()
            dx, dy = -br.width() / 2, -br.height() / 2
        tr = QTransform()
        if rot:
            tr.rotate(-math.degrees(rot))
        tr.translate(dx, dy)
        t.setTransform(tr)
        self.sc.addItem(t)

    def set_temp(self, pts, cursor=None):
        seq = list(pts) + ([cursor] if cursor else [])
        self.set_temp_multi([seq] if len(seq) >= 2 else [])

    def set_temp_multi(self, polylines):
        for it in self._temp:
            self.sc.removeItem(it)
        self._temp = []
        for seq in polylines:
            if len(seq) < 2:
                continue
            path = QPainterPath()
            path.moveTo(*seq[0])
            for p in seq[1:]:
                path.lineTo(*p)
            it = QGraphicsPathItem(path)
            it.setPen(_pen((255, 255, 0), 0, dash=True))
            self.sc.addItem(it)
            self._temp.append(it)

    def zoom_extents(self):
        ex = self.doc.extents()
        if not ex:
            return
        x0, y0, x1, y1 = ex
        pad = max(x1 - x0, y1 - y0, 1.0) * 0.08
        self.fitInView(QRectF(x0 - pad, y0 - pad, x1 - x0 + 2 * pad, y1 - y0 + 2 * pad), Qt.KeepAspectRatio)

    def push_view(self):
        c = self.mapToScene(self.viewport().rect().center())
        self._views = getattr(self, "_views", [])
        self._views.append((QTransform(self.transform()), (c.x(), c.y())))
        del self._views[:-20]

    def zoom_previous(self):
        views = getattr(self, "_views", [])
        if not views:
            return False
        t, c = views.pop()
        self.setTransform(t)
        self.centerOn(c[0], c[1])
        return True

    def zoom_factor(self, f):
        self.push_view()
        self.scale(f, f)

    def zoom_center(self, x, y, height):
        self.push_view()
        h = max(abs(height), 1e-6)
        self.fitInView(QRectF(x - h * 1.5, y - h / 2, h * 3, h), Qt.KeepAspectRatio)

    def zoom_window(self, x0, y0, x1, y1):
        w, h = max(abs(x1 - x0), 1e-6), max(abs(y1 - y0), 1e-6)
        self.fitInView(QRectF(min(x0, x1), min(y0, y1), w, h), Qt.KeepAspectRatio)

    def pixel_size(self):
        return 1.0 / max(abs(self.transform().m11()), 1e-12)

    # ----- interaction -----
    def snap(self, sp):
        """Snap scene point: survey points first, then object snap. Sets self.last_snapped."""
        tol = 12.0 * self.pixel_size()
        self.last_snapped = False
        best, bd = None, tol
        for p in self.doc.points:
            d = ((p["x"] - sp.x()) ** 2 + (p["y"] - sp.y()) ** 2) ** 0.5
            if d < bd:
                best, bd = (p["x"], p["y"]), d
        if best:
            self.last_snapped = True
            return best
        if self.osnap:
            r = C.snap(self.doc.visible_entities(), [], (sp.x(), sp.y()), tol)
            if r:
                self.last_snapped = True
                return r[0]
        return (sp.x(), sp.y())

    def wheelEvent(self, ev):
        f = 1.2 if ev.angleDelta().y() > 0 else 1 / 1.2
        self.scale(f, f)

    def _press(self, ev):
        """Immediate pick (used by double-click)."""
        self.last_shift = bool(ev.modifiers() & Qt.ShiftModifier)
        x, y = self.snap(self.mapToScene(ev.position().toPoint()))
        self.picked.emit(x, y)

    def mousePressEvent(self, ev):
        self.setFocus()
        if ev.button() == Qt.MiddleButton:
            self._pan = ev.position()
            self.setCursor(Qt.ClosedHandCursor)
            return
        if ev.button() == Qt.LeftButton:
            self.last_shift = bool(ev.modifiers() & Qt.ShiftModifier)
            self._press_pos = ev.position()
            self._press_scene = self.mapToScene(ev.position().toPoint())
            self._press_snap = self.snap(self._press_scene)
            self._dragging = False
            return
        if ev.button() == Qt.RightButton:
            self.finished.emit()
            return
        super().mousePressEvent(ev)

    def mouseDoubleClickEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._press(ev)

    def _update_rubber(self, cur_scene):
        x0, y0 = self._press_scene.x(), self._press_scene.y()
        x1, y1 = cur_scene.x(), cur_scene.y()
        crossing = x1 < x0
        if self._rubber is None:
            self._rubber = QGraphicsRectItem()
            self.sc.addItem(self._rubber)
        self._rubber.setRect(QRectF(min(x0, x1), min(y0, y1), abs(x1 - x0), abs(y1 - y0)))
        if crossing:
            self._rubber.setPen(_pen((60, 220, 100), 0, dash=True))
            self._rubber.setBrush(QBrush(QColor(60, 200, 90, 45)))
        else:
            self._rubber.setPen(_pen((90, 150, 255), 0))
            self._rubber.setBrush(QBrush(QColor(80, 140, 255, 45)))

    def mouseMoveEvent(self, ev):
        if self._pan is not None:
            d = ev.position() - self._pan
            self._pan = ev.position()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - int(d.x()))
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - int(d.y()))
            return
        if self._press_pos is not None and (ev.buttons() & Qt.LeftButton):
            d = ev.position() - self._press_pos
            if self._dragging or abs(d.x()) + abs(d.y()) > 6:
                self._dragging = True
                self._update_rubber(self.mapToScene(ev.position().toPoint()))
                return
        sp = self.snap(self.mapToScene(ev.position().toPoint()))
        self.last_mouse = sp
        self.mouse_moved.emit(*sp)
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.MiddleButton:
            self._pan = None
            self.setCursor(Qt.CrossCursor)
        elif ev.button() == Qt.LeftButton and self._press_pos is not None:
            cur = self.mapToScene(ev.position().toPoint())
            if self._dragging:
                x0, y0 = self._press_scene.x(), self._press_scene.y()
                x1, y1 = cur.x(), cur.y()
                if self._rubber is not None:
                    self.sc.removeItem(self._rubber)
                    self._rubber = None
                self._press_pos = None
                self._dragging = False
                self.box_selected.emit(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1), x1 < x0)
                return
            self._press_pos = None
            self.picked.emit(*self._press_snap)
            return
        super().mouseReleaseEvent(ev)

    def keyPressEvent(self, ev):
        k = ev.key()
        if k == Qt.Key_Escape:
            self.escaped.emit()
            return
        if k in (Qt.Key_Return, Qt.Key_Enter):
            self.enter_pressed.emit()
            return
        if k == Qt.Key_F8:
            self.hotkey.emit("ORTHO")
            return
        if k == Qt.Key_F3:
            self.hotkey.emit("OSNAP")
            return
        if k == Qt.Key_Delete:
            self.hotkey.emit("DEL")
            return
        txt = ev.text()
        if txt and txt.isprintable() and not (ev.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            self.typed.emit(txt)
            return
        super().keyPressEvent(ev)
