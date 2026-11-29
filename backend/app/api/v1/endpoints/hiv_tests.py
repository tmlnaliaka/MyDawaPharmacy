import base64
import os
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.api.v1.endpoints.auth import get_current_active_user
from app.core.config import settings
from app.core.middleware import sanitize_text
from app.core.upload_security import validate_upload_magic_bytes
from app.db.base import get_db
from app.models.models import HIVTestSubmission, User
from app.services.audit import create_audit_log

router = APIRouter()

ALLOWED_EXTENSIONS = {ext.strip().lower() for ext in settings.ALLOWED_EXTENSIONS.split(",")}


def _has_staff_role(user: User) -> bool:
    return bool({r.name for r in user.roles} & {"pharmacist", "admin"})


def _hiv_upload_dir() -> str:
    base = os.path.dirname(settings.UPLOAD_DIR.rstrip("/\\")) or "uploads"
    return os.path.join(base, "hiv_tests")


def _encrypt_bytes(data: bytes) -> bytes:
    key_bytes = settings.ENCRYPTION_KEY.encode()[:32].ljust(32, b"\x00")
    try:
        from cryptography.fernet import Fernet
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        return Fernet(fernet_key).encrypt(data)
    except Exception:
        return data


def _serialize(sub: HIVTestSubmission) -> dict:
    return {
        "id": sub.id,
        "user_id": sub.user_id,
        "customer_name": sub.user.full_name if sub.user else "Unknown",
        "test_date": sub.test_date,
        "facility": sub.facility,
        "test_result": sub.test_result,
        "test_type": sub.test_type,
        "notes": sub.notes,
        "original_filename": sub.original_filename,
        "status": sub.status,
        "review_notes": sub.review_notes,
        "created_at": sub.created_at.isoformat() if sub.created_at else None,
        "reviewed_at": sub.reviewed_at.isoformat() if sub.reviewed_at else None,
    }


@router.post("/upload")
async def upload_hiv_test(
    test_date: str = Form(...),
    facility: str = Form(...),
    test_result: str = Form(...),
    test_type: str = Form(...),
    notes: Optional[str] = Form(default=None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Upload encrypted HIV test results for pharmacist/clinician review."""
    filename = file.filename or ""
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"File type not allowed: {ext}")

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large. Max 10MB.")
    validate_upload_magic_bytes(ext, content)

    upload_dir = _hiv_upload_dir()
    os.makedirs(upload_dir, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}.{ext}"
    save_path = os.path.join(upload_dir, safe_name)

    with open(save_path, "wb") as f_out:
        f_out.write(_encrypt_bytes(content))

    submission = HIVTestSubmission(
        user_id=current_user.id,
        test_date=sanitize_text(test_date),
        facility=sanitize_text(facility),
        test_result=sanitize_text(test_result),
        test_type=sanitize_text(test_type),
        notes=sanitize_text(notes) if notes else None,
        encrypted_file_path=save_path,
        original_filename=sanitize_text(filename),
        file_size_bytes=len(content),
        mime_type=file.content_type or f"application/{ext}",
        status="PENDING",
    )
    db.add(submission)
    db.commit()
    db.refresh(submission)
    return {"message": "HIV test results submitted successfully", "submission": _serialize(submission)}


@router.get("/my")
def list_my_hiv_tests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    rows = (
        db.query(HIVTestSubmission)
        .options(joinedload(HIVTestSubmission.user))
        .filter(HIVTestSubmission.user_id == current_user.id)
        .order_by(HIVTestSubmission.created_at.desc())
        .all()
    )
    return [_serialize(r) for r in rows]


@router.get("/")
def list_all_hiv_tests(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Pharmacist/admin review queue for HIV test submissions."""
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    rows = (
        db.query(HIVTestSubmission)
        .options(joinedload(HIVTestSubmission.user))
        .order_by(HIVTestSubmission.created_at.desc())
        .all()
    )
    return [_serialize(r) for r in rows]


class HIVReviewRequest(BaseModel):
    status: str  # REVIEWED or FOLLOW_UP
    review_notes: Optional[str] = None


@router.post("/{submission_id}/review")
def review_hiv_test(
    submission_id: int,
    body: HIVReviewRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    sub = db.query(HIVTestSubmission).filter(HIVTestSubmission.id == submission_id).first()
    if not sub:
        raise HTTPException(status_code=404, detail="Submission not found")
    new_status = body.status.upper()
    if new_status not in {"REVIEWED", "FOLLOW_UP"}:
        raise HTTPException(status_code=400, detail="Status must be REVIEWED or FOLLOW_UP")

    sub.status = new_status
    sub.reviewer_id = current_user.id
    sub.review_notes = sanitize_text(body.review_notes) if body.review_notes else None
    sub.reviewed_at = datetime.utcnow()
    create_audit_log(
        db,
        current_user.id,
        "REVIEW_HIV_TEST",
        "hiv_test_submissions",
        sub.id,
        None,
        {"status": new_status},
    )
    db.commit()
    db.refresh(sub)
    return {"message": "Submission reviewed", "submission": _serialize(sub)}
