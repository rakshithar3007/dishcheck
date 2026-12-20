/* ==========================================================================
   DishCheck — Table Reservations, Optional Pre-Ordering, Shareable Confirmation & QR Dine-In
   ========================================================================== */
(function (global) {
  "use strict";

  const TABLE_CTX_KEY = "dishcheck_table_context_v1";

  function t(key, fallback) {
    return global.DishCheckI18n?.t?.(key, fallback) || fallback;
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function getApiBase() {
    return (global.DISHCHECK_API_CONFIG?.baseUrl || global.DISHCHECK_AI_CONFIG?.baseUrl || "").replace(/\/$/, "");
  }

  function getSlug() {
    return global.RESTAURANT?.slug || "mr-biriyaniwala";
  }

  function getDishes() {
    const rest = global.DishCheckRestaurant || global.RESTAURANT;
    return Array.isArray(rest?.dishes) ? rest.dishes : [];
  }

  async function ensureDishesLoaded() {
    if (getDishes().length) return getDishes();
    try {
      const res = await fetch(`${getApiBase()}/api/v1/public/restaurants/${encodeURIComponent(getSlug())}/bootstrap`);
      if (res.ok) {
        const data = await res.json();
        if (Array.isArray(data?.dishes)) {
          global.RESTAURANT = data;
          global.DishCheckRestaurant = data;
          return data.dishes;
        }
      }
    } catch (_) {}
    return [];
  }

  function loadTableCtx() {
    try {
      const raw = global.sessionStorage?.getItem(TABLE_CTX_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch (_) {
      return null;
    }
  }

  function saveTableCtx(ctx) {
    global.DishCheckTableContext = ctx;
    try {
      if (ctx) global.sessionStorage?.setItem(TABLE_CTX_KEY, JSON.stringify(ctx));
      else global.sessionStorage?.removeItem(TABLE_CTX_KEY);
    } catch (_) {}
    renderTableBanner();
  }

  // ---- Dine-In Table Banner & Modal ----
  let tablePollTimer = 0;

  function ensureTableBanner() {
    let bar = document.getElementById("dcTableBanner");
    if (bar) return bar;
    bar = document.createElement("div");
    bar.id = "dcTableBanner";
    bar.className = "dc-table-banner";
    bar.hidden = true;
    const nav = document.getElementById("nav");
    if (nav && nav.parentNode) {
      nav.parentNode.insertBefore(bar, nav.nextSibling);
    } else {
      document.body.prepend(bar);
    }
    return bar;
  }

  function renderTableBanner() {
    const ctx = global.DishCheckTableContext;
    const bar = ensureTableBanner();
    if (!ctx || !ctx.tableNumber) {
      bar.hidden = true;
      clearInterval(tablePollTimer);
      return;
    }
    bar.hidden = false;
    const ordersCount = Array.isArray(ctx.orders) ? ctx.orders.length : 0;
    bar.innerHTML = `
      <div class="dc-table-banner__inner">
        <span class="mono dc-table-banner__badge">🍽 ${esc(t("reserve.dineInAt", "Dine-In · Table"))} ${esc(ctx.tableNumber)}</span>
        <span class="dc-table-banner__meta">${esc(ctx.restaurantName || "Saffron & Spice")} · ${ordersCount} ${esc(t("reserve.sessionOrders", "session order(s)"))}</span>
        <div class="dc-table-banner__actions">
          <button type="button" class="dc-tb-btn mono" id="dcViewTableOrdersBtn">${esc(t("reserve.trackTableOrders", "Track Table Orders"))}</button>
          <button type="button" class="dc-tb-btn dc-tb-btn--ghost mono" id="dcLeaveTableBtn">✕</button>
        </div>
      </div>
    `;
    bar.querySelector("#dcViewTableOrdersBtn")?.addEventListener("click", openTableOrdersModal);
    bar.querySelector("#dcLeaveTableBtn")?.addEventListener("click", () => saveTableCtx(null));
  }

  async function refreshTableSessionOrders() {
    const ctx = global.DishCheckTableContext;
    if (!ctx?.diningSessionToken) return;
    try {
      const res = await fetch(`${getApiBase()}/api/v1/dining-sessions/${encodeURIComponent(ctx.diningSessionToken)}/orders`);
      if (!res.ok) return;
      const data = await res.json();
      ctx.orders = data.orders || [];
      saveTableCtx(ctx);
      const listEl = document.getElementById("dcTableOrdersList");
      if (listEl) renderTableOrdersList(listEl, ctx.orders);
    } catch (_) {}
  }

  function renderTableOrdersList(container, orders) {
    if (!orders || !orders.length) {
      container.innerHTML = `<p style="color:#B8A897;">${esc(t("reserve.noTableOrders", "No orders placed in this dining session yet. Add dishes from the menu to place your first order."))}</p>`;
      return;
    }
    container.innerHTML = orders
      .map(
        (o) => `
      <div class="dc-res-card">
        <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;">
          <strong class="mono" style="color:#E9A33B;">${esc(o.id)}</strong>
          <span class="dc-status-pill mono">${esc(String(o.status || "pending").toUpperCase())}</span>
        </div>
        <div style="font-size:0.84rem;color:#F5EBDD;margin-top:0.35rem;">
          ${(o.items || []).map((it) => `${it.quantity}× ${esc(it.name)}`).join(", ") || "Order items"}
        </div>
        <div class="mono" style="font-size:0.78rem;color:#B8A897;margin-top:0.3rem;">
          ₹${Number(o.total_amount || 0).toFixed(2)} · ${esc(o.payment_status || "pending")} · ${esc(o.order_source || "customer_qr")}
        </div>
      </div>
    `
      )
      .join("");
  }

  async function openTableOrdersModal() {
    await refreshTableSessionOrders();
    const ctx = global.DishCheckTableContext;
    if (!ctx) return;
    const modal = ensureModal();
    modal.hidden = false;
    modal.innerHTML = `
      <div class="dc-res-dialog" role="dialog" aria-modal="true">
        <div class="dc-res-head">
          <div>
            <span class="mono dc-res-eyebrow">${esc(t("reserve.dineInSession", "ACTIVE DINING SESSION"))}</span>
            <h2 class="dc-res-title">${esc(t("reserve.dineInAt", "Table"))} ${esc(ctx.tableNumber)}</h2>
          </div>
          <button type="button" class="dc-icon-btn" id="dcResCloseBtn" aria-label="Close">✕</button>
        </div>
        <div id="dcTableOrdersList" class="dc-res-body"></div>
      </div>
    `;
    renderTableOrdersList(modal.querySelector("#dcTableOrdersList"), ctx.orders || []);
    modal.querySelector("#dcResCloseBtn")?.addEventListener("click", () => (modal.hidden = true));
  }

  function openManualTableModal() {
    const modal = ensureModal();
    modal.hidden = false;
    modal.innerHTML = `
      <div class="dc-res-dialog" role="dialog" aria-modal="true" style="max-width:460px;">
        <div class="dc-res-head">
          <div>
            <span class="mono dc-res-eyebrow">${esc(t("reserve.dineIn", "DINE-IN ORDERING"))}</span>
            <h2 class="dc-res-title">${esc(t("reserve.enterTable", "Enter Your Table Number"))}</h2>
          </div>
          <button type="button" class="dc-icon-btn" id="dcResCloseBtn" aria-label="Close">✕</button>
        </div>
        <form id="dcManualTableForm" class="dc-res-body" novalidate>
          <p style="color:#B8A897;font-size:0.86rem;margin-top:0;">${esc(t("reserve.tableHint", "Enter the table number on your table tent (e.g. T1, T4). If a session is already active, enter the 4-digit PIN from staff."))}</p>
          <label class="dc-field"><span>${esc(t("reserve.tableNumber", "Table Number"))}</span><input type="text" id="dcMtNum" placeholder="T1" required /></label>
          <label class="dc-field"><span>${esc(t("reserve.tablePinOptional", "Table PIN (only if table is occupied)"))}</span><input type="text" id="dcMtPin" placeholder="4-digit PIN" maxlength="8" /></label>
          <label class="dc-field"><span>${esc(t("reserve.yourName", "Your Name"))}</span><input type="text" id="dcMtName" placeholder="Guest" /></label>
          <div id="dcMtErr" class="dc-res-err" hidden></div>
          <button type="submit" class="btn btn--primary" style="width:100%;margin-top:0.6rem;">${esc(t("reserve.connectTable", "Connect to Table"))}</button>
        </form>
      </div>
    `;
    modal.querySelector("#dcResCloseBtn")?.addEventListener("click", () => (modal.hidden = true));
    modal.querySelector("#dcManualTableForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const errEl = modal.querySelector("#dcMtErr");
      const num = modal.querySelector("#dcMtNum")?.value.trim();
      const pin = modal.querySelector("#dcMtPin")?.value.trim();
      const name = modal.querySelector("#dcMtName")?.value.trim() || "Table Guest";
      if (!num) {
        errEl.textContent = "Please enter a table number.";
        errEl.hidden = false;
        return;
      }
      errEl.hidden = true;
      try {
        const res = await fetch(`${getApiBase()}/api/v1/tables/verify-number`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ restaurant_slug: getSlug(), table_number: num, table_pin: pin || null, customer_name: name }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          errEl.textContent = data.detail || "Unable to verify table.";
          errEl.hidden = false;
          return;
        }
        saveTableCtx({
          restaurantId: data.restaurant_id,
          restaurantName: data.restaurant_name,
          tableId: data.table_id,
          tableNumber: data.table_number,
          diningSessionId: data.dining_session_id,
          diningSessionToken: data.dining_session_token,
          orders: [],
        });
        modal.hidden = true;
        refreshTableSessionOrders();
      } catch (_) {
        errEl.textContent = "Network error verifying table.";
        errEl.hidden = false;
      }
    });
  }

  // ---- Reservation Modal (Booking + Optional Pre-order + Confirmation) ----
  function ensureModal() {
    let modal = document.getElementById("dcReserveModal");
    if (modal) return modal;
    modal = document.createElement("div");
    modal.id = "dcReserveModal";
    modal.className = "dc-res-modal";
    modal.hidden = true;
    modal.addEventListener("click", (e) => {
      if (e.target === modal) modal.hidden = true;
    });
    document.body.appendChild(modal);
    return modal;
  }

  function offsetISTDate(days) {
    const now = new Date();
    const utc = now.getTime() + now.getTimezoneOffset() * 60000;
    const ist = new Date(utc + (5.5 * 3600000) + (days * 86400000));
    return ist.toISOString().slice(0, 10);
  }

  function todayIST() {
    return offsetISTDate(0);
  }

  function openReservationModal() {
    const modal = ensureModal();
    modal.hidden = false;

    const rState = {
      date: todayIST(),
      guests: 2,
      time: "",
      slots: [],
      preorderMode: false,
      preorderQty: {},
      preorderCat: "All",
      idempotencyKey: `res-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    };

    modal.innerHTML = `
      <div class="dc-res-dialog" role="dialog" aria-modal="true">
        <div class="dc-res-head">
          <div>
            <span class="mono dc-res-eyebrow">SAFFRON &amp; SPICE · ${esc(t("reserve.eyebrow", "TABLE RESERVATION"))}</span>
            <h2 class="dc-res-title">${esc(t("reserve.title", "Reserve a Table"))}</h2>
          </div>
          <button type="button" class="dc-icon-btn" id="dcResCloseBtn" aria-label="Close">✕</button>
        </div>
        <div class="dc-res-body" id="dcResBody">
          <div class="dc-res-grid2">
            <label class="dc-field">
              <span>${esc(t("reserve.date", "Reservation Date"))}</span>
              <input type="date" id="dcResDate" min="${todayIST()}" value="${rState.date}" />
            </label>
            <label class="dc-field">
              <span>${esc(t("reserve.guests", "Number of Guests"))}</span>
              <select id="dcResGuests">
                ${[1, 2, 3, 4, 5, 6, 7, 8, 10, 12].map((n) => `<option value="${n}" ${n === 2 ? "selected" : ""}>${n} ${n === 1 ? "Guest" : "Guests"}</option>`).join("")}
              </select>
            </label>
          </div>

          <div class="dc-res-section">
            <span class="mono dc-res-label">${esc(t("reserve.selectSlot", "AVAILABLE TIME SLOTS (IST)"))}</span>
            <div id="dcResSlots" class="dc-slots-wrap"><span style="color:#B8A897;">Checking live table availability…</span></div>
          </div>

          <div class="dc-res-grid2">
            <label class="dc-field"><span>${esc(t("reserve.name", "Full Name *"))}</span><input type="text" id="dcResName" required placeholder="e.g. Aarav Sharma" /></label>
            <label class="dc-field"><span>${esc(t("reserve.phone", "Phone Number *"))}</span><input type="tel" id="dcResPhone" required placeholder="+91 98765 43210" /></label>
          </div>
          <div class="dc-res-grid2">
            <label class="dc-field"><span>${esc(t("reserve.email", "Email (Optional)"))}</span><input type="email" id="dcResEmail" placeholder="you@example.com" /></label>
            <label class="dc-field"><span>${esc(t("reserve.requests", "Special Requests"))}</span><input type="text" id="dcResReq" placeholder="Window seat, birthday, high chair…" /></label>
          </div>

          <div class="dc-res-section">
            <span class="mono dc-res-label">${esc(t("reserve.preorderChoice", "OPTIONAL FOOD PRE-ORDER"))}</span>
            <div class="dc-preorder-toggle">
              <button type="button" class="dc-slot-pill is-selected" id="dcPoNo">${esc(t("reserve.tableOnly", "Reserve Table Only"))}</button>
              <button type="button" class="dc-slot-pill" id="dcPoYes">${esc(t("reserve.tableAndFood", "Reserve & Pre-Order Food"))}</button>
            </div>
            <div id="dcPreorderBox" hidden class="dc-preorder-box">
              <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.6rem;">
                <select id="dcPoCatSelect" style="background:#17100C;border:1px solid #59402B;color:#F5EBDD;padding:0.35rem 0.65rem;border-radius:8px;font-size:0.8rem;"></select>
                <span class="mono" id="dcPoSubtotal" style="color:#E9A33B;font-size:0.82rem;">Pre-order Subtotal: ₹0.00</span>
              </div>
              <div id="dcPoDishList" class="dc-po-list"></div>
            </div>
          </div>

          <div id="dcResErr" class="dc-res-err" hidden></div>
          <button type="button" id="dcResConfirmBtn" class="btn btn--primary" style="width:100%;margin-top:0.5rem;">
            ${esc(t("reserve.confirmBtn", "Confirm Reservation"))}
          </button>
        </div>
      </div>
    `;

    modal.querySelector("#dcResCloseBtn")?.addEventListener("click", () => (modal.hidden = true));

    const slotsEl = modal.querySelector("#dcResSlots");
    const dateInput = modal.querySelector("#dcResDate");
    const guestsInput = modal.querySelector("#dcResGuests");

    let autoAdvancedOnce = false;
    async function loadSlots() {
      const rawDate = dateInput.value;
      if (!/^\d{4}-\d{2}-\d{2}$/.test(rawDate)) return;
      rState.date = rawDate;
      rState.guests = Number(guestsInput.value || 2);
      rState.time = "";
      slotsEl.innerHTML = `<span style="color:#B8A897;">Checking live availability…</span>`;
      try {
        const res = await fetch(`${getApiBase()}/api/v1/reservations/availability?restaurant_slug=${encodeURIComponent(getSlug())}&date=${encodeURIComponent(rState.date)}&guests=${rState.guests}`);
        const data = await res.json();
        const avail = Array.isArray(data.slots) ? data.slots.filter((s) => s.available) : [];
        if (!avail.length && !autoAdvancedOnce && rState.date === todayIST()) {
          autoAdvancedOnce = true;
          const nextDay = offsetISTDate(1);
          dateInput.value = nextDay;
          rState.date = nextDay;
          return loadSlots();
        }
        if (data.closed || !Array.isArray(data.slots) || !data.slots.length || !avail.length) {
          slotsEl.innerHTML = `<span style="color:#f59e9b;">${esc(data.reason || "No slots available for this date.")}</span>`;
          return;
        }
        slotsEl.innerHTML = data.slots
          .map((s) => `<button type="button" class="dc-slot-pill ${s.available ? "" : "is-disabled"}" data-slot="${esc(s.time)}" ${s.available ? "" : "disabled"}>${esc(s.label)}</button>`)
          .join("");
      } catch (_) {
        slotsEl.innerHTML = `<span style="color:#f59e9b;">Unable to load slots right now.</span>`;
      }
    }

    slotsEl.addEventListener("click", (e) => {
      const btn = e.target.closest("[data-slot]");
      if (!btn || btn.disabled) return;
      slotsEl.querySelectorAll(".dc-slot-pill").forEach((b) => b.classList.remove("is-selected"));
      btn.classList.add("is-selected");
      rState.time = btn.getAttribute("data-slot");
    });

    dateInput.addEventListener("change", loadSlots);
    guestsInput.addEventListener("change", loadSlots);
    loadSlots();

    // Optional Pre-Order UI using existing menu
    const poBox = modal.querySelector("#dcPreorderBox");
    const poNo = modal.querySelector("#dcPoNo");
    const poYes = modal.querySelector("#dcPoYes");
    const poCat = modal.querySelector("#dcPoCatSelect");
    const poList = modal.querySelector("#dcPoDishList");
    const poSubtotalEl = modal.querySelector("#dcPoSubtotal");

    function renderPreorderMenu() {
      const allDishes = getDishes().filter((d) => d.available !== false);
      const cats = ["All", ...Array.from(new Set(allDishes.map((d) => d.category).filter(Boolean)))];
      if (poCat.options.length === 0) {
        poCat.innerHTML = cats.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
      }
      const filtered = rState.preorderCat === "All" ? allDishes : allDishes.filter((d) => d.category === rState.preorderCat);
      poList.innerHTML = filtered
        .map((d) => {
          const qty = rState.preorderQty[d.id] || 0;
          const img = d.image?.startsWith("/") || d.image?.startsWith("http") ? d.image : `/${d.image || "public/images/ui/dish-fallback.webp"}`;
          return `
            <div class="dc-po-item">
              <img src="${esc(img)}" alt="${esc(d.name)}" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" />
              <div style="flex:1;min-width:0;">
                <div style="font-size:0.84rem;color:#F5EBDD;font-weight:600;">${esc(d.name)}</div>
                <div class="mono" style="font-size:0.74rem;color:#E9A33B;">₹${Number(d.price || 0).toFixed(2)}</div>
              </div>
              <div class="dc-po-qty">
                <button type="button" data-po-dec="${esc(d.id)}">−</button>
                <span class="mono">${qty}</span>
                <button type="button" data-po-inc="${esc(d.id)}">+</button>
              </div>
            </div>
          `;
        })
        .join("");
      const sub = allDishes.reduce((acc, d) => acc + (rState.preorderQty[d.id] || 0) * Number(d.price || 0), 0);
      poSubtotalEl.textContent = `Pre-order Subtotal: ₹${sub.toFixed(2)}`;
    }

    poCat.addEventListener("change", () => {
      rState.preorderCat = poCat.value;
      renderPreorderMenu();
    });
    poList.addEventListener("click", (e) => {
      const inc = e.target.closest("[data-po-inc]");
      const dec = e.target.closest("[data-po-dec]");
      if (inc) {
        const id = inc.getAttribute("data-po-inc");
        rState.preorderQty[id] = Math.min(25, (rState.preorderQty[id] || 0) + 1);
        renderPreorderMenu();
      } else if (dec) {
        const id = dec.getAttribute("data-po-dec");
        rState.preorderQty[id] = Math.max(0, (rState.preorderQty[id] || 0) - 1);
        renderPreorderMenu();
      }
    });
    poNo.addEventListener("click", () => {
      rState.preorderMode = false;
      poNo.classList.add("is-selected");
      poYes.classList.remove("is-selected");
      poBox.hidden = true;
    });
    poYes.addEventListener("click", async () => {
      rState.preorderMode = true;
      poYes.classList.add("is-selected");
      poNo.classList.remove("is-selected");
      poBox.hidden = false;
      await ensureDishesLoaded();
      renderPreorderMenu();
    });

    modal.querySelector("#dcResConfirmBtn")?.addEventListener("click", async () => {
      const errEl = modal.querySelector("#dcResErr");
      const name = modal.querySelector("#dcResName")?.value.trim();
      const phone = modal.querySelector("#dcResPhone")?.value.trim();
      const email = modal.querySelector("#dcResEmail")?.value.trim() || null;
      const req = modal.querySelector("#dcResReq")?.value.trim() || "";
      if (!rState.time) {
        errEl.textContent = "Please select an available time slot.";
        errEl.hidden = false;
        return;
      }
      if (!name || !phone || phone.length < 6) {
        errEl.textContent = "Please enter your name and valid phone number.";
        errEl.hidden = false;
        return;
      }
      errEl.hidden = true;
      const preorderItems = rState.preorderMode
        ? Object.entries(rState.preorderQty)
            .filter(([, q]) => q > 0)
            .map(([dish_id, quantity]) => ({ dish_id, quantity }))
        : [];
      const btn = modal.querySelector("#dcResConfirmBtn");
      btn.disabled = true;
      btn.textContent = "Confirming…";
      try {
        const res = await fetch(`${getApiBase()}/api/v1/reservations`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            restaurant_slug: getSlug(),
            reservation_date: rState.date,
            reservation_time: rState.time,
            guest_count: rState.guests,
            customer_name: name,
            customer_phone: phone,
            customer_email: email,
            special_requests: req,
            preorder_items: preorderItems,
            idempotency_key: rState.idempotencyKey,
          }),
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          errEl.textContent = data.detail || "Unable to complete reservation.";
          errEl.hidden = false;
          btn.disabled = false;
          btn.textContent = t("reserve.confirmBtn", "Confirm Reservation");
          return;
        }
        renderConfirmationView(data);
      } catch (_) {
        errEl.textContent = "Network error submitting reservation.";
        errEl.hidden = false;
        btn.disabled = false;
        btn.textContent = t("reserve.confirmBtn", "Confirm Reservation");
      }
    });
  }

  function renderConfirmationView(data) {
    const modal = ensureModal();
    modal.hidden = false;
    const shareUrl = `${global.location.origin}/reservation/confirmation/${data.public_token}`;
    const poHtml = data.has_preorder && Array.isArray(data.preorder_items) && data.preorder_items.length
      ? `
        <div class="dc-res-card" style="margin-top:0.75rem;">
          <div class="mono" style="font-size:0.72rem;color:#E9A33B;margin-bottom:0.35rem;">PRE-ORDER SUMMARY (${esc(data.preorder_status.toUpperCase())} · Pay at restaurant / checkout)</div>
          ${data.preorder_items.map((it) => `<div style="display:flex;justify-content:space-between;font-size:0.84rem;color:#F5EBDD;"><span>${it.quantity}× ${esc(it.dish_name)}</span><span class="mono">₹${Number(it.line_total).toFixed(2)}</span></div>`).join("")}
          <div style="border-top:1px solid rgba(199,123,67,0.25);margin-top:0.4rem;padding-top:0.4rem;display:flex;justify-content:space-between;font-weight:700;color:#E9A33B;">
            <span>Subtotal</span><span class="mono">₹${Number(data.preorder_subtotal || 0).toFixed(2)}</span>
          </div>
        </div>
      `
      : "";

    modal.innerHTML = `
      <div class="dc-res-dialog" role="dialog" aria-modal="true">
        <div class="dc-res-head">
          <div>
            <span class="mono dc-res-eyebrow">${esc(t("reserve.confirmedEyebrow", "RESERVATION CONFIRMED"))}</span>
            <h2 class="dc-res-title">${esc(data.reference_code)}</h2>
          </div>
          <button type="button" class="dc-icon-btn" id="dcResCloseBtn" aria-label="Close">✕</button>
        </div>
        <div class="dc-res-body">
          <div class="dc-res-card">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:0.5rem;">
              <strong style="color:#F5EBDD;font-size:1rem;">${esc(data.restaurant_name)}</strong>
              <span class="dc-status-pill mono">${esc(String(data.status).toUpperCase())}</span>
            </div>
            <div class="dc-conf-grid">
              <div><span class="mono">GUEST</span><strong>${esc(data.customer_name)}</strong></div>
              <div><span class="mono">PARTY SIZE</span><strong>${esc(String(data.guest_count))} Guests</strong></div>
              <div><span class="mono">DATE</span><strong>${esc(data.reservation_date)}</strong></div>
              <div><span class="mono">TIME (IST)</span><strong>${esc(data.reservation_time)}</strong></div>
              <div><span class="mono">ASSIGNED TABLE</span><strong>${esc(data.assigned_table || "Assigned at arrival")}</strong></div>
              <div><span class="mono">CONTACT</span><strong>${esc(data.restaurant_phone || "Restaurant desk")}</strong></div>
            </div>
            ${data.special_requests ? `<p style="margin:0.5rem 0 0;font-size:0.82rem;color:#B8A897;">Note: ${esc(data.special_requests)}</p>` : ""}
          </div>
          ${poHtml}
          <div style="display:flex;flex-wrap:wrap;gap:0.5rem;margin-top:0.85rem;">
            <button type="button" class="dc-slot-pill is-selected" id="dcCopyLinkBtn">Copy Confirmation Link</button>
            <button type="button" class="dc-slot-pill" id="dcShareLinkBtn">Share</button>
            <button type="button" class="dc-slot-pill" id="dcPrintConfBtn">Print</button>
            ${data.can_modify ? `<button type="button" class="dc-slot-pill" id="dcEditResBtn">Edit Date / Time</button>` : ""}
            ${data.can_cancel ? `<button type="button" class="dc-slot-pill" id="dcCancelResBtn" style="border-color:#d9534f;color:#f59e9b;">Cancel Reservation</button>` : ""}
          </div>
          <div id="dcEditResBox" hidden class="dc-res-card" style="margin-top:0.75rem;">
            <div class="dc-res-grid2">
              <label class="dc-field"><span>New Date</span><input type="date" id="dcModDate" min="${todayIST()}" value="${esc(data.reservation_date)}" /></label>
              <label class="dc-field"><span>New Time (IST)</span><input type="time" id="dcModTime" value="${esc(data.reservation_time)}" /></label>
            </div>
            <div id="dcModErr" class="dc-res-err" hidden style="margin-top:0.4rem;"></div>
            <button type="button" class="dc-slot-pill is-selected" id="dcSaveModBtn" style="margin-top:0.55rem;">Save Changes</button>
          </div>
          <p id="dcCopyFeedback" class="mono" style="font-size:0.75rem;color:#E9A33B;margin:0.45rem 0 0;" hidden></p>
        </div>
      </div>
    `;
    modal.querySelector("#dcResCloseBtn")?.addEventListener("click", () => (modal.hidden = true));
    modal.querySelector("#dcCopyLinkBtn")?.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(shareUrl);
        const fb = modal.querySelector("#dcCopyFeedback");
        fb.textContent = `Copied: ${shareUrl}`;
        fb.hidden = false;
      } catch (_) {}
    });
    modal.querySelector("#dcShareLinkBtn")?.addEventListener("click", async () => {
      if (navigator.share) {
        try {
          await navigator.share({ title: `Reservation ${data.reference_code}`, url: shareUrl });
          return;
        } catch (_) {}
      }
      modal.querySelector("#dcCopyLinkBtn")?.click();
    });
    modal.querySelector("#dcPrintConfBtn")?.addEventListener("click", () => global.print());
    modal.querySelector("#dcEditResBtn")?.addEventListener("click", () => {
      const box = modal.querySelector("#dcEditResBox");
      if (box) box.hidden = !box.hidden;
    });
    modal.querySelector("#dcSaveModBtn")?.addEventListener("click", async () => {
      const errEl = modal.querySelector("#dcModErr");
      const nd = modal.querySelector("#dcModDate")?.value;
      const nt = modal.querySelector("#dcModTime")?.value;
      if (!nd || !nt) {
        errEl.textContent = "Please choose both date and time.";
        errEl.hidden = false;
        return;
      }
      errEl.hidden = true;
      const res = await fetch(`${getApiBase()}/api/v1/reservations/confirmation/${encodeURIComponent(data.public_token)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reservation_date: nd, reservation_time: nt }),
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) {
        errEl.textContent = out.detail || "Unable to update date/time.";
        errEl.hidden = false;
        return;
      }
      renderConfirmationView(out);
    });
    modal.querySelector("#dcCancelResBtn")?.addEventListener("click", async () => {
      if (!global.confirm("Cancel this reservation?")) return;
      const res = await fetch(`${getApiBase()}/api/v1/reservations/confirmation/${encodeURIComponent(data.public_token)}/cancel`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "Cancelled by customer" }),
      });
      if (res.ok) renderConfirmationView(await res.json());
    });
  }

  async function initFromUrl() {
    const params = new URLSearchParams(global.location.search);
    const qrToken = params.get("qr");
    if (qrToken) {
      try {
        const res = await fetch(`${getApiBase()}/api/v1/tables/qr/${encodeURIComponent(qrToken)}`);
        if (res.ok) {
          const data = await res.json();
          saveTableCtx({
            restaurantId: data.restaurant_id,
            restaurantName: data.restaurant_name,
            tableId: data.table_id,
            tableNumber: data.table_number,
            qrToken: data.qr_token,
            diningSessionId: data.dining_session_id,
            diningSessionToken: data.dining_session_token,
            orders: data.orders || [],
          });
        }
      } catch (_) {}
    } else {
      const saved = loadTableCtx();
      if (saved) saveTableCtx(saved);
    }

    const match = global.location.pathname.match(/\/reservation\/confirmation\/([^/]+)/);
    if (match && match[1]) {
      try {
        const res = await fetch(`${getApiBase()}/api/v1/reservations/confirmation/${encodeURIComponent(match[1])}`);
        if (res.ok) renderConfirmationView(await res.json());
      } catch (_) {}
    } else if (global.location.pathname === "/reserve") {
      openReservationModal();
    }

    if (global.DishCheckTableContext?.diningSessionToken) {
      clearInterval(tablePollTimer);
      tablePollTimer = setInterval(refreshTableSessionOrders, 15000);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const closeMobileMenu = () => {
      const overlay = document.getElementById("menuOverlay");
      const burger = document.getElementById("burgerBtn");
      if (overlay) {
        overlay.classList.remove("is-open");
        overlay.setAttribute("aria-hidden", "true");
      }
      if (burger) burger.setAttribute("aria-expanded", "false");
      document.body.classList.remove("menu-open");
    };
    ["navReserveBtn", "mobileReserveBtn", "menuReserveBtn"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", () => {
        closeMobileMenu();
        openReservationModal();
      });
    });
    ["navDineInBtn", "mobileDineInBtn", "menuDineInBtn"].forEach((id) => {
      document.getElementById(id)?.addEventListener("click", () => {
        closeMobileMenu();
        openManualTableModal();
      });
    });
    initFromUrl();
  });

  global.DishCheckReservations = {
    openReservationModal,
    openManualTableModal,
    openTableOrdersModal,
    refreshTableSessionOrders,
  };
})(window);
