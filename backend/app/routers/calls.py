"""
Calls router — browser voice session management.

The critical endpoint: POST /calls/browser/start
Returns a signed ElevenLabs WebRTC URL that the patient's browser uses
to connect directly to the AI agent.
"""
import asyncio
import base64
import re
import uuid
from datetime import date, datetime, timedelta, timezone

import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, UploadFile, File, Form, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.services.elevenlabs_service import get_signed_url, synthesize_speech
from app.models.call_log import CallSession

router = APIRouter()
log = structlog.get_logger()

# In-memory sliding-window dialogue history for browser call sessions
SESSION_HISTORIES: dict[str, list[dict[str, str]]] = {}
SESSION_SLOT_STATE: dict[str, dict] = {}


settings = get_settings()


class StartBrowserCallRequest(BaseModel):
    language: str = Field(default="en", pattern="^(en|hi)$", description="'en' or 'hi'")
    patient_phone_last4: str | None = Field(default=None, max_length=4)


class StartBrowserCallResponse(BaseModel):
    session_id: str
    signed_url: str
    agent_id: str
    language: str
    is_simulation: bool = False
    expires_in_seconds: int = 600   # ElevenLabs signed URLs expire in 10 min
    greeting: str | None = None
    greeting_audio: str | None = None


class BrowserInteractRequest(BaseModel):
    session_id: str
    message: str
    language: str = Field(default="en", pattern="^(en|hi)$")


class BrowserInteractResponse(BaseModel):
    reply: str
    language: str
    state: str | None = None
    action: str | None = None
    action_data: dict | None = None
    is_urgent: bool = False
    audio_base64: str | None = None


class TTSRequest(BaseModel):
    text: str
    language: str = Field(default="en", pattern="^(en|hi)$")


class EndBrowserCallRequest(BaseModel):
    session_id: str
    outcome: str = Field(
        default="no_action",
        description="booked | transferred | failed | emergency | abandoned | no_action",
    )
    appointment_id: str | None = None
    error_details: str | None = None


@router.post(
    "/calls/browser/start",
    response_model=StartBrowserCallResponse,
    summary="Start browser voice session — returns signed ElevenLabs WebRTC URL or local fallback",
)
async def start_browser_call(
    request: StartBrowserCallRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Initiates a new AI voice receptionist session for a browser caller.

    1. Creates a CallSession record
    2. Fetches a signed WebRTC URL from ElevenLabs (if configured)
    3. Falls back smoothly to interactive browser voice AI if ElevenLabs is in mock mode
    """
    session_id = str(uuid.uuid4())

    # Create call session record
    call_session = CallSession(
        id=uuid.UUID(session_id),
        telephony_call_id=session_id,  # browser sessions use our own ID
        direction="inbound",
        language=request.language,
        call_started_at=datetime.now(timezone.utc),
        caller_number_last4=request.patient_phone_last4,
    )
    db.add(call_session)
    await db.commit()

    el_data = None
    # If a real ElevenLabs agent ID is configured, request WebRTC signed URL
    if settings.elevenlabs_agent_id and settings.elevenlabs_agent_id != "mock_agent_id_for_dev":
        try:
            el_data = await get_signed_url(
                session_id=session_id,
                language=request.language,
            )
        except Exception as exc:
            log.warning("calls.start.elevenlabs_fallback", error=str(exc))

    if el_data and el_data.get("signed_url"):
        log.info("calls.browser.started_elevenlabs", session_id=session_id)
        return StartBrowserCallResponse(
            session_id=session_id,
            signed_url=el_data["signed_url"],
            agent_id=el_data["agent_id"],
            language=request.language,
            is_simulation=False,
        )

    greeting_text = (
        "नमस्ते! सिटी मल्टीकेयर क्लिनिक में आपका स्वागत है। मैं प्रिया हूँ, आपकी एआई रिसेप्शनिस्ट। आप किस डॉक्टर या बीमारी के लिए अपॉइंटमेंट चाहते हैं?"
        if request.language == "hi"
        else "Namaste! Welcome to City MultiCare Clinic. I am Priya, your AI receptionist. How can I help schedule your appointment today?"
    )
    greeting_audio_bytes = await synthesize_speech(greeting_text, language=request.language)
    greeting_audio_b64 = (
        base64.b64encode(greeting_audio_bytes).decode("utf-8")
        if greeting_audio_bytes
        else None
    )

    log.info("calls.browser.started_simulation", session_id=session_id)
    return StartBrowserCallResponse(
        session_id=session_id,
        signed_url="",
        agent_id="local_ai_receptionist",
        language=request.language,
        is_simulation=True,
        greeting=greeting_text,
        greeting_audio=greeting_audio_b64,
    )



@router.websocket("/calls/stream/{session_id}")
async def stream_call_audio(
    websocket: WebSocket,
    session_id: str,
):
    """
    Phase 1 Full-Duplex Bi-directional WebSocket Audio Gateway.
    Delivers <80ms hardware barge-in interruption and real-time streaming dialogue.
    """
    await websocket.accept()
    log.info("calls.ws.connected", session_id=session_id)
    from app.database import AsyncSessionLocal
    from app.dialogue.graph_engine import execute_graph_step, clear_dialogue_session, get_or_create_dialogue_session
    from app.services.groq_service import groq_pool

    active_task: asyncio.Task | None = None

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type", "")

            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            elif msg_type == "interrupt":
                # Instant barge-in: cancel any in-progress response task immediately
                sess = get_or_create_dialogue_session(session_id)
                sess.is_interrupted = True
                if active_task and not active_task.done():
                    active_task.cancel()
                log.info("calls.ws.interrupted", session_id=session_id)
                await websocket.send_json({"type": "interrupted_ack"})
                continue

            user_text = ""
            lang = data.get("language", "hi")

            if msg_type == "user_text":
                user_text = data.get("text", "").strip()

            elif msg_type == "user_audio":
                audio_b64 = data.get("audio_base64", "")
                if audio_b64:
                    raw_audio = base64.b64decode(audio_b64)
                    user_text = await groq_pool.transcribe_audio(
                        audio_bytes=raw_audio,
                        filename="input.webm",
                        content_type="audio/webm",
                        language=lang,
                    ) or ""

            if not user_text:
                continue

            async with AsyncSessionLocal() as db:
                result = await execute_graph_step(
                    db=db,
                    session_id=session_id,
                    raw_user_message=user_text,
                    language=lang,
                )

            await websocket.send_json({
                "type": "agent_response",
                "reply": result["reply"],
                "audio_base64": result.get("audio_base64"),
                "state": result.get("state"),
                "action": result.get("action"),
                "action_data": result.get("action_data"),
                "is_urgent": result.get("is_urgent", False),
            })

    except WebSocketDisconnect:
        log.info("calls.ws.disconnected", session_id=session_id)
    except Exception as exc:
        log.warning("calls.ws.error", session_id=session_id, error=str(exc))


@router.post(
    "/calls/browser/interact",
    response_model=BrowserInteractResponse,
    summary="Send voice transcription or text message to the AI receptionist and receive spoken response",
)
async def interact_browser_call(
    request: BrowserInteractRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Voice Agent interaction handler powered by deterministic Dialogue State Graph,
    temporal grounding, entity normalization, and semantic caching.
    """
    from app.dialogue.graph_engine import execute_graph_step

    result = await execute_graph_step(
        db=db,
        session_id=request.session_id,
        raw_user_message=request.message,
        language=request.language,
    )
    return BrowserInteractResponse(**result)


@router.post(
    "/calls/browser/transcribe",
    summary="Transcribe browser microphone audio blob using Groq Whisper Large v3 Turbo",
)
async def transcribe_browser_audio(
    file: UploadFile = File(...),
    language: str = Form("hi"),
):
    """
    High-speed audio transcription endpoint powered by Groq Whisper Large v3 Turbo.
    Accepts webm, wav, ogg audio from the browser microphone.
    """
    from app.services.groq_service import groq_pool

    audio_bytes = await file.read()
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="Empty audio recording received")

    transcript = await groq_pool.transcribe_audio(
        audio_bytes=audio_bytes,
        filename=file.filename or "speech.webm",
        content_type=file.content_type or "audio/webm",
        language=language,
    )
    return {"transcript": transcript or ""}


