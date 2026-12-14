import sys, math, types
import os; sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
from avmkcad.core import model as M, cadgeom as C
from avmkcad.ui.cad_commands import CadCommands
from avmkcad.ui.es_commands import ESCommands
from avmkcad.core import geometry as G

class FakeCanvas:
    tool_active=False; osnap=True; last_snapped=False; last_shift=False; last_mouse=(0.0,0.0)
    def pixel_size(self): return 0.05
    def set_temp_multi(self,p): self.temp=p
    def zoom_extents(self): self.zoomed=True
    def push_view(self): pass
    def zoom_previous(self): self.zoomed_prev=True; return True
    def zoom_factor(self,f): self.zoom_f=f
    def zoom_center(self,*a): self.zoom_c=a
    def zoom_window(self,*a): self.zoomw=a
class SB:
    def showMessage(self,m): pass
    def clearMessage(self): pass
class Lbl:
    def setText(self,t): self.t=t
class Edit:
    def __init__(self): self.t=""
    def text(self): return self.t
    def setText(self,t): self.t=t
    def clear(self): self.t=""
    def setFocus(self): pass
class Host(ESCommands, CadCommands):
    def __init__(self):
        self.doc=M.Document(); self.logs=[]; self.canvas=FakeCanvas(); self.prompt_lbl=Lbl(); self.cmd_edit=Edit()
        self.tool=None; self._sb=SB(); self.errs=[]
        self.cmd_table_extra=None
        # survey stubs for cmd_table
        for n in ("fmb_ladder_table","area_inside_tool","area_bulk_tool","ad_tool","av_tool","sd_dialog","eq_dialog","enz_dialog","open_drawing","new_doc","fmb_draw2","save_drawing"):
            setattr(self,n,lambda: None)
        self.init_cad()
    def statusBar(self): return self._sb
    def log(self,t): self.logs.append(t)
    def refresh(self,z=False): pass
    def err(self,e): self.errs.append(e); raise e
    def _safe(self,fn): fn()
    def end_tool(self): self.tool=None
    def update_status(self): pass
def click(h,x,y): h.cmd_pick(x,y) if h.cmd else h.sel_click(x,y)
h=Host()

