"""Resident home picker, floor navigation, equipment records and mapped report forms."""
import json
from urllib.parse import urlencode
from uuid import uuid4

import pilot_store
import pilot_views
import spatial as sp
import ticket_service as service
from workflow_ui import photo_picker
from . import views
from .views import e, hidden, options


FIXTURE_ICONS = {
    "sink": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M5 10h10v2a5 5 0 0 1-10 0v-2Z"/><path d="M10 10V5.5a2 2 0 1 1 4 0V6"/><path d="M10 17v1.5"/></svg>',
    "wall": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><rect x="3" y="4" width="14" height="12" rx="1.5"/><path d="M3 8h14M3 12h14M8 4v4M12 8v4M8 12v4"/></svg>',
    "floor": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M3 14 10 17l7-3M3 10l7 3 7-3M10 3 3 6l7 3 7-3-7-3Z"/></svg>',
    "ceiling": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M3 5h14M10 5v4"/><path d="M6.5 12.5a3.5 3.5 0 0 1 7 0H6.5Z"/><path d="M10 15.5v1.5"/></svg>',
    "door": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><rect x="4" y="3" width="10" height="14" rx="1"/><circle cx="11.5" cy="10" r=".9" fill="currentColor"/><path d="M14 17h3"/></svg>',
    "stairs": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M3 16h4v-3h4v-3h4V7h2M3 16h14"/></svg>',
    "unknown": '<svg class="part-ico" viewBox="0 0 20 20" aria-hidden="true"><path d="M10 3.5C10 3.5 5.5 9 5.5 12a4.5 4.5 0 0 0 9 0C14.5 9 10 3.5 10 3.5Z"/><path d="M10 10v2.5M10 14.5h.01"/></svg>',
}

NEXT_OWNER = {
    "Submitted": "Property manager",
    "Assigned": "Assigned technician",
    "In progress": "Assigned technician",
    "Awaiting resident confirmation": "Resident confirmation",
    "Reopened": "Property manager",
    "Closed": "Complete",
}


def url(path, **params):
    return path+"?"+e(urlencode({k:v for k,v in params.items() if v is not None and v!=""}))


def address(home):
    return home["building"]+" · "+home["number"]


def home_link(home, actor=None, level=0, area=""):
    return url("/home",actor=actor or home["resident"],unit=home["id"],level=level,area=area)


def plan_img(plan,alt):
    return f'<img src="/assets/floor-{e(plan)}.png" width="1000" height="640" alt="{e(alt)}">'


def _open_counts_by_code(actor):
    counts = {}
    for t in service.list_visible_tickets(actor):
        if t["status"] == "Closed":
            continue
        code = (t.get("location") or {}).get("code")
        if code:
            counts[code] = counts.get(code, 0) + 1
    return counts


def _home_stats(home):
    floors = len(home["floors"])
    rooms = 0
    devices = 0
    for level, (_, plan) in enumerate(home["floors"]):
        plan_rooms = sp.PLANS[plan]["rooms"]
        rooms += len(plan_rooms)
        for key, _, _, _ in plan_rooms:
            devices += len(sp.room_assets(home["id"], level, key))
    return floors, rooms, devices


def page(account,title,body,mobile=False,ticket=""):
    return views.document(title, views.topbar(account,ticket,mobile) +
                          '<main class="wrap space-page" id="workspace">'+body+
                          '<footer>Routine housing maintenance. For emergencies, contact your housing emergency service.</footer></main>')


def heading(title,subtitle=""):
    return '<div class="space-heading"><h1>'+e(title)+'</h1>'+(f'<p>{e(subtitle)}</p>' if subtitle else '')+'</div>'


def crumbs(items):
    return '<nav class="breadcrumbs" aria-label="Breadcrumb">'+''.join(
        (f'<a href="{link}">{e(label)}</a>' if link else f'<span aria-current="page">{e(label)}</span>')
        for label,link in items)+'</nav>'


