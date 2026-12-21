"""Configurable Generative AI Service Layer with structured JSON output and deterministic fallback."""

import json
import logging
import re
from typing import Any, Callable, Dict, Optional, Tuple

from flask import current_app

logger = logging.getLogger(__name__)


class AIService:
    """Unified Generative AI abstraction supporting Gemini, OpenAI, and deterministic fallback."""

    def __init__(
        self,
        provider: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        gemini_model: Optional[str] = None,
        openai_api_key: Optional[str] = None,
        openai_model: Optional[str] = None,
    ):
        self.provider = (provider or self._cfg("AI_PROVIDER", "auto")).lower()
        self.gemini_api_key = (gemini_api_key if gemini_api_key is not None else self._cfg("GEMINI_API_KEY", "")).strip()
        self.gemini_model = (gemini_model or self._cfg("GEMINI_MODEL", "gemini-2.5-flash")).strip()
        self.openai_api_key = (openai_api_key if openai_api_key is not None else self._cfg("OPENAI_API_KEY", "")).strip()
        self.openai_model = (openai_model or self._cfg("OPENAI_MODEL", "gpt-4o-mini")).strip()

    @staticmethod
    def _cfg(key: str, default: str = "") -> str:
        try:
            return str(current_app.config.get(key, default) or default)
        except RuntimeError:
            import os
            return str(os.environ.get(key, default) or default)

    def get_active_provider(self) -> str:
        """Return active provider name: 'gemini', 'openai', or 'fallback'."""
        if self.provider == "fallback":
            return "fallback"
        if self.provider == "gemini":
            return "gemini" if self.gemini_api_key else "fallback"
        if self.provider == "openai":
            return "openai" if self.openai_api_key else "fallback"
        # auto mode
        if self.gemini_api_key:
            return "gemini"
        if self.openai_api_key:
            return "openai"
        return "fallback"

    def is_ai_configured(self) -> bool:
        return self.get_active_provider() != "fallback"

    @staticmethod
    def _extract_json(text: str) -> Dict[str, Any]:
        """Parse JSON safely from LLM text output."""
        cleaned = text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        try:
            parsed = json.loads(cleaned)
            if isinstance(parsed, dict):
                return parsed
            return {"data": parsed}
        except json.JSONDecodeError:
            match = re.search(r"\{.*\}", cleaned, re.DOTALL)
            if match:
                return json.loads(match.group(0))
            raise

    def _call_gemini(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.gemini_api_key)
        response = client.models.generate_content(
            model=self.gemini_model,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_prompt,
                response_mime_type="application/json",
                temperature=0.3,
            ),
        )
        return self._extract_json(response.text or "{}")

    def _call_openai(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        from openai import OpenAI

        client = OpenAI(api_key=self.openai_api_key)
        response = client.chat.completions.create(
            model=self.openai_model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.3,
        )
        content = response.choices[0].message.content or "{}"
        return self._extract_json(content)

    def generate_structured_json(
        self,
        system_prompt: str,
        user_prompt: str,
        fallback_fn: Callable[[], Dict[str, Any]],
        strict: bool = False,
    ) -> Tuple[Dict[str, Any], str, str]:
        """
        Execute Generative AI for structured JSON or run deterministic fallback.

        When strict=True and a live AI provider is configured, API failures raise
        RuntimeError instead of silently falling back to deterministic data.

        Returns:
            (result_dict, mode, provider)
            where mode is 'ai' or 'fallback'
        """
        active = self.get_active_provider()
        if active == "gemini":
            try:
                result = self._call_gemini(system_prompt, user_prompt)
                return result, "ai", f"gemini:{self.gemini_model}"
            except Exception as exc:
                logger.warning("Gemini API call failed: %s", exc)
                if strict:
                    raise RuntimeError(f"Gemini AI execution failed: {exc}") from exc
        elif active == "openai":
            try:
                result = self._call_openai(system_prompt, user_prompt)
                return result, "ai", f"openai:{self.openai_model}"
            except Exception as exc:
                logger.warning("OpenAI API call failed: %s", exc)
                if strict:
                    raise RuntimeError(f"OpenAI execution failed: {exc}") from exc

        fallback_data = fallback_fn()
        return fallback_data, "fallback", "deterministic-engine"
