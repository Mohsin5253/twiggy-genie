"""Genie over HTTP: a streaming chat endpoint and the saved conversation."""

import logging
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from twiggy.agent.loop import load_chat, run_turn
from twiggy.api.commerce import sse
from twiggy.api.deps import CurrentUser, bearer_or_cookie
from twiggy.config import get_settings
from twiggy.security import RateLimiter

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/chat", tags=["genie"])
_limit = RateLimiter(get_settings().chat_rate_per_minute)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    session_id: str | None = Field(default=None, max_length=40)


@router.post("")
async def chat(body: ChatRequest, request: Request, user: CurrentUser) -> StreamingResponse:
    """Send a message. The reply is a server-sent event stream: text, tool calls, cards, usage."""
    _limit.check(user.id)
    token = bearer_or_cookie(request)
    if body.session_id is not None:
        await load_chat(user.id, body.session_id)  # a wrong id is a 404, not a broken stream

    async def stream() -> AsyncIterator[str]:
        try:
            async for kind, data in run_turn(user.id, token, body.session_id, body.message.strip()):
                yield sse(kind, data)
        except Exception:
            logger.exception("chat turn failed")
            yield sse("error", {"message": "Something went wrong on our side. Please try again."})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{session_id}")
async def history(session_id: str, user: CurrentUser) -> dict[str, Any]:
    """What the user and Genie said, without tool traffic."""
    _, _, messages = await load_chat(user.id, session_id)
    return {
        "id": session_id,
        "messages": [
            {"role": m["role"], "text": m["content"]}
            for m in messages
            if m["role"] in ("user", "assistant") and m.get("content")
        ],
    }