def resident_home(account, query, mobile):
    actor=account["account_id"]
    assigned=sp.home_for(actor)
    homes=[assigned] if mobile and assigned else list(sp.HOMES.values())
    tickets=service.list_visible_tickets(actor)
    awaiting=[t for t in tickets if t["status"]=="Awaiting resident confirmation"]
    alert_bar=""
    if awaiting:
        t0=awaiting[0]
        count_note=f" ({len(awaiting)} waiting)" if len(awaiting)>1 else ""
        alert_bar=f'<a class="awaiting-banner" href="{views.link_to(actor,t0["ticket_id"])}"><div><strong>Repair ready for your confirmation{count_note}</strong><span>{e(t0["ticket_id"])} · {e(t0["description"])}</span></div><span class="banner-cta">Review &amp; confirm →</span></a>'
    cards=[]
    for h in homes:
        selected=assigned and h["id"]==assigned["id"]
        hint="My home" if selected else "Demo home"
        floors, rooms, devices = _home_stats(h)
        floor_badge=f'<span class="floor-pill">{floors} floors</span>' if floors>1 else ''
        stats=f'<div class="home-stats"><span>{floors} {"floors" if floors>1 else "floor"}</span><span>{rooms} rooms</span><span>{devices} devices</span></div>'
        cards.append(f"""<a class="home-card {'own-home' if selected else ''}" href="{home_link(h)}">
          <div class="plan-cover">{plan_img(h['floors'][0][1],h['label']+' furnished floor plan')}<span class="cover-tag">{hint}</span>{floor_badge}</div>
          <div class="home-card-copy"><div><h2>{e(h['label'])}</h2><p>{e(h['description'])}</p></div><span class="arrow" aria-hidden="true">↗</span></div>
          {stats}
          <div class="home-card-foot"><span class="home-address">{e(address(h))}</span><span class="open-cue">Open plan →</span></div></a>""")
    people={a["account_id"]:a["display_name"] for a in service.demo_accounts()}
    intro="Choose a floor plan to inspect installed equipment or mark a room issue."
    header=heading("My home",intro)
    quick=url("/",actor=actor,flow="quick")
    return page(account,"My home",header+alert_bar+'<div class="home-cards">'+''.join(cards)+'</div>'+
                f'<div class="workspace-tools"><span>Signed in as {e(account["display_name"])}</span><a href="{quick}">Quick report &amp; equipment help →</a></div>'+
                views.queue(account,tickets,people,query,{}),mobile)


