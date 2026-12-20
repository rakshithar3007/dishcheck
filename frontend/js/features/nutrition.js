/* ==========================================================================
   DishCheck — Dish Detail Nutrition, Nutrition Menu Filters & Cart Nutrition Summary
   ========================================================================== */
(function (global) {
  "use strict";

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
    return (global.DishCheckRestaurant || global.RESTAURANT)?.slug || "mr-biriyaniwala";
  }

  function fmtVal(val, unit) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "Not available";
    return `${Number(val).toFixed(1).replace(/\.0$/, "")} ${unit}`;
  }

  // ---- 1. Dish Detail Nutrition Card (placed immediately below Ingredients and above Allergen Information) ----
  async function renderDishNutritionCard(dish) {
    if (!dish?.id) return;
    const grid = document.querySelector("#dishDrawer .drawer-grid");
    const fallbackBody = document.querySelector("#dishDrawer .dish-drawer__body");
    const mountParent = grid || fallbackBody;
    if (!mountParent) return;

    let box = document.getElementById("dcDishNutritionBox");
    if (!box) {
      box = document.createElement("section");
      box.id = "dcDishNutritionBox";
      box.className = "drawer-block";
      box.style.cssText = "grid-column:1/-1;margin:0.45rem 0;padding:0.9rem;border-radius:12px;background:#21150F;border:1px solid rgba(199,123,67,0.32);";
      const allergensList = mountParent.querySelector("#drawerAllergens");
      const allergenSection = allergensList ? allergensList.closest(".drawer-block") : null;
      if (allergenSection && allergenSection.parentNode === mountParent) {
        mountParent.insertBefore(box, allergenSection);
      } else {
        mountParent.appendChild(box);
      }
    }
    box.innerHTML = `<div class="drawer-block__head"><h3 class="mono">NUTRITION INFORMATION</h3></div><p style="margin:0.3rem 0 0;font-size:0.8rem;color:#B8A897;">Loading ingredient-based nutrition…</p>`;

    try {
      const res = await fetch(`${getApiBase()}/api/v1/nutrition/dishes/${encodeURIComponent(dish.id)}?restaurant_slug=${encodeURIComponent(getSlug())}`);
      if (!res.ok) {
        box.innerHTML = `<div class="drawer-block__head"><h3 class="mono">NUTRITION INFORMATION</h3></div><p style="margin:0.3rem 0 0;font-size:0.8rem;color:#B8A897;">Nutrition information not yet available.</p>`;
        return;
      }
      const d = await res.json();
      if (!d.available || !d.per_serving) {
        box.innerHTML = `
          <div class="drawer-block__head"><h3 class="mono">NUTRITION INFORMATION</h3><span class="sample-tag mono">Pending</span></div>
          <p style="margin:0.35rem 0 0;font-size:0.8rem;color:#B8A897;">Nutrition information not yet available. Recipe ingredient quantities are awaiting admin verification.</p>
        `;
        return;
      }
      const ps = d.per_serving;
      const badgeColor = d.verification_status === "verified" ? "#4ADE80" : "#E9A33B";
      const rows = [
        ["Calories", fmtVal(ps.calories_kcal, "kcal")],
        ["Protein", fmtVal(ps.protein_g, "g")],
        ["Carbohydrates", fmtVal(ps.carbs_g, "g")],
        ["Total fat", fmtVal(ps.total_fat_g, "g")],
        ["Saturated fat", fmtVal(ps.saturated_fat_g, "g")],
        ["Total sugar", fmtVal(ps.total_sugar_g, "g")],
        ["Added sugar", fmtVal(ps.added_sugar_g, "g")],
        ["Fibre", fmtVal(ps.fibre_g, "g")],
        ["Sodium", fmtVal(ps.sodium_mg, "mg")],
        ["Salt equivalent", fmtVal(ps.salt_g, "g")],
      ];
      const contribs = Array.isArray(d.contributions) ? d.contributions : [];
      const contribHtml = contribs.length
        ? `
          <details style="margin-top:0.6rem;">
            <summary class="mono" style="cursor:pointer;font-size:0.74rem;color:#E9A33B;">View ingredient contribution (${contribs.length})</summary>
            <div style="overflow-x:auto;margin-top:0.45rem;">
              <table style="width:100%;border-collapse:collapse;font-size:0.74rem;color:#D6C7B5;">
                <thead>
                  <tr style="border-bottom:1px solid rgba(199,123,67,0.28);text-align:left;color:#E9A33B;">
                    <th style="padding:0.25rem 0.35rem;">Ingredient</th>
                    <th style="padding:0.25rem 0.35rem;">Quantity</th>
                    <th style="padding:0.25rem 0.35rem;">Protein</th>
                    <th style="padding:0.25rem 0.35rem;">Calories</th>
                  </tr>
                </thead>
                <tbody>
                  ${contribs.map((c) => `
                    <tr style="border-bottom:1px solid rgba(199,123,67,0.12);">
                      <td style="padding:0.25rem 0.35rem;">${esc(c.ingredient_name)}</td>
                      <td class="mono" style="padding:0.25rem 0.35rem;">${esc(String(c.quantity))} ${esc(c.unit)}${c.resolved_grams !== null && c.resolved_grams !== undefined ? ` (${esc(String(c.resolved_grams))}g)` : ""}</td>
                      <td class="mono" style="padding:0.25rem 0.35rem;">${c.status === "ok" ? esc(fmtVal(c.protein_g, "g")) : "Not available"}</td>
                      <td class="mono" style="padding:0.25rem 0.35rem;">${c.status === "ok" ? esc(fmtVal(c.calories_kcal, "kcal")) : "Not available"}</td>
                    </tr>
                  `).join("")}
                </tbody>
              </table>
            </div>
          </details>
        `
        : "";

      box.innerHTML = `
        <div class="drawer-block__head" style="margin-bottom:0.5rem;">
          <h3 class="mono">NUTRITION INFORMATION</h3>
          <span class="mono" style="font-size:0.68rem;padding:0.15rem 0.5rem;border-radius:999px;border:1px solid ${badgeColor};color:${badgeColor};">${esc(String(d.verification_status).toUpperCase())}</span>
        </div>
        <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(95px,1fr));gap:0.4rem;margin-bottom:0.6rem;">
          <div style="background:#17100C;padding:0.35rem 0.5rem;border-radius:8px;"><span class="mono" style="color:#B8A897;display:block;font-size:0.62rem;">CALORIES</span><strong style="color:#F5EBDD;font-size:0.84rem;">${esc(fmtVal(ps.calories_kcal, "kcal"))}</strong></div>
          <div style="background:#17100C;padding:0.35rem 0.5rem;border-radius:8px;"><span class="mono" style="color:#B8A897;display:block;font-size:0.62rem;">PROTEIN</span><strong style="color:#F5EBDD;font-size:0.84rem;">${esc(fmtVal(ps.protein_g, "g"))}</strong></div>
          <div style="background:#17100C;padding:0.35rem 0.5rem;border-radius:8px;"><span class="mono" style="color:#B8A897;display:block;font-size:0.62rem;">SUGAR</span><strong style="color:#F5EBDD;font-size:0.84rem;">${esc(fmtVal(ps.total_sugar_g, "g"))}</strong></div>
          <div style="background:#17100C;padding:0.35rem 0.5rem;border-radius:8px;"><span class="mono" style="color:#B8A897;display:block;font-size:0.62rem;">SALT EQUIV.</span><strong style="color:#F5EBDD;font-size:0.84rem;">${esc(fmtVal(ps.salt_g, "g"))}</strong></div>
        </div>
        <table style="width:100%;border-collapse:collapse;font-size:0.78rem;color:#F5EBDD;">
          <thead>
            <tr style="border-bottom:1px solid rgba(199,123,67,0.3);color:#E9A33B;text-align:left;">
              <th style="padding:0.25rem 0.35rem;">Nutrition</th>
              <th style="padding:0.25rem 0.35rem;text-align:right;">Per serving (${esc(d.serving_size_label)})</th>
            </tr>
          </thead>
          <tbody>
            ${rows.map(([lbl, val]) => `
              <tr style="border-bottom:1px solid rgba(199,123,67,0.12);">
                <td style="padding:0.24rem 0.35rem;color:#D6C7B5;">${esc(lbl)}</td>
                <td class="mono" style="padding:0.24rem 0.35rem;text-align:right;">${esc(val)}</td>
              </tr>
            `).join("")}
          </tbody>
        </table>
        ${contribHtml}
        <p style="margin:0.5rem 0 0;font-size:0.68rem;color:#B8A897;line-height:1.35;">
          Servings: ${esc(String(d.servings))} · Sources: ${esc((d.sources || []).slice(0, 2).join("; ") || "IFCT / USDA")}. ${esc(d.disclaimer)}
        </p>
      `;
    } catch (_) {
      box.innerHTML = `<div class="drawer-block__head"><h3 class="mono">NUTRITION INFORMATION</h3></div><p style="margin:0;font-size:0.8rem;color:#B8A897;">Unable to load nutrition right now.</p>`;
    }
  }

  // ---- 2. Nutrition Menu Filters ----
  function mountNutritionFilters() {
    const controls = document.querySelector(".menu-controls");
    if (!controls || document.getElementById("dcNutritionFilters")) return;

    const bar = document.createElement("div");
    bar.id = "dcNutritionFilters";
    bar.style.cssText = "display:flex;flex-wrap:wrap;gap:0.45rem;align-items:center;padding-top:0.45rem;border-top:1px solid rgba(199,123,67,0.18);";
    bar.innerHTML = `
      <span class="mono" style="font-size:0.68rem;color:#E9A33B;">NUTRITION FILTERS:</span>
      <select id="dcNfProtein" aria-label="Protein filter" style="background:#17100C;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.28rem 0.65rem;font-size:0.75rem;">
        <option value="any">Protein: Any</option>
        <option value="high">High Protein (≥18g)</option>
        <option value="moderate">Moderate Protein (≥10g)</option>
      </select>
      <select id="dcNfCal" aria-label="Calorie filter" style="background:#17100C;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.28rem 0.65rem;font-size:0.75rem;">
        <option value="">Calories: Any</option>
        <option value="300">Max 300 kcal</option>
        <option value="500">Max 500 kcal</option>
        <option value="700">Max 700 kcal</option>
      </select>
      <select id="dcNfSugar" aria-label="Sugar filter" style="background:#17100C;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.28rem 0.65rem;font-size:0.75rem;">
        <option value="any">Sugar: Any</option>
        <option value="lower">Lower Sugar (≤6g)</option>
      </select>
      <select id="dcNfSodium" aria-label="Sodium filter" style="background:#17100C;border:1px solid #59402B;color:#F5EBDD;border-radius:999px;padding:0.28rem 0.65rem;font-size:0.75rem;">
        <option value="any">Sodium: Any</option>
        <option value="lower">Lower Sodium (≤500mg)</option>
      </select>
      <span id="dcNfCount" class="mono" style="font-size:0.72rem;color:#B8A897;"></span>
    `;
    controls.appendChild(bar);

    const applyFilter = async () => {
      const protein = bar.querySelector("#dcNfProtein").value;
      const maxCal = bar.querySelector("#dcNfCal").value;
      const sugar = bar.querySelector("#dcNfSugar").value;
      const sodium = bar.querySelector("#dcNfSodium").value;
      const countEl = bar.querySelector("#dcNfCount");
      const grid = document.getElementById("dishGrid");
      if (!grid) return;

      if (protein === "any" && !maxCal && sugar === "any" && sodium === "any") {
        countEl.textContent = "";
        grid.querySelectorAll(".dish-card").forEach((card) => (card.style.display = ""));
        return;
      }

      const qs = new URLSearchParams({ restaurant_slug: getSlug(), protein, sugar, sodium });
      if (maxCal) qs.set("max_calories_kcal", maxCal);
      try {
        const res = await fetch(`${getApiBase()}/api/v1/nutrition/filter?${qs.toString()}`);
        const data = await res.json();
        const allowedIds = new Set((data.items || []).map((x) => x.dish_id));
        countEl.textContent = `${allowedIds.size} match(es)`;
        grid.querySelectorAll(".dish-card").forEach((card) => {
          const did = card.getAttribute("data-dish-id") || card.querySelector("[data-dish-id]")?.getAttribute("data-dish-id") || "";
          card.style.display = !did || allowedIds.has(did) ? "" : "none";
        });
      } catch (_) {}
    };

    bar.querySelectorAll("select").forEach((sel) => sel.addEventListener("change", applyFilter));
  }

  // ---- 3. Cart Nutrition Summary ----
  async function updateCartNutrition() {
    const drawer = document.getElementById("cartDrawer");
    if (!drawer) return;
    let box = document.getElementById("dcCartNutritionBox");
    const items = global.__dishcheckCart?.getItems?.() || [];
    if (!items.length) {
      if (box) box.hidden = true;
      return;
    }
    if (!box) {
      box = document.createElement("div");
      box.id = "dcCartNutritionBox";
      box.style.cssText = "margin:0.65rem 0;padding:0.7rem;border-radius:10px;background:#21150F;border:1px solid rgba(199,123,67,0.3);font-size:0.76rem;";
      const foot = drawer.querySelector(".cart-drawer__foot, .cart-summary, #cartCheckoutBtn")?.parentNode;
      if (foot) foot.insertBefore(box, foot.firstChild);
      else drawer.appendChild(box);
    }
    box.hidden = false;
    try {
      const res = await fetch(`${getApiBase()}/api/v1/nutrition/cart-summary`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          restaurant_slug: getSlug(),
          items: items.map((it) => ({ dish_id: it.dish_id || it.id, quantity: it.quantity || 1 })),
        }),
      });
      const data = await res.json();
      const t = data.totals || {};
      if (!data.counted_dishes) {
        box.innerHTML = `<span class="mono" style="color:#E9A33B;">CART NUTRITION</span><p style="margin:0.25rem 0 0;color:#B8A897;">Nutrition estimates are not yet available for the selected items.</p>`;
        return;
      }
      box.innerHTML = `
        <div class="mono" style="color:#E9A33B;font-size:0.68rem;margin-bottom:0.25rem;">ESTIMATED CART NUTRITION (${data.is_complete ? "Complete" : "Partial"})</div>
        <div style="color:#F5EBDD;">
          ${esc(fmtVal(t.calories_kcal, "kcal"))} · Protein ${esc(fmtVal(t.protein_g, "g"))} · Carbs ${esc(fmtVal(t.carbs_g, "g"))} · Fat ${esc(fmtVal(t.total_fat_g, "g"))} · Sugar ${esc(fmtVal(t.total_sugar_g, "g"))} · Fibre ${esc(fmtVal(t.fibre_g, "g"))} · Sodium ${esc(fmtVal(t.sodium_mg, "mg"))}
        </div>
        ${!data.is_complete ? `<p style="margin:0.25rem 0 0;color:#f59e9b;font-size:0.7rem;">Incomplete: missing nutrition for ${esc((data.incomplete_dishes || []).join(", "))}.</p>` : ""}
      `;
    } catch (_) {}
  }

  document.addEventListener("DOMContentLoaded", () => {
    mountNutritionFilters();
    global.addEventListener("dishcheck:dish-selected", (e) => {
      if (e.detail?.dish) renderDishNutritionCard(e.detail.dish);
    });
    document.getElementById("navCartBtn")?.addEventListener("click", () => setTimeout(updateCartNutrition, 120));
    document.addEventListener("click", (e) => {
      if (e.target.closest("[data-add-dish], .cart-qty-btn, .add-to-cart")) {
        setTimeout(updateCartNutrition, 150);
      }
    });
  });

  global.DishCheckNutritionUI = { renderDishNutritionCard, updateCartNutrition };
})(window);
