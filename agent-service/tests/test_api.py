import unittest

import helpers

try:
    from fastapi.testclient import TestClient

    from agent_service.api.app import create_app
    from agent_service.governance.auth import ApiKeyAuthenticator, generate_key
    HAVE = True
except ImportError:
    HAVE = False


@unittest.skipUnless(HAVE, "fastapi not installed")
class TestApi(unittest.TestCase):
    def setUp(self):
        self.t = {}
        entries = []
        for pid, ptype, role in [("e", "human", "engineer"), ("a", "human", "approver"), ("s", "service", "service")]:
            tok, h = generate_key()
            self.t[pid] = tok
            entries.append({"id": pid, "type": ptype, "roles": [role], "key_sha256": h})
        self.c = TestClient(create_app(helpers.Settings(env="test", db_path=":memory:"), authenticator=ApiKeyAuthenticator(entries)))

    def h(self, k): return {"authorization": f"Bearer {self.t[k]}"}

    def test_auth_and_flow(self):
        self.assertEqual(self.c.get("/api/v1/agent/tools").status_code, 401)
        self.assertEqual(self.c.get("/api/v1/health").status_code, 200)
        r = self.c.post("/api/v1/agent/runs", json={"experiment_id": "exp_normal"}, headers=self.h("e"))
        self.assertEqual(r.status_code, 202)
        self.assertEqual(self.c.post("/api/v1/agent/runs", json={"experiment_id": "x; drop"}, headers=self.h("e")).status_code, 422)
        for principal in ("s", "a"):
            response = self.c.post(
                "/api/v1/agent/recommendations/rec_x/decision",
                json={"decision": "APPROVED", "rationale": "long enough text"},
                headers=self.h(principal),
            )
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["code"], "BACKEND_APPROVAL_ONLY")
