"""Signing in and finding out who is signed in."""

import time
from collections import defaultdict

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.core.auth import auth_mode, clerk_profile, get_current_user, issue_token, local_auth_enabled
from app.core.security import (
    MIN_PASSWORD_LENGTH,
    hash_password,
    validate_password_policy,
    verify_password,
)
from app.models import Faculty, User

public = APIRouter(tags=["Sign-in"])
router = APIRouter(tags=["Sign-in"])

DASHBOARDS = {"admin": "/admin", "faculty": "/faculty", "student": "/student"}
MAX_FAILURES, WINDOW_SECONDS = 8, 600
_failures: dict[str, list[float]] = defaultdict(list)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(
        min_length=MIN_PASSWORD_LENGTH,
        description=f"User password (minimum {MIN_PASSWORD_LENGTH} characters)",
    )

    @field_validator("password")
    @classmethod
    def validate_password_min_length(cls, v: str) -> str:
        validate_password_policy(v)
        return v


class PasswordChange(BaseModel):
    current_password: str
    new_password: str = Field(min_length=MIN_PASSWORD_LENGTH)


def _recent_failures(key: str) -> list[float]:
    cutoff = time.time() - WINDOW_SECONDS
    _failures[key] = [t for t in _failures[key] if t > cutoff]
    return _failures[key]


@public.post("/api/auth/login")
def login(credentials: LoginRequest, request: Request, db: Session = Depends(get_db)):
    """Check an email and password. Returns a session token when local sign-in is enabled."""
    email = str(credentials.email).strip().lower()
    key = f"{email}|{request.client.host if request.client else ''}"
    if len(_recent_failures(key)) >= MAX_FAILURES:
        raise HTTPException(429, detail="Too many failed attempts. Wait 10 minutes and try again.")

    user = db.query(User).filter(User.email == email).first()
    if not user or not user.is_active or not verify_password(credentials.password, user.password_hash):
        _failures[key].append(time.time())
        raise HTTPException(status_code=401, detail="Invalid email or password")
    _failures.pop(key, None)

    response = {
        "status": "success",
        "message": f"Successfully authenticated as {user.role}",
        "user": {
            "id": user.id, "id_str": str(user.id), "email": user.email, "role": user.role,
            "name": user.name,
        },
        "target_dashboard": DASHBOARDS.get(user.role, "/student"),
    }
    if local_auth_enabled():
        response["access_token"] = issue_token(user)
        response["token_type"] = "bearer"
    return response


@public.get("/api/auth/password-policy")
def get_password_policy():
    return {
        "min_length": MIN_PASSWORD_LENGTH,
        "algorithm": "bcrypt",
        "description": (
            f"Minimum password length is {MIN_PASSWORD_LENGTH} characters for all accounts "
            "including Admin."
        ),
    }


@public.get("/api/auth/mode")
def get_auth_mode():
    return {"mode": auth_mode()}


@router.get("/api/auth/me")
def me(db: Session = Depends(get_db), current_user: dict = Depends(get_current_user)):
    """The signed-in person, and the faculty record that belongs to their email."""
    email, name = current_user.get("email") or "", current_user.get("name") or ""
    if not email and current_user.get("user_id"):
        profile = clerk_profile(current_user["user_id"])
        email, name = profile.get("email", ""), name or profile.get("name", "")
    faculty = db.query(Faculty).filter(Faculty.email == email.lower()).first() if email else None
    return {
        "user_id": current_user.get("user_id"),
        "role": current_user["role"],
        "email": email or None,
        "name": name or (faculty.name if faculty else None) or None,
        "faculty_id": faculty.id if faculty else None,
        "auth_mode": auth_mode(),
        "target_dashboard": DASHBOARDS.get(current_user["role"], "/student"),
    }


@router.post("/api/auth/password")
def change_password(
    change: PasswordChange, db: Session = Depends(get_db),
    current_user: dict = Depends(get_current_user),
):
    user = db.query(User).filter(User.id == current_user.get("user_id")).first()
    if user is None:
        raise HTTPException(400, detail="Your password is managed by your sign-in provider.")
    if not verify_password(change.current_password, user.password_hash):
        raise HTTPException(400, detail="The current password is not correct.")
    user.password_hash = hash_password(change.new_password)
    db.commit()
    return {"message": "Password changed."}
