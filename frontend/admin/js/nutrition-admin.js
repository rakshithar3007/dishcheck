/* ==========================================================================
   DishCheck Admin — Ingredient & Dish Nutrition Management Module
   ========================================================================== */
(function (global) {
  "use strict";

  async function render(root, { apiFetch, showToast, escapeHtml }) {
    const [ingsRes, dishesRes, auditRes] = await Promise.all([
      apiFetch("/api/admin/nutrition/ingredients"),
      apiFetch("/api/v1/admin/dishes"),
      apiFetch("/api/admin/nutrition/audit-report"),
    ]);
    const ingredients = ingsRes.items || [];
    const dishes = (dishesRes.items || []).filter((d) => !d.is_archived);
    const audit = auditRes.counts || {};
    let selectedDishId = dishes[0]?.id || "";

    root.innerHTML = `
      <div class="kpi-grid" style="margin-bottom:1rem;">
        <div class="kpi-card"><span class="mono">COMPLETE</span><strong style="color:#4ADE80;">${audit.complete || 0}</strong></div>
        <div class="kpi-card"><span class="mono">PARTIAL</span><strong style="color:#E9A33B;">${audit.partial || 0}</strong></div>
        <div class="kpi-card"><span class="mono">AWAITING QTY</span><strong>${audit.awaiting_quantities || 0}</strong></div>
        <div class="kpi-card"><span class="mono">VERIFIED</span><strong>${audit.verified || 0}</strong></div>
        <div class="kpi-card"><span class="mono">ESTIMATED</span><strong>${audit.estimated || 0}</strong></div>
      </div>

      <div class="adm-panel" style="margin-bottom:1.25rem;">
        <div class="adm-panel__head" style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
          <div>
            <span class="eyebrow mono">RECIPE &amp; SERVING CALCULATOR</span>
            <h3 style="margin:0.2rem 0 0;">Dish Nutrition Calculator</h3>
          </div>
          <div style="display:flex;gap:0.45rem;flex-wrap:wrap;align-items:center;">
            <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" id="naExportCsvBtn">Export CSVs</button>
            <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono" id="naImportCsvBtn">Import CSVs</button>
            <select id="naDishSelect" style="min-width:220px;">
              ${dishes.map((d) => `<option value="${escapeHtml(d.id)}">${escapeHtml(d.name)}</option>`).join("")}
            </select>
          </div>
        </div>
        <div id="naDishWorkspace" style="margin-top:0.85rem;">Loading dish recipe…</div>
      </div>

      <div class="adm-panel">
        <div class="adm-panel__head" style="display:flex;justify-content:space-between;align-items:center;gap:0.75rem;flex-wrap:wrap;">
          <div>
            <span class="eyebrow mono">IFCT 2017 &amp; USDA FOODDATA CENTRAL</span>
            <h3 style="margin:0.2rem 0 0;">Ingredient Nutrition Database (${ingredients.length})</h3>
          </div>
          <button type="button" class="adm-btn adm-btn--primary mono" id="naAddIngBtn">+ Add Custom Ingredient</button>
        </div>
        <div class="adm-table-wrap" style="overflow-x:auto;margin-top:0.75rem;max-height:360px;overflow-y:auto;">
          <table class="adm-table">
            <thead>
              <tr><th>Ingredient</th><th>Category</th><th>kcal/100g</th><th>Protein</th><th>Carbs</th><th>Fat</th><th>Sodium</th><th>Source</th><th>Status</th></tr>
            </thead>
            <tbody>
              ${ingredients.map((i) => `
                <tr>
                  <td><strong>${escapeHtml(i.name)}</strong></td>
                  <td class="mono">${escapeHtml(i.category)}</td>
                  <td class="mono">${i.calories_kcal ?? "—"}</td>
                  <td class="mono">${i.protein_g ?? "—"}g</td>
                  <td class="mono">${i.carbs_g ?? "—"}g</td>
                  <td class="mono">${i.total_fat_g ?? "—"}g</td>
                  <td class="mono">${i.sodium_mg ?? "—"}mg</td>
                  <td style="font-size:0.76rem;">${escapeHtml(i.nutrition_source)}</td>
                  <td><span class="badge mono">${escapeHtml(i.verification_status)}</span></td>
                </tr>
              `).join("")}
            </tbody>
          </table>
        </div>
      </div>
    `;

    async function loadDishWorkspace(did) {
      const ws = root.querySelector("#naDishWorkspace");
      if (!did || !ws) return;
      const data = await apiFetch(`/api/admin/nutrition/dishes/${encodeURIComponent(did)}`);
      const ings = data.ingredients || [];
      const nut = data.nutrition || {};
      const ps = nut.per_serving || {};

      ws.innerHTML = `
        <div style="display:flex;gap:0.75rem;flex-wrap:wrap;margin-bottom:0.75rem;align-items:end;">
          <label>Servings <input type="number" id="naServings" value="${nut.servings || 1}" step="0.5" min="0.5" style="width:90px;" /></label>
          <label>Serving Size Label <input type="text" id="naServingLabel" value="${escapeHtml(nut.serving_size_label || "1 serving")}" /></label>
          <button type="button" class="adm-btn adm-btn--outline mono" id="naAddRowBtn">+ Add Ingredient Row</button>
          <button type="button" class="adm-btn adm-btn--primary mono" id="naCalcBtn">Calculate &amp; Save Nutrition</button>
          ${nut.available && nut.verification_status !== "verified" ? `<button type="button" class="adm-btn adm-btn--outline mono" id="naVerifyBtn">Mark Verified</button>` : ""}
        </div>
        <div id="naIngRows" style="display:flex;flex-direction:column;gap:0.45rem;margin-bottom:0.85rem;">
          ${ings.map((r) => rowHtml(r)).join("")}
        </div>
        <div style="padding:0.75rem;border-radius:10px;background:#1A1510;border:1px solid rgba(199,123,67,0.3);">
          <div class="mono" style="font-size:0.72rem;color:#E9A33B;">CALCULATED PER SERVING · STATUS: ${escapeHtml((nut.verification_status || "unavailable").toUpperCase())} (${escapeHtml(nut.completeness_status || "unavailable")})</div>
          ${nut.available ? `
            <div class="mono" style="margin-top:0.35rem;font-size:0.85rem;">
              Calories: ${ps.calories_kcal ?? "—"} kcal · Protein: ${ps.protein_g ?? "—"}g · Carbs: ${ps.carbs_g ?? "—"}g · Fat: ${ps.total_fat_g ?? "—"}g · Sugar: ${ps.total_sugar_g ?? "—"}g · Fibre: ${ps.fibre_g ?? "—"}g · Sodium: ${ps.sodium_mg ?? "—"}mg
            </div>
          ` : `<p style="margin:0.3rem 0 0;color:#B8A897;">Add ingredient quantities above and click Calculate &amp; Save Nutrition.</p>`}
        </div>
      `;

      function rowHtml(r = {}) {
        return `
          <div class="na-ing-row" style="display:flex;gap:0.45rem;flex-wrap:wrap;align-items:center;">
            <input type="text" class="na-ing-name" placeholder="Ingredient name" value="${escapeHtml(r.ingredient_name || "")}" list="naRefList" style="flex:1 1 180px;" />
            <input type="number" class="na-ing-qty" placeholder="Qty" step="0.1" min="0.1" value="${r.quantity || 100}" style="width:90px;" />
            <select class="na-ing-unit">
              ${["g", "ml", "kg", "l", "piece", "tsp", "tbsp", "cup"].map((u) => `<option value="${u}" ${(r.unit || "g") === u ? "selected" : ""}>${u}</option>`).join("")}
            </select>
            <button type="button" class="adm-btn adm-btn--outline adm-btn--sm mono na-rm-row">✕</button>
          </div>
        `;
      }

      if (!document.getElementById("naRefList")) {
        const dl = document.createElement("datalist");
        dl.id = "naRefList";
        dl.innerHTML = ingredients.map((i) => `<option value="${escapeHtml(i.name)}">`).join("");
        root.appendChild(dl);
      }

      ws.querySelector("#naAddRowBtn")?.addEventListener("click", () => {
        ws.querySelector("#naIngRows")?.insertAdjacentHTML("beforeend", rowHtml());
      });
      ws.addEventListener("click", (e) => {
        if (e.target.closest(".na-rm-row")) e.target.closest(".na-ing-row")?.remove();
      });

      ws.querySelector("#naCalcBtn")?.addEventListener("click", async () => {
        const rows = Array.from(ws.querySelectorAll(".na-ing-row")).map((el) => ({
          ingredient_name: el.querySelector(".na-ing-name").value.trim(),
          quantity: Number(el.querySelector(".na-ing-qty").value || 0),
          unit: el.querySelector(".na-ing-unit").value,
        })).filter((x) => x.ingredient_name && x.quantity > 0);
        try {
          await apiFetch(`/api/admin/nutrition/dishes/${encodeURIComponent(did)}/ingredients`, {
            method: "PUT",
            body: JSON.stringify({ items: rows }),
          });
          await apiFetch(`/api/admin/nutrition/dishes/${encodeURIComponent(did)}/calculate`, {
            method: "POST",
            body: JSON.stringify({
              servings: Number(ws.querySelector("#naServings").value || 1),
              serving_size_label: ws.querySelector("#naServingLabel").value || "1 serving",
              force_overwrite_verified: true,
            }),
          });
          showToast("Nutrition calculated and saved.");
          loadDishWorkspace(did);
        } catch (err) { showToast(err.message, true); }
      });

      ws.querySelector("#naVerifyBtn")?.addEventListener("click", async () => {
        try {
          await apiFetch(`/api/admin/nutrition/dishes/${encodeURIComponent(did)}/verify`, { method: "POST" });
          showToast("Dish nutrition marked verified.");
          loadDishWorkspace(did);
        } catch (err) { showToast(err.message, true); }
      });
    }

    root.querySelector("#naDishSelect")?.addEventListener("change", (e) => {
      selectedDishId = e.target.value;
      loadDishWorkspace(selectedDishId);
    });

    root.querySelector("#naAddIngBtn")?.addEventListener("click", async () => {
      const name = global.prompt("Ingredient name:");
      if (!name) return;
      const kcal = global.prompt("Calories per 100g (leave blank if unknown):");
      const prot = global.prompt("Protein (g per 100g):");
      try {
        await apiFetch("/api/admin/nutrition/ingredients", {
          method: "POST",
          body: JSON.stringify({
            name,
            calories_kcal: kcal ? Number(kcal) : null,
            protein_g: prot ? Number(prot) : null,
            verification_status: kcal ? "estimated" : "insufficient_data",
          }),
        });
        showToast(`Ingredient '${name}' saved.`);
        render(root, arguments[1]);
      } catch (err) { showToast(err.message, true); }
    });

    root.querySelector("#naExportCsvBtn")?.addEventListener("click", async () => {
      try {
        const out = await apiFetch("/api/admin/nutrition/export-csvs", { method: "POST" });
        showToast(`Exported ${out.dish_nutrition_summary?.rows || 0} dish summaries to data/nutrition/.`);
      } catch (err) { showToast(err.message, true); }
    });

    root.querySelector("#naImportCsvBtn")?.addEventListener("click", async () => {
      try {
        const out = await apiFetch("/api/admin/nutrition/import-csvs", { method: "POST" });
        showToast(`Imported ${out.ingredients_imported || 0} ingredients, recalculated ${out.dishes_recalculated || 0} dishes.`);
        render(root, arguments[1]);
      } catch (err) { showToast(err.message, true); }
    });

    if (selectedDishId) loadDishWorkspace(selectedDishId);
  }

  global.AdminNutrition = { render };
})(window);
