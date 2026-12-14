"""Run with python -m unittest discover -s tests -v from the repository root."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import parse_qs, urlencode, urlparse
import unittest


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import ticket_store
import ticket_service
from server import Handler


class PresentationFlow(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.original_db = ticket_store.DB_PATH
        ticket_store.DB_PATH = Path(self.temp.name) / "check.sqlite3"
        self.addCleanup(setattr, ticket_store, "DB_PATH", self.original_db)
        ticket_service.initialize()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.mobile_demo = False
        self.server.edition = "test"
        self.server.instance = "test"
        self.server.label_base = f"http://127.0.0.1:{self.server.server_port}"
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, method="GET", path="/", fields=None, payload=None):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        try:
            body = json.dumps(payload) if payload is not None else urlencode(fields or {})
            content_type = "application/json" if payload is not None else "application/x-www-form-urlencoded"
            conn.request(method, path, body if method=="POST" else None, {"Content-Type":content_type})
            reply = conn.getresponse()
            return reply.status, reply.getheader("Location"), reply.read().decode("utf-8")
        finally:
            conn.close()

    def test_ticket_through_all_roles_and_reopen(self):
        draft = dict(actor="resident.alex", action="create", description="Water is leaking under the kitchen sink.",
                     building="Maple Hall", room="204", category="plumbing", availability="After 3 PM", submission_key="one-report")
        self.assertEqual(self.request("POST","/_dormfix/check",draft)[0],200)
        self.assertEqual(ticket_store.list_tickets(), [])
        self.assertEqual(self.request("POST","/",draft)[0],400)
        draft["confirmed"]="yes"
        with ThreadPoolExecutor(max_workers=3) as executor:
            receipts = list(executor.map(lambda _: self.request("POST","/",draft), range(3)))
        self.assertTrue(all(code==303 for code,_,_ in receipts))
        tid = parse_qs(urlparse(receipts[0][1]).query)["ticket"][0]
        self.assertEqual(len(ticket_store.list_tickets()),1)
        self.assertEqual(len(ticket_store.events(tid)),1)
        steps = [
            ("manager.morgan","assign",{"technician_id":"tech.taylor","priority":"Normal"},"Assigned"),
            ("tech.taylor","progress",{},"In progress"),
            ("tech.taylor","complete",{"note":"Replaced the seal and tested the drain."},"Awaiting resident confirmation"),
            ("resident.alex","resolve",{},"Closed"),
            ("resident.alex","reopen",{"reason":"The leak returned."},"Reopened"),
        ]
        for actor,action,extra,state in steps:
            fields = dict(actor=actor,action=action,ticket_id=tid,**extra)
            code,redirect,_ = self.request("POST","/",fields)
            self.assertEqual(code,303)
            self.assertIn(tid,redirect)
            self.assertEqual(ticket_store.get_ticket(tid)["status"],state)
        ticket_service.initialize()
        self.assertEqual(ticket_store.get_ticket(tid)["status"],"Reopened")
        events = [row["event_type"] for row in ticket_store.events(tid)]
        self.assertIn("Completion note",events)
        self.assertIn("Resident confirmed resolution",events)
        self.assertIn("Resident reopened",events)

    def test_workspace_assets_and_equipment_guide(self):
        for actor in ("resident.alex","manager.morgan","tech.taylor","admin.housing","it.support"):
            code,_,html = self.request(path="/?"+urlencode({"actor":actor}))
            self.assertEqual(code,200)
            self.assertNotIn("Model → Product",html)
            self.assertNotIn("Speaker notes",html)
        for asset in ("app.css","app.js","photos.js","resident_guide.js","resident_guide.css"):
            self.assertEqual(self.request(path="/assets/"+asset)[0],200)
        code,_,raw=self.request("POST","/_dormfix/guide",payload={"actor":"resident.alex","op":"lookup","code":"DFX-201"})
        self.assertEqual(code,200)
        self.assertEqual(json.loads(raw)["device"]["code"],"DFX-201")
        code,_,label=self.request(path="/equipment-label?actor=manager.morgan&code=DFX-201")
        self.assertEqual(code,200)
        self.assertIn("DFX-201",label)
        self.assertIn("<svg",label)
        self.assertEqual(ticket_store.list_tickets(),[])

    def test_role_tabs_follow_the_selected_ticket_participants(self):
        draft = dict(actor="resident.sam", action="create", confirmed="yes", description="Sink is dripping.",
                     building="North Hall", room="201", category="plumbing", availability="After 4 PM", submission_key="sam-issue")
        code, location, _ = self.request("POST", "/", draft)
        self.assertEqual(code, 303)
        tid = parse_qs(urlparse(location).query)["ticket"][0]
        code, location, _ = self.request("POST", "/", dict(actor="manager.morgan", action="assign", ticket_id=tid,
                                                            technician_id="tech.jordan", priority="Normal"))
        self.assertEqual(code, 303)
        html = self.request(path=location)[2]
        self.assertIn(f'href="/?actor=tech.jordan&amp;ticket={tid}">Technician</a>', html)
        self.assertIn(f'href="/?actor=resident.sam&amp;ticket={tid}">Resident</a>', html)


if __name__=="__main__":
    unittest.main(verbosity=2)
