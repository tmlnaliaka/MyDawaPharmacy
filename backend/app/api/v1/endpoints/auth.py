from datetime import datetime, timedelta
from typing import Optional
import uuid

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.base import get_db
from app.models.models import (
    CartItem,
    Consultation,
    HIVTestSubmission,
    Order,
    Role,
    SavedCard,
    SupportInquiry,
    User,
)
from app.schemas.schemas import Token, User as UserSchema, UserCreate, UserLogin
from app.services.audit import create_audit_log

router = APIRouter()
legacy_pwd_context = CryptContext(schemes=["sha256_crypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/login")

# Revoked JWT IDs (jti) for logout/erasure revocation
REVOKED_JTIS: set[str] = set()


def get_password_hash(password: str) -> str:
    """Hash password with bcrypt (cost factor 12)."""
    pw_bytes = password.encode("utf-8")[:72]
    return bcrypt.hashpw(pw_bytes, bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify against bcrypt (primary) or legacy sha256_crypt."""
    if not hashed_password:
        return False
    if hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        try:
            return bcrypt.checkpw(
                plain_password.encode("utf-8")[:72],
                hashed_password.encode("utf-8"),
            )
        except ValueError:
            return False
    try:
        return legacy_pwd_context.verify(plain_password, hashed_password)
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    to_encode.update({"exp": expire, "jti": uuid.uuid4().hex})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        jti = payload.get("jti")
        if jti and jti in REVOKED_JTIS:
            return None
        return payload
    except JWTError:
        return None


def _ensure_default_role(db: Session, user: User) -> User:
    role = db.query(Role).filter(Role.name == "customer").first()
    if not role:
        role = Role(name="customer", description="Customer account")
        db.add(role)
        db.flush()
    if role not in user.roles:
        user.roles.append(role)
    db.commit()
    db.refresh(user)
    return user


def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)) -> User:
    try:
        payload = decode_access_token(token)
        if payload is None:
            raise HTTPException(status_code=401, detail="Invalid token")
        user_id = int(payload.get("sub"))
    except (JWTError, ValueError, TypeError):
        raise HTTPException(status_code=401, detail="Invalid token")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


def get_current_active_user(current_user: User = Depends(get_current_user)) -> User:
    if not current_user.is_active:
        raise HTTPException(status_code=403, detail="Inactive user")
    return current_user


@router.post("/register", response_model=UserSchema, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    normalized_email = user_in.email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    user = User(
        email=normalized_email,
        hashed_password=get_password_hash(user_in.password),
        full_name=user_in.full_name.strip(),
        phone=user_in.phone,
    )
    db.add(user)
    db.flush()
    _ensure_default_role(db, user)
    return user


@router.post("/login", response_model=Token)
def login(credentials: UserLogin, db: Session = Depends(get_db)):
    normalized_email = credentials.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not verify_password(credentials.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status_code=403, detail="Inactive user")

    # Transparently upgrade legacy sha256_crypt hashes to bcrypt on login
    if not user.hashed_password.startswith(("$2a$", "$2b$", "$2y$")):
        user.hashed_password = get_password_hash(credentials.password)
        db.commit()

    access_token = create_access_token(data={"sub": str(user.id)})
    return {"access_token": access_token, "token_type": "bearer"}


@router.get("/me", response_model=UserSchema)
def me(current_user: User = Depends(get_current_active_user)):
    return current_user


@router.get("/me/export")
def export_my_data(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Kenya DPA 2019 Subject Access Request (SAR): export caller's personal data."""
    orders = db.query(Order).filter(Order.user_id == current_user.id).all()
    consultations = db.query(Consultation).filter(Consultation.user_id == current_user.id).all()
    hiv_tests = db.query(HIVTestSubmission).filter(HIVTestSubmission.user_id == current_user.id).all()
    inquiries = db.query(SupportInquiry).filter(SupportInquiry.user_id == current_user.id).all()

    return {
        "exported_at": datetime.utcnow().isoformat() + "Z",
        "profile": {
            "id": current_user.id,
            "email": current_user.email,
            "full_name": current_user.full_name,
            "phone": current_user.phone,
            "created_at": current_user.created_at.isoformat() if current_user.created_at else None,
        },
        "orders": [
            {
                "order_number": o.order_number,
                "status": o.status.value if hasattr(o.status, "value") else str(o.status),
                "total_amount": float(o.total_amount),
                "currency": o.currency,
                "created_at": o.created_at.isoformat() if o.created_at else None,
            }
            for o in orders
        ],
        "consultations": [
            {
                "id": c.id,
                "type": c.consultation_type,
                "mode": c.mode,
                "status": c.status,
                "request": c.request_message,
                "response": c.doctor_response,
            }
            for c in consultations
        ],
        "hiv_test_submissions": [
            {
                "id": h.id,
                "test_date": h.test_date,
                "facility": h.facility,
                "test_type": h.test_type,
                "status": h.status,
            }
            for h in hiv_tests
        ],
        "support_inquiries": [
            {
                "id": q.id,
                "message": q.message,
                "status": q.status,
                "response": q.response,
            }
            for q in inquiries
        ],
    }


@router.delete("/me")
def erase_my_account(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Kenya DPA 2019 Right to Erasure: anonymize PII, remove saved cards/cart, deactivate account, revoke token."""
    payload = decode_access_token(token)
    if payload and payload.get("jti"):
        REVOKED_JTIS.add(payload["jti"])

    db.query(CartItem).filter(CartItem.user_id == current_user.id).delete()
    db.query(SavedCard).filter(SavedCard.user_id == current_user.id).delete()

    current_user.email = f"deleted-{current_user.id}-{uuid.uuid4().hex[:8]}@erased.local"
    current_user.full_name = "Deleted User"
    current_user.phone = None
    current_user.is_active = False
    create_audit_log(
        db,
        current_user.id,
        "ACCOUNT_ERASURE",
        "users",
        current_user.id,
        None,
        {"status": "anonymized_and_deactivated"},
    )
    db.commit()
    return {"message": "Account data anonymized and deactivated"}


@router.post("/logout")
def logout(token: str = Depends(oauth2_scheme)):
    """Revoke current access token JTI."""
    payload = decode_access_token(token)
    if payload and payload.get("jti"):
        REVOKED_JTIS.add(payload["jti"])
    return {"message": "Logged out"}


@router.post("/refresh", response_model=Token)
def refresh_token(
    token: str = Depends(oauth2_scheme),
    current_user: User = Depends(get_current_active_user),
):
    """Rotate access token: revoke previous JTI and issue a fresh token."""
    payload = decode_access_token(token)
    if payload and payload.get("jti"):
        REVOKED_JTIS.add(payload["jti"])
    new_token = create_access_token(data={"sub": str(current_user.id)})
    return {"access_token": new_token, "token_type": "bearer"}


from pydantic import BaseModel, EmailStr, Field


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(..., min_length=1)
    new_password: str = Field(..., min_length=8, max_length=128)


class PasswordResetRequest(BaseModel):
    email: EmailStr


class PasswordResetConfirm(BaseModel):
    token: str = Field(..., min_length=10)
    new_password: str = Field(..., min_length=8, max_length=128)


@router.post("/change-password")
def change_password(
    req: ChangePasswordRequest,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Change password for authenticated user and revoke current session token."""
    if not verify_password(req.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    current_user.hashed_password = get_password_hash(req.new_password)
    payload = decode_access_token(token)
    if payload and payload.get("jti"):
        REVOKED_JTIS.add(payload["jti"])
    create_audit_log(db, current_user.id, "PASSWORD_CHANGED", "users", current_user.id, None, None)
    db.commit()
    return {"message": "Password updated successfully. Please sign in again."}


@router.post("/password-reset/request")
def request_password_reset(req: PasswordResetRequest, db: Session = Depends(get_db)):
    """Initiate a time-limited single-use password reset without leaking email existence."""
    normalized_email = req.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email, User.is_active == True).first()
    resp = {"message": "If an account exists for that email, a password reset link has been issued."}
    if user:
        reset_token = create_access_token(
            data={"sub": str(user.id), "purpose": "password_reset"},
            expires_delta=timedelta(minutes=15),
        )
        if settings.ENVIRONMENT.lower() != "production":
            resp["reset_token"] = reset_token
    return resp


@router.post("/password-reset/confirm")
def confirm_password_reset(req: PasswordResetConfirm, db: Session = Depends(get_db)):
    """Verify single-use signed reset token and update password."""
    payload = decode_access_token(req.token)
    if not payload or payload.get("purpose") != "password_reset":
        raise HTTPException(status_code=400, detail="Invalid or expired password reset token")
    try:
        user_id = int(payload.get("sub"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Invalid password reset token")

    user = db.query(User).filter(User.id == user_id, User.is_active == True).first()
    if not user:
        raise HTTPException(status_code=400, detail="Invalid password reset token")

    user.hashed_password = get_password_hash(req.new_password)
    if payload.get("jti"):
        REVOKED_JTIS.add(payload["jti"])
    create_audit_log(db, user.id, "PASSWORD_RESET", "users", user.id, None, None)
    db.commit()
    return {"message": "Password has been reset successfully."}
