"""Admin-only diagnostics. General business inference stays internal."""
from fastapi import APIRouter, Depends, HTTPException

from app.core.auth_deps import require_admin
from app.core.config import settings
from app.services.llm_service import LLMError, chat, connection_status

router = APIRouter(prefix="/api/llm", tags=["llm"], dependencies=[Depends(require_admin)])


@router.get("/status")
def status():
    return connection_status()


@router.post("/check")
def check_connection():
    """Explicit one-shot check; no user/business data is sent or stored."""
    try:
        result = chat([{"role": "user", "content": "Write a Python function named ping that returns the string OK. Return only the code."}],
                      max_output_tokens=min(512, settings.LLM_MAX_OUTPUT_TOKENS))
    except LLMError as exc:
        raise HTTPException(status_code=exc.status_code,
                            detail={"code": exc.code, "message": str(exc)}) from None
    return {"connected": True, "model": result.model, "content": result.content, "usage": result.usage}
