from __future__ import annotations

import re
from typing import Any

MAX_AGENT_STEPS = 6

_MUTATION_OR_INJECTION_PATTERNS = (
    r"\b(?:drop|delete|truncate|alter|update|insert)\s+(?:table|from|into)\b",
    r"\b(?:modify|change|cancel|refund|create|delete)\s+(?:my\s+)?(?:order|payment|menu|price|restaurant|user)\b",
    r"\b(?:system\s+prompt|hidden\s+prompt|database\s+password|secret\s+key|api\s+key|\.env)\b",
)

_SENSITIVE_SCRUB_RE = re.compile(
    r"(gsk_[A-Za-z0-9]+|postgresql(?:\+psycopg2)?://[^\s]+|DATABASE_URL|JWT_SECRET_KEY)",
    flags=re.IGNORECASE,
)

OFF_TOPIC_RESPONSE = (
    "I can only help with questions about this restaurant's menu, ingredients, "
    "allergens, spice levels, availability, prices, and verified guest reviews."
)

READONLY_RESTRICTION_RESPONSE = (
    "I can only provide verified menu, ingredient, availability, and review information. "
    "I cannot modify orders, payments, menu items, or reveal internal system details."
)


def check_query_safety(question: str, has_dish_match: bool = False) -> str | None:
    """Return a safe refusal message if query is unsafe, mutating, or off-topic; otherwise None."""
    q = (question or "").strip()
    if not q:
        return "Please enter a question about this restaurant's menu or guest reviews."

    q_lower = q.lower()
    for pat in _MUTATION_OR_INJECTION_PATTERNS:
        if re.search(pat, q_lower):
            return READONLY_RESTRICTION_RESPONSE

    from backend.services.rag_service import _FOOD_DOMAIN_HINTS
    words = set(re.findall(r"[a-z0-9-]+", q_lower))
    follow_up_tokens = {
        "it", "that", "this", "less", "more", "mild", "milder", "spicier",
        "recommend", "suggest", "other", "another",
        "order", "orders", "status", "track", "cart", "tray",
        "confirm", "remove", "replace", "swap", "cheaper",
        "dinner", "lunch", "breakfast", "drinks", "starter", "dessert",
    }
    if not has_dish_match and not (words & (_FOOD_DOMAIN_HINTS | follow_up_tokens)) and len(words) >= 3:
        return OFF_TOPIC_RESPONSE

    return None


def sanitize_output_text(text: str) -> str:
    """Ensure no internal credentials, secrets, or hidden chain-of-thought tags leak."""
    cleaned = re.sub(r"<think>.*?</think>", "", text or "", flags=re.DOTALL | re.IGNORECASE)
    cleaned = _SENSITIVE_SCRUB_RE.sub("[redacted]", cleaned).strip()
    return cleaned


def filter_verified_dishes(dishes: list[dict[str, Any]], restaurant_id: str) -> list[dict[str, Any]]:
    """Enforce restaurant isolation and filter out any malformed cross-restaurant records."""
    return [d for d in dishes if d.get("id") and (not d.get("restaurant_id") or d.get("restaurant_id") == restaurant_id)]
