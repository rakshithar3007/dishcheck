from __future__ import annotations

import json
import logging
import os
import re
import uuid
from typing import Any

from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from backend.agents.agent_prompts import PLANNER_SYSTEM_PROMPT, SYNTHESIS_SYSTEM_PROMPT
from backend.agents.agent_state import AgentState
from backend.agents.agent_tools import (
    ALL_TOOL_NAMES,
    customer_review_analysis_tool,
    dietary_allergen_verification_tool,
    dish_availability_tool,
    dish_details_tool,
    menu_search_tool,
    rag_evidence_retrieval_tool,
    resolve_snapshot,
)
from backend.agents.safety_guard import (
    MAX_AGENT_STEPS,
    check_query_safety,
    sanitize_output_text,
)
from backend.services.rag_service import (
    INSUFFICIENT_MSG,
    _detect_intent,
    _is_foreign_dish_query,
    _match_dish_in_question,
    get_collection,
    _embed_texts,
)

logger = logging.getLogger("dishcheck.agent")

# In-memory multi-turn session store scoped by (restaurant_id, session_id)
_SESSION_STORE: dict[tuple[str, str], dict[str, Any]] = {}


def _get_groq_client():
    api_key = os.getenv("GROQ_API_KEY", "").strip()
    if not api_key or api_key == "your_groq_api_key_here":
        return None
    try:
        from groq import Groq
        return Groq(api_key=api_key, timeout=12.0)
    except Exception:
        return None


def _heuristic_plan(question: str, state: AgentState) -> tuple[list[str], dict[str, Any]]:
    """Deterministic multi-tool planner used directly or as fallback if LLM planner fails."""
    q = question.lower()
    prefs = dict(state.get("preferences") or {})
    tools: list[str] = []

    if any(k in q for k in ("no non-veg", "no non veg", "no non-vegetarian", "don't eat meat", "do not eat meat", "don't eat eggs", "do not eat eggs", "pure veg", "only veg", "only vegetarian", "vegetarian", "veggie", "vegan")) or re.search(r"(?<!non-)(?<!non )\bveg\b", q):
        prefs["is_veg"] = True
    elif any(k in q for k in ("non-veg", "non vegetarian", "non-vegetarian", "chicken", "lamb", "goat", "prawn")):
        prefs["is_veg"] = False

    if any(k in q for k in ("mild", "less spicy", "not too spicy", "not spicy", "spice-sensitive", "avoiding spicy")):
        prefs["spice_max"] = "mild"

    has_target_dish = bool(state.get("selected_dish_id") or prefs.get("last_dish_id"))
    if has_target_dish or any(k in q for k in ("ingredient", "price", "prep", "cost")):
        tools.append("dish_details")

    if not has_target_dish or any(k in q for k in ("suggest", "recommend", "which dishes", "want", "find", "options", "less spicy", "mild", "vegetarian")):
        tools.append("menu_search")

    tools.append("rag_evidence")

    if any(k in q for k in ("review", "reviews", "say", "think", "rating", "good review", "feedback", "worth")):
        tools.append("review_analysis")

    if any(k in q for k in ("allergen", "allergy", "peanut", "nut", "dairy", "milk", "gluten", "shellfish", "safe", "vegetarian", "dietary")):
        tools.append("dietary_allergen")

    tools.append("dish_availability")
    deduped = [t for t in dict.fromkeys(tools) if t in ALL_TOOL_NAMES][:MAX_AGENT_STEPS]
    return deduped, prefs


