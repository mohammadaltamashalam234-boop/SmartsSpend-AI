from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .. import models as m, schemas
from ..database import get_db
from ..deps import get_current_user

router = APIRouter(prefix="/api/notifications", tags=["Notifications"])


@router.get("", response_model=list[schemas.NotificationOut])
def list_notifications(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    return (db.query(m.Notification).filter_by(user_id=user.id)
            .order_by(m.Notification.created_at.desc(), m.Notification.id.desc()).limit(50).all())


@router.post("/{nid}/read", response_model=schemas.NotificationOut)
def mark_read(nid: int, user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = db.query(m.Notification).filter_by(id=nid, user_id=user.id).first()
    if not n:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    n.is_read = True
    db.commit()
    db.refresh(n)
    return n


@router.post("/read-all", status_code=status.HTTP_204_NO_CONTENT)
def mark_all_read(user: m.User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(m.Notification).filter_by(user_id=user.id, is_read=False).update({"is_read": True})
    db.commit()