def floor_page(account,query,mobile):
    actor=account["account_id"]
    home=sp.HOMES.get(query["unit"]) if "unit" in query else sp.home_for(actor)
    if not home:raise ValueError("Unknown home.")
    if not home or account["role"]!="Resident" or home["resident"]!=actor:
        raise PermissionError("Choose the home assigned to this demo resident.")
    level=int(query.get("level","0"))
    if not 0<=level<len(home["floors"]): raise ValueError("Unknown floor.")
    floor,plan=home["floors"][level];rooms=sp.PLANS[plan]["rooms"]
    area=query.get("area","")
    selected=next((r for r in rooms if r[0]==area),None)
    if area and not selected:raise ValueError("Unknown room.")
    open_by_code=_open_counts_by_code(actor)
    links=[];buttons=[]
    for key,name,kind,(x,y,w,h) in rooms:
        dest=home_link(home,actor,level,key)
        active=' aria-current="true"' if key==area else ''
        dev_count=len(sp.room_assets(home["id"],level,key))
        count_label=f'{dev_count} {"devices" if dev_count>1 else "device"}' if dev_count else "Surfaces"
        links.append(f'<a href="{dest}"{active} aria-label="Select {e(name)} on the plan" class="room-zone" style="left:{x/10:.3f}%;top:{y/6.4:.3f}%;width:{w/10:.3f}%;height:{h/6.4:.3f}%"><span>{e(name)}</span></a>')
        buttons.append(f'<a class="room-choice" href="{dest}"{active}><span><strong>{e(name)}</strong><small>{count_label}</small></span><i aria-hidden="true">→</i></a>')
    levels=''.join(f'<a href="{home_link(home,actor,i)}"'+(' aria-current="page"' if i==level else '')+f'><span class="floor-num">{i+1}F</span>{e(f)}</a>' for i,(f,_) in enumerate(home["floors"]))
    tabs=f'<nav class="floor-tabs" aria-label="Floors">{levels}</nav>' if len(home["floors"])>1 else ''
    focus_badge=f'<span class="map-focus-pill">Selected · {e(selected[1])}</span>' if selected else '<span class="map-hint-pill">Click a room on the plan</span>'
    map_class="floor-map has-selection" if selected else "floor-map"
    left=f'<section class="map-panel"><div class="map-title"><div class="map-title-copy"><h2>{e(floor)}</h2>{focus_badge}</div>{tabs}</div><div class="{map_class}">{plan_img(plan,home["label"]+" · "+floor)}{"".join(links)}</div></section>'
    if selected:
        key,name,kind,_=selected
        devices=[]
        for a in sp.room_assets(home["id"],level,key):
            target=url("/asset",actor=actor,code=a["code"])
            spec=sp.EQUIPMENT[a["kind"]]
            open_n=open_by_code.get(a["code"],0)
            open_badge=f'<span class="open-chip">{open_n} open</span>' if open_n else ''
            devices.append(f'<a class="object-row" href="{target}">{gear_photo(spec,True)}<span class="object-copy"><b>{e(spec["label"])}</b><span class="object-sub"><code class="code-chip">{e(a["code"])}</code><small>{e(a["brand"])}</small>{open_badge}</span></span><i aria-hidden="true">›</i></a>')
        fixtures=''.join(
            f'<a class="part{" part-unknown" if k=="unknown" else ""}" href="{url("/report",actor=actor,unit=home["id"],level=level,area=key,part=k)}">{FIXTURE_ICONS.get(k,"")}<span>{e(sp.FIXTURES[k]["label"])}</span></a>'
            for k in sp.CATALOG["roomFixtures"][kind])
        equip_block=(f'<div class="path-group"><div class="path-head"><h3>Installed equipment</h3><small>Asset ID &amp; repair record</small></div><div class="object-list">{"".join(devices)}</div></div>') if devices else ''
        fixture_block=f'<div class="path-group"><div class="path-head"><h3>Fixtures &amp; surfaces</h3><small>No asset ID · mark on plan</small></div><div class="part-list">{fixtures}</div></div>'
        room_head=f'<div class="side-head"><div><span class="side-kicker">{e(floor)}</span><h2>{e(name)}</h2></div><a class="reset-room" href="{home_link(home,actor,level)}">All rooms</a></div>'
        right=f'<aside class="space-side">{room_head}{equip_block}{fixture_block}</aside>'
    else:
        right='<aside class="space-side"><div class="side-head"><div><span class="side-kicker">'+e(floor)+'</span><h2>Select a room</h2></div></div><p class="silent">Pick a room on the floor plan or choose one from this list.</p><div class="room-list">'+''.join(buttons)+'</div></aside>'
    nav=crumbs([("My home",url("/",actor=actor)),(address(home),"")])
    return page(account,"Floor plan",nav+heading(address(home),home["label"]+" · "+home["description"])+f'<div class="map-grid">{left}{right}</div>',mobile)


def gear_photo(spec,small=False):
    tile=spec.get("tile")
    if tile is None:return ''
    size=" gear-small" if small else ""
    return f'<span class="gear-photo{size}" role="img" aria-label="{e(spec["label"])} example image" style="background-position:{(tile%3)*50}% {(tile//3)*100}%"></span>'


