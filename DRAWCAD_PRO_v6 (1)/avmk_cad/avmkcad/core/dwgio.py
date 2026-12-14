"""DWG support through the free ODA File Converter (DXF <-> DWG).
DrawCAD PRO writes DXF itself; the converter turns it into a real .dwg that AutoCAD opens."""
import glob
import json
import os
import shutil
import subprocess
import sys
import tempfile

SETTINGS = os.path.join(os.path.expanduser("~"), ".drawcadpro.json")
DWG_VERSIONS = {"R2018": "ACAD2018", "R2013": "ACAD2013", "R2010": "ACAD2010", "R2007": "ACAD2007", "R2004": "ACAD2004"}


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(d):
    try:
        with open(SETTINGS, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
    except Exception:
        pass


def find_converter():
    """Path of ODAFileConverter(.exe) or None."""
    p = load_settings().get("oda_path")
    if p and os.path.isfile(p):
        return p
    for name in ("ODAFileConverter", "ODAFileConverter.exe"):
        w = shutil.which(name)
        if w:
            return w
    pats = []
    if sys.platform.startswith("win"):
        for base in (os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
            pats += [os.path.join(base, "ODA", "ODAFileConverter*", "ODAFileConverter.exe"),
                     os.path.join(base, "ODA", "*", "ODAFileConverter.exe")]
    else:
        pats += ["/usr/bin/ODAFileConverter*", "/opt/ODAFileConverter*/ODAFileConverter*"]
    for pat in pats:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    return None


def set_converter(path):
    d = load_settings()
    d["oda_path"] = path
    save_settings(d)


def _run(exe, src_dir, out_dir, version, out_type, filt):
    cmd = [exe, src_dir, out_dir, version, out_type, "0", "1", filt]
    flags = 0x08000000 if sys.platform.startswith("win") else 0  # no console window
    subprocess.run(cmd, check=True, timeout=180, creationflags=flags,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def dxf_to_dwg(dxf_path, dwg_path, version="R2018", exe=None):
    exe = exe or find_converter()
    if not exe:
        raise FileNotFoundError("ODA File Converter not found")
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
        base = os.path.splitext(os.path.basename(dxf_path))[0] + ".dxf"
        shutil.copyfile(dxf_path, os.path.join(src, base))
        _run(exe, src, out, DWG_VERSIONS.get(version, "ACAD2018"), "DWG", "*.DXF")
        made = os.path.join(out, os.path.splitext(base)[0] + ".dwg")
        if not os.path.isfile(made):
            raise RuntimeError("ODA File Converter did not create the DWG file")
        shutil.copyfile(made, dwg_path)


def dwg_to_dxf(dwg_path, dxf_path, exe=None):
    exe = exe or find_converter()
    if not exe:
        raise FileNotFoundError("ODA File Converter not found")
    with tempfile.TemporaryDirectory() as src, tempfile.TemporaryDirectory() as out:
        base = os.path.splitext(os.path.basename(dwg_path))[0] + ".dwg"
        shutil.copyfile(dwg_path, os.path.join(src, base))
        _run(exe, src, out, "ACAD2018", "DXF", "*.DWG")
        made = os.path.join(out, os.path.splitext(base)[0] + ".dxf")
        if not os.path.isfile(made):
            raise RuntimeError("ODA File Converter did not create the DXF file")
        shutil.copyfile(made, dxf_path)


def save_dwg(export_dxf_fn, dwg_path, version="R2018", exe=None):
    """export_dxf_fn(path) must write a DXF. Raises FileNotFoundError when the converter is missing."""
    exe = exe or find_converter()
    if not exe:
        raise FileNotFoundError("ODA File Converter not found")
    with tempfile.TemporaryDirectory() as tmp:
        dxf = os.path.join(tmp, os.path.splitext(os.path.basename(dwg_path))[0] + ".dxf")
        export_dxf_fn(dxf)
        dxf_to_dwg(dxf, dwg_path, version, exe)


def open_dwg_as_dxf(dwg_path, exe=None):
    """Convert a DWG to a temporary DXF and return its path (caller deletes the folder via shutil.rmtree)."""
    tmp = tempfile.mkdtemp(prefix="drawcad_")
    dxf = os.path.join(tmp, os.path.splitext(os.path.basename(dwg_path))[0] + ".dxf")
    dwg_to_dxf(dwg_path, dxf, exe)
    return dxf
