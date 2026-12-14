# DRAWCAD PRO

2D drafting + FMB land survey + road + construction desktop app (Python / PySide6).

## Run from source
    pip install -r requirements.txt
    python app.py
## Test (no GUI needed)
    python tests/test_core.py
## Build the Windows exe
    python build_exe.py      (or build_windows.bat)   ->  dist/DRAWCADPRO/DRAWCADPRO.exe

## Drafting (AutoCAD-style command line + toolbars)
L line, PL polyline, REC rectangle, C circle, A arc, POL polygon, T text, DIM dimension,
E erase, M move, CO copy, RO rotate, SC scale, MI mirror, O offset, TR trim, EX extend, F fillet, X explode,
U undo, REDO, Z zoom, LA layer, DI distance, AA area, ID point, F8 ortho, F3 object snap, ALL select all.
Object snap: end, middle, centre, quadrant, intersection, survey points. Points can be typed: x,y  @dx,dy  @dist<angle.

## Survey
- FMB ladder table (ROW, L1, L2, C, R1, R2) with any number of chains, or load CSV / Excel; mirror / flip / boundary / sub-division
- Area labels cent / sqm / acre (A1, A2, A3), auto dimension m + ft (AD), AVG/MIN/MAX (AV)
- Equal-plot sub-division (SD), ENZ contours + band areas, EQCALC earthwork grid
- Traverse + Bowditch, contours, TIN, road cut/fill, profile, cross-sections, stake-out, DXF import/export

## v5 additions
- AutoCAD-style menu bar (File, Edit, View, Insert, Format, Tools, Draw, Dimension, Modify, Survey, Help)
- Select like AutoCAD: click, drag window (blue) / crossing (green), Shift = remove, grips on selected objects;
  at a Select objects prompt: ALL, P, L, W, C, R, A.  Enter and Space both = Enter.
- Save = DWG (through the free ODA File Converter, installed once); DXF and .dcp also available. Open reads DWG/DXF.
- FMB draw 2 (FMBD): direction of each chain by angle or click, reading-order ladder table / CSV / Excel
- Contours: every contour gets a level label; EQCALC: TIN or IDW ground levels, concave boundaries, area check

## v6 additions
- Survey Utilities menu: ~140 eSurvey-style short commands (polyline, text, measure, area, divide, interpolate, layers,
  linetypes, units, zoom, convert, UTM / lat-long, KML, CSV). The full reference list with status is in
  eSurvey_commands_vs_DrawCAD_PRO.xlsx (Done / Partial / Planned) and in avmkcad/core/es_catalog.py.
- Layers: on / off, freeze, lock (saved in the project and in DXF / DWG), linetypes (centre, dashed, dashdot, hidden)
- Zoom previous / window / centre / scale, display precision UN0-UN4
