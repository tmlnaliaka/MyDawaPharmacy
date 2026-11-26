from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel, EmailStr
from app.db.base import get_db
from app.models.models import SiteContent, NewsletterSubscriber

router = APIRouter()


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
