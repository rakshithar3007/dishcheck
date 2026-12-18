from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.agents.agent_tools import get_cart_tool, resolve_snapshot
from backend.agents.autonomous_waiter import confirm_meal_action, run_autonomous_waiter
from backend.agents.dining_agent import run_agentic_chat
from backend.database import get_db
from backend.models import SmartDiningSession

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


class AutonomousDiningRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    message: str = Field(..., min_length=1, max_length=1200)
    session_id: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=12)


class ConfirmMealRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str = Field(..., min_length=1, max_length=80)
    idempotency_key: str | None = Field(default=None, max_length=120)


class SessionSyncRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str | None = Field(default=None, max_length=80)
    language: str | None = Field(default=None, max_length=12)
    items: list[dict[str, Any]] | None = None
    order_ids: list[str] | None = None


@router.post("/dining")
def agent_dining_endpoint(payload: AutonomousDiningRequest, db: Session = Depends(get_db)):
    """Autonomous Dining & Cart-Building Waiter endpoint."""
    target = (payload.restaurant_id or payload.restaurant_slug or "mr-biriyaniwala").strip()
    try:
        return run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug=target,
            message=payload.message.strip(),
            session_id=payload.session_id,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("Autonomous Dining Waiter failed for %s: %s", target, exc)
        raise HTTPException(status_code=503, detail="Autonomous Waiter is temporarily unavailable.")


@router.post("/confirm-meal")
def agent_confirm_meal_endpoint(payload: ConfirmMealRequest, db: Session = Depends(get_db)):
    """Explicitly confirm the pending proposed meal and add it to the session cart."""
    target = (payload.restaurant_id or payload.restaurant_slug or "mr-biriyaniwala").strip()
    try:
        return confirm_meal_action(
            db=db,
            restaurant_id_or_slug=target,
            session_id=payload.session_id,
            idempotency_key=payload.idempotency_key,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/modify-meal")
def agent_modify_meal_endpoint(payload: AutonomousDiningRequest, db: Session = Depends(get_db)):
    """Modify the pending proposed meal via natural language and recalculate totals."""
    target = (payload.restaurant_id or payload.restaurant_slug or "mr-biriyaniwala").strip()
    try:
        return run_autonomous_waiter(
            db=db,
            restaurant_id_or_slug=target,
            message=payload.message.strip(),
            session_id=payload.session_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/session/{session_id}")
def agent_get_session_endpoint(
    session_id: str,
    restaurant_slug: str = Query(default="mr-biriyaniwala"),
    db: Session = Depends(get_db),
):
    """Retrieve persistent waiter session state including proposed meal and cart."""
    snap = resolve_snapshot(db, restaurant_slug)
    if not snap:
        raise HTTPException(status_code=404, detail="Restaurant not found.")
    sess = db.query(SmartDiningSession).filter(SmartDiningSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found.")
    if sess.restaurant_id != snap["rest"].id:
        raise HTTPException(status_code=403, detail="Session does not belong to this restaurant.")
    return {
        "session_id": sess.id,
        "restaurant_id": sess.restaurant_id,
        "preferences": sess.preferences or {},
        "proposed_meal": sess.proposed_meal,
        "pending_confirmation": bool(sess.pending_confirmation),
        "cart": get_cart_tool(db, snap, sess),
        "conversation_history": sess.conversation_history or [],
    }


@router.post("/session/sync")
def agent_sync_session_endpoint(payload: SessionSyncRequest, db: Session = Depends(get_db)):
    """Synchronize live frontend cart items and placed order IDs into the persistent SmartDiningSession."""
    target = (payload.restaurant_id or payload.restaurant_slug or "mr-biriyaniwala").strip()
    from backend.agents.smart_dining_orchestrator import get_or_create_session
    sess, snap = get_or_create_session(db, payload.session_id, target)
    dish_map = snap["dish_map"]

    if payload.language:
        from backend.services.i18n_service import normalize_language_code
        sess.language_code = normalize_language_code(payload.language)

    if payload.items is not None:
        cleaned_cart: list[dict[str, Any]] = []
        for entry in payload.items:
            did = str(entry.get("dish_id") or entry.get("id") or "").strip()
            if did in dish_map:
                qty = max(1, int(entry.get("quantity") or 1))
                cleaned_cart.append({"dish_id": did, "quantity": qty})
        sess.cart_items = cleaned_cart

    if payload.order_ids is not None:
        existing_ids = [str(x) for x in (sess.confirmed_order_ids or [])]
        for oid in payload.order_ids:
            clean_oid = str(oid or "").strip()
            if clean_oid and clean_oid not in existing_ids:
                existing_ids.append(clean_oid)
        sess.confirmed_order_ids = existing_ids[-20:]

    db.commit()
    db.refresh(sess)
    return {
        "session_id": sess.id,
        "restaurant_id": sess.restaurant_id,
        "cart": get_cart_tool(db, snap, sess),
        "confirmed_order_ids": sess.confirmed_order_ids or [],
    }
