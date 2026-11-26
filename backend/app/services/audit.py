from sqlalchemy.orm import Session
from app.models import models
import json
from datetime import datetime

def create_audit_log(db: Session, user_id: int, action: str, table: str, record_id: int, previous_values: dict, new_values: dict, ip_address: str = None, user_agent: str = None):
    log = models.AuditLog(
        user_id=user_id,
        action_taken=action,
        table_affected=table,
        record_id=record_id,
        previous_values=previous_values,
        new_values=new_values,
        ip_address=ip_address,
        user_agent=user_agent
    )
    db.add(log)
    return log