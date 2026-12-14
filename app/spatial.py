"""Apartment templates, installed equipment and immutable location records for repairs."""
import json
from pathlib import Path

import ticket_store
from resident_guide import SOURCES


CATALOG = json.loads((Path(__file__).parent / "home_catalog.json").read_text("utf-8"))
HOMES = {u["id"]: u for u in CATALOG["units"]}
PLANS = CATALOG["plans"]
EQUIPMENT = CATALOG["equipment"]
FIXTURES = CATALOG["fixtures"]
WALLS = {"": "", "top": "Top wall on plan", "right": "Right wall on plan",
         "bottom": "Bottom wall on plan", "left": "Left wall on plan"}
HEIGHTS = {"": "", "low": "Near the floor", "middle": "Mid-wall", "high": "Near the ceiling"}
ENTRY = {"contact": "Contact me before entry", "present": "I need to be present", "agreed": "Entry allowed during the agreed time"}


def home_for(actor):
    return next((h for h in HOMES.values() if h["resident"] == actor), None)

def installation_rooms():
    result={}
    for home in HOMES.values():
        for level,(floor,plan) in enumerate(home["floors"]):
            for key,name,_,_ in PLANS[plan]["rooms"]:
                result[f"{home['id']}|{level}|{key}"]=f"{home['building']} {home['number']} · {floor} · {name}"
    return result


def room_at(unit, level, area):
    if unit not in HOMES:
        raise ValueError("Unknown home.")
    h = HOMES[unit]
    try:
        level = int(level)
    except (ValueError, TypeError):
        raise ValueError("Choose a floor.") from None
    if not 0 <= level < len(h["floors"]):
        raise ValueError("Unknown floor.")
    floor, plan = h["floors"][level]
    room = next((r for r in PLANS[plan]["rooms"] if r[0] == area), None)
    if not room:
        raise ValueError("Choose a room on this floor.")
    return h, level, floor, plan, room