def asset_page(account,code,mobile):
    asset=sp.equipment(code);sp.check_access(account,asset)
    actor,role=account["account_id"],account["role"]
    home=sp.HOMES.get(asset["unit"]);kind=asset["kind"] or asset["topic"]
    spec=sp.EQUIPMENT.get(kind,{"label":pilot_store.TOPICS.get(kind,"Equipment")})
    items,logs=sp.service_history(account,asset)
    open_items=[i for i in items if i["status"]!="Closed"]
    closed_items=[i for i in items if i["status"]=="Closed"]
    nav=[("Workspace",url("/",actor=actor))]
    if home:
        _,_,floor,_,room=sp.room_at(home["id"],asset["level"],asset["area"])
        place=address(home)+" · "+floor+" · "+room[1]
        if role=="Resident":nav.extend([(address(home),home_link(home)),(room[1],home_link(home,actor,asset["level"],room[0]))])
    else:place="Equipment registry"
    nav.append(("Equipment record",""))
    buttons=[]
    if role=="Resident":
        if home:
            data=dict(actor=actor,unit=home["id"],level=asset["level"],area=asset["area"],equipment=asset["code"])
            linked_open=next((i for i in open_items if i["id"]),None)
            if linked_open:
                buttons.append(f'<a class="space-primary" href="{url("/",actor=actor,ticket=linked_open["id"])}">View open repair <span>→</span></a>')
                buttons.append(f'<a class="space-secondary" href="{url("/report",**data)}">Report another issue</a>')
            else:
                buttons.append(f'<a class="space-primary" href="{url("/report",**data)}">Report this device <span>→</span></a>')
            if kind in ("dishwasher","thermostat","disposal","wifi"):
                buttons.append(f'<a class="space-secondary" href="{url("/report",**data,help=1)}#resident-guide">Troubleshoot first</a>')
        elif kind in pilot_store.GUIDE_TOPICS:
            buttons.append(f'<a class="space-primary" href="{url("/",actor=actor,device=asset["code"],flow="quick")}#resident-guide">Equipment help</a>')
    if asset["manual"] and asset["manual"].startswith("https://"):
        buttons.append(f'<a class="manual-link" href="{e(asset["manual"])}" target="_blank" rel="noopener noreferrer">Manufacturer guide ↗</a>')
    if role=="Manager":
        buttons.append(f'<a class="space-secondary" href="{url("/equipment-label",actor=actor,code=asset["code"])}">QR label</a>')
    photo=('<figure class="asset-photo">'+gear_photo(spec)+'<figcaption>Reference image</figcaption></figure>') if "tile" in spec else ''
    state_label=f'{len(open_items)} open {"repairs" if len(open_items)>1 else "repair"}' if open_items else 'No open repairs'
    state_cls='has-open' if open_items else 'all-clear'
    info=f'''<div class="asset-summary">{photo}<div class="asset-copy">
      <div class="asset-id-row"><span class="asset-id-badge">{e(asset["code"])}</span><span class="asset-state-pill {state_cls}">{state_label}</span></div>
      <h2>{e(spec["label"])}</h2>
      <dl class="asset-facts"><div><dt>Brand / model</dt><dd>{e(asset["brand"])} · {e(asset["model"])}</dd></div><div><dt>Installed at</dt><dd>{e(place)}</dd></div></dl>
      <div class="asset-actions">{"".join(buttons)}</div></div></div>'''
    def row(item, show_owner=False):
        st=item["status"]
        stage=0 if st=="Reopened" else (views.STAGES.index(st) if st in views.STAGES else 0)
        badge=f'<span class="badge state-{stage}"><i></i>{e(views.SHORT.get(st,st))}</span>'
        title=f'<a class="service-link" href="{url("/",actor=actor,ticket=item["id"])}"><code class="code-chip">{e(item["id"])}</code> {e(item["issue"])}</a>' if item["id"] else e(item["issue"])
        owner_line=f'<p class="owner-hint">Next: {e(NEXT_OWNER.get(st,st))}</p>' if show_owner else ''
        note_line=f'<p>{e(item["result"])}</p>' if item["result"] else ''
        return f'<li><div class="service-main"><b>{title}</b>{note_line}{owner_line}</div><div class="service-meta">{badge}<small>{e(item["date"])}</small></div></li>'
    opened=''.join(row(i,True) for i in open_items)
    past=''.join(row(i,False) for i in closed_items)
    for log in logs:
        past+=f'<li class="sample-row"><div class="service-main"><span class="sample-pill">Sample service record</span><p>{e(log["summary"])}</p></div><div class="service-meta"><small>{e(log["serviced_on"])}</small></div></li>'
    lists='<div class="asset-sections"><section class="space-side"><div class="panel-head"><h2>Open repairs</h2><span class="count-pill">'+str(len(open_items))+'</span></div>'+('<ul class="service-list">'+opened+'</ul>' if opened else '<p class="silent">No open repairs in your view.</p>')+'</section><section class="space-side"><div class="panel-head"><h2>Service history</h2><span class="count-pill">'+str(len(closed_items)+len(logs))+'</span></div>'+('<ul class="service-list">'+past+'</ul>' if past else '<p class="silent">No completed service records yet.</p>')+'</section></div>'
    return page(account,"Equipment record",crumbs(nav)+heading("Equipment record")+info+lists,mobile)


def map_canvas(s,mark=None,wall="",editable=False):
    config={"plan":s["plan"],"bounds":s["bounds"],"room":s["room_name"],"wall":wall,"mark":mark}
    attributes=e(json.dumps(config,ensure_ascii=False,separators=(",",":")))
    return f'<div class="room-sketch"><canvas width="500" height="290" data-room-map="{attributes}" data-editable="{int(editable)}" role="img" aria-label="{e(s["room_name"])} location diagram"></canvas></div>'


