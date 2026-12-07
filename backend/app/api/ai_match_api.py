from fastapi import APIRouter, Depends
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