def _llm_plan_tools(question: str, state: AgentState) -> tuple[list[str], dict[str, Any], bool]:
    """Use Groq LLM to choose tools and update preferences; fall back cleanly on error."""
    h_tools, h_prefs = _heuristic_plan(question, state)
    client = _get_groq_client()
    if client is None:
        return h_tools, h_prefs, False

    model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant"
    try:
        resp = client.chat.completions.create(
            model=model,
            temperature=0.0,
            max_tokens=160,
            messages=[
                {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": json.dumps(
                        {
                            "question": question,
                            "active_preferences": h_prefs,
                            "selected_dish_id": state.get("selected_dish_id"),
                        }
                    ),
                },
            ],
        )
        raw = (resp.choices[0].message.content or "").strip()
        m = re.search(r"\{.*\}", raw, flags=re.DOTALL)
        if m:
            parsed = json.loads(m.group(0))
            llm_tools = [t for t in parsed.get("tools", []) if t in ALL_TOOL_NAMES]
            llm_prefs = dict(h_prefs)
            for k, v in (parsed.get("preferences") or {}).items():
                if v is not None:
                    llm_prefs[k] = v
            if llm_tools:
                if "dish_availability" not in llm_tools:
                    llm_tools.append("dish_availability")
                return llm_tools[:MAX_AGENT_STEPS], llm_prefs, True
    except Exception as exc:
        logger.warning("Agent LLM planner fallback triggered: %s", exc)
    return h_tools, h_prefs, False


def _synthesize_with_llm(
    question: str,
    restaurant_name: str,
    dishes: list[dict[str, Any]],
    tool_outputs: dict[str, Any],
    fallback_text: str,
) -> tuple[str, bool]:
    """Generate concise natural-language synthesis strictly grounded in tool outputs."""
    client = _get_groq_client()
    if client is None:
        return fallback_text, False

    model = os.getenv("GROQ_MODEL", "llama-3.1-8b-instant").strip() or "llama-3.1-8b-instant"
    grounded_context = {
        "restaurant": restaurant_name,
        "verified_dishes": [
            {
                "name": d["name"],
                "price": d["price_text"],
                "diet": d["diet_label"],
                "spice_level": d["spice_level"],
                "available": d["available"],
                "ingredients": d.get("ingredients", []),
                "allergens": d.get("allergens", []),
                "feedback": d.get("feedback"),
            }
            for d in dishes[:5]
        ],
        "allergen_checks": (tool_outputs.get("dietary_allergen") or {}).get("checks", [])[:4],
    }
    try:
        resp = client.chat.completions.create(
            model=model,
            temperature=float(os.getenv("GROQ_TEMPERATURE", "0.2")),
            max_tokens=int(os.getenv("GROQ_MAX_TOKENS", "350")),
            messages=[
                {"role": "system", "content": SYNTHESIS_SYSTEM_PROMPT},
                {
                    "role": "user",
                    "content": f"Guest question: {question}\n\nVerified tool evidence:\n{json.dumps(grounded_context, ensure_ascii=False)}",
                },
            ],
        )
        txt = sanitize_output_text(resp.choices[0].message.content or "")
        if txt:
            return txt, True
    except Exception as exc:
        logger.warning("Agent LLM synthesis fallback triggered: %s", exc)
    return fallback_text, False


