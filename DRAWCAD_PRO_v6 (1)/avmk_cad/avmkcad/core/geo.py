"""WGS84 UTM <-> latitude / longitude and a small KML reader / writer."""
import math
import re
import xml.etree.ElementTree as ET

A = 6378137.0
F = 1 / 298.257223563
E2 = F * (2 - F)
EP2 = E2 / (1 - E2)
K0 = 0.9996


def zone_for(lon):
    return int((lon + 180) // 6) + 1


def _meridian(lat):
    e4, e6 = E2 ** 2, E2 ** 3
    return A * ((1 - E2 / 4 - 3 * e4 / 64 - 5 * e6 / 256) * lat - (3 * E2 / 8 + 3 * e4 / 32 + 45 * e6 / 1024) * math.sin(2 * lat)
                + (15 * e4 / 256 + 45 * e6 / 1024) * math.sin(4 * lat) - (35 * e6 / 3072) * math.sin(6 * lat))


def latlon_to_utm(lat, lon, zone=None, north=None):
    zone = zone or zone_for(lon)
    north = (lat >= 0) if north is None else north
    phi, lam = math.radians(lat), math.radians(lon)
    lam0 = math.radians((zone - 1) * 6 - 180 + 3)
    N = A / math.sqrt(1 - E2 * math.sin(phi) ** 2)
    T, C, Aa = math.tan(phi) ** 2, EP2 * math.cos(phi) ** 2, (lam - lam0) * math.cos(phi)
    M = _meridian(phi)
    x = K0 * N * (Aa + (1 - T + C) * Aa ** 3 / 6 + (5 - 18 * T + T * T + 72 * C - 58 * EP2) * Aa ** 5 / 120) + 500000.0
    y = K0 * (M + N * math.tan(phi) * (Aa ** 2 / 2 + (5 - T + 9 * C + 4 * C * C) * Aa ** 4 / 24
                                       + (61 - 58 * T + T * T + 600 * C - 330 * EP2) * Aa ** 6 / 720))
    return x, (y if north else y + 1e7), zone


def utm_to_latlon(x, y, zone, north=True):
    x -= 500000.0
    if not north:
        y -= 1e7
    M = y / K0
    mu = M / (A * (1 - E2 / 4 - 3 * E2 ** 2 / 64 - 5 * E2 ** 3 / 256))
    e1 = (1 - math.sqrt(1 - E2)) / (1 + math.sqrt(1 - E2))
    p1 = (mu + (3 * e1 / 2 - 27 * e1 ** 3 / 32) * math.sin(2 * mu) + (21 * e1 ** 2 / 16 - 55 * e1 ** 4 / 32) * math.sin(4 * mu)
          + (151 * e1 ** 3 / 96) * math.sin(6 * mu) + (1097 * e1 ** 4 / 512) * math.sin(8 * mu))
    C1, T1 = EP2 * math.cos(p1) ** 2, math.tan(p1) ** 2
    N1 = A / math.sqrt(1 - E2 * math.sin(p1) ** 2)
    R1 = A * (1 - E2) / (1 - E2 * math.sin(p1) ** 2) ** 1.5
    D = x / (N1 * K0)
    lat = p1 - (N1 * math.tan(p1) / R1) * (D ** 2 / 2 - (5 + 3 * T1 + 10 * C1 - 4 * C1 ** 2 - 9 * EP2) * D ** 4 / 24
                                           + (61 + 90 * T1 + 298 * C1 + 45 * T1 ** 2 - 252 * EP2 - 3 * C1 ** 2) * D ** 6 / 720)
    lon = ((zone - 1) * 6 - 180 + 3) + math.degrees((D - (1 + 2 * T1 + C1) * D ** 3 / 6
                                                    + (5 - 2 * C1 + 28 * T1 - 3 * C1 ** 2 + 8 * EP2 + 24 * T1 ** 2) * D ** 5 / 120) / math.cos(p1))
    return math.degrees(lat), lon


def dms(deg, lat=True):
    h = ("N" if deg >= 0 else "S") if lat else ("E" if deg >= 0 else "W")
    d = abs(deg)
    m = (d - int(d)) * 60
    return f"{int(d)}\u00b0{int(m):02d}'{(m - int(m)) * 60:05.2f}\"{h}"


# ---------------------------------------------------------------- KML
def kml_write(path, features, name="DrawCAD PRO"):
    """features = [(kind, name, [(lon, lat)...], closed)] kind: point / line"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{name}</name>"]
    for kind, nm, coords, closed in features:
        c = " ".join(f"{lo:.8f},{la:.8f},0" for lo, la in coords)
        nm = (nm or "").replace("&", "&amp;").replace("<", "&lt;")
        if kind == "point":
            out.append(f"<Placemark><name>{nm}</name><Point><coordinates>{c}</coordinates></Point></Placemark>")
        elif closed:
            out.append(f"<Placemark><name>{nm}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>{c} "
                       f"{coords[0][0]:.8f},{coords[0][1]:.8f},0</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>")
        else:
            out.append(f"<Placemark><name>{nm}</name><LineString><coordinates>{c}</coordinates></LineString></Placemark>")
    out.append("</Document></kml>")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def kml_read(path):
    """-> [(kind, name, [(lon, lat)...], closed)]"""
    root = ET.parse(path).getroot()
    strip = lambda t: t.split("}")[-1]
    feats = []
    for pm in root.iter():
        if strip(pm.tag) != "Placemark":
            continue
        name = ""
        for ch in pm:
            if strip(ch.tag) == "name":
                name = (ch.text or "").strip()
        for el in pm.iter():
            t = strip(el.tag)
            if t in ("Point", "LineString", "LinearRing"):
                co = next((c for c in el.iter() if strip(c.tag) == "coordinates"), None)
                if co is None or not co.text:
                    continue
                pts = [tuple(float(v) for v in tok.split(",")[:2]) for tok in re.split(r"\s+", co.text.strip()) if tok]
                if t == "Point":
                    feats.append(("point", name, pts[:1], False))
                elif t == "LinearRing":
                    feats.append(("line", name, pts[:-1] if len(pts) > 1 and pts[0] == pts[-1] else pts, True))
                else:
                    feats.append(("line", name, pts, False))
    return feats
