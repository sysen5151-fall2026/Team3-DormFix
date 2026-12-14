"""HTTP routes for the presentation app. The ticket service owns the workflow."""
import json
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlparse

from config import SUPPORTED_CATEGORIES
from frontend import views, home_views
from photo_support import parse_form
import pilot_store
import pilot_views
import resident_guide_ui
import ticket_service as service
import spatial
from ticket_store import connect


ASSETS = Path(__file__).resolve().parent / "frontend" / "assets"
CONTENT_TYPES = {
    "app.css": "text/css", "app.js": "text/javascript", "photos.js": "text/javascript",
    "resident_guide.css": "text/css", "resident_guide.js": "text/javascript",
}
CONTENT_TYPES.update({"spaces.css":"text/css","spaces.js":"text/javascript","equipment-atlas.png":"image/png"})
CONTENT_TYPES.update({"floor-"+revision+".png":"image/png" for revision in spatial.PLANS})
FORM_FIELDS = ("building", "room", "category", "availability", "resident_contact")


def review_fields(form):
    provided = {key: form.get(key, "").strip() for key in FORM_FIELDS}
    description = form.get("description", "").strip()
    if len(description) > 2000 or any(len(value) > 300 for value in provided.values()):
        raise ValueError("Shorten the description or one of the request fields.")
    if provided["category"] not in SUPPORTED_CATEGORIES:
        raise ValueError("Choose a maintenance category.")
    result = service.begin_request(description, provided, use_ai=False)
    if result["emergency_warning"]:
        raise ValueError("This may be an emergency. Contact your housing emergency service directly.")
    if result["missing_fields"]:
        labels = {"availability": "access time", "description": "description"}
        raise ValueError("Please complete: " + ", ".join(labels.get(k, k) for k in result["missing_fields"]) + ".")
    return result


def guide_attempts(form):
    if not form.get("guide_sid"):
        return None
    outcomes = {k.removeprefix("guide_step_"): v for k, v in form.items() if k.startswith("guide_step_") and v}
    checked = {k.removeprefix("guide_done_") for k, v in form.items() if k.startswith("guide_done_") and v == "yes"}
    if set(outcomes) != checked:
        raise ValueError("Choose an outcome for each troubleshooting step you selected.")
    other = form.get("guide_other_note", "").strip()
    outcome = form.get("guide_other_outcome", "")
    if other or outcome:
        outcomes["other"] = {"text": other, "outcome": outcome}
    return (form["guide_sid"], outcomes)


def check_report(actor, form):
    context = None
    info = pilot_store.draft_info(actor, form["guide_sid"], form.get("submission_key","")) if form.get("guide_sid") else None
    if form.get("report_mode") == "spatial":
        context = spatial.report_snapshot(actor, form)
        if info and info.get("device") and info["device"]["code"]!=context["code"]:
            raise ValueError("The equipment consultation belongs to another device.")
        description = context["label"] + " · " + context["issue"]
        if context["note"]:
            description += " — " + context["note"]
        form = {**form, "building":context["building"], "room":context["number"],
                "category":context["category"], "description":description}
    elif info:
        device = info.get("device")
        if device:
            asset = spatial.equipment(device["code"])
            spatial.check_access(service.require_account(actor,"Resident"), asset)
            if asset["unit"]:
                context = spatial.consultation_location(actor,asset,form.get("description",""))
                form={**form,"building":context["building"],"room":context["number"],"category":context["category"]}
    return review_fields(form), context


