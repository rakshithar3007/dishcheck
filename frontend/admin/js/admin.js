/* ==========================================================================
   DISHCHECK ADMIN CONSOLE — Runtime Controller
   Connects exclusively to FastAPI + PostgreSQL backend (/api/v1/admin/*).
   Broadcasts live updates to customer website tabs via BroadcastChannel.
   ========================================================================== */

(() => {
  "use strict";

  const syncChannel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("dishcheck_sync") : null;

  const state = {
    user: null,
    permissions: new Set(),
    section: "dashboard",
    badges: {},
    dateRange: "30d",
    customStart: "",
    customEnd: "",
    dishes: [],
    categories: [],
  };

  const SECTION_TITLES = {
    dashboard: ["RESTAURANT CONTROL PANEL", "Dashboard Overview"],
    menu: ["MENU & AVAILABILITY", "Menu Management"],
    categories: ["MENU STRUCTURE", "Category Management"],
    orders: ["KITCHEN DISPATCH", "Order Management"],
    payments: ["GATEWAY VERIFIED LEDGER", "Payment Management"],
    reviews: ["DISHCHECK MODERATION", "Dish Reviews"],
    "google-reviews": ["EXTERNAL REPUTATION", "Google Restaurant Reviews"],
    customers: ["GUEST PROFILES", "Customer Directory"],
    inventory: ["STOCK & INGREDIENTS", "Inventory & Availability"],
    analytics: ["PERFORMANCE INSIGHTS", "Analytics & Reports"],
    content: ["STOREFRONT CMS", "Website Content"],
    staff: ["ACCESS GOVERNANCE", "Staff & Permissions"],
    settings: ["OPERATIONS & AUDIT TRAIL", "Settings & Audit Logs"],
  };

  function hasPerm(perm) {
    return !perm || state.permissions.has(perm);
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function formatMoney(v) {
    const num = Number(v || 0);
    return `₹${num.toLocaleString("en-IN", { minimumFractionDigits: 0, maximumFractionDigits: 2 })}`;
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });
    } catch (_) {
      return iso;
    }
  }

  function notifySync(reason) {
    try {
      if (syncChannel) syncChannel.postMessage({ type: "restaurant_updated", reason, at: Date.now() });
    } catch (_) {}
  }

  let toastTimer = null;
  function showToast(msg, isError = false) {
    const el = document.getElementById("adminToast");
    if (!el) return;
    el.textContent = msg;
    el.style.borderColor = isError ? "var(--danger)" : "var(--saffron)";
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
      el.hidden = true;
    }, 3600);
  }

  async function apiFetch(path, options = {}) {
    const res = await fetch(path, { credentials: "same-origin", ...options });
    if (res.status === 401) {
      window.location.href = "/admin/login";
      throw new Error("Session expired.");
    }
    const isJson = (res.headers.get("content-type") || "").includes("application/json");
    const data = isJson ? await res.json().catch(() => ({})) : await res.text();
    if (!res.ok) {
      const msg = (isJson && (data.detail || data.message)) || `Request failed (${res.status})`;
      throw new Error(msg);
    }
    return data;
  }

  /* ------------------------------------------------------------------------
     Modal Helper
     ------------------------------------------------------------------------ */
  const modal = {
    root: document.getElementById("admModal"),
    eyebrow: document.getElementById("admModalEyebrow"),
    title: document.getElementById("admModalTitle"),
    body: document.getElementById("admModalBody"),
    open(eyebrow, title, html) {
      this.eyebrow.textContent = eyebrow;
      this.title.textContent = title;
      this.body.innerHTML = html;
      this.root.hidden = false;
      this.root.setAttribute("aria-hidden", "false");
    },
    close() {
      this.root.hidden = true;
      this.root.setAttribute("aria-hidden", "true");
      this.body.innerHTML = "";
    },
  };

  document.getElementById("admModalBackdrop").addEventListener("click", () => modal.close());
  document.getElementById("admModalClose").addEventListener("click", () => modal.close());

  /* ------------------------------------------------------------------------
     Sidebar & Badges
     ------------------------------------------------------------------------ */
  async function refreshBadges() {
    try {
      const b = await apiFetch("/api/v1/admin/badges");
      state.badges = b;
      const bind = (id, count) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.hidden = !count;
        el.textContent = String(count);
      };
      bind("badgeOrders", b.pending_orders);
      bind("badgeReviews", b.pending_reviews);
      bind("badgeInventory", b.low_stock);
      bind("badgePayments", b.payment_issues);
    } catch (_) {}
  }

  function resolveInitialSection() {
    const seg = window.location.pathname.replace(/^\/admin\/?/, "").split("/")[0] || "dashboard";
    return SECTION_TITLES[seg] ? seg : "dashboard";
  }

  function navigateTo(section, push = true) {
    if (!SECTION_TITLES[section]) section = "dashboard";
    state.section = section;
    if (push) {
      window.history.pushState({ section }, "", `/admin/${section}`);
    }
    document.querySelectorAll("#sidebarNav .nav-item").forEach((btn) => {
      btn.classList.toggle("is-active", btn.dataset.section === section);
    });
    const [kicker, title] = SECTION_TITLES[section];
    document.getElementById("topbarKicker").textContent = kicker;
    document.getElementById("topbarTitle").textContent = title;
    closeMobileSidebar();
    renderSection(section);
  }

  function closeMobileSidebar() {
    document.getElementById("adminSidebar").classList.remove("is-mobile-open");
    document.getElementById("sidebarBackdrop").hidden = true;
  }

  /* ------------------------------------------------------------------------
     Section Renderers
     ------------------------------------------------------------------------ */
  async function renderSection(section) {
    const root = document.getElementById("adminContent");
    root.innerHTML = `<div class="adm-panel"><p class="mono">Loading ${escapeHtml(section)}…</p></div>`;
    try {
      switch (section) {
        case "dashboard":
          await renderDashboard(root);
          break;
        case "menu":
          await renderMenu(root);
          break;
        case "categories":
          await renderCategories(root);
          break;
        case "orders":
          await renderOrders(root);
          break;
        case "payments":
          await renderPayments(root);
          break;
        case "reviews":
          await renderReviews(root);
          break;
        case "google-reviews":
          await renderGoogleReviews(root);
          break;
        case "customers":
          await renderCustomers(root);
          break;
        case "inventory":
          await renderInventory(root);
          break;
        case "analytics":
          await renderAnalytics(root);
          break;
        case "content":
          await renderContent(root);
          break;
        case "staff":
          await renderStaff(root);
          break;
        case "settings":
          await renderSettings(root);
          break;
        default:
          await renderDashboard(root);
      }
      refreshBadges();
    } catch (err) {
      root.innerHTML = `<div class="admin-alert admin-alert--error">${escapeHtml(err.message)}</div>`;
    }
  }

  function dateFilterToolbar(onChangeReload) {
    return `
      <div class="toolbar">
        <div class="toolbar-filters">
          <select id="admDateRange" aria-label="Date range">
            <option value="today" ${state.dateRange === "today" ? "selected" : ""}>Today</option>
            <option value="7d" ${state.dateRange === "7d" ? "selected" : ""}>Last 7 Days</option>
            <option value="30d" ${state.dateRange === "30d" ? "selected" : ""}>Last 30 Days</option>
            <option value="custom" ${state.dateRange === "custom" ? "selected" : ""}>Custom Range</option>
          </select>
          <input type="date" id="admStartDate" value="${escapeHtml(state.customStart)}" ${state.dateRange !== "custom" ? "hidden" : ""} aria-label="Start date" />
          <input type="date" id="admEndDate" value="${escapeHtml(state.customEnd)}" ${state.dateRange !== "custom" ? "hidden" : ""} aria-label="End date" />
          <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" id="admApplyDateBtn">Refresh</button>
        </div>
      </div>
    `;
  }

  function bindDateToolbar(root, reloadFn) {
    const sel = root.querySelector("#admDateRange");
    const sIn = root.querySelector("#admStartDate");
    const eIn = root.querySelector("#admEndDate");
    const btn = root.querySelector("#admApplyDateBtn");
    if (!sel) return;
    sel.addEventListener("change", () => {
      state.dateRange = sel.value;
      sIn.hidden = state.dateRange !== "custom";
      eIn.hidden = state.dateRange !== "custom";
      if (state.dateRange !== "custom") reloadFn();
    });
    btn.addEventListener("click", () => {
      state.customStart = sIn.value;
      state.customEnd = eIn.value;
      reloadFn();
    });
  }

  function buildBarChart(series, valueKey, emptyMsg) {
    if (!series || !series.length) {
      return `<div class="chart-empty">${escapeHtml(emptyMsg)}</div>`;
    }
    const maxVal = Math.max(1, ...series.map((s) => Number(s[valueKey] || 0)));
    return `
      <div class="chart-bars">
        ${series
          .slice(-14)
          .map((pt) => {
            const val = Number(pt[valueKey] || 0);
            const hPct = Math.max(4, Math.round((val / maxVal) * 100));
            const shortLabel = pt.date.slice(5);
            return `
              <div class="chart-bar-col" title="${escapeHtml(pt.date)}: ${escapeHtml(String(val))}">
                <div class="chart-bar-fill" style="height:${hPct}%"></div>
                <span class="chart-bar-label mono">${escapeHtml(shortLabel)}</span>
              </div>
            `;
          })
          .join("")}
      </div>
    `;
  }

  /* ------------------------------------------------------------------------
     1 · Overview
     ------------------------------------------------------------------------ */
  async function renderDashboard(root) {
    const q = new URLSearchParams({ date_range: state.dateRange });
    if (state.dateRange === "custom" && state.customStart && state.customEnd) {
      q.set("start_date", state.customStart);
      q.set("end_date", state.customEnd);
    }
    const data = await apiFetch(`/api/v1/admin/dashboard?${q.toString()}`);
    const m = data.metrics;

    root.innerHTML = `
      ${dateFilterToolbar()}
      <section class="kpi-grid">
        <article class="kpi-card"><span class="kpi-card__label mono">TOTAL ORDERS</span><strong class="kpi-card__value">${m.total_orders}</strong><span class="kpi-card__sub">Today: ${m.todays_orders}</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">PENDING / COMPLETED</span><strong class="kpi-card__value">${m.pending_orders} / ${m.completed_orders}</strong><span class="kpi-card__sub">Live kitchen queue</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">TOTAL REVENUE</span><strong class="kpi-card__value kpi-card__value--gold">${formatMoney(m.total_revenue)}</strong><span class="kpi-card__sub">Live revenue only (excludes demo &amp; cancelled)</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">PAYMENTS (LIVE / DEMO)</span><strong class="kpi-card__value">${m.successful_payments} / ${m.demo_payments_count || 0}</strong><span class="kpi-card__sub">Live issues: ${m.failed_or_pending_payments} · Demo vol: ${formatMoney(m.demo_volume || 0)}</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">MENU ITEMS</span><strong class="kpi-card__value">${m.total_menu_items}</strong><span class="kpi-card__sub">${m.available_dishes} available · ${m.unavailable_dishes} off</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">DISHCHECK REVIEWS</span><strong class="kpi-card__value">${m.total_reviews}</strong><span class="kpi-card__sub">Avg approved ★ ${m.average_dish_rating}</span></article>
      </section>

      <section class="panel-grid-2">
        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Revenue Trend</h2><span class="pill mono">REAL DB SERIES</span></div>
          <div class="chart-box">${buildBarChart(data.chart_series, "revenue", "No completed revenue recorded in this date window yet.")}</div>
        </article>
        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Daily Order Volume</h2><span class="pill mono">REAL DB SERIES</span></div>
          <div class="chart-box">${buildBarChart(data.chart_series, "orders", "No customer orders placed in this date window yet.")}</div>
        </article>
      </section>

      <section class="panel-grid-2">
        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Popular Dishes</h2></div>
          ${
            data.popular_dishes.length
              ? `<div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Qty</th><th>Revenue</th></tr></thead><tbody>${data.popular_dishes
                  .map((d) => `<tr><td>${escapeHtml(d.name)}</td><td class="mono">${d.quantity}</td><td class="mono">${formatMoney(d.revenue)}</td></tr>`)
                  .join("")}</tbody></table></div>`
              : `<div class="chart-empty">No ordered dishes recorded for this range yet.</div>`
          }
        </article>

        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Availability Summary</h2><button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" id="dashGoMenu">Manage Menu →</button></div>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Price</th><th>Status</th></tr></thead><tbody>${data.availability_summary
            .slice(0, 8)
            .map(
              (d) =>
                `<tr><td>${escapeHtml(d.name)}</td><td class="mono">${formatMoney(d.price)}</td><td><span class="pill ${d.is_available ? "pill--ok" : "pill--danger"}">${d.is_available ? "AVAILABLE" : "UNAVAILABLE"}</span></td></tr>`
            )
            .join("")}</tbody></table></div>
        </article>
      </section>

      <section class="panel-grid-2">
        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Recent Orders</h2></div>
          ${
            data.recent_orders.length
              ? `<div class="table-wrap"><table class="adm-table"><thead><tr><th>Order ID</th><th>Guest</th><th>Amount</th><th>Status</th></tr></thead><tbody>${data.recent_orders
                  .map(
                    (o) =>
                      `<tr><td class="mono">${escapeHtml(o.id)}</td><td>${escapeHtml(o.customer_name)}</td><td class="mono">${formatMoney(o.total_amount)}</td><td><span class="pill pill--warn">${escapeHtml(o.status)}</span></td></tr>`
                  )
                  .join("")}</tbody></table></div>`
              : `<div class="chart-empty">No orders placed yet. Orders submitted from the customer menu appear here in real time.</div>`
          }
        </article>

        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Latest DishCheck Reviews</h2></div>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Guest</th><th>Rating</th><th>Status</th></tr></thead><tbody>${data.latest_reviews
            .map(
              (r) =>
                `<tr><td>${escapeHtml(r.dish_name)}</td><td>${escapeHtml(r.customer_name)}</td><td class="mono">★ ${r.overall_rating}</td><td><span class="pill ${r.moderation_status === "approved" ? "pill--ok" : "pill--ai"}">${escapeHtml(r.moderation_status)}</span></td></tr>`
            )
            .join("")}</tbody></table></div>
        </article>
      </section>
    `;

    bindDateToolbar(root, () => renderDashboard(root));
    root.querySelector("#dashGoMenu")?.addEventListener("click", () => navigateTo("menu"));
  }

  /* ------------------------------------------------------------------------
     2 · Menu Management (Full CRUD + Availability Switches)
     ------------------------------------------------------------------------ */
  async function renderMenu(root) {
    const [catData, dishData] = await Promise.all([
      apiFetch("/api/v1/admin/categories"),
      apiFetch("/api/v1/admin/dishes"),
    ]);
    state.categories = catData.items || [];
    state.dishes = dishData.items || [];

    const canWrite = hasPerm("menu.write");
    const canDelete = hasPerm("menu.delete");
    const canAvail = hasPerm("menu.availability");

    root.innerHTML = `
      <div class="toolbar">
        <div class="toolbar-filters">
          <input type="search" id="menuFilterQ" placeholder="Search dish or ingredient…" />
          <select id="menuFilterCat">
            <option value="">All Categories</option>
            ${state.categories.map((c) => `<option value="${escapeHtml(c.id)}">${escapeHtml(c.name)}</option>`).join("")}
          </select>
          <select id="menuFilterDiet">
            <option value="all">All Diets</option>
            <option value="veg">Vegetarian</option>
            <option value="nonveg">Non-Veg</option>
          </select>
          <select id="menuFilterAvail">
            <option value="all">All Availability</option>
            <option value="available">Available Only</option>
            <option value="unavailable">Unavailable Only</option>
          </select>
        </div>
        ${canWrite ? `<button type="button" class="adm-btn adm-btn--primary" id="addDishBtn">+ Add New Dish</button>` : ""}
      </div>

      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table" id="menuTable">
            <thead>
              <tr>
                <th>Dish</th>
                <th>Category</th>
                <th>Diet / Spice</th>
                <th>Price</th>
                <th>Availability</th>
                <th>Rating</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="menuTableBody"></tbody>
          </table>
        </div>
      </section>
    `;

    const tbody = root.querySelector("#menuTableBody");

    function drawRows() {
      const q = root.querySelector("#menuFilterQ").value.trim().toLowerCase();
      const catId = root.querySelector("#menuFilterCat").value;
      const diet = root.querySelector("#menuFilterDiet").value;
      const avail = root.querySelector("#menuFilterAvail").value;

      const filtered = state.dishes.filter((d) => {
        if (catId && d.category_id !== catId) return false;
        if (diet === "veg" && !d.is_veg) return false;
        if (diet === "nonveg" && d.is_veg) return false;
        if (avail === "available" && !d.is_available) return false;
        if (avail === "unavailable" && d.is_available) return false;
        if (q) {
          const hay = `${d.name} ${d.short_desc} ${(d.ingredients || []).join(" ")}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }
        return true;
      });

      tbody.innerHTML = filtered.length
        ? filtered
            .map(
              (d) => `
            <tr data-dish-row="${escapeHtml(d.id)}">
              <td>
                <div style="display:flex;align-items:center;gap:0.75rem;">
                  <img class="dish-thumb" src="${escapeHtml(d.image_url ? (d.image_url.startsWith("/") || d.image_url.startsWith("http") ? d.image_url : "/" + d.image_url) : "/public/images/ui/dish-fallback.webp")}" alt="${escapeHtml(d.name)}" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" />
                  <div>
                    <strong style="color:var(--cream)">${escapeHtml(d.name)}</strong>
                    <div class="mono" style="font-size:0.65rem;color:var(--cream-45)">${escapeHtml(d.id)}</div>
                  </div>
                </div>
              </td>
              <td>${escapeHtml(d.category_name)}</td>
              <td><span class="pill ${d.is_veg ? "pill--ok" : "pill--danger"}">${d.is_veg ? "VEG" : "NON-VEG"}</span> <span class="mono" style="font-size:0.72rem">${escapeHtml(d.spice_level)}</span></td>
              <td class="mono" style="color:var(--saffron-bright)">${formatMoney(d.price)}</td>
              <td>
                <label class="switch" title="Toggle dish availability immediately">
                  <input type="checkbox" class="js-avail-toggle" data-id="${escapeHtml(d.id)}" ${d.is_available ? "checked" : ""} ${!canAvail ? "disabled" : ""} />
                  <span class="switch__track"></span>
                  <span class="mono" style="font-size:0.68rem">${d.is_available ? "ON" : "OFF"}</span>
                </label>
              </td>
              <td class="mono">★ ${d.average_rating} (${d.review_count})</td>
              <td>
                <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
                  ${canWrite ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-edit-dish" data-id="${escapeHtml(d.id)}">Edit</button>` : ""}
                  ${canDelete ? `<button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-del-dish" data-id="${escapeHtml(d.id)}">Archive / Delete</button>` : ""}
                </div>
              </td>
            </tr>
          `
            )
            .join("")
        : `<tr><td colspan="7">No dishes match current filters.</td></tr>`;
    }

    drawRows();
    ["#menuFilterQ", "#menuFilterCat", "#menuFilterDiet", "#menuFilterAvail"].forEach((sel) => {
      root.querySelector(sel).addEventListener("input", drawRows);
      root.querySelector(sel).addEventListener("change", drawRows);
    });

    root.querySelector("#addDishBtn")?.addEventListener("click", () => openDishModal(null, () => renderMenu(root)));

    tbody.addEventListener("change", async (e) => {
      const toggle = e.target.closest(".js-avail-toggle");
      if (!toggle) return;
      const dishId = toggle.dataset.id;
      const nextVal = toggle.checked;
      try {
        await apiFetch(`/api/v1/admin/dishes/${encodeURIComponent(dishId)}/availability`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_available: nextVal }),
        });
        notifySync("dish_availability");
        showToast(`Availability updated (${nextVal ? "Available" : "Unavailable"}) and synced.`);
        await renderMenu(root);
      } catch (err) {
        toggle.checked = !nextVal;
        showToast(err.message, true);
      }
    });

    tbody.addEventListener("click", (e) => {
      const editBtn = e.target.closest(".js-edit-dish");
      if (editBtn) {
        const dish = state.dishes.find((d) => d.id === editBtn.dataset.id);
        if (dish) openDishModal(dish, () => renderMenu(root));
        return;
      }
      const delBtn = e.target.closest(".js-del-dish");
      if (delBtn) {
        const dish = state.dishes.find((d) => d.id === delBtn.dataset.id);
        if (dish) openDeleteDishModal(dish, () => renderMenu(root));
      }
    });
  }

  function openDishModal(dish, onSaved) {
    const isEdit = Boolean(dish);
    modal.open(
      isEdit ? "EDIT MENU DISH" : "NEW MENU DISH",
      isEdit ? dish.name : "Add New Dish",
      `
      <form id="dishForm" class="admin-form">
        <div class="form-grid">
          <label class="admin-field">
            <span class="mono">DISH NAME</span>
            <input type="text" name="name" required value="${escapeHtml(dish?.name || "")}" />
          </label>
          <label class="admin-field">
            <span class="mono">CATEGORY</span>
            <select name="category_id" required>
              ${state.categories
                .map(
                  (c) =>
                    `<option value="${escapeHtml(c.id)}" ${dish?.category_id === c.id ? "selected" : ""}>${escapeHtml(c.name)}</option>`
                )
                .join("")}
            </select>
          </label>
          <label class="admin-field">
            <span class="mono">PRICE (INR)</span>
            <input type="number" step="0.01" min="1" name="price" required value="${escapeHtml(dish?.price ?? "")}" />
          </label>
          <label class="admin-field">
            <span class="mono">SPICE LEVEL</span>
            <select name="spice_level">
              ${["Mild", "Mild-Medium", "Medium", "Medium-Hot", "Hot"]
                .map((sp) => `<option value="${sp}" ${dish?.spice_level === sp ? "selected" : ""}>${sp}</option>`)
                .join("")}
            </select>
          </label>
          <label class="admin-field admin-field--full">
            <span class="mono">IMAGE URL OR UPLOAD NEW FILE</span>
            <div style="display:flex;gap:0.75rem;align-items:center;flex-wrap:wrap;">
              <img id="dishImgPreview" src="${escapeHtml(dish?.image_url ? (dish.image_url.startsWith("/") || dish.image_url.startsWith("http") ? dish.image_url : "/" + dish.image_url) : "/public/images/ui/dish-fallback.webp")}" alt="Dish preview" onerror="this.onerror=null;this.src='/public/images/ui/dish-fallback.webp'" style="width:72px;height:72px;object-fit:cover;border-radius:10px;border:1px solid rgba(255,255,255,0.14);background:#17100c;" />
              <div style="flex:1 1 240px;display:flex;flex-direction:column;gap:0.45rem;">
                <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
                  <input type="text" name="image_url" id="dishImgUrlInput" placeholder="/public/images/dishes/... (leave blank for placeholder)" style="flex:1 1 220px;" value="${escapeHtml(dish?.image_url || "")}" />
                  <button type="button" class="adm-btn adm-btn--outline adm-btn--sm" id="dishImgClearBtn">Remove Image</button>
                </div>
                <input type="file" id="dishImgFileInput" accept="image/*" />
              </div>
            </div>
          </label>
          <label class="admin-field admin-field--full">
            <span class="mono">SHORT DESCRIPTION</span>
            <textarea name="short_desc" rows="2">${escapeHtml(dish?.short_desc || "")}</textarea>
          </label>
          <label class="admin-field admin-field--full">
            <span class="mono">DETAILED DESCRIPTION</span>
            <textarea name="detailed_desc" rows="3">${escapeHtml(dish?.detailed_desc || "")}</textarea>
          </label>
          <label class="admin-field">
            <span class="mono">PREPARATION TIME</span>
            <input type="text" name="prep_time" value="${escapeHtml(dish?.prep_time || "~15 min to order")}" />
          </label>
          <label class="admin-field">
            <span class="mono">PREPARATION METHOD</span>
            <input type="text" name="prep_method" value="${escapeHtml(dish?.prep_method || "")}" />
          </label>
          <label class="admin-field admin-field--full">
            <span class="mono">INGREDIENTS (COMMA SEPARATED)</span>
            <input type="text" name="ingredients" value="${escapeHtml((dish?.ingredients || []).join(", "))}" />
          </label>
          <label class="admin-field admin-field--full">
            <span class="mono">ALLERGENS (COMMA SEPARATED)</span>
            <input type="text" name="allergens" value="${escapeHtml((dish?.allergens || []).join(", "))}" />
          </label>
          <div class="admin-field admin-field--full" style="border-top:1px solid rgba(255,255,255,0.08);padding-top:0.85rem;margin-top:0.25rem;">
            <span class="mono" style="display:block;margin-bottom:0.5rem;">NUTRITIONAL INFORMATION (PER SERVING, OPTIONAL)</span>
            <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:0.65rem;">
              <label class="admin-field">
                <span class="mono">CALORIES (kcal)</span>
                <input type="number" step="0.1" min="0" name="calories_kcal" placeholder="e.g. 480" value="${dish?.nutrition_info?.calories_kcal ?? ""}" />
              </label>
              <label class="admin-field">
                <span class="mono">PROTEIN (g)</span>
                <input type="number" step="0.1" min="0" name="protein_g" placeholder="e.g. 26" value="${dish?.nutrition_info?.protein_g ?? ""}" />
              </label>
              <label class="admin-field">
                <span class="mono">SUGAR (g)</span>
                <input type="number" step="0.1" min="0" name="sugar_g" placeholder="e.g. 4.2" value="${dish?.nutrition_info?.sugar_g ?? ""}" />
              </label>
              <label class="admin-field">
                <span class="mono">SALT (g)</span>
                <input type="number" step="0.1" min="0" name="salt_g" placeholder="e.g. 1.4" value="${dish?.nutrition_info?.salt_g ?? ""}" />
              </label>
              <label class="admin-field">
                <span class="mono">SERVING SIZE</span>
                <input type="text" name="serving_size" placeholder="e.g. 1 bowl (~350g)" value="${escapeHtml(dish?.nutrition_info?.serving_size || "")}" />
              </label>
            </div>
          </div>
          <label class="admin-check">
            <input type="checkbox" name="is_veg" ${dish ? (dish.is_veg ? "checked" : "") : "checked"} />
            <span>Vegetarian dish</span>
          </label>
          <label class="admin-check">
            <input type="checkbox" name="is_available" ${dish ? (dish.is_available ? "checked" : "") : "checked"} />
            <span>Available for customer ordering</span>
          </label>
          <label class="admin-check">
            <input type="checkbox" name="is_featured" ${dish?.is_featured ? "checked" : ""} />
            <span>Featured on homepage</span>
          </label>
        </div>
        <div id="dishFormErr" class="admin-alert admin-alert--error" hidden></div>
        <div style="display:flex;justify-content:flex-end;gap:0.75rem;">
          <button type="button" class="adm-btn adm-btn--outline" id="dishCancelBtn">Cancel</button>
          <button type="submit" class="adm-btn adm-btn--primary">${isEdit ? "Save Changes" : "Create Dish"}</button>
        </div>
      </form>
      `
    );

    const form = document.getElementById("dishForm");
    const errBox = document.getElementById("dishFormErr");
    document.getElementById("dishCancelBtn").addEventListener("click", () => modal.close());

    const previewImg = document.getElementById("dishImgPreview");
    const urlInput = document.getElementById("dishImgUrlInput");
    const syncPreview = (val) => {
      const clean = (val || "").trim();
      previewImg.src = clean ? (clean.startsWith("/") || clean.startsWith("http") ? clean : "/" + clean) : "/public/images/ui/dish-fallback.webp";
    };
    urlInput.addEventListener("input", () => syncPreview(urlInput.value));
    document.getElementById("dishImgClearBtn").addEventListener("click", () => {
      urlInput.value = "";
      syncPreview("");
    });

    document.getElementById("dishImgFileInput").addEventListener("change", async (e) => {
      const f = e.target.files?.[0];
      if (!f) return;
      const objUrl = URL.createObjectURL(f);
      previewImg.src = objUrl;
      const fd = new FormData();
      fd.append("file", f);
      try {
        const uploaded = await apiFetch("/api/v1/admin/uploads/image", { method: "POST", body: fd });
        urlInput.value = uploaded.url;
        syncPreview(uploaded.url);
        showToast("Dish image uploaded.");
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });

    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      errBox.hidden = true;
      const fd = new FormData(form);
      const splitCsv = (s) =>
        String(s || "")
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean);

      const toNumOrNull = (v) => {
        const s = String(v ?? "").trim();
        if (!s) return null;
        const n = parseFloat(s);
        return Number.isFinite(n) && n >= 0 ? n : null;
      };
      const cal = toNumOrNull(fd.get("calories_kcal"));
      const prot = toNumOrNull(fd.get("protein_g"));
      const sug = toNumOrNull(fd.get("sugar_g"));
      const salt = toNumOrNull(fd.get("salt_g"));
      const servingSize = String(fd.get("serving_size") || "").trim() || null;
      const hasAnyNutrition = cal !== null || prot !== null || sug !== null || salt !== null;

      const body = {
        name: fd.get("name"),
        category_id: fd.get("category_id"),
        price: parseFloat(fd.get("price")),
        spice_level: fd.get("spice_level"),
        image_url: fd.get("image_url"),
        short_desc: fd.get("short_desc"),
        detailed_desc: fd.get("detailed_desc"),
        prep_time: fd.get("prep_time"),
        prep_method: fd.get("prep_method"),
        ingredients: splitCsv(fd.get("ingredients")),
        allergens: splitCsv(fd.get("allergens")),
        is_veg: form.querySelector('[name="is_veg"]').checked,
        is_available: form.querySelector('[name="is_available"]').checked,
        is_featured: form.querySelector('[name="is_featured"]').checked,
        nutrition_info: hasAnyNutrition
          ? {
              calories_kcal: cal,
              protein_g: prot,
              sugar_g: sug,
              salt_g: salt,
              serving_size: servingSize,
            }
          : null,
      };

      try {
        if (isEdit) {
          await apiFetch(`/api/v1/admin/dishes/${encodeURIComponent(dish.id)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
        } else {
          await apiFetch("/api/v1/admin/dishes", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
        }
        modal.close();
        notifySync("menu_updated");
        showToast(isEdit ? "Dish updated in PostgreSQL & synced." : "New dish added to menu.");
        await onSaved();
      } catch (err) {
        errBox.textContent = err.message;
        errBox.hidden = false;
      }
    });
  }

  function openDeleteDishModal(dish, onDone) {
    modal.open(
      "CONFIRM ARCHIVE / DELETE",
      `Remove "${dish.name}"?`,
      `
      <p style="color:var(--cream-70);">
        ${
          dish.historical_order_count > 0
            ? `This dish appears in ${dish.historical_order_count} historical order line(s), so DishCheck will archive it to preserve historical receipts and analytics.`
            : "Confirm archiving or permanently removing this dish from the menu."
        }
      </p>
      <div style="display:flex;justify-content:flex-end;gap:0.75rem;flex-wrap:wrap;">
        <button type="button" class="adm-btn adm-btn--outline" id="delCancel">Cancel</button>
        <button type="button" class="adm-btn adm-btn--danger" id="delConfirmArchive">Archive Dish</button>
        ${
          dish.historical_order_count === 0
            ? `<button type="button" class="adm-btn adm-btn--danger" id="delConfirmHard">Permanently Delete</button>`
            : ""
        }
      </div>
      `
    );
    document.getElementById("delCancel").addEventListener("click", () => modal.close());
    document.getElementById("delConfirmArchive").addEventListener("click", async () => {
      await apiFetch(`/api/v1/admin/dishes/${encodeURIComponent(dish.id)}?force_archive=true`, { method: "DELETE" });
      modal.close();
      notifySync("dish_archived");
      showToast("Dish archived safely.");
      await onDone();
    });
    document.getElementById("delConfirmHard")?.addEventListener("click", async () => {
      await apiFetch(`/api/v1/admin/dishes/${encodeURIComponent(dish.id)}?force_archive=false`, { method: "DELETE" });
      modal.close();
      notifySync("dish_deleted");
      showToast("Dish permanently deleted.");
      await onDone();
    });
  }

  /* ------------------------------------------------------------------------
     3 · Category Management
     ------------------------------------------------------------------------ */
  async function renderCategories(root) {
    const data = await apiFetch("/api/v1/admin/categories");
    state.categories = data.items || [];
    const canWrite = hasPerm("categories.write");

    root.innerHTML = `
      <div class="toolbar">
        <p style="color:var(--cream-70)">Reorder, enable/disable, or edit categories. Changes update the live customer menu tabs.</p>
        ${canWrite ? `<button type="button" class="adm-btn adm-btn--primary" id="addCatBtn">+ Create Category</button>` : ""}
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Order</th><th>Category</th><th>Dishes</th><th>Status</th><th>Actions</th></tr></thead>
            <tbody id="catBody">
              ${state.categories
                .map(
                  (c, idx) => `
                <tr>
                  <td class="mono">
                    ${idx + 1}
                    ${
                      canWrite
                        ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-cat-up" data-idx="${idx}" ${idx === 0 ? "disabled" : ""}>↑</button>
                           <button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-cat-down" data-idx="${idx}" ${idx === state.categories.length - 1 ? "disabled" : ""}>↓</button>`
                        : ""
                    }
                  </td>
                  <td>
                    <strong style="color:var(--cream)">${escapeHtml(c.name)}</strong>
                    <div style="font-size:0.78rem;color:var(--cream-45)">${escapeHtml(c.description)}</div>
                  </td>
                  <td class="mono">${c.dish_count}</td>
                  <td><span class="pill ${c.is_active ? "pill--ok" : "pill--warn"}">${c.is_active ? "ENABLED" : "DISABLED"}</span></td>
                  <td>
                    ${
                      canWrite
                        ? `<div style="display:flex;gap:0.4rem;">
                            <button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-cat-edit" data-id="${escapeHtml(c.id)}">Edit</button>
                            <button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-cat-del" data-id="${escapeHtml(c.id)}">Delete</button>
                          </div>`
                        : "—"
                    }
                  </td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;

    root.querySelector("#addCatBtn")?.addEventListener("click", () => openCategoryModal(null, () => renderCategories(root)));

    root.querySelectorAll(".js-cat-edit").forEach((btn) => {
      btn.addEventListener("click", () => {
        const cat = state.categories.find((c) => c.id === btn.dataset.id);
        if (cat) openCategoryModal(cat, () => renderCategories(root));
      });
    });

    root.querySelectorAll(".js-cat-del").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const cat = state.categories.find((c) => c.id === btn.dataset.id);
        if (!cat) return;
        const others = state.categories.filter((c) => c.id !== cat.id);
        modal.open(
          "DELETE CATEGORY",
          `Delete "${cat.name}"?`,
          `
          <p style="color:var(--cream-70);">This category has ${cat.dish_count} active dish(es).</p>
          ${
            cat.dish_count > 0
              ? `<label class="admin-field"><span class="mono">REASSIGN DISHES TO</span><select id="catReassignSel">${others
                  .map((o) => `<option value="${escapeHtml(o.id)}">${escapeHtml(o.name)}</option>`)
                  .join("")}</select></label>`
              : ""
          }
          <div style="display:flex;justify-content:flex-end;gap:0.65rem;">
            <button type="button" class="adm-btn adm-btn--outline" id="catDelCancel">Cancel</button>
            <button type="button" class="adm-btn adm-btn--danger" id="catDelConfirm">Confirm Delete</button>
          </div>
          `
        );
        document.getElementById("catDelCancel").addEventListener("click", () => modal.close());
        document.getElementById("catDelConfirm").addEventListener("click", async () => {
          try {
            const reassign = document.getElementById("catReassignSel")?.value || "";
            const url = reassign
              ? `/api/v1/admin/categories/${encodeURIComponent(cat.id)}?reassign_to=${encodeURIComponent(reassign)}`
              : `/api/v1/admin/categories/${encodeURIComponent(cat.id)}`;
            await apiFetch(url, { method: "DELETE" });
            modal.close();
            notifySync("category_deleted");
            showToast("Category updated.");
            await renderCategories(root);
          } catch (err) {
            showToast(err.message, true);
          }
        });
      });
    });

    const move = async (idx, delta) => {
      const ids = state.categories.map((c) => c.id);
      const target = idx + delta;
      [ids[idx], ids[target]] = [ids[target], ids[idx]];
      await apiFetch("/api/v1/admin/categories/reorder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ordered_ids: ids }),
      });
      notifySync("categories_reordered");
      await renderCategories(root);
    };
    root.querySelectorAll(".js-cat-up").forEach((b) => b.addEventListener("click", () => move(parseInt(b.dataset.idx, 10), -1)));
    root.querySelectorAll(".js-cat-down").forEach((b) => b.addEventListener("click", () => move(parseInt(b.dataset.idx, 10), 1)));
  }

  function openCategoryModal(cat, onSaved) {
    const isEdit = Boolean(cat);
    modal.open(
      "CATEGORY",
      isEdit ? `Edit ${cat.name}` : "Create Category",
      `
      <form id="catForm" class="admin-form">
        <label class="admin-field"><span class="mono">CATEGORY NAME</span><input type="text" name="name" required value="${escapeHtml(cat?.name || "")}" /></label>
        <label class="admin-field"><span class="mono">DESCRIPTION</span><textarea name="description" rows="2">${escapeHtml(cat?.description || "")}</textarea></label>
        <label class="admin-field"><span class="mono">IMAGE URL</span><input type="text" name="image_url" value="${escapeHtml(cat?.image_url || "")}" /></label>
        <label class="admin-check"><input type="checkbox" name="is_active" ${cat ? (cat.is_active ? "checked" : "") : "checked"} /><span>Category enabled on website</span></label>
        <div style="display:flex;justify-content:flex-end;gap:0.75rem;">
          <button type="button" class="adm-btn adm-btn--outline" id="catCancel">Cancel</button>
          <button type="submit" class="adm-btn adm-btn--primary">${isEdit ? "Save Category" : "Create"}</button>
        </div>
      </form>
      `
    );
    document.getElementById("catCancel").addEventListener("click", () => modal.close());
    document.getElementById("catForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      const body = {
        name: f.name.value,
        description: f.description.value,
        image_url: f.image_url.value,
        is_active: f.is_active.checked,
      };
      if (isEdit) {
        await apiFetch(`/api/v1/admin/categories/${encodeURIComponent(cat.id)}`, {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
      } else {
        await apiFetch("/api/v1/admin/categories", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
      }
      modal.close();
      notifySync("category_saved");
      showToast("Category saved.");
      await onSaved();
    });
  }

  /* ------------------------------------------------------------------------
     4 · Orders Management
     ------------------------------------------------------------------------ */
  async function renderOrders(root) {
    root.innerHTML = `
      <div class="toolbar">
        <div class="toolbar-filters">
          <input type="search" id="ordQ" placeholder="Order ID, customer, dish…" />
          <select id="ordStatus">
            <option value="">All Order Statuses</option>
            <option value="pending">Pending</option>
            <option value="accepted">Accepted</option>
            <option value="preparing">Preparing</option>
            <option value="ready">Ready</option>
            <option value="completed">Completed</option>
            <option value="cancelled">Cancelled</option>
          </select>
          <select id="ordPayStatus">
            <option value="">All Payment Statuses</option>
            <option value="successful">Successful (Live)</option>
            <option value="paid">Paid (Offline)</option>
            <option value="demo_success">Demo Success</option>
            <option value="demo_failed">Demo Failed</option>
            <option value="pending">Pending</option>
            <option value="failed">Failed</option>
            <option value="refunded">Refunded</option>
          </select>
          <label class="admin-check"><input type="checkbox" id="ordToday" /><span>Today only</span></label>
          <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" id="ordRefreshBtn">Apply</button>
        </div>
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead>
              <tr><th>Order ID</th><th>Customer</th><th>Table</th><th>Dishes</th><th>Qty</th><th>Date</th><th>Subtotal</th><th>Tax</th><th>Final</th><th>Payment</th><th>Kitchen Status</th></tr>
            </thead>
            <tbody id="ordBody"></tbody>
          </table>
        </div>
      </section>
    `;

    const loadOrders = async () => {
      const q = new URLSearchParams();
      if (root.querySelector("#ordQ").value.trim()) q.set("q", root.querySelector("#ordQ").value.trim());
      if (root.querySelector("#ordStatus").value) q.set("status", root.querySelector("#ordStatus").value);
      if (root.querySelector("#ordPayStatus").value) q.set("payment_status", root.querySelector("#ordPayStatus").value);
      if (root.querySelector("#ordToday").checked) q.set("today_only", "true");

      const data = await apiFetch(`/api/v1/admin/orders?${q.toString()}`);
      const items = data.items || [];
      const tbody = root.querySelector("#ordBody");
      tbody.innerHTML = items.length
        ? items
            .map(
              (o) => `
            <tr data-order-id="${escapeHtml(o.id)}" style="cursor:pointer;">
              <td class="mono" style="color:var(--saffron-bright)">${escapeHtml(o.id)}</td>
              <td>${escapeHtml(o.customer_name)}</td>
              <td class="mono">${escapeHtml(o.table_number)}</td>
              <td>${escapeHtml(o.items_summary)}</td>
              <td class="mono">${o.total_quantity}</td>
              <td class="mono" style="font-size:0.74rem">${escapeHtml(formatDate(o.created_at))}</td>
              <td class="mono">${formatMoney(o.subtotal)}</td>
              <td class="mono">${formatMoney(o.tax_amount)}</td>
              <td class="mono" style="color:var(--cream)">${formatMoney(o.total_amount)}</td>
              <td><div class="mono" style="font-size:0.68rem;color:var(--cream-45);margin-bottom:0.2rem;">${escapeHtml((o.payment_method || "").toUpperCase())}</div><span class="pill ${o.payment_status === "successful" || o.payment_status === "paid" ? "pill--ok" : o.payment_status === "demo_success" ? "pill--ai" : o.payment_status.includes("failed") ? "pill--danger" : "pill--warn"}">${o.payment_mode === "demo" ? "DEMO · " : ""}${escapeHtml(o.payment_status)}</span></td>
              <td><span class="pill ${o.status === "completed" ? "pill--ok" : o.status === "cancelled" ? "pill--danger" : "pill--warn"}">${escapeHtml(o.status)}</span></td>
            </tr>
          `
            )
            .join("")
        : `<tr><td colspan="11">No orders found matching filters.</td></tr>`;

      tbody.querySelectorAll("tr[data-order-id]").forEach((tr) => {
        tr.addEventListener("click", () => openOrderDetail(tr.dataset.orderId, loadOrders));
      });
    };

    root.querySelector("#ordRefreshBtn").addEventListener("click", loadOrders);
    root.querySelector("#ordStatus").addEventListener("change", loadOrders);
    root.querySelector("#ordPayStatus").addEventListener("change", loadOrders);
    root.querySelector("#ordToday").addEventListener("change", loadOrders);
    await loadOrders();
  }

  async function openOrderDetail(orderId, reloadFn) {
    const o = await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(orderId)}`);
    const canUpdate = hasPerm("orders.update");
    modal.open(
      "ORDER DETAIL",
      `Order ${o.id}`,
      `
      <div class="form-grid">
        <div><span class="eyebrow mono">CUSTOMER &amp; PREP</span><p>${escapeHtml(o.customer_name)} (${escapeHtml(o.table_number)}) · Est. ${escapeHtml(o.estimated_prep_time || "20–25 mins")}</p>${o.customer?.phone ? `<p class="mono" style="font-size:0.78rem">${escapeHtml(o.customer.phone)}</p>` : ""}</div>
        <div>
          <span class="eyebrow mono">SEPARATE KITCHEN &amp; PAYMENT STATUS</span>
          <p>Kitchen: <span class="pill pill--warn">${escapeHtml(o.status)}</span> · Payment (${escapeHtml((o.payment_method || "").toUpperCase())}): <span class="pill ${o.payment_status === "successful" || o.payment_status === "paid" ? "pill--ok" : o.payment_status === "demo_success" ? "pill--ai" : "pill--warn"}">${o.payment_mode === "demo" ? "DEMO · " : ""}${escapeHtml(o.payment_status)}</span></p>
          ${o.transaction_ref ? `<p class="mono" style="font-size:0.74rem;margin-top:0.25rem;color:var(--cream-45)">Ref: ${escapeHtml(o.transaction_ref)}</p>` : ""}
        </div>
      </div>
      <div class="table-wrap">
        <table class="adm-table">
          <thead><tr><th>Dish</th><th>Unit</th><th>Qty</th><th>Line Total</th></tr></thead>
          <tbody>${o.items.map((it) => `<tr><td>${escapeHtml(it.name)}</td><td class="mono">${formatMoney(it.unit_price)}</td><td class="mono">${it.quantity}</td><td class="mono">${formatMoney(it.line_total)}</td></tr>`).join("")}</tbody>
        </table>
      </div>
      <div style="display:flex;justify-content:space-between;border-top:1px solid var(--cream-12);padding-top:0.75rem;" class="mono">
        <span>Subtotal: ${formatMoney(o.subtotal)} · Tax: ${formatMoney(o.tax_amount)}</span>
        <strong style="color:var(--saffron-bright)">Total: ${formatMoney(o.total_amount)}</strong>
      </div>
      ${
        canUpdate && o.allowed_next_statuses.length
          ? `<div style="display:flex;flex-wrap:wrap;gap:0.5rem;align-items:center;">
              <span class="eyebrow mono" style="margin-right:0.4rem;">UPDATE STATUS:</span>
              ${o.allowed_next_statuses
                .map(
                  (st) =>
                    `<button type="button" class="adm-btn ${st === "cancelled" ? "adm-btn--danger" : "adm-btn--primary"} adm-btn--sm mono js-ord-transition" data-next="${escapeHtml(st)}">${escapeHtml(st.toUpperCase())}</button>`
                )
                .join("")}
            </div>`
          : ""
      }
      ${
        canUpdate && (o.payment_method === "cod" || o.payment_method === "pay_at_table") && o.payment_status === "pending"
          ? `<div style="display:flex;align-items:center;gap:0.65rem;flex-wrap:wrap;">
              <span class="eyebrow mono">CASH / TABLE SETTLEMENT:</span>
              <button type="button" class="adm-btn adm-btn--primary adm-btn--sm mono" id="ordCollectCashBtn">Mark Offline Cash Collected (Paid)</button>
            </div>`
          : ""
      }
      <div>
        <span class="eyebrow mono">ASSOCIATED CUSTOMER REVIEWS (${(o.reviews || []).length})</span>
        ${
          (o.reviews || []).length
            ? `<ul style="list-style:none;margin-top:0.4rem;display:flex;flex-direction:column;gap:0.35rem;font-size:0.82rem;color:var(--cream-70);">
                ${o.reviews
                  .map(
                    (r) =>
                      `<li><strong>${escapeHtml(r.dish_name)}</strong> · Overall: ${r.overall_rating !== null && r.overall_rating !== undefined ? `${r.overall_rating}★` : "Not provided"} · <span class="pill">${escapeHtml(r.moderation_status)}</span> ${r.comment ? `— “${escapeHtml(r.comment)}”` : ""}</li>`
                  )
                  .join("")}
              </ul>`
            : `<p style="font-size:0.8rem;color:var(--cream-45);margin-top:0.25rem;">No dish reviews submitted for this order yet.</p>`
        }
      </div>
      <div>
        <span class="eyebrow mono">STATUS HISTORY</span>
        <ul style="list-style:none;margin-top:0.4rem;display:flex;flex-direction:column;gap:0.35rem;font-size:0.82rem;color:var(--cream-70);">
          ${(o.status_history || []).map((h) => `<li><span class="mono">${escapeHtml(h.status.toUpperCase())}</span> · ${escapeHtml(formatDate(h.at))} · by ${escapeHtml(h.by)} — ${escapeHtml(h.note || "")}</li>`).join("")}
        </ul>
      </div>
      `
    );

    modal.body.querySelector("#ordCollectCashBtn")?.addEventListener("click", async () => {
      try {
        await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(o.id)}/collect-cash`, { method: "POST" });
        showToast(`Cash / Table payment marked PAID for order ${o.id}.`);
        modal.close();
        await reloadFn();
        refreshBadges();
      } catch (err) {
        showToast(err.message, true);
      }
    });

    modal.body.querySelectorAll(".js-ord-transition").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(o.id)}/status`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: btn.dataset.next }),
          });
          showToast(`Order ${o.id} updated to ${btn.dataset.next}.`);
          modal.close();
          await reloadFn();
          refreshBadges();
        } catch (err) {
          showToast(err.message, true);
        }
      });
    });
  }

  /* ------------------------------------------------------------------------
     5 · Payments Management
     ------------------------------------------------------------------------ */
  async function renderPayments(root) {
    root.innerHTML = `
      <div class="toolbar">
        <div class="toolbar-filters">
          <select id="payModeF"><option value="">All Modes</option><option value="demo">Demo Mode Only</option><option value="razorpay">Live / Gateway</option></select>
          <select id="payStatusF"><option value="">All Statuses</option><option value="demo_success">Demo Success</option><option value="demo_failed">Demo Failed</option><option value="pending">Pending</option><option value="paid">Paid (Offline)</option><option value="successful">Successful (Live)</option><option value="failed">Failed (Live)</option><option value="refunded">Refunded</option></select>
          <select id="payMethodF"><option value="">All Methods</option><option value="upi">UPI</option><option value="card">Card</option><option value="netbanking">Net Banking</option><option value="pay_at_table">Pay at Table</option><option value="cod">Cash on Delivery</option></select>
        </div>
        <span class="pill pill--ai mono">DEMO TRANSACTIONS EXCLUDED FROM LIVE REVENUE</span>
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Payment ID</th><th>Order ID</th><th>Customer</th><th>Mode</th><th>Method</th><th>Transaction Ref</th><th>Amount</th><th>Date</th><th>Status</th><th>Action</th></tr></thead>
            <tbody id="payBody"></tbody>
          </table>
        </div>
      </section>
    `;

    const loadPays = async () => {
      const q = new URLSearchParams();
      if (root.querySelector("#payModeF").value) q.set("payment_mode", root.querySelector("#payModeF").value);
      if (root.querySelector("#payStatusF").value) q.set("status", root.querySelector("#payStatusF").value);
      if (root.querySelector("#payMethodF").value) q.set("method", root.querySelector("#payMethodF").value);
      const data = await apiFetch(`/api/v1/admin/payments?${q.toString()}`);
      const items = data.items || [];
      const canRefund = hasPerm("payments.refund");
      root.querySelector("#payBody").innerHTML = items.length
        ? items
            .map(
              (p) => `
            <tr>
              <td class="mono">${escapeHtml(p.id)}</td>
              <td class="mono">${escapeHtml(p.order_id)}</td>
              <td>${escapeHtml(p.customer_name)}</td>
              <td><span class="pill ${p.is_demo ? "pill--ai" : "pill--ok"}">${p.is_demo ? "DEMO" : "LIVE"}</span></td>
              <td class="mono">${escapeHtml(p.payment_method.toUpperCase())}</td>
              <td class="mono" style="font-size:0.74rem">${escapeHtml(p.transaction_ref)}</td>
              <td class="mono">${formatMoney(p.amount)}</td>
              <td class="mono" style="font-size:0.74rem">${escapeHtml(formatDate(p.created_at))}</td>
              <td><span class="pill ${p.status === "successful" || p.status === "paid" ? "pill--ok" : p.status === "demo_success" ? "pill--ai" : p.status.includes("failed") ? "pill--danger" : "pill--warn"}">${escapeHtml(p.status)}</span></td>
              <td>${!p.is_demo && canRefund && p.status === "successful" && p.verified_by_gateway ? `<button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-refund" data-id="${escapeHtml(p.id)}">Refund</button>` : p.is_demo ? `<span class="mono" style="font-size:0.68rem;color:var(--cream-45)">Simulated</span>` : "—"}</td>
            </tr>
          `
            )
            .join("")
        : `<tr><td colspan="10">No payment records recorded yet.</td></tr>`;

      root.querySelectorAll(".js-refund").forEach((btn) => {
        btn.addEventListener("click", async () => {
          const reason = window.prompt("Enter verified refund reason:");
          if (!reason) return;
          try {
            await apiFetch(`/api/v1/admin/payments/${encodeURIComponent(btn.dataset.id)}/refund`, {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ reason }),
            });
            showToast("Refund processed via gateway.");
            await loadPays();
          } catch (err) {
            showToast(err.message, true);
          }
        });
      });
    };

    root.querySelector("#payModeF").addEventListener("change", loadPays);
    root.querySelector("#payStatusF").addEventListener("change", loadPays);
    root.querySelector("#payMethodF").addEventListener("change", loadPays);
    await loadPays();
  }

  /* ------------------------------------------------------------------------
     6 · DishCheck Customer Reviews Moderation
     ------------------------------------------------------------------------ */
  async function renderReviews(root) {
    root.innerHTML = `
      <section class="kpi-grid" id="revOverviewKpis"></section>

      <div class="toolbar">
        <div class="toolbar-filters">
          <input type="search" id="revDishQ" placeholder="Search review ID, order ID, dish, guest…" />
          <select id="revRatingF"><option value="">All Overall Ratings</option><option value="5">5 ★</option><option value="4">4 ★</option><option value="3">3 ★</option><option value="2">2 ★</option><option value="1">1 ★</option></select>
          <select id="revStatusF"><option value="">All Statuses</option><option value="pending">Pending</option><option value="approved">Approved</option><option value="rejected">Rejected</option><option value="flagged">Flagged</option></select>
        </div>
        <span class="pill pill--ai mono">ONLY APPROVED REVIEWS ENTER PUBLIC SITE &amp; RAG</span>
      </div>

      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead>
              <tr>
                <th>Review / Order</th>
                <th>Dish</th>
                <th>Customer</th>
                <th>Overall</th>
                <th>Taste</th>
                <th>Pres.</th>
                <th>Portion</th>
                <th>Value</th>
                <th>Written Feedback</th>
                <th>Submitted</th>
                <th>Status</th>
                <th>Actions</th>
              </tr>
            </thead>
            <tbody id="revBody"></tbody>
          </table>
        </div>
      </section>

      <section class="panel-grid-2" id="revAnalyticsGrid"></section>
    `;

    const fmtRatingCell = (val) =>
      val !== null && val !== undefined
        ? `<span class="mono" style="color:var(--saffron-bright)">${val} ★</span>`
        : `<span style="color:var(--cream-45);font-style:italic;font-size:0.75rem;">Not provided</span>`;

    const canMod = hasPerm("reviews.moderate");
    const loadReviews = async () => {
      const q = new URLSearchParams();
      if (root.querySelector("#revDishQ").value.trim()) q.set("dish_q", root.querySelector("#revDishQ").value.trim());
      if (root.querySelector("#revRatingF").value) q.set("rating", root.querySelector("#revRatingF").value);
      if (root.querySelector("#revStatusF").value) q.set("moderation_status", root.querySelector("#revStatusF").value);

      const data = await apiFetch(`/api/v1/admin/reviews?${q.toString()}`);
      const ov = data.overview || {};
      const an = data.analytics || {};
      const items = data.items || [];

      root.querySelector("#revOverviewKpis").innerHTML = `
        <article class="kpi-card"><span class="kpi-card__label mono">TOTAL REVIEWS</span><strong class="kpi-card__value">${ov.total_reviews || 0}</strong><span class="kpi-card__sub">${ov.rated_reviews_count || 0} with overall rating</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">PENDING MODERATION</span><strong class="kpi-card__value" style="color:var(--saffron-bright)">${ov.pending_reviews || 0}</strong><span class="kpi-card__sub">Awaiting approval</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">APPROVED REVIEWS</span><strong class="kpi-card__value" style="color:var(--mint)">${ov.approved_reviews || 0}</strong><span class="kpi-card__sub">Visible publicly &amp; AI</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">REJECTED / FLAGGED</span><strong class="kpi-card__value">${ov.rejected_reviews || 0} / ${ov.flagged_reviews || 0}</strong><span class="kpi-card__sub">Hidden from public view</span></article>
        <article class="kpi-card"><span class="kpi-card__label mono">AVG OVERALL RATING</span><strong class="kpi-card__value kpi-card__value--gold">${ov.rated_reviews_count ? `${ov.average_overall_rating} ★` : "—"}</strong><span class="kpi-card__sub">Excludes unrated fields</span></article>
      `;

      root.querySelector("#revBody").innerHTML = items.length
        ? items
            .map(
              (r) => `
            <tr>
              <td class="mono" style="font-size:0.7rem;">
                <div>${escapeHtml(r.id.slice(0, 12))}</div>
                <div style="color:var(--cream-45)">${r.order_id ? `Ord: ${escapeHtml(r.order_id)}` : "Standalone"}</div>
              </td>
              <td><strong style="color:var(--cream)">${escapeHtml(r.dish_name)}</strong></td>
              <td>${escapeHtml(r.customer_name)}${r.customer_id ? `<div class="mono" style="font-size:0.66rem;color:var(--cream-45)">${escapeHtml(r.customer_id.slice(0, 10))}</div>` : ""}</td>
              <td>${fmtRatingCell(r.overall_rating)}</td>
              <td>${fmtRatingCell(r.taste_rating)}</td>
              <td>${fmtRatingCell(r.presentation_rating)}</td>
              <td>${fmtRatingCell(r.portion_rating)}</td>
              <td>${fmtRatingCell(r.value_rating)}</td>
              <td style="max-width:240px;">${r.comment ? escapeHtml(r.comment) : `<span style="color:var(--cream-45);font-style:italic;">Not provided</span>`}</td>
              <td class="mono" style="font-size:0.7rem">${escapeHtml(formatDate(r.created_at))}</td>
              <td>
                <span class="pill ${r.moderation_status === "approved" ? "pill--ok" : r.moderation_status === "rejected" ? "pill--danger" : "pill--ai"}">${escapeHtml(r.moderation_status)}</span>
                ${r.moderated_by ? `<div class="mono" style="font-size:0.64rem;color:var(--cream-45);margin-top:0.2rem;">by ${escapeHtml(r.moderated_by)}</div>` : ""}
              </td>
              <td>
                <div style="display:flex;gap:0.32rem;flex-wrap:wrap;">
                  <button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-rev-view" data-id="${escapeHtml(r.id)}">View</button>
                  ${
                    canMod
                      ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-mod" data-id="${escapeHtml(r.id)}" data-st="approved">Approve</button>
                         <button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-mod" data-id="${escapeHtml(r.id)}" data-st="rejected">Reject</button>
                         <button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-mod" data-id="${escapeHtml(r.id)}" data-st="flagged">Flag</button>
                         <button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-rev-del" data-id="${escapeHtml(r.id)}">Delete</button>`
                      : ""
                  }
                </div>
              </td>
            </tr>
          `
            )
            .join("")
        : `<tr><td colspan="12">No reviews match current filters.</td></tr>`;

      const dist = an.rating_distribution || {};
      const maxDist = Math.max(1, ...Object.values(dist).map((n) => Number(n) || 0));
      root.querySelector("#revAnalyticsGrid").innerHTML = `
        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Rating Distribution (Applicable Ratings)</h2></div>
          <div style="display:flex;flex-direction:column;gap:0.45rem;">
            ${[5, 4, 3, 2, 1]
              .map((star) => {
                const cnt = dist[String(star)] || 0;
                const pct = Math.round((cnt / maxDist) * 100);
                return `<div style="display:grid;grid-template-columns:46px 1fr 38px;align-items:center;gap:0.6rem;" class="mono"><span style="font-size:0.74rem">${star} ★</span><div style="height:8px;border-radius:999px;background:rgba(244,233,216,0.1);overflow:hidden;"><div style="height:100%;width:${pct}%;background:var(--saffron);"></div></div><span style="font-size:0.74rem;text-align:right">${cnt}</span></div>`;
              })
              .join("")}
          </div>
          <h3 class="eyebrow mono" style="margin-top:1rem;">MOST REVIEWED DISHES</h3>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Total</th><th>Avg Rating</th></tr></thead><tbody>${(an.most_reviewed || [])
            .map((d) => `<tr><td>${escapeHtml(d.dish_name)}</td><td class="mono">${d.review_count}</td><td class="mono">${d.average_rating !== null ? `${d.average_rating} ★ (${d.rated_count})` : "Not rated"}</td></tr>`)
            .join("") || `<tr><td colspan="3">No reviews yet.</td></tr>`}</tbody></table></div>
        </article>

        <article class="adm-panel">
          <div class="adm-panel__head"><h2 class="adm-panel__title">Highest &amp; Lowest Rated Dishes</h2></div>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Highest Rated Dish</th><th>Avg</th><th>Rated Count</th></tr></thead><tbody>${(an.highest_rated || [])
            .map((d) => `<tr><td>${escapeHtml(d.dish_name)}</td><td class="mono" style="color:var(--mint)">${d.average_rating} ★</td><td class="mono">${d.rated_count}</td></tr>`)
            .join("") || `<tr><td colspan="3">No applicable ratings yet.</td></tr>`}</tbody></table></div>
          <div class="table-wrap" style="margin-top:0.85rem;"><table class="adm-table"><thead><tr><th>Lowest Rated Dish</th><th>Avg</th><th>Rated Count</th></tr></thead><tbody>${(an.lowest_rated || [])
            .map((d) => `<tr><td>${escapeHtml(d.dish_name)}</td><td class="mono" style="color:#fca5a5">${d.average_rating} ★</td><td class="mono">${d.rated_count}</td></tr>`)
            .join("") || `<tr><td colspan="3">No applicable ratings yet.</td></tr>`}</tbody></table></div>
        </article>
      `;

      root.querySelectorAll(".js-rev-view").forEach((btn) => {
        btn.addEventListener("click", () => {
          const r = items.find((x) => x.id === btn.dataset.id);
          if (!r) return;
          const dimText = (v) => (v !== null && v !== undefined ? `${v} / 5 ★` : "Not provided");
          modal.open(
            "REVIEW DETAIL",
            `${r.dish_name} · ${r.moderation_status.toUpperCase()}`,
            `
            <div class="form-grid">
              <div><span class="eyebrow mono">REVIEW ID</span><p class="mono">${escapeHtml(r.id)}</p></div>
              <div><span class="eyebrow mono">ORDER ID</span><p class="mono">${escapeHtml(r.order_id || "Standalone")}</p></div>
              <div><span class="eyebrow mono">CUSTOMER</span><p>${escapeHtml(r.customer_name)}</p></div>
              <div><span class="eyebrow mono">SUBMITTED</span><p class="mono">${escapeHtml(formatDate(r.created_at))}</p></div>
            </div>
            <div class="table-wrap">
              <table class="adm-table">
                <thead><tr><th>Overall</th><th>Taste</th><th>Presentation</th><th>Portion</th><th>Value</th></tr></thead>
                <tbody><tr><td class="mono">${dimText(r.overall_rating)}</td><td class="mono">${dimText(r.taste_rating)}</td><td class="mono">${dimText(r.presentation_rating)}</td><td class="mono">${dimText(r.portion_rating)}</td><td class="mono">${dimText(r.value_rating)}</td></tr></tbody>
              </table>
            </div>
            <div><span class="eyebrow mono">WRITTEN FEEDBACK</span><p style="margin-top:0.35rem;color:var(--cream)">${r.comment ? escapeHtml(r.comment) : "Not provided"}</p></div>
            <div><span class="eyebrow mono">MODERATION TRAIL</span><ul style="list-style:none;margin-top:0.35rem;font-size:0.8rem;color:var(--cream-70);">${(r.moderation_history || []).map((h) => `<li><span class="mono">${escapeHtml(h.status)}</span> · ${escapeHtml(formatDate(h.at))} · by ${escapeHtml(h.by)} ${h.note ? `— ${escapeHtml(h.note)}` : ""}</li>`).join("")}</ul></div>
            `
          );
        });
      });

      root.querySelectorAll(".js-mod").forEach((btn) => {
        btn.addEventListener("click", async () => {
          await apiFetch(`/api/v1/admin/reviews/${encodeURIComponent(btn.dataset.id)}/moderate`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ moderation_status: btn.dataset.st }),
          });
          notifySync("review_moderated");
          showToast(`Review marked as ${btn.dataset.st}.`);
          await loadReviews();
          refreshBadges();
        });
      });

      root.querySelectorAll(".js-rev-del").forEach((btn) => {
        btn.addEventListener("click", async () => {
          if (!window.confirm("Permanently delete this review? This cannot be undone.")) return;
          await apiFetch(`/api/v1/admin/reviews/${encodeURIComponent(btn.dataset.id)}`, {
            method: "DELETE",
          });
          notifySync("review_deleted");
          showToast("Review deleted.");
          await loadReviews();
          refreshBadges();
        });
      });
    };

    root.querySelector("#revDishQ").addEventListener("input", loadReviews);
    root.querySelector("#revRatingF").addEventListener("change", loadReviews);
    root.querySelector("#revStatusF").addEventListener("change", loadReviews);
    await loadReviews();
  }

  /* ------------------------------------------------------------------------
     7 · Google Restaurant Reviews
     ------------------------------------------------------------------------ */
  async function renderGoogleReviews(root) {
    const info = await apiFetch("/api/v1/admin/google-reviews");
    const canWriteContent = hasPerm("content.write");
    root.innerHTML = `
      <section class="adm-panel">
        <div class="adm-panel__head">
          <h2 class="adm-panel__title">Google Business Profile Reviews</h2>
          <span class="pill mono">INDEPENDENT FROM DISHCHECK REVIEWS</span>
        </div>
        <p style="color:var(--cream-70);">${escapeHtml(info.notice)}</p>
        ${
          canWriteContent
            ? `<form id="googleUrlQuickForm" class="admin-form" style="margin-top:0.9rem;">
                <label class="admin-field">
                  <span class="mono">VERIFIED GOOGLE REVIEW URL</span>
                  <input type="url" id="googleReviewUrlInput" name="google_review_url" placeholder="https://g.page/r/..." value="${escapeHtml(info.google_review_url || "")}" />
                </label>
                <div style="display:flex;gap:0.65rem;flex-wrap:wrap;align-items:center;">
                  <button type="submit" class="adm-btn adm-btn--primary">Save Google Review URL</button>
                  ${
                    info.google_review_url
                      ? `<a href="${escapeHtml(info.google_review_url)}" target="_blank" rel="noopener noreferrer" class="adm-btn adm-btn--outline">Open Link in New Tab ↗</a>`
                      : `<span style="color:var(--cream-45);font-size:0.84rem;">Leave empty to disable Google Review button on customer page.</span>`
                  }
                </div>
              </form>`
            : `<div>
                <span class="eyebrow mono">CONFIGURED GOOGLE REVIEW URL</span>
                <p style="margin-top:0.35rem;">
                  ${
                    info.google_review_url
                      ? `<a href="${escapeHtml(info.google_review_url)}" target="_blank" rel="noopener noreferrer" class="adm-btn adm-btn--primary">Open Google Review Link ↗</a>`
                      : `<span style="color:var(--cream-45)">No verified Google Review URL configured yet.</span>`
                  }
                </p>
              </div>`
        }
      </section>
    `;

    root.querySelector("#googleUrlQuickForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const val = root.querySelector("#googleReviewUrlInput")?.value?.trim() || null;
      await apiFetch("/api/v1/admin/content", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ google_review_url: val }),
      });
      notifySync("google_review_url_updated");
      showToast(val ? "Google Review URL saved & synced." : "Google Review link cleared.");
      await renderGoogleReviews(root);
    });
  }

  /* ------------------------------------------------------------------------
     8 · Customer Directory
     ------------------------------------------------------------------------ */
  async function renderCustomers(root) {
    const data = await apiFetch("/api/v1/admin/customers");
    const items = data.items || [];
    root.innerHTML = `
      <div class="toolbar">
        <span class="pill ${data.can_view_pii ? "pill--ok" : "pill--warn"} mono">${data.can_view_pii ? "FULL CONTACT ACCESS" : "CONTACT PII RESTRICTED FOR STAFF"}</span>
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Customer ID</th><th>Name</th><th>Contact (Consent)</th><th>Orders</th><th>Total Value</th><th>Reviews</th></tr></thead>
            <tbody>
              ${
                items.length
                  ? items
                      .map(
                        (c) => `
                      <tr>
                        <td class="mono" style="font-size:0.74rem">${escapeHtml(c.id)}</td>
                        <td><strong style="color:var(--cream)">${escapeHtml(c.name)}</strong></td>
                        <td class="mono">${data.can_view_pii ? escapeHtml([c.phone, c.email].filter(Boolean).join(" · ") || "Not collected") : "Restricted"}</td>
                        <td class="mono">${c.order_count}</td>
                        <td class="mono">${formatMoney(c.total_spent)}</td>
                        <td class="mono">${c.review_count}</td>
                      </tr>
                    `
                      )
                      .join("")
                  : `<tr><td colspan="6">No customer order records yet.</td></tr>`
              }
            </tbody>
          </table>
        </div>
      </section>
    `;
  }

  /* ------------------------------------------------------------------------
     9 · Inventory & Dish Link
     ------------------------------------------------------------------------ */
  async function renderInventory(root) {
    const [invData, dishData] = await Promise.all([
      apiFetch("/api/v1/admin/inventory"),
      apiFetch("/api/v1/admin/dishes"),
    ]);
    const items = invData.items || [];
    const dishes = dishData.items || [];
    const canWrite = hasPerm("inventory.write");
    const canAvail = hasPerm("menu.availability");

    root.innerHTML = `
      <div class="toolbar">
        <p style="color:var(--cream-70);">Track ingredient stock and manually mark linked dishes unavailable when stock runs out.</p>
        ${canWrite ? `<button type="button" class="adm-btn adm-btn--primary" id="addInvBtn">+ Add Ingredient</button>` : ""}
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Ingredient</th><th>Quantity</th><th>Threshold</th><th>Stock Status</th><th>Linked Dish</th><th>Actions</th></tr></thead>
            <tbody>
              ${items
                .map(
                  (it) => `
                <tr>
                  <td><strong style="color:var(--cream)">${escapeHtml(it.ingredient_name)}</strong></td>
                  <td class="mono">${it.quantity} ${escapeHtml(it.unit)}</td>
                  <td class="mono">${it.low_stock_threshold} ${escapeHtml(it.unit)}</td>
                  <td><span class="pill ${it.stock_status === "in_stock" ? "pill--ok" : it.stock_status === "low_stock" ? "pill--warn" : "pill--danger"}">${escapeHtml(it.stock_status.replace("_", " "))}</span></td>
                  <td>${it.linked_dish_name ? `${escapeHtml(it.linked_dish_name)} (${it.linked_dish_available ? "ON" : "OFF"})` : "—"}</td>
                  <td>
                    <div style="display:flex;gap:0.4rem;flex-wrap:wrap;">
                      ${
                        canAvail && it.linked_dish_id && it.linked_dish_available && it.stock_status !== "in_stock"
                          ? `<button type="button" class="adm-btn adm-btn--danger adm-btn--sm js-mark-dish-off" data-dish="${escapeHtml(it.linked_dish_id)}">Mark Dish Off</button>`
                          : ""
                      }
                      ${canWrite ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-inv-edit" data-id="${escapeHtml(it.id)}">Update Stock</button>` : ""}
                    </div>
                  </td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;

    root.querySelectorAll(".js-mark-dish-off").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiFetch(`/api/v1/admin/dishes/${encodeURIComponent(btn.dataset.dish)}/availability`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ is_available: false, unavailable_reason: "Ingredient out of stock" }),
        });
        notifySync("dish_availability");
        showToast("Linked dish marked unavailable.");
        await renderInventory(root);
      });
    });

    const openInvModal = (it) => {
      modal.open(
        "INVENTORY",
        it ? `Update ${it.ingredient_name}` : "Add Ingredient",
        `
        <form id="invForm" class="admin-form">
          <label class="admin-field"><span class="mono">INGREDIENT NAME</span><input type="text" name="ingredient_name" required value="${escapeHtml(it?.ingredient_name || "")}" /></label>
          <div class="form-grid">
            <label class="admin-field"><span class="mono">QUANTITY</span><input type="number" step="0.01" min="0" name="quantity" required value="${escapeHtml(it?.quantity ?? 0)}" /></label>
            <label class="admin-field"><span class="mono">UNIT</span><input type="text" name="unit" required value="${escapeHtml(it?.unit || "kg")}" /></label>
            <label class="admin-field"><span class="mono">LOW STOCK THRESHOLD</span><input type="number" step="0.01" min="0" name="low_stock_threshold" required value="${escapeHtml(it?.low_stock_threshold ?? 5)}" /></label>
            <label class="admin-field"><span class="mono">LINKED DISH (OPTIONAL)</span><select name="linked_dish_id"><option value="">None</option>${dishes
              .map((d) => `<option value="${escapeHtml(d.id)}" ${it?.linked_dish_id === d.id ? "selected" : ""}>${escapeHtml(d.name)}</option>`)
              .join("")}</select></label>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:0.75rem;">
            <button type="button" class="adm-btn adm-btn--outline" id="invCancel">Cancel</button>
            <button type="submit" class="adm-btn adm-btn--primary">Save</button>
          </div>
        </form>
        `
      );
      document.getElementById("invCancel").addEventListener("click", () => modal.close());
      document.getElementById("invForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const f = e.target;
        const body = {
          ingredient_name: f.ingredient_name.value,
          quantity: parseFloat(f.quantity.value),
          unit: f.unit.value,
          low_stock_threshold: parseFloat(f.low_stock_threshold.value),
          linked_dish_id: f.linked_dish_id.value || null,
        };
        if (it) {
          await apiFetch(`/api/v1/admin/inventory/${encodeURIComponent(it.id)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
        } else {
          await apiFetch("/api/v1/admin/inventory", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(body),
          });
        }
        modal.close();
        showToast("Inventory saved.");
        await renderInventory(root);
      });
    };

    root.querySelector("#addInvBtn")?.addEventListener("click", () => openInvModal(null));
    root.querySelectorAll(".js-inv-edit").forEach((btn) => {
      btn.addEventListener("click", () => openInvModal(items.find((x) => x.id === btn.dataset.id)));
    });
  }

  /* ------------------------------------------------------------------------
     10 · Analytics & CSV Export
     ------------------------------------------------------------------------ */
  async function renderAnalytics(root) {
    const q = new URLSearchParams({ date_range: state.dateRange });
    if (state.dateRange === "custom" && state.customStart && state.customEnd) {
      q.set("start_date", state.customStart);
      q.set("end_date", state.customEnd);
    }
    const data = await apiFetch(`/api/v1/admin/analytics?${q.toString()}`);
    const canExport = hasPerm("analytics.export");

    root.innerHTML = `
      <div class="toolbar">
        ${dateFilterToolbar()}
        ${canExport ? `<a href="/api/v1/admin/analytics/export?${q.toString()}" class="adm-btn adm-btn--primary mono">Export CSV ↓</a>` : ""}
      </div>
      <section class="kpi-grid">
        <article class="kpi-card"><span class="kpi-card__label mono">TOTAL SALES</span><strong class="kpi-card__value kpi-card__value--gold">${formatMoney(data.total_sales)}</strong></article>
        <article class="kpi-card"><span class="kpi-card__label mono">ORDERS</span><strong class="kpi-card__value">${data.order_count}</strong></article>
        <article class="kpi-card"><span class="kpi-card__label mono">AVERAGE ORDER VALUE</span><strong class="kpi-card__value">${formatMoney(data.average_order_value)}</strong></article>
      </section>

      <article class="adm-panel">
        <div class="adm-panel__head"><h2 class="adm-panel__title">Revenue Trend</h2></div>
        <div class="chart-box">${buildBarChart(data.revenue_trends, "sales", "No completed orders in this period yet.")}</div>
      </article>

      <section class="panel-grid-2">
        <article class="adm-panel">
          <h2 class="adm-panel__title">Category-Wise Sales</h2>
          ${
            data.category_sales.length
              ? `<div class="table-wrap"><table class="adm-table"><thead><tr><th>Category</th><th>Qty</th><th>Sales</th></tr></thead><tbody>${data.category_sales
                  .map((c) => `<tr><td>${escapeHtml(c.category)}</td><td class="mono">${c.quantity}</td><td class="mono">${formatMoney(c.sales)}</td></tr>`)
                  .join("")}</tbody></table></div>`
              : `<div class="chart-empty">No category sales yet.</div>`
          }
        </article>
        <article class="adm-panel">
          <h2 class="adm-panel__title">Payment Method Breakdown</h2>
          ${
            data.payment_breakdown.length
              ? `<div class="table-wrap"><table class="adm-table"><thead><tr><th>Method</th><th>Orders</th><th>Amount</th></tr></thead><tbody>${data.payment_breakdown
                  .map((p) => `<tr><td class="mono">${escapeHtml(p.method.toUpperCase())}</td><td class="mono">${p.count}</td><td class="mono">${formatMoney(p.amount)}</td></tr>`)
                  .join("")}</tbody></table></div>`
              : `<div class="chart-empty">No payment records yet.</div>`
          }
        </article>
      </section>

      <section class="panel-grid-2">
        <article class="adm-panel">
          <h2 class="adm-panel__title">Most Popular &amp; Least Ordered Dishes</h2>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Orders</th><th>Sales</th></tr></thead><tbody>${data.most_popular_dishes
            .map((d) => `<tr><td>${escapeHtml(d.name)}</td><td class="mono">${d.ordered_qty}</td><td class="mono">${formatMoney(d.sales)}</td></tr>`)
            .join("")}</tbody></table></div>
        </article>
        <article class="adm-panel">
          <h2 class="adm-panel__title">Most Reviewed &amp; Rated Dishes</h2>
          <div class="table-wrap"><table class="adm-table"><thead><tr><th>Dish</th><th>Approved Reviews</th><th>Avg Rating</th></tr></thead><tbody>${data.most_reviewed_dishes
            .map((d) => `<tr><td>${escapeHtml(d.name)}</td><td class="mono">${d.review_count}</td><td class="mono">★ ${d.avg_rating}</td></tr>`)
            .join("")}</tbody></table></div>
        </article>
      </section>
    `;
    bindDateToolbar(root, () => renderAnalytics(root));
  }

  /* ------------------------------------------------------------------------
     11 · Website Content CMS
     ------------------------------------------------------------------------ */
  async function renderContent(root) {
    const [c, dishData] = await Promise.all([
      apiFetch("/api/v1/admin/content"),
      apiFetch("/api/v1/admin/dishes"),
    ]);
    const dishes = dishData.items || [];
    const hero = c.hero_config || {};
    const featuredSet = new Set(c.featured_dish_ids || []);

    root.innerHTML = `
      <form id="contentForm" class="adm-panel admin-form">
        <div class="adm-panel__head">
          <h2 class="adm-panel__title">Homepage, Story, Featured Dishes &amp; Contact</h2>
          <button type="submit" class="adm-btn adm-btn--primary">Save &amp; Sync Storefront</button>
        </div>

        <div class="form-grid">
          <label class="admin-field"><span class="mono">RESTAURANT NAME</span><input type="text" name="name" value="${escapeHtml(c.name)}" /></label>
          <label class="admin-field"><span class="mono">TAGLINE</span><input type="text" name="tagline" value="${escapeHtml(c.tagline)}" /></label>
          <label class="admin-field"><span class="mono">HERO HEADING LINE 1</span><input type="text" name="headlineLine1" value="${escapeHtml(hero.headlineLine1 || "")}" /></label>
          <label class="admin-field"><span class="mono">HERO HEADING LINE 2</span><input type="text" name="headlineLine2" value="${escapeHtml(hero.headlineLine2 || "")}" /></label>
          <label class="admin-field admin-field--full"><span class="mono">HERO WELCOME TEXT</span><textarea name="heroWelcome" rows="2">${escapeHtml(hero.welcome || "")}</textarea></label>
          <label class="admin-field admin-field--full"><span class="mono">PROMOTIONAL BANNER (OPTIONAL)</span><input type="text" name="promo_banner" value="${escapeHtml(c.promo_banner || "")}" /></label>
          <label class="admin-field admin-field--full"><span class="mono">RESTAURANT STORY</span><textarea name="story" rows="3">${escapeHtml(c.story || "")}</textarea></label>
          <label class="admin-field"><span class="mono">OPENING HOURS SUMMARY</span><input type="text" name="hours_summary" value="${escapeHtml(c.hours_summary)}" /></label>
          <label class="admin-field"><span class="mono">PHONE</span><input type="text" name="phone" value="${escapeHtml(c.phone)}" /></label>
          <label class="admin-field admin-field--full"><span class="mono">ADDRESS</span><input type="text" name="address" value="${escapeHtml(c.address)}" /></label>
          <label class="admin-field admin-field--full"><span class="mono">GOOGLE REVIEW URL</span><input type="url" name="google_review_url" placeholder="https://g.page/r/..." value="${escapeHtml(c.google_review_url || "")}" /></label>
          <label class="admin-field">
            <span class="mono">KITCHEN AVAILABILITY OVERRIDE</span>
            <select name="open_mode">
              <option value="schedule" ${c.is_open_override === null ? "selected" : ""}>Follow Weekly Schedule</option>
              <option value="open" ${c.is_open_override === true ? "selected" : ""}>Force Open Now</option>
              <option value="closed" ${c.is_open_override === false ? "selected" : ""}>Force Closed Now</option>
            </select>
          </label>
        </div>

        <div>
          <span class="eyebrow mono" style="margin-bottom:0.5rem;">FEATURED HOMEPAGE DISHES</span>
          <div class="form-grid">
            ${dishes
              .map(
                (d) => `
              <label class="admin-check">
                <input type="checkbox" class="js-feat-dish" value="${escapeHtml(d.id)}" ${featuredSet.has(d.id) ? "checked" : ""} />
                <span>${escapeHtml(d.name)}</span>
              </label>
            `
              )
              .join("")}
          </div>
        </div>
      </form>
    `;

    root.querySelector("#contentForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      const openMode = f.open_mode.value;
      const featured_dish_ids = Array.from(root.querySelectorAll(".js-feat-dish:checked")).map((cb) => cb.value);

      const body = {
        name: f.name.value,
        tagline: f.tagline.value,
        promo_banner: f.promo_banner.value,
        story: f.story.value,
        hours_summary: f.hours_summary.value,
        phone: f.phone.value,
        address: f.address.value,
        google_review_url: f.google_review_url.value.trim() || null,
        featured_dish_ids,
        hero_config: {
          headlineLine1: f.headlineLine1.value,
          headlineLine2: f.headlineLine2.value,
          welcome: f.heroWelcome.value,
        },
        clear_open_override: openMode === "schedule",
      };
      if (openMode === "open") body.is_open_override = true;
      if (openMode === "closed") body.is_open_override = false;

      await apiFetch("/api/v1/admin/content", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      notifySync("content_updated");
      showToast("Website content saved & synced.");
    });
  }

  /* ------------------------------------------------------------------------
     12 · Staff & Permissions (Super Admin)
     ------------------------------------------------------------------------ */
  async function renderStaff(root) {
    const data = await apiFetch("/api/v1/admin/staff");
    const items = data.items || [];

    root.innerHTML = `
      <div class="toolbar">
        <p style="color:var(--cream-70);">Manage administrator &amp; kitchen staff roles enforced strictly on backend routes.</p>
        <button type="button" class="adm-btn adm-btn--primary" id="addStaffBtn">+ Add Staff User</button>
      </div>
      <section class="adm-panel">
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Name</th><th>Username / Email</th><th>Role</th><th>Status</th><th>Last Login</th><th>Actions</th></tr></thead>
            <tbody>
              ${items
                .map(
                  (m) => `
                <tr>
                  <td><strong style="color:var(--cream)">${escapeHtml(m.full_name)}</strong></td>
                  <td class="mono">${escapeHtml(m.username)}<br/><span style="color:var(--cream-45)">${escapeHtml(m.email)}</span></td>
                  <td><span class="pill pill--warn">${escapeHtml(m.role)}</span></td>
                  <td><span class="pill ${m.is_active ? "pill--ok" : "pill--danger"}">${m.is_active ? "ACTIVE" : "DISABLED"}</span></td>
                  <td class="mono" style="font-size:0.72rem">${escapeHtml(formatDate(m.last_login_at))}</td>
                  <td><button type="button" class="adm-btn adm-btn--outline adm-btn--sm js-edit-staff" data-id="${escapeHtml(m.id)}">Edit Role</button></td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;

    root.querySelector("#addStaffBtn").addEventListener("click", () => {
      modal.open(
        "NEW ADMIN / STAFF",
        "Create Staff Account",
        `
        <form id="staffNewForm" class="admin-form">
          <div class="form-grid">
            <label class="admin-field"><span class="mono">FULL NAME</span><input type="text" name="full_name" required /></label>
            <label class="admin-field"><span class="mono">USERNAME</span><input type="text" name="username" required /></label>
            <label class="admin-field"><span class="mono">EMAIL</span><input type="email" name="email" required /></label>
            <label class="admin-field"><span class="mono">ROLE</span><select name="role"><option value="staff">Staff</option><option value="restaurant_manager">Restaurant Manager</option><option value="super_admin">Super Admin</option></select></label>
            <label class="admin-field admin-field--full"><span class="mono">INITIAL PASSWORD (MIN 8 CHARS)</span><input type="password" name="password" minlength="8" required /></label>
          </div>
          <div style="display:flex;justify-content:flex-end;gap:0.75rem;">
            <button type="button" class="adm-btn adm-btn--outline" id="stNewCancel">Cancel</button>
            <button type="submit" class="adm-btn adm-btn--primary">Create Account</button>
          </div>
        </form>
        `
      );
      document.getElementById("stNewCancel").addEventListener("click", () => modal.close());
      document.getElementById("staffNewForm").addEventListener("submit", async (e) => {
        e.preventDefault();
        const f = e.target;
        await apiFetch("/api/v1/admin/staff", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name: f.full_name.value,
            username: f.username.value,
            email: f.email.value,
            role: f.role.value,
            password: f.password.value,
          }),
        });
        modal.close();
        showToast("Staff account created.");
        await renderStaff(root);
      });
    });

    root.querySelectorAll(".js-edit-staff").forEach((btn) => {
      btn.addEventListener("click", () => {
        const m = items.find((x) => x.id === btn.dataset.id);
        if (!m) return;
        modal.open(
          "PERMISSIONS",
          `Edit ${m.full_name}`,
          `
          <form id="staffEditForm" class="admin-form">
            <label class="admin-field"><span class="mono">ROLE</span><select name="role"><option value="staff" ${m.role === "staff" ? "selected" : ""}>Staff</option><option value="restaurant_manager" ${m.role === "restaurant_manager" ? "selected" : ""}>Restaurant Manager</option><option value="super_admin" ${m.role === "super_admin" ? "selected" : ""}>Super Admin</option></select></label>
            <label class="admin-check"><input type="checkbox" name="is_active" ${m.is_active ? "checked" : ""} /><span>Account Active</span></label>
            <div style="display:flex;justify-content:flex-end;gap:0.75rem;">
              <button type="button" class="adm-btn adm-btn--outline" id="stEdCancel">Cancel</button>
              <button type="submit" class="adm-btn adm-btn--primary">Save Changes</button>
            </div>
          </form>
          `
        );
        document.getElementById("stEdCancel").addEventListener("click", () => modal.close());
        document.getElementById("staffEditForm").addEventListener("submit", async (e) => {
          e.preventDefault();
          const f = e.target;
          await apiFetch(`/api/v1/admin/staff/${encodeURIComponent(m.id)}`, {
            method: "PUT",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ role: f.role.value, is_active: f.is_active.checked }),
          });
          modal.close();
          showToast("Permissions updated.");
          await renderStaff(root);
        });
      });
    });
  }

  /* ------------------------------------------------------------------------
     13 · Settings & Security Audit Logs
     ------------------------------------------------------------------------ */
  async function renderSettings(root) {
    const [c, audit] = await Promise.all([
      apiFetch("/api/v1/admin/content"),
      hasPerm("audit.read") ? apiFetch("/api/v1/admin/audit-logs?limit=60") : Promise.resolve({ items: [] }),
    ]);
    const canSettings = hasPerm("settings.write");

    root.innerHTML = `
      ${
        canSettings
          ? `<form id="settingsForm" class="adm-panel admin-form">
              <div class="adm-panel__head"><h2 class="adm-panel__title">Ordering &amp; Tax Settings (Super Admin)</h2><button type="submit" class="adm-btn adm-btn--primary">Save Settings</button></div>
              <div class="form-grid">
                <label class="admin-field"><span class="mono">GST / TAX RATE (e.g. 0.05 for 5%)</span><input type="number" step="0.001" min="0" max="0.5" name="tax_rate" value="${escapeHtml(c.tax_rate)}" /></label>
                <label class="admin-field"><span class="mono">PACKAGING FEE (INR)</span><input type="number" step="1" min="0" name="packaging_fee" value="${escapeHtml(c.packaging_fee)}" /></label>
                <label class="admin-check"><input type="checkbox" name="ordering_enabled" ${c.ordering_enabled ? "checked" : ""} /><span>Enable online table ordering</span></label>
                <label class="admin-check"><input type="checkbox" name="supports_cod" ${c.supports_cod ? "checked" : ""} /><span>Allow Cash on Delivery / Pay at Table</span></label>
              </div>
            </form>`
          : ""
      }

      <section class="adm-panel">
        <div class="adm-panel__head"><h2 class="adm-panel__title">Security &amp; Action Audit Log</h2><span class="pill mono">IMMUTABLE TRAIL</span></div>
        <div class="table-wrap">
          <table class="adm-table">
            <thead><tr><th>Time</th><th>Admin</th><th>Action</th><th>Target</th><th>Details</th></tr></thead>
            <tbody>
              ${(audit.items || [])
                .map(
                  (l) => `
                <tr>
                  <td class="mono" style="font-size:0.72rem">${escapeHtml(formatDate(l.created_at))}</td>
                  <td class="mono">${escapeHtml(l.admin_username)}</td>
                  <td><span class="pill pill--warn">${escapeHtml(l.action)}</span></td>
                  <td class="mono">${escapeHtml(l.target_type)}:${escapeHtml(l.target_id)}</td>
                  <td class="mono" style="font-size:0.72rem">${escapeHtml(JSON.stringify(l.details))}</td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </section>
    `;

    root.querySelector("#settingsForm")?.addEventListener("submit", async (e) => {
      e.preventDefault();
      const f = e.target;
      await apiFetch("/api/v1/admin/content", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          tax_rate: parseFloat(f.tax_rate.value),
          packaging_fee: parseFloat(f.packaging_fee.value),
          ordering_enabled: f.ordering_enabled.checked,
          supports_cod: f.supports_cod.checked,
        }),
      });
      notifySync("settings_updated");
      showToast("Operational settings updated.");
    });
  }

  /* ------------------------------------------------------------------------
     Boot Admin Shell
     ------------------------------------------------------------------------ */
  async function boot() {
    try {
      const me = await apiFetch("/api/v1/admin/auth/me");
      state.user = me.user;
      state.permissions = new Set(me.user.permissions || []);

      document.getElementById("sidebarUserName").textContent = me.user.full_name;
      document.getElementById("sidebarUserRole").textContent = me.user.role.replace("_", " ");

      document.querySelectorAll("#sidebarNav .nav-item").forEach((btn) => {
        const reqPerm = btn.dataset.perm;
        if (reqPerm && !hasPerm(reqPerm)) btn.hidden = true;
        btn.addEventListener("click", () => navigateTo(btn.dataset.section));
      });

      document.getElementById("sidebarCollapseBtn").addEventListener("click", () => {
        document.getElementById("adminLayout").classList.toggle("is-collapsed");
      });

      document.getElementById("mobileMenuBtn").addEventListener("click", () => {
        document.getElementById("adminSidebar").classList.add("is-mobile-open");
        document.getElementById("sidebarBackdrop").hidden = false;
      });
      document.getElementById("sidebarBackdrop").addEventListener("click", closeMobileSidebar);

      document.getElementById("logoutBtn").addEventListener("click", async () => {
        await apiFetch("/api/v1/admin/auth/logout", { method: "POST" }).catch(() => {});
        window.location.href = "/admin/login";
      });

      window.addEventListener("popstate", () => navigateTo(resolveInitialSection(), false));
      navigateTo(resolveInitialSection(), false);
    } catch (_) {
      window.location.href = "/admin/login";
    }
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
