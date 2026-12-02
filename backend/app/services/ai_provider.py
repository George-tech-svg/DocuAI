"""Replaceable interface for model calls. Sensitive folders currently warn users;
they still send selected text to the configured provider when they ask a question.
"""
from __future__ import annotations

from contextvars import ContextVar
from contextlib import contextmanager
import json
from typing import Callable, Iterator, Protocol

import httpx

from app.core.config import get_settings

_stream_sink: ContextVar[Callable[[dict], object] | None] = ContextVar('chat_stream_sink', default=None)
_stream_active: ContextVar[bool] = ContextVar('chat_stream_active', default=False)


@contextmanager
def chat_stream_sink(sink: Callable[[dict], object]) -> Iterator[None]:
    token = _stream_sink.set(sink)
    try:
        yield
    finally:
        _stream_sink.reset(token)


@contextmanager
def stream_answer_tokens() -> Iterator[None]:
    token = _stream_active.set(True)
    try:
        yield
    finally:
        _stream_active.reset(token)


async def emit_chat_stream_event(event: dict) -> None:
    sink = _stream_sink.get()
    if sink is not None:
        result = sink(event)
        if hasattr(result, '__await__'):
            await result


class AIProvider(Protocol):
    async def complete(self, messages: list[dict[str, str]], *, model: str,
                       temperature: float, max_tokens: int,
                       timeout: httpx.Timeout) -> str: ...


class DeepSeekProvider:
    """Current hosted provider implementation; keep provider credentials server-side."""
    endpoint = "https://api.deepseek.com/chat/completions"

    async def complete(self, messages: list[dict[str, str]], *, model: str,
                       temperature: float = 0.1, max_tokens: int = 900,
                       timeout: httpx.Timeout | None = None) -> str:
        settings = get_settings()
        if not settings.DEEPSEEK_API_KEY:
            raise RuntimeError("DEEPSEEK_API_KEY is not configured")
        async with httpx.AsyncClient(timeout=timeout or httpx.Timeout(60)) as client:
            headers = {"Authorization": f"Bearer {settings.DEEPSEEK_API_KEY}"}
            payload = {"model": model, "messages": messages, "temperature": temperature,
                       "max_tokens": max_tokens, "thinking": {"type": "disabled"},
                       "stream": bool(_stream_active.get() and _stream_sink.get())}
            if payload['stream']:
                parts = []
                async with client.stream('POST', self.endpoint, headers=headers, json=payload) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if not line.startswith('data:'):
                            continue
                        data = line[5:].strip()
                        if data == '[DONE]':
                            break
                        chunk = json.loads(data)
                        choices = chunk.get('choices') or []
                        delta = choices[0].get('delta', {}).get('content') if choices else None
                        if isinstance(delta, str) and delta:
                            parts.append(delta)
                            await emit_chat_stream_event({'type': 'token', 'text': delta})
                answer = ''.join(parts)
            else:
                response = await client.post(self.endpoint, headers=headers,
                    json={**payload, 'stream': False})
                response.raise_for_status()
                answer = response.json()["choices"][0]["message"]["content"]
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError("AI provider returned an empty answer")
            return answer.strip()


def get_ai_provider() -> AIProvider:
    """Central provider factory. Swap this factory to support a self-hosted model."""
    return DeepSeekProvider()


def active_model_name() -> str:
    model = get_settings().DEEPSEEK_MODEL.strip()
    # Keep production compatibility with deployments that still name retired IDs.
    return "deepseek-flash" if model in {"deepseek-chat", "deepseek-reasoner"} else model
