import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from dao_governance import DaoService
from dao_governance.config import Config
from dao_governance.demo_data import seed_demo
from dao_governance.server import make_handler


class TestApi(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.svc = DaoService()
        cls.seed = seed_demo(cls.svc)
        cls.httpd = ThreadingHTTPServer(
            ("127.0.0.1", 0), make_handler(cls.svc, Config()))
        cls.port = cls.httpd.server_address[1]
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def req(self, method, path, body=None, raw=None):
        data = raw if raw is not None else (
            json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}", data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=5) as resp:
                payload = resp.read()
                try:
                    return resp.status, json.loads(payload or b"{}"), resp.headers
                except json.JSONDecodeError:
                    return resp.status, payload.decode(), resp.headers
        except urllib.error.HTTPError as e:
            payload = e.read()
            try:
                return e.code, json.loads(payload or b"{}"), e.headers
            except json.JSONDecodeError:
                return e.code, payload.decode(), e.headers

    def test_health_and_security_headers(self):
        code, body, headers = self.req("GET", "/health")
        self.assertEqual(code, 200)
        self.assertEqual(body["status"], "ok")
        self.assertEqual(headers.get("X-Content-Type-Options"), "nosniff")
        self.assertEqual(headers.get("X-Frame-Options"), "DENY")
        self.assertIn("default-src 'self'",
                      headers.get("Content-Security-Policy"))

    def test_ui_served_with_escaping_helper(self):
        code, body, _ = self.req("GET", "/")
        self.assertEqual(code, 200)
        self.assertIn("DAO Governance", body)
        self.assertIn("const esc=", body)

    def test_members_proposals_treasury_endpoints(self):
        code, members, _ = self.req("GET", "/api/members")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(members), 6)
        code, proposals, _ = self.req("GET", "/api/proposals?status=active")
        self.assertTrue(all(p["status"] == "active" for p in proposals))
        code, treasury, _ = self.req("GET", "/api/treasury")
        self.assertEqual(treasury["balance"], 9500)

    def test_create_member_delegate_and_vote_flow(self):
        code, member, _ = self.req(
            "POST", "/api/members",
            {"name": "API Member", "token_balance": 10})
        self.assertEqual(code, 201)
        alice_id = self.seed["members"][0]
        code, view, _ = self.req(
            "POST", f"/api/members/{member['id']}/delegate",
            {"delegate_to": alice_id})
        self.assertEqual(code, 200)
        self.assertEqual(view["voting_power"], 0)
        active_id = self.seed["proposals"][-1]
        bob_id = self.seed["members"][1]
        code, proposal, _ = self.req(
            "POST", f"/api/proposals/{active_id}/vote",
            {"member_id": bob_id, "choice": "abstain"})
        self.assertEqual(code, 200)
        self.assertGreater(proposal["tally"]["abstain"], 0)

    def test_validation_and_not_found(self):
        code, _, _ = self.req("POST", "/api/members", {"name": ""})
        self.assertEqual(code, 422)
        code, _, _ = self.req("GET", "/api/proposals/prop_nope")
        self.assertEqual(code, 404)
        code, _, _ = self.req("GET", "/api/nope")
        self.assertEqual(code, 404)

    def test_nan_and_oversized_body_rejected(self):
        code, _, _ = self.req(
            "POST", "/api/members",
            raw=b'{"name": "X", "token_balance": NaN}')
        self.assertEqual(code, 422)
        code, _, _ = self.req(
            "POST", "/api/members",
            raw=b'{"name": "' + b"x" * 300000 + b'"}')
        self.assertEqual(code, 422)

    def test_analytics_endpoint(self):
        code, analytics, _ = self.req("GET", "/api/analytics")
        self.assertEqual(code, 200)
        self.assertIn("avg_participation_pct", analytics)
        self.assertIn("parameters", analytics)


if __name__ == "__main__":
    unittest.main()
