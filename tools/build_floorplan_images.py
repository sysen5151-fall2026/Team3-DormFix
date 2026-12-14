"""Developer utility. Regenerate the bundled floor-plan illustrations with Pillow."""
import json
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "app/home_catalog.json").read_text("utf-8"))
OUT = ROOT / "app/frontend/assets"
S = 2
PAPER, WALL, EDGE = "#f4f2e9", "#40544c", "#789082"
WOOD, TILE, FABRIC = "#eee3cf", "#e2ece7", "#a7c7af"


def illustrate(plan):
    im = Image.new("RGB", (1000*S,640*S), PAPER)
    d = ImageDraw.Draw(im)
    def box(x,y,w,h): return tuple(round(u*S) for u in (x,y,x+w,y+h))
    def rect(x,y,w,h,fill,outline=None,width=1,radius=0):
        d.rounded_rectangle(box(x,y,w,h),radius=round(radius*S),fill=fill,outline=outline,width=max(1,round(width*S)))
    def line(points,color,width=1):
        d.line([(round(x*S),round(y*S)) for x,y in points],fill=color,width=max(1,round(width*S)))
    def oval(x,y,w,h,fill,edge=EDGE,width=1.5):
        d.ellipse(box(x,y,w,h),fill=fill,outline=edge,width=max(1,round(width*S)))
    for ident,name,kind,(x,y,w,h) in plan["rooms"]:
        base = TILE if kind in ("bath","kitchen") else WOOD
        rect(x,y,w,h,base)
        if kind in ("bath","kitchen"):
            for xx in range(x+33,x+w,33):line([(xx,y),(xx,y+h)],"#d3ded7",.7)
            for yy in range(y+33,y+h,33):line([(x,yy),(x+w,yy)],"#d3ded7",.7)
        else:
            for i,yy in enumerate(range(y+15,y+h,15)):
                line([(x,yy),(x+w,yy)],"#dfd4c1",.6)
                for xx in range(x+30+37*(i%3),x+w,149):line([(xx,yy-14),(xx,yy)],"#dfd4c1",.6)
        def f(a,b,c,v,fill="#fbfaf4",edge=EDGE,rad=4):
            rect(x+a*w,y+b*h,c*w,v*h,fill,edge,1.8,rad)
        def o(a,b,c,v,fill="#f7f5e9"):oval(x+a*w,y+b*h,c*w,v*h,fill)
        if kind in ("bed","studio"):
            f(.08,.07,.49,.49,"#d6c4a7","#8f806c");f(.105,.085,.44,.43,"#f8f3e6")
            f(.13,.10,.16,.085,"#e3e8d7");f(.34,.10,.16,.085,"#e3e8d7")
            f(.107,.245,.435,.275,FABRIC);f(.107,.26,.435,.046,"#c8d9bc")
            f(.62,.09,.13,.13,"#dfc7a5","#a89172");o(.65,.114,.067,.068)
            if kind=="bed":f(.72,.64,.22,.29,"#dcc9ae","#ab9579")
        if kind in ("living","studio"):
            sy=.72 if kind=="studio" else .16
            f(.13,sy,.50,.19,"#81a78f");f(.15,sy+.035,.125,.115,"#b5cfb3");f(.282,sy+.035,.125,.115,"#b5cfb3");f(.415,sy+.035,.185,.115,"#b5cfb3")
            ty=.58 if kind=="studio" else .47
            o(.25,ty,.22,.13,"#dbc7a2");o(.66,.67,.11,.17,"#b4c69d")
        if kind=="kitchen":
            f(.045,.05,.89,.23,"#f6f3e7");f(.045,.28,.17,.50,"#e5ddca")
            f(.30,.085,.18,.15,"#b9c8c0","#758d80");f(.32,.105,.14,.11,"#d5e0dc")
            f(.64,.077,.21,.18,"#65746a")
            for a in (.663,.75):
                for b in (.091,.166):o(a,b,.063,.07,"#c6cdc3")
            f(.07,.51,.115,.18,"#ccd3ca");f(.69,.64,.21,.24,"#e1cfb2","#b09c81")
        if kind=="bath":
            f(.05,.065,.50,.27,"#b8cec8");f(.074,.092,.45,.207,"#f1f7ef",rad=12)
            f(.70,.07,.23,.17,"#d2dfd8");o(.735,.09,.15,.125,"#fbfaf4")
            f(.71,.63,.15,.09);o(.705,.68,.16,.20)
        if kind=="dining":
            for a,b in ((.4,.15),(.4,.72),(.15,.44),(.7,.44)):f(a,b,.14,.13,FABRIC)
            o(.25,.27,.46,.45,"#cdae89")
        if kind=="stairs":
            f(.17,.12,.66,.76,"#dfcfb6")
            for i in range(1,9):line([(x+.17*w,y+(.12+i*.082)*h),(x+.83*w,y+(.12+i*.082)*h)],"#a89578",1.6)
        if kind=="entry":f(.08,.10,.14,.30,"#d6c4a7")
    for _,_,_,(x,y,w,h) in plan["rooms"]:
        line([(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)],WALL,6)
    for x,y,axis,size,side in plan["doors"]:
        dx,dy=(size,0) if axis=="right" else (0,size)
        line([(x,y),(x+dx,y+dy)],PAPER,9)
        if side:
            if dx:
                line([(x,y),(x,y+side*size)],EDGE,2)
                angles=(270,360) if side<0 else (0,90)
            else:
                line([(x,y),(x+side*size,y)],EDGE,2)
                angles=(0,90) if side>0 else (90,180)
            d.arc(box(x-size,y-size,2*size,2*size),*angles,fill="#a0afa0",width=2*S)
    for x,y,dx,dy in ((180,50,132,0),(710,50,130,0),(60,180,0,75),(940,185,0,70)):
        line([(x,y),(x+dx,y+dy)],"#e1f3ef",8)
        for off in (-2.5,2.5):
            ox,oy=(off,0) if dy else (0,off)
            line([(x+ox,y+oy),(x+dx+ox,y+dy+oy)],"#779a94",1)
    return im.resize((1000,640),Image.Resampling.LANCZOS)


if __name__ == "__main__":
    for revision, plan in DATA["plans"].items():
        illustrate(plan).save(OUT / ("floor-"+revision+".png"),optimize=True)
