"""Async server-to-server client from the web frontend to the private FastAPI gateway."""

import os
import re
from typing import Any

import httpx

_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")


class KycGatewayError(RuntimeError):
    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _gateway_config() -> tuple[str, str]:
    api_base = os.getenv("KYC_API_URL", "http://127.0.0.1:8000").rstrip("/")
    app_token = os.getenv("APP_API_TOKEN", "")
    if not app_token:
        raise KycGatewayError("The KYC API connection is not configured", status_code=503)
    return api_base, app_token


async def _request(method: str, path: str, **kwargs: Any) -> dict[str, Any]:
    api_base, app_token = _gateway_config()
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=5.0)) as client:
            response = await client.request(
                method,
                f"{api_base}{path}",
                headers={"Authorization": f"Bearer {app_token}"},
                **kwargs,
            )
        if response.is_error:
            try:
                detail = response.json().get("detail", "KYC provider request failed")
            except ValueError:
                detail = "KYC provider request failed"
            raise KycGatewayError(str(detail), status_code=response.status_code)
        result = response.json()
        if not isinstance(result, dict):
            raise KycGatewayError("KYC API returned an invalid response", status_code=502)
        return result
    except httpx.HTTPError as exc:
        raise KycGatewayError(
            "The KYC API is unavailable. Check that FastAPI is running.",
            status_code=503,
        ) from exc


async def create_session(customer_identifier: str, document_type: str) -> dict[str, Any]:
    result = await _request(
        "POST",
        "/api/kyc/sessions",
        json={
            "customer_identifier": customer_identifier,
            "document_type": document_type,
            "consent": True,
        },
    )
    required = ("session_id", "request_id", "customer_identifier", "environment")
    if any(not isinstance(result.get(key), str) for key in required):
        raise KycGatewayError("KYC API returned incomplete session data", status_code=502)
    return {
        "session_id": result["session_id"],
        "request_id": result["request_id"],
        "customer_identifier": result["customer_identifier"],
        "access_token_id": result.get("access_token_id"),
        "environment": result["environment"],
    }


async def get_session_status(session_id: str) -> dict[str, Any]:
    if not _SESSION_ID_RE.fullmatch(session_id):
        raise KycGatewayError("Invalid verification session identifier", status_code=400)
    return await _request("GET", f"/api/kyc/sessions/{session_id}")
