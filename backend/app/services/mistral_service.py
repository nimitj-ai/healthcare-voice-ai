"""
Mistral AI Client Service — Flagship Reasoning & Multilingual Dialogue.

Uses Mistral's flagship reasoning models (mistral-medium-latest / mistral-small-latest)
with automatic fallback to the Groq pool if the Mistral key is unconfigured or unavailable.
"""
import json
import re
import httpx
import structlog
from typing import Any, Dict, List, Optional

from app.config import get_settings
from app.services.groq_service import groq_pool

log = structlog.get_logger()
settings = get_settings()


class MistralClient:
    """
    Client for Mistral AI reasoning models with automatic JSON parsing and Groq fallback.
    """

    def __init__(self):
        self._api_url = "https://api.mistral.ai/v1/chat/completions"

    def get_api_key(self) -> str:
        import os
        from pathlib import Path
        key = os.environ.get("MISTRAL_API_KEY") or getattr(settings, "mistral_api_key", "")
        if key:
            return key
        for p in [Path(".env"), Path("/app/.env"), Path("../.env")]:
            if p.exists():
                try:
                    for line in p.read_text().splitlines():
                        line = line.strip()
                        if line.startswith("MISTRAL_API_KEY="):
                            val = line.split("=", 1)[1].strip().strip('"').strip("'")
                            if val:
                                return val
                except Exception:
                    pass
        return ""

    def get_model(self) -> str:
        import os
        from pathlib import Path
        m = os.environ.get("MISTRAL_MODEL") or getattr(settings, "mistral_model", "")
        if m:
            return m
        for p in [Path(".env"), Path("/app/.env"), Path("../.env")]:
            if p.exists():
                try:
                    for line in p.read_text().splitlines():
                        line = line.strip()
                        if line.startswith("MISTRAL_MODEL="):
                            val = line.split("=", 1)[1].strip().strip('"').strip("'")
                            if val:
                                return val
                except Exception:
                    pass
        return "mistral-medium-latest"

    async def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 150,
        temperature: float = 0.2,
        timeout: float = 10.0,
        response_format: Optional[Dict[str, str]] = None,
    ) -> Optional[str]:
        """
        Executes chat completion via Mistral AI.
        Falls back to Groq pool if Mistral API key is not configured or encounters errors.
        """
        api_key = self.get_api_key().strip()
        if not api_key:
            # Mistral not configured, fallback to Groq pool
            return await groq_pool.chat_completion(
                messages=messages,
                max_tokens=max_tokens,
                temperature=temperature,
                timeout=timeout,
            )

        chosen_model = model or self.get_model()
        models_to_try = [chosen_model]
        for fallback_m in ["ministral-8b-latest", "ministral-3b-latest", "mistral-small-latest"]:
            if fallback_m not in models_to_try:
                models_to_try.append(fallback_m)

        payload: Dict[str, Any] = {
            "model": chosen_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        if response_format:
            payload["response_format"] = response_format

        async with httpx.AsyncClient(timeout=timeout) as client:
            for m in models_to_try:
                payload["model"] = m
                try:
                    res = await client.post(
                        self._api_url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                            "User-Agent": "HealthcareVoiceAI/1.0",
                        },
                        json=payload,
                    )

                    if res.is_success:
                        data = res.json()
                        content = data["choices"][0]["message"]["content"] or ""
                        # Clean thinking tags or accidental markdown
                        cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
                        cleaned = cleaned.replace("**", "").replace("*", "").replace("`", "").strip()
                        if cleaned:
                            return cleaned

                    elif res.status_code == 429:
                        log.warning("mistral.rate_limited", model=m, status=res.status_code)
                        continue
                    else:
                        log.warning("mistral.api_error", model=m, status=res.status_code, detail=res.text[:120])
                        continue

                except Exception as exc:
                    log.warning("mistral.connection_error", model=m, error=str(exc))
                    continue

        # If Mistral fails or is unavailable, fallback to Groq
        log.info("mistral.falling_back_to_groq")
        return await groq_pool.chat_completion(
            messages=messages,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
        )

    async def chat_completion_json(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 250,
        temperature: float = 0.1,
        timeout: float = 10.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Executes completion with JSON mode, returning a parsed Python dictionary.
        """
        raw_text = await self.chat_completion(
            messages=messages,
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            timeout=timeout,
            response_format={"type": "json_object"},
        )
        if not raw_text:
            return None

        clean_str = raw_text.strip()
        if "```" in clean_str:
            clean_str = re.sub(r"^```(?:json)?\s*", "", clean_str, flags=re.MULTILINE)
            clean_str = re.sub(r"```\s*$", "", clean_str, flags=re.MULTILINE).strip()

        try:
            json_match = re.search(r"\{[\s\S]*\}", clean_str)
            return json.loads(json_match.group(0) if json_match else clean_str)
        except Exception as exc:
            log.warning("mistral.json_parse_error", error=str(exc), raw_text=clean_str[:100])
            return None


# Global singleton instance
mistral_client = MistralClient()
