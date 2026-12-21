from __future__ import annotations

import os
from dataclasses import dataclass

import httpx


@dataclass(frozen=True)
class ModelResponse:
    content: str
    model: str
    tokens_used: int
    cost_usd: float


class LiteLlmClient:
    """Routes agent completions to LiteLLM, local Ollama, or offline mock mode."""

    def __init__(self, mode: str | None = None, base_url: str | None = None) -> None:
        self.mode = (mode or os.getenv("AGENT_MODEL_MODE", "mock")).lower()
        raw_url = base_url or os.getenv("LITELLM_BASE_URL", "http://localhost:4000")
        self.base_url = raw_url.rstrip("/")
        self.api_key = os.getenv("LITELLM_API_KEY", "")
        self.recorded_prompts: list[str] = []

    async def complete(
        self,
        *,
        model: str,
        agent_name: str,
        system_prompt: str,
        user_prompt: str,
    ) -> ModelResponse:
        self.recorded_prompts.append(f"{system_prompt}\n{user_prompt}")

        if self.mode == "ollama":
            ollama_url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434").rstrip("/")
            ollama_model = os.getenv("OLLAMA_MODEL", "llama3.1:8b")
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{ollama_url}/api/chat",
                    json={
                        "model": ollama_model,
                        "stream": False,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                text = str(resp.json().get("message", {}).get("content", ""))
                tokens = max(60, len(text.split()) * 2)
                return ModelResponse(
                    content=text,
                    model=f"ollama/{ollama_model}",
                    tokens_used=tokens,
                    cost_usd=0.0,
                )

        if self.mode == "litellm":
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"
            async with httpx.AsyncClient(timeout=30.0) as client:
                resp = await client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json={
                        "model": model,
                        "messages": [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ],
                    },
                )
                resp.raise_for_status()
                data = resp.json()
                text = str(data["choices"][0]["message"]["content"])
                usage = data.get("usage", {})
                tokens = int(usage.get("total_tokens", 180))
                return ModelResponse(
                    content=text,
                    model=model,
                    tokens_used=tokens,
                    cost_usd=round(tokens * 0.000015, 6),
                )

        summary = (
            f"[{agent_name}] Completed step cleanly using {model} "
            f"(prompt_chars={len(user_prompt)})."
        )
        tokens = 180 if model == "agent-fast" else 320
        cost = round(tokens * 0.00001, 6)
        return ModelResponse(
            content=summary,
            model=f"mock/{model}",
            tokens_used=tokens,
            cost_usd=cost,
        )
