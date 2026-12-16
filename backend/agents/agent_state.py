from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    restaurant_id: str
    restaurant_slug: str
    restaurant_name: str
    currency_symbol: str
    session_id: str
    selected_dish_id: str | None
    user_query: str
    conversation_history: list[dict[str, str]]
    preferences: dict[str, Any]
    blocked_reason: str | None
    planned_tools: list[str]
    executed_tools: list[str]
    tool_outputs: dict[str, Any]
    evidence: list[dict[str, Any]]
    sources: list[str]
    structured: dict[str, Any]
    final_answer: str
    llm_used: bool
    error: str | None
    step_count: int
