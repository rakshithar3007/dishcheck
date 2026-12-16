/* ==========================================================================
   DishCheck 3D Waiter — Greeting Speech Bubble
   ========================================================================== */
(function (global) {
  "use strict";

  function createGreetingBubble(onOpen) {
    const bubble = document.createElement("div");
    bubble.className = "dc-waiter-greeting";
    bubble.setAttribute("role", "status");
    bubble.hidden = true;

    bubble.innerHTML = `
      <div class="dc-waiter-greeting__body">
        <p class="dc-waiter-greeting__eyebrow">DISHCHECK AI WAITER</p>
        <p class="dc-waiter-greeting__text">Hello! Welcome to our restaurant. I'm DishCheck, your AI dining assistant. I can help you find dishes based on your taste, preferences and budget. Would you like me to help you choose something?</p>
      </div>
      <button type="button" class="dc-waiter-greeting__close" aria-label="Dismiss waiter greeting">✕</button>
    `;

    let dismissed = false;
    let hideTimer = 0;

    bubble.addEventListener("click", (e) => {
      if (e.target.closest(".dc-waiter-greeting__close")) {
        e.stopPropagation();
        dismiss();
        return;
      }
      dismiss();
      if (typeof onOpen === "function") onOpen();
    });

    function show(customText) {
      if (dismissed) return;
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

    function dismiss() {
      dismissed = true;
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
