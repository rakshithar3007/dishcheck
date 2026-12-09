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
          <span class="dc-invite__sub">Ask DishCheck AI</span>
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
            <h2 class="dc-panel__title" id="dcPanelTitle">DishCheck AI</h2>
            <p class="dc-panel__subtitle">Your food information assistant</p>
          </div>
        </div>
        <div class="dc-panel__controls">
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
      box.className = "dc-welcome";
      box.innerHTML = `
        <p class="dc-welcome__lead">Hello! I'm DishCheck AI.</p>
        <p class="dc-welcome__body">Have questions about the dishes on this menu? I'm here to help you explore what's on your plate.</p>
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
        <div class="dc-composer__row">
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

        state.messages.push({ role: "user", content: question });
        if (input) input.value = "";
        state.uiStatus = "loading";
        setOrbState("thinking");
        window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "thinking", question } }));
        renderMessages({ forceScroll: true });

        const res = await global.DishCheckAIService.queryAssistant({
          restaurant: state.restaurant,
          dish: state.selectedDish,
          question,
          history: state.messages,
        });

        setOrbState(state.isOpen ? "active" : "idle");
        if (res.status === "success" && res.answer) {
          state.uiStatus = "success";
          state.errorMessage = "";
          state.messages.push({
            role: "assistant",
            content: res.answer,
            structured: res.structured || null,
            sources: res.sources || [],
          });
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "speaking", answer: res.answer } }));
        } else if (res.status === "empty") {
          state.uiStatus = "empty";
          state.errorMessage = res.notice || "";
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
        } else {
          state.uiStatus = "error";
          state.errorMessage = res.notice || "DishCheck AI is temporarily unavailable. Please check the server connection.";
          window.dispatchEvent(new CustomEvent("dishcheck:ai-state", { detail: { status: "idle" } }));
        }
        renderMessages({ followIfNearBottom: true });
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
        <div class="dc-context__row">
          <span class="dc-context__label mono">Exploring:</span>
          <strong class="dc-context__val" id="dcContextRestaurant"></strong>
        </div>
        <div class="dc-context__dish" id="dcContextDishRow"></div>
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

      messagesList.addEventListener("click", (e) => {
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
          refs.contextDishRow.innerHTML = `<span class="dc-context__hint">Ask me about any dish on this menu.</span>`;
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
          const imgUrl = d.image_url || (fallbackDish && fallbackDish.image) || "";
          const ingRow = isSingle && Array.isArray(d.ingredients) && d.ingredients.length
            ? `<li><strong>Ingredients:</strong> ${escapeHtml(d.ingredients.join(", "))}</li>`
            : "";
          const availNote = d.available === false ? `<li><strong>Availability:</strong> Currently sold out</li>` : "";
          const fbHtml = d.feedback ? renderDishFeedbackBlock(d.feedback, isSingle ? "" : d.name) : "";
          const thumbHtml = imgUrl
            ? `<button type="button" class="dc-dish-card__thumb" data-open-dish="${escapeHtml(d.id)}" aria-label="View ${escapeHtml(d.name)}"><img src="${escapeHtml(imgUrl)}" alt="${escapeHtml(d.name)}" loading="lazy" /></button>`
            : "";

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
                  ${d.description ? `<p class="dc-dish-card__desc">${escapeHtml(d.description)}</p>` : ""}
                  <button type="button" class="dc-dish-card__cta mono" data-open-dish="${escapeHtml(d.id)}">View Dish →</button>
                </div>
              </div>
              ${(isSingle && (ingRow || availNote)) ? `<ul class="dc-ai-list dc-ai-list--inset">${ingRow}${availNote}</ul>` : ""}
              ${fbHtml}
            </article>
          `;
        })
        .join("");

      return `
        <div class="dc-ai-structured">
          ${structured.heading ? `<h4 class="dc-ai-heading">${escapeHtml(structured.heading)}</h4>` : ""}
          ${structured.summary ? `<p class="dc-ai-summary">${escapeHtml(structured.summary)}</p>` : ""}
          ${dishes.length ? `<div class="dc-dish-cards ${isSingle ? "dc-dish-cards--single" : ""}">${dishesHtml}</div>` : ""}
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
        refs.statusSlot.innerHTML = `<div class="dc-state dc-state--error">${escapeHtml(state.errorMessage || "DishCheck AI is temporarily unavailable. Please check the server connection.")}</div>`;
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
        .map((m) => {
          const sourcesHtml =
            Array.isArray(m.sources) && m.sources.length
              ? `<div class="dc-msg__sources"><span class="dc-msg__sources-label mono">Sources</span><ul class="dc-msg__sources-list">${m.sources.map((s) => `<li>${escapeHtml(s)}</li>`).join("")}</ul></div>`
              : "";
          const bodyHtml =
            m.role === "assistant"
              ? renderStructuredAnswer(m.structured, m.content)
              : `<p>${escapeHtml(m.content)}</p>`;
          return `
            <div class="dc-msg dc-msg--${escapeHtml(m.role)}">
              ${bodyHtml}
              ${sourcesHtml}
            </div>
          `;
        })
        .join("");

      if (bodyEl) {
        if (scrollOpts.forceScroll || (scrollOpts.followIfNearBottom && wasNearBottom)) {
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
