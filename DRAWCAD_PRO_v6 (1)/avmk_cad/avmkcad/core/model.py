"""Document model + file I/O (points CSV, project JSON, DXF)."""
import csv
import json
import math
import os
import re

from avmkcad.core import cadgeom as _cad


class Document:
    def __init__(self):
        self.points = []      # dict(no, x, y, z, code)
        self.entities = []    # dict(kind='poly'|'text', layer, ...)
        self.tin = None
        self.path = None
        self.layer_colors = {}   # user layers: name -> AutoCAD colour index (1-7)
        self.layer_state = {}    # name -> {"off": bool, "frozen": bool, "locked": bool}
        self.selection = []      # selected entity dicts (by identity)

    # ---- points ----
    def next_no(self):
        nums = [p["no"] for p in self.points if isinstance(p["no"], int)]
        return (max(nums) + 1) if nums else 1

    def add_point(self, x, y, z=0.0, code="", no=None):
        p = {"no": no if no is not None else self.next_no(), "x": x, "y": y, "z": z, "code": code}
        self.points.append(p)
        self.tin = None
        return p

    def find_point(self, no):
        for p in self.points:
            if str(p["no"]) == str(no):
                return p
        return None

    def add_poly(self, pts, layer="BOUNDARY", closed=False, z=None):
        e = {"kind": "poly", "pts": [tuple(p) for p in pts], "layer": layer, "closed": closed}
        if z is not None:
            e["z"] = z
        self.entities.append(e)
        return e

    def add_text(self, p, text, layer="TEXT", h=None, rot=0.0, center=False):
        e = {"kind": "text", "p": tuple(p), "text": text, "layer": layer, "h": h or self.text_height()}
        if rot:
            e["rot"] = rot
        if center:
            e["center"] = True
        self.entities.append(e)
        return e

    def add_circle(self, c, r, layer="0"):
        e = {"kind": "circle", "c": tuple(c), "r": r, "layer": layer}
        self.entities.append(e)
        return e

    def add_arc(self, c, r, a0, a1, layer="0"):
        e = {"kind": "arc", "c": tuple(c), "r": r, "a0": a0, "a1": a1, "layer": layer}
        self.entities.append(e)
        return e

    def layer_flag(self, layer, key):
        return bool(self.layer_state.get(layer, {}).get(key, False))

    def set_layer_flag(self, layer, key, value):
        st = self.layer_state.setdefault(layer, {"off": False, "frozen": False, "locked": False})
        st[key] = bool(value)

    def visible_entities(self):
        if not self.layer_state:
            return self.entities
        return [e for e in self.entities if not (self.layer_flag(e["layer"], "off") or self.layer_flag(e["layer"], "frozen"))]

    def selectable_entities(self):
        if not self.layer_state:
            return self.entities
        return [e for e in self.visible_entities() if not self.layer_flag(e["layer"], "locked")]

    def layer_names(self):
        names = {"0"}
        names.update(e["layer"] for e in self.entities)
        names.update(self.layer_colors)
        names.update(self.layer_state)
        return sorted(names)

    def remove_layers(self, prefixes):
        self.entities = [e for e in self.entities if not any(e["layer"].startswith(x) for x in prefixes)]

    def remove_fmb_points(self):
        self.points = [p for p in self.points if p.get("code") != "FMB"]
        self.tin = None

    def extents(self):
        xs, ys = [], []
        for p in self.points:
            xs.append(p["x"]); ys.append(p["y"])
        for e in self.entities:
            if e["kind"] == "poly":
                for x, y in e["pts"]:
                    xs.append(x); ys.append(y)
            elif e["kind"] in ("circle", "arc"):
                x0, y0, x1, y1 = _cad.bbox(e)
                xs += [x0, x1]; ys += [y0, y1]
            else:
                xs.append(e["p"][0]); ys.append(e["p"][1])
        if not xs:
            return None
        return min(xs), min(ys), max(xs), max(ys)

    def text_height(self):
        ex = self.extents()
        if not ex:
            return 1.0
        return max(max(ex[2] - ex[0], ex[3] - ex[1]) / 150.0, 0.05)

    def clear(self):
        self.points.clear(); self.entities.clear(); self.tin = None; self.path = None
        self.layer_colors = {}; self.layer_state = {}; self.selection = []

    def tin_points(self):
        return [(p["x"], p["y"], p["z"]) for p in self.points if p.get("code") != "FMB"]

    # ---- project file ----
    def save(self, path):
        data = {"version": 3, "points": self.points, "layer_colors": self.layer_colors, "layer_state": self.layer_state,
                "entities": [_ent_json(e) for e in self.entities]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1)
        self.path = path

    def load(self, path):
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        self.clear()
        self.points = data["points"]
        self.layer_colors = data.get("layer_colors", {})
        self.layer_state = data.get("layer_state", {})
        for e in data["entities"]:
            self.entities.append(_ent_py(e))
        self.path = path


