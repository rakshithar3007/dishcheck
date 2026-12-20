/* ==========================================================================
   DISHCHECK AI — Independent Animated Floating Assistant
   Frontend-only UI & state architecture ready for future FastAPI + RAG wiring.
   Components: DishCheckOrb, DishCheckInvitation, DishCheckChatPanel,
   DishCheckChatHeader, DishCheckWelcome, DishCheckSuggestedQuestions,
   DishCheckMessageComposer.
   ========================================================================== */

(function (global) {
  "use strict";

  const DishCheckAI = (() => {
    const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const isTouch = window.matchMedia("(hover: none), (pointer: coarse)").matches;

    const state = {
      isOpen: false,
      isMinimized: false,
      invitationVisible: false,
      invitationDismissed: false,
      orbState: "idle", // 'idle' | 'hover' | 'active' | 'thinking' | 'closed'
      uiStatus: "idle", // 'idle' | 'loading' | 'success' | 'empty' | 'error'
      smartDiningActive: false,
      checklistCompleted: false,
      preferences: {},
      lastQuestion: "",
      restaurant: null,
      selectedDish: null,
      messages: [],
      noticeText: "AI responses will be available in a future update.",
    };

    const refs = {};
    let inviteTimer = null;

    /* ----------------------------------------------------------------------
       Helpers
       ---------------------------------------------------------------------- */
    function escapeHtml(str) {
      return String(str)
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/"/g, "&quot;");
    }

    function getSuggestedQuestions(dish) {
      if (dish) {
        return [
          "What are its ingredients?",
          "How spicy is this dish?",
          "Does it contain dairy or nuts?",
          "What do customers say about it?",
          "Is it suitable for someone who prefers mild food?",
        ];
      }
      return [
        "Suggest a meal for right now",
        "Which dishes on this menu are vegetarian?",
        "What are the mildest dishes for spice-sensitive guests?",
        "Which dishes contain dairy or tree nuts?",
        "What is the signature dish here?",
      ];
    }

    function setOrbState(nextState) {
      state.orbState = nextState;
      if (refs.orb) {
        refs.orb.dataset.orbState = nextState;
      }
    }

    /* ----------------------------------------------------------------------
       Component Builders
       ---------------------------------------------------------------------- */
    function DishCheckInvitation() {
      const el = document.createElement("div");
      el.className = "dc-invite";
      el.setAttribute("role", "status");
      el.setAttribute("aria-live", "polite");
      el.hidden = true;
      el.innerHTML = `
        <button type="button" class="dc-invite__trigger" aria-label="Open DishCheck AI assistant">
          <span class="dc-invite__title">Have a question about a dish?</span>
          <span class="dc-invite__sub">Ask BUNTY · Your AI Dining Buddy</span>
        </button>
        <button type="button" class="dc-invite__close" aria-label="Dismiss DishCheck AI invitation">✕</button>
      `;

      el.querySelector(".dc-invite__trigger").addEventListener("click", () => {
        dismissInvitation();
        openPanel();
      });

      el.querySelector(".dc-invite__close").addEventListener("click", (e) => {
        e.stopPropagation();
        dismissInvitation();
      });

      return el;
    }

    function DishCheckOrb() {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "dc-orb";
      btn.dataset.orbState = "idle";
      btn.setAttribute("aria-label", "Open DishCheck AI assistant");
      btn.setAttribute("aria-expanded", "false");
      btn.setAttribute("aria-controls", "dcChatPanel");
      btn.innerHTML = `
        <span class="dc-orb__halo" aria-hidden="true"></span>
        <span class="dc-orb__sphere" aria-hidden="true">
          <span class="dc-orb__plasma"></span>
          <span class="dc-orb__core"></span>
          <span class="dc-orb__specular"></span>
          <span class="dc-orb__rim"></span>
        </span>
        <span class="dc-orb__badge" aria-hidden="true" hidden>1</span>
      `;

      btn.addEventListener("pointerenter", () => {
        if (!state.isOpen) setOrbState("hover");
      });

      btn.addEventListener("pointerleave", () => {
        btn.style.removeProperty("--orb-px");
        btn.style.removeProperty("--orb-py");
        if (!state.isOpen) setOrbState("idle");
      });

      if (!isTouch && !prefersReducedMotion) {
        btn.addEventListener("pointermove", (e) => {
          const r = btn.getBoundingClientRect();
          const px = ((e.clientX - r.left) / r.width) * 100;
          const py = ((e.clientY - r.top) / r.height) * 100;
          btn.style.setProperty("--orb-px", `${px.toFixed(1)}%`);
          btn.style.setProperty("--orb-py", `${py.toFixed(1)}%`);
        });
      }

      btn.addEventListener("click", () => {
        if (state.isOpen) closePanel();
        else openPanel();
      });

      return btn;
    }

    function DishCheckChatHeader() {
      const header = document.createElement("header");
      header.className = "dc-panel__header";
      header.innerHTML = `
        <div class="dc-panel__identity">
          <span class="dc-mini-orb" aria-hidden="true"></span>
          <div>
            <h2 class="dc-panel__title" id="dcPanelTitle">BUNTY</h2>
            <p class="dc-panel__subtitle"><span class="dc-status-dot" aria-hidden="true"></span><span id="dcStatusReadyText">Your AI Dining Buddy · Online</span></p>
          </div>
        </div>
        <div class="dc-panel__controls">
          <select id="dcChatLangSelect" data-dc-lang-select aria-label="Chatbot language" style="background:#21150F;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.2rem 0.5rem;font-size:0.72rem;cursor:pointer;">
            <option value="en">English</option>
            <option value="kn">ಕನ್ನಡ</option>
            <option value="hi">हिन्दी</option>
            <option value="mr">मराठी</option>
          </select>
          <button type="button" class="dc-icon-btn" id="dcMuteBtn" aria-label="Mute or unmute voice" title="Mute / Unmute">🔊</button>
          <button type="button" class="dc-icon-btn" id="dcMinimizeBtn" aria-label="Minimise DishCheck AI" title="Minimise">
            <span aria-hidden="true">—</span>
          </button>
          <button type="button" class="dc-icon-btn" id="dcCloseBtn" aria-label="Close DishCheck AI" title="Close">
            <span aria-hidden="true">✕</span>
          </button>
        </div>
      `;

      header.querySelector("#dcMinimizeBtn").addEventListener("click", minimizePanel);
      header.querySelector("#dcCloseBtn").addEventListener("click", closePanel);
      return header;
    }

    function DishCheckWelcome() {
      const box = document.createElement("div");
      box.className = "dc-welcome dc-smart-intro";
      box.id = "dcSmartIntro";
      const chipStyle = "font-size:0.72rem;padding:0.3rem 0.65rem;border-radius:999px;border:1px solid rgba(201,130,62,0.45);background:rgba(33,21,15,0.85);color:#F5EBDD;cursor:pointer;";
      const secStyle = "margin-bottom:0.75rem;";
      const lblStyle = "display:block;font-size:0.65rem;letter-spacing:0.1em;color:#E9A33B;margin-bottom:0.35rem;";
      box.innerHTML = `
        <div class="dc-msg dc-msg--assistant" style="margin-bottom:0.75rem;">
          <p id="dcWelcomeText" style="margin:0;color:#F5EBDD;">Hey foodie! I'm Bunty! 😎 Your AI dining buddy. I'll help you discover delicious dishes, explore ingredients, check nutrition and find the perfect meal. What are we craving today?</p>
        </div>

        <div class="dc-quick-actions" id="dcQuickActions" style="display:flex;flex-wrap:wrap;gap:0.45rem;margin-bottom:0.75rem;">
          <button type="button" class="dc-quick-btn mono" data-qa="time_meal" style="border-color:#E9A33B;color:#E9A33B;">✨ Time-Based Meal Suggestion</button>
          <button type="button" class="dc-quick-btn mono" data-qa="explore_menu">Explore Menu</button>
          <button type="button" class="dc-quick-btn mono" data-qa="veg">Find Vegetarian Food</button>
          <button type="button" class="dc-quick-btn mono" data-qa="mild">Find Mild Dishes</button>
          <button type="button" class="dc-quick-btn mono" data-qa="view_cart">View My Cart</button>
          <button type="button" class="dc-quick-btn mono" id="dcToggleChecklistBtn">Customize Preferences</button>
        </div>

        <form id="dcChecklistForm" hidden novalidate style="background:#21150F;border:1px solid #59402B;border-radius:12px;padding:0.85rem;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.65rem;">
            <span class="mono" id="dcChecklistProgress" style="font-size:0.66rem;color:#E9A33B;">PREFERENCE CHECKLIST · OPTIONAL OR QUICK START</span>
            <span class="mono" style="font-size:0.64rem;color:#B8A897;">Strict dietary filtering</span>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">A. FOOD TYPE</span>
            <div class="dc-cl-group" data-group="food_preference" data-mode="single" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${[["vegetarian","Vegetarian"],["non_vegetarian","Non-Vegetarian"],["both","Both"]].map(([v,l]) => `<button type="button" class="dc-cl-chip" data-val="${v}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">B. SPICE LEVEL</span>
            <div class="dc-cl-group" data-group="spice_preference" data-mode="single" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${[["not_spicy","Not spicy"],["mild","Mild"],["medium","Medium"],["spicy","Spicy"],["very_spicy","Very spicy"]].map(([v,l]) => `<button type="button" class="dc-cl-chip" data-val="${v}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">C. BUDGET RANGE</span>
            <div class="dc-cl-group" data-group="budget_range" data-mode="single" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${[["below_150","Below ₹150"],["150_300","₹150–₹300"],["300_500","₹300–₹500"],["500_800","₹500–₹800"],["above_800","Above ₹800"],["no_limit","No budget limit"]].map(([v,l]) => `<button type="button" class="dc-cl-chip ${v==='no_limit'?'is-selected':''}" data-val="${v}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">D. CUISINE PREFERENCE (MULTI-SELECT)</span>
            <div class="dc-cl-group" data-group="cuisines" data-mode="multi" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${["North Indian","South Indian","Indo-Chinese","Hyderabadi Dum","Seafood & Egg","No preference"].map((l) => `<button type="button" class="dc-cl-chip" data-val="${l}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">E. MEAL TYPE</span>
            <div class="dc-cl-group" data-group="meal_preference" data-mode="single" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${[["starters","Starters"],["full_meal","Main course"],["snacks","Snacks"],["desserts","Desserts"],["no_preference","No preference"]].map(([v,l]) => `<button type="button" class="dc-cl-chip ${v==='no_preference'?'is-selected':''}" data-val="${v}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">F. TASTE PREFERENCE (MULTI-SELECT)</span>
            <div class="dc-cl-group" data-group="taste_preferences" data-mode="multi" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${["Spicy","Creamy","Tangy","Sweet","Savoury","Mild and comforting","Crispy","No preference"].map((l) => `<button type="button" class="dc-cl-chip" data-val="${l}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">G. ALLERGIES &amp; DIETARY RESTRICTIONS</span>
            <div class="dc-cl-group" data-group="allergies" data-mode="multi" style="display:flex;gap:0.4rem;flex-wrap:wrap;">
              ${["Dairy","Peanuts","Tree nuts","Gluten","Soy","No known allergies","Not sure"].map((l) => `<button type="button" class="dc-cl-chip" data-val="${l}" style="${chipStyle}">${l}</button>`).join("")}
            </div>
            <p style="font-size:0.72rem;color:#B8A897;margin:0.35rem 0 0;">Precautionary filter only — unknown allergen status is never treated as allergen-free.</p>
          </div>

          <div style="${secStyle}">
            <span class="mono" style="${lblStyle}">H. INGREDIENTS TO AVOID (OPTIONAL)</span>
            <input type="text" id="dcAvoidInput" placeholder="e.g., cashews, mushroom, garlic..." style="width:100%;background:#17100C;border:1px solid #59402B;color:#F5EBDD;padding:0.45rem 0.65rem;border-radius:8px;font-size:0.8rem;" />
          </div>

          <div id="dcChecklistErr" style="color:#f59e9b;font-size:0.78rem;margin-bottom:0.5rem;" hidden></div>
          <button type="submit" id="dcSubmitChecklistBtn" class="dc-dish-card__cta mono" style="width:100%;background:linear-gradient(135deg,#E9A33B,#C9823E);color:#17100C;font-weight:700;padding:0.65rem 1rem;border-radius:999px;border:none;font-size:0.82rem;">Find My Perfect Dishes →</button>
        </form>
      `;
      return box;
    }

    function DishCheckSuggestedQuestions() {
      const wrap = document.createElement("div");
      wrap.className = "dc-suggestions";
      wrap.innerHTML = `
        <div class="dc-suggestions__label mono">SUGGESTED QUESTIONS</div>
        <div class="dc-suggestions__list" id="dcSuggestionsList"></div>
      `;

      wrap.addEventListener("click", (e) => {
        const chip = e.target.closest("[data-question]");
        if (!chip || !refs.input) return;
        e.preventDefault();
        refs.input.value = chip.dataset.question || "";
        if (refs.form) {
          refs.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
        }
      });

      return wrap;
    }

    function DishCheckMessageComposer() {
      const form = document.createElement("form");
      form.className = "dc-composer";
      form.setAttribute("novalidate", "");
      form.innerHTML = `
        <div id="dcVoiceHelperNote" class="dc-voice-note" hidden></div>
        <div class="dc-composer__row">
          <button type="button" class="dc-voice-mic-btn" id="dcVoiceMicBtn" aria-label="Voice input" title="Speak">🎤</button>
          <button type="button" class="dc-voice-stop-btn mono" id="dcVoiceStopSpeakBtn" hidden>Stop</button>
          <textarea
            rows="1"
            class="dc-composer__input"
            id="dcComposerInput"
            placeholder="Ask about ingredients, spice level, reviews..."
            aria-label="Ask about ingredients, spice level, reviews"
          ></textarea>
          <button type="submit" class="dc-composer__send" id="dcSendBtn" aria-label="Send question">
            <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
              <path d="M3 10 L17 3 L13 17 L10 11 Z" stroke="currentColor" stroke-width="1.6" stroke-linejoin="round" />
            </svg>
          </button>
        </div>
        <p class="dc-composer__note" id="dcComposerNote">Powered by DishCheck RAG · Menu &amp; approved reviews</p>
      `;

      const textarea = form.querySelector("#dcComposerInput");
      if (textarea) {
        textarea.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
          }
        });
      }

      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (state.uiStatus === "loading") return;
        const input = refs.input;
        const question = input ? input.value.trim() : "";
        if (!question) {
          input?.focus();
          return;
        }

        if (!global.DishCheckAIService) {
          pulseFutureNotice("AI responses are unavailable right now.");
          return;
        }

        const hasHttpOrBase =
          Boolean(global.location?.protocol?.startsWith("http")) ||
          Boolean((global.DISHCHECK_AI_CONFIG?.baseUrl || global.DISHCHECK_API_CONFIG?.baseUrl || "").trim());

        const canQueryLive = Boolean(global.DISHCHECK_AI_CONFIG?.enabled) && hasHttpOrBase;

        if (!canQueryLive) {
          await global.DishCheckAIService.queryAssistant({
            restaurant: state.restaurant,
            dish: state.selectedDish,
            question,
            history: state.messages,
          });
          pulseFutureNotice("AI responses will be available once the DishCheck RAG backend is connected.");
          return;
        }

        state.lastQuestion = question;
        state.messages.push({ role: "user", content: question });
        if (input) input.value = "";
        state.uiStatus = "loading";
        setOrbState("thinking");
        window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "thinking", question } }));
        renderMessages({ forceScroll: true });

        const res = (state.smartDiningActive || /meal for right now|suggest.*meal|plan.*meal|\b(breakfast|lunch|afternoon|dinner|late[- ]night|snacks?)\b/i.test(question)) && global.DishCheckAIService?.sendSmartDiningMessage
          ? await global.DishCheckAIService.sendSmartDiningMessage({
              restaurant: state.restaurant,
              dish: state.selectedDish,
              question,
              channel: state.inputChannel || "text",
            })
          : await global.DishCheckAIService.queryAssistant({
              restaurant: state.restaurant,
              dish: state.selectedDish,
              question,
              history: state.messages,
            });

        setOrbState(state.isOpen ? "active" : "idle");
        if (res.status === "success" && res.answer) {
          state.uiStatus = "success";
          state.errorMessage = "";
          state.preferences = res.preferences || state.preferences || {};
          state.nextQuestion = res.next_question || null;
          refs.renderPrefPills?.(state.preferences);
          refs.renderQuickReplies?.(state.nextQuestion);
          state.messages.push({
            role: "assistant",
            content: res.answer,
            structured: res.structured || null,
            proposed_meal: res.proposed_meal || null,
            sources: res.sources || [],
            next_question: res.next_question || null,
          });
          if (res.cart && Array.isArray(res.cart.items) && res.intent === "confirm_meal") {
            global.__dishcheckCart?.syncFromAgentCart?.(res.cart.items);
          }
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "speaking", answer: res.answer, structured: res.structured || null, proposed_meal: res.proposed_meal || null } }));
        } else if (res.status === "empty") {
          state.uiStatus = "empty";
          state.errorMessage = res.notice || "";
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
        } else {
          state.uiStatus = "error";
          state.errorMessage = res.notice || "I'm having trouble retrieving the supporting dish information right now. Please try again in a moment.";
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
        }
        renderMessages({ scrollToNewAssistant: res.status === "success" });
      });

      return form;
    }

    function DishCheckChatPanel() {
      const panel = document.createElement("section");
      panel.className = "dc-panel";
      panel.id = "dcChatPanel";
      panel.setAttribute("role", "dialog");
      panel.setAttribute("aria-labelledby", "dcPanelTitle");
      panel.setAttribute("aria-hidden", "true");
      panel.hidden = true;

      const header = DishCheckChatHeader();

      const contextBar = document.createElement("div");
      contextBar.className = "dc-context";
      contextBar.innerHTML = `
        <div class="dc-context__row" style="display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;width:100%;">
          <strong class="dc-context__val" id="dcContextRestaurant"></strong>
          <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
            <button type="button" class="dc-dish-card__cta mono" id="dcSmartDiningToggle" style="font-size:0.68rem;padding:0.25rem 0.6rem;">Smart Dining Mode</button>
            <button type="button" class="dc-dish-card__cta mono" id="dcSmartSkipBtn" hidden style="font-size:0.68rem;padding:0.25rem 0.6rem;">Skip</button>
            <button type="button" class="dc-dish-card__cta mono" id="dcSmartResetBtn" hidden style="font-size:0.68rem;padding:0.25rem 0.6rem;">Restart</button>
          </div>
        </div>
        <div class="dc-context__dish" id="dcContextDishRow"></div>
        <div id="dcPrefBar" hidden style="display:flex;gap:0.4rem;flex-wrap:wrap;margin-top:0.45rem;"></div>
      `;

      contextBar.addEventListener("click", (e) => {
        if (e.target.closest("[data-clear-dish]")) {
          setSelectedDish(null);
        }
      });

      const body = document.createElement("div");
      body.className = "dc-panel__body";

      const welcome = DishCheckWelcome();
      const statusSlot = document.createElement("div");
      statusSlot.className = "dc-status-slot";
      statusSlot.id = "dcStatusSlot";
      statusSlot.hidden = true;

      const messagesList = document.createElement("div");
      messagesList.className = "dc-messages";
      messagesList.id = "dcMessages";
      messagesList.hidden = true;

      messagesList.addEventListener("click", async (e) => {
        const confirmBtn = e.target.closest("[data-meal-confirm]");
        if (confirmBtn) {
          if (state.restaurant?.orderingEnabled === false) {
            state.messages.push({
              role: "assistant",
              content: "Ordering is currently paused by the restaurant.",
            });
            renderMessages({ scrollToNewAssistant: true });
            return;
          }
          confirmBtn.disabled = true;
          confirmBtn.textContent = "Adding to Cart…";
          const res = await global.DishCheckAIService?.confirmProposedMeal?.({ restaurant: state.restaurant });
          if (res && res.status === "success" && res.added) {
            global.__dishcheckCart?.syncFromAgentCart?.(res.cart?.items || []);
            state.messages.push({
              role: "assistant",
              content: res.message || "Confirmed meal added to your cart! Click 'View Cart & Place Order' below to complete your order.",
              proposed_meal: null,
              show_checkout_cta: true,
            });
            renderMessages({ scrollToNewAssistant: true });
          } else {
            confirmBtn.disabled = false;
            confirmBtn.textContent = "Confirm and Add to Cart";
          }
          return;
        }
        if (e.target.closest("[data-open-checkout]")) {
          closePanel();
          global.__dishcheckCart?.openCart?.();
          return;
        }
        if (e.target.closest("[data-meal-modify]")) {
          if (refs.input) {
            refs.input.value = "Replace the starter with something cheaper";
            refs.input.focus();
          }
          return;
        }
        if (e.target.closest("[data-meal-alternatives]")) {
          if (refs.input && refs.form) {
            refs.input.value = "Show me another option";
            refs.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
          }
          return;
        }
        if (e.target.closest("[data-meal-cancel]")) {
          if (refs.input && refs.form) {
            refs.input.value = "Cancel this meal plan";
            refs.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
          }
          return;
        }
        const trigger = e.target.closest("[data-open-dish]");
        if (!trigger) return;
        const dishId = trigger.getAttribute("data-open-dish");
        if (!dishId) return;
        minimizePanel();
        window.dispatchEvent(new CustomEvent("dishcheck:open-dish", { detail: { dishId } }));
      });

      const suggestions = DishCheckSuggestedQuestions();

      body.appendChild(welcome);
      body.appendChild(messagesList);
      body.appendChild(statusSlot);
      body.appendChild(suggestions);

      const composer = DishCheckMessageComposer();

      function formatSpokenSummary(item) {
        if (!item) return "";
        const text = String(item.answer || item.content || "").trim();
        const pm = item.proposed_meal;
        if (pm && Array.isArray(pm.items) && pm.items.length) {
          const names = Array.from(new Set(pm.items.map((it) => it.dish_name).filter(Boolean)));
          const firstLine = text.split(/\r?\n/)[0]?.replace(/:$/, "").trim() || "Here are my meal suggestions";
          return `${firstLine}: ${names.join(", ")}.`;
        }
        const st = item.structured;
        if (st && Array.isArray(st.dishes) && st.dishes.length) {
          const names = st.dishes.map((d) => d.name).filter(Boolean).slice(0, 5);
          const heading = st.heading ? `${st.heading}: ` : "";
          return `${heading}${names.join(", ")}.`;
        }
        const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
        const bulletDishes = lines
          .filter((l) => l.startsWith("- "))
          .map((l) => l.replace(/^-\s*(?:[^:]+:\s*)?/, "").replace(/\s*\([^)]*\).*$/, "").trim())
          .filter(Boolean);
        if (bulletDishes.length) {
          const head = lines[0]?.replace(/:$/, "").trim() || "Suggested dishes";
          return `${head}: ${Array.from(new Set(bulletDishes)).join(", ")}.`;
        }
        return text;
      }

      messagesList.addEventListener("click", (e) => {
        const speakBtn = e.target.closest("[data-speak-idx]");
        if (!speakBtn) return;
        const idx = Number(speakBtn.getAttribute("data-speak-idx"));
        const msg = Number.isInteger(idx) ? state.messages[idx] : null;
        if (!msg?.content) return;
        if (speakBtn.classList.contains("is-speaking")) {
          refs.voiceCtrl?.stopSpeaking?.();
          speakBtn.classList.remove("is-speaking");
          speakBtn.textContent = "🔊 Listen";
          return;
        }
        messagesList.querySelectorAll(".dc-msg__speak-btn.is-speaking").forEach((b) => {
          b.classList.remove("is-speaking");
          b.textContent = "🔊 Listen";
        });
        const started = refs.voiceCtrl?.speak?.(formatSpokenSummary(msg), { force: true });
        if (started) {
          speakBtn.classList.add("is-speaking");
          speakBtn.textContent = "⏹ Stop";
        }
      });

      panel.appendChild(header);
      panel.appendChild(contextBar);
      panel.appendChild(body);
      panel.appendChild(composer);

      refs.welcome = welcome;

      refs.contextRestaurant = contextBar.querySelector("#dcContextRestaurant");
      refs.contextDishRow = contextBar.querySelector("#dcContextDishRow");
      refs.suggestionsList = suggestions.querySelector("#dcSuggestionsList");
      refs.statusSlot = statusSlot;
      refs.messagesList = messagesList;
      refs.input = composer.querySelector("#dcComposerInput");
      refs.note = composer.querySelector("#dcComposerNote");
      refs.form = composer;
      refs.body = body;

      const micBtn = composer.querySelector("#dcVoiceMicBtn");
      const stopSpeakBtn = composer.querySelector("#dcVoiceStopSpeakBtn");
      const voiceNoteEl = composer.querySelector("#dcVoiceHelperNote");
      const muteBtn = header.querySelector("#dcMuteBtn");

      const showVoiceNote = (msg) => {
        if (!voiceNoteEl) return;
        if (msg) {
          voiceNoteEl.textContent = msg;
          voiceNoteEl.hidden = false;
        } else {
          voiceNoteEl.textContent = "";
          voiceNoteEl.hidden = true;
        }
      };

      const voiceCtrl = global.DishCheckVoiceAssistant?.createPanelVoiceController?.({
        onTranscript: (text) => {
          const nav = global.DishCheckVoiceAssistant?.executeVoiceNavigation?.(text);
          if (nav?.handled) {
            state.messages.push({ role: "user", content: text });
            state.messages.push({ role: "assistant", content: nav.message });
            renderMessages({ scrollToNewAssistant: true });
            voiceCtrl?.speak?.(nav.message);
            return;
          }
          if (refs.input) refs.input.value = text;
          state.inputChannel = "voice";
          state.voiceReplyPending = true;
          refs.form?.dispatchEvent(new Event("submit", { cancelable: true }));
        },
        onStatusChange: (status) => {
          if (micBtn) {
            micBtn.classList.toggle("is-listening", status === "listening");
          }
          if (status === "listening") {
            const t = (k, fb) => global.DishCheckI18n?.t?.(k, fb) || fb;
            showVoiceNote(t("voice.listening", "Listening..."));
          } else if (status === "idle" && voiceCtrl?.isSupported) {
            showVoiceNote("");
          }
        },
        onSpeakChange: (isSpeaking) => {
          if (stopSpeakBtn) stopSpeakBtn.hidden = !isSpeaking;
          if (!isSpeaking) {
            messagesList.querySelectorAll(".dc-msg__speak-btn.is-speaking").forEach((b) => {
              b.classList.remove("is-speaking");
              b.textContent = "🔊 Listen";
            });
          }
        },
        onNote: (msg) => showVoiceNote(msg),
      });

      if (voiceCtrl) {
        refs.voiceCtrl = voiceCtrl;
        if (muteBtn) {
          const mutedNow = Boolean(voiceCtrl.isMuted?.());
          muteBtn.textContent = mutedNow ? "🔇" : "🔊";
          muteBtn.setAttribute("aria-pressed", String(mutedNow));
        }
        if (!voiceCtrl.isSupported && micBtn) {
          const t = (k, fb) => global.DishCheckI18n?.t?.(k, fb) || fb;
          micBtn.classList.add("is-unsupported");
          micBtn.setAttribute("aria-disabled", "true");
          showVoiceNote(t("voice.unsupported", "Voice input isn't supported in this browser — type your question anytime."));
        }
        micBtn?.addEventListener("click", () => {
          if (!voiceCtrl.isSupported) {
            const t = (k, fb) => global.DishCheckI18n?.t?.(k, fb) || fb;
            showVoiceNote(t("voice.unsupported", "Voice input isn't supported in this browser — type your question anytime."));
            return;
          }
          if (voiceCtrl.isListening) {
            voiceCtrl.stopMic();
          } else {
            voiceCtrl.startMic();
          }
        });
        stopSpeakBtn?.addEventListener("click", () => {
          voiceCtrl.stopSpeaking();
        });
        muteBtn?.addEventListener("click", () => {
          const nextMuted = !Boolean(voiceCtrl.isMuted?.());
          voiceCtrl.setMuted(nextMuted);
          muteBtn.textContent = nextMuted ? "🔇" : "🔊";
          muteBtn.setAttribute("aria-pressed", String(nextMuted));
        });
      }

      window.addEventListener("dishcheck:ai-state", (e) => {
        if (e.detail?.fromTTS) return;
        if (e.detail?.status === "speaking" && e.detail?.answer) {
          const shouldSpeak = state.voiceReplyPending || !Boolean(voiceCtrl?.isMuted?.());
          state.voiceReplyPending = false;
          if (shouldSpeak) {
            voiceCtrl?.speak?.(formatSpokenSummary(e.detail));
          }
        }
      });

      const toggleChecklistBtn = welcome.querySelector("#dcToggleChecklistBtn");
      const checklistFormEl = welcome.querySelector("#dcChecklistForm");
      toggleChecklistBtn?.addEventListener("click", () => {
        if (!checklistFormEl) return;
        checklistFormEl.hidden = !checklistFormEl.hidden;
        if (!checklistFormEl.hidden) {
          checklistFormEl.scrollIntoView({ behavior: "smooth", block: "nearest" });
        }
      });

      const quickActions = welcome.querySelector("#dcQuickActions");
      const quickPrompts = {
        time_meal: "Suggest a meal for right now",
        veg: "Show me vegetarian dishes on this menu",
        mild: "What are the mildest dishes for spice-sensitive guests?",
        ingredients: "Tell me about the key ingredients and allergens in your signature dishes.",
        recommend: "Recommend your best dishes for me",
      };
      quickActions?.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-qa]");
        if (!btn) return;
        const action = btn.getAttribute("data-qa");
        if (action === "explore_menu") {
          header.querySelector("#dcCloseBtn")?.click();
          document.getElementById("menu")?.scrollIntoView({ behavior: "smooth", block: "start" });
          return;
        }
        if (action === "view_cart") {
          header.querySelector("#dcCloseBtn")?.click();
          const cartBtn = document.getElementById("openCartBtn") || document.querySelector("[data-open-cart]");
          if (cartBtn) cartBtn.click();
          else global.__dishcheckCart?.openCart?.();
          return;
        }
        if (action === "recommend") {
          const checklistCard = welcome.querySelector("#dcChecklistCard");
          if (checklistCard && !checklistCard.hidden) {
            checklistCard.scrollIntoView({ behavior: "smooth", block: "nearest" });
            return;
          }
        }
        const promptText = quickPrompts[action];
        if (promptText && refs.input) {
          state.inputChannel = "text";
          state.voiceReplyPending = false;
          refs.input.value = promptText;
          refs.form?.dispatchEvent(new Event("submit", { cancelable: true }));
        }
      });

      window.addEventListener("dishcheck:language-changed", () => {
        const t = (k, fb) => global.DishCheckI18n?.t?.(k, fb) || fb;
        if (refs.input) refs.input.setAttribute("placeholder", t("ai.inputPlaceholder", "Ask about ingredients, spice level, reviews..."));
        const titleEl = header.querySelector("#dcPanelTitle");
        if (titleEl) titleEl.textContent = t("ai.title", "BUNTY");
        const subEl = header.querySelector(".dc-panel__subtitle");
        if (subEl) subEl.textContent = t("ai.subtitle", "Your AI Dining Buddy");
        const readyEl = header.querySelector("#dcStatusReadyText");
        if (readyEl) readyEl.textContent = t("ai.statusReady", "Your AI Dining Buddy · Online");
        const welcomeP = welcome.querySelector("#dcWelcomeText") || welcome.querySelector(".dc-msg--assistant p");
        if (welcomeP) welcomeP.textContent = t("ai.welcome", welcomeP.textContent);
        const submitBtn = welcome.querySelector("#dcSubmitChecklistBtn");
        if (submitBtn) submitBtn.textContent = t("ai.findMeals", "Find My Perfect Dishes →");
        if (stopSpeakBtn) stopSpeakBtn.textContent = t("voice.stopSpeaking", "Stop");
        const qaFallback = {
          explore_menu: "Explore Menu",
          veg: "Find Vegetarian Food",
          mild: "Find Mild Dishes",
          ingredients: "Ask About Ingredients",
          recommend: "Get Recommendations",
          view_cart: "View My Cart",
        };
        const qaKeyMap = {
          explore_menu: "ai.quick.exploreMenu",
          veg: "ai.quick.vegFood",
          mild: "ai.quick.mildDishes",
          ingredients: "ai.quick.ingredients",
          recommend: "ai.quick.recommendations",
          view_cart: "ai.quick.viewCart",
        };
        welcome.querySelectorAll("[data-qa]").forEach((el) => {
          const k = el.getAttribute("data-qa");
          if (k && qaKeyMap[k]) el.textContent = t(qaKeyMap[k], qaFallback[k]);
        });
        if (voiceCtrl && !voiceCtrl.isSupported) {
          showVoiceNote(t("voice.unsupported", "Voice input isn't supported in this browser — type your question anytime."));
        }
      });

      return panel;
    }

    /* ----------------------------------------------------------------------
       Rendering & State Transitions
       ---------------------------------------------------------------------- */
    function renderContext() {
      if (refs.contextRestaurant) {
        refs.contextRestaurant.textContent = state.restaurant?.name || "Restaurant Menu";
      }

      if (refs.contextDishRow) {
        if (state.selectedDish) {
          refs.contextDishRow.innerHTML = `
            <span class="dc-context__dish-pill">
              <span>You're asking about <strong>${escapeHtml(state.selectedDish.name)}</strong>.</span>
              <button type="button" class="dc-context__clear" data-clear-dish aria-label="Clear selected dish">✕</button>
            </span>
          `;
        } else {
          refs.contextDishRow.innerHTML = "";
        }
      }

      if (refs.welcome) {
        const bodyP = refs.welcome.querySelector(".dc-welcome__body");
        if (bodyP) {
          bodyP.textContent = state.selectedDish
            ? "Curious about this dish? Ask me about its ingredients, spice level, preparation or customer reviews."
            : "Have questions about the dishes on this menu? I'm here to help you explore what's on your plate.";
        }
      }

      if (refs.suggestionsList) {
        const questions = getSuggestedQuestions(state.selectedDish);
        refs.suggestionsList.innerHTML = questions
          .map(
            (q) =>
              `<button type="button" class="dc-suggestion-chip" data-question="${escapeHtml(q)}">${escapeHtml(q)}</button>`
          )
          .join("");
      }
    }

    function isNearBottom(el, threshold = 72) {
      if (!el) return true;
      return el.scrollHeight - el.scrollTop - el.clientHeight <= threshold;
    }

    function renderDishFeedbackBlock(fb, dishName) {
      if (!fb) return "";
      const ratingPart = fb.average_rating !== null && fb.average_rating !== undefined
        ? `<div class="dc-fb__stats"><span><strong>Rating:</strong> ${escapeHtml(String(fb.average_rating))}/5</span><span><strong>Based on:</strong> ${escapeHtml(String(fb.review_count))} verified review${fb.review_count === 1 ? "" : "s"}</span></div>`
        : fb.review_count > 0
          ? `<div class="dc-fb__stats"><span><strong>Based on:</strong> ${escapeHtml(String(fb.review_count))} verified review${fb.review_count === 1 ? "" : "s"}</span></div>`
          : "";

      if (fb.review_count === 0 || fb.status_message) {
        const msg = fb.status_message || "No verified customer reviews are available for this dish yet.";
        const excerptsEmpty = Array.isArray(fb.excerpts) && fb.excerpts.length
          ? `<div class="dc-fb__group"><p class="dc-fb__subhead">Customer review excerpts</p><ul class="dc-fb__quotes">${fb.excerpts.map((ex) => `<li>"${escapeHtml(ex.text)}"</li>`).join("")}</ul></div>`
          : "";
        return `
          <div class="dc-ai-section dc-fb">
            <h5 class="dc-ai-subhead">Customer feedback${dishName ? ` – ${escapeHtml(dishName)}` : ""}</h5>
            ${ratingPart}
            <p class="dc-ai-muted">${escapeHtml(msg)}</p>
            ${excerptsEmpty}
          </div>
        `;
      }

      const likedHtml = Array.isArray(fb.liked) && fb.liked.length
        ? `<div class="dc-fb__group"><p class="dc-fb__subhead">What customers liked</p><ul class="dc-ai-list">${fb.liked.map((p) => `<li>${escapeHtml(p)}</li>`).join("")}</ul></div>`
        : "";
      const dislikedHtml = Array.isArray(fb.disliked) && fb.disliked.length
        ? `<div class="dc-fb__group"><p class="dc-fb__subhead">What customers disliked</p><ul class="dc-ai-list">${fb.disliked.map((p) => `<li>${escapeHtml(p)}</li>`).join("")}</ul></div>`
        : "";
      const excerptsHtml = Array.isArray(fb.excerpts) && fb.excerpts.length
        ? `<div class="dc-fb__group"><p class="dc-fb__subhead">Customer review excerpts</p><ul class="dc-fb__quotes">${fb.excerpts.map((ex) => `<li>"${escapeHtml(ex.text)}"${ex.rating ? ` <span class="dc-fb__r">(${escapeHtml(String(ex.rating))}/5)</span>` : ""}</li>`).join("")}</ul></div>`
        : "";

      return `
        <div class="dc-ai-section dc-fb">
          <h5 class="dc-ai-subhead">Customer feedback${dishName ? ` – ${escapeHtml(dishName)}` : ""}</h5>
          ${ratingPart}
          ${likedHtml}
          ${dislikedHtml}
          ${excerptsHtml}
        </div>
      `;
    }

    function renderStructuredAnswer(structured, fallbackText) {
      if (!structured || !structured.layout) {
        return `<p class="dc-ai-summary">${escapeHtml(fallbackText)}</p>`;
      }

      if (structured.layout === "insufficient") {
        return `<p class="dc-ai-summary">${escapeHtml(structured.summary || fallbackText)}</p>`;
      }

      const dishes = Array.isArray(structured.dishes) ? structured.dishes : [];
      const isSingle = structured.layout === "single_dish" && dishes.length === 1;
      const dishLookup = new Map(((state.restaurant && state.restaurant.dishes) || []).map((x) => [x.id, x]));

      const dishesHtml = dishes
        .map((d) => {
          const fallbackDish = dishLookup.get(d.id);
          const rawImg = d.image_url || (fallbackDish && fallbackDish.image) || "";
          const imgUrl = rawImg
            ? (rawImg.startsWith("/") || rawImg.startsWith("http") ? rawImg : `/${rawImg}`)
            : "/public/images/ui/dish-fallback.webp";
          const ingRow = isSingle && Array.isArray(d.ingredients) && d.ingredients.length
            ? `<li><strong>Ingredients:</strong> ${escapeHtml(d.ingredients.join(", "))}</li>`
            : "";
          const availNote = d.available === false ? `<li><strong>Availability:</strong> Currently sold out</li>` : "";
          const fbHtml = d.feedback ? renderDishFeedbackBlock(d.feedback, isSingle ? "" : d.name) : "";
          const thumbHtml = `<button type="button" class="dc-dish-card__thumb" data-open-dish="${escapeHtml(d.id)}" aria-label="View ${escapeHtml(d.name)}"><img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(d.name)}" loading="lazy" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" /></button>`;

          return `
            <article class="dc-dish-card">
              <div class="dc-dish-card__top">
                ${thumbHtml}
                <div class="dc-dish-card__info">
                  <div class="dc-dish-card__head">
                    <button type="button" class="dc-dish-card__title" data-open-dish="${escapeHtml(d.id)}">${escapeHtml(d.name)}</button>
                    <span class="dc-dish-card__price mono">${escapeHtml(d.price_text)}</span>
                  </div>
                  <div class="dc-dish-card__meta mono">
                    <span>${escapeHtml(d.diet_label)}</span>
                    ${d.spice_level ? `<span>· ${escapeHtml(d.spice_level)}</span>` : ""}
                  </div>
                  ${d.recommendation_reason ? `<p class="dc-dish-card__desc" style="color:#E9A33B;">${escapeHtml(d.recommendation_reason)}</p>` : ""}
                  ${d.description ? `<p class="dc-dish-card__desc">${escapeHtml(d.description)}</p>` : ""}
                  <div style="display:flex;gap:0.45rem;flex-wrap:wrap;margin-top:0.35rem;">
                    <button type="button" class="dc-dish-card__cta mono" data-open-dish="${escapeHtml(d.id)}">View Dish →</button>
                    <button type="button" class="dc-dish-card__cta mono" data-ask-dish="${escapeHtml(d.id)}" data-ask-name="${escapeHtml(d.name)}">Ask About Dish</button>
                    ${d.available !== false ? `<button type="button" class="dc-dish-card__cta mono" data-add-dish="${escapeHtml(d.id)}">+ Add to Order</button>` : ""}
                  </div>
                </div>
              </div>
              ${(isSingle && (ingRow || availNote)) ? `<ul class="dc-ai-list dc-ai-list--inset">${ingRow}${availNote}</ul>` : ""}
              ${fbHtml}
            </article>
          `;
        })
        .join("");

      const summaryHtml = (structured.summary || "")
        .split(/\n\n+/)
        .filter(Boolean)
        .map((para) => `<p class="dc-ai-summary" style="margin:0 0 0.45rem;">${escapeHtml(para)}</p>`)
        .join("");
      const totalMatches = Number(structured.total_matches || dishes.length || 0);
      const viewMoreLabel = totalMatches > dishes.length
        ? `View More Dishes (All ${totalMatches} Matches) →`
        : "View More Dishes →";
      const viewMoreBtnHtml =
        dishes.length > 0
          ? `<button type="button" class="dc-dish-card__cta mono" data-view-more="1" style="margin-top:0.65rem;background:rgba(233,163,59,0.16);border:1px solid #E9A33B;color:#E9A33B;padding:0.45rem 0.9rem;border-radius:999px;cursor:pointer;">${escapeHtml(viewMoreLabel)}</button>`
          : "";

      return `
        <div class="dc-ai-structured">
          ${structured.heading ? `<h4 class="dc-ai-heading">${escapeHtml(structured.heading)}</h4>` : ""}
          ${summaryHtml}
          ${dishes.length ? `<div class="dc-dish-cards ${isSingle ? "dc-dish-cards--single" : ""}">${dishesHtml}</div>` : ""}
          ${viewMoreBtnHtml}
        </div>
      `;
    }

    function renderProposedMealCard(plan) {
      if (!plan || !Array.isArray(plan.items) || !plan.items.length) return "";
      const cur = escapeHtml(plan.currency_symbol || "₹");
      const rowsHtml = plan.items
        .map((it) => {
          const img = it.image_url || "/public/images/ui/dish-fallback.webp";
          const vegBadge = it.is_veg ? "Veg" : "Non-Veg";
          return `
            <div style="display:flex;gap:0.65rem;align-items:flex-start;padding:0.55rem 0;border-bottom:1px solid rgba(201,130,62,0.2);">
              <img src="${escapeHtml(img)}" alt="${escapeHtml(it.dish_name)}" width="54" height="54" style="border-radius:8px;object-fit:cover;flex-shrink:0;" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" />
              <div style="flex:1;min-width:0;">
                <div style="display:flex;justify-content:space-between;gap:0.5rem;align-items:baseline;">
                  <strong style="color:#F5EBDD;font-size:0.86rem;">${escapeHtml(it.slot_label)}: ${escapeHtml(it.dish_name)}${it.quantity > 1 ? ` ×${it.quantity}` : ""}</strong>
                  <span class="mono" style="color:#E9A33B;font-size:0.82rem;">${cur}${Number(it.line_total).toFixed(2)}</span>
                </div>
                <div class="mono" style="font-size:0.7rem;color:#B8A897;margin:0.15rem 0;">${vegBadge} · ${escapeHtml(it.spice_level || "")} · ${escapeHtml(it.portion_note || "")}</div>
                ${it.short_desc ? `<p style="margin:0.15rem 0 0;font-size:0.76rem;color:#D6C7B5;">${escapeHtml(it.short_desc)}</p>` : ""}
                <div style="font-size:0.72rem;color:#B8A897;margin-top:0.15rem;">${escapeHtml(it.review_summary || "")}</div>
              </div>
            </div>
          `;
        })
        .join("");

      const disclosuresHtml =
        Array.isArray(plan.safety_disclosures) && plan.safety_disclosures.length
          ? `<div style="margin-top:0.5rem;padding:0.45rem 0.6rem;border-radius:8px;background:rgba(233,163,59,0.1);border:1px solid rgba(233,163,59,0.35);font-size:0.74rem;color:#F5EBDD;">${plan.safety_disclosures.map((d) => escapeHtml(d)).join(" ")}</div>`
          : "";

      const remainingHtml =
        plan.budget_remaining !== null && plan.budget_remaining !== undefined
          ? `<span class="mono" style="color:#B8A897;font-size:0.74rem;">Budget remaining: ${cur}${Number(plan.budget_remaining).toFixed(2)}</span>`
          : "";

      return `
        <div class="dc-meal-proposal" style="margin-top:0.65rem;background:#21150F;border:1px solid #59402B;border-radius:12px;padding:0.85rem;">
          <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.45rem;">
            <span class="mono" style="font-size:0.68rem;letter-spacing:0.08em;color:#E9A33B;">${escapeHtml(String((plan.constraints && plan.constraints.meal_type ? plan.constraints.meal_type.replace(/_/g, " ").toUpperCase() + " SUGGESTIONS" : "PROPOSED MEAL")))} · ${escapeHtml(String(plan.people || 1))} GUEST(S)</span>
            ${remainingHtml}
          </div>
          ${rowsHtml}
          <div style="display:flex;justify-content:space-between;align-items:center;margin-top:0.6rem;font-size:0.82rem;color:#F5EBDD;">
            <span>Subtotal ${cur}${Number(plan.subtotal).toFixed(2)} + Taxes &amp; Charges ${cur}${(Number(plan.tax_amount) + Number(plan.packaging_fee)).toFixed(2)}</span>
            <strong class="mono" style="color:#E9A33B;font-size:0.92rem;">Total: ${cur}${Number(plan.total_amount).toFixed(2)}</strong>
          </div>
          ${disclosuresHtml}
          <div style="display:flex;flex-wrap:wrap;gap:0.45rem;margin-top:0.75rem;">
            <button type="button" class="dc-dish-card__cta mono" data-meal-confirm="1" style="background:linear-gradient(135deg,#E9A33B,#C9823E);color:#17100C;font-weight:700;border:none;border-radius:999px;padding:0.45rem 0.9rem;font-size:0.74rem;cursor:pointer;">Confirm and Add to Cart</button>
            <button type="button" class="dc-dish-card__cta mono" data-meal-modify="1" style="border-radius:999px;padding:0.45rem 0.8rem;font-size:0.74rem;cursor:pointer;">Modify My Meal</button>
            <button type="button" class="dc-dish-card__cta mono" data-meal-alternatives="1" style="border-radius:999px;padding:0.45rem 0.8rem;font-size:0.74rem;cursor:pointer;">Find Alternatives</button>
            <button type="button" class="dc-dish-card__cta mono" data-meal-cancel="1" style="border-radius:999px;padding:0.45rem 0.8rem;font-size:0.74rem;cursor:pointer;">Cancel</button>
          </div>
        </div>
      `;
    }

    function renderMessages(scrollOpts = {}) {
      if (!refs.statusSlot || !refs.messagesList) return;

      const bodyEl = refs.body;
      const prevScrollTop = bodyEl ? bodyEl.scrollTop : 0;
      const wasNearBottom = isNearBottom(bodyEl);

      if (state.uiStatus === "loading") {
        refs.statusSlot.hidden = false;
        refs.statusSlot.innerHTML = `<div class="dc-state dc-state--loading">Checking verified menu &amp; reviews…</div>`;
      } else if (state.uiStatus === "error") {
        refs.statusSlot.hidden = false;
        refs.statusSlot.innerHTML = `<div class="dc-state dc-state--error" style="display:flex;align-items:center;justify-content:space-between;gap:0.5rem;flex-wrap:wrap;"><span>${escapeHtml(state.errorMessage || "I'm having trouble retrieving the supporting dish information right now. Please try again in a moment.")}</span><button type="button" id="dcRetryBtn" class="dc-dish-card__cta mono" style="padding:0.25rem 0.65rem;border-radius:999px;">Retry</button></div>`;
      } else if (state.uiStatus === "empty") {
        refs.statusSlot.hidden = false;
        refs.statusSlot.innerHTML = `<div class="dc-state">No response available for this dish yet.</div>`;
      } else {
        refs.statusSlot.hidden = true;
        refs.statusSlot.innerHTML = "";
      }

      if (!state.messages.length) {
        refs.messagesList.hidden = true;
        refs.messagesList.innerHTML = "";
        return;
      }

      refs.messagesList.hidden = false;
      refs.messagesList.innerHTML = state.messages
        .map((m, idx) => {
          const sourcesHtml =
            Array.isArray(m.sources) && m.sources.length
              ? `<div class="dc-msg__sources"><span class="dc-msg__sources-label mono">Sources</span><ul class="dc-msg__sources-list">${m.sources.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ul></div>`
              : "";
          const bodyHtml =
            m.role === "assistant"
              ? renderStructuredAnswer(m.structured, m.content)
              : `<p>${escapeHtml(m.content)}</p>`;
          const mealHtml = m.role === "assistant" && m.proposed_meal && Array.isArray(m.proposed_meal.items) && m.proposed_meal.items.length
            ? renderProposedMealCard(m.proposed_meal)
            : "";
          const speakActionHtml = m.role === "assistant" && m.content
            ? `<div class="dc-msg__actions">
                <button type="button" class="dc-msg__speak-btn mono" data-speak-idx="${idx}" aria-label="Listen to waiter">🔊 Listen</button>
                ${m.show_checkout_cta ? `<button type="button" class="dc-dish-card__cta mono" data-open-checkout="1" style="background:linear-gradient(135deg,#E9A33B,#C9823E);color:#17100C;font-weight:700;border:none;border-radius:999px;padding:0.28rem 0.75rem;font-size:0.7rem;cursor:pointer;">🛒 View Cart &amp; Place Order →</button>` : ""}
              </div>`
            : "";
          return `
            <div class="dc-msg dc-msg--${escapeHtml(m.role)}">
              ${bodyHtml}
              ${mealHtml}
              ${speakActionHtml}
              ${sourcesHtml}
            </div>
          `;
        })
        .join("");

      if (bodyEl) {
        if (scrollOpts.scrollToNewAssistant) {
          requestAnimationFrame(() => {
            const assistantEls = refs.messagesList.querySelectorAll(".dc-msg--assistant");
            const lastAssistant = assistantEls[assistantEls.length - 1];
            if (lastAssistant) {
              bodyEl.scrollTop = Math.max(0, lastAssistant.offsetTop - 12);
            }
          });
        } else if (scrollOpts.forceScroll || (scrollOpts.followIfNearBottom && wasNearBottom)) {
          bodyEl.scrollTop = bodyEl.scrollHeight;
        } else {
          bodyEl.scrollTop = prevScrollTop;
        }
      }
    }

    function pulseFutureNotice(msg) {
      if (!refs.note) return;
      refs.note.textContent = msg || "AI responses will be available in a future update.";
      refs.note.classList.remove("is-highlighted");
      void refs.note.offsetWidth;
      refs.note.classList.add("is-highlighted");
    }

    function showInvitation() {
      if (state.invitationDismissed || state.isOpen || !refs.invite) return;
      state.invitationVisible = true;
      refs.invite.hidden = false;
      requestAnimationFrame(() => {
        refs.invite.classList.add("is-visible");
      });
    }

    function dismissInvitation() {
      state.invitationDismissed = true;
      state.invitationVisible = false;
      clearTimeout(inviteTimer);
      if (!refs.invite) return;
      refs.invite.classList.remove("is-visible");
      setTimeout(() => {
        if (!state.invitationVisible && refs.invite) refs.invite.hidden = true;
      }, 280);
    }

    function openPanel() {
      if (!refs.panel) return;
      dismissInvitation();
      state.isOpen = true;
      state.isMinimized = false;
      setOrbState("active");
      window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "open" } }));

      if (refs.orb) {
        refs.orb.setAttribute("aria-expanded", "true");
        refs.orb.setAttribute("aria-label", "Close DishCheck AI assistant");
        const badge = refs.orb.querySelector(".dc-orb__badge");
        if (badge) badge.hidden = true;
      }

      if (refs.backdrop) {
        refs.backdrop.hidden = false;
        requestAnimationFrame(() => refs.backdrop.classList.add("is-open"));
      }
      refs.panel.hidden = false;
      refs.panel.setAttribute("aria-hidden", "false");
      requestAnimationFrame(() => {
        refs.panel.classList.add("is-open");
      });

      renderContext();
      renderMessages();
      if (refs.input) {
        setTimeout(() => refs.input.focus(), 160);
      }
    }

    function minimizePanel() {
      if (!refs.panel) return;
      state.isOpen = false;
      state.isMinimized = true;
      setOrbState("idle");
      window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "closed" } }));

      if (refs.orb) {
        refs.orb.setAttribute("aria-expanded", "false");
        refs.orb.setAttribute("aria-label", "Reopen DishCheck AI assistant");
        const badge = refs.orb.querySelector(".dc-orb__badge");
        if (badge) badge.hidden = false;
      }

      if (refs.backdrop) {
        refs.backdrop.classList.remove("is-open");
        setTimeout(() => {
          if (!state.isOpen && refs.backdrop) refs.backdrop.hidden = true;
        }, prefersReducedMotion ? 0 : 280);
      }
      refs.panel.classList.remove("is-open");
      refs.panel.setAttribute("aria-hidden", "true");
      setTimeout(() => {
        if (!state.isOpen && refs.panel) refs.panel.hidden = true;
      }, prefersReducedMotion ? 0 : 320);
    }

    function closePanel() {
      if (!refs.panel) return;
      state.isOpen = false;
      state.isMinimized = false;
      setOrbState("closed");
      window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "closed" } }));

      if (refs.orb) {
        refs.orb.setAttribute("aria-expanded", "false");
        refs.orb.setAttribute("aria-label", "Open DishCheck AI assistant");
        const badge = refs.orb.querySelector(".dc-orb__badge");
        if (badge) badge.hidden = true;
      }

      if (refs.backdrop) {
        refs.backdrop.classList.remove("is-open");
        setTimeout(() => {
          if (!state.isOpen && refs.backdrop) refs.backdrop.hidden = true;
        }, prefersReducedMotion ? 0 : 280);
      }
      refs.panel.classList.remove("is-open");
      refs.panel.setAttribute("aria-hidden", "true");
      setTimeout(() => {
        if (!state.isOpen && refs.panel) refs.panel.hidden = true;
        if (!state.isOpen) setOrbState("idle");
      }, prefersReducedMotion ? 0 : 320);
    }

    function setSelectedDish(dish) {
      state.selectedDish = dish || null;
      renderContext();
    }

    function mount(restaurant) {
      if (refs.root) return;
      state.restaurant = restaurant || null;

      const root = document.createElement("div");
      root.className = "dc-ai-root";
      root.id = "dishcheckAiRoot";
      root.setAttribute("data-lenis-prevent", "");

      const backdrop = document.createElement("div");
      backdrop.className = "dc-backdrop";
      backdrop.id = "dcChatBackdrop";
      backdrop.hidden = true;
      backdrop.addEventListener("click", closePanel);

      const panel = DishCheckChatPanel();

      root.appendChild(backdrop);
      root.appendChild(panel);
      document.body.appendChild(root);

      refs.root = root;
      refs.backdrop = backdrop;
      refs.panel = panel;
      refs.invite = null;
      refs.orb = null;

      renderContext();
      renderMessages();

      const smartToggleBtn = panel.querySelector("#dcSmartDiningToggle");
      const smartSkipBtn = panel.querySelector("#dcSmartSkipBtn");
      const smartResetBtn = panel.querySelector("#dcSmartResetBtn");

      const prefBar = panel.querySelector("#dcPrefBar");
      const startSmartBtn = panel.querySelector("#dcStartSmartBtn");
      const directQaBtn = panel.querySelector("#dcDirectQaBtn");

      const renderPrefPills = (prefs) => {
        if (!prefBar) return;
        const p = prefs || state.preferences || {};
        const pills = [];
        if (p.dietary_preference === "vegetarian" || p.is_veg === true) pills.push("STRICT VEG");
        else if (p.dietary_preference === "non_vegetarian" || p.is_veg === false) pills.push("NON-VEG");
        if (p.spice_max) pills.push(`SPICE: ${String(p.spice_max).toUpperCase()}`);
        if (p.budget_max != null) pills.push(`UNDER ₹${p.budget_max}`);
        if (p.meal_type) pills.push(String(p.meal_type).toUpperCase());
        if (Array.isArray(p.avoid_ingredients) && p.avoid_ingredients.length) {
          pills.push(`NO ${p.avoid_ingredients.join(", ").toUpperCase()}`);
        }
        prefBar.hidden = !pills.length;
        prefBar.innerHTML = pills
          .map((lbl) => `<span class="mono" style="font-size:0.65rem;padding:0.2rem 0.55rem;border-radius:999px;background:rgba(233,163,59,0.16);border:1px solid rgba(233,163,59,0.45);color:#E9A33B;">${escapeHtml(lbl)}</span>`)
          .join("");
      };

      const renderQuickReplies = (nextQ) => {
        const list = panel.querySelector("#dcSuggestionsList");
        if (!list) return;
        if (state.smartDiningActive && nextQ && Array.isArray(nextQ.quick_replies) && nextQ.quick_replies.length) {
          list.innerHTML = nextQ.quick_replies
            .map((qr) => `<button type="button" class="dc-suggestion-chip" data-question="${escapeHtml(qr)}">${escapeHtml(qr)}</button>`)
            .join("");
        }
      };

      refs.renderPrefPills = renderPrefPills;
      refs.renderQuickReplies = renderQuickReplies;

      const pushSmartReply = (res) => {
        if (!res || res.status !== "success" || !res.answer) return;
        state.uiStatus = "success";
        state.errorMessage = "";
        state.preferences = res.preferences || state.preferences || {};
        state.nextQuestion = res.next_question || null;
        renderPrefPills(state.preferences);
        renderQuickReplies(state.nextQuestion);
        state.messages.push({
          role: "assistant",
          content: res.answer,
          structured: res.structured || null,
          sources: res.sources || [],
          next_question: res.next_question || null,
        });
        window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "speaking", answer: res.answer } }));
        renderMessages({ scrollToNewAssistant: true });
      };

      // Wire interactive checklist chips, validation, submission & Edit Preferences
      const smartIntroEl = panel.querySelector("#dcSmartIntro");
      const checklistForm = panel.querySelector("#dcChecklistForm");
      const checklistErr = panel.querySelector("#dcChecklistErr");
      const progressLbl = panel.querySelector("#dcChecklistProgress");

      if (smartToggleBtn) {
        smartToggleBtn.textContent = "Edit Preferences";
      }

      if (checklistForm) {
        const updateChipVisual = (btn, selected) => {
          btn.classList.toggle("is-selected", selected);
          btn.style.background = selected ? "linear-gradient(135deg,#E9A33B,#C9823E)" : "rgba(33,21,15,0.85)";
          btn.style.color = selected ? "#17100C" : "#F5EBDD";
          btn.style.fontWeight = selected ? "700" : "400";
        };
        checklistForm.querySelectorAll(".dc-cl-chip.is-selected").forEach((b) => updateChipVisual(b, true));

        checklistForm.addEventListener("click", (e) => {
          const chip = e.target.closest(".dc-cl-chip");
          if (!chip) return;
          const group = chip.closest(".dc-cl-group");
          if (!group) return;
          const mode = group.getAttribute("data-mode");
          if (mode === "single") {
            group.querySelectorAll(".dc-cl-chip").forEach((b) => updateChipVisual(b, b === chip));
          } else {
            const val = chip.getAttribute("data-val");
            if (val === "No preference" || val === "No known allergies" || val === "Not sure") {
              const wasSel = chip.classList.contains("is-selected");
              group.querySelectorAll(".dc-cl-chip").forEach((b) => updateChipVisual(b, false));
              updateChipVisual(chip, !wasSel);
            } else {
              group.querySelectorAll(".dc-cl-chip").forEach((b) => {
                const bv = b.getAttribute("data-val");
                if (bv === "No preference" || bv === "No known allergies" || bv === "Not sure") updateChipVisual(b, false);
              });
              updateChipVisual(chip, !chip.classList.contains("is-selected"));
            }
          }
          const hasFood = Boolean(checklistForm.querySelector('[data-group="food_preference"] .is-selected'));
          const hasSpice = Boolean(checklistForm.querySelector('[data-group="spice_preference"] .is-selected'));
          if (progressLbl) {
            progressLbl.textContent = (hasFood && hasSpice) ? "READY · CLICK FIND MY PERFECT MEAL" : "STEP 1 OF 2 · SELECT FOOD & SPICE";
          }
          if (checklistErr) checklistErr.hidden = true;
        });

        checklistForm.addEventListener("submit", async (e) => {
          e.preventDefault();
          const getSingle = (g) => checklistForm.querySelector(`[data-group="${g}"] .is-selected`)?.getAttribute("data-val") || "";
          const getMulti = (g) => Array.from(checklistForm.querySelectorAll(`[data-group="${g}"] .is-selected`)).map((b) => b.getAttribute("data-val"));
          const splitCsv = (id) => (checklistForm.querySelector(id)?.value || "").split(",").map((s) => s.trim()).filter(Boolean);

          const foodPref = getSingle("food_preference");
          const spicePref = getSingle("spice_preference");
          if (!foodPref || !spicePref) {
            if (checklistErr) {
              checklistErr.textContent = "Please select both your Food Preference and Spice Preference to continue.";
              checklistErr.hidden = false;
            }
            return;
          }
          if (checklistErr) checklistErr.hidden = true;

          state.checklistCompleted = true;
          state.smartDiningActive = false;
          if (smartIntroEl) smartIntroEl.hidden = true;
          if (smartResetBtn) smartResetBtn.hidden = false;

          state.messages.push({
            role: "assistant",
            content: "Perfect! I understand your preferences. Let me explore the menu and find the best dishes for you.",
          });
          state.uiStatus = "loading";
          renderMessages({ scrollToNewAssistant: true });

          const checklist = {
            food_preference: foodPref,
            spice_preference: spicePref,
            budget_range: getSingle("budget_range") || "no_limit",
            cuisines: getMulti("cuisines"),
            meal_preference: getSingle("meal_preference") || "no_preference",
            taste_preferences: getMulti("taste_preferences"),
            allergies: getMulti("allergies"),
            avoid_ingredients: splitCsv("#dcAvoidInput"),
            favourite_dishes: splitCsv("#dcFavInput"),
            disliked_foods: splitCsv("#dcDislikeInput"),
            instructions: (checklistForm.querySelector("#dcInstrInput")?.value || "").trim(),
          };
          state.lastChecklist = checklist;
          const res = await global.DishCheckAIService.submitChecklistPreferences({
            restaurant: state.restaurant,
            checklist,
            channel: state.inputChannel || "text",
          });
          if (res.status === "success" && res.answer) {
            pushSmartReply(res);
          } else {
            state.uiStatus = "error";
            state.errorMessage = res.notice || "I'm having trouble retrieving the supporting dish information right now. Please try again in a moment.";
            renderMessages();
          }
        });
      }

      // View More Dishes Overlay (created/mounted only when View More Dishes is clicked)
      let viewMoreOverlay = null;
      let lastViewMoreDishes = [];

      const openViewMoreOverlay = async () => {
        if (!viewMoreOverlay) {
          viewMoreOverlay = document.createElement("div");
          viewMoreOverlay.id = "dcViewMoreOverlay";
          viewMoreOverlay.style.cssText = "position:absolute;inset:0;z-index:50;background:#17100C;display:flex;flex-direction:column;padding:1rem;overflow:hidden;";
          viewMoreOverlay.innerHTML = `
            <div style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;border-bottom:1px solid #59402B;padding-bottom:0.65rem;margin-bottom:0.75rem;">
              <div>
                <span class="mono" style="font-size:0.65rem;color:#E9A33B;">COMPLETE MATCHING MENU</span>
                <h3 style="margin:0.15rem 0 0;font-size:1.05rem;color:#F5EBDD;">Matching Dishes</h3>
              </div>
              <div style="display:flex;align-items:center;gap:0.5rem;">
                <button type="button" id="dcViewMoreCartBtn" class="dc-dish-card__cta mono" style="background:linear-gradient(135deg,#E9A33B,#C9823E);color:#17100C;font-weight:700;border:none;border-radius:999px;padding:0.35rem 0.8rem;font-size:0.72rem;cursor:pointer;">🛒 View Cart &amp; Order</button>
                <button type="button" id="dcViewMoreCloseBtn" class="dc-icon-btn" aria-label="Close matching menu">✕</button>
              </div>
            </div>
            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.75rem;">
              <input type="search" id="dcVmSearch" placeholder="Search matching dishes..." style="flex:1 1 180px;background:#21150F;border:1px solid #59402B;color:#F5EBDD;padding:0.45rem 0.65rem;border-radius:8px;font-size:0.82rem;" />
              <select id="dcVmCat" style="background:#21150F;border:1px solid #59402B;color:#F5EBDD;padding:0.45rem 0.65rem;border-radius:8px;font-size:0.8rem;"><option value="all">All Categories</option></select>
              <select id="dcVmSort" style="background:#21150F;border:1px solid #59402B;color:#F5EBDD;padding:0.45rem 0.65rem;border-radius:8px;font-size:0.8rem;">
                <option value="recommended">Recommended</option>
                <option value="price_asc">Price: Low to High</option>
                <option value="price_desc">Price: High to Low</option>
              </select>
            </div>
            <div id="dcVmGrid" style="flex:1;overflow-y:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:0.75rem;align-content:start;"></div>
          `;
          viewMoreOverlay.querySelector("#dcViewMoreCloseBtn")?.addEventListener("click", () => {
            viewMoreOverlay?.remove();
            viewMoreOverlay = null;
          });
          viewMoreOverlay.querySelector("#dcViewMoreCartBtn")?.addEventListener("click", () => {
            viewMoreOverlay?.remove();
            viewMoreOverlay = null;
            closePanel();
            global.__dishcheckCart?.openCart?.();
          });
          viewMoreOverlay.querySelector("#dcVmSearch")?.addEventListener("input", loadViewMore);
          viewMoreOverlay.querySelector("#dcVmCat")?.addEventListener("change", loadViewMore);
          viewMoreOverlay.querySelector("#dcVmSort")?.addEventListener("change", loadViewMore);
        }
        if (!viewMoreOverlay.parentNode) panel.appendChild(viewMoreOverlay);
        await loadViewMore();
      };

      const loadViewMore = async () => {
        if (!viewMoreOverlay) return;
        const vmGrid = viewMoreOverlay.querySelector("#dcVmGrid");
        const vmCat = viewMoreOverlay.querySelector("#dcVmCat");
        const search = viewMoreOverlay.querySelector("#dcVmSearch")?.value || "";
        const category = vmCat?.value || "all";
        const sortBy = viewMoreOverlay.querySelector("#dcVmSort")?.value || "recommended";
        if (vmGrid) vmGrid.innerHTML = `<p style="color:#B8A897;">Loading matching dishes…</p>`;
        const data = await global.DishCheckAIService.fetchViewMoreDishes({
          restaurant: state.restaurant,
          search,
          category,
          sortBy,
        });
        if (vmCat && Array.isArray(data.categories) && vmCat.options.length <= 1) {
          vmCat.innerHTML = `<option value="all">All Categories</option>` + data.categories.map((c) => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join("");
        }
        const items = data.dishes || [];
        lastViewMoreDishes = items;
        if (!vmGrid) return;
        vmGrid.innerHTML = items.length
          ? items.map((d) => {
              const rawImg = d.image_url || "";
              const imgUrl = rawImg ? (rawImg.startsWith("/") || rawImg.startsWith("http") ? rawImg : `/${rawImg}`) : "/public/images/ui/dish-fallback.webp";
              return `
                <article style="background:#21150F;border:1px solid #59402B;border-radius:10px;padding:0.65rem;display:flex;flex-direction:column;gap:0.45rem;">
                  <img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(d.name)}" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" style="width:100%;height:125px;object-fit:cover;border-radius:8px;" />
                  <div style="display:flex;justify-content:space-between;gap:0.4rem;align-items:baseline;">
                    <strong style="color:#F5EBDD;font-size:0.88rem;">${escapeHtml(d.name)}</strong>
                    <span class="mono" style="color:#E9A33B;font-size:0.82rem;">${escapeHtml(d.price_text)}</span>
                  </div>
                  <div class="mono" style="font-size:0.68rem;color:#B8A897;">${escapeHtml(d.category)} · ${escapeHtml(d.diet_label)} · ${escapeHtml(d.spice_level)}</div>
                  <div style="display:flex;gap:0.4rem;margin-top:auto;">
                    <button type="button" class="dc-dish-card__cta mono" data-open-dish="${escapeHtml(d.id)}" style="flex:1;font-size:0.68rem;padding:0.3rem 0.5rem;">View Details</button>
                    <button type="button" class="dc-dish-card__cta mono" data-add-dish="${escapeHtml(d.id)}" style="flex:1;font-size:0.68rem;padding:0.3rem 0.5rem;">+ Add</button>
                  </div>
                </article>
              `;
            }).join("")
          : `<p style="color:#B8A897;">No matching dishes found.</p>`;
      };

      panel.addEventListener("click", (e) => {
        if (e.target.closest("#dcRetryBtn")) {
          if (state.lastQuestion && refs.input && refs.form) {
            refs.input.value = state.lastQuestion;
            refs.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
          } else if (state.lastChecklist && global.DishCheckAIService?.submitChecklistPreferences) {
            state.uiStatus = "loading";
            renderMessages();
            global.DishCheckAIService.submitChecklistPreferences({
              restaurant: state.restaurant,
              checklist: state.lastChecklist,
              channel: state.inputChannel || "text",
            }).then((res) => {
              if (res.status === "success" && res.answer) {
                pushSmartReply(res);
              } else {
                state.uiStatus = "error";
                state.errorMessage = res.notice || "I'm having trouble retrieving the supporting dish information right now. Please try again in a moment.";
                renderMessages();
              }
            });
          }
          return;
        }
        if (e.target.closest("[data-view-more]")) {
          openViewMoreOverlay();
        }
      });

      const activateSmartDining = async () => {
        state.smartDiningActive = true;
        if (smartToggleBtn) smartToggleBtn.textContent = "Smart Dining: ON";
        if (smartSkipBtn) smartSkipBtn.hidden = false;
        if (smartResetBtn) smartResetBtn.hidden = false;
        if (global.DishCheckAIService?.startSmartDining) {
          state.uiStatus = "loading";
          renderMessages({ forceScroll: true });
          const res = await global.DishCheckAIService.startSmartDining({ restaurant: state.restaurant });
          pushSmartReply(res);
        }
      };

      if (startSmartBtn) {
        startSmartBtn.addEventListener("click", activateSmartDining);
      }
      if (directQaBtn) {
        directQaBtn.addEventListener("click", () => {
          state.smartDiningActive = false;
          if (smartToggleBtn) smartToggleBtn.textContent = "Smart Dining Mode";
          if (refs.input) refs.input.focus();
        });
      }

      if (smartToggleBtn) {
        smartToggleBtn.addEventListener("click", () => {
          if (smartIntroEl) {
            smartIntroEl.hidden = !smartIntroEl.hidden;
            if (!smartIntroEl.hidden && refs.body) refs.body.scrollTop = 0;
          }
        });
      }

      if (smartSkipBtn) {
        smartSkipBtn.addEventListener("click", async () => {
          if (!global.DishCheckAIService?.skipSmartDiningQuestion) return;
          state.uiStatus = "loading";
          renderMessages({ forceScroll: true });
          const res = await global.DishCheckAIService.skipSmartDiningQuestion({ restaurant: state.restaurant });
          pushSmartReply(res);
        });
      }

      if (smartResetBtn) {
        smartResetBtn.addEventListener("click", async () => {
          if (!global.DishCheckAIService?.resetSmartDining) return;
          state.uiStatus = "loading";
          renderMessages({ forceScroll: true });
          const res = await global.DishCheckAIService.resetSmartDining({ restaurant: state.restaurant });
          pushSmartReply(res);
        });
      }

      panel.addEventListener("click", (e) => {
        const addBtn = e.target.closest("[data-add-dish]");
        if (addBtn) {
          if (state.restaurant?.orderingEnabled === false) {
            state.messages.push({
              role: "assistant",
              content: "Ordering is currently paused by the restaurant admin.",
            });
            renderMessages({ scrollToNewAssistant: true });
            return;
          }
          const did = addBtn.getAttribute("data-add-dish");
          let added = Boolean(did && typeof global.DishCheckAddToOrder === "function" && global.DishCheckAddToOrder(did, 1));
          if (!added && did && global.__dishcheckCart?.syncFromAgentCart) {
            const vmDish = lastViewMoreDishes.find((x) => x.id === did);
            const msgDish = state.messages
              .flatMap((m) => (m.structured && Array.isArray(m.structured.dishes) ? m.structured.dishes : []))
              .find((x) => x.id === did);
            const found = vmDish || msgDish;
            if (found && found.available !== false) {
              const curItems = global.__dishcheckCart.getItems?.() || [];
              const existing = curItems.find((it) => it.dish_id === did);
              const priceNum = Number(String(found.price_text || "0").replace(/[^0-9.]/g, "")) || 0;
              const nextItems = existing
                ? curItems.map((it) => (it.dish_id === did ? { ...it, quantity: (it.quantity || 1) + 1 } : it))
                : [...curItems, { dish_id: did, dish_name: found.name, unit_price: priceNum, quantity: 1, image_url: found.image_url }];
              global.__dishcheckCart.syncFromAgentCart(nextItems);
              added = true;
            }
          }
          if (added) {
            addBtn.textContent = "Added ✓ · Place Order →";
            addBtn.style.background = "linear-gradient(135deg,#E9A33B,#C9823E)";
            addBtn.style.color = "#17100C";
            addBtn.removeAttribute("data-add-dish");
            addBtn.setAttribute("data-open-checkout", "1");
          } else {
            addBtn.textContent = "Unavailable";
            addBtn.disabled = true;
          }
          return;
        }
        const askBtn = e.target.closest("[data-ask-dish]");
        if (askBtn) {
          const dname = askBtn.getAttribute("data-ask-name") || "this dish";
          const did = askBtn.getAttribute("data-ask-dish");
          const dishObj = (state.restaurant?.dishes || []).find((x) => x.id === did) || null;
          if (dishObj) setSelectedDish(dishObj);
          const inp = panel.querySelector("#dcComposerInput");
          if (inp) {
            inp.value = `What are the ingredients, allergens, and reviews for ${dname}?`;
            inp.focus();
          }
        }
      });

      // Show invitation after a gentle delay once page loads
      inviteTimer = setTimeout(showInvitation, 2600);

      // Listen for dish selections from the restaurant menu or detail drawer
      window.addEventListener("dishcheck:dish-selected", (e) => {
        setSelectedDish(e.detail?.dish || null);
      });

      window.addEventListener("dishcheck:open-ai", (e) => {
        if (e.detail && "dish" in e.detail) {
          setSelectedDish(e.detail.dish);
        }
        openPanel();
      });

      document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && state.isOpen) {
          e.stopPropagation();
          closePanel();
          if (refs.orb) refs.orb.focus();
        }
      });
    }

    return {
      mount,
      openPanel,
      closePanel,
      minimizePanel,
      setSelectedDish,
      setOrbState,
      getContext: () => ({
        restaurantId: state.restaurant?.id || null,
        restaurantName: state.restaurant?.name || null,
        dishId: state.selectedDish?.id || null,
        dishName: state.selectedDish?.name || null,
        messages: [...state.messages],
      }),
      getState: () => ({ ...state }),
    };
  })();

  global.DishCheckAI = DishCheckAI;
})(window);