def run_agentic_chat(
    db: Session,
    restaurant_id_or_slug: str,
    message: str,
    session_id: str | None = None,
    selected_dish_id: str | None = None,
) -> dict[str, Any]:
    """Execute the LangGraph Agentic Dining Assistant over existing DishCheck RAG & PostgreSQL."""
    sid = (session_id or "").strip() or f"agent_{uuid.uuid4().hex[:12]}"
    snap = resolve_snapshot(db, restaurant_id_or_slug)
    if not snap:
        return {
            "session_id": sid,
            "restaurant_id": restaurant_id_or_slug,
            "answer": "Restaurant context could not be verified.",
            "structured": {"layout": "insufficient", "heading": "Unavailable", "summary": "Restaurant not found.", "dishes": []},
            "sources": [],
            "tools_used": [],
            "evidence_count": 0,
            "preferences": {},
            "mode": "langgraph_agent",
        }

    rest = snap["rest"]
    sess_key = (rest.id, sid)
    sess_data = _SESSION_STORE.setdefault(sess_key, {"history": [], "preferences": {}})
    prefs = dict(sess_data["preferences"])
    history = list(sess_data["history"])

    explicit_match = _match_dish_in_question(message, snap["dishes"])
    resolved_dish_id = (
        (explicit_match.id if explicit_match else None)
        or selected_dish_id
        or (prefs.get("last_dish_id") if any(w in message.lower() for w in ("it", "this dish", "that dish", "its", "they")) else None)
    )

    def node_guard_input(state: AgentState) -> dict[str, Any]:
        q = state["user_query"]
        intent = _detect_intent(q)
        if intent == "nutrition" or any(k in q.lower() for k in ("without ", "remove ", "reduce ", "calorie", "calories", "kcal", "protein", "sodium", "sugar")):
            from backend.services.nutrition_service import answer_nutrition_question
            from backend.models import Dish
            did = explicit_match.id if explicit_match else resolved_dish_id
            dish_obj = db.query(Dish).filter(Dish.id == did).first() if did else None
            nut_out = answer_nutrition_question(db, rest.id, q, explicit_dish=dish_obj)
            return {"blocked_reason": "__NUTRITION__", "preferences": {"__nut_out": nut_out}}

        refusal = check_query_safety(q, has_dish_match=bool(explicit_match or resolved_dish_id))
        if refusal:
            return {"blocked_reason": refusal}

        # Check foreign restaurant dish isolation via existing ChromaDB RAG helper
        try:
            col, _, _ = get_collection()
            q_vec = _embed_texts([q])[0]
            if _is_foreign_dish_query(db, col, q_vec, rest.id, q, snap["dishes"]):
                return {"blocked_reason": INSUFFICIENT_MSG}
        except Exception:
            pass
        return {"blocked_reason": None}

    def route_after_guard(state: AgentState) -> str:
        return "finalize_blocked" if state.get("blocked_reason") else "plan_tools"

    def node_finalize_blocked(state: AgentState) -> dict[str, Any]:
        reason = state.get("blocked_reason") or INSUFFICIENT_MSG
        if reason == "__NUTRITION__":
            nut_out = (state.get("preferences") or {}).get("__nut_out") or {}
            return {
                "final_answer": nut_out.get("answer") or INSUFFICIENT_MSG,
                "structured": nut_out.get("structured") or {"layout": "insufficient", "heading": "Nutrition", "summary": INSUFFICIENT_MSG, "dishes": []},
                "sources": nut_out.get("sources") or ["postgresql:dish_nutrition"],
                "executed_tools": ["dish_nutrition"],
                "evidence": [],
            }
        return {
            "final_answer": reason,
            "structured": {"layout": "insufficient", "heading": "DishCheck AI Concierge", "summary": reason, "dishes": []},
            "sources": [],
            "executed_tools": [],
            "evidence": [],
        }

    def node_plan_tools(state: AgentState) -> dict[str, Any]:
        tools, updated_prefs, llm_ok = _llm_plan_tools(state["user_query"], state)
        return {
            "planned_tools": tools,
            "preferences": updated_prefs,
            "llm_used": bool(state.get("llm_used") or llm_ok),
        }

    def node_execute_tools(state: AgentState) -> dict[str, Any]:
        planned = state.get("planned_tools") or ["menu_search", "dish_availability"]
        outputs: dict[str, Any] = {}
        executed: list[str] = []
        evidence: list[dict[str, Any]] = []
        steps = 0
        up_prefs = dict(state.get("preferences") or {})
        target_did = state.get("selected_dish_id")

        if "dish_details" in planned and steps < MAX_AGENT_STEPS:
            res = dish_details_tool(db, snap, dish_id=target_did, question=state["user_query"])
            outputs["dish_details"] = res
            executed.append("dish_details")
            steps += 1
            if res.get("found") and res.get("dish"):
                target_did = res["dish"]["id"]

        if "menu_search" in planned and steps < MAX_AGENT_STEPS:
            res = menu_search_tool(
                db,
                snap,
                query=state["user_query"],
                is_veg=up_prefs.get("is_veg"),
                spice_max=up_prefs.get("spice_max"),
                available_only=True,
            )
            outputs["menu_search"] = res
            executed.append("menu_search")
            steps += 1

        if "rag_evidence" in planned and steps < MAX_AGENT_STEPS:
            res = rag_evidence_retrieval_tool(db, snap, state["user_query"], dish_id=target_did, top_k=5)
            outputs["rag_evidence"] = res
            executed.append("rag_evidence")
            evidence.extend(res.get("matches", []))
            steps += 1

        # Determine candidate dish IDs for review, allergen, and availability checks
        cand_ids: list[str] = []
        if outputs.get("dish_details", {}).get("dish"):
            cand_ids.append(outputs["dish_details"]["dish"]["id"])
        for d in (outputs.get("menu_search") or {}).get("dishes", [])[:5]:
            if d["id"] not in cand_ids:
                cand_ids.append(d["id"])
        if not cand_ids:
            for ev in evidence[:4]:
                did = (ev.get("metadata") or {}).get("dish_id")
                if did and did in snap["dish_map"] and did not in cand_ids:
                    cand_ids.append(did)

        if "review_analysis" in planned:
            res = customer_review_analysis_tool(db, snap, dish_ids=cand_ids or None)
            outputs["review_analysis"] = res
            executed.append("review_analysis")

        if "dietary_allergen" in planned:
            res = dietary_allergen_verification_tool(db, snap, dish_ids=cand_ids or None, question=state["user_query"])
            outputs["dietary_allergen"] = res
            executed.append("dietary_allergen")

        if "dish_availability" in planned:
            res = dish_availability_tool(db, snap, dish_ids=cand_ids or None)
            outputs["dish_availability"] = res
            executed.append("dish_availability")

        return {
            "tool_outputs": outputs,
            "executed_tools": executed,
            "evidence": evidence,
            "step_count": steps,
            "selected_dish_id": target_did,
        }

    def node_verify_and_synthesize(state: AgentState) -> dict[str, Any]:
        outputs = state.get("tool_outputs") or {}
        avail_map = (outputs.get("dish_availability") or {}).get("availability", {})
        feedback_map = (outputs.get("review_analysis") or {}).get("dish_feedback", {})
        allergen_info = outputs.get("dietary_allergen") or {}

        candidate_dishes: list[dict[str, Any]] = []
        detail_dish = (outputs.get("dish_details") or {}).get("dish")
        if detail_dish:
            candidate_dishes.append(dict(detail_dish))
        else:
            for d in (outputs.get("menu_search") or {}).get("dishes", [])[:4]:
                # Tool 6 guarantee: never recommend unavailable dishes in discovery
                av = avail_map.get(d["id"])
                if av and not av.get("is_available", True):
                    continue
                candidate_dishes.append(dict(d))

        # Attach real customer review analysis when available
        for d in candidate_dishes:
            if d["id"] in feedback_map:
                d["feedback"] = feedback_map[d["id"]]

        if not candidate_dishes:
            msg = INSUFFICIENT_MSG
            return {
                "final_answer": msg,
                "structured": {"layout": "insufficient", "heading": "Not Enough Information", "summary": msg, "dishes": []},
                "sources": [],
            }

        # Filter to highly rated dishes if the guest asked for good reviews
        q_lower = state["user_query"].lower()
        if any(k in q_lower for k in ("good review", "good reviews", "well reviewed", "highest rated")) and len(candidate_dishes) > 1:
            rated = [
                d for d in candidate_dishes
                if (d.get("feedback") or {}).get("review_count", 0) > 0
                and ((d.get("feedback") or {}).get("average_rating") or 0) >= 4.0
            ]
            if rated:
                candidate_dishes = rated

        # Build honest deterministic fallback summary first
        single = len(candidate_dishes) == 1
        d0 = candidate_dishes[0]
        if single:
            av0 = avail_map.get(d0["id"], {})
            avail_note = "" if av0.get("is_available", True) else " (Currently sold out)"
            all_checks = [c for c in allergen_info.get("checks", []) if c["dish_id"] == d0["id"]]
            if allergen_info.get("asked_allergens") and all_checks:
                chk = all_checks[0]
                if chk["matched_query_allergens"]:
                    summary = f"{d0['name']} contains {', '.join(chk['confirmed_allergens'])}. {chk['staff_notice']}"
                else:
                    summary = (
                        f"The available menu evidence for {d0['name']} does not confirm "
                        f"{', '.join(allergen_info['asked_allergens'])} (listed allergens: {', '.join(chk['confirmed_allergens']) or 'none listed'}). "
                        f"{chk['staff_notice']}"
                    )
            elif "ingredient" in q_lower:
                summary = f"{d0['name']}{avail_note} is made with: {', '.join(d0.get('ingredients') or []) or 'Not specified'}."
            elif any(k in q_lower for k in ("review", "say", "think", "feedback")):
                fb0 = d0.get("feedback") or {}
                if fb0.get("review_count", 0) == 0:
                    summary = f"{d0['name']} has no verified customer reviews yet."
                else:
                    ex = fb0["excerpts"][0]["text"] if fb0.get("excerpts") else ""
                    summary = f"{d0['name']} has a {fb0.get('average_rating', 'N/A')}/5 rating across {fb0['review_count']} verified review(s). {ex}".strip()
            else:
                summary = f"{d0['name']} ({d0['price_text']}, {d0['diet_label']}, {d0['spice_level']} spice){avail_note}: {d0['description']}"
        else:
            names = ", ".join(d["name"] for d in candidate_dishes[:4])
            summary = f"Based on the {rest.name} menu and verified guest reviews, recommended options include: {names}."

        final_text, llm_synth = _synthesize_with_llm(
            state["user_query"], rest.name, candidate_dishes, outputs, summary
        )

        sources: list[str] = []
        for d in candidate_dishes:
            sources.append(f"{d['name']} – Menu")
            fb = d.get("feedback") or {}
            if fb.get("review_count", 0) > 0:
                sources.append(f"{d['name']} – Customer Reviews ({fb['review_count']})")

        structured = {
            "layout": "single_dish" if single else "multi_dish",
            "heading": d0["name"] if single else f"Agent Recommendations · {rest.name}",
            "summary": final_text,
            "dishes": candidate_dishes,
        }
        up_prefs = dict(state.get("preferences") or {})
        if candidate_dishes:
            up_prefs["last_dish_id"] = candidate_dishes[0]["id"]
            up_prefs["last_dish_name"] = candidate_dishes[0]["name"]

        return {
            "final_answer": final_text,
            "structured": structured,
            "sources": list(dict.fromkeys(sources)),
            "preferences": up_prefs,
            "llm_used": bool(state.get("llm_used") or llm_synth),
        }

    workflow = StateGraph(AgentState)
    workflow.add_node("guard_input", node_guard_input)
    workflow.add_node("finalize_blocked", node_finalize_blocked)
    workflow.add_node("plan_tools", node_plan_tools)
    workflow.add_node("execute_tools", node_execute_tools)
    workflow.add_node("verify_and_synthesize", node_verify_and_synthesize)

    workflow.set_entry_point("guard_input")
    workflow.add_conditional_edges(
        "guard_input",
        route_after_guard,
        {"finalize_blocked": "finalize_blocked", "plan_tools": "plan_tools"},
    )
    workflow.add_edge("finalize_blocked", END)
    workflow.add_edge("plan_tools", "execute_tools")
    workflow.add_edge("execute_tools", "verify_and_synthesize")
    workflow.add_edge("verify_and_synthesize", END)

    compiled = workflow.compile()
    result: AgentState = compiled.invoke(
        {
            "restaurant_id": rest.id,
            "restaurant_slug": rest.slug,
            "restaurant_name": rest.name,
            "currency_symbol": rest.currency_symbol,
            "session_id": sid,
            "selected_dish_id": resolved_dish_id,
            "user_query": message.strip(),
            "conversation_history": history[-6:],
            "preferences": prefs,
            "step_count": 0,
            "llm_used": False,
        }
    )

    # Persist multi-turn conversation & preferences in session store
    sess_data["preferences"] = dict(result.get("preferences") or prefs)
    sess_data["history"] = (
        history + [{"role": "user", "content": message.strip()}, {"role": "assistant", "content": result.get("final_answer", "")}]
    )[-12:]

    return {
        "session_id": sid,
        "restaurant_id": rest.id,
        "answer": result.get("final_answer") or INSUFFICIENT_MSG,
        "structured": result.get("structured") or {"layout": "insufficient", "heading": "DishCheck AI", "summary": INSUFFICIENT_MSG, "dishes": []},
        "sources": result.get("sources") or [],
        "tools_used": result.get("executed_tools") or [],
        "evidence_count": len(result.get("evidence") or []),
        "preferences": sess_data["preferences"],
        "llm_used": bool(result.get("llm_used")),
        "mode": "langgraph_agent",
    }
