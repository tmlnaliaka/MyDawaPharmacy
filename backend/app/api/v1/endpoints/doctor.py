import base64
import os
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.api.v1.endpoints.auth import get_current_active_user
from app.core.config import settings
from app.core.middleware import sanitize_text
from app.core.upload_security import validate_upload_magic_bytes
from app.db.base import get_db
from app.models.models import Consultation, User
from app.services.audit import create_audit_log

router = APIRouter()

ALLOWED_EXTENSIONS = {ext.strip().lower() for ext in settings.ALLOWED_EXTENSIONS.split(",")}


def _has_staff_role(user: User) -> bool:
    return bool({r.name for r in user.roles} & {"pharmacist", "admin", "doctor"})


def _consult_upload_dir() -> str:
    base = os.path.dirname(settings.UPLOAD_DIR.rstrip("/\\")) or "uploads"
    return os.path.join(base, "consultations")


def _encrypt_bytes(data: bytes) -> bytes:
    key_bytes = settings.ENCRYPTION_KEY.encode()[:32].ljust(32, b"\x00")
    try:
        from cryptography.fernet import Fernet
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        return Fernet(fernet_key).encrypt(data)
    except Exception:
        return data


def _serialize(c: Consultation) -> dict:
    return {
        "id": c.id,
        "user_id": c.user_id,
        "customer_name": c.user.full_name if c.user else "Unknown",
        "status": c.status,
        "consultation_type": c.consultation_type or "general",
        "preferred_date": c.preferred_date,
        "preferred_time": c.preferred_time,
        "mode": c.mode or "video",
        "request": c.request_message,
        "response": c.doctor_response,
        "attachments": c.attachment_paths or [],
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


@router.post("/consultations", response_model=dict)
async def create_consultation(
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Create a consultation booking via JSON or multipart/form-data (with optional files)."""
    content_type = request.headers.get("content-type", "")
    attachments: List[str] = []

    if "multipart/form-data" in content_type or "application/x-www-form-urlencoded" in content_type:
        form = await request.form()
        message = sanitize_text(str(form.get("message", "")).strip())
        consultation_type = sanitize_text(str(form.get("type", "general")).strip() or "general")
        preferred_date = sanitize_text(str(form.get("preferred_date", "")).strip()) or None
        preferred_time = sanitize_text(str(form.get("preferred_time", "")).strip()) or None
        mode = sanitize_text(str(form.get("mode", "video")).strip() or "video")

        upload_dir = _consult_upload_dir()
        for key, value in form.multi_items():
            if hasattr(value, "filename") and value.filename:
                ext = value.filename.rsplit(".", 1)[-1].lower() if "." in value.filename else ""
                if ext not in ALLOWED_EXTENSIONS:
                    raise HTTPException(status_code=400, detail=f"File type not allowed: {ext}")
                data = await value.read()
                if len(data) > 10 * 1024 * 1024:
                    raise HTTPException(status_code=413, detail="Attachment exceeds 10MB limit.")
                validate_upload_magic_bytes(ext, data)
                os.makedirs(upload_dir, exist_ok=True)
                safe_name = f"{uuid.uuid4().hex}.{ext}"
                save_path = os.path.join(upload_dir, safe_name)
                with open(save_path, "wb") as f_out:
                    f_out.write(_encrypt_bytes(data))
                attachments.append(sanitize_text(value.filename))
    else:
        body = await request.json()
        message = sanitize_text(str(body.get("message", "")).strip())
        consultation_type = sanitize_text(str(body.get("type", body.get("consultation_type", "general"))).strip() or "general")
        preferred_date = sanitize_text(str(body.get("preferred_date", "")).strip()) or None
        preferred_time = sanitize_text(str(body.get("preferred_time", "")).strip()) or None
        mode = sanitize_text(str(body.get("mode", "video")).strip() or "video")

    if not message:
        raise HTTPException(status_code=400, detail="Consultation message is required")

    consult = Consultation(
        user_id=current_user.id,
        consultation_type=consultation_type,
        preferred_date=preferred_date,
        preferred_time=preferred_time,
        mode=mode,
        request_message=message,
        attachment_paths=attachments,
    )
    db.add(consult)
    db.commit()
    db.refresh(consult)
    return _serialize(consult)


@router.get("/consultations")
def list_consultations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    cons = (
        db.query(Consultation)
        .options(joinedload(Consultation.user))
        .filter(Consultation.user_id == current_user.id)
        .order_by(Consultation.created_at.desc())
        .all()
    )
    return [_serialize(c) for c in cons]


@router.get("/consultations/queue")
def list_consultation_queue(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Pharmacist/admin/doctor queue of all consultations."""
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    cons = (
        db.query(Consultation)
        .options(joinedload(Consultation.user))
        .order_by(Consultation.created_at.desc())
        .all()
    )
    return [_serialize(c) for c in cons]


class ConsultationRespondRequest(BaseModel):
    status: str  # accepted, completed, rejected
    response: str


@router.post("/consultations/{consultation_id}/respond")
def respond_consultation(
    consultation_id: int,
    body: ConsultationRespondRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    consult = db.query(Consultation).filter(Consultation.id == consultation_id).first()
    if not consult:
        raise HTTPException(status_code=404, detail="Consultation not found")

    new_status = body.status.lower()
    if new_status not in {"accepted", "completed", "rejected"}:
        raise HTTPException(status_code=400, detail="Invalid consultation status")

    consult.status = new_status
    consult.doctor_id = current_user.id
    consult.doctor_response = sanitize_text(body.response)
    create_audit_log(
        db,
        current_user.id,
        "RESPOND_CONSULTATION",
        "consultations",
        consult.id,
        None,
        {"status": new_status},
    )
    db.commit()
    db.refresh(consult)
    return _serialize(consult)
