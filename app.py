"""Lightweight ASGI frontend gateway for Digio's hosted E-KYC flow."""

import json
import logging
import secrets
from pathlib import Path

from dotenv import load_dotenv
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from api.frontend_ui import render_kyc_page
from api.gateway_client import KycGatewayError, create_session, get_session_status

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)

logging.basicConfig(
    level=logging.INFO,
    format="[%(asctime)s: %(levelname)s: %(module)s]: %(message)s",
)

_MAX_REQUEST_BYTES = 8 * 1024
_ALLOWED_DOCUMENT_TYPES = {"PAN", "AADHAAR"}


async def index(_request: Request) -> HTMLResponse:
    nonce = secrets.token_urlsafe(16)
    csp = (
        f"default-src 'self'; "
        f"script-src 'nonce-{nonce}' https://ext.digio.in https://app.digio.in; "
        f"style-src 'self' 'unsafe-inline'; "
        f"img-src 'self' data: https://*.digio.in; "
        f"font-src 'self' data: https://*.digio.in; "
        f"frame-src https://*.digio.in; "
        f"connect-src 'self' https://*.digio.in; "
        f"object-src 'none'; "
        f"base-uri 'none'; "
        f"form-action 'self'"
    )
    return HTMLResponse(
        render_kyc_page(nonce),
        headers={
            "Content-Security-Policy": csp,
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
            "Referrer-Policy": "no-referrer",
            "Cache-Control": "no-store",
        },
    )


async def health(_request: Request) -> JSONResponse:
    return JSONResponse({"status": "ok"})


async def api_create_session(request: Request) -> JSONResponse:
    body = await request.body()
    if len(body) > _MAX_REQUEST_BYTES:
        return JSONResponse({"detail": "Request payload is too large"}, status_code=413)
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JSONResponse({"detail": "Invalid JSON payload"}, status_code=400)
    if not isinstance(payload, dict):
        return JSONResponse({"detail": "Invalid JSON payload"}, status_code=400)

    customer_identifier = payload.get("customer_identifier")
    document_type = payload.get("document_type")
    consent = payload.get("consent")

    if not isinstance(customer_identifier, str) or not customer_identifier.strip():
        return JSONResponse({"detail": "Enter a valid email address or phone number"}, status_code=422)
    if document_type not in _ALLOWED_DOCUMENT_TYPES:
        return JSONResponse({"detail": "Document type must be PAN or AADHAAR"}, status_code=422)
    if consent is not True:
        return JSONResponse({"detail": "Explicit KYC consent is required"}, status_code=400)

    try:
        session = await create_session(customer_identifier.strip(), document_type)
    except KycGatewayError as exc:
        logging.warning("Could not start Digio KYC session: %s", exc)
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)
    return JSONResponse(session)


async def api_read_session(request: Request) -> JSONResponse:
    session_id = request.path_params["session_id"]
    try:
        status = await get_session_status(session_id)
    except KycGatewayError as exc:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)
    return JSONResponse(status)


app = Starlette(
    routes=[
        Route("/", index, methods=["GET"]),
        Route("/health", health, methods=["GET"]),
        Route("/api/sessions", api_create_session, methods=["POST"]),
        Route("/api/sessions/{session_id}", api_read_session, methods=["GET"]),
    ]
)