# LINE: three clicks make two lines, undo within command, Enter ends
h.run_command("L"); click(h,0,0); click(h,10,0); click(h,10,10); h.cmd_enter("")
assert len(h.doc.entities)==2 and h.cmd is None
# typed coordinates + relative + direct distance
h.run_command("LINE"); h.cmd_enter("20,0"); h.cmd_enter("@10,0"); h.cmd_enter("@0,5"); h.cmd_enter("")
assert len(h.doc.entities)==4 and h.doc.entities[-1]["pts"]==[(30.0,0.0),(30.0,5.0)]
# RECTANG, CIRCLE, ARC, POLYGON, PLINE
h.run_command("REC"); click(h,100,100); click(h,110,105)
assert h.doc.entities[-1]["closed"] and len(h.doc.entities[-1]["pts"])==4
h.run_command("C"); click(h,50,50); h.cmd_enter("5"); assert h.doc.entities[-1]["kind"]=="circle" and h.doc.entities[-1]["r"]==5
h.run_command("C"); click(h,60,60); h.cmd_enter("D"); h.cmd_enter("8"); assert h.doc.entities[-1]["r"]==4
h.run_command("ARC"); click(h,10,0+200); click(h,0,210); click(h,-10,200); assert h.doc.entities[-1]["kind"]=="arc"
h.run_command("POL"); h.cmd_enter("6"); click(h,0,300); click(h,10,300); assert len(h.doc.entities[-1]["pts"])==6
h.run_command("PL"); click(h,0,400); click(h,10,400); click(h,10,410); h.cmd_enter("C"); assert h.doc.entities[-1]["closed"]
# TEXT
h.run_command("T"); click(h,5,5); h.cmd_enter("2.5"); h.cmd_enter("0"); h.cmd_enter("Hello 12"); assert h.doc.entities[-1]["text"]=="Hello 12"
n_before=len(h.doc.entities)
# window selection (left->right = inside only) + MOVE
h.doc.selection=[]
h.run_command("M")          # no preselection -> asks for objects
click(h,99,99); click(h,111,106)   # window around the rectangle
assert len(h.doc.selection)==1
h.cmd_enter("")             # finish selection
click(h,100,100); click(h,105,100)  # base, second point
r=[e for e in h.doc.entities if e["kind"]=="poly" and e.get("closed") and len(e["pts"])==4][0]
assert r["pts"][0]==(105.0,100.0), r["pts"]
# COPY with preselection (noun-verb) and two copies
h.doc.selection=[r]
h.run_command("CO"); click(h,0,0); click(h,0,50); click(h,0,100); h.cmd_enter("")
assert len(h.doc.entities)==n_before+2
# ERASE by click selection
cnt=len(h.doc.entities)
h.doc.selection=[]; click(h,50+5,50)   # click on circle edge radius 5 centre (50,50)
assert len(h.doc.selection)==1 and h.doc.selection[0]["kind"]=="circle"
h.run_command("E"); assert len(h.doc.entities)==cnt-1 and h.cmd is None
# UNDO / REDO
h.run_command("U"); assert len(h.doc.entities)==cnt
h.run_command("REDO"); assert len(h.doc.entities)==cnt-1
# OFFSET a line, TRIM, EXTEND
h2=Host()
h2.doc.add_poly([(0,0),(10,0)],"0"); h2.doc.add_poly([(3,-2),(3,2)],"0"); h2.doc.add_poly([(7,-2),(7,2)],"0")
h2.run_command("TR"); click(h2,5,0); assert len([e for e in h2.doc.entities if e["pts"][0][1]==0 and e["pts"][1][1]==0])==2
h2.cmd_enter("")
h3=Host(); h3.doc.add_poly([(0,0),(4,0)],"0"); h3.doc.add_poly([(9,-5),(9,5)],"0")
h3.run_command("EX"); click(h3,3.8,0); assert abs(h3.doc.entities[0]["pts"][1][0]-9)<1e-9; h3.cmd_enter("")
h4=Host(); h4.doc.add_poly([(0,0),(10,0)],"0")
h4.run_command("O"); h4.cmd_enter("2"); click(h4,5,0); click(h4,5,9); assert abs(h4.doc.entities[-1]["pts"][0][1]-2)<1e-9; h4.cmd_enter("")
# FILLET radius 0 and 2, MIRROR, ROTATE, SCALE, EXPLODE, ZOOM, LAYER, DIST
h5=Host(); h5.doc.add_poly([(0,0),(8,0)],"0"); h5.doc.add_poly([(10,2),(10,10)],"0")
h5.run_command("F"); h5.cmd_enter("0"); click(h5,4,0); click(h5,10,6)
assert abs(h5.doc.entities[0]["pts"][1][0]-10)<1e-9 and abs(h5.doc.entities[1]["pts"][0][1])<1e-9
h6=Host(); h6.doc.add_poly([(0,0),(5,0)],"0"); h6.doc.selection=[h6.doc.entities[0]]
h6.run_command("RO"); click(h6,0,0); h6.cmd_enter("90"); assert abs(h6.doc.entities[0]["pts"][1][1]-5)<1e-9
h6.doc.selection=[h6.doc.entities[0]]; h6.run_command("SC"); click(h6,0,0); h6.cmd_enter("2"); assert abs(h6.doc.entities[0]["pts"][1][1]-10)<1e-9
h6.doc.selection=[h6.doc.entities[0]]; h6.run_command("MI"); click(h6,0,0); click(h6,1,0); h6.cmd_enter("N")
assert len(h6.doc.entities)==2 and abs(h6.doc.entities[1]["pts"][1][1]+10)<1e-9
h7=Host(); h7.doc.add_poly([(0,0),(5,0),(5,5)],"0"); h7.doc.selection=list(h7.doc.entities); h7.run_command("X")
assert len(h7.doc.entities)==2
h7.run_command("Z"); h7.cmd_enter("E"); assert h7.canvas.zoomed
h7.run_command("LA"); h7.cmd_enter("ROAD EDGE"); h7.cmd_enter("3"); assert h7.cur_layer=="ROAD EDGE" and h7.doc.layer_colors["ROAD EDGE"]==3
h7.run_command("L"); click(h7,50,50); click(h7,60,50); h7.cmd_enter(""); assert h7.doc.entities[-1]["layer"]=="ROAD EDGE"
h7.run_command("DI"); click(h7,0,0); click(h7,3,4); assert "Distance = 5.0000" in h7.logs[-1]
# ortho: 2nd point forced horizontal
h8=Host(); h8.ortho=True; h8.run_command("L"); click(h8,0,0); click(h8,10,3); assert h8.doc.entities[0]["pts"][1]==(10,0); h8.cmd_enter("")
# unknown command / escape
h8.run_command("XYZ"); assert "Unknown" in h8.logs[-1]
h8.run_command("L"); click(h8,1,1); h8.cancel_cmd(); assert h8.cmd is None

