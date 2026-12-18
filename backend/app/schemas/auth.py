from __future__ import annotations

import uuid
from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=255)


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
    roles: list[str]
    institutions: list[UserInstitutionSummary] = Field(default_factory=list)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserMeResponse