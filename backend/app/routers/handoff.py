"""Handoff router — human escalation endpoints."""
import uuid
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
from app.services.notification_service import trigger_escalation_alert

router = APIRouter()


class EscalationRequest(BaseModel):
    call_session_id: str
    reason: str
    caller_phone_last4: str | None = None


@router.post("/handoff/escalate", summary="Trigger human escalation alert")
async def escalate(request: EscalationRequest, db: AsyncSession = Depends(get_db)):
    """Called by AI agent when it cannot help or detects emergency."""
    sent = await trigger_escalation_alert(
        call_session_id=uuid.UUID(request.call_session_id),
        reason=request.reason,
        caller_phone_last4=request.caller_phone_last4,
    )
    return {"escalated": sent, "call_session_id": request.call_session_id}