# ---- AutoCAD-style selection ----
class Canvas2(FakeCanvas): pass
hs = Host(); hs.doc.add_poly([(0,0),(10,0)],"0"); hs.doc.add_poly([(0,5),(10,5)],"0"); hs.doc.add_poly([(50,50),(60,50)],"0")
hs.box_select(-1,-1,11,6,False); assert len(hs.doc.selection)==2          # window: objects fully inside
hs.doc.selection=[]; hs.box_select(4,-1,6,6,True); assert len(hs.doc.selection)==2   # crossing touches both lines
hs.doc.selection=[]; hs.box_select(4,-1,6,6,False); assert len(hs.doc.selection)==0  # window must contain whole object
hs.doc.selection=list(hs.doc.entities); hs.canvas.last_shift=True; hs.box_select(-1,-1,11,6,False); hs.canvas.last_shift=False
assert len(hs.doc.selection)==1                                              # shift + window removes
# typed options at a "Select objects" prompt
hs.doc.selection=[]; hs.run_command("E")
hs.cmd_enter("L"); assert len(hs.doc.selection)==1 and hs.doc.selection[0] is hs.doc.entities[-1]
hs.cmd_enter("R"); click(hs,55,50); assert len(hs.doc.selection)==0           # remove mode
hs.cmd_enter("A"); hs.cmd_enter("ALL"); assert len(hs.doc.selection)==3
hs.cmd_enter(""); assert len(hs.doc.entities)==0 and hs.cmd is None            # Enter finishes -> erased
hs.run_command("U"); assert len(hs.doc.entities)==3
# previous selection
hs.doc.selection=[hs.doc.entities[0]]; hs.run_command("M"); click(hs,0,0); click(hs,0,10)   # moves entity 0 up
hs.doc.selection=[]; hs.run_command("CO"); hs.cmd_enter("P"); assert len(hs.doc.selection)==1; hs.cancel_cmd()
# Space = Enter handled by on_typed (finishes the selection); text prompts keep the space
hs.doc.selection=[hs.doc.entities[0]]; hs.run_command("E"); assert hs.cmd is None   # pre-selected -> erased at once
hs3 = Host(); hs3.doc.add_poly([(0,0),(5,0)],"0"); hs3.doc.selection=[hs3.doc.entities[0]]
hs3.run_command("T"); click(hs3,1,1); hs3.cmd_enter("2"); hs3.cmd_enter("0")
hs3.cmd_edit.setText("A B"); hs3.on_typed(" "); assert hs3.cmd_edit.text()=="A B " and hs3.cmd is not None   # space inside text
hs3.cmd_enter("hello world"); assert hs3.doc.entities[-1]["text"]=="hello world"
hs4 = Host(); hs4.run_command("L"); click(hs4,0,0); click(hs4,5,0)
hs4.on_typed(" "); assert hs4.cmd is None and len(hs4.doc.entities)==1         # Space ends LINE like Enter
hs4.on_typed(" "); assert hs4.cmd is not None                                   # Space on empty line repeats LINE
hs4.cancel_cmd()
# FMBD generator: direction typed per chain, junction chains joined end to end
from avmkcad.core import fmb as FMBM
hf = Host()
lines = FMBM.parse_forward([tuple(r[1:6]) for r in FMBM.example_rows_forward()])
hf.start_gen("FMBD", hf.c_fmbd(lines, 1.0, False, True, True))
hf.cmd_enter("")                    # start point <0,0>
hf.cmd_enter("0"); hf.cmd_enter("90"); hf.cmd_enter("")     # A-B east, B-C north, C-D same as previous (north)
assert hf.cmd is None
chain = [e for e in hf.doc.entities if e["layer"]=="FMB-CHAIN"]
assert len(chain)==3 and abs(chain[0]["pts"][1][0]-20.0)<1e-9 and abs(chain[1]["pts"][1][1]-15.8)<1e-9 and abs(chain[2]["pts"][1][1]-(15.8+22.0))<1e-9
assert any(e["layer"]=="FMB-BOUNDARY" and e["kind"]=="poly" for e in hf.doc.entities)
assert sum(1 for e in hf.doc.entities if e["layer"]=="FMB-STN" and e["kind"]=="circle")==4