def ticket_location(s, actor):
    if not s:return ''
    where=" · ".join([s["building"]+" "+s["number"],s["floor"],s["room_name"]])
    if s["code"]:
        obj=f'<a class="site-asset-link" href="{url("/asset",actor=actor,code=s["code"])}"><span>{e(s["label"])}</span><code class="code-chip">{e(s["code"])}</code><i aria-hidden="true">↗</i></a>'
    else:obj=f'<strong class="site-part-label">{e(s["label"])}</strong>'
    wall_parts=list(filter(None,[sp.WALLS.get(s["wall"]),sp.HEIGHTS.get(s["height"])]))
    mark_text=sp.mark_caption(s["mark"])
    tags=''.join(f'<span class="site-pill">{e(x)}</span>' for x in (*wall_parts, mark_text) if x)
    tags_html=f'<div class="site-pills">{tags}</div>' if tags else ''
    diagram=map_canvas(s,s["mark"],s["wall"]) if s["mark"] or wall_parts else ''
    entry=f'<p class="site-entry"><strong>Entry preference</strong> · {e(sp.ENTRY[s["entry"]])}</p>' if s["entry"] else ""
    return f'<section class="ticket-site"><h4>Reported location</h4><p class="site-where">{e(where)}</p><div class="site-object">{obj}</div>{tags_html}{diagram}{entry}</section>'


