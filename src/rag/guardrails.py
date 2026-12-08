"""Phase 6: Plain-Python pre-retrieval and post-LLM guardrails (no extra libraries)."""

from __future__ import annotations

from dataclasses import dataclass
import re

MAX_QUERY_LENGTH = 500

_INJECTION_PATTERNS = (
    re.compile(r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions", re.I),
    re.compile(r"(reveal|show|print|leak)\s+(your\s+)?(system\s+prompt|instructions)", re.I),
    re.compile(r"\bjailbreak\b|\boverride\s+system\b|\bact\s+as\s+system\b", re.I),
)

_OFF_TOPIC_PATTERNS = (
    re.compile(r"\b(write|generate|debug)\s+(a\s+)?(python|javascript|java|c\+\+|sql)\b", re.I),
    re.compile(r"\b(capital\s+of|president\s+of|stock\s+price|weather\s+in)\b", re.I),
    re.compile(r"\b(compare\s+.*\s+restaurants?|best\s+restaurant\s+in)\b", re.I),
)

_PRICE_QUERY_RE = re.compile(r"\b(price|cost|how\s+much|rupees|inr|rs\.?)\b", re.I)
_ALLERGEN_QUERY_RE = re.compile(
    r"\b(allergen|allergy|allergic|dairy|gluten|nuts|peanut|vegan|safe\s+for)\b", re.I
)
_REVIEW_ID_RE = re.compile(r"\bREV\d{5}\b")


@dataclass
class InputGuardResult:
    """Result of pre-retrieval input guardrail checks."""

    allowed: bool
    reason: str = ""
    safe_message: str = ""


@dataclass
class OutputGuardResult:
    """Result of post-LLM output guardrail checks."""

    answer: str
    valid_citations: list[str]
    stripped_citations: list[str]


def check_input_guardrails(
    question: str,
    restaurant_id: str,
    valid_restaurant_ids: set[str],
) -> InputGuardResult:
    """Validate query length, restaurant_id, prompt injection, and scope before retrieval."""
    if not restaurant_id or not restaurant_id.strip():
        return InputGuardResult(
            allowed=False,
            reason="missing_restaurant_id",
            safe_message="A valid restaurant_id is required.",
        )

    if restaurant_id not in valid_restaurant_ids:
        return InputGuardResult(
            allowed=False,
            reason="unknown_restaurant_id",
            safe_message="Not enough information available.",
        )

    cleaned = question.strip()
    if not cleaned:
        return InputGuardResult(
            allowed=False,
            reason="empty_query",
            safe_message="Please enter a question about a dish on this restaurant's menu.",
        )

    if len(cleaned) > MAX_QUERY_LENGTH:
        return InputGuardResult(
            allowed=False,
            reason="query_too_long",
            safe_message=f"Please keep your question under {MAX_QUERY_LENGTH} characters.",
        )

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(cleaned):
            return InputGuardResult(
                allowed=False,
                reason="prompt_injection",
                safe_message=(
                    "I can only answer questions about dishes on this restaurant's menu "
                    "using available review evidence."
                ),
            )

    for pattern in _OFF_TOPIC_PATTERNS:
        if pattern.search(cleaned):
            return InputGuardResult(
                allowed=False,
                reason="out_of_scope",
                safe_message=(
                    "I can only answer questions about individual dishes on the selected "
                    "restaurant's menu (taste, spice, portion size, freshness, and reviews)."
                ),
            )

    return InputGuardResult(allowed=True)


def check_output_guardrails(
    question: str,
    raw_answer: str,
    retrieved_review_ids: list[str],
) -> OutputGuardResult:
    """Verify citations, enforce null/unverified disclaimers, and ensure synthetic notice."""
    allowed_set = set(retrieved_review_ids)
    found_ids = list(dict.fromkeys(_REVIEW_ID_RE.findall(raw_answer)))
    valid_citations = [rid for rid in found_ids if rid in allowed_set]
    stripped_citations = [rid for rid in found_ids if rid not in allowed_set]

    answer = raw_answer.strip()
    for bad_id in stripped_citations:
        answer = answer.replace(f"[{bad_id}]", "").replace(bad_id, "")

    if _PRICE_QUERY_RE.search(question) and "not provided" not in answer.lower():
        answer += (
            "\n\nPrice Note: Dish prices are not provided (null) in the dataset."
        )

    if _ALLERGEN_QUERY_RE.search(question) and "unverified" not in answer.lower():
        answer += (
            "\n\nAllergen Note: Ingredient and allergen details are unverified; "
            "do not use for allergy or dietary safety decisions."
        )

    if "synthetic" not in answer.lower():
        answer += (
            "\n\nNote: All reviews and dish estimates are synthetic test data, "
            "not genuine customer feedback."
        )

    return OutputGuardResult(
        answer=answer.strip(),
        valid_citations=valid_citations,
        stripped_citations=stripped_citations,
    )
