import json
import threading
import unittest
import urllib.error
import urllib.request

from fillguard.coverage.service import temp_db
from fillguard.httpapi import build_server
from fillguard.workbench import Workbench


class TestHTTPAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = temp_db()
        cls.wb = Workbench(cls.path)
        cls.server = build_server(cls.wb, "127.0.0.1", 0)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.wb.configure({"tare": 100, "zero_drift": -5, "target": 905})

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.wb.close()

    def _url(self, path):
        return f"http://127.0.0.1:{self.port}{path}"

    def _get(self, path):
        with urllib.request.urlopen(self._url(path)) as resp:
            return resp.status, json.loads(resp.read())

    def _post(self, path, body):
        req = urllib.request.Request(
            self._url(path),
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read())

    def test_health_and_status(self):
        status, body = self._get("/healthz")
        self.assertEqual(status, 200)
        self.assertEqual(body, {"status": "ok"})
        status, body = self._get("/status")
        self.assertEqual(status, 200)
        self.assertTrue(body["chain"]["ok"])

    def test_op_envelope_and_direct_action_routes(self):
        status, body = self._post(
            "/op", {"action": "upload", "data": {"batch_id": "H1", "gross": [1000]}}
        )
        self.assertEqual(status, 200)
        self.assertEqual(body["status"], "uploaded")
        snapshot_id = body["snapshot"]["snapshot_id"]

        status, body = self._post("/op/release", {"batch_id": "H1"})
        self.assertEqual(status, 200)
        self.assertEqual(body["policy"], "settled-lock")

        status, body = self._get(f"/snapshot/{snapshot_id}")
        self.assertEqual(status, 200)
        self.assertEqual(body["snapshot"]["snapshot_id"], snapshot_id)

    def test_error_status_codes(self):
        code, body = self._post("/op", {"action": "release", "data": {"batch_id": "NOPE"}})
        self.assertEqual(code, 409)
        self.assertEqual(body["error"], "StateConflictError")

        code, body = self._post("/op/upload", {"batch_id": "H2", "gross": []})
        self.assertEqual(code, 400)
        self.assertEqual(body["error"], "ValidationError")

        code, body = self._post("/op", {"action": "ghost"})
        self.assertEqual(code, 400)

        req = urllib.request.Request(
            self._url("/op"),
            data=b"not-json",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            urllib.request.urlopen(req)
            self.fail("expected HTTPError")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 400)

    def test_audit_route_lists_chain_entries(self):
        # Self-contained: do not rely on execution order of sibling tests.
        self._post(
            "/op",
            {
                "action": "upload",
                "data": {"batch_id": "HAUDIT", "gross": [1000, 1002]},
            },
        )
        self._post("/op/release", {"batch_id": "HAUDIT"})
        code, body = self._get("/audit")
        self.assertEqual(code, 200)
        events = {e["event"] for e in body["entries"]}
        self.assertIn("line.configured", events)
        self.assertIn("batch.released", events)

    def test_unknown_route_404(self):
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(self._url("/nope"))
        self.assertEqual(ctx.exception.code, 404)
