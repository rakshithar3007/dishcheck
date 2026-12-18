/* ==========================================================================
   DishCheck 3D Waiter — Non-Intrusive Multilingual Greeting Bubble
   ========================================================================== */
(function (global) {
  "use strict";

  const DISMISS_KEY = "dishcheck_greeting_dismissed";
  const DISABLED_KEY = "dishcheck_assistant_disabled";

  function t(key, fallback) {
    return global.DishCheckI18n?.t?.(key, fallback) || fallback;
  }

  function isDismissedOrDisabled() {
    try {
      if (global.sessionStorage?.getItem(DISMISS_KEY) === "1") return true;
      if (global.localStorage?.getItem(DISABLED_KEY) === "1") return true;
    } catch (_) {}
    return false;
  }

  function createGreetingBubble(onOpen) {
    const bubble = document.createElement("div");
    bubble.className = "dc-waiter-greeting";
    bubble.setAttribute("role", "status");
    bubble.hidden = true;

    bubble.innerHTML = `
      <div class="dc-waiter-greeting__body">
        <p class="dc-waiter-greeting__eyebrow">DISHCHECK AI WAITER</p>
        <p class="dc-waiter-greeting__text">${t("proactive.welcome", "Welcome to Saffron & Spice! I'm your AI waiter. I can help you explore our menu, find dishes that match your preferences, or answer questions. Would you like to talk or chat?")}</p>
        <div style="display:flex;gap:0.4rem;margin-top:0.45rem;flex-wrap:wrap;">
          <button type="button" data-greet-talk="1" class="mono" style="background:linear-gradient(135deg,#E9A33B,#C9823E);color:#17100C;border:none;border-radius:999px;padding:0.22rem 0.65rem;font-size:0.66rem;font-weight:700;cursor:pointer;">🎤 ${t("proactive.talkBtn", "Talk")}</button>
          <button type="button" data-greet-chat="1" class="mono" style="background:rgba(244,233,216,0.1);color:#F5EBDD;border:1px solid rgba(233,163,59,0.45);border-radius:999px;padding:0.22rem 0.65rem;font-size:0.66rem;cursor:pointer;">💬 ${t("proactive.chatBtn", "Chat")}</button>
        </div>
      </div>
      <button type="button" class="dc-waiter-greeting__close" aria-label="Dismiss waiter greeting">✕</button>
    `;

    let dismissed = isDismissedOrDisabled();
    let hideTimer = 0;

    function refreshText() {
      const txt = bubble.querySelector(".dc-waiter-greeting__text");
      if (txt) txt.textContent = t("proactive.welcome", txt.textContent);
      const talkBtn = bubble.querySelector("[data-greet-talk]");
      if (talkBtn) talkBtn.textContent = `🎤 ${t("proactive.talkBtn", "Talk")}`;
      const chatBtn = bubble.querySelector("[data-greet-chat]");
      if (chatBtn) chatBtn.textContent = `💬 ${t("proactive.chatBtn", "Chat")}`;
    }

    global.addEventListener("dishcheck:language-changed", refreshText);

    bubble.addEventListener("click", (e) => {
      if (e.target.closest(".dc-waiter-greeting__close")) {
        e.stopPropagation();
        dismiss(true);
        return;
      }
      if (e.target.closest("[data-greet-talk]")) {
        e.stopPropagation();
        dismiss(true);
        global.DishCheckVoiceAssistant?.openAndListen?.();
        return;
      }
      dismiss(true);
      if (typeof onOpen === "function") onOpen();
    });

    function show(customText) {
      if (dismissed || isDismissedOrDisabled()) return;
      refreshText();
      if (customText) {
        const txt = bubble.querySelector(".dc-waiter-greeting__text");
        if (txt) txt.textContent = customText;
      }
      bubble.hidden = false;
      requestAnimationFrame(() => bubble.classList.add("is-visible"));
      clearTimeout(hideTimer);
      hideTimer = setTimeout(() => {
        bubble.classList.remove("is-visible");
        setTimeout(() => {
          if (!bubble.classList.contains("is-visible")) bubble.hidden = true;
        }, 280);
      }, 9000);
    }

    function dismiss(persist = false) {
      dismissed = true;
      if (persist) {
        try {
          global.sessionStorage?.setItem(DISMISS_KEY, "1");
        } catch (_) {}
      }
      clearTimeout(hideTimer);
      bubble.classList.remove("is-visible");
      setTimeout(() => {
        bubble.hidden = true;
      }, 240);
    }

    function destroy() {
      clearTimeout(hideTimer);
      bubble.remove();
    }

    return {
      element: bubble,
      show,
      dismiss,
      destroy,
    };
  }

  global.WaiterGreeting = {
    createGreetingBubble,
  };
})(window);
