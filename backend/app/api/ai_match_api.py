from typing import Literal
from pydantic import BaseModel, Field
from app.services.monitor_assist import review_page, apply_review
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.schemas import User
from app.services.ai_match_confirmation import confirm

router = APIRouter(prefix="/api/match/ai", tags=["ai-match"])


@router.post("/confirm/{match_id}")
def confirm_candidate(match_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    try:
        return confirm(db, match_id, user)
    except Exception:
        db.rollback()
        raise


class MonitorDecision(BaseModel):
    match_id: int = Field(gt=0)
    version: str = Field(min_length=64, max_length=64)
    action: Literal["accept", "dispute", "undo"]
    model_id: int | None = None


@router.get("/monitor/{job_id}")
def monitors(job_id: int, scope: Literal["pending", "history"] = "pending",
             page: int = Query(1, ge=1), db: Session = Depends(get_db),
             user: User = Depends(get_current_user)):
    return review_page(db, user, job_id, scope, page)


@router.post("/monitor/{job_id}/review")
def monitor_review(job_id: int, body: MonitorDecision, db: Session = Depends(get_db),
                   user: User = Depends(get_current_user)):
    try:
        return apply_review(db, user, job_id, body)
    except Exception:
        db.rollback()
        raise