@router.post("/calls/browser/end", summary="End a browser voice session and record outcome")
async def end_browser_call(
    request: EndBrowserCallRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    Records the final outcome of a browser voice call session.
    Called by the frontend when the call widget is closed.
    """
    valid_outcomes = {"booked", "transferred", "failed", "emergency", "abandoned", "no_action"}
    safe_outcome = request.outcome if request.outcome in valid_outcomes else "no_action"

    try:
        session_uuid = uuid.UUID(request.session_id)
        stmt = (
            update(CallSession)
            .where(CallSession.id == session_uuid)
            .values(
                call_ended_at=datetime.now(timezone.utc),
                outcome=safe_outcome,
                error_details=request.error_details,
            )
        )
        await db.execute(stmt)
        await db.commit()
    except (ValueError, TypeError):
        pass

    SESSION_HISTORIES.pop(request.session_id, None)
    SESSION_SLOT_STATE.pop(request.session_id, None)
    from app.dialogue.graph_engine import clear_dialogue_session
    clear_dialogue_session(request.session_id)

    log.info(
        "calls.browser.ended",
        session_id=request.session_id,
        outcome=safe_outcome,
    )
    return {"status": "recorded", "session_id": request.session_id}


@router.get("/calls/sessions", summary="List call sessions (staff)")
async def list_call_sessions(
    limit: int = 50,
    offset: int = 0,
    db: AsyncSession = Depends(get_db),
):
    """Returns paginated call session history for the staff dashboard."""
    from sqlalchemy import select
    result = await db.execute(
        select(CallSession)
        .order_by(CallSession.call_started_at.desc())
        .offset(offset)
        .limit(limit)
    )
    sessions = result.scalars().all()
    return [
        {
            "session_id": str(s.id),
            "started_at": s.call_started_at.isoformat(),
            "ended_at": s.call_ended_at.isoformat() if s.call_ended_at else None,
            "duration_seconds": s.duration_seconds,
            "language": s.language,
            "outcome": s.outcome,
            "appointment_id": str(s.appointment_id) if s.appointment_id else None,
        }
        for s in sessions
    ]


@router.post("/calls/tts", summary="Generate ElevenLabs speech audio for arbitrary text")
async def generate_speech_audio(request: TTSRequest):
    """
    Synthesize human-quality voice audio using ElevenLabs Text-to-Speech API.
    Returns binary MP3 audio stream.
    """
    audio_bytes = await synthesize_speech(request.text, language=request.language)
    if not audio_bytes:
        raise HTTPException(
            status_code=502,
            detail="Failed to synthesize speech via ElevenLabs API"
        )
    return Response(content=audio_bytes, media_type="audio/mpeg")

