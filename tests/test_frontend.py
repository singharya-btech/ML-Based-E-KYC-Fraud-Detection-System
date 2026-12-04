import os
import unittest
from unittest.mock import patch

from starlette.testclient import TestClient

from api import gateway_client
from app import app


class FakeResponse:
    def __init__(self, body, status_code=200):
        self.body = body
        self.status_code = status_code
        self.is_error = status_code >= 400

    def json(self):
        return self.body


class FakeAsyncClient:
    def __init__(self, response):
        self.response = response
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return None

    async def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.response


class FrontendGatewayTests(unittest.TestCase):
    def setUp(self):
        self.env_patch = patch.dict(
            os.environ,
            {
                "APP_API_TOKEN": "frontend-secret-token",
                "KYC_API_URL": "http://backend:8000",
            },
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.client = TestClient(app)

    def test_health_and_index_do_not_leak_api_token(self):
        health = self.client.get("/health")
        self.assertEqual(health.status_code, 200)
        self.assertEqual(health.json(), {"status": "ok"})

        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Identity Verification", page.text)
        self.assertIn("Continue securely with Digio", page.text)
        self.assertNotIn("frontend-secret-token", page.text)
        self.assertEqual(page.headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(page.headers.get("cache-control"), "no-store")
        self.assertIn("script-src 'nonce-", page.headers.get("content-security-policy", ""))

    def test_create_session_validates_inputs(self):
        bad_consent = self.client.post(
            "/api/sessions",
            json={"customer_identifier": "person@example.test", "document_type": "PAN", "consent": False},
        )
        self.assertEqual(bad_consent.status_code, 400)

        bad_doc = self.client.post(
            "/api/sessions",
            json={"customer_identifier": "person@example.test", "document_type": "PASSPORT", "consent": True},
        )
        self.assertEqual(bad_doc.status_code, 422)

        bad_id = self.client.post(
            "/api/sessions",
            json={"customer_identifier": "   ", "document_type": "PAN", "consent": True},
        )
        self.assertEqual(bad_id.status_code, 422)

        bad_json = self.client.post(
            "/api/sessions",
            content=b"{not-json",
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(bad_json.status_code, 400)

        oversized = self.client.post(
            "/api/sessions",
            content=b"x" * 9000,
            headers={"Content-Type": "application/json"},
        )
        self.assertEqual(oversized.status_code, 413)

    def test_create_session_and_status_proxy_with_server_token(self):
        fake_create = FakeAsyncClient(
            FakeResponse(
                {
                    "session_id": "550e8400-e29b-41d4-a716-446655440000",
                    "request_id": "KID_TEST_1",
                    "customer_identifier": "person@example.test",
                    "access_token_id": "GWT_TEST",
                    "environment": "sandbox",
                    "extra_internal_field": "should-be-stripped",
                }
            )
        )
        with patch.object(gateway_client.httpx, "AsyncClient", return_value=fake_create):
            created = self.client.post(
                "/api/sessions",
                json={"customer_identifier": " person@example.test ", "document_type": "PAN", "consent": True},
            )
        self.assertEqual(created.status_code, 200)
        body = created.json()
        self.assertEqual(body["session_id"], "550e8400-e29b-41d4-a716-446655440000")
        self.assertNotIn("extra_internal_field", body)
        self.assertNotIn("frontend-secret-token", created.text)
        method, url, kwargs = fake_create.calls[0]
        self.assertEqual(method, "POST")
        self.assertEqual(url, "http://backend:8000/api/kyc/sessions")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer frontend-secret-token")

        fake_status = FakeAsyncClient(
            FakeResponse(
                {
                    "session_id": "550e8400-e29b-41d4-a716-446655440000",
                    "document_type": "PAN",
                    "status": "approved",
                    "verified": True,
                    "final": True,
                }
            )
        )
        with patch.object(gateway_client.httpx, "AsyncClient", return_value=fake_status):
            status = self.client.get("/api/sessions/550e8400-e29b-41d4-a716-446655440000")
        self.assertEqual(status.status_code, 200)
        self.assertTrue(status.json()["verified"])
        method, url, kwargs = fake_status.calls[0]
        self.assertEqual(method, "GET")
        self.assertEqual(url, "http://backend:8000/api/kyc/sessions/550e8400-e29b-41d4-a716-446655440000")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer frontend-secret-token")

    def test_status_rejects_invalid_session_id_before_proxying(self):
        fake_client = FakeAsyncClient(FakeResponse({}))
        with patch.object(gateway_client.httpx, "AsyncClient", return_value=fake_client):
            bad = self.client.get("/api/sessions/invalid!id")
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(fake_client.calls, [])


if __name__ == "__main__":
    unittest.main()
