"""Who is calling, and what may they do?

Two ways to sign in are supported, chosen by AUTH_MODE:

    clerk   sessions are issued by Clerk and verified here (default when CLERK_SECRET_KEY is set)
    local   sessions are issued by POST /api/auth/login for accounts in User Management.
            Works without internet access; default when no Clerk key is configured
    both    accept either

A person's role is decided on the server only, never from request headers, query parameters
or the request body.
"""

import json
import logging
import os
import secrets
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any

import clerk_backend_api
import jwt
from clerk_backend_api.security.types import AuthenticateRequestOptions, RequestState
from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

log = logging.getLogger("optisched.auth")
CLERK_SECRET_KEY = os.getenv("CLERK_SECRET_KEY", "")
ISSUER = "optisched"
SESSION_HOURS = 12
ROLES = {"admin": "admin", "faculty": "faculty", "teacher": "faculty", "professor": "faculty",
         "student": "student"}

# HTTP Bearer scheme for Swagger UI and header parsing
security_bearer = HTTPBearer(auto_error=False)

_generated_secret: str | None = None


# ---------------------------------------------------------------------- configuration
def auth_mode() -> str:
    mode = os.getenv("AUTH_MODE", "").strip().lower()
    if mode in {"clerk", "local", "both"}:
        return mode
    return "clerk" if (os.getenv("CLERK_SECRET_KEY") or CLERK_SECRET_KEY) else "local"


def local_auth_enabled() -> bool:
    return auth_mode() in {"local", "both"}


def _session_secret() -> str:
    global _generated_secret
    configured = os.getenv("AUTH_SECRET", "")
    if len(configured) >= 32:
        return configured
    if _generated_secret is None:
        _generated_secret = secrets.token_urlsafe(48)
        log.warning(
            "AUTH_SECRET is missing or shorter than 32 characters. Using a temporary secret: "
            "everyone has to sign in again when the server restarts."
        )
    return _generated_secret


def _email_list(name: str, default: str) -> set[str]:
    return {e.strip().lower() for e in os.getenv(name, default).split(",") if e.strip()}


# ---------------------------------------------------------------------- roles
def role_from_email(email: str) -> str | None:
    """Role of a verified email address: accounts first, then lists, then the faculty register.

    Only exact addresses count. Patterns such as "contains faculty" or "+admin" are not
    used, because anyone can register an address that matches them.
    """
    email = email.strip().lower()
    if not email:
        return None
    from app.db.session import SessionLocal
    from app.models import Faculty, User

    try:
        with SessionLocal() as db:
            account = db.query(User).filter(User.email == email).first()
            if account:
                return account.role if account.is_active else "student"
            if email in _email_list("ADMIN_EMAILS", "admin@optisched.com"):
                return "admin"
            if email in _email_list("FACULTY_EMAILS", "faculty@optisched.com"):
                return "faculty"
            if db.query(Faculty).filter(Faculty.email == email, Faculty.is_active.is_(True)).first():
                return "faculty"
    except Exception:
        log.exception("Could not look up the role for a signed-in user")
    return None


_profiles: dict[str, tuple[float, dict]] = {}
PROFILE_SECONDS = 300


def clerk_profile(user_id: str) -> dict:
    """Verified primary email, name and metadata role of a Clerk user, cached for 5 minutes."""
    cached = _profiles.get(user_id)
    if cached and time.time() - cached[0] < PROFILE_SECONDS:
        return cached[1]
    secret_key = (os.getenv("CLERK_SECRET_KEY") or CLERK_SECRET_KEY).strip("\"'")
    if not secret_key or os.getenv("TESTING") == "1":
        return {}
    try:
        request = urllib.request.Request(
            f"https://api.clerk.com/v1/users/{user_id}",
            headers={"Authorization": f"Bearer {secret_key}", "User-Agent": "OptiSched/1.0"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.loads(response.read().decode("utf-8"))
    except Exception:
        log.warning("Clerk did not return the profile of a signed-in user")
        return {}
    primary = next(
        (e for e in data.get("email_addresses", []) if e.get("id") == data.get("primary_email_address_id")),
        None,
    )
    verified = primary and (primary.get("verification") or {}).get("status") == "verified"
    profile = {
        "email": primary["email_address"].lower() if verified else "",
        "name": " ".join(filter(None, [data.get("first_name"), data.get("last_name")])),
        "role": (data.get("public_metadata") or {}).get("role"),
    }
    _profiles[user_id] = (time.time(), profile)
    return profile


def extract_role_from_payload(payload: dict[str, Any]) -> str:
    """Role of a cryptographically verified session, in this order:

    1. a role claim or public metadata set by an administrator in Clerk
    2. the account, address list or faculty register entry for the verified email
    3. 'student', the least-privileged role
    """
    def nested(name):
        value = payload.get(name)
        return value.get("role") if isinstance(value, dict) else None

    raw = (
        payload.get("role") or nested("metadata") or nested("public_metadata")
        or nested("publicMetadata") or payload.get("org_role")
    )
    if isinstance(raw, str) and raw.strip().lower() in ROLES:
        return ROLES[raw.strip().lower()]

    email = payload.get("email") or payload.get("primary_email") or ""
    profile = {}
    if not email and isinstance(payload.get("sub"), str):
        profile = clerk_profile(payload["sub"])
        email = profile.get("email", "")
    if isinstance(profile.get("role"), str) and profile["role"].strip().lower() in ROLES:
        return ROLES[profile["role"].strip().lower()]
    return (isinstance(email, str) and role_from_email(email)) or "student"


# ---------------------------------------------------------------------- local sessions
def issue_token(user) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"iss": ISSUER, "sub": user.id, "iat": now, "exp": now + timedelta(hours=SESSION_HOURS)},
        _session_secret(), algorithm="HS256",
    )


