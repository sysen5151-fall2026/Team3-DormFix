"""Product pages and forms. All presentation CSS and JavaScript live in assets/."""
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import urlencode
from uuid import uuid4

from config import SUPPORTED_CATEGORIES
import pilot_store
import pilot_views
import ticket_service as service
import spatial
from workflow_ui import photo_gallery, photo_picker, workflow_actions


ROOT = Path(__file__).resolve().parent
GUIDE = (ROOT / "guide.html").read_text(encoding="utf-8")
PRIMARY = (("resident.alex", "Resident"), ("manager.morgan", "Manager"), ("tech.taylor", "Technician"))
STAGES = ("Submitted", "Assigned", "In progress", "Awaiting resident confirmation", "Closed")
SHORT = {"Awaiting resident confirmation": "Awaiting confirmation", "In progress": "In progress"}
COPY = {
    "Resident": ("Maintenance requests", "Report an issue and follow your repair."),
    "Manager": ("Service desk", "Review incoming requests and assign the right technician."),
    "Technician": ("Assigned repairs", "Start a job, record the repair and hand it back to the resident."),
    "Administration": ("Service overview", "Housing maintenance activity across all requests."),
    "IT Support": ("Service health", "Local application and database status."),
}


def e(value):
    return escape(str(value if value is not None else ""), quote=True)


def hidden(name, value):
    return f'<input type="hidden" name="{e(name)}" value="{e(value)}">'


def options(values, selected):
    return "".join(f'<option value="{e(k)}"{" selected" if k == selected else ""}>{e(v)}</option>' for k, v in values)


def link_to(actor, ticket=""):
    query = {"actor": actor}
    if ticket:
        query["ticket"] = ticket
    return "/?" + e(urlencode(query))


def topbar(account, ticket, mobile):
    actor, role = account["account_id"], account["role"]
    if mobile:
        nav = ""
        identity = '<span class="identity-name">Alex Resident</span>'
    else:
        participants = {}
        if ticket and role in ("Manager", "Resident", "Technician"):
            try:
                current = service.get_visible_ticket(actor, ticket)
                participants = {"Resident": current["resident_id"], "Technician": current.get("assigned_technician")}
            except (KeyError, PermissionError):
                pass
        tabs = []
        for default_actor, label in PRIMARY:
            active = ' aria-current="page"' if label == role else ""
            target = actor if active else (participants.get(label) or default_actor)
            next_ticket = "" if label=="Technician" and not participants.get("Technician") else ticket
            tabs.append(f'<a{active} href="{link_to(target,next_ticket)}">{label}</a>')
        nav = '<nav class="roles" aria-label="Demo roles">' + "".join(tabs) + "</nav>"
        accounts = [a for a in service.demo_accounts() if a["active"]]
        choices = "".join(f'<a href="{link_to(a["account_id"])}">{e(a["display_name"])}</a>' for a in accounts)
        identity = f'<details class="identity"><summary aria-label="Switch demo identity">{e(account["display_name"])} <span aria-hidden="true">⌄</span></summary><div>{choices}</div></details>'
    return f"""<header class="top"><div class="top-inner"><a class="brand" href="{link_to(actor)}" aria-label="DormFix home">
    <span class="brand-mark" aria-hidden="true"><i></i></span>DormFix</a>{nav}{identity}</div></header>"""


