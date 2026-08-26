from __future__ import annotations

import json
import os
from typing import Any
from urllib.error import URLError
from urllib.request import Request, urlopen

from .models import Source


class LLMError(RuntimeError):
    pass


class EvidenceWriter:
    """Optional provider adapter. Tools and policy decisions remain local and authoritative."""

    def __init__(self) -> None:
        self.provider = os.getenv("LLM_PROVIDER", "none").lower()

    @property
    def enabled(self) -> bool:
        return (self.provider == "groq" and bool(os.getenv("GROQ_API_KEY"))) or (self.provider == "gemini" and bool(os.getenv("GEMINI_API_KEY")))

    def write(self, question: str, deterministic_answer: str, sources: list[Source]) -> str:
        if not self.enabled:
            return deterministic_answer
        evidence = "\n\n".join(f"[{item.document}; {item.section}; authority={item.authority}; {item.status}]\n{item.text[:1200]}" for item in sources[:4])
        prompt = (
            "You are ParcelPilot's internal support evidence writer. Rewrite the draft as a concise answer. "
            "Use only the provided draft and evidence. Do not invent policy terms, calculations, customer facts, or actions. "
            "Keep uncertainty and source precedence explicit.\n\n"
            f"Question: {question}\n\nDraft: {deterministic_answer}\n\nEvidence:\n{evidence}"
        )
        try:
            if self.provider == "groq":
                return self._groq(prompt)
            if self.provider == "gemini":
                return self._gemini(prompt)
        except (URLError, KeyError, ValueError, TimeoutError) as exc:
            raise LLMError("Provider request failed; returning verified local evidence instead.") from exc
        return deterministic_answer

    @staticmethod
    def _post(url: str, payload: dict[str, Any], headers: dict[str, str]) -> dict[str, Any]:
        request = Request(url, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", **headers}, method="POST")
        with urlopen(request, timeout=20) as response:  # nosec B310 - configured fixed HTTPS APIs only
            return json.loads(response.read().decode("utf-8"))

    def _groq(self, prompt: str) -> str:
        response = self._post("https://api.groq.com/openai/v1/chat/completions", {"model": os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"), "messages": [{"role": "user", "content": prompt}], "temperature": 0.1}, {"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"})
        return response["choices"][0]["message"]["content"].strip()

    def _gemini(self, prompt: str) -> str:
        model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={os.environ['GEMINI_API_KEY']}"
        response = self._post(url, {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0.1}}, {})
        return response["candidates"][0]["content"]["parts"][0]["text"].strip()
