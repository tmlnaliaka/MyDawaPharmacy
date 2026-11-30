import os
import uuid
from datetime import datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from sqlalchemy.orm import Session
from app.db.base import get_db
from app.schemas.schemas import OrderStatus, PrescriptionUpload, PrescriptionVerify, OrderVerification
from app.models.models import User, Order, Prescription, Role, AuditLog
from app.core.security import create_access_token
from app.core.config import settings
from app.core.upload_security import validate_upload_magic_bytes
from app.api.v1.endpoints.auth import get_current_active_user

router = APIRouter()


def _get_user_roles(user: User) -> list[str]:
    return [r.name for r in user.roles]


def _ensure_role(user: User, role_name: str):
    if role_name not in _get_user_roles(user):
        raise HTTPException(status_code=403, detail="Unauthorized")


UPLOAD_DIR = getattr(settings, "UPLOAD_DIR", "uploads/prescriptions")
ALLOWED_EXTENSIONS = {ext.strip().lower() for ext in settings.ALLOWED_EXTENSIONS.split(",")}


def _validate_extension(filename: str) -> str:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=400, detail=f"File type not allowed: {ext}")
    return ext


def _get_file_size(file: UploadFile) -> int:
    try:
        file.file.seek(0, 2)
        size = file.file.tell()
        file.file.seek(0)
        return size
    except Exception:
        return 0


@router.post("/upload")
async def upload_prescription(
    order_id: Optional[int] = Form(default=None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if order_id is not None:
        order = db.query(Order).filter(Order.id == order_id, Order.user_id == current_user.id).first()
        if not order:
            raise HTTPException(status_code=404, detail="Order not found")
    else:
        order = Order(
            user_id=current_user.id,
            order_number=f"RX-{uuid.uuid4().hex[:8].upper()}",
            status=OrderStatus.PENDING_VERIFICATION.value,
            total_amount=0,
            currency=settings.DEFAULT_CURRENCY,
            notes="Created from standalone prescription upload",
        )
        db.add(order)
        db.flush()
        order_id = order.id

    ext = _validate_extension(file.filename or "")
    file_size = _get_file_size(file)

    os.makedirs(UPLOAD_DIR, exist_ok=True)
    safe_name = f"{uuid.uuid4().hex}.{ext}"
    save_path = os.path.join(UPLOAD_DIR, safe_name)

    content = await file.read()
    if len(content) > 10 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="File too large. Max 10MB.")
    validate_upload_magic_bytes(ext, content)

    key_bytes = settings.ENCRYPTION_KEY.encode()[:32].ljust(32, b"\x00")
    try:
        from cryptography.fernet import Fernet
        import base64
        fernet_key = base64.urlsafe_b64encode(key_bytes)
        f = Fernet(fernet_key)
        encrypted_content = f.encrypt(content)
    except Exception:
        encrypted_content = content

    with open(save_path, "wb") as f_out:
        f_out.write(encrypted_content)

    prescription = db.query(Prescription).filter(Prescription.order_id == order_id).first()
    if prescription:
        old_path = prescription.encrypted_file_path
        prescription.encrypted_file_path = save_path
        prescription.original_filename = file.filename
        prescription.file_size_bytes = file_size
        prescription.mime_type = file.content_type or f"application/{ext}"
    else:
        prescription = Prescription(
            order_id=order_id,
            encrypted_file_path=save_path,
            original_filename=file.filename,
            file_size_bytes=file_size,
            mime_type=file.content_type or f"application/{ext}",
        )
        db.add(prescription)

    order.status = OrderStatus.PENDING_VERIFICATION.value
    db.commit()
    return {"message": "Prescription uploaded successfully", "prescription_id": prescription.id}