def document(title, body):
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1"><title>{e(title)} · DormFix</title>
    <link rel="stylesheet" href="/assets/resident_guide.css"><link rel="stylesheet" href="/assets/app.css"><link rel="stylesheet" href="/assets/spaces.css">
    <script defer src="/assets/photos.js"></script><script defer src="/assets/spaces.js"></script><script defer src="/assets/app.js"></script></head>
    <body><a class="skip" href="#workspace">Skip to workspace</a>{body}</body></html>"""


def message_page(message):
    return document("Request", f'<main class="wrap" id="workspace"><h1>{e(message)}</h1><a href="/">Return to DormFix</a></main>')


def report_form(actor, draft):
    sid = draft.get("guide_sid", "")
    lang = draft.get("guide_lang", "en")
    checks = ""
    if sid:
        try:
            checks = pilot_views.checklist(pilot_store.draft_info(actor, sid), draft, lang)
        except (ValueError, PermissionError):
            sid = ""
    def input_field(name, label, placeholder, required=True):
        req = " required" if required else ""
        return f'<label>{label}<input name="{name}" maxlength="300" value="{e(draft.get(name,""))}" placeholder="{placeholder}"{req}></label>'
    cat = options(((s, s.title()) for s in SUPPORTED_CATEGORIES), draft.get("category", "general"))
    return f"""<section id="new-request"><div class="form-head"><h2>Report a repair</h2><button type="button" class="secondary small" id="load-example">Use example</button></div>
    <form method="post" action="/" enctype="multipart/form-data" data-photo-form id="report-form">
    {hidden("actor",actor)}{hidden("action","create")}{hidden("confirmed","")}{hidden("submission_key",draft.get("submission_key") or str(uuid4()))}
    {hidden("guide_sid",sid)}{hidden("guide_lang",lang)}<div id="rg-ticket-checks">{checks}</div>
    <label>What needs repair?<textarea name="description" rows="2" maxlength="2000" required placeholder="Describe the issue">{e(draft.get("description",""))}</textarea></label>
    <div class="field-pair">{input_field("building","Building","e.g. Maple Hall")}{input_field("room","Room","e.g. 204")}</div>
    <div class="field-pair"><label>Category<select name="category">{cat}</select></label>{input_field("availability","Available for entry","e.g. After 3 PM")}</div>
    <details class="minor"><summary>Photos and contact <span>Optional</span></summary>
    {photo_picker("report")}{input_field("resident_contact","Contact for the manager","Email or phone",False)}</details>
    <p class="form-error" id="review-error" role="alert" hidden></p>
    <button class="primary full" type="submit" id="review-request">Review request <span aria-hidden="true">→</span></button>
    <noscript>Enable JavaScript to review and confirm a new request.</noscript></form></section>"""


def review_dialog():
    return """<dialog id="review-dialog" aria-labelledby="review-title"><div class="dialog-head"><h2 id="review-title">Review your request</h2>
    <button type="button" class="close" id="dismiss-review" aria-label="Close review">×</button></div>
    <p>Check what the property manager will receive.</p><dl id="review-fields" class="review-fields"></dl>
    <p id="review-status" role="status"></p><div class="dialog-actions"><button type="button" id="edit-request" class="secondary">Back to edit</button>
    <button type="button" id="confirm-request" class="primary" disabled>Confirm &amp; submit</button></div></dialog>"""


def empty_queue(role):
    wording = {
        "Resident": ("No requests yet", "Your first repair will appear here after you submit it."),
        "Manager": ("The queue is clear", "New resident requests appear here for assignment."),
        "Technician": ("No assigned repairs", "Your next job appears here when the manager assigns it to you."),
    }
    title, detail = wording[role]
    return f'<div class="empty"><div class="request-icon" aria-hidden="true"><i></i></div><h3>{title}</h3><p>{detail}</p></div>'


def history(t, people):
    groups = []
    for row in t.get("history", []):
        key = (row.get("ts"), row.get("event_type"), row.get("actor_id"), row.get("notes"))
        if not groups or groups[-1] != key:
            groups.append(key)
    items = []
    for stamp, kind, author, note in reversed(groups):
        try:
            clock = datetime.fromisoformat(stamp).astimezone().strftime("%b %d, %H:%M")
        except (ValueError, TypeError):
            clock = stamp or ""
        items.append(f'<li><div><b>{e(kind)}</b><small>{e(people.get(author,author))} · {e(clock)}</small></div>{f"<p>{e(note)}</p>" if note else ""}</li>')
    return f'<details class="minor history"><summary>Activity history <span>{len(groups)}</span></summary><ol>{"".join(items)}</ol></details>'


def action_form(actor, tid, action, body, css="action-form"):
    return f'<form action="/" method="post" class="{css}">{hidden("actor",actor)}{hidden("ticket_id",tid)}{hidden("action",action)}{body}</form>'


def repair_actions(t, account, draft):
    actor, role, tid, state = account["account_id"], account["role"], t["ticket_id"], t["status"]
    def form(action, content):
        return action_form(actor, tid, action, content)
    if role == "Manager" and state in ("Submitted", "Reopened"):
        technicians = [(a["account_id"],a["display_name"]) for a in service.demo_accounts() if a["active"] and a["role"]=="Technician"]
        tech = options([("", "Select technician")] + technicians, draft.get("technician_id",""))
        priority = options([(v,v) for v in ("Routine","Normal","High")], draft.get("priority","Normal"))
        return form("assign", f'<div class="field-pair"><label>Technician<select name="technician_id" required>{tech}</select></label><label>Priority<select name="priority">{priority}</select></label></div><button class="primary">Assign technician</button>')
    if role == "Technician" and state == "Assigned":
        return form("progress", '<button class="primary">Start repair</button>')
    if role == "Technician" and state == "In progress":
        return form("complete", f'<label>Repair note<input name="note" required maxlength="1000" value="{e(draft.get("note",""))}" placeholder="What did you repair?"></label><button class="primary">Mark repair complete</button>')
    if role == "Resident" and state == "Awaiting resident confirmation":
        return '<div class="confirm-bar">' + form("resolve", '<button class="primary">Confirm resolved</button>') + '<details class="minor inline-reopen"><summary>Still needs repair</summary>' + form("unresolved",'<label>What still needs attention?<input name="reason" maxlength="1000" required placeholder="Describe what was not fixed"></label><button class="secondary">Return to manager</button>') + '</details></div>'
    if role == "Resident" and state == "Closed":
        return '<details class="minor"><summary>Reopen request</summary>' + form("reopen", '<label>Reason for reopening<input name="reason" maxlength="1000" required></label><button class="secondary">Reopen request</button>') + '</details>'
    return ""


def ticket_card(t, account, people, draft):
    from .home_views import ticket_location
    actor, role = account["account_id"], account["role"]
    tid, state = t["ticket_id"], t["status"]
    stage = 0 if state == "Reopened" else STAGES.index(state)
    owner = {"Submitted":"Property manager","Assigned":people.get(t.get("assigned_technician"),"Technician"),
             "In progress":people.get(t.get("assigned_technician"),"Technician"),"Awaiting resident confirmation":people.get(t["resident_id"],"Resident"),
             "Closed":"Complete","Reopened":"Property manager"}[state]
    step = {"Submitted":"Review and assign a technician.","Assigned":"Start the repair.","In progress":"Finish the repair and add a note.",
            "Awaiting resident confirmation":"Check the repair and confirm the outcome.","Closed":"The resident can reopen this request if the issue returns.",
            "Reopened":"Review the issue and assign the next repair."}[state]
    if state == "Closed" and any(row.get("event_type") == "Manager exception closure" for row in t.get("history", [])):
        step = "Closed by manager exception. The resident can reopen the request."
    is_my_turn = ((role == "Manager" and state in ("Submitted", "Reopened")) or
                  (role == "Technician" and state in ("Assigned", "In progress")) or
                  (role == "Resident" and state == "Awaiting resident confirmation"))
    labels = ("Reopened" if state == "Reopened" else "Reported","Assigned","In repair","Confirm","Closed")
    rail = "".join(f'<li class="{"past" if i < stage else "here" if i == stage else ""}"' +
                   (' aria-current="step"' if i == stage else '') + f'><i></i>{label}</li>' for i,label in enumerate(labels))
    extras = workflow_actions(t, actor, role, draft)
    if role == "Technician" and state in ("Assigned","In progress"):
        extras += action_form(actor, tid, "return", '<label>Reason for returning the job<input name="reason" required maxlength="1000"></label><button class="secondary">Return to manager</button>')
    extra_panel = f'<details class="minor"><summary>More options</summary>{extras}</details>' if extras else ""
    fields = [("Location",f'{t["building"]} · {t["room"]}'),("Access",t["availability"])]
    if t.get("priority"):
        fields.append(("Priority",t["priority"]))
    if role == "Manager" and t.get("resident_contact"):
        fields.append(("Contact",t["resident_contact"]))
    meta = "".join(f'<div><dt>{e(label)}</dt><dd>{e(value)}</dd></div>' for label,value in fields)
    actions = repair_actions(t, account, draft)
    location = ticket_location(t.get("location"), actor)
    photos_html = photo_gallery(t, actor)
    guide_html = pilot_views.ticket_details(tid)
    receipt = ""
    if state in ("Awaiting resident confirmation","Closed"):
        finish = next((row for row in reversed(t.get("history",[])) if row["event_type"]=="Completion note"),None)
        if finish:
            receipt = f'<div class="repair-receipt"><h4>Repair result for the resident</h4><p class="receipt-note">{e(finish.get("notes"))}</p><small>Completed by {e(people.get(finish["actor_id"],finish["actor_id"]))} · {e(finish["ts"][:10])}</small></div>'
    if state=="Reopened":
        returned = next((row for row in reversed(t.get("history",[])) if row["event_type"] in ("Returned by technician","Resident reopened")),None)
        if returned:
            label = "Repair blocked" if returned["event_type"]=="Returned by technician" else "Resident requested another repair"
            receipt = f'<div class="repair-receipt receipt-alert"><h4>{label}</h4><p class="receipt-note">{e(returned.get("notes"))}</p><small>{e(people.get(returned["actor_id"],returned["actor_id"]))} · {e(returned["ts"][:10])}</small></div>'
    turn_badge = '<span class="turn-pill">Your action</span>' if is_my_turn else ''
    handoff = f'<div class="handoff{" is-mine" if is_my_turn else ""}"><div class="handoff-top"><span>Next step</span><strong>{e(owner)}</strong>{turn_badge}</div><p>{e(step)}</p></div>'
    if state == "Awaiting resident confirmation" and (receipt or actions):
        focus_panel = f'<section class="resolution-spotlight">{receipt}{actions}</section>'
    else:
        focus_panel = receipt + actions
    main_col = handoff + focus_panel + history(t, people) + extra_panel
    aside_col = location + photos_html + guide_html
    body_html = (f'<div class="ticket-body has-aside"><div class="ticket-main">{main_col}</div><div class="ticket-aside">{aside_col}</div></div>'
                 if aside_col else f'<div class="ticket-body"><div class="ticket-main">{main_col}</div></div>')
    prio = t.get("priority")
    prio_badge = f'<span class="prio-pill prio-{e(prio.lower())}">{e(prio)}</span>' if prio else ''
    search = e(" ".join(str(t.get(k) or "") for k in ("ticket_id","description","room","building","assigned_technician")))
    return f"""<article class="ticket" id="ticket-{e(tid)}" data-search="{search}" data-state="{e(state)}">
    <div class="ticket-top"><div class="ticket-top-left"><span class="ticket-number">{e(tid)}</span>{prio_badge}</div><span class="badge state-{stage}"><i></i>{e(SHORT.get(state,state))}</span></div>
    <h3>{e(t["description"])}</h3><dl class="metadata">{meta}</dl>
    <ol class="progress" aria-label="Repair progress">{rail}</ol>
    {body_html}</article>"""


def queue(account, tickets, people, query, draft):
    role = account["role"]
    title = {"Resident":"My requests","Manager":"Request queue","Technician":"My work orders"}[role]
    filters = ""
    if len(tickets) > 1:
        opts = options([("", "All statuses")] + [(x, SHORT.get(x,x)) for x in (*STAGES,"Reopened")],"")
        filters = f'<div class="filters"><input type="search" id="filter-text" aria-label="Search requests" placeholder="Search requests"><select id="filter-state" aria-label="Filter status">{opts}</select></div>'
    focus = query.get("ticket", "") or draft.get("ticket_id", "")
    tickets.sort(key=lambda t: t["ticket_id"] != focus)
    rows=[]
    for t in tickets:
        tid,state=t["ticket_id"],t["status"]
        if draft.get("ticket_id")==tid:
            rows.append(ticket_card(t,account,people,draft));continue
        stage=0 if state=="Reopened" else STAGES.index(state)
        label=SHORT.get(state,state)
        if state=="Reopened":
            last=next((v for v in reversed(t["history"]) if v["event_type"] in ("Returned by technician","Resident reopened")),None)
            if last:label="Repair blocked" if last["event_type"]=="Returned by technician" else "Resident follow-up"
        site=t.get("location") or {}
        where=" · ".join(filter(None,[t["building"]+" "+t["room"],site.get("floor"),site.get("room_name"),site.get("code")]))
        tags=[]
        if t.get("priority"):
            tags.append(f'<span class="row-tag prio-{e(t["priority"].lower())}">{e(t["priority"])}</span>')
        if site.get("mark") or site.get("wall"):
            tags.append('<span class="row-tag">Map marked</span>')
        if t.get("photos"):
            n=len(t["photos"])
            tags.append(f'<span class="row-tag">{n} {"photos" if n>1 else "photo"}</span>')
        tag_row=f'<div class="row-tags">{"".join(tags)}</div>' if tags else ''
        search=" ".join((tid,t["description"],where,t.get("assigned_technician") or ""))
        rows.append(f'<a class="compact-row" data-state="{e(state)}" data-search="{e(search)}" href="{link_to(account["account_id"],tid)}"><div class="row-copy"><small>{e(tid)} · {e(where)}</small><strong>{e(t["description"])}</strong>{tag_row}</div><span class="badge state-{stage}"><i></i>{e(label)}</span></a>')
    return f'<section class="queue"><div class="section-heading"><h2>{title}</h2><span class="total">{len(tickets)}</span></div>{filters}{"".join(rows) or empty_queue(role)}<p id="no-matches" hidden>No matching requests.</p></section>'


def oversight(account):
    if account["role"] == "IT Support":
        health = service.support_health(account["account_id"])
        return f'<section class="panel"><h2>Local services</h2><dl class="metadata"><div><dt>Application</dt><dd>{e(health["service"]).upper()}</dd></div><div><dt>Database</dt><dd>{e(health["database"]).upper()}</dd></div></dl></section>'
    summary = service.administration_summary(account["account_id"])
    cells = [("Total requests",summary["total"]),("Unfinished",summary["unfinished"]),("Closed",summary["by_status"].get("Closed",0))]
    rows = "".join(f'<dl class="overview-item"><dt>{e(label)}</dt><dd>{value}</dd></dl>' for label,value in cells)
    details = "".join(f'<li><span>{e(SHORT.get(s,s))}</span><strong>{summary["by_status"].get(s,0)}</strong></li>' for s in (*STAGES,"Reopened"))
    return f'<div class="overview">{rows}</div><section class="panel"><h2>Requests by status</h2><ul class="status-list">{details}</ul></section>'


def workspace(account, query=None, form=None, error="", mobile=False):
    query, form = query or {}, form or {}
    actor, role = account["account_id"], account["role"]
    if query.get("ticket") and not form:
        from .home_views import page,crumbs,url
        t=service.get_visible_ticket(actor,query["ticket"])
        people={a["account_id"]:a["display_name"] for a in service.demo_accounts()}
        notice=f'<div class="notice" role="status">{e(query["msg"])}</div>' if query.get("msg") else ""
        back=crumbs([("Workspace",url("/",actor=actor)),(t["ticket_id"],"")])
        return page(account,t["ticket_id"],back+notice+'<section class="queue detail-page">'+ticket_card(t,account,people,{})+'</section>',mobile,t["ticket_id"])
    if role=="Resident" and not form and not error and query.get("flow")!="quick" and spatial.home_for(actor):
        from .home_views import resident_home
        return resident_home(account,query,mobile)
    title, sub = COPY[role]
    alert = error or query.get("msg", "")
    notice = f'<div class="notice {"failure" if error else ""}" role="status">{e(alert)}</div>' if alert else ""
    content = topbar(account, query.get("ticket", ""), mobile) + f'<main class="wrap" id="workspace"><div class="hero"><div><h1>{title}</h1><p>{sub}</p></div></div>{notice}'
    if role in ("Administration","IT Support"):
        content += oversight(account)
    else:
        tickets = service.list_visible_tickets(actor)
        people = {a["account_id"]:a["display_name"] for a in service.demo_accounts() if a["active"]}
        queue_html = queue(account,tickets,people,query,form)
        if role == "Resident":
            draft = form if form.get("action") == "create" else {}
            create = report_form(actor,draft)
            if tickets and not draft:
                create = f'<details id="new-disclosure" class="new-disclosure"><summary>Report another repair <span>＋</span></summary>{create}</details>'
            guide_open = " open" if query.get("device") else ""
            guide = f'<details class="guide-fold"{guide_open}><summary>Equipment help <span>Self-service guide</span></summary>{GUIDE}</details>'
            layout_class = "resident-layout has-tickets" if tickets and not draft else "resident-layout"
            content += f'<div class="{layout_class}"><div class="entry-column"><div class="panel">{create}</div>{guide}</div>{queue_html}</div>{review_dialog()}'
        elif role == "Manager":
            show_tools = " open" if query.get("tools") or form.get("action") == "register_asset" else ""
            content += queue_html + f'<details class="tools-fold"{show_tools}><summary>Equipment &amp; self-service <span>Labels and outcomes</span></summary>{pilot_views.manager_tools(actor,form)}</details>'
        else:
            content += queue_html
    content += '<footer>For routine housing maintenance. For an emergency, contact your housing emergency service.</footer></main>'
    if role == "Resident":
        content += '<script defer src="/assets/resident_guide.js"></script>'
    return document(title,content)