def apply_action(actor, form, photos):
    action = form.get("action", "")
    tid = form.get("ticket_id", "")
    note = form.get("note", "").strip()
    reason = form.get("reason", "").strip()
    if photos and action not in ("create", "upload_photos"):
        raise ValueError("Use the photo form to attach images.")
    if action == "create":
        if form.get("confirmed") != "yes" or not form.get("submission_key"):
            raise ValueError("Review and confirm this request before submitting.")
        result, context = check_report(actor, form)
        ticket = service.submit_maintenance_request(actor, result["draft"], form["submission_key"],
                    result["suggestions"], photos=photos, guide=guide_attempts(form), location=context)
        return ticket["ticket_id"], "Request submitted"
    if action == "register_asset":
        service.require_account(actor, "Manager")
        return "", "Saved equipment " + pilot_store.save_asset(form)
    if action == "assign":
        if form.get("priority") not in ("Routine", "Normal", "High"):
            raise ValueError("Choose a priority.")
        service.manager_assign(actor, tid, form.get("technician_id", ""), form["priority"])
        return tid, "Technician assigned"
    if action == "progress":
        service.technician_progress(actor, tid, note or "Repair started.")
        return tid, "Work update saved"
    if action == "complete":
        if not note:
            raise ValueError("Add a short repair note for the resident.")
        service.technician_complete(actor, tid, note)
        return tid, "Repair ready for resident confirmation"
    if action == "return":
        service.technician_return(actor, tid, reason)
        return tid, "Request returned to the manager"
    if action in ("resolve", "unresolved"):
        if action == "unresolved" and not reason:
            raise ValueError("Describe what still needs attention.")
        service.resident_confirm_resolution(actor, tid, action == "resolve", reason)
        return tid, "Request closed" if action == "resolve" else "Request reopened"
    if action == "reopen":
        service.resident_reopen(actor, tid, reason)
        return tid, "Request reopened"
    if action == "upload_photos":
        service.upload_ticket_photos(actor, tid, photos)
    elif action == "access_propose":
        service.propose_access_change(actor, tid, form.get("proposed", ""))
    elif action in ("access_coordinate", "access_accept", "access_decline"):
        token = form.get("proposal_id")
        if not token:
            raise ValueError("Refresh to see the current access proposal.")
        if action == "access_coordinate":
            service.manager_coordinate_access_change(actor, tid, form.get("option", ""), expected_id=token)
        else:
            service.resident_confirm_access_change(actor, tid, action == "access_accept", expected_id=token)
    elif action == "exception_close":
        service.require_account(actor, "Manager")
        if form.get("confirm_exception") != "yes" or not reason or not form.get("awaiting_since"):
            raise ValueError("Confirm the exception closure and enter a reason.")
        if service.get_visible_ticket(actor, tid).get("awaiting_since") != form["awaiting_since"]:
            raise ValueError("Refresh to review the current confirmation period.")
        service.manager_exception_close(actor, tid, reason=reason)
    else:
        raise ValueError("Unknown request action.")
    return tid, "Changes saved"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def mobile_resident(self):
        return self.server.mobile_demo and self.client_address[0] != self.server.server_address[0]

    def check_actor(self, actor):
        if self.mobile_resident() and actor != "resident.alex":
            raise PermissionError("Use the resident view on this device.")
        return service.require_account(actor)

    def send_content(self, code, content, kind="text/html; charset=utf-8"):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        if code == 200 and kind.startswith("text/html") and getattr(self,"chosen_actor",""):
            self.send_header("Set-Cookie","dormfix_spaces_actor="+self.chosen_actor+"; Path=/; SameSite=Lax; HttpOnly")
        self.end_headers()
        self.wfile.write(data)

    def json_result(self, code, content):
        self.send_content(code, json.dumps(content), "application/json; charset=utf-8")

    def do_GET(self):
        url = urlparse(self.path)
        query = dict((k, v[0]) for k, v in parse_qs(url.query).items())
        cookie_actor = "resident.alex"
        if not self.mobile_resident():
            try:
                saved = SimpleCookie(self.headers.get("Cookie","")).get("dormfix_spaces_actor")
                if saved: cookie_actor = saved.value
            except CookieError:
                pass
        actor = query.get("actor", cookie_actor)
        if url.path.startswith("/assets/"):
            name = url.path.removeprefix("/assets/")
            if name not in CONTENT_TYPES:
                self.send_error(404)
                return
            kind = CONTENT_TYPES[name]
            self.send_content(200, (ASSETS / name).read_bytes(), kind if kind.startswith("image/") else kind+"; charset=utf-8")
            return
        if url.path == "/_dormfix/health":
            with connect() as db:
                db.execute("SELECT 1").fetchone()
            self.json_result(200, {"edition": self.server.edition, "instance": self.server.instance, "database": "ok"})
            return
        try:
            account = self.check_actor(actor)
            self.chosen_actor = account["account_id"]
            if url.path == "/photo":
                photo = service.get_visible_photo(actor, query.get("id", ""))
                self.send_content(200, photo["content"], "image/png")
            elif url.path == "/equipment-label":
                service.require_account(actor, "Manager")
                self.send_content(200, pilot_views.label_page(query.get("code", ""), self.server.label_base))
            elif url.path == "/home":
                self.send_content(200, home_views.floor_page(account,query,self.mobile_resident()))
            elif url.path == "/asset" or (url.path == "/" and query.get("device") and query.get("flow")!="quick"):
                self.send_content(200, home_views.asset_page(account,query.get("code") or query.get("device",""),self.mobile_resident()))
            elif url.path == "/report":
                self.send_content(200, home_views.report_page(account,query,mobile=self.mobile_resident()))
            elif url.path == "/":
                self.send_content(200, views.workspace(account, query=query, mobile=self.mobile_resident()))
            elif url.path == "/favicon.ico":
                self.send_content(204, b"", "image/x-icon")
            else:
                self.send_error(404)
        except PermissionError as exc:
            self.send_content(403, views.message_page(str(exc)))
        except (ValueError, KeyError):
            self.send_content(404, views.message_page("This item is unavailable."))

    def do_POST(self):
        path = urlparse(self.path).path
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):
            self.send_error(403)
            return
        if path == "/_dormfix/guide":
            resident_guide_ui.respond(self)
            return
        if path not in ("/", "/_dormfix/check"):
            self.send_error(404)
            return
        form = {}
        photos = []
        account = None
        try:
            form, photos = parse_form(self.headers, self.rfile)
            actor = form.get("actor", "resident.alex")
            account = self.check_actor(actor)
            if path == "/_dormfix/check":
                service.require_account(actor, "Resident")
                result, context = check_report(actor,form)
                self.json_result(200, {"ready": True,"location":context,"description":result["draft"]["description"],
                                       "mark_label":spatial.mark_caption(context["mark"]) if context else ""})
                return
            tid, message = apply_action(actor, form, photos)
            query = {"actor": actor, "msg": message}
            if tid:
                query["ticket"] = tid
            elif form.get("action") == "register_asset":
                query["tools"] = "1"
            self.send_response(303)
            self.send_header("Location", "/?" + urlencode(query))
            self.end_headers()
        except (ValueError, KeyError, PermissionError) as exc:
            status = 403 if isinstance(exc, PermissionError) else 400
            message = str(exc)
            if path == "/_dormfix/check":
                self.json_result(status, {"error": message})
            elif account and form.get("report_mode")=="spatial" and form.get("action")=="create":
                if photos: message += " Select the photos again before retrying."
                try:
                    page=home_views.report_page(account,form,form=form,error=message,mobile=self.mobile_resident())
                except (ValueError,KeyError,PermissionError):
                    page=views.message_page(message)
                self.send_content(status,page)
            elif account:
                if photos:
                    message += " Select the photos again before retrying."
                self.send_content(status, views.workspace(account, form=form, error=message, mobile=self.mobile_resident()))
            else:
                self.send_content(status, views.message_page(message))
