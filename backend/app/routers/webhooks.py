"""Webhooks router — receives callbacks from n8n and ElevenLabs."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession
from app.database import get_db
import structlog

router = APIRouter()
log = structlog.get_logger()


@router.post("/webhooks/elevenlabs/conversation-end", summary="ElevenLabs conversation end callback")
async def elevenlabs_conversation_end(request: Request, db: AsyncSession = Depends(get_db)):
    """Receives conversation-end events from ElevenLabs to update call session records."""
    body = await request.json()
    log.info("webhook.elevenlabs.conversation_end", payload_keys=list(body.keys()))
    # TODO: update call session with transcript, outcome, conversation_id
    return {"status": "received"}


@router.post("/webhooks/n8n/notification-status", summary="n8n notification delivery status")
async def n8n_notification_status(request: Request, db: AsyncSession = Depends(get_db)):
    """Receives email delivery status updates from n8n."""
    body = await request.json()
    log.info("webhook.n8n.notification_status", body=body)
    return {"status": "received"}