def _ent_json(e):
    d = dict(e)
    for k in ("pts",):
        if k in d:
            d[k] = [list(q) for q in d[k]]
    for k in ("p", "c"):
        if k in d:
            d[k] = list(d[k])
    return d


def _ent_py(e):
    if "pts" in e:
        e["pts"] = [tuple(q) for q in e["pts"]]
    for k in ("p", "c"):
        if k in e:
            e[k] = tuple(e[k])
    return e


# ---------------- points CSV / TXT ----------------
def _num(s):
    try:
        return float(s)
    except ValueError:
        return None


def read_points(path):
    """Accepts: P,E,N,Z[,Code]  |  E,N,Z  |  E,N   (comma/space/tab/semicolon separated)."""
    out = []
    with open(path, encoding="utf-8-sig", errors="ignore") as f:
        for i, line in enumerate(f, 1):
            line = line.strip()
            if not line or line.startswith(("#", "//")):
                continue
            parts = [t for t in re.split(r"[,;\t ]+", line) if t != ""]
            nums = [_num(t) for t in parts]
            if all(v is None for v in nums[:3]):
                continue  # header
            if len(parts) >= 4 and nums[1] is not None and nums[2] is not None:
                no = int(nums[0]) if nums[0] is not None and nums[0] == int(nums[0]) else parts[0]
                z = nums[3] if nums[3] is not None else 0.0
                code = " ".join(parts[4:])
                out.append({"no": no, "x": nums[1], "y": nums[2], "z": z, "code": code})
            elif len(parts) >= 2 and nums[0] is not None and nums[1] is not None:
                z = nums[2] if len(nums) > 2 and nums[2] is not None else 0.0
                out.append({"no": None, "x": nums[0], "y": nums[1], "z": z, "code": ""})
    return out


def write_points(path, points):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["P", "E", "N", "Z", "Code"])
        for p in points:
            w.writerow([p["no"], f"{p['x']:.3f}", f"{p['y']:.3f}", f"{p['z']:.3f}", p["code"]])


# ---------------- DXF ----------------
LAYER_COLORS = {"POINTS": 2, "PNO": 7, "PZ": 8, "BOUNDARY": 3, "DIM": 4, "TEXT": 7, "CONTOUR": 6,
                "CONTOUR_MAJOR": 1, "ALIGNMENT": 5, "ROAD": 5, "SECTION": 8, "PLOT": 40,
                "FMB_CHAIN": 1, "FMB_OFFSET": 8, "FMB_BOUNDARY": 7, "FMB_SUBDIV": 5, "FMB_TEXT": 1,
                "DIM_AUTO": 30, "ENZ_MAJOR": 1, "ENZ_MINOR": 3, "ENZ_CUSTOM": 6, "ENZ_SPOT": 2,
                "ENZ_LABEL": 2, "EQ_GRID": 8, "EQ_TEXT": 2, "AREA": 6, "SUBDIV": 3,
                "FMB-CHAIN": 4, "FMB-OFFSET": 3, "FMB-STN": 2, "FMB-TEXT": 7, "FMB-PTNO": 6, "FMB-BOUNDARY": 1}


