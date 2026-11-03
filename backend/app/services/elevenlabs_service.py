"""
ElevenLabs Conversational AI bridge service.

Generates signed URLs for the patient's browser to connect directly
to ElevenLabs' WebRTC gateway. The AI agent on ElevenLabs is configured
with tool-calling webhooks that hit our FastAPI backend.
"""
import httpx
import structlog
from datetime import datetime, timezone

from app.config import get_settings

settings = get_settings()
log = structlog.get_logger()

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"


async def get_signed_url(session_id: str, language: str = "en") -> dict:
    """
    Request a signed WebRTC URL from ElevenLabs for a browser session.

    The patient's browser uses this URL to connect directly to ElevenLabs
    Conversational AI gateway — no audio passes through our server.

    Returns:
        {
            "signed_url": "wss://...",
            "expires_at": "ISO8601",
            "session_id": "...",
        }
    """
    if not settings.elevenlabs_api_key or not settings.elevenlabs_agent_id:
        raise ValueError(
            "ELEVENLABS_API_KEY and ELEVENLABS_AGENT_ID must be set in environment."
        )

    log.info("elevenlabs.get_signed_url", session_id=session_id, language=language)

    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.get(
            f"{ELEVENLABS_API_BASE}/convai/conversation/get_signed_url",
            params={"agent_id": settings.elevenlabs_agent_id},
            headers={
                "xi-api-key": settings.elevenlabs_api_key,
                "Content-Type": "application/json",
            },
        )
        resp.raise_for_status()
        data = resp.json()

    signed_url = data.get("signed_url", "")
    log.info("elevenlabs.signed_url_obtained", session_id=session_id)

    return {
        "signed_url": signed_url,
        "session_id": session_id,
        "agent_id": settings.elevenlabs_agent_id,
        "language": language,
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }


async def end_conversation(conversation_id: str) -> bool:
    """Signal ElevenLabs to gracefully end a conversation session."""
    if not settings.elevenlabs_api_key:
        return False
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            resp = await client.post(
                f"{ELEVENLABS_API_BASE}/convai/conversations/{conversation_id}/end",
                headers={"xi-api-key": settings.elevenlabs_api_key},
            )
            return resp.is_success
    except Exception as exc:
        log.warning("elevenlabs.end_conversation.failed", error=str(exc))
        return False


async def get_conversation_transcript(conversation_id: str) -> dict | None:
    """Fetch full conversation transcript from ElevenLabs for a completed session."""
    if not settings.elevenlabs_api_key:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(
                f"{ELEVENLABS_API_BASE}/convai/conversations/{conversation_id}",
                headers={"xi-api-key": settings.elevenlabs_api_key},
            )
            if resp.is_success:
                return resp.json()
    except Exception as exc:
        log.warning("elevenlabs.get_transcript.failed", error=str(exc))
    return None


_AUDIO_CACHE: dict[str, bytes] = {}


async def _synthesize_edge_tts(text: str, language: str = "en") -> bytes | None:
    """
    Synthesizes natural speech using Microsoft Edge Neural TTS (100% Free & Unlimited).
    Uses hi-IN-SwaraNeural (Indian female) for Hindi/Hinglish, and en-IN-NeerjaNeural for Indian English.
    """
    try:
        import edge_tts
        voice = "hi-IN-SwaraNeural" if language == "hi" else "en-IN-NeerjaNeural"
        comm = edge_tts.Communicate(text, voice)
        chunks = []
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                chunks.append(chunk["data"])
        audio_data = b"".join(chunks)
        if audio_data:
            log.info("tts.edge_synthesized", bytes_len=len(audio_data), voice=voice)
            return audio_data
    except Exception as exc:
        log.warning("tts.edge_failed", error=str(exc))
    return None


async def synthesize_speech(text: str, language: str = "en") -> bytes | None:
    """
    Synthesize natural human speech audio for text.
    Prioritizes ElevenLabs if configured with active quota, and seamlessly falls back
    to Microsoft Edge Neural TTS (hi-IN-SwaraNeural / en-IN-NeerjaNeural) for 100% free, unlimited, high-quality voice.
    """
    if not text or not text.strip():
        return None

    clean_text = text.strip()
    cache_key = f"{language}:{clean_text}"
    if cache_key in _AUDIO_CACHE:
        log.info("tts.cache_hit", length=len(clean_text))
        return _AUDIO_CACHE[cache_key]

    # 1. Try ElevenLabs if configured
    if settings.elevenlabs_api_key and settings.elevenlabs_agent_id != "mock_agent_id_for_dev":
        voice_id = settings.elevenlabs_voice_id_en if language != "hi" else (settings.elevenlabs_voice_id_hi or settings.elevenlabs_voice_id_en)
        if not voice_id or voice_id == "mock_hindi_voice_id":
            voice_id = "EXAVITQu4vr4xnSDxMaL"

        headers = {
            "xi-api-key": settings.elevenlabs_api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }

        payload = {
            "text": clean_text,
            "model_id": "eleven_turbo_v2_5",
            "voice_settings": {
                "stability": 0.5,
                "similarity_boost": 0.75,
                "style": 0.0,
                "use_speaker_boost": True,
            },
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    f"{ELEVENLABS_API_BASE}/text-to-speech/{voice_id}",
                    headers=headers,
                    json=payload,
                    params={"output_format": "mp3_44100_128"},
                )
                if resp.status_code == 200:
                    audio_bytes = resp.content
                    if len(_AUDIO_CACHE) < 200:
                        _AUDIO_CACHE[cache_key] = audio_bytes
                    log.info("elevenlabs.tts_synthesized", bytes_len=len(audio_bytes), voice_id=voice_id)
                    return audio_bytes
                else:
                    log.warning("elevenlabs.tts_failed_trying_edge", status=resp.status_code)
        except Exception as exc:
            log.warning("elevenlabs.tts_exception_trying_edge", error=str(exc))

    # 2. Free Indian Neural Voice fallback via edge-tts (Swara / Neerja)
    edge_audio = await _synthesize_edge_tts(clean_text, language)
    if edge_audio:
        if len(_AUDIO_CACHE) < 200:
            _AUDIO_CACHE[cache_key] = edge_audio
        return edge_audio

    return None


