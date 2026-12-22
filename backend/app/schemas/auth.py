from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=255)
    otp_code: str | None = Field(default=None, min_length=6, max_length=6)


class UserInstitutionSummary(BaseModel):
    institution_id: uuid.UUID
    institution_name: str
    institution_code: str
    role_label: str | None = None


class UserMeResponse(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    mfa_enabled: bool = False
    roles: list[str]
    institutions: list[UserInstitutionSummary] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserMeResponse


class MfaSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str
    issuer: str
    account_email: EmailStr
    message: str = "Scan or enter this secret in your authenticator app, then call /auth/mfa/enable with a valid 6-digit code."


class MfaEnableRequest(BaseModel):
    otp_code: str = Field(min_length=6, max_length=6)


class MfaStatusResponse(BaseModel):
    mfa_enabled: bool
    mfa_confirmed_at: datetime | None = None