def export_dxf(doc, path):
    import ezdxf
    d = ezdxf.new("R2010", setup=True)
    msp = d.modelspace()
    for name, col in LAYER_COLORS.items():
        d.layers.add(name, color=col)
    for name, col in doc.layer_colors.items():
        if name not in d.layers:
            d.layers.add(name, color=int(col))
    for name in doc.layer_state:
        if name not in d.layers:
            d.layers.add(name)
    h = doc.text_height()
    for p in doc.points:
        msp.add_point((p["x"], p["y"], p["z"]), dxfattribs={"layer": "POINTS"})
        msp.add_text(str(p["no"]), dxfattribs={"layer": "PNO", "height": h, "insert": (p["x"] + h, p["y"] + h)})
        if p["z"]:
            msp.add_text(f"{p['z']:.2f}", dxfattribs={"layer": "PZ", "height": h * 0.8,
                                                      "insert": (p["x"] + h, p["y"] - h * 1.5)})
    from ezdxf.enums import TextEntityAlignment
    for name, st in doc.layer_state.items():
        try:
            lay = d.layers.get(name)
            if st.get("off"):
                lay.off()
            if st.get("frozen"):
                lay.freeze()
            if st.get("locked"):
                lay.lock()
        except Exception:
            pass
    for e in doc.entities:
        layer = e["layer"]
        if layer not in d.layers:
            d.layers.add(layer)
        if e["kind"] == "poly":
            attrs = {"layer": layer}
            if e.get("z") is not None:
                attrs["elevation"] = e["z"]
            if e.get("lt"):
                attrs["linetype"] = e["lt"]
            msp.add_lwpolyline(e["pts"], close=e.get("closed", False), dxfattribs=attrs)
        elif e["kind"] == "circle":
            msp.add_circle(e["c"], e["r"], dxfattribs={"layer": layer, **({"linetype": e["lt"]} if e.get("lt") else {})})
        elif e["kind"] == "arc":
            msp.add_arc(e["c"], e["r"], e["a0"], e["a1"], dxfattribs={"layer": layer, **({"linetype": e["lt"]} if e.get("lt") else {})})
        else:
            attrs = {"layer": layer, "height": e.get("h", h)}
            if e.get("rot"):
                attrs["rotation"] = math.degrees(e["rot"])
            t = msp.add_text(e["text"], dxfattribs=attrs)
            if e.get("center"):
                t.set_placement(e["p"], align=TextEntityAlignment.MIDDLE_CENTER)
            else:
                t.set_placement(e["p"])
    d.saveas(path)


def import_dxf(doc, path):
    import ezdxf
    return import_dxf_doc(doc, ezdxf.readfile(path))


def import_dxf_doc(doc, dxfdoc):
    """Add the drawing entities of an ezdxf document. Returns the number of entities imported."""
    count = [0]

    def add(e, depth=0):
        t = e.dxftype()
        lay = e.dxf.layer if e.dxf.hasattr("layer") else "0"
        try:
            if t == "LINE":
                doc.add_poly([(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)], lay)
            elif t == "LWPOLYLINE":
                pts = e.get_points("xyb")
                if any(abs(p[2]) > 1e-9 for p in pts):          # arcs inside the polyline
                    for v in e.virtual_entities():
                        add(v, depth + 1)
                    return
                doc.add_poly([(p[0], p[1]) for p in pts], lay, bool(e.closed))
            elif t == "POLYLINE":
                doc.add_poly([(v.dxf.location.x, v.dxf.location.y) for v in e.vertices], lay, bool(e.is_closed))
            elif t == "CIRCLE":
                doc.add_circle((e.dxf.center.x, e.dxf.center.y), e.dxf.radius, lay)
            elif t == "ARC":
                doc.add_arc((e.dxf.center.x, e.dxf.center.y), e.dxf.radius, e.dxf.start_angle, e.dxf.end_angle, lay)
            elif t == "POINT":
                doc.add_point(e.dxf.location.x, e.dxf.location.y, e.dxf.location.z)
            elif t == "TEXT":
                rot = math.radians(e.dxf.rotation) if e.dxf.hasattr("rotation") else 0.0
                doc.add_text((e.dxf.insert.x, e.dxf.insert.y), e.dxf.text, lay,
                             h=e.dxf.height if e.dxf.hasattr("height") else None, rot=rot)
            elif t == "MTEXT":
                doc.add_text((e.dxf.insert.x, e.dxf.insert.y), e.plain_text().replace("\n", " "), lay,
                             h=e.dxf.char_height if e.dxf.hasattr("char_height") else None)
            elif t in ("ELLIPSE", "SPLINE"):
                pts = [(p[0], p[1]) for p in e.flattening(max(doc.text_height() / 5, 0.01))]
                doc.add_poly(pts, lay, False)
            elif t in ("INSERT", "DIMENSION", "HATCH") and depth < 4:
                if t == "HATCH":
                    return
                for v in e.virtual_entities():
                    add(v, depth + 1)
                return
            else:
                return
            count[0] += 1
        except Exception:
            return

    for e in dxfdoc.modelspace():
        add(e)
    return count[0]
