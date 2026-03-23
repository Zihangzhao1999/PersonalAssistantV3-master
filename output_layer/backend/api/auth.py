from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from typing import Any

from common.config import load_output_layer_settings
from common.utils import stable_hash, utc_now


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))


def hash_password(password: str, salt: str) -> str:
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return digest.hex()


def generate_password_salt(user_id: str) -> str:
    return stable_hash(f"{user_id}:{utc_now().isoformat()}:{os.urandom(16).hex()}")[:32]


def issue_token(user_id: str, email: str | None = None) -> str:
    settings = load_output_layer_settings()
    issued_at = int(utc_now().timestamp())
    payload = {
        "sub": user_id,
        "email": email,
        "iat": issued_at,
        "exp": issued_at + settings.jwt_expiration_minutes * 60,
    }
    header = {"alg": "HS256", "typ": "JWT"}
    header_segment = _b64url_encode(json.dumps(header, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    payload_segment = _b64url_encode(json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
    signature = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_segment}.{payload_segment}.{_b64url_encode(signature)}"


def authenticate(token: str | None) -> dict[str, Any]:
    if not token:
        return {"authenticated": False, "token_present": False}
    settings = load_output_layer_settings()
    try:
        header_segment, payload_segment, signature_segment = token.split(".", 2)
        signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
        expected_signature = hmac.new(settings.jwt_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
        if not hmac.compare_digest(_b64url_encode(expected_signature), signature_segment):
            return {"authenticated": False, "token_present": True, "error": "invalid_signature"}
        payload = json.loads(_b64url_decode(payload_segment).decode("utf-8"))
    except Exception:
        return {"authenticated": False, "token_present": True, "error": "invalid_token"}

    if int(payload.get("exp", 0)) < int(utc_now().timestamp()):
        return {"authenticated": False, "token_present": True, "error": "token_expired"}
    return {
        "authenticated": True,
        "token_present": True,
        "user_id": payload.get("sub"),
        "email": payload.get("email"),
        "exp": payload.get("exp"),
    }


def bearer_token_from_headers(headers: dict[str, str] | Any) -> str | None:
    authorization = None
    if isinstance(headers, dict):
        authorization = headers.get("Authorization") or headers.get("authorization")
    else:
        authorization = headers.get("Authorization") or headers.get("authorization")
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value:
        return None
    return value.strip()
