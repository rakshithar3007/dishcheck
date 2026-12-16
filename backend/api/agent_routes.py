from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.agents.dining_agent import run_agentic_chat
from backend.database import get_db

logger = logging.getLogger("dishcheck.agent")

router = APIRouter(prefix="/api/agent", tags=["Agentic Dining Assistant"])


class AgentChatRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default=None, max_length=80)
    message: str | None = Field(default=None, max_length=1200)
    question: str | None = Field(default=None, max_length=1200)
    session_id: str | None = Field(default=None, max_length=80)
    selected_dish_id: str | None = Field(default=None, max_length=100)
    selected_dish: dict[str, Any] | None = None


@router.post("/chat")
def agent_chat_endpoint(payload: AgentChatRequest, db: Session = Depends(get_db)):
    """Execute the LangGraph Agentic Dining Assistant over existing RAG and PostgreSQL."""
    q_text = (payload.message or payload.question or "").strip()
    if not q_text:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")

    target_restaurant = (payload.restaurant_id or payload.restaurant_slug or "mr-biriyaniwala").strip()
    dish_id = payload.selected_dish_id or (payload.selected_dish or {}).get("id")

    try:
        return run_agentic_chat(
            db=db,
            restaurant_id_or_slug=target_restaurant,
            message=q_text,
            session_id=payload.session_id,
            selected_dish_id=dish_id,
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Agentic Dining Assistant failed for %s: %s", target_restaurant, exc)
        raise HTTPException(
            status_code=503,
            detail="Agentic Dining Assistant is temporarily unavailable. Please try again shortly.",
        )