def _local_user(token: str) -> dict[str, Any]:
    from app.db.session import SessionLocal
    from app.models import User

    try:
        payload = jwt.decode(
            token, _session_secret(), algorithms=["HS256"], issuer=ISSUER,
            options={"require": ["exp", "sub", "iss"]},
        )
    except jwt.ExpiredSignatureError:
        raise _unauthorised("Your session has expired. Sign in again.")
    except jwt.PyJWTError:
        raise _unauthorised("Unauthorized: invalid session.")
    # Read the account every time, so disabling someone or changing a role works at once.
    with SessionLocal() as db:
        user = db.query(User).filter(User.id == payload["sub"], User.is_active.is_(True)).first()
        if user is None:
            raise _unauthorised("This account no longer exists or is disabled.")
        return {
            "user_id": user.id, "session_id": None, "role": user.role, "email": user.email,
            "name": user.name, "payload": payload, "token": token,
        }


def _unauthorised(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def _is_local_token(token: str) -> bool:
    try:
        return jwt.get_unverified_header(token).get("alg") == "HS256"
    except jwt.PyJWTError:
        return False


# ---------------------------------------------------------------------- dependencies
def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Security(security_bearer),
) -> dict[str, Any]:
    """The verified caller. Raises 401 if the session is missing or invalid."""
    mode = auth_mode()
    secret_key = os.getenv("CLERK_SECRET_KEY") or CLERK_SECRET_KEY
    if mode == "clerk" and not secret_key:
        raise HTTPException(
            status_code=500,
            detail="Authentication service misconfigured: CLERK_SECRET_KEY missing.",
        )
    if not request.headers.get("Authorization") and not credentials:
        raise _unauthorised("Authentication required. Please provide a valid Bearer token.")

    token = credentials.credentials if credentials else ""
    if mode == "local" or (mode == "both" and _is_local_token(token)):
        return _local_user(token)

    try:
        state: RequestState = clerk_backend_api.authenticate_request(
            request, AuthenticateRequestOptions(secret_key=secret_key)
        )
    except Exception as exc:
        log.info("Clerk token verification failed: %s", exc)
        raise _unauthorised("Token verification failed.")
    if not state.is_signed_in:
        raise _unauthorised(f"Unauthorized: {state.reason or 'Invalid or expired token.'}")

    payload = state.payload or {}
    return {
        "user_id": payload.get("sub"),
        "session_id": payload.get("sid"),
        "role": extract_role_from_payload(payload),
        "email": payload.get("email"),
        "name": payload.get("name"),
        "payload": payload,
        "token": state.token,
    }


def require_roles(*allowed_roles: str):
    """Dependency that lets only the given roles through (401 unsigned, 403 wrong role)."""
    allowed = {r.strip().lower() for r in allowed_roles}

    def role_checker(current_user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        role = current_user.get("role", "student")
        if role not in allowed:
            raise HTTPException(
                status_code=403,
                detail=(
                    f"Forbidden: user role '{role}' lacks permission for this action. "
                    f"Required role(s): {', '.join(sorted(allowed))}."
                ),
            )
        return current_user

    return role_checker


require_admin = require_roles("admin")
require_faculty_or_admin = require_roles("faculty", "admin")
require_authenticated = require_roles("admin", "faculty", "student")
