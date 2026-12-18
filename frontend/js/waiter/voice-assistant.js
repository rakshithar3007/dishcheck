/* ==========================================================================
   DishCheck Proactive, Non-Intrusive Multilingual AI Voice Waiter
   10 States: IDLE, GREETING, AVAILABLE, LISTENING, PROCESSING,
              RESPONDING, SPEAKING, MINIMIZED, DISABLED, ERROR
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

  const DISABLED_KEY = "dishcheck_assistant_disabled";
  const MUTED_KEY = "dishcheck_assistant_muted";
  const DISMISSED_TIPS_KEY = "dishcheck_dismissed_tips";

  function t(key, fallback) {
    return global.DishCheckI18n?.t?.(key, fallback) || fallback;
  }

  function getVoiceLocale() {
    return global.DishCheckI18n?.getVoiceLocale?.() || "en-IN";
  }

  function getLangCode() {
    return global.DishCheckI18n?.getLanguage?.() || "en";
  }

  function getDismissedTips() {
    try {
      const raw = global.sessionStorage?.getItem(DISMISSED_TIPS_KEY);
      return raw ? JSON.parse(raw) : {};
    } catch (_) {
      return {};
    }
  }

  function markTipDismissed(tipKey) {
    try {
      const cur = getDismissedTips();
      cur[tipKey] = true;
      global.sessionStorage?.setItem(DISMISSED_TIPS_KEY, JSON.stringify(cur));
    } catch (_) {}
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

  function mountVoiceAssistant() {
    if (global.location?.pathname?.startsWith("/admin")) return;
    if (document.getElementById("dcVoiceDock")) return;

    const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition || null;
    const hasTTS = Boolean(global.speechSynthesis && typeof global.SpeechSynthesisUtterance === "function");

    let currentState = STATES.IDLE;
    let isDisabled = false;
    let isMuted = false;
    try {
      isDisabled = global.localStorage?.getItem(DISABLED_KEY) === "1";
      isMuted = global.localStorage?.getItem(MUTED_KEY) === "1";
    } catch (_) {}
    if (isDisabled) currentState = STATES.DISABLED;

    const dock = document.createElement("div");
    dock.id = "dcVoiceDock";
    dock.style.cssText =
      "position:fixed;left:10px;bottom:max(10px,env(safe-area-inset-bottom,10px));z-index:95;display:flex;flex-direction:column;align-items:flex-start;gap:8px;max-width:calc(100vw - 104px);pointer-events:none;";

    const tipBanner = document.createElement("div");
    tipBanner.id = "dcVoiceTip";
    tipBanner.hidden = true;
    tipBanner.style.cssText =
      "pointer-events:auto;max-width:min(280px,calc(100vw - 24px));background:rgba(23,16,12,0.95);border:1px solid rgba(233,163,59,0.45);border-radius:12px;padding:0.5rem 0.7rem;color:#F5EBDD;font-size:0.75rem;display:flex;align-items:center;gap:0.5rem;box-shadow:0 10px 26px rgba(0,0,0,0.5);";
    tipBanner.innerHTML = `
      <span id="dcVoiceTipText" style="flex:1;line-height:1.35;"></span>
      <button type="button" id="dcVoiceTipTalk" class="mono" style="background:#E9A33B;color:#17100C;border:none;border-radius:999px;padding:0.18rem 0.5rem;font-size:0.64rem;font-weight:700;cursor:pointer;">🎤</button>
      <button type="button" id="dcVoiceTipClose" aria-label="Dismiss suggestion" style="background:transparent;border:none;color:#B8A897;font-size:0.78rem;cursor:pointer;">✕</button>
    `;

    const card = document.createElement("div");
    card.id = "dcVoiceCard";
    card.hidden = true;
    card.style.cssText =
      "pointer-events:auto;width:min(330px,calc(100vw - 20px));background:rgba(23,16,12,0.96);border:1px solid #59402B;border-radius:14px;padding:0.75rem 0.85rem;color:#F5EBDD;box-shadow:0 16px 38px rgba(0,0,0,0.62);font-size:0.82rem;";
    card.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;gap:0.4rem;margin-bottom:0.45rem;flex-wrap:wrap;">
        <strong class="mono" id="dcVoiceStatus" style="font-size:0.66rem;color:#E9A33B;letter-spacing:0.06em;">IDLE</strong>
        <div style="display:flex;gap:0.3rem;align-items:center;flex-wrap:wrap;">
          <select id="dcVoiceLangSelect" data-dc-lang-select aria-label="Voice language" style="background:#21150F;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.15rem 0.45rem;font-size:0.66rem;cursor:pointer;">
            <option value="en">English</option>
            <option value="kn">ಕನ್ನಡ</option>
            <option value="hi">हिन्दी</option>
            <option value="mr">मराठी</option>
          </select>
          <button type="button" id="dcVoiceStopMicBtn" hidden class="mono" style="background:rgba(217,83,79,0.2);border:1px solid #d9534f;color:#f39c99;border-radius:999px;padding:0.18rem 0.5rem;font-size:0.62rem;cursor:pointer;">${t("proactive.stopMic", "Stop Mic")}</button>
          <button type="button" id="dcVoiceStopBtn" hidden class="mono" style="background:rgba(233,163,59,0.16);border:1px solid #E9A33B;color:#E9A33B;border-radius:999px;padding:0.18rem 0.5rem;font-size:0.62rem;cursor:pointer;">${t("voice.stop", "Stop")}</button>
          <button type="button" id="dcVoiceMuteBtn" class="mono" style="background:transparent;border:1px solid #59402B;color:#B8A897;border-radius:999px;padding:0.18rem 0.5rem;font-size:0.62rem;cursor:pointer;">${isMuted ? t("proactive.unmute", "Unmute") : t("proactive.mute", "Mute")}</button>
          <button type="button" id="dcVoiceTextBtn" class="mono" style="background:transparent;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.18rem 0.5rem;font-size:0.62rem;cursor:pointer;">${t("proactive.textChat", "Text Chat")}</button>
          <button type="button" id="dcVoiceMinBtn" aria-label="Minimize" title="${t("proactive.minimize", "Minimize")}" style="background:transparent;border:none;color:#B8A897;font-size:0.85rem;cursor:pointer;">−</button>
        </div>
      </div>
      <div id="dcVoiceTranscript" style="font-size:0.76rem;color:#B8A897;margin-bottom:0.35rem;" hidden></div>
      <div id="dcVoiceReply" style="font-size:0.8rem;line-height:1.42;color:#F5EBDD;" hidden></div>
      <div id="dcVoiceError" style="font-size:0.74rem;color:#f39c99;margin-top:0.25rem;" hidden></div>
      <form id="dcVoiceForm" style="display:flex;gap:0.35rem;margin-top:0.45rem;">
        <input type="text" id="dcVoiceTextInput" placeholder="${t("ai.inputPlaceholder", "Type or speak...")}" style="flex:1;min-width:0;background:#17100C;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.3rem 0.65rem;font-size:0.74rem;" />
        <button type="submit" class="mono" style="background:#E9A33B;color:#17100C;border:none;border-radius:999px;padding:0.3rem 0.65rem;font-size:0.68rem;font-weight:700;cursor:pointer;">→</button>
      </form>
      <div style="display:flex;justify-content:space-between;align-items:center;margin-top:0.5rem;gap:0.4rem;">
        <div style="display:flex;gap:0.35rem;">
          <button type="button" id="dcVoiceRetryBtn" hidden class="mono" style="background:transparent;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.18rem 0.55rem;font-size:0.64rem;cursor:pointer;">${t("voice.retry", "Retry")}</button>
          <button type="button" id="dcVoiceCancelBtn" hidden class="mono" style="background:transparent;border:1px solid #59402B;color:#B8A897;border-radius:999px;padding:0.18rem 0.55rem;font-size:0.64rem;cursor:pointer;">${t("proactive.cancel", "Cancel")}</button>
        </div>
        <button type="button" id="dcVoiceDisableBtn" class="mono" style="background:transparent;border:none;color:#B8A897;font-size:0.62rem;text-decoration:underline;cursor:pointer;">${isDisabled ? t("proactive.enable", "Enable Assistant") : t("proactive.disable", "Quiet Mode")}</button>
      </div>
    `;

    const micTrigger = document.createElement("button");
    micTrigger.type = "button";
    micTrigger.id = "dcVoiceMicTrigger";
    micTrigger.setAttribute("aria-label", "Voice Assistant");
    micTrigger.style.cssText =
      "pointer-events:auto;display:inline-flex;align-items:center;gap:0.45rem;padding:0.46rem 0.85rem;border-radius:999px;background:linear-gradient(135deg,#281A11,#17100C);border:1px solid rgba(233,163,59,0.58);color:#F5EBDD;font-size:0.74rem;font-weight:600;cursor:pointer;box-shadow:0 10px 26px rgba(0,0,0,0.55);";
    micTrigger.innerHTML = `<span aria-hidden="true">🎤</span><span class="mono" id="dcVoiceBtnLabel">${isDisabled ? t("proactive.enable", "Enable Assistant") : t("voice.tapToSpeak", "Speak")}</span>`;

    dock.appendChild(tipBanner);
    dock.appendChild(card);
    dock.appendChild(micTrigger);
    document.body.appendChild(dock);

    const statusEl = card.querySelector("#dcVoiceStatus");
    const stopMicBtn = card.querySelector("#dcVoiceStopMicBtn");
    const stopBtn = card.querySelector("#dcVoiceStopBtn");
    const muteBtn = card.querySelector("#dcVoiceMuteBtn");
    const textBtn = card.querySelector("#dcVoiceTextBtn");
    const minBtn = card.querySelector("#dcVoiceMinBtn");
    const retryBtn = card.querySelector("#dcVoiceRetryBtn");
    const cancelBtn = card.querySelector("#dcVoiceCancelBtn");
    const disableBtn = card.querySelector("#dcVoiceDisableBtn");
    const transcriptEl = card.querySelector("#dcVoiceTranscript");
    const replyEl = card.querySelector("#dcVoiceReply");
    const errEl = card.querySelector("#dcVoiceError");
    const btnLabel = micTrigger.querySelector("#dcVoiceBtnLabel");
    const tipTextEl = tipBanner.querySelector("#dcVoiceTipText");

    let recognition = null;
    let isListening = false;
    let activeTipKey = null;

    function setState(nextState) {
      currentState = nextState;
      statusEl.textContent = nextState;
      dock.dataset.state = nextState;
    }

    function stopSpeaking() {
      if (hasTTS) {
        try { global.speechSynthesis.cancel(); } catch (_) {}
      }
      stopBtn.hidden = true;
      if (currentState === STATES.SPEAKING) setState(STATES.IDLE);
      global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
    }

    function stopListening() {
      if (isListening && recognition) {
        try { recognition.stop(); } catch (_) {}
      }
      isListening = false;
      stopMicBtn.hidden = true;
      cancelBtn.hidden = true;
      micTrigger.style.borderColor = "rgba(233,163,59,0.58)";
    }

    function speakText(text) {
      if (isMuted || !hasTTS || !text) return;
      stopSpeaking();
      const utter = new global.SpeechSynthesisUtterance(String(text).slice(0, 500));
      const locale = getVoiceLocale();
      utter.lang = locale;
      const voices = global.speechSynthesis.getVoices?.() || [];
      const match = voices.find((v) => v.lang?.toLowerCase().startsWith(locale.slice(0, 2)));
      if (match) utter.voice = match;
      utter.onstart = () => {
        stopBtn.hidden = false;
        setState(STATES.SPEAKING);
        global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "speaking", answer: text } }));
      };
      utter.onend = utter.onerror = () => {
        stopBtn.hidden = true;
        if (currentState === STATES.SPEAKING) setState(STATES.IDLE);
        global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
      };
      try {
        global.speechSynthesis.speak(utter);
      } catch (_) {
        stopBtn.hidden = true;
      }
    }

    async function handleRecognizedSpeech(transcript) {
      transcriptEl.hidden = false;
      transcriptEl.textContent = `"${transcript}"`;
      errEl.hidden = true;
      cancelBtn.hidden = true;

      const navRes = executeVoiceNavigation(transcript);
      if (navRes.handled) {
        replyEl.hidden = false;
        replyEl.textContent = navRes.message;
        setState(STATES.RESPONDING);
        speakText(navRes.message);
        return;
      }

      setState(STATES.PROCESSING);
      global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "thinking", question: transcript } }));

      const res = await global.DishCheckAIService?.sendSmartDiningMessage?.({
        restaurant: global.DISHCHECK_RESTAURANTS?.defaultRestaurant || null,
        question: transcript,
        channel: "voice",
        language: getLangCode(),
      });

      if (res && res.status === "success" && res.answer) {
        replyEl.hidden = false;
        replyEl.textContent = res.answer;
        setState(STATES.RESPONDING);
        if (res.cart && Array.isArray(res.cart.items) && res.intent === "confirm_meal") {
          global.__dishcheckCart?.syncFromAgentCart?.(res.cart.items);
        }
        speakText(res.answer);
      } else {
        setState(STATES.ERROR);
        errEl.hidden = false;
        errEl.textContent = res?.notice || t("voice.unsupported", "Unable to process voice request right now.");
        retryBtn.hidden = false;
        global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
      }
    }

    function startMic() {
      if (isDisabled) {
        setDisabled(false);
      }
      tipBanner.hidden = true;
      card.hidden = false;
      errEl.hidden = true;
      retryBtn.hidden = true;

      if (!SpeechRec) {
        setState(STATES.ERROR);
        errEl.hidden = false;
        errEl.textContent = t("voice.unsupported", "Speech recognition is unavailable in this browser. Please type your request.");
        return;
      }
      if (isListening) {
        stopListening();
        setState(STATES.IDLE);
        return;
      }
      recognition = new SpeechRec();
      recognition.lang = getVoiceLocale();
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        isListening = true;
        stopMicBtn.hidden = false;
        cancelBtn.hidden = false;
        setState(STATES.LISTENING);
        micTrigger.style.borderColor = "#E9A33B";
        global.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "listening" } }));
      };
      recognition.onresult = (ev) => {
        isListening = false;
        stopMicBtn.hidden = true;
        const transcript = ev?.results?.[0]?.[0]?.transcript?.trim() || "";
        if (transcript) handleRecognizedSpeech(transcript);
      };
      recognition.onerror = (ev) => {
        isListening = false;
        stopMicBtn.hidden = true;
        cancelBtn.hidden = true;
        micTrigger.style.borderColor = "rgba(233,163,59,0.58)";
        setState(STATES.ERROR);
        errEl.hidden = false;
        errEl.textContent =
          ev?.error === "not-allowed" || ev?.error === "service-not-allowed"
            ? t("voice.permDenied", "Microphone permission denied. Please allow mic access or type below.")
            : t("voice.unsupported", "Speech recognition failed. Please try again.");
        retryBtn.hidden = false;
      };
      recognition.onend = () => {
        isListening = false;
        stopMicBtn.hidden = true;
        micTrigger.style.borderColor = "rgba(233,163,59,0.58)";
        if (currentState === STATES.LISTENING) setState(STATES.IDLE);
      };
      try {
        recognition.start();
      } catch (_) {
        setState(STATES.ERROR);
        errEl.hidden = false;
        errEl.textContent = t("voice.unsupported", "Unable to start microphone.");
      }
    }

    function setMuted(val) {
      isMuted = Boolean(val);
      try { global.localStorage?.setItem(MUTED_KEY, isMuted ? "1" : "0"); } catch (_) {}
      if (isMuted) stopSpeaking();
      muteBtn.textContent = isMuted ? t("proactive.unmute", "Unmute") : t("proactive.mute", "Mute");
    }

    function setDisabled(val) {
      isDisabled = Boolean(val);
      try { global.localStorage?.setItem(DISABLED_KEY, isDisabled ? "1" : "0"); } catch (_) {}
      if (isDisabled) {
        stopListening();
        stopSpeaking();
        tipBanner.hidden = true;
        card.hidden = true;
        setState(STATES.DISABLED);
      } else {
        setState(STATES.AVAILABLE);
      }
      btnLabel.textContent = isDisabled ? t("proactive.enable", "Enable Assistant") : t("voice.tapToSpeak", "Speak");
      disableBtn.textContent = isDisabled ? t("proactive.enable", "Enable Assistant") : t("proactive.disable", "Quiet Mode");
    }

    function offerContextualTip(tipKey, i18nKey, fallback) {
      if (isDisabled || isListening || currentState === STATES.PROCESSING || currentState === STATES.SPEAKING) return;
      if (!card.hidden) return;
      if (getDismissedTips()[tipKey]) return;
      activeTipKey = tipKey;
      tipTextEl.textContent = t(i18nKey, fallback);
      tipBanner.hidden = false;
      setTimeout(() => {
        if (!tipBanner.hidden && activeTipKey === tipKey) {
          tipBanner.hidden = true;
        }
      }, 7000);
    }

    micTrigger.addEventListener("click", startMic);
    stopMicBtn.addEventListener("click", () => {
      stopListening();
      setState(STATES.IDLE);
    });
    stopBtn.addEventListener("click", stopSpeaking);
    muteBtn.addEventListener("click", () => setMuted(!isMuted));
    textBtn.addEventListener("click", () => {
      stopSpeaking();
      card.hidden = true;
      setState(STATES.MINIMIZED);
      document.getElementById("dcWaiterStage")?.click();
    });
    minBtn.addEventListener("click", () => {
      stopSpeaking();
      card.hidden = true;
      setState(STATES.MINIMIZED);
    });
    cancelBtn.addEventListener("click", () => {
      stopListening();
      stopSpeaking();
      card.hidden = true;
      setState(STATES.IDLE);
    });
    retryBtn.addEventListener("click", startMic);
    disableBtn.addEventListener("click", () => setDisabled(!isDisabled));

    const voiceForm = card.querySelector("#dcVoiceForm");
    const voiceTextInput = card.querySelector("#dcVoiceTextInput");
    voiceForm?.addEventListener("submit", (e) => {
      e.preventDefault();
      const val = voiceTextInput?.value?.trim();
      if (!val) return;
      voiceTextInput.value = "";
      handleRecognizedSpeech(val);
    });

    tipBanner.querySelector("#dcVoiceTipTalk").addEventListener("click", () => {
      if (activeTipKey) markTipDismissed(activeTipKey);
      tipBanner.hidden = true;
      startMic();
    });
    tipBanner.querySelector("#dcVoiceTipClose").addEventListener("click", () => {
      if (activeTipKey) markTipDismissed(activeTipKey);
      tipBanner.hidden = true;
    });

    // Non-intrusive contextual offers (max once per session per surface)
    global.addEventListener("dishcheck:open-dish", () => {
      setTimeout(() => offerContextualTip("dish", "proactive.tipDish", "Would you like to know more about its ingredients or spice level?"), 600);
    });
    document.getElementById("navCartBtn")?.addEventListener("click", () => {
      setTimeout(() => offerContextualTip("cart", "proactive.tipCart", "Would you like me to review your order?"), 600);
    });

    global.addEventListener("dishcheck:language-changed", () => {
      btnLabel.textContent = isDisabled ? t("proactive.enable", "Enable Assistant") : t("voice.tapToSpeak", "Speak");
      stopBtn.textContent = t("voice.stop", "Stop");
      stopMicBtn.textContent = t("proactive.stopMic", "Stop Mic");
      retryBtn.textContent = t("voice.retry", "Retry");
      cancelBtn.textContent = t("proactive.cancel", "Cancel");
      textBtn.textContent = t("proactive.textChat", "Text Chat");
      muteBtn.textContent = isMuted ? t("proactive.unmute", "Unmute") : t("proactive.mute", "Mute");
      disableBtn.textContent = isDisabled ? t("proactive.enable", "Enable Assistant") : t("proactive.disable", "Quiet Mode");
    });

    global.DishCheckVoiceAssistant = {
      STATES,
      getState: () => currentState,
      setMuted,
      setDisabled,
      openAndListen: startMic,
      offerContextualTip,
      executeVoiceNavigation,
      mountVoiceAssistant,
    };
  }

  global.DishCheckVoiceAssistant = {
    STATES,
    executeVoiceNavigation,
    mountVoiceAssistant,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", mountVoiceAssistant);
  } else {
    mountVoiceAssistant();
  }
})(window);
