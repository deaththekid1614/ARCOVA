from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Callable

import jwt
import pyotp
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.config import settings
from app.db.session import get_db
from app.models import Role, User, UserRole

password_hasher = PasswordHash.recommended()
bearer_scheme = HTTPBearer(auto_error=False)

JWT_ALGORITHM = "HS256"

# Roles that must authenticate with TOTP MFA
INTERNAL_PRIVILEGED_ROLES = {
    "developer_operator",
    "platform_admin",
    "platform_owner",
}


def hash_password(plain_password: str) -> str:
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return password_hasher.verify(plain_password, password_hash)
    except Exception:
        return False


def create_access_token(
    *,
    user_id: uuid.UUID | str,
    roles: list[str],
    expires_minutes: int | None = None,
) -> str:
    expire_minutes = expires_minutes or settings.ACCESS_TOKEN_EXPIRE_MINUTES
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "roles": roles,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=expire_minutes)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SIGNING_KEY, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.JWT_SIGNING_KEY, algorithms=[JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Access token has expired",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def get_user_role_names(user: User) -> list[str]:
    return sorted({link.role.name for link in user.role_links if link.role is not None})


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)
    subject = payload.get("sub")
    if not subject:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject",
        )

    try:
        user_id = uuid.UUID(str(subject))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid user identifier in token",
        ) from exc

    stmt = (
        select(User)
        .options(
            selectinload(User.role_links).selectinload(UserRole.role),
            selectinload(User.memberships),
        )
        .where(User.id == user_id)
    )
    user = db.scalars(stmt).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[[User], User]:
    allowed = set(allowed_roles)

    def dependency(current_user: User = Depends(get_current_user)) -> User:
        user_roles = set(get_user_role_names(current_user))
        if not (user_roles & allowed):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to perform this action",
            )
        return current_user

    return dependency


# ---------------------------------------------------------------------------
# Stage 3 — MFA / TOTP helpers
# ---------------------------------------------------------------------------


def user_has_internal_privileged_role(user: User) -> bool:
    return bool(set(get_user_role_names(user)) & INTERNAL_PRIVILEGED_ROLES)


def user_requires_mfa(user: User) -> bool:
    return bool(user.mfa_enabled or user_has_internal_privileged_role(user))


def generate_mfa_secret() -> str:
    return pyotp.random_base32()


def build_otpauth_uri(secret: str, account_email: str) -> str:
    totp = pyotp.TOTP(secret)
    return totp.provisioning_uri(name=account_email, issuer_name=settings.MFA_ISSUER)


def verify_totp_code(secret: str | None, otp_code: str | None) -> bool:
    if not secret or not otp_code:
        return False
    cleaned = otp_code.strip()
    if len(cleaned) != 6 or not cleaned.isdigit():
        return False
    try:
        totp = pyotp.TOTP(secret)
        return bool(totp.verify(cleaned, valid_window=settings.MFA_TOTP_VALID_WINDOW))
    except Exception:
        return False