def install(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS home_assets(
            code TEXT PRIMARY KEY REFERENCES guide_assets(code), unit TEXT NOT NULL,
            level INTEGER NOT NULL, area TEXT NOT NULL, kind TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS home_assets_by_room ON home_assets(unit,level,area);
        CREATE TABLE IF NOT EXISTS ticket_locations(
            ticket_id TEXT PRIMARY KEY REFERENCES tickets(ticket_id), unit TEXT NOT NULL,
            code TEXT REFERENCES guide_assets(code), snapshot TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS ticket_locations_by_asset ON ticket_locations(code);
        CREATE TABLE IF NOT EXISTS equipment_service_log(
            code TEXT NOT NULL REFERENCES guide_assets(code), serviced_on TEXT NOT NULL, summary TEXT NOT NULL,
            PRIMARY KEY(code,serviced_on));
    """)
    for unit, level, area, code, kind in CATALOG["installed"]:
        item = EQUIPMENT[kind]
        manual = item.get("manual") or SOURCES.get(kind, ("", ""))[1]
        profile = "standard" if kind in ("dishwasher", "thermostat") else "reference"
        db.execute("INSERT OR IGNORE INTO guide_assets VALUES(?,?,?,?,?,?)",
                   (code, kind, item["brand"], item["model"], manual, profile))
        db.execute("INSERT OR IGNORE INTO home_assets VALUES(?,?,?,?,?)", (code, unit, level, area, kind))
    db.execute("INSERT OR IGNORE INTO equipment_service_log VALUES(?,?,?)",
               ("DFX-201", "2026-11-18", "Drain filter inspected and cleaned. Drain cycle checked."))
    # Carry forward only earlier reports explicitly linked to a device at the same address.
    legacy=db.execute("""SELECT t.ticket_id,t.resident_id,t.building,t.room,t.description,g.asset
        FROM tickets t JOIN guide_sessions g USING(ticket_id) LEFT JOIN ticket_locations l USING(ticket_id)
        WHERE l.ticket_id IS NULL AND g.asset!='null'""").fetchall()
    for old in legacy:
        device=json.loads(old["asset"])
        if not device or not device.get("code"):continue
        placed=db.execute("SELECT * FROM home_assets WHERE code=?",(device["code"],)).fetchone()
        home=home_for(old["resident_id"])
        if not placed or not home or home["id"]!=placed["unit"]:continue
        if (old["building"].strip().casefold(),old["room"].strip().casefold())!=(home["building"].casefold(),home["number"].casefold()):continue
        context=consultation_location(old["resident_id"],dict(placed),old["description"],db)
        record(db,old["ticket_id"],context,None)


def equipment(code, db=None):
    if db is None:
        with ticket_store.connect() as connection:
            return equipment(code, connection)
    row = db.execute("""SELECT a.*, p.unit, p.level, p.area, p.kind FROM guide_assets a
                     LEFT JOIN home_assets p ON p.code=a.code WHERE a.code=?""", (str(code).strip().upper(),)).fetchone()
    if not row:
        raise ValueError("Equipment code not found.")
    return dict(row)


def room_assets(unit, level, area):
    with ticket_store.connect() as db:
        return [dict(r) for r in db.execute("""SELECT p.*,a.brand,a.model FROM home_assets p JOIN guide_assets a USING(code)
            WHERE unit=? AND level=? AND area=? ORDER BY kind,code""",(unit,level,area))]


def check_access(account, asset):
    role = account["role"]
    if role == "Manager":
        return
    if role == "Resident" and (not asset["unit"] or HOMES[asset["unit"]]["resident"] == account["account_id"]):
        return
    if role == "Technician":
        with ticket_store.connect() as db:
            allowed = db.execute("""SELECT 1 FROM tickets t JOIN ticket_locations l USING(ticket_id)
                 WHERE l.code=? AND t.assigned_technician=? LIMIT 1""",(asset["code"],account["account_id"])).fetchone()
            if allowed: return
    raise PermissionError("This equipment record is outside your current workspace.")


def placement(actor, data, db=None):
    home, level, floor, plan, room = room_at(data.get("unit",""),data.get("level",0),data.get("area",""))
    if home["resident"] != actor:
        raise PermissionError("Choose a room in the current resident’s home.")
    code = data.get("equipment","").strip().upper()
    key = data.get("part","")
    if bool(code) == bool(key):
        raise ValueError("Choose one installed device or one part of the room.")
    if code:
        asset = equipment(code,db)
        if (asset["unit"],asset["level"],asset["area"]) != (home["id"],level,room[0]):
            raise ValueError("The selected device is not installed in this room.")
        spec = EQUIPMENT[asset["kind"]]
    else:
        if key not in CATALOG["roomFixtures"][room[2]]:
            raise ValueError("Choose a fixture or surface available in this room.")
        spec = FIXTURES[key]
    return {"unit": home["id"], "building":home["building"], "number":home["number"], "layout":home["label"],
            "level":level, "floor":floor, "plan":plan, "area":room[0], "room_name":room[1], "bounds":room[3],
            "part":key, "code":code, "label":spec["label"], "category":spec["category"], "issues":spec["issues"]}

def consultation_location(actor,asset,description,db=None):
    context=placement(actor,{**asset,"equipment":asset["code"]},db)
    context.pop("issues")
    context.update(issue="Equipment consultation",note=description[:1200],wall="",height="",entry="",mark=None)
    return context


def read_mark(raw):
    if not raw:
        return None
    if not isinstance(raw,str) or len(raw)>6500:
        raise ValueError("Please redraw one mark on the room plan.")
    try:
        mark=json.loads(raw)
    except (ValueError,TypeError):
        raise ValueError("Please redraw the map mark.") from None
    if not isinstance(mark,dict) or mark.get("kind") not in ("point","area"):
        raise ValueError("Choose a pin or an outline.")
    points=mark.get("points")
    if not isinstance(points,list) or not (1 <= len(points) <= 64):
        raise ValueError("Please redraw the location.")
    for p in points:
        if not isinstance(p,list) or len(p)!=2 or any(type(v) not in (float,int) or not 0<=v<=1 for v in p):
            raise ValueError("The mark must be inside the selected room.")
    if mark["kind"]=="point" and len(points)!=1:
        raise ValueError("Place one pin inside the room.")
    if mark["kind"]=="area":
        if len(points)<3: raise ValueError("Draw an area around the damage.")
        twice_area=sum(p[0]*points[(i+1)%len(points)][1]-points[(i+1)%len(points)][0]*p[1] for i,p in enumerate(points))
        if abs(twice_area)<0.00005: raise ValueError("Outline a slightly larger area.")
    return {"kind":mark["kind"], "points":[[round(x,4),round(y,4)] for x,y in points]}


def report_snapshot(actor, form):
    s=placement(actor,form)
    if form.get("plan_version")!=s["plan"]:
        raise ValueError("The floor plan changed. Choose the location again.")
    issue=form.get("symptom",""); note=form.get("spatial_note","").strip()
    if issue not in s.pop("issues"):
        raise ValueError("Choose the issue that best fits.")
    if len(note)>1200 or (issue=="Other issue" and not note):
        raise ValueError("Describe the other issue in 1–1,200 characters.")
    wall, height=form.get("wall_side",""),form.get("wall_height","")
    if wall not in WALLS or height not in HEIGHTS or ((wall or height) and s["part"]!="wall"):
        raise ValueError("Review the selected wall.")
    permission=form.get("entry_choice","contact")
    if permission not in ENTRY: raise ValueError("Choose an entry preference.")
    s.update(issue=issue, note=note, wall=wall, height=height, entry=permission, mark=read_mark(form.get("map_mark","")))
    return s

def mark_caption(mark):
    if not mark:return ""
    points=mark["points"]
    column=min(2,int(3*sum(p[0] for p in points)/len(points)))
    row=min(2,int(3*sum(p[1] for p in points)/len(points)))
    positions=(("Top left","Top","Top right"),("Left","Center","Right"),("Bottom left","Bottom","Bottom right"))
    kind="Location pin" if mark["kind"]=="point" else "Outlined damage"
    return kind+" · "+positions[row][column]+" of room plan"


def record(db, ticket_id, context, guide):
    if guide:
        row=db.execute("SELECT asset FROM guide_sessions WHERE sid=?", (guide[0],)).fetchone()
        device=json.loads(row[0]) if row else None
        if device and context and device["code"]!=context["code"]:
            raise ValueError("The equipment consultation belongs to another device.")
    if context:
        db.execute("INSERT INTO ticket_locations VALUES(?,?,?,?)",
                   (ticket_id,context["unit"],context["code"] or None,json.dumps(context,ensure_ascii=False)))


def saved_location(ticket_id, db=None):
    if db is None:
        with ticket_store.connect() as connection: return saved_location(ticket_id,connection)
    row=db.execute("SELECT snapshot FROM ticket_locations WHERE ticket_id=?", (ticket_id,)).fetchone()
    return json.loads(row[0]) if row else None


def service_history(account,asset):
    check_access(account,asset)
    with ticket_store.connect() as db:
        rows=db.execute("""SELECT t.ticket_id,t.resident_id,t.assigned_technician,t.status,t.updated_at,l.snapshot,
               (SELECT e.notes FROM events e WHERE e.ticket_id=t.ticket_id AND e.event_type='Completion note'
                ORDER BY e.event_id DESC LIMIT 1) AS repair
               FROM ticket_locations l JOIN tickets t USING(ticket_id) WHERE l.code=? ORDER BY t.updated_at DESC""",
               (asset["code"],)).fetchall()
        logs=[dict(r) for r in db.execute("SELECT serviced_on,summary FROM equipment_service_log WHERE code=? ORDER BY serviced_on DESC",(asset["code"],))]
    items=[]
    for row in rows:
        if account["role"]=="Resident" and row["resident_id"]!=account["account_id"]: continue
        visible=account["role"]!="Technician" or row["assigned_technician"]==account["account_id"]
        if not visible and row["status"]!="Closed": continue
        s=json.loads(row["snapshot"])
        items.append({"id":row["ticket_id"] if visible else "", "status":row["status"], "date":row["updated_at"][:10],
                      "issue":s["issue"], "result":row["repair"] if visible and row["status"]=="Closed" else ""})
    return items,logs
