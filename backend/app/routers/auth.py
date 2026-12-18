from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.security import (
    create_access_token,
    get_current_user,
    get_user_role_names,
    verify_password,
)
from app.config import settings
from app.db.session import get_db
from app.models import InstitutionMembership, User, UserRole
from app.schemas.auth import (
    LoginRequest,
    TokenResponse,
    UserInstitutionSummary,
    UserMeResponse,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def build_user_me(user: User) -> UserMeResponse:
    institutions: list[UserInstitutionSummary] = []
    for membership in user.memberships:
        inst = membership.institution
        if inst is None:
            continue
        institutions.append(
            UserInstitutionSummary(
                institution_id=inst.id,
                institution_name=inst.name,
                institution_code=inst.code,
                role_label=membership.role_label,
            )
        )

    return UserMeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        roles=get_user_role_names(user),
        institutions=institutions,
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    normalized_email = payload.email.strip().lower()

    stmt = (
        select(User)
        .options(
            selectinload(User.role_links).selectinload(UserRole.role),
            selectinload(User.memberships).selectinload(InstitutionMembership.institution),
        )
        .where(User.email == normalized_email)
    )
    user = db.scalars(stmt).first()

    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive",
        )

    roles = get_user_role_names(user)
    access_token = create_access_token(user_id=user.id, roles=roles)

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=build_user_me(user),
    )


@router.get("/me", response_model=UserMeResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    return build_user_me(current_user)