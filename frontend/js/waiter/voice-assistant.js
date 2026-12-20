/* ==========================================================================
   DishCheck Unified AI Waiter — Voice Controller & Website Navigation
   No bottom-left floating box: mounts cleanly inside the unified AI Waiter panel.
   ========================================================================== */
(function (global) {
  "use strict";

  const STATES = {
    IDLE: "IDLE",
    GREETING: "GREETING",
    AVAILABLE: "AVAILABLE",
    LISTENING: "LISTENING",
    PROCESSING: "PROCESSING",
    RESPONDING: "RESPONDING",
    SPEAKING: "SPEAKING",
    MINIMIZED: "MINIMIZED",
    DISABLED: "DISABLED",
    ERROR: "ERROR",
  };

  const MUTED_KEY = "dishcheck_assistant_muted";

  function t(key, fallback) {
    return global.DishCheckI18n?.t?.(key, fallback) || fallback;
  }

  function getVoiceLocale() {
    return global.DishCheckI18n?.getVoiceLocale?.() || "en-IN";
  }

  function closeOpenOverlaysForNav() {
    ["dishDrawer", "cartDrawer", "paymentModal", "dcChatPanel"].forEach((id) => {
      const el = document.getElementById(id);
      if (el && el.classList.contains("is-open")) {
        el.querySelector("[id$='Close'], #dcCloseBtn")?.click();
      }
    });
  }

  function executeVoiceNavigation(rawText) {
    const text = String(rawText || "").trim();
    const low = text.toLowerCase();
    const hasNavVerb = (terms) => terms.some((w) => low.includes(w) || text.includes(w));

    if (hasNavVerb(["checkout", "payment", "ಚೆಕ್‌ಔಟ್", "चेकआउट", "पेमेंट"])) {
      const summary = global.__dishcheckCart?.getSummary?.();
      if (summary && summary.items && summary.items.length > 0) {
        global.__dishcheckCart?.openCart?.();
        setTimeout(() => document.getElementById("cartProceedBtn")?.click(), 180);
        return { handled: true, action: "checkout", message: t("voice.navigatedCheckout", "Taking you to checkout.") };
      }
      global.__dishcheckCart?.openCart?.();
      return { handled: true, action: "cart_empty", message: t("voice.emptyCart", "Your cart is currently empty. Add a dish first before checkout.") };
    }

    if (hasNavVerb(["open my cart", "open cart", "view cart", "show cart", "ಕಾರ್ಟ್", "कार्ट"])) {
      global.__dishcheckCart?.openCart?.();
      return { handled: true, action: "cart", message: t("voice.navigatedCart", "Opening your cart.") };
    }

    if (hasNavVerb(["homepage", "home page", "go home", "go back to the home", "ಮುಖಪುಟ", "होमपेज", "मुख्यपृष्ठ"])) {
      closeOpenOverlaysForNav();
      document.getElementById("hero")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "home", message: t("voice.navigatedHome", "Returning to the homepage.") };
    }

    if (hasNavVerb(["show vegetarian", "vegetarian dishes", "veg dishes", "ಸಸ್ಯಾಹಾರಿ ಖಾದ್ಯ", "शाकाहारी व्यंजन", "शाकाहारी पदार्थ"])) {
      closeOpenOverlaysForNav();
      document.querySelector('[data-diet="veg"]')?.click();
      document.getElementById("menu")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "filter_veg", message: t("voice.navigatedVeg", "Showing vegetarian dishes on the menu.") };
    }

    if (hasNavVerb(["show non-veg", "non-vegetarian", "ಮಾಂಸಾಹಾರಿ ಖಾದ್ಯ", "मांसाहारी व्यंजन", "मांसाहारी पदार्थ"])) {
      closeOpenOverlaysForNav();
      document.querySelector('[data-diet="nonveg"]')?.click();
      document.getElementById("menu")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "filter_nonveg", message: t("voice.navigatedNonVeg", "Showing non-vegetarian dishes on the menu.") };
    }

    if (hasNavVerb(["open the menu", "open menu", "show menu", "ಮೆನು ತೆರೆಯಿರಿ", "मेन्यू खोलिए", "मेन्यू उघडा", "मेनू पहा"])) {
      closeOpenOverlaysForNav();
      document.getElementById("menu")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "menu", message: t("voice.navigatedMenu", "Opening the menu for you.") };
    }

    if (hasNavVerb(["dish details", "open the dish", "inspect dish", "ಖಾದ್ಯದ ವಿವರ", "व्यंजन का विवरण", "पदार्थाचा तपशील"])) {
      const firstCard = document.querySelector(".dish-card[data-dish-id]");
      const did = firstCard?.getAttribute("data-dish-id");
      if (did) {
        global.dispatchEvent(new CustomEvent("dishcheck:open-dish", { detail: { dishId: did } }));
        return { handled: true, action: "dish_details", message: t("menu.inspectDish", "View Details") };
      }
    }

    if (hasNavVerb(["previous orders", "guest reviews", "show reviews", "ವಿಮರ್ಶೆ", "समीक्षा", "पुनरावलोकने"])) {
      closeOpenOverlaysForNav();
      document.getElementById("reviews")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "reviews", message: t("voice.navigatedReviews", "Scrolling to guest reviews.") };
    }

    if (hasNavVerb(["about us", "about section", "ನಮ್ಮ ಬಗ್ಗೆ", "हमारे बारे", "आमच्याबद्दल"])) {
      closeOpenOverlaysForNav();
      document.getElementById("about")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "about", message: t("voice.navigatedAbout", "Scrolling to About Us.") };
    }

    if (hasNavVerb(["contact", "address", "ಸಂಪರ್ಕ", "संपर्क"])) {
      closeOpenOverlaysForNav();
      document.getElementById("contact")?.scrollIntoView({ behavior: "smooth" });
      return { handled: true, action: "contact", message: t("voice.navigatedContact", "Scrolling to Contact details.") };
    }

    return { handled: false };
  }

  function createPanelVoiceController(callbacks = {}) {
    const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition || null;
    const hasTTS = Boolean(global.speechSynthesis && typeof global.SpeechSynthesisUtterance === "function");

    let recognition = null;
    let isListening = false;
    let isMuted = false;
    let activeUtterance = null;
    let speakTimer = 0;
    let pendingAutoSpeakText = "";
    let gestureRetryArmed = false;
    try {
      isMuted = global.localStorage?.getItem(MUTED_KEY) === "1";
    } catch (_) {}

    function clearGestureRetry() {
      if (!gestureRetryArmed) return;
      gestureRetryArmed = false;
      document.removeEventListener("pointerdown", flushPendingAutoSpeak, true);
      document.removeEventListener("keydown", flushPendingAutoSpeak, true);
      document.removeEventListener("touchstart", flushPendingAutoSpeak, true);
    }

    function flushPendingAutoSpeak() {
      clearGestureRetry();
      const txt = pendingAutoSpeakText;
      pendingAutoSpeakText = "";
      if (txt && !isMuted) {
        speak(txt);
      }
    }

    function armGestureSpeakRetry() {
      if (gestureRetryArmed || !pendingAutoSpeakText) return;
      gestureRetryArmed = true;
      document.addEventListener("pointerdown", flushPendingAutoSpeak, { capture: true, once: true });
      document.addEventListener("keydown", flushPendingAutoSpeak, { capture: true, once: true });
      document.addEventListener("touchstart", flushPendingAutoSpeak, { capture: true, once: true });
    }

    function stopSpeaking() {
      clearTimeout(speakTimer);
      pendingAutoSpeakText = "";
      clearGestureRetry();
      activeUtterance = null;
      if (hasTTS) {
        try { global.speechSynthesis.cancel(); } catch (_) {}
      }
      callbacks.onSpeakChange?.(false);
    }

    function speak(text, opts = {}) {
      const force = Boolean(opts && opts.force);
      const cleanText = String(text || "").replace(/[*_#`>]+/g, " ").replace(/\s+/g, " ").trim().slice(0, 500);
      if ((!force && isMuted) || !hasTTS || !cleanText) return false;

      clearTimeout(speakTimer);
      const wasBusy = Boolean(global.speechSynthesis.speaking || global.speechSynthesis.pending);
      if (wasBusy) {
        try { global.speechSynthesis.cancel(); } catch (_) {}
      }

      const startUtterance = () => {
        const utter = new global.SpeechSynthesisUtterance(cleanText);
        activeUtterance = utter;
        const locale = getVoiceLocale();
        utter.lang = locale;
        utter.volume = 1;
        utter.rate = 1;
        utter.pitch = 1;

        const voices = global.speechSynthesis.getVoices?.() || [];
        if (voices.length) {
          const exact = voices.find((v) => v.lang?.toLowerCase() === locale.toLowerCase());
          const prefix = voices.find((v) => v.lang?.toLowerCase().startsWith(locale.slice(0, 2).toLowerCase()));
          if (exact || prefix) utter.voice = exact || prefix;
        }

        utter.onstart = () => {
          pendingAutoSpeakText = "";
          clearGestureRetry();
          callbacks.onSpeakChange?.(true);
          global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "speaking", answer: cleanText, fromTTS: true } }));
        };
        const finishUtterance = (ev) => {
          if (activeUtterance === utter) activeUtterance = null;
          callbacks.onSpeakChange?.(false);
          global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle", fromTTS: true } }));
          if (ev && ev.type === "error" && ev.error === "not-allowed" && !isMuted) {
            pendingAutoSpeakText = cleanText;
            armGestureSpeakRetry();
          }
        };
        utter.onend = finishUtterance;
        utter.onerror = finishUtterance;

        try {
          if (global.speechSynthesis.paused) {
            global.speechSynthesis.resume();
          }
          global.speechSynthesis.speak(utter);
        } catch (_) {
          activeUtterance = null;
          callbacks.onSpeakChange?.(false);
        }
      };

      if (wasBusy) {
        speakTimer = setTimeout(startUtterance, 60);
      } else {
        startUtterance();
      }
      return true;
    }

    function stopMic() {
      if (isListening && recognition) {
        try { recognition.stop(); } catch (_) {}
      }
      isListening = false;
      callbacks.onStatusChange?.(STATES.IDLE);
    }

    function startMic() {
      if (!SpeechRec) {
        callbacks.onNote?.(t("voice.unsupported", "Voice input isn't supported in this browser — please type below anytime."), true);
        callbacks.onStatusChange?.(STATES.IDLE);
        return false;
      }
      if (isListening) {
        stopMic();
        return false;
      }
      callbacks.onNote?.("", false);
      recognition = new SpeechRec();
      recognition.lang = getVoiceLocale();
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        isListening = true;
        callbacks.onStatusChange?.(STATES.LISTENING);
        global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "listening" } }));
      };
      recognition.onresult = (ev) => {
        isListening = false;
        const transcript = ev?.results?.[0]?.[0]?.transcript?.trim() || "";
        callbacks.onStatusChange?.(STATES.IDLE);
        if (transcript) callbacks.onTranscript?.(transcript);
      };
      recognition.onerror = (ev) => {
        isListening = false;
        const msg =
          ev?.error === "not-allowed" || ev?.error === "service-not-allowed"
            ? t("voice.permDenied", "Microphone access wasn't granted — you can type your request below anytime.")
            : t("voice.unsupported", "Voice input isn't supported in this browser — please type below anytime.");
        callbacks.onNote?.(msg, true);
        callbacks.onStatusChange?.(STATES.IDLE);
      };
      recognition.onend = () => {
        isListening = false;
        callbacks.onStatusChange?.(STATES.IDLE);
      };
      try {
        recognition.start();
        return true;
      } catch (_) {
        callbacks.onNote?.(t("voice.unsupported", "Voice input isn't supported in this browser — please type below anytime."), true);
        callbacks.onStatusChange?.(STATES.IDLE);
        return false;
      }
    }

    function setMuted(val) {
      isMuted = Boolean(val);
      try { global.localStorage?.setItem(MUTED_KEY, isMuted ? "1" : "0"); } catch (_) {}
      if (isMuted) stopSpeaking();
      return isMuted;
    }

    return {
      isSupported: () => Boolean(SpeechRec),
      isListening: () => isListening,
      isMuted: () => isMuted,
      setMuted,
      startMic,
      stopMic,
      speak,
      stopSpeaking,
    };
  }

  function openAndListen() {
    document.getElementById("dcWaiterStage")?.click();
    setTimeout(() => {
      document.getElementById("dcVoiceMicBtn")?.click();
    }, 240);
  }

  global.DishCheckVoiceAssistant = {
    STATES,
    executeVoiceNavigation,
    createPanelVoiceController,
    openAndListen,
  };
})(window);
