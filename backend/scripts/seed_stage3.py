from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    Institution,
    InstitutionMembership,
    Role,
    User,
    UserRole,
    utcnow,
)
from scripts.seed_stage2 import run_seed_stage2

OPERATOR_EMAIL = "operator1@arcova.edu"
OPERATOR_PASSWORD = "ArcovaPass123!"
OPERATOR_TOTP_SECRET = "JBSWY3DPEHPK3PXP"
SEED_INST_A_CODE = "ARCOVA-SEED-A"


def _ensure_operator(db: Session) -> User:
    existing = db.scalars(select(User).where(User.email == OPERATOR_EMAIL)).first()
    if existing is not None:
        db.execute(delete(UserRole).where(UserRole.user_id == existing.id))
        db.execute(
            delete(InstitutionMembership).where(
                InstitutionMembership.user_id == existing.id
            )
        )
        db.delete(existing)
        db.flush()

    dev_role = db.scalars(
        select(Role).where(Role.name == "developer_operator")
    ).first()
    if dev_role is None:
        dev_role = Role(
            name="developer_operator",
            description="ARCOVA internal operator",
        )
        db.add(dev_role)
        db.flush()

    operator = User(
        email=OPERATOR_EMAIL,
        password_hash=hash_password(OPERATOR_PASSWORD),
        full_name="ARCOVA Operator One",
        institution_identifier="OP-0001",
        is_active=True,
        mfa_enabled=True,
        mfa_secret=OPERATOR_TOTP_SECRET,
        mfa_confirmed_at=utcnow(),
    )
    db.add(operator)
    db.flush()

    db.add(UserRole(user_id=operator.id, role_id=dev_role.id))

    inst_a = db.scalars(
        select(Institution).where(Institution.code == SEED_INST_A_CODE)
    ).first()
    if inst_a is not None:
        db.add(
            InstitutionMembership(
                user_id=operator.id,
                institution_id=inst_a.id,
                role_label="developer_operator",
            )
        )

    db.flush()
    return operator


def run_seed_stage3() -> None:
    run_seed_stage2()
    db = SessionLocal()
    try:
        operator = _ensure_operator(db)
        db.commit()
        db.refresh(operator)

        print("STAGE 3 SEED COMPLETE")
        print(f"operator_email: {OPERATOR_EMAIL}")
        print(f"operator_password: {OPERATOR_PASSWORD}")
        print(f"operator_totp_secret: {OPERATOR_TOTP_SECRET}")
        print(f"operator_id: {operator.id}")
        print("operator_mfa_enabled:", operator.mfa_enabled)
    finally:
        db.close()


if __name__ == "__main__":
    run_seed_stage3()