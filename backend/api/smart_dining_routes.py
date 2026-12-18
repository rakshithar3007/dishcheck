from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.agents.smart_dining_orchestrator import (
    get_or_create_session,
    get_view_more_dishes,
    process_smart_dining_turn,
    reset_smart_dining_session,
    skip_smart_dining_turn,
    start_smart_dining_session,
    submit_checklist_preferences,
)
from backend.database import get_db
from backend.models import SmartDiningSession

router = APIRouter(prefix="/api/smart-dining", tags=["Smart Dining Mode"])


class SmartDiningStartRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    channel: str = Field(default="text", max_length=20)
    language: str | None = Field(default=None, max_length=12)


class SmartDiningMessageRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str | None = Field(default=None, max_length=80)
    message: str = Field(..., min_length=1, max_length=1200)
    channel: str = Field(default="text", max_length=20)
    language: str | None = Field(default=None, max_length=12)
    selected_dish_id: str | None = Field(default=None, max_length=100)


class SmartDiningSessionActionRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str = Field(..., min_length=1, max_length=80)


class SmartDiningChecklistRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str | None = Field(default=None, max_length=80)
    channel: str = Field(default="text", max_length=20)
    food_preference: str = Field(default="no_preference", max_length=40)
    spice_preference: str = Field(default="mild", max_length=40)
    budget_range: str = Field(default="no_limit", max_length=40)
    budget_max: int | None = None
    cuisines: list[str] = Field(default_factory=list)
    meal_preference: str = Field(default="no_preference", max_length=40)
    taste_preferences: list[str] = Field(default_factory=list)
    allergies: list[str] = Field(default_factory=list)
    avoid_ingredients: list[str] = Field(default_factory=list)
    favourite_dishes: list[str] = Field(default_factory=list)
    disliked_foods: list[str] = Field(default_factory=list)
    instructions: str = Field(default="", max_length=500)


class SmartDiningViewMoreRequest(BaseModel):
    restaurant_id: str | None = Field(default=None, max_length=80)
    restaurant_slug: str | None = Field(default="mr-biriyaniwala", max_length=80)
    session_id: str | None = Field(default=None, max_length=80)
    search: str = Field(default="", max_length=120)
    category: str = Field(default="all", max_length=80)
    sort_by: str = Field(default="recommended", max_length=32)
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=24, ge=1, le=100)


def _resolve_rest_ref(restaurant_id: str | None, restaurant_slug: str | None) -> str:
    return (restaurant_id or restaurant_slug or "mr-biriyaniwala").strip()


@router.post("/start")
def smart_dining_start(payload: SmartDiningStartRequest, db: Session = Depends(get_db)):
    try:
        return start_smart_dining_session(
            db,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
            channel=payload.channel,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/message")
def smart_dining_message(payload: SmartDiningMessageRequest, db: Session = Depends(get_db)):
    try:
        return process_smart_dining_turn(
            db=db,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
            message=payload.message.strip(),
            session_id=payload.session_id,
            channel=payload.channel or "text",
            selected_dish_id=payload.selected_dish_id,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/voice")
def smart_dining_voice(payload: SmartDiningMessageRequest, db: Session = Depends(get_db)):
    try:
        return process_smart_dining_turn(
            db=db,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
            message=payload.message.strip(),
            session_id=payload.session_id,
            channel="voice",
            selected_dish_id=payload.selected_dish_id,
            language=payload.language,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/session/{session_id}")
def smart_dining_get_session(
    session_id: str,
    restaurant_slug: str = Query(default="mr-biriyaniwala"),
    db: Session = Depends(get_db),
):
    sess = db.query(SmartDiningSession).filter(SmartDiningSession.id == session_id).first()
    if not sess:
        raise HTTPException(status_code=404, detail="Smart Dining session not found.")
    if sess.restaurant_id != restaurant_slug:
        raise HTTPException(status_code=403, detail="Session does not belong to this restaurant.")
    return {
        "session_id": sess.id,
        "restaurant_id": sess.restaurant_id,
        "stage": sess.stage,
        "channel": sess.channel,
        "pending_question_key": sess.pending_question_key,
        "preferences": sess.preferences or {},
        "skipped_questions": sess.skipped_questions or [],
        "conversation_history": sess.conversation_history or [],
        "last_recommendations": sess.last_recommendations or [],
    }


@router.post("/skip")
def smart_dining_skip(payload: SmartDiningSessionActionRequest, db: Session = Depends(get_db)):
    try:
        return skip_smart_dining_turn(
            db,
            session_id=payload.session_id,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/reset")
def smart_dining_reset(payload: SmartDiningSessionActionRequest, db: Session = Depends(get_db)):
    try:
        return reset_smart_dining_session(
            db,
            session_id=payload.session_id,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/preferences")
def smart_dining_submit_preferences(payload: SmartDiningChecklistRequest, db: Session = Depends(get_db)):
    try:
        return submit_checklist_preferences(
            db=db,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
            checklist=payload.model_dump(),
            session_id=payload.session_id,
            channel=payload.channel or "text",
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("/view-more")
def smart_dining_view_more(payload: SmartDiningViewMoreRequest, db: Session = Depends(get_db)):
    try:
        return get_view_more_dishes(
            db=db,
            restaurant_id_or_slug=_resolve_rest_ref(payload.restaurant_id, payload.restaurant_slug),
            session_id=payload.session_id,
            search=payload.search,
            category=payload.category,
            sort_by=payload.sort_by,
            page=payload.page,
            page_size=payload.page_size,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
