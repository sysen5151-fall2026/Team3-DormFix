"""Acceptance checks for unit navigation, equipment histories and marked repairs."""
import json
import unittest
from urllib.parse import parse_qs, urlencode, urlparse
from uuid import uuid4

import test_presentation as original
import spatial
import ticket_service
import ticket_store


class SpatialFlow(unittest.TestCase):
    setUp = original.PresentationFlow.setUp
    stop_server = original.PresentationFlow.stop_server
    request = original.PresentationFlow.request

    def path(self, route, **fields):
        return route + "?" + urlencode(fields)

    def page(self, route, **fields):
        code, _, html = self.request(path=self.path(route, **fields))
        self.assertEqual(code, 200)
        return html

    def report(self, **changes):
        fields = dict(actor="resident.alex", action="create", confirmed="yes", submission_key=uuid4().hex,
                      report_mode="spatial", unit="maple-204", level="0", area="kitchen", plan_version="one-v1",
                      equipment="DFX-201", part="", symptom="Will not drain", spatial_note="Water left after cycle.",
                      entry_choice="present", availability="Friday after 4 PM")
        fields.update(changes)
        return fields

    def create(self, fields):
        code, location, body = self.request("POST", "/", fields)
        self.assertEqual(code, 303, body[-600:])
        return parse_qs(urlparse(location).query)["ticket"][0]

    def action(self, actor, action, tid, **other):
        code, _, body = self.request("POST", "/", dict(actor=actor, action=action, ticket_id=tid, **other))
        self.assertEqual(code, 303, body[-600:])

    def test_gallery_plans_and_installed_equipment(self):
        gallery = self.page("/", actor="resident.alex")
        for home in spatial.HOMES.values():
            self.assertIn(home["label"] + " furnished floor plan", gallery)
            for level, (floor, version) in enumerate(home["floors"]):
                fields = dict(actor=home["resident"], unit=home["id"], level=level)
                screen = self.page("/home", **fields)
                self.assertIn("floor-" + version + ".png", screen)
                for room, label, _, _ in spatial.PLANS[version]["rooms"]:
                    detail = self.page("/home", **fields, area=room)
                    self.assertIn("Fixtures &amp; surfaces", detail)
                    self.assertIn(label.replace("&","&amp;"), detail)
        self.assertEqual(len({row[3] for row in spatial.CATALOG["installed"]}), 18)
        self.assertEqual(len(spatial.PLANS), 4)
        one = self.page("/asset", actor="resident.alex", code="DFX-201")
        self.assertIn("Sample service record", one)
        self.assertIn("WDF520PADM", one)
        studio = self.page("/asset", actor="resident.sam", code="MH108-DW1")
        self.assertNotIn("Sample service record", studio)
        self.assertEqual(self.request(path=self.path("/asset", actor="resident.alex", code="CH01-DW1"))[0], 403)
        self.assertEqual(self.request(path=self.path("/home", actor="resident.alex", unit="cedar-01"))[0], 403)
        self.assertIn("/asset?code=DFX-201", self.page("/equipment-label", actor="manager.morgan", code="DFX-201"))
        self.assertIn("Equipment record", self.page("/", device="DFX-201"))

    def test_equipment_status_receipt_reopen_and_repeat_submission(self):
        fields = self.report()
        status, _, body = self.request("POST", "/_dormfix/check", fields)
        self.assertEqual(status, 200)
        preview = json.loads(body)["location"]
        self.assertEqual(preview["code"], "DFX-201")
        self.assertEqual(ticket_store.list_tickets(), [])
        tid = self.create(fields)
        self.assertEqual(self.create(fields), tid)
        self.assertEqual(len(ticket_store.events(tid)), 1)
        self.assertEqual(spatial.saved_location(tid), preview)
        self.assertIn(tid, self.page("/asset", actor="resident.alex", code="DFX-201"))
        other = self.page("/asset", actor="manager.morgan", code="MH108-DW1")
        self.assertNotIn(tid, other)
        self.assertEqual(self.request(path=self.path("/asset", actor="tech.taylor", code="DFX-201"))[0], 403)
        self.action("manager.morgan", "assign", tid, technician_id="tech.taylor", priority="Normal")
        assigned = self.page("/asset", actor="tech.taylor", code="DFX-201")
        self.assertIn(tid, assigned)
        self.action("tech.taylor", "progress", tid)
        result = "Cleared the drain filter and tested the cycle."
        self.action("tech.taylor", "complete", tid, note=result)
        receipt = self.page("/", actor="resident.alex", ticket=tid)
        self.assertIn("Repair result for the resident", receipt)
        self.assertIn(result, receipt)
        self.action("resident.alex", "resolve", tid)
        asset = self.page("/asset", actor="resident.alex", code="DFX-201")
        self.assertIn(result, asset.split("Service history", 1)[1])
        self.action("resident.alex", "reopen", tid, reason="Pooling again.")
        self.assertIn(tid, self.page("/asset", actor="resident.alex", code="DFX-201").split("Service history", 1)[0])
        ticket_service.initialize()
        self.assertEqual(spatial.saved_location(tid), preview)
        self.assertEqual(len(ticket_store.list_tickets()), 1)

    def test_wall_outline_and_fixture_rules(self):
        mark = {"kind":"area", "points":[[0.71,0.2],[0.95,0.23],[0.9,0.48],[0.7,0.44]]}
        wall = self.report(actor="resident.jamie", unit="cedar-01", level="1", area="main", plan_version="house-upper-v1",
                           part="wall", equipment="", symptom="Peeling paint", spatial_note="Lifted near the skirting.",
                           wall_side="right", wall_height="low", map_mark=json.dumps(mark))
        for change in ({"plan_version":"house-ground-v1"}, {"area":"kitchen"}, {"symptom":"Other issue","spatial_note":""},
                       {"equipment":"CH01-LT2"}, {"map_mark":json.dumps({"kind":"point","points":[[1.1,0.5]]})}):
            self.assertEqual(self.request("POST", "/_dormfix/check", {**wall,**change})[0], 400)
        self.assertEqual(ticket_store.list_tickets(), [])
        tid = self.create(wall)
        self.assertEqual(self.request("POST", "/", {**wall,"wall_side":"left"})[0], 400)
        self.action("manager.morgan", "assign", tid, technician_id="tech.taylor", priority="Routine")
        for actor in ("resident.jamie","manager.morgan","tech.taylor"):
            page = self.page("/", actor=actor, ticket=tid)
            self.assertIn("Right wall on plan", page)
            self.assertIn("Outlined damage", page)
            self.assertIn("Near the floor", page)
            self.assertIn("house-upper-v1", page)
        self.assertEqual(spatial.saved_location(tid)["mark"], mark)
        self.assertNotIn(tid, self.page("/asset", actor="resident.jamie", code="CH01-LT2"))
        self.action("tech.taylor", "return", tid, reason="Access is needed.")
        self.assertIn("Repair blocked", self.page("/", actor="manager.morgan", ticket=tid))
        pin = self.report(unit="maple-108", actor="resident.sam", plan_version="studio-v1",
                          part="unknown", equipment="", symptom="Water leak, source unknown",
                          map_mark=json.dumps({"kind":"point","points":[[0.85,0.85]]}))
        leak = self.create(pin)
        self.assertIn("Bottom right of room plan", self.page("/", actor="resident.sam", ticket=leak))

    def guide_draft(self):
        sid = uuid4().hex
        args = dict(actor="resident.alex", sid=sid, device="DFX-201", choice="dishwasher", state="", lang="en")
        code, _, _ = self.request("POST", "/_dormfix/guide", payload=args)
        self.assertEqual(code, 200)
        code, _, body = self.request("POST", "/_dormfix/guide", payload=dict(op="draft",actor="resident.alex",sid=sid))
        self.assertEqual(code, 200)
        self.assertIn("DFX-201", body)
        return sid

    def test_legacy_equipment_handoff_and_later_migration(self):
        sid = self.guide_draft()
        quick = dict(actor="resident.alex",action="create",confirmed="yes",submission_key="legacy-guide",
                     guide_sid=sid, description="Dishwasher stops mid-cycle.", category="appliances",
                     building="Maple Hall", room="204",availability="After 3 PM")
        tid = self.create(quick)
        self.assertEqual(self.create(quick), tid)
        actual = spatial.saved_location(tid)
        self.assertEqual(actual["code"], "DFX-201")
        self.assertEqual(actual["entry"], "")
        # A database made by the previous edition had a guide link but no location table.
        with ticket_store.connect() as db:
            db.execute("DELETE FROM ticket_locations WHERE ticket_id=?", (tid,))
        ticket_service.initialize()
        self.assertEqual(spatial.saved_location(tid), actual)
        sid = self.guide_draft()
        bad = self.report(guide_sid=sid, equipment="MH204-FR1", symptom="Not cooling")
        self.assertEqual(self.request("POST", "/", bad)[0], 400)
        self.assertEqual(len(ticket_store.list_tickets()), 1)
        good = self.report(guide_sid=sid, guide_done_door="yes", guide_step_door="unchanged")
        guided = self.create(good)
        self.assertIn("Issue persists", self.page("/", actor="manager.morgan", ticket=guided))
        self.assertEqual(self.create(good), guided)

    def test_manager_registers_equipment_in_a_specific_room(self):
        fields = dict(actor="manager.morgan", action="register_asset", code="DEMO-LAMP-11", topic="lamp",
                      brand="Demo", model="Round test", manual="", profile="reference", placement="cedar-01|1|main")
        self.assertEqual(self.request("POST", "/", fields)[0], 303)
        self.assertIn("DEMO-LAMP-11", self.page("/home", actor="resident.jamie", unit="cedar-01",level="1",area="main"))
        registered = self.page("/asset", actor="resident.jamie", code="DEMO-LAMP-11")
        self.assertIn("Upper floor", registered)
        self.assertNotIn("Troubleshoot first", registered)
        self.assertEqual(self.request("POST", "/", {**fields,"edit_code":"DEMO-LAMP-11","topic":"fan"})[0], 400)
        self.assertEqual(spatial.equipment("DEMO-LAMP-11")["kind"], "lamp")


if __name__ == "__main__":
    unittest.main(verbosity=2)
