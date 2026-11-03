"""
Groq Multi-API-Key Manager & Client.

Provides multi-key rotation and automatic fallback when a Groq API key
encounters rate limits (HTTP 429), quota exhaustion, or request errors.
"""
import re
import time
import httpx
import structlog
from app.config import get_settings

log = structlog.get_logger()


class GroqMultiKeyClient:
    """
    Manages a pool of Groq API keys with automatic round-robin and rate-limit rotation.
    """
    def __init__(self):
        self._keys: list[str] = []
        self._active_index: int = 0
        self._rate_limited_until: dict[str, float] = {}
        self._inaccessible_models: set[str] = set()
        self._refresh_keys()

    def _refresh_keys(self) -> list[str]:
        import os
        settings = get_settings()
        keys: list[str] = []

        # 1. Primary GROQ_API_KEY (Account 1 - tried first)
        raw_primary = os.environ.get("GROQ_API_KEY") or settings.groq_api_key or ""
        for k in raw_primary.split(","):
            k = k.strip()
            if k and k not in keys:
                keys.append(k)

        # 2. Additional / Fallback GROQ_API_KEYS (Account 2, Account 3, etc.)
        raw_keys = os.environ.get("GROQ_API_KEYS") or getattr(settings, "groq_api_keys", "") or ""
        for k in raw_keys.split(","):
            k = k.strip()
            if k and k not in keys:
                keys.append(k)

        self._keys = keys
        return self._keys

    def get_all_keys(self) -> list[str]:
        self._refresh_keys()
        return self._keys

    async def chat_completion(
        self,
        messages: list[dict[str, str]],
        model: str | None = None,
        max_tokens: int = 120,
        temperature: float = 0.35,
        timeout: float = 10.0,
    ) -> str | None:
        """
        Sends chat completion request to Groq API.
        If a key hits HTTP 429 (Rate Limit), it immediately rotates to the next key.
        """
        keys = self.get_all_keys()
        if not keys:
            log.warning("groq.no_keys_configured")
            return None

        settings = get_settings()
        chosen_model = model or settings.groq_model

        now = time.time()
        # Find candidates (prioritizing non-rate-limited keys)
        candidates = []
        for i in range(len(keys)):
            idx = (self._active_index + i) % len(keys)
            k = keys[idx]
            if self._rate_limited_until.get(k, 0) <= now:
                candidates.append((idx, k))

        # If all keys are marked as rate-limited, attempt all of them anyway
        if not candidates:
            candidates = [(i, keys[i]) for i in range(len(keys))]

        from app.intelligence.token_bucket import groq_rate_limiter
        await groq_rate_limiter.acquire(1.0)

        raw_models = [chosen_model, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile"]
        models_to_try = []
        for fb in raw_models:
            if fb not in models_to_try and fb not in self._inaccessible_models:
                models_to_try.append(fb)

        async with httpx.AsyncClient(timeout=timeout) as client:
            for m in models_to_try:
                model_succeeded = False
                for idx, key in candidates:
                    key_preview = f"{key[:7]}...{key[-4:]}" if len(key) > 12 else "key"
                    try:
                        res = await client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={
                                "Authorization": f"Bearer {key}",
                                "Content-Type": "application/json",
                                "User-Agent": "HealthcareVoiceAI/1.0",
                            },
                            json={
                                "model": m,
                                "messages": messages,
                                "temperature": temperature,
                                "max_tokens": max_tokens,
                            },
                        )

                        if res.is_success:
                            self._active_index = idx  # Keep using this successful key
                            data = res.json()
                            raw_content = data["choices"][0]["message"]["content"] or ""
                            # Strip thinking tags
                            cleaned = re.sub(r"<think>.*?</think>", "", raw_content, flags=re.DOTALL).strip()
                            cleaned = re.sub(r"^.*?</think>", "", cleaned, flags=re.DOTALL).strip()
                            cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL).strip()
                            cleaned = cleaned.replace("</think>", "").replace("<think>", "").strip()
                            # Strip accidental markdown
                            cleaned = cleaned.replace("**", "").replace("*", "").replace("`", "").strip()
                            if cleaned:
                                return cleaned

                        elif res.status_code == 404:
                            # Model not accessible on this account, record to avoid trying again
                            log.warning("groq.model_not_found_trying_fallback", model=m, key=key_preview)
                            self._inaccessible_models.add(m)
                            break

                        elif res.status_code == 429:
                            # Rate limit exceeded for this key
                            log.warning(
                                "groq.rate_limit_exceeded_rotating",
                                key=key_preview,
                                status=res.status_code,
                                detail=res.text[:120],
                            )
                            self._rate_limited_until[key] = now + 120.0  # mark backoff for 2 minutes
                            self._active_index = (idx + 1) % len(keys)
                            continue  # Try next candidate key

                        else:
                            log.warning(
                                "groq.request_error",
                                key=key_preview,
                                status=res.status_code,
                                detail=res.text[:120],
                            )
                            continue

                    except (httpx.TimeoutException, httpx.RequestError) as err:
                        log.warning(
                            "groq.connection_timeout_or_error",
                            key=key_preview,
                            error=str(err),
                        )
                        self._active_index = (idx + 1) % len(keys)
                        continue

        return None

    async def chat_completion_with_tools(
        self,
        messages: list[dict],
        tools: list[dict] | None = None,
        tool_choice: str = "auto",
        model: str | None = None,
        max_tokens: int = 250,
        temperature: float = 0.25,
        timeout: float = 12.0,
    ) -> dict | None:
        """
        Sends chat completion request with tool calling to Groq API.
        Returns the raw message dict: {"role": "assistant", "content": ..., "tool_calls": [...]}
        Automatically rotates keys on HTTP 429.
        """
        keys = self.get_all_keys()
        if not keys:
            log.warning("groq.no_keys_configured")
            return None

        settings = get_settings()
        chosen_model = model or settings.groq_model

        now = time.time()
        candidates = []
        for i in range(len(keys)):
            idx = (self._active_index + i) % len(keys)
            k = keys[idx]
            if self._rate_limited_until.get(k, 0) <= now:
                candidates.append((idx, k))
        if not candidates:
            candidates = [(i, keys[i]) for i in range(len(keys))]

        from app.intelligence.token_bucket import groq_rate_limiter
        await groq_rate_limiter.acquire(1.0)

        raw_models = [chosen_model, "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b", "llama-3.3-70b-versatile"]
        models_to_try = []
        for fb in raw_models:
            if fb not in models_to_try and fb not in self._inaccessible_models:
                models_to_try.append(fb)

        async with httpx.AsyncClient(timeout=timeout) as client:
            for m in models_to_try:
                body: dict = {
                    "model": m,
                    "messages": messages,
                    "temperature": temperature,
                    "max_tokens": max_tokens,
                }
                if tools:
                    body["tools"] = tools
                    body["tool_choice"] = tool_choice

                for idx, key in candidates:
                    key_preview = f"{key[:7]}...{key[-4:]}" if len(key) > 12 else "key"
                    try:
                        res = await client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={
                                "Authorization": f"Bearer {key}",
                                "Content-Type": "application/json",
                                "User-Agent": "HealthcareVoiceAI/1.0",
                            },
                            json=body,
                        )

                        if res.is_success:
                            self._active_index = idx
                            data = res.json()
                            msg = data["choices"][0]["message"]
                            # Clean content if present
                            if msg.get("content"):
                                raw_content = msg["content"]
                                cleaned = re.sub(r"<think>.*?</think>", "", raw_content, flags=re.DOTALL).strip()
                                cleaned = re.sub(r"^.*?</think>", "", cleaned, flags=re.DOTALL).strip()
                                cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL).strip()
                                cleaned = cleaned.replace("</think>", "").replace("<think>", "").strip()
                                cleaned = cleaned.replace("**", "").replace("*", "").replace("`", "").strip()
                                msg["content"] = cleaned
                            return msg

                        elif res.status_code == 429:
                            retry_after = 1.0
                            try:
                                raw_ra = res.headers.get("retry-after")
                                if raw_ra:
                                    retry_after = float(raw_ra)
                            except Exception:
                                pass
                            log.warning(
                                "groq.tools.rate_limited_sleeping",
                                key=key_preview,
                                wait_seconds=retry_after,
                            )
                            import asyncio
                            await asyncio.sleep(min(retry_after, 2.0))
                            try:
                                retry_res = await client.post(
                                    "https://api.groq.com/openai/v1/chat/completions",
                                    headers={
                                        "Authorization": f"Bearer {key}",
                                        "Content-Type": "application/json",
                                        "User-Agent": "HealthcareVoiceAI/1.0",
                                    },
                                    json=body,
                                )
                                if retry_res.is_success:
                                    data = retry_res.json()
                                    msg = data["choices"][0]["message"]
                                    if msg.get("content"):
                                        raw_content = msg["content"]
                                        cleaned = re.sub(r"<think>.*?</think>", "", raw_content, flags=re.DOTALL).strip()
                                        cleaned = re.sub(r"^.*?</think>", "", cleaned, flags=re.DOTALL).strip()
                                        cleaned = re.sub(r"<think>.*$", "", cleaned, flags=re.DOTALL).strip()
                                        cleaned = cleaned.replace("</think>", "").replace("<think>", "").strip()
                                        cleaned = cleaned.replace("**", "").replace("*", "").replace("`", "").strip()
                                        msg["content"] = cleaned
                                    return msg
                            except Exception as retry_err:
                                log.warning("groq.tools.retry_failed", error=str(retry_err))

                            self._rate_limited_until[key] = now + 5.0
                            self._active_index = (idx + 1) % len(keys)
                            continue
                        elif res.status_code == 404:
                            log.warning("groq.tools.model_not_found_trying_fallback", model=m, key=key_preview)
                            self._inaccessible_models.add(m)
                            break

                        else:
                            log.warning("groq.tools.request_error", key=key_preview, status=res.status_code, detail=res.text[:120])
                            continue

                    except (httpx.TimeoutException, httpx.RequestError) as err:
                        log.warning("groq.tools.connection_timeout_or_error", key=key_preview, error=str(err))
                        self._active_index = (idx + 1) % len(keys)
                        continue

        return None

    async def transcribe_audio(
        self,
        audio_bytes: bytes,
        filename: str = "audio.webm",
        content_type: str = "audio/webm",
        language: str = "hi",
        prompt: str = "Doctor appointment, fever, cold, Priya, clinic, City MultiCare",
        timeout: float = 15.0,
    ) -> str | None:
        """
        Transcribes voice audio using Groq's high-speed Whisper Large v3 Turbo.
        Supports webm, wav, ogg, mp3, m4a.
        """
        keys = self.get_all_keys()
        if not keys:
            log.warning("groq.transcribe.no_keys")
            return None

        now = time.time()
        candidates = []
        for i in range(len(keys)):
            idx = (self._active_index + i) % len(keys)
            k = keys[idx]
            if self._rate_limited_until.get(k, 0) <= now:
                candidates.append((idx, k))
        if not candidates:
            candidates = [(i, keys[i]) for i in range(len(keys))]

        async with httpx.AsyncClient(timeout=timeout) as client:
            for idx, key in candidates:
                key_preview = f"{key[:7]}...{key[-4:]}" if len(key) > 12 else "key"
                try:
                    files = {"file": (filename, audio_bytes, content_type)}
                    data = {
                        "model": "whisper-large-v3-turbo",
                        "response_format": "json",
                        "temperature": "0.0",
                    }
                    if language in ["hi", "en"]:
                        data["language"] = language
                    if prompt:
                        data["prompt"] = prompt

                    res = await client.post(
                        "https://api.groq.com/openai/v1/audio/transcriptions",
                        headers={"Authorization": f"Bearer {key}"},
                        files=files,
                        data=data,
                    )

                    if res.is_success:
                        self._active_index = idx
                        result_data = res.json()
                        text = result_data.get("text", "").strip()
                        log.info("groq.transcribe.success", length=len(text), key=key_preview)
                        return text
                    elif res.status_code == 429:
                        log.warning("groq.transcribe.rate_limit", key=key_preview)
                        self._rate_limited_until[key] = now + 120.0
                        self._active_index = (idx + 1) % len(keys)
                        continue
                    else:
                        log.warning("groq.transcribe.error", status=res.status_code, detail=res.text[:120])
                        continue
                except Exception as exc:
                    log.warning("groq.transcribe.exception", error=str(exc))
                    self._active_index = (idx + 1) % len(keys)
                    continue

        return None


# Global singleton instance
groq_pool = GroqMultiKeyClient()

