/* ==========================================================================
   DishCheck Admin — Table & Reservation Management Module
   ========================================================================== */
(function (global) {
  "use strict";

  async function render(root, { apiFetch, showToast, escapeHtml }) {
    const [tablesRes, resRes, poRes, sessRes, cfgRes, repRes, dishesRes] = await Promise.all([
      apiFetch("/api/admin/tables"),
      apiFetch("/api/admin/reservations"),
      apiFetch("/api/admin/preorders"),
      apiFetch("/api/admin/dining-sessions?status=active"),
      apiFetch("/api/admin/reservation-settings"),
      apiFetch("/api/admin/reservations/reports"),
      apiFetch("/api/v1/admin/dishes").catch(() => ({ items: [] })),
    ]);

    const summary = tablesRes.summary || {};
    const tables = tablesRes.items || [];
    const reservations = resRes.items || [];
    const preorders = poRes.items || [];
    const sessions = sessRes.items || [];
    const dishes = (dishesRes.items || []).filter((d) => !d.is_archived && d.is_available);

    root.innerHTML = `
      <div class="kpi-grid" style="margin-bottom:1.25rem;">
        <div class="kpi-card"><span class="mono">TOTAL TABLES</span><strong>${summary.total || 0}</strong></div>
        <div class="kpi-card"><span class="mono">AVAILABLE</span><strong style="color:#4ADE80;">${summary.available || 0}</strong></div>
        <div class="kpi-card"><span class="mono">OCCUPIED</span><strong style="color:#E9A33B;">${summary.occupied || 0}</strong></div>
        <div class="kpi-card"><span class="mono">RESERVED</span><strong>${summary.reserved || 0}</strong></div>
        <div class="kpi-card"><span class="mono">CLEANING</span><strong>${summary.cleaning || 0}</strong></div>
        <div class="kpi-card"><span class="mono">BLOCKED</span><strong style="color:#f59e9b;">${summary.blocked || 0}</strong></div>
      </div>

      <div class="adm-panel" style="margin-bottom:1.25rem;">
        <div class="adm-panel__head" style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
          <div>
            <span class="eyebrow mono">FLOOR &amp; QR CODES</span>
            <h3 style="margin:0.2rem 0 0;">Tables &amp; Active Dining Sessions</h3>
          </div>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <button type="button" class="adm-btn adm-btn--primary mono" id="trAddTableBtn">+ Add Table</button>
            <button type="button" class="adm-btn adm-btn--outline mono" id="trStaffOrderBtn">+ Create Walk-In / Table Order</button>
            <button type="button" class="adm-btn adm-btn--outline mono" id="trSettingsBtn">Reservation Settings</button>
          </div>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fill,minmax(240px,1fr));gap:0.75rem;margin-top:0.85rem;">
          ${tables.map((t) => `
            <div class="adm-card" style="padding:0.85rem;border:1px solid rgba(199,123,67,0.28);border-radius:12px;background:#1A1510;">
              <div style="display:flex;justify-content:space-between;align-items:center;">
                <strong style="font-size:1.05rem;">Table ${escapeHtml(t.table_number)}</strong>
                <span class="badge mono">${escapeHtml(t.computed_status.toUpperCase())}</span>
              </div>
              <div class="mono" style="font-size:0.75rem;color:#B8A897;margin:0.3rem 0;">Seats ${t.capacity} · ${t.is_active ? "Active" : "Inactive"}</div>
              ${t.active_session ? `<div style="font-size:0.78rem;color:#E9A33B;margin:0.3rem 0;">Session: ${escapeHtml(t.active_session.customer_name)} · PIN: <strong class="mono">${escapeHtml(t.active_session.table_pin)}</strong></div>` : ""}
              ${t.imminent_reservation ? `<div style="font-size:0.76rem;color:#D6C7B5;">Next: ${escapeHtml(t.imminent_reservation.reference_code)} (${escapeHtml(t.imminent_reservation.reservation_time)})</div>` : ""}
              <div style="display:flex;flex-wrap:wrap;gap:0.35rem;margin-top:0.65rem;">
                <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-qr="${escapeHtml(t.id)}" data-tr-num="${escapeHtml(t.table_number)}">QR</button>
                <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-edit-tbl="${escapeHtml(t.id)}">Edit</button>
                ${!t.active_session && t.computed_status === "available" ? `<button type="button" class="adm-btn adm-btn--primary adm-btn--sm mono" data-tr-walkin="${escapeHtml(t.id)}">Walk-In</button>` : ""}
                ${t.active_session ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-complete-sess="${escapeHtml(t.active_session.id)}">Close Session</button>` : ""}
                <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-del-tbl="${escapeHtml(t.id)}">Deactivate</button>
              </div>
            </div>
          `).join("")}
        </div>
      </div>

      <div class="adm-panel" style="margin-bottom:1.25rem;">
        <div class="adm-panel__head" style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
          <div>
            <span class="eyebrow mono">ONLINE &amp; OFFLINE</span>
            <h3 style="margin:0.2rem 0 0;">Reservations (${reservations.length})</h3>
          </div>
          <button type="button" class="adm-btn adm-btn--primary mono" id="trNewResBtn">+ Create Offline Reservation</button>
        </div>
        <div class="adm-table-wrap" style="overflow-x:auto;margin-top:0.75rem;">
          <table class="adm-table">
            <thead>
              <tr><th>Ref</th><th>Guest</th><th>Date &amp; Time</th><th>Guests</th><th>Table</th><th>Source</th><th>Pre-Order</th><th>Status</th><th>Actions</th></tr>
            </thead>
            <tbody>
              ${reservations.length ? reservations.map((r) => `
                <tr>
                  <td class="mono">${escapeHtml(r.reference_code)}</td>
                  <td><strong>${escapeHtml(r.customer_name)}</strong><br><span class="mono" style="font-size:0.72rem;">${escapeHtml(r.customer_phone)}</span></td>
                  <td class="mono">${escapeHtml(r.reservation_date)} ${escapeHtml(r.reservation_time)}</td>
                  <td class="mono">${r.guest_count}</td>
                  <td class="mono">${escapeHtml(r.table_number || "Unassigned")}</td>
                  <td class="mono">${escapeHtml(r.source)}</td>
                  <td>${r.has_preorder ? `<span class="badge mono">${r.preorder_items.length} items (₹${Number(r.preorder_subtotal).toFixed(0)})</span>` : "—"}</td>
                  <td><span class="badge mono">${escapeHtml(r.status.toUpperCase())}</span></td>
                  <td>
                    <div style="display:flex;gap:0.3rem;flex-wrap:wrap;">
                      ${["pending", "confirmed"].includes(r.status) ? `<button type="button" class="adm-btn adm-btn--primary adm-btn--sm mono" data-tr-checkin="${escapeHtml(r.id)}">Check In</button>` : ""}
                      ${["pending", "confirmed"].includes(r.status) ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-noshow="${escapeHtml(r.id)}">No-Show</button>` : ""}
                      ${["pending", "confirmed"].includes(r.status) ? `<button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" data-tr-cancel="${escapeHtml(r.id)}">Cancel</button>` : ""}
                    </div>
                  </td>
                </tr>
              `).join("") : `<tr><td colspan="9" style="text-align:center;color:#B8A897;">No reservations yet.</td></tr>`}
            </tbody>
          </table>
        </div>
      </div>

      <div class="adm-panel" style="margin-bottom:1.25rem;">
        <span class="eyebrow mono">KITCHEN PREP</span>
        <h3 style="margin:0.2rem 0 0.75rem;">Upcoming Pre-Orders (${preorders.length})</h3>
        ${preorders.length ? preorders.map((p) => `
          <div style="padding:0.65rem;border:1px solid rgba(199,123,67,0.25);border-radius:10px;margin-bottom:0.5rem;">
            <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:0.5rem;">
              <strong class="mono">${escapeHtml(p.reservation_date)} ${escapeHtml(p.reservation_time)} · ${escapeHtml(p.reference_code)} (${escapeHtml(p.customer_name)})</strong>
              <span class="mono" style="color:#E9A33B;">${escapeHtml(p.preorder_status.toUpperCase())} · ₹${Number(p.preorder_subtotal).toFixed(2)}</span>
            </div>
            <div style="font-size:0.84rem;color:#D6C7B5;margin-top:0.3rem;">${p.preorder_items.map((it) => `${it.quantity}× ${escapeHtml(it.dish_name)}`).join(", ")}</div>
          </div>
        `).join("") : `<p style="color:#B8A897;">No pre-orders scheduled.</p>`}
      </div>

      <div class="adm-panel">
        <span class="eyebrow mono">HISTORY &amp; REPORTS</span>
        <h3 style="margin:0.2rem 0 0.5rem;">Booking &amp; Order Channel Summary</h3>
        <div class="mono" style="font-size:0.8rem;color:#D6C7B5;">
          Total Reservations: ${repRes.total_reservations || 0} · Active Dining Sessions: ${repRes.active_dining_sessions || 0} · Total Sessions: ${repRes.total_dining_sessions || 0}<br>
          Reservation Sources: ${escapeHtml(JSON.stringify(repRes.by_source || {}))}<br>
          Order Sources: ${escapeHtml(JSON.stringify(repRes.orders_by_source || {}))}
        </div>
      </div>
    `;

    // ---- Handlers ----
    root.querySelector("#trAddTableBtn")?.addEventListener("click", async () => {
      const num = global.prompt("Enter new table number (e.g. T9):");
      if (!num) return;
      const cap = Number(global.prompt("Seating capacity:", "4") || "4");
      try {
        await apiFetch("/api/admin/tables", { method: "POST", body: JSON.stringify({ table_number: num, capacity: cap }) });
        showToast(`Table ${num} created.`);
        render(root, arguments[1]);
      } catch (e) { showToast(e.message, true); }
    });

    root.querySelectorAll("[data-tr-edit-tbl]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tid = btn.getAttribute("data-tr-edit-tbl");
        const tbl = tables.find((x) => x.id === tid);
        if (!tbl) return;
        const cap = Number(global.prompt(`Capacity for ${tbl.table_number}:`, String(tbl.capacity)) || tbl.capacity);
        const st = global.prompt("Status (available, cleaning, blocked, inactive):", tbl.operational_status) || tbl.operational_status;
        try {
          await apiFetch(`/api/admin/tables/${tid}`, { method: "PATCH", body: JSON.stringify({ capacity: cap, operational_status: st, is_active: st !== "inactive" }) });
          showToast("Table updated.");
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelectorAll("[data-tr-del-tbl]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tid = btn.getAttribute("data-tr-del-tbl");
        if (!global.confirm("Deactivate/delete this table?")) return;
        try {
          await apiFetch(`/api/admin/tables/${tid}`, { method: "DELETE" });
          showToast("Table updated.");
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelectorAll("[data-tr-qr]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tid = btn.getAttribute("data-tr-qr");
        const tnum = btn.getAttribute("data-tr-num");
        const modal = document.getElementById("admModal");
        document.getElementById("admModalEyebrow").textContent = "TABLE QR CODE";
        document.getElementById("admModalTitle").textContent = `Table ${tnum}`;
        document.getElementById("admModalBody").innerHTML = `
          <div style="text-align:center;">
            <img src="/api/admin/tables/${encodeURIComponent(tid)}/qr.svg" alt="QR for Table ${escapeHtml(tnum)}" style="max-width:260px;background:#fff;padding:10px;border-radius:12px;" />
            <div style="display:flex;gap:0.5rem;justify-content:center;margin-top:0.85rem;flex-wrap:wrap;">
              <a class="adm-btn adm-btn--primary mono" href="/api/admin/tables/${encodeURIComponent(tid)}/qr.svg" download="table-${escapeHtml(tnum)}-qr.svg">Download SVG</a>
              <button type="button" class="adm-btn adm-btn--outline mono" onclick="window.print()">Print QR</button>
              <button type="button" class="adm-btn adm-btn--outline mono" id="trRegenQrBtn">Regenerate Token</button>
            </div>
          </div>
        `;
        modal.hidden = false;
        modal.setAttribute("aria-hidden", "false");
        document.getElementById("trRegenQrBtn")?.addEventListener("click", async () => {
          try {
            await apiFetch(`/api/admin/tables/${tid}/regenerate-qr`, { method: "POST" });
            showToast("QR token rotated.");
            modal.hidden = true;
            render(root, arguments[1]);
          } catch (e) { showToast(e.message, true); }
        });
      });
    });

    root.querySelectorAll("[data-tr-walkin]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const tid = btn.getAttribute("data-tr-walkin");
        const name = global.prompt("Walk-in guest name:", "Walk-in Guest") || "Walk-in Guest";
        try {
          const out = await apiFetch("/api/admin/dining-sessions/walk-in", { method: "POST", body: JSON.stringify({ table_id: tid, customer_name: name, guest_count: 2 }) });
          showToast(`Session started for ${out.table_number} (PIN: ${out.table_pin})`);
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelectorAll("[data-tr-complete-sess]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        const sid = btn.getAttribute("data-tr-complete-sess");
        try {
          await apiFetch(`/api/admin/dining-sessions/${sid}/complete`, { method: "POST", body: JSON.stringify({ next_table_status: "cleaning" }) });
          showToast("Dining session completed. Table marked for cleaning.");
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelector("#trNewResBtn")?.addEventListener("click", async () => {
      const name = global.prompt("Customer name:");
      const phone = global.prompt("Phone number:");
      const date = global.prompt("Reservation date (YYYY-MM-DD):", new Date().toISOString().slice(0, 10));
      const time = global.prompt("Time (HH:MM, e.g. 19:30):", "19:30");
      const guests = Number(global.prompt("Guest count:", "2") || "2");
      const src = global.prompt("Source (phone, walk_in, staff):", "phone") || "phone";
      if (!name || !phone || !date || !time) return;
      try {
        const r = await apiFetch("/api/admin/reservations", {
          method: "POST",
          body: JSON.stringify({ customer_name: name, customer_phone: phone, reservation_date: date, reservation_time: time, guest_count: guests, source: src }),
        });
        showToast(`Offline reservation ${r.reference_code} created.`);
        render(root, arguments[1]);
      } catch (e) { showToast(e.message, true); }
    });

    root.querySelectorAll("[data-tr-checkin]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          const out = await apiFetch(`/api/admin/reservations/${btn.getAttribute("data-tr-checkin")}/check-in`, { method: "POST", body: JSON.stringify({}) });
          showToast(`Checked in at Table ${out.table_number} (PIN: ${out.table_pin})`);
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelectorAll("[data-tr-noshow]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/admin/reservations/${btn.getAttribute("data-tr-noshow")}/status`, { method: "PATCH", body: JSON.stringify({ status: "no_show" }) });
          showToast("Marked as No-Show.");
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelectorAll("[data-tr-cancel]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/admin/reservations/${btn.getAttribute("data-tr-cancel")}/status`, { method: "PATCH", body: JSON.stringify({ status: "cancelled" }) });
          showToast("Reservation cancelled.");
          render(root, arguments[1]);
        } catch (e) { showToast(e.message, true); }
      });
    });

    root.querySelector("#trStaffOrderBtn")?.addEventListener("click", () => {
      if (!dishes.length || !tables.length) {
        showToast("Ensure active tables and available dishes exist.", true);
        return;
      }
      const modal = document.getElementById("admModal");
      document.getElementById("admModalEyebrow").textContent = "WALK-IN / TABLE ORDER";
      document.getElementById("admModalTitle").textContent = "Create Staff Order";
      document.getElementById("admModalBody").innerHTML = `
        <form id="trStaffOrderForm" style="display:flex;flex-direction:column;gap:0.75rem;">
          <label>Table <select id="trSoTable">${tables.filter((t) => t.is_active).map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.table_number)} (${escapeHtml(t.computed_status)})</option>`).join("")}</select></label>
          <label>Guest Name <input type="text" id="trSoName" value="Walk-in Guest" /></label>
          <label>Dish <select id="trSoDish">${dishes.map((d) => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.name)} — ₹${Number(d.price).toFixed(0)}</option>`).join("")}</select></label>
          <label>Quantity <input type="number" id="trSoQty" value="1" min="1" max="20" /></label>
          <button type="submit" class="adm-btn adm-btn--primary mono">Place Table Order</button>
        </form>
      `;
      modal.hidden = false;
      modal.setAttribute("aria-hidden", "false");
      document.getElementById("trStaffOrderForm")?.addEventListener("submit", async (e) => {
        e.preventDefault();
        try {
          const out = await apiFetch("/api/admin/orders", {
            method: "POST",
            body: JSON.stringify({
              table_id: document.getElementById("trSoTable").value,
              customer_name: document.getElementById("trSoName").value,
              items: [{ dish_id: document.getElementById("trSoDish").value, quantity: Number(document.getElementById("trSoQty").value || 1) }],
            }),
          });
          showToast(`Staff order ${out.order_id} placed for Table ${out.table_number}!`);
          modal.hidden = true;
          render(root, arguments[1]);
        } catch (err) { showToast(err.message, true); }
      });
    });

    root.querySelector("#trSettingsBtn")?.addEventListener("click", async () => {
      const interval = Number(global.prompt("Slot interval (minutes):", String(cfgRes.slot_interval_minutes || 30)) || 30);
      const dur = Number(global.prompt("Default reservation duration (minutes):", String(cfgRes.default_duration_minutes || 90)) || 90);
      const buf = Number(global.prompt("Buffer between bookings (minutes):", String(cfgRes.buffer_minutes || 15)) || 15);
      try {
        await apiFetch("/api/admin/reservation-settings", {
          method: "PATCH",
          body: JSON.stringify({ slot_interval_minutes: interval, default_duration_minutes: dur, buffer_minutes: buf }),
        });
        showToast("Reservation settings updated.");
      } catch (e) { showToast(e.message, true); }
    });
  }

  global.AdminTablesReservations = { render };
})(window);