def report_page(account,query,form=None,error="",mobile=False):
    actor=account["account_id"]
    service.require_account(actor,"Resident")
    s=sp.placement(actor,query);home=sp.HOMES[s["unit"]];form=form or {}
    guide_ok=False
    if s["code"]:
        a=sp.equipment(s["code"]);guide_ok=a["topic"] in ("dishwasher","thermostat","disposal","wifi")
    nav=crumbs([("My home",url("/",actor=actor)),(address(home),home_link(home,actor,s["level"])),(s["room_name"],home_link(home,actor,s["level"],s["area"])),(s["label"],"")])
    guide=""
    if guide_ok:
        show=' open' if query.get("help")=="1" else ''
        guide=f'<details class="guide-fold"{show}><summary>Equipment help <span>Self-service</span></summary>{views.GUIDE}</details>'
    loc={k: s[k] for k in ("unit","level","area","part")}
    loc.update(equipment=s["code"],report_mode="spatial",plan_version=s["plan"],building=s["building"],room=s["number"],category=s["category"],description="")
    system_fields="".join(hidden(k,v) for k,v in loc.items())
    sid=form.get("guide_sid","")
    checks=""
    if sid:
        try:checks=pilot_views.checklist(pilot_store.draft_info(actor,sid),form,form.get("guide_lang","en"))
        except (ValueError,PermissionError):sid=""
    mark=None
    if form.get("map_mark"):
        try:mark=sp.read_mark(form["map_mark"])
        except ValueError:pass
    wall=form.get("wall_side","") if form.get("wall_side","") in sp.WALLS else ""
    wall_height=form.get("wall_height","")
    wall_fields=''
    if s["part"]=="wall":
        wall_btns=''.join(
            f'<button type="button" class="wall-btn" data-wall-pick="{k}" aria-pressed="{str(wall==k).lower()}">{lbl}</button>'
            for k,lbl in (("top","Top"),("right","Right"),("bottom","Bottom"),("left","Left")))
        wall_fields=(f'<div class="wall-quick"><span class="wall-quick-label">Quick pick wall on plan</span><div class="wall-btn-group" role="group" aria-label="Wall on plan">{wall_btns}</div></div>'
                     f'<div class="field-pair"><label>Which wall?<select name="wall_side">{options([("","Not specified"),*list(sp.WALLS.items())[1:]],wall)}</select></label>'
                     f'<label>Height<select name="wall_height">{options([("","Not specified"),*list(sp.HEIGHTS.items())[1:]],wall_height)}</select></label></div>')
    default_mode="area" if s["part"] in ("wall","floor","ceiling") else "point"
    pin_pressed=str(default_mode=="point").lower()
    area_pressed=str(default_mode=="area").lower()
    show_map=' open' if s["part"] or mark else ''
    map_badge="Recommended for surfaces" if s["part"] else "Optional"
    editor=f"""<details class="map-details"{show_map} data-default-mode="{default_mode}"><summary>Mark the location <span>{map_badge}</span></summary>
      {wall_fields}<div class="mark-bar"><div class="mark-tools" aria-label="Marking tools"><button type="button" data-mode="point" aria-pressed="{pin_pressed}">Place pin</button><button type="button" data-mode="area" aria-pressed="{area_pressed}">Outline area</button><button type="button" data-undo>Undo</button><button type="button" data-clear>Clear</button></div>
      <div class="mark-pills" data-mark-pills aria-live="polite"></div></div>
      {map_canvas(s,mark,wall,True)}<p class="silent" data-mark-status aria-live="polite">Tap to place a pin, or choose Outline area to draw.</p>
      <label class="direction-label">Or choose a position<select data-position><option value="">Choose position</option>{options([(str(i),v) for i,v in enumerate(("Top left","Top","Top right","Left","Center","Right","Bottom left","Bottom","Bottom right"))],"")}</select></label></details>"""
    marker=hidden("map_mark",json.dumps(mark,separators=(",",":")) if mark else "")
    chosen_symptom=form.get("symptom","")
    symptoms=options([("","Select a symptom")]+[(i,i) for i in s["issues"]],chosen_symptom)
    symptom_chips=''.join(
        f'<button type="button" class="symptom-chip" data-symptom-value="{e(i)}" aria-pressed="{str(chosen_symptom==i).lower()}">{e(i)}</button>'
        for i in s["issues"])
    target=f'<a class="target-link" href="{url("/asset",actor=actor,code=s["code"])}"><code class="code-chip">{e(s["code"])}</code> Equipment record ↗</a>' if s["code"] else f'<span class="target-place">{e(s["floor"]+" · "+s["room_name"])}</span>'
    heading_text=f'<div class="form-head"><div><span class="side-kicker">{"Installed equipment" if s["code"] else "Room surface / fixture"}</span><h2>{e(s["label"])}</h2></div><span class="target-id">{target}</span></div>'
    if s["part"]=="wall":
        photo_hint='<span class="rec-tag">Recommended · add a wall photo</span>'
    elif s["part"] in ("floor","ceiling","sink","unknown"):
        photo_hint='<span class="rec-tag">Recommended · add a scene photo</span>'
    else:
        photo_hint='<span>Optional</span>'
    report=f"""<section class="panel space-report" id="new-request">{heading_text}
      <form method="post" action="/" enctype="multipart/form-data" data-photo-form id="report-form">
      {hidden("actor",actor)}{hidden("action","create")}{hidden("confirmed","")}{hidden("submission_key",form.get("submission_key") or str(uuid4()))}
      {system_fields}{marker}{hidden("guide_sid",sid)}{hidden("guide_lang",form.get("guide_lang","en"))}<div id="rg-ticket-checks">{checks}</div>
      <div class="symptom-field"><label for="symptom-select">What is the issue?</label><div class="symptom-chips" data-symptom-chips role="group" aria-label="Quick select issue">{symptom_chips}</div><select id="symptom-select" name="symptom" required>{symptoms}</select></div>
      <label>Additional details<textarea rows="2" maxlength="1200" name="spatial_note" placeholder="Describe what you noticed">{e(form.get("spatial_note",""))}</textarea></label>
      {editor}<div class="field-pair"><label>Entry preference<select name="entry_choice">{options(sp.ENTRY.items(),form.get("entry_choice","contact"))}</select></label>
      <label>Available for entry<input name="availability" value="{e(form.get('availability',''))}" placeholder="e.g. After 3 PM" required maxlength="300"></label></div>
      <details class="minor photo-fold"><summary>Photos and contact {photo_hint}</summary>{photo_picker("spatial-report")}
      <label>Contact for the manager<input name="resident_contact" value="{e(form.get('resident_contact',''))}" maxlength="300"></label></details>
      <p class="form-error" id="review-error" role="alert" hidden></p><button class="primary full" type="submit" id="review-request">Review request <span aria-hidden="true">→</span></button></form></section>"""
    notice=f'<div class="notice failure" role="alert">{e(error)}</div>' if error else ''
    preview_markup=map_canvas(s,mark,wall).replace('class="room-sketch"','class="room-sketch" id="review-map" hidden')
    dialog=views.review_dialog().replace('<p id="review-status"','<div class="review-visuals">'+preview_markup+'<div id="review-photos" class="photo-previews"></div></div><p id="review-status"')
    scripts='<script defer src="/assets/resident_guide.js"></script>' if guide_ok else ''
    return page(account,"Report a repair",nav+heading("Report a repair",address(home)+" · "+s["floor"]+" · "+s["room_name"])+notice+
                '<div class="report-limit">'+guide+report+'</div>'+dialog+scripts,mobile)
