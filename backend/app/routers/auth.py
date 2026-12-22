from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth.security import (
    build_otpauth_uri,
    create_access_token,
    generate_mfa_secret,
    get_current_user,
    get_user_role_names,
    user_requires_mfa,
    verify_password,
    verify_totp_code,
)
from app.config import settings
from app.db.session import get_db
from app.models import AuditLog, InstitutionMembership, User, UserRole, utcnow
from app.schemas.auth import (
    LoginRequest,
    MfaEnableRequest,
    MfaSetupResponse,
    MfaStatusResponse,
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
        mfa_enabled=user.mfa_enabled,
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

    # Enforce TOTP MFA for privileged internal users or any account with MFA enabled
    if user_requires_mfa(user):
        if not user.mfa_secret or not user.mfa_enabled:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="MFA setup is required before signing in to this account",
            )
        if not payload.otp_code:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="A 6-digit authenticator code is required for this account",
            )
        if not verify_totp_code(user.mfa_secret, payload.otp_code):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authenticator code",
            )

    roles = get_user_role_names(user)
    access_token = create_access_token(user_id=user.id, roles=roles)

    if set(roles) & {"developer_operator", "platform_admin", "platform_owner"}:
        db.add(
            AuditLog(
                actor_id=user.id,
                action="internal_login",
                entity_type="user",
                entity_id=str(user.id),
                metadata_json={"roles": roles},
            )
        )
        db.commit()

    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES,
        user=build_user_me(user),
    )


@router.get("/me", response_model=UserMeResponse)
def read_current_user(current_user: User = Depends(get_current_user)) -> UserMeResponse:
    return build_user_me(current_user)


@router.get("/mfa/status", response_model=MfaStatusResponse)
def mfa_status(
    current_user: User = Depends(get_current_user),
) -> MfaStatusResponse:
    return MfaStatusResponse(
        mfa_enabled=current_user.mfa_enabled,
        mfa_confirmed_at=current_user.mfa_confirmed_at,
    )


@router.post("/mfa/setup", response_model=MfaSetupResponse)
def mfa_setup(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MfaSetupResponse:
    if current_user.mfa_enabled:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="MFA is already enabled on this account",
        )

    if not current_user.mfa_secret:
        current_user.mfa_secret = generate_mfa_secret()
        db.commit()
        db.refresh(current_user)

    otpauth_uri = build_otpauth_uri(current_user.mfa_secret, current_user.email)
    return MfaSetupResponse(
        secret=current_user.mfa_secret,
        otpauth_uri=otpauth_uri,
        issuer=settings.MFA_ISSUER,
        account_email=current_user.email,
    )


@router.post("/mfa/enable", response_model=MfaStatusResponse)
def mfa_enable(
    payload: MfaEnableRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MfaStatusResponse:
    if current_user.mfa_enabled:
        return MfaStatusResponse(
            mfa_enabled=True,
            mfa_confirmed_at=current_user.mfa_confirmed_at,
        )

    if not current_user.mfa_secret:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Call /auth/mfa/setup first to generate a secret",
        )

    if not verify_totp_code(current_user.mfa_secret, payload.otp_code):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid authenticator code",
        )

    current_user.mfa_enabled = True
    current_user.mfa_confirmed_at = utcnow()
    db.add(
        AuditLog(
            actor_id=current_user.id,
            action="mfa_enabled",
            entity_type="user",
            entity_id=str(current_user.id),
        )
    )
    db.commit()
    db.refresh(current_user)

    return MfaStatusResponse(
        mfa_enabled=current_user.mfa_enabled,
        mfa_confirmed_at=current_user.mfa_confirmed_at,
    )