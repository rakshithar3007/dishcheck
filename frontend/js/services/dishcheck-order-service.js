/* ==========================================================================
   DISHCHECK ORDER, PAYMENT & REVIEW SERVICE
   Separates API configuration and backend integration from UI components.
   Strictly backend-gated: never simulates order confirmation, payment
   verification, or database review persistence when no backend is configured.
   ========================================================================== */

(function (global) {
  "use strict";

  const DISHCHECK_API_CONFIG = {
    baseUrl: "", // Set to external FastAPI backend origin if not served on same origin
    healthEndpoint: "/api/health",
    ordersEndpoint: "/api/v1/orders",
    demoPaymentEndpoint: "/api/v1/payments/demo/process",
    verifyPaymentEndpoint: "/api/v1/payments/verify",
    reviewsEndpoint: "/api/reviews",
    paymentMode: "demo", // Synced dynamically from backend /bootstrap ("demo" or "razorpay")
    timeoutMs: 15000,
  };

  let sameOriginDetected = false;

  function isBackendConfigured() {
    return (
      sameOriginDetected ||
      Boolean(DISHCHECK_API_CONFIG.baseUrl && DISHCHECK_API_CONFIG.baseUrl.trim().length > 0)
    );
  }

  async function _probeHealth(base) {
    try {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 12000);
      const res = await fetch(`${base}${DISHCHECK_API_CONFIG.healthEndpoint}`, {
        cache: "no-store",
        signal: controller.signal,
      });
      clearTimeout(timer);
      if (!res.ok) return false;
      const data = await res.json().catch(() => null);
      return Boolean(data && data.status === "ok");
    } catch (_) {
      return false;
    }
  }

  async function ensureBackendConnection() {
    if (isBackendConfigured()) return true;
    const base = (DISHCHECK_API_CONFIG.baseUrl || "").replace(/\/$/, "");
    if (await _probeHealth(base)) {
      sameOriginDetected = true;
      return true;
    }
    const host = global.location?.hostname || "";
    if ((host === "localhost" || host === "127.0.0.1" || global.location?.protocol === "file:") && !base) {
      const localApi = "http://127.0.0.1:8000";
      if (await _probeHealth(localApi)) {
        DISHCHECK_API_CONFIG.baseUrl = localApi;
        if (global.DISHCHECK_AI_CONFIG && !global.DISHCHECK_AI_CONFIG.baseUrl) {
          global.DISHCHECK_AI_CONFIG.baseUrl = localApi;
        }
        sameOriginDetected = true;
        return true;
      }
    }
    return false;
  }

  function setPaymentMode(mode) {
    const normalized = String(mode || "").trim().toLowerCase();
    if (normalized === "demo" || normalized === "razorpay") {
      DISHCHECK_API_CONFIG.paymentMode = normalized;
    }
  }

  function getPaymentMode() {
    return DISHCHECK_API_CONFIG.paymentMode || "demo";
  }

  async function fetchRestaurantBootstrap(slug) {
    const base = (DISHCHECK_API_CONFIG.baseUrl || "").replace(/\/$/, "");
    const url = `${base}/api/v1/public/restaurants/${encodeURIComponent(slug || "mr-biriyaniwala")}/bootstrap`;
    try {
      const res = await fetch(url, { cache: "no-store" });
      if (!res.ok) return null;
      const contentType = res.headers.get("content-type") || "";
      if (!contentType.includes("application/json")) return null;
      const data = await res.json();
      sameOriginDetected = true;
      return data;
    } catch (_) {
      return null;
    }
  }

  async function requestJson(path, options = {}) {
    if (!isBackendConfigured()) {
      await ensureBackendConnection();
    }
    if (!isBackendConfigured()) {
      return {
        ok: false,
        code: "BACKEND_UNCONFIGURED",
        message:
          "Backend API is not connected in this frontend-only workspace. Configure DISHCHECK_API_CONFIG.baseUrl to enable live order confirmation, payment verification, and review saving.",
      };
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), DISHCHECK_API_CONFIG.timeoutMs);

    try {
      const url = `${DISHCHECK_API_CONFIG.baseUrl.replace(/\/$/, "")}${path}`;
      const res = await fetch(url, {
        ...options,
        signal: controller.signal,
      });
      clearTimeout(timer);

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        return {
          ok: false,
          code: "API_ERROR",
          status: res.status,
          message: data.detail || data.message || `Request failed (${res.status}).`,
          data,
        };
      }
      return { ok: true, data };
    } catch (err) {
      clearTimeout(timer);
      return {
        ok: false,
        code: err?.name === "AbortError" ? "TIMEOUT" : "NETWORK_ERROR",
        message: "Unable to reach the DishCheck backend service. Please check your connection and try again.",
      };
    }
  }

  /**
   * Create an order on the backend (backend validates cart & computes authoritative totals).
   */
  async function createOrder({ restaurant, items, paymentMethod, idempotencyKey }) {
    const tCtx = global.DishCheckTableContext || null;
    const payload = {
      restaurant_id: restaurant?.id || null,
      restaurant_slug: restaurant?.slug || null,
      payment_method: paymentMethod,
      idempotency_key: idempotencyKey,
      table_number: tCtx?.tableNumber || "Table",
      table_qr_token: tCtx?.qrToken || null,
      dining_session_token: tCtx?.diningSessionToken || null,
      items: (items || []).map((item) => ({
        dish_id: item.id,
        quantity: item.quantity,
      })),
    };

    const res = await requestJson(DISHCHECK_API_CONFIG.ordersEndpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (res?.ok && tCtx?.diningSessionToken) {
      global.DishCheckReservations?.refreshTableSessionOrders?.();
    }
    return res;
  }

  /**
   * Verify Razorpay or online payment signature via the backend.
   */
  async function verifyPayment({ orderId, paymentMethod, gatewayResponse }) {
    return requestJson(DISHCHECK_API_CONFIG.verifyPaymentEndpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        order_id: orderId,
        payment_method: paymentMethod,
        gateway_response: gatewayResponse,
      }),
    });
  }

  /**
   * Process a simulated demonstration payment on the DishCheck backend.
   * Used ONLY when PAYMENT_MODE === "demo"; never mimics real Razorpay signatures.
   */
  async function processDemoPayment({
    orderId,
    paymentMethod,
    simulateOutcome = "success",
    failureReason = "",
    methodLabel = "",
  }) {
    return requestJson(DISHCHECK_API_CONFIG.demoPaymentEndpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        order_id: orderId,
        payment_method: paymentMethod,
        simulate_outcome: simulateOutcome,
        failure_reason: failureReason,
        method_label: methodLabel,
      }),
    });
  }

  /**
   * Fetch current order status from backend.
   */
  async function getOrderStatus(orderId) {
    return requestJson(`${DISHCHECK_API_CONFIG.ordersEndpoint}/${encodeURIComponent(orderId)}`, {
      method: "GET",
    });
  }

  /**
   * Fetch customer reviews submitted for an order.
   */
  async function getOrderReviews(orderId) {
    return requestJson(`${DISHCHECK_API_CONFIG.reviewsEndpoint}/order/${encodeURIComponent(orderId)}`, {
      method: "GET",
    });
  }

  /**
   * Fetch approved public DishCheck reviews for a dish.
   */
  async function getDishReviews(dishId) {
    return requestJson(`${DISHCHECK_API_CONFIG.reviewsEndpoint}/dish/${encodeURIComponent(dishId)}`, {
      method: "GET",
    });
  }

  /**
   * Submit a partial or complete dish review (optional rating dimensions stored as NULL if omitted).
   */
  async function submitDishReview({ restaurantId, orderId, dishId, review }) {
    if (!isBackendConfigured()) {
      const ok = await ensureBackendConnection();
      if (!ok) {
        return requestJson(DISHCHECK_API_CONFIG.reviewsEndpoint, { method: "POST" });
      }
    }

    if (review.photoFile) {
      const form = new FormData();
      if (restaurantId) form.append("restaurant_id", restaurantId);
      if (orderId) form.append("order_id", orderId);
      form.append("dish_id", dishId || "");
      if (review.overallRating != null) form.append("overall_rating", String(review.overallRating));
      if (review.tasteRating != null) form.append("taste_rating", String(review.tasteRating));
      if (review.presentationRating != null) form.append("presentation_rating", String(review.presentationRating));
      if (review.portionRating != null) form.append("portion_rating", String(review.portionRating));
      if (review.valueRating != null) form.append("value_rating", String(review.valueRating));
      if (review.recommended !== null && review.recommended !== undefined) {
        form.append("recommended", String(Boolean(review.recommended)));
      }
      if (review.comment) form.append("comment", review.comment);
      if (review.updateExisting) form.append("update_existing", "true");
      form.append("photo", review.photoFile);
      return requestJson(DISHCHECK_API_CONFIG.reviewsEndpoint, {
        method: "POST",
        body: form,
      });
    }

    return requestJson(DISHCHECK_API_CONFIG.reviewsEndpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        restaurant_id: restaurantId || null,
        order_id: orderId || null,
        dish_id: dishId,
        overall_rating: review.overallRating ?? null,
        taste_rating: review.tasteRating ?? null,
        presentation_rating: review.presentationRating ?? null,
        portion_rating: review.portionRating ?? null,
        value_rating: review.valueRating ?? null,
        recommended: review.recommended ?? null,
        comment: review.comment || null,
        update_existing: Boolean(review.updateExisting),
      }),
    });
  }

  /**
   * Launch Razorpay Checkout ONLY when backend returned a real Razorpay order & key
   * and Razorpay SDK script is loaded. Never creates a fake gateway modal.
   */
  function launchRazorpayIfSupported({ backendOrder, restaurantName, onSuccess, onFailure }) {
    const orderId = backendOrder?.razorpay_order_id || backendOrder?.gateway_order_id;
    const keyId = backendOrder?.razorpay_key_id || backendOrder?.key_id;
    if (
      typeof global.Razorpay !== "function" ||
      !orderId ||
      !keyId
    ) {
      onFailure?.("Razorpay checkout SDK or backend Razorpay order ID is not available.");
      return false;
    }

    const rzp = new global.Razorpay({
      key: keyId,
      amount: backendOrder.amount_paise || Math.round((backendOrder.total_amount || 0) * 100),
      currency: backendOrder.currency || "INR",
      name: restaurantName || "DishCheck Order",
      order_id: orderId,
      handler: (response) => onSuccess?.(response),
      modal: {
        ondismiss: () => onFailure?.("Payment window closed before completion."),
      },
    });
    rzp.on("payment.failed", (resp) => {
      onFailure?.(resp?.error?.description || "Payment failed.");
    });
    rzp.open();
    return true;
  }

  const DemoPaymentServiceClient = {
    mode: "demo",
    async complete({ backendOrder, paymentMethod, simulateOutcome, failureReason, methodLabel }) {
      const res = await processDemoPayment({
        orderId: backendOrder.order_id,
        paymentMethod,
        simulateOutcome,
        failureReason,
        methodLabel,
      });
      return res;
    },
  };

  const RazorpayPaymentServiceClient = {
    mode: "razorpay",
    launchAndVerify({ backendOrder, restaurantName, paymentMethod, onSuccess, onFailure }) {
      return launchRazorpayIfSupported({
        backendOrder,
        restaurantName,
        onSuccess: async (gatewayResp) => {
          const verifyRes = await verifyPayment({
            orderId: backendOrder.order_id,
            paymentMethod,
            gatewayResponse: gatewayResp,
          });
          if (verifyRes.ok && verifyRes.data?.paid) {
            onSuccess?.(verifyRes.data);
          } else {
            onFailure?.(verifyRes.message || "Payment verification failed.");
          }
        },
        onFailure,
      });
    },
  };

  function getActivePaymentClient(mode) {
    const m = String(mode || getPaymentMode()).toLowerCase();
    return m === "razorpay" ? RazorpayPaymentServiceClient : DemoPaymentServiceClient;
  }

  global.DISHCHECK_API_CONFIG = DISHCHECK_API_CONFIG;
  global.DishCheckOrderService = {
    isBackendConfigured,
    ensureBackendConnection,
    setPaymentMode,
    getPaymentMode,
    fetchRestaurantBootstrap,
    createOrder,
    processDemoPayment,
    verifyPayment,
    getOrderStatus,
    getOrderReviews,
    getDishReviews,
    submitDishReview,
    launchRazorpayIfSupported,
    DemoPaymentServiceClient,
    RazorpayPaymentServiceClient,
    getActivePaymentClient,
  };
})(window);
