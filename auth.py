import base64
from dataclasses import dataclass
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from typing import Any
import uuid

logger = logging.getLogger(__name__)

AUTH_COOKIE_NAME = "tb_auth"
GUEST_COOKIE_NAME = "tb_guest"
JWT_TTL_SECONDS = int(os.getenv("JWT_TTL_SECONDS", str(7 * 24 * 3600)))
GUEST_COOKIE_TTL_SECONDS = 90 * 24 * 3600
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() in ("1", "true", "yes")


def _get_secret_key() -> bytes:
    secret = os.getenv("AUTH_SECRET_KEY")
    if secret:
        return secret.encode("utf-8")

    # Deterministic fallback for local development when AUTH_SECRET_KEY is not configured.
    seed = os.getenv("DATABASE_URL") or "travelbuddy-local-dev-secret-change-me"
    return hashlib.sha256(f"travelbuddy:{seed}".encode("utf-8")).digest()


# =========================
# Password Hashing (scrypt)
# =========================


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${base64.urlsafe_b64encode(salt).decode()}${base64.urlsafe_b64encode(derived).decode()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_b64, hash_b64 = stored_hash.split("$", 2)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64.encode("ascii"))
        expected = base64.urlsafe_b64decode(hash_b64.encode("ascii"))
    except Exception:
        return False

    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=16384,
        r=8,
        p=1,
        dklen=len(expected),
    )
    return hmac.compare_digest(derived, expected)


# =========================
# HS256 JWT Helpers
# =========================


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode((data + padding).encode("ascii"))


def create_access_token(
    user_id: str,
    email: str,
    name: str,
    ttl_seconds: int = JWT_TTL_SECONDS,
) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "name": name,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":")).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(_get_secret_key(), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            return None
        header_b64, payload_b64, sig_b64 = parts

        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(
            _get_secret_key(), signing_input, hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None

        header = json.loads(_b64url_decode(header_b64))
        if header.get("alg") != "HS256":
            return None

        payload = json.loads(_b64url_decode(payload_b64))
        if int(payload.get("exp", 0)) <= int(time.time()):
            return None
        if not payload.get("sub"):
            return None

        return payload
    except Exception:
        return None


# =========================
# Signed Guest Session Cookie
# =========================


def create_guest_cookie_value(guest_id: str | None = None) -> tuple[str, str]:
    gid = guest_id or f"guest_{uuid.uuid4().hex}"
    sig = _b64url_encode(
        hmac.new(_get_secret_key(), gid.encode("utf-8"), hashlib.sha256).digest()
    )
    return gid, f"{gid}.{sig}"


def verify_guest_cookie_value(cookie_value: str | None) -> str | None:
    if not cookie_value or "." not in cookie_value:
        return None
    try:
        gid, provided_sig = cookie_value.rsplit(".", 1)
        if not gid.startswith("guest_") or len(gid) < 12:
            return None
        expected_sig = _b64url_encode(
            hmac.new(_get_secret_key(), gid.encode("utf-8"), hashlib.sha256).digest()
        )
        if not hmac.compare_digest(expected_sig, provided_sig):
            return None
        return gid
    except Exception:
        return None


@dataclass
class OwnerContext:
    owner_id: str
    is_authenticated: bool
    user: dict[str, Any] | None
    guest_id: str | None
    new_guest_cookie: str | None = None


def resolve_owner_from_cookies(cookies: dict[str, str]) -> OwnerContext:
    """Resolve current owner from HttpOnly JWT auth cookie or signed guest session cookie."""
    auth_token = cookies.get(AUTH_COOKIE_NAME)
    guest_id = verify_guest_cookie_value(cookies.get(GUEST_COOKIE_NAME))

    if auth_token:
        payload = decode_access_token(auth_token)
        if payload:
            user = {
                "id": payload["sub"],
                "email": payload.get("email", ""),
                "name": payload.get("name", ""),
            }
            return OwnerContext(
                owner_id=user["id"],
                is_authenticated=True,
                user=user,
                guest_id=guest_id,
                new_guest_cookie=None,
            )

    if guest_id:
        return OwnerContext(
            owner_id=guest_id,
            is_authenticated=False,
            user=None,
            guest_id=guest_id,
            new_guest_cookie=None,
        )

    new_gid, signed_cookie = create_guest_cookie_value()
    return OwnerContext(
        owner_id=new_gid,
        is_authenticated=False,
        user=None,
        guest_id=new_gid,
        new_guest_cookie=signed_cookie,
    )