# ================= eSurvey-style utility commands =================
def T(h,x,y,txt): return h.doc.add_text((x,y),txt,"0",h=1.0)
# RPL reverse polyline
h=Host(); h.doc.add_poly([(0,0),(5,0),(5,5)],"0"); h.doc.selection=[h.doc.entities[0]]; h.run_command("RPL")
assert h.doc.entities[0]["pts"][0]==(5,5)
# PJ joins lines into a closed polyline
h=Host()
for a,b in [((0,0),(4,0)),((4,0),(4,3)),((4,3),(0,0))]: h.doc.add_poly([a,b],"X")
h.doc.selection=list(h.doc.entities); h.run_command("PJ")
assert len(h.doc.entities)==1 and h.doc.entities[0]["closed"] and len(h.doc.entities[0]["pts"])==3 and h.doc.entities[0]["layer"]=="X"
# MCH chainage marks
h=Host(); h.doc.add_poly([(0,0),(100,0)],"0"); h.run_command("MCH"); click(h,50,0); h.cmd_enter("40"); h.cmd_enter("0")
labs=[e["text"] for e in h.doc.entities if e["layer"]=="ES_CHAINAGE" and e["kind"]=="text"]
assert labs==["0+000.00","0+040.00","0+080.00"], labs
# MSE segment lengths / MCD cumulative / BRK break / BCW bearing
h=Host(); h.doc.add_poly([(0,0),(3,0),(3,4)],"0"); h.doc.selection=[h.doc.entities[0]]; h.run_command("MSE")
assert sorted(e["text"] for e in h.doc.entities if e["layer"]=="ES_MEASURE")==["3.00","4.00"]
h.doc.selection=[h.doc.entities[0]]; h.run_command("MCD"); assert "7.00" in [e["text"] for e in h.doc.entities if e["layer"]=="ES_MEASURE"]
h=Host(); h.doc.add_poly([(0,0),(10,0)],"0"); h.run_command("BRK"); click(h,5,0); click(h,4,0)
assert len(h.doc.entities)==2 and h.doc.entities[0]["pts"][-1]==(4.0,0.0)
h=Host(); h.doc.add_poly([(0,0),(0,10)],"0"); h.run_command("BCW"); click(h,0,5); assert h.doc.entities[-1]["text"].startswith("0")
# text tools
h=Host(); T(h,0,0,"12.3456"); h.doc.selection=list(h.doc.entities); h.run_command("T2"); assert h.doc.entities[0]["text"]=="12.35"
h=Host(); T(h,0,0,"10.25"); T(h,5,0,"abc"); h.doc.selection=list(h.doc.entities); h.run_command("ADV"); h.cmd_enter("1.5")
assert [e["text"] for e in h.doc.entities]==["11.75","abc"]
h=Host(); T(h,0,0,"hello world"); h.doc.selection=list(h.doc.entities); h.run_command("CCA"); h.cmd_enter("C"); assert h.doc.entities[0]["text"]=="HELLO WORLD"
h=Host(); T(h,0,0,"A"); T(h,5,0,"B"); h.run_command("ITX"); click(h,0,0); click(h,5,0); assert [e["text"] for e in h.doc.entities]==["B","A"]
h=Host(); h.run_command("SQN"); h.cmd_enter("5"); h.cmd_enter("2"); click(h,0,0); click(h,3,0); h.cmd_enter("")
assert [e["text"] for e in h.doc.entities]==["5","7"]
h=Host(); T(h,0,0,"1"); T(h,5,0,"2"); h.doc.selection=list(h.doc.entities); h.run_command("INR"); h.cmd_enter("10"); h.cmd_enter("5")
assert [e["text"] for e in h.doc.entities]==["10","15"]
h=Host(); T(h,0,0,"100.123"); h.doc.selection=list(h.doc.entities); h.run_command("RND"); assert h.doc.entities[0]["text"]=="100.125"
h=Host(); T(h,0,0,"10"); h.doc.selection=list(h.doc.entities); h.run_command("M2F"); assert h.doc.entities[0]["text"]=="32.808"
h=Host(); T(h,0,0,"2"); h.doc.selection=list(h.doc.entities); h.run_command("CTMT"); assert h.doc.entities[0]["text"]=="40.234"
# statistics
h=Host(); [T(h,i*3,0,v) for i,v in enumerate(["1","2","9"])]; h.doc.selection=list(h.doc.entities); h.run_command("TTL"); assert "12.000" in h.logs[-1]
h.doc.selection=list(h.doc.entities); h.run_command("MAX"); h.cmd_enter("5"); assert len(h.doc.selection)==1 and h.doc.selection[0]["text"]=="9"
# elevate / interpolate
h=Host(); T(h,0,0,"100.5"); T(h,5,0,"abc"); h.doc.selection=list(h.doc.entities); h.run_command("CEP")
assert len(h.doc.points)==1 and h.doc.points[0]["z"]==100.5
h=Host(); T(h,0,0,"100"); T(h,10,0,"102"); h.run_command("ISP"); click(h,0,0); click(h,10,0); click(h,5,0)
assert h.doc.entities[-1]["text"]=="101.000"
h=Host(); T(h,0,0,"100"); T(h,30,0,"103"); h.run_command("ISN"); click(h,0,0); click(h,30,0); h.cmd_enter("2")
assert sorted(e["text"] for e in h.doc.entities if e["layer"]=="ES_INTERP")==["101.000","102.000"]
h=Host(); T(h,0,0,"100"); T(h,10,0,"110"); h.run_command("ISM"); click(h,0,0); click(h,10,0); assert h.doc.entities[-1]["text"]=="105.000"
h=Host(); [h.doc.add_point(x,y,100+0.1*x) for x in range(0,31,10) for y in range(0,31,10)]
h.run_command("CET"); assert sum(1 for e in h.doc.entities if e["layer"]=="ES_ELEV")==16
# area / divide
h=Host(); h.doc.add_poly([(0,0),(10,0),(10,10),(0,10)],"0",True); h.doc.selection=list(h.doc.entities); h.run_command("AMO"); assert "100.000" in h.logs[-1] or "100.0" in h.logs[-2]
h=Host(); h.doc.add_poly([(0,0),(10,0),(10,10),(0,10)],"0",True); h.run_command("DIVN"); click(h,10,5); h.cmd_enter("4"); h.cmd_enter("0")
parts=[e for e in h.doc.entities if e["layer"]=="ES_DIVIDE" and e["kind"]=="poly" and e.get("closed")]
assert len(parts)==4 and all(abs(G.polygon_area(p_["pts"])-25.0)<1e-6 for p_ in parts)
h=Host(); h.doc.add_poly([(0,0),(10,0),(10,10),(0,10)],"0",True); h.run_command("DIVP"); click(h,10,5); h.cmd_enter("30"); h.cmd_enter("90")
pp=sorted(G.polygon_area(e["pts"]) for e in h.doc.entities if e["layer"]=="ES_DIVIDE" and e.get("closed")); assert abs(pp[0]-30)<1e-6 and abs(pp[1]-70)<1e-6
h=Host(); h.doc.add_poly([(0,0),(10,0),(10,10),(0,10)],"0",True); h.doc.selection=list(h.doc.entities); h.run_command("SCEN"); h.cmd_enter("2")
assert abs(G.polygon_area(h.doc.entities[0]["pts"])-400.0)<1e-6
# layers: off / freeze / lock change what is visible / selectable
h=Host(); h.doc.add_poly([(0,0),(1,0)],"A"); h.doc.add_poly([(0,1),(1,1)],"B")
h.run_command("OFN"); h.cmd_enter("A"); assert len(h.doc.visible_entities())==1 and h.doc.visible_entities()[0]["layer"]=="B"
h.run_command("ONN"); assert len(h.doc.visible_entities())==2
h.run_command("LKN"); h.cmd_enter("B"); assert [e["layer"] for e in h.doc.selectable_entities()]==["A"]
h.run_command("ULL"); assert len(h.doc.selectable_entities())==2
h.run_command("FRN"); h.cmd_enter("a*"); assert h.doc.layer_flag("A","frozen"); h.run_command("THH"); assert not h.doc.layer_flag("A","frozen")
h.cur_layer="B"; h.run_command("OFF"); assert h.doc.layer_flag("A","off") and not h.doc.layer_flag("B","off")
h.run_command("U"); assert not h.doc.layer_flag("A","off")           # undo covers layer states
h=Host(); h.doc.add_poly([(0,0),(1,0)],"A"); h.doc.add_poly([(0,1),(1,1)],"B"); h.doc.selection=[h.doc.entities[0]]; h.run_command("LC")
h2=Host(); h2.cur_layer="Z"; h2.doc.add_poly([(0,0),(1,0)],"A"); h2.doc.selection=list(h2.doc.entities); h2.run_command("LC"); assert h2.doc.entities[0]["layer"]=="Z"
h=Host(); h.doc.add_poly([(0,0),(1,0)],"A"); h.doc.add_poly([(0,1),(1,1)],"B"); h.run_command("DSL"); click(h,0.5,0); assert [e["layer"] for e in h.doc.entities]==["B"]
h=Host(); h.run_command("QL"); h.cmd_enter("ROAD EDGE"); assert h.cur_layer=="ROAD EDGE"
# linetype, units, view, misc
h=Host(); h.doc.add_poly([(0,0),(1,0)],"0"); h.doc.selection=list(h.doc.entities); h.run_command("DAS"); assert h.doc.entities[0]["lt"]=="DASHED"
h.doc.selection=list(h.doc.entities); h.run_command("CONT"); assert "lt" not in h.doc.entities[0]
h.run_command("UN2"); assert h.prec==2
h.run_command("ZE"); assert h.canvas.zoomed; h.run_command("ZP"); assert getattr(h.canvas,"zoomed_prev",False)
h.run_command("Z8"); assert h.canvas.zoom_f==0.5
h.run_command("ELT"); assert len(h.doc.entities)==0
h=Host(); h.run_command("PLANNEDX"); assert "Unknown" in h.logs[-1]; h.run_command("BPS"); assert "planned" in h.logs[-1]
# select macros + survey utilities
h=Host(); h.doc.add_poly([(0,0),(1,0)],"0"); h.doc.add_poly([(10,10),(11,10)],"0"); h.run_command("EW"); click(h,-1,-1); click(h,2,2)
assert len(h.doc.entities)==1
h=Host(); h.run_command("2PR"); click(h,0,0); click(h,4,3); assert h.doc.entities[-1]["closed"] and abs(G.polygon_area(h.doc.entities[-1]["pts"])-12)<1e-9
h=Host(); h.run_command("CRTR"); h.cmd_enter("0,0"); h.cmd_enter("3"); h.cmd_enter("4"); h.cmd_enter("5")
tri=[e for e in h.doc.entities if e["layer"]=="ES_TRIANGLE" and e["kind"]=="poly"][0]; assert abs(G.polygon_area(tri["pts"])-6.0)<1e-9
h=Host(); [h.doc.add_point(x,y,100+0.1*x) for x in range(0,41,10) for y in range(0,41,10)]
h.run_command("DRS"); click(h,0,20); click(h,40,20); h.cmd_enter("10"); h.cmd_enter("1"); click(h,0,100)
assert len(h._last_section)==5 and abs(h._last_section[2][1]-102.0)<1e-6
h=Host(); h.run_command("SDS"); h.cmd_enter("44"); h.cmd_enter(""); h.run_command("FLL"); click(h,420938.1,1446395.1)
assert "13.08" in h.logs[-1] and "80.27" in h.logs[-1], h.logs[-1]
print("ENGINE TESTS PASSED")
