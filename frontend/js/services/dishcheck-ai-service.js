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
    agentEnabled: false, // Backward-compatible opt-in toggle for POST /api/agent/chat
    agentEndpoint: "/api/agent/chat",
    timeoutMs: 45000,
  };

  let agentSessionId = null;
  let smartDiningSessionId = null;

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
      const baseClean = baseUrl ? baseUrl.replace(/\/$/, "") : "";
      const targetPath = DISHCHECK_AI_CONFIG.agentEnabled
        ? DISHCHECK_AI_CONFIG.agentEndpoint
        : DISHCHECK_AI_CONFIG.queryEndpoint;
      const endpointUrl = `${baseClean}${targetPath}`;
      const requestBody = DISHCHECK_AI_CONFIG.agentEnabled
        ? {
            restaurant_id: payload.restaurant_id,
            restaurant_slug: payload.restaurant_slug,
            message: payload.question,
            session_id: agentSessionId,
            selected_dish: payload.selected_dish,
            language: global.DishCheckI18n?.getLanguage?.() || "en",
          }
        : payload;

      let res = await fetch(endpointUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(requestBody),
        signal: controller.signal,
      });

      // Graceful backward-compatible fallback to existing RAG endpoint if agent endpoint is unavailable
      if (DISHCHECK_AI_CONFIG.agentEnabled && !res.ok && res.status >= 500) {
        res = await fetch(`${baseClean}${DISHCHECK_AI_CONFIG.queryEndpoint}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
          signal: controller.signal,
        });
      }
      clearTimeout(timer);

      const data = await res.json().catch(() => ({}));
      if (data && data.session_id) {
        agentSessionId = data.session_id;
      }
      if (!res.ok) {
        const errType =
          res.status === 400 || res.status === 422
            ? "invalid_request"
            : res.status >= 500
              ? "retrieval_error"
              : "http_error";
        const msg =
          res.status === 400 || res.status === 422
            ? data.detail || "Please enter a valid menu or dish question."
            : data.detail || "Menu and review retrieval is temporarily unavailable. Please try again shortly.";
        return {
          status: "error",
          errorType: errType,
          payload,
          answer: null,
          structured: null,
          sources: [],
          notice: msg,
        };
      }

      return {
        status: data.answer ? "success" : "empty",
        payload,
        answer: data.answer || null,
        structured: data.structured || null,
        sources: Array.isArray(data.sources) ? data.sources : [],
        notice: null,
      };
    } catch (err) {
      clearTimeout(timer);
      const isTimeout = err && err.name === "AbortError";
      return {
        status: "error",
        errorType: isTimeout ? "timeout" : "network",
        payload,
        answer: null,
        structured: null,
        sources: [],
        notice: isTimeout
          ? "The request timed out while checking menu evidence. Please try again."
          : "DishCheck AI is temporarily unavailable. Please check the server connection.",
      };
    }
  }

  async function _smartDiningPost(path, body) {
    const baseUrl = (
      DISHCHECK_AI_CONFIG.baseUrl ||
      global.DISHCHECK_API_CONFIG?.baseUrl ||
      ""
    ).trim();
    const baseClean = baseUrl ? baseUrl.replace(/\/$/, "") : "";
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), DISHCHECK_AI_CONFIG.timeoutMs);
    try {
      const resp = await fetch(`${baseClean}${path}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
        signal: controller.signal,
      });
      clearTimeout(timer);
      const data = await resp.json().catch(() => ({}));
      if (!resp.ok) {
        return { status: "error", notice: data.detail || `Smart Dining error (${resp.status}).` };
      }
      if (data.session_id) smartDiningSessionId = data.session_id;
      return { status: "success", ...data };
    } catch (err) {
      clearTimeout(timer);
      const isTimeout = err && err.name === "AbortError";
      return {
        status: "error",
        notice: isTimeout
          ? "The request timed out while checking menu evidence. Please try again."
          : "Smart Dining is temporarily unavailable. Please check the server connection.",
      };
    }
  }

  function startSmartDining({ restaurant, channel = "text", language = null } = {}) {
    return _smartDiningPost("/api/smart-dining/start", {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      channel,
      language: language || global.DishCheckI18n?.getLanguage?.() || "en",
    });
  }

  function sendSmartDiningMessage({ restaurant, question, channel = "text", dish = null, language = null } = {}) {
    const path = channel === "voice" ? "/api/smart-dining/voice" : "/api/smart-dining/message";
    return _smartDiningPost(path, {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      session_id: smartDiningSessionId,
      message: String(question || "").trim(),
      channel,
      language: language || global.DishCheckI18n?.getLanguage?.() || "en",
      selected_dish_id: dish?.id || null,
    });
  }

  function skipSmartDiningQuestion({ restaurant } = {}) {
    if (!smartDiningSessionId) return startSmartDining({ restaurant });
    return _smartDiningPost("/api/smart-dining/skip", {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      session_id: smartDiningSessionId,
    });
  }

  function resetSmartDining({ restaurant } = {}) {
    if (!smartDiningSessionId) return startSmartDining({ restaurant });
    return _smartDiningPost("/api/smart-dining/reset", {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      session_id: smartDiningSessionId,
    });
  }

  function submitChecklistPreferences({ restaurant, checklist, channel = "text" } = {}) {
    return _smartDiningPost("/api/smart-dining/preferences", {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      session_id: smartDiningSessionId,
      channel,
      ...checklist,
    });
  }

  function fetchViewMoreDishes({ restaurant, search = "", category = "all", sortBy = "recommended", page = 1, pageSize = 24 } = {}) {
    return _smartDiningPost("/api/smart-dining/view-more", {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
      session_id: smartDiningSessionId,
      search,
      category,
      sort_by: sortBy,
      page,
      page_size: pageSize,
    });
  }

  async function confirmProposedMeal({ restaurant, idempotencyKey = null } = {}) {
    if (!smartDiningSessionId) {
      return { status: "error", notice: "No active dining session found." };
    }
    try {
      const baseUrl = (DISHCHECK_AI_CONFIG.baseUrl || global.DISHCHECK_API_CONFIG?.baseUrl || "").trim().replace(/\/$/, "");
      const res = await fetch(`${baseUrl}/api/agent/confirm-meal`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          restaurant_id: restaurant?.id || null,
          restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
          session_id: smartDiningSessionId,
          idempotency_key: idempotencyKey,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) return { status: "error", notice: data.detail || "Unable to confirm meal." };
      return { status: "success", ...data };
    } catch (_) {
      return { status: "error", notice: "Unable to confirm meal right now." };
    }
  }

  async function syncSessionState({ restaurant, items = null, orderIds = null, language = null } = {}) {
    try {
      const baseUrl = (DISHCHECK_AI_CONFIG.baseUrl || global.DISHCHECK_API_CONFIG?.baseUrl || "").trim().replace(/\/$/, "");
      const res = await fetch(`${baseUrl}/api/agent/session/sync`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          restaurant_id: restaurant?.id || null,
          restaurant_slug: restaurant?.slug || "mr-biriyaniwala",
          session_id: smartDiningSessionId,
          language: language || global.DishCheckI18n?.getLanguage?.() || null,
          items,
          order_ids: orderIds,
        }),
      });
      if (!res.ok) return null;
      const data = await res.json().catch(() => null);
      if (data?.session_id) smartDiningSessionId = data.session_id;
      return data;
    } catch (_) {
      return null;
    }
  }

  global.DISHCHECK_AI_CONFIG = DISHCHECK_AI_CONFIG;
  global.DishCheckAIService = {
    buildQueryPayload,
    queryAssistant,
    startSmartDining,
    sendSmartDiningMessage,
    skipSmartDiningQuestion,
    resetSmartDining,
    submitChecklistPreferences,
    fetchViewMoreDishes,
    confirmProposedMeal,
    syncSessionState,
    getSmartDiningSessionId: () => smartDiningSessionId,
  };
})(window);
