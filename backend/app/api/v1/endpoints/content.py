from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.api.v1.endpoints.auth import decode_access_token, get_current_active_user
from app.core.config import settings
from app.core.middleware import sanitize_text
from app.db.base import get_db
from app.models.models import NewsletterSubscriber, SiteContent, SupportInquiry, User

router = APIRouter()


def _has_staff_role(user: User) -> bool:
    return bool({r.name for r in user.roles} & {"pharmacist", "admin"})


@router.get("/config")
def get_public_config():
    """Public client configuration flags."""
    return {
        "demo_mode": settings.DEMO_MODE,
        "currency": settings.DEFAULT_CURRENCY,
        "environment": settings.ENVIRONMENT,
    }


@router.get("/home")
def get_home_content(db: Session = Depends(get_db)):
    rows = (
        db.query(SiteContent)
        .filter(SiteContent.page == "home", SiteContent.is_active == True)
        .order_by(SiteContent.sort_order.asc(), SiteContent.section.asc())
        .all()
    )
    return {row.section: row.content for row in rows}


class SubscribeRequest(BaseModel):
    email: str


@router.post("/subscribe")
def subscribe_newsletter(req: SubscribeRequest, db: Session = Depends(get_db)):
    if not req.email or "@" not in req.email:
        raise HTTPException(status_code=400, detail="Invalid email address")
    existing = db.query(NewsletterSubscriber).filter(NewsletterSubscriber.email == req.email).first()
    if existing:
        raise HTTPException(status_code=409, detail="Email already subscribed")
    subscriber = NewsletterSubscriber(email=req.email)
    db.add(subscriber)
    db.commit()
    db.refresh(subscriber)
    return {"message": "Subscribed successfully", "email": subscriber.email}


class InquiryCreate(BaseModel):
    message: str
    name: Optional[str] = None
    email: Optional[str] = None


@router.post("/inquiries", status_code=201)
def create_inquiry(
    req: InquiryCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Submit a pharmacy support inquiry (public or authenticated)."""
    message = sanitize_text(req.message).strip()
    if not message:
        raise HTTPException(status_code=400, detail="Inquiry message is required")

    user_id = None
    name = sanitize_text(req.name).strip() if req.name else None
    email = sanitize_text(req.email).strip() if req.email else None

    auth_header = request.headers.get("authorization", "")
    if auth_header.lower().startswith("bearer "):
        token = auth_header.split(" ", 1)[1].strip()
        payload = decode_access_token(token)
        if payload and payload.get("sub"):
            try:
                user = db.query(User).filter(User.id == int(payload["sub"])).first()
                if user:
                    user_id = user.id
                    name = name or user.full_name
                    email = email or user.email
            except (ValueError, TypeError):
                pass

    inquiry = SupportInquiry(
        user_id=user_id,
        name=name,
        email=email,
        message=message,
        status="OPEN",
    )
    db.add(inquiry)
    db.commit()
    db.refresh(inquiry)
    return {
        "id": inquiry.id,
        "status": inquiry.status,
        "message": "Your inquiry has been received by our pharmacy team.",
    }


@router.get("/inquiries")
def list_inquiries(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    """Pharmacist/admin list of support inquiries."""
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    rows = (
        db.query(SupportInquiry)
        .options(joinedload(SupportInquiry.user))
        .order_by(SupportInquiry.created_at.desc())
        .all()
    )
    return [
        {
            "id": r.id,
            "name": r.name or (r.user.full_name if r.user else "Guest"),
            "email": r.email or (r.user.email if r.user else ""),
            "message": r.message,
            "status": r.status,
            "response": r.response,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


class InquiryRespond(BaseModel):
    response: str


@router.post("/inquiries/{inquiry_id}/respond")
def respond_inquiry(
    inquiry_id: int,
    body: InquiryRespond,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    if not _has_staff_role(current_user):
        raise HTTPException(status_code=403, detail="Unauthorized")
    row = db.query(SupportInquiry).filter(SupportInquiry.id == inquiry_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="Inquiry not found")
    row.response = sanitize_text(body.response)
    row.status = "RESPONDED"
    db.commit()
    db.refresh(row)
    return {"id": row.id, "status": row.status, "response": row.response}
