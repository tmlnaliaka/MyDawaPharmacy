from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List, Optional
from pydantic import BaseModel

from app.models.models import Consultation, User
from app.api.v1.endpoints.auth import get_current_active_user
from app.db.base import get_db

router = APIRouter()


class ConsultationCreate(BaseModel):
    message: str


class ConsultationResponse(BaseModel):
    id: int
    status: str
    request: str
    response: Optional[str] = None


@router.post("/consultations", response_model=dict)
def create_consultation(
    body: ConsultationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    consult = Consultation(
        user_id=current_user.id,
        request_message=body.message,
    )
    db.add(consult)
    db.commit()
    db.refresh(consult)
    return {"id": consult.id, "status": consult.status}


@router.get("/consultations", response_model=List[ConsultationResponse])
def list_consultations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_active_user),
):
    cons = (
        db.query(Consultation)
        .filter(Consultation.user_id == current_user.id)
        .all()
    )
    return [
        {
            "id": c.id,
            "status": c.status,
            "request": c.request_message,
            "response": c.doctor_response,
        }
        for c in cons
    ]
