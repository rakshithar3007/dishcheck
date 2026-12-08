/* ==========================================================================
   DISHCHECK AI — Service Layer (Frontend-Only Placeholder)
   Separates API configuration and future FastAPI/RAG request shaping from UI.
   Currently makes NO network requests and generates NO fake AI answers.
   ========================================================================== */

(function (global) {
  "use strict";

  const DISHCHECK_AI_CONFIG = {
    enabled: true, // Connected to FastAPI + local FastEmbed/ChromaDB RAG backend
    baseUrl: "", // Empty string uses same-origin FastAPI endpoint
    queryEndpoint: "/api/v1/assistant/query",
    timeoutMs: 25000,
  };

  /**
   * Shape a structured request payload for future FastAPI + RAG integration.
   */
  function buildQueryPayload({ restaurant, dish, question, history }) {
    return {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || null,
      restaurant_name: restaurant?.name || null,
      selected_dish: dish
        ? {
            id: dish.id,
            name: dish.name,
            category: dish.category,
            veg: Boolean(dish.veg),
            spice_level: dish.spiceLevel || null,
            ingredients: Array.isArray(dish.ingredients) ? dish.ingredients : [],
            allergens: Array.isArray(dish.allergens) ? dish.allergens : [],
            dietary_suitability: Array.isArray(dish.dietarySuitability)
              ? dish.dietarySuitability
              : [],
          }
        : null,
      question: String(question || "").trim(),
      conversation_history: Array.isArray(history)
        ? history.map((m) => ({ role: m.role, content: m.content }))
        : [],
    };
  }

  /**
   * Future FastAPI query entry point.
   * Frontend-only phase: never performs API calls or simulates AI responses.
   */
  async function queryAssistant(params) {
    const payload = buildQueryPayload(params);
    const baseUrl = (
      DISHCHECK_AI_CONFIG.baseUrl ||
      global.DISHCHECK_API_CONFIG?.baseUrl ||
      ""
    ).trim();
    const isHttpOrigin = Boolean(global.location?.protocol?.startsWith("http"));

    if (!DISHCHECK_AI_CONFIG.enabled || (!baseUrl && !isHttpOrigin)) {
      return {
        status: "unconnected",
        payload,
        answer: null,
        sources: [],
        notice: "AI responses require the DishCheck FastAPI + RAG backend.",
      };
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), DISHCHECK_AI_CONFIG.timeoutMs);

    try {
      const endpointUrl = `${baseUrl ? baseUrl.replace(/\/$/, "") : ""}${DISHCHECK_AI_CONFIG.queryEndpoint}`;
      const res = await fetch(endpointUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      clearTimeout(timer);

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        return {
          status: "error",
          payload,
          answer: null,
          sources: [],
          notice: data.detail || data.message || `Assistant request failed (${res.status}).`,
        };
      }

      return {
        status: data.answer ? "success" : "empty",
        payload,
        answer: data.answer || null,
        sources: Array.isArray(data.sources) ? data.sources : [],
        notice: null,
      };
    } catch (_) {
      clearTimeout(timer);
      return {
        status: "error",
        payload,
        answer: null,
        sources: [],
        notice: "Unable to reach the DishCheck AI backend right now.",
      };
    }
  }

  global.DISHCHECK_AI_CONFIG = DISHCHECK_AI_CONFIG;
  global.DishCheckAIService = {
    buildQueryPayload,
    queryAssistant,
  };
})(window);
