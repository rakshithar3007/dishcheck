/* ==========================================================================
   DISHCHECK DIGITAL MENU — Main Runtime
   Reads active restaurant configuration from window.resolveRestaurantConfig()
   ========================================================================== */

(() => {
  "use strict";

  const RESTAURANT =
    typeof window.resolveRestaurantConfig === "function"
      ? window.resolveRestaurantConfig()
      : null;

  if (!RESTAURANT) return;

  const prefersReducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const isTouch = window.matchMedia("(hover: none), (pointer: coarse)").matches;
  const hasGSAP = typeof window.gsap !== "undefined" && typeof window.ScrollTrigger !== "undefined";
  const isHttpOrigin = Boolean(window.location?.protocol?.startsWith("http"));
  function resolveAssetSrc(src) {
    if (!src) return isHttpOrigin ? "/public/images/ui/dish-fallback.webp" : "public/images/ui/dish-fallback.webp";
    if (isHttpOrigin && src.startsWith("public/")) return `/${src}`;
    return src;
  }

  function normalizeRestaurantAssets(rest) {
    if (!rest || !isHttpOrigin) return;
    (rest.dishes || []).forEach((d) => {
      if (d.image) d.image = resolveAssetSrc(d.image);
    });
    if (rest.categoryMeta) {
      Object.values(rest.categoryMeta).forEach((m) => {
        if (m && m.image) m.image = resolveAssetSrc(m.image);
      });
    }
    if (rest.hero?.signatureClips) {
      rest.hero.signatureClips.forEach((s) => {
        if (s && s.still) s.still = resolveAssetSrc(s.still);
      });
    }
    if (rest.media) {
      Object.keys(rest.media).forEach((k) => {
        if (typeof rest.media[k] === "string" && rest.media[k].startsWith("public/")) {
          rest.media[k] = resolveAssetSrc(rest.media[k]);
        }
      });
    }
  }

  normalizeRestaurantAssets(RESTAURANT);
  const FALLBACK_DISH_IMAGE = resolveAssetSrc("public/images/ui/dish-fallback.webp");

  window.__dcImgFallback = function dcImgFallback(img) {
    if (!img || img.dataset.dcFallbackDone === "1") return;
    img.dataset.dcFallbackDone = "1";
    img.src = FALLBACK_DISH_IMAGE;
  };

  if (hasGSAP) {
    gsap.registerPlugin(ScrollTrigger);
  }

  /* ------------------------------------------------------------------------
     Centralized Modal Scroll Lock Lifecycle
     ------------------------------------------------------------------------ */
  function syncScrollLock(lenis) {
    const preloaderActive = Boolean(document.querySelector("#sitePreloader:not(.is-hidden)"));
    const introActive = Boolean(document.querySelector("#cinematicIntro:not(.is-done)"));
    const anyOpen =
      preloaderActive ||
      introActive ||
      Boolean(
        document.querySelector(
          "#dishDrawer.is-open, #cartDrawer.is-open, #paymentModal.is-open, #postOrderReviewView.is-open, #menuOverlay.is-open, #orderConfirmationView:not([hidden]), #orderTrackingView:not([hidden])"
        )
      );
    if (anyOpen) {
      document.documentElement.style.overflow = "hidden";
      document.body.style.overflow = "hidden";
      if (lenis) lenis.stop();
    } else {
      document.documentElement.style.overflow = "";
      document.body.style.overflow = "";
      if (lenis) lenis.start();
    }
  }

  /* ------------------------------------------------------------------------
     Apply Configurable Restaurant Theme & Document Metadata
     ------------------------------------------------------------------------ */
  function applyRestaurantTheme() {
    const t = RESTAURANT.theme || {};
    const rootStyle = document.documentElement.style;
    if (t.primaryColor) rootStyle.setProperty("--saffron", t.primaryColor);
    if (t.brightAccent) rootStyle.setProperty("--saffron-bright", t.brightAccent);
    if (t.secondaryColor) rootStyle.setProperty("--copper", t.secondaryColor);
    if (t.chilliAccent) rootStyle.setProperty("--chilli", t.chilliAccent);
    if (t.bgInk) rootStyle.setProperty("--ink-950", t.bgInk);
    if (t.surfaceInk) rootStyle.setProperty("--ink-900", t.surfaceInk);
    if (t.cardInk) rootStyle.setProperty("--ink-850", t.cardInk);
    if (t.fontDisplay) rootStyle.setProperty("--font-display", t.fontDisplay);
    if (t.fontBody) rootStyle.setProperty("--font-body", t.fontBody);
    if (t.fontMono) rootStyle.setProperty("--font-mono", t.fontMono);

    document.title = `${RESTAURANT.name} — Digital Menu & Kitchen`;
    const metaDesc = document.querySelector('meta[name="description"]');
    if (metaDesc) {
      metaDesc.setAttribute("content", `${RESTAURANT.name}: ${RESTAURANT.tagline}. Explore dishes, ingredients, allergen notes, and reviews.`);
    }
  }

  /* ------------------------------------------------------------------------
     Utility: Rolling Link Hover & Clock Helpers
     ------------------------------------------------------------------------ */
  function initRollLinks() {
    document.querySelectorAll("[data-roll]").forEach((el) => {
      if (el.dataset.rollReady) return;
      const text = el.textContent.trim();
      if (!text || el.querySelector("svg, .nav__wordmark")) return;
      el.dataset.rollReady = "1";
      el.innerHTML = `<span class="roll-wrap"><span class="roll-orig">${text}</span><span class="roll-clone" aria-hidden="true">${text}</span></span>`;
    });
  }

  function getZonedClock(timeZone) {
    const now = new Date();
    const parts = new Intl.DateTimeFormat("en-GB", {
      timeZone,
      weekday: "short",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    }).formatToParts(now);

    const map = {};
    parts.forEach((p) => {
      map[p.type] = p.value;
    });

    const dayNames = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
    const dayIndex = dayNames.indexOf(map.weekday);
    const hh = parseInt(map.hour === "24" ? "00" : map.hour, 10);
    const mm = parseInt(map.minute, 10);
    return {
      dayIndex: dayIndex >= 0 ? dayIndex : now.getDay(),
      hhmm: hh * 100 + mm,
      formatted: `${String(hh).padStart(2, "0")}:${String(mm).padStart(2, "0")}`,
    };
  }

  function formatHHMM(val) {
    const h = Math.floor(val / 100);
    const m = val % 100;
    return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}`;
  }

  function formatPrice(amount) {
    return `${RESTAURANT.currencySymbol || "₹"}${amount}`;
  }

  function updateOpenStatus() {
    const pill = document.getElementById("navStatus");
    const label = document.getElementById("navStatusText");
    const heroAvail = document.getElementById("heroAvailability");
    const heroAvailText = document.getElementById("heroAvailText");
    const visitClock = document.getElementById("visitClock");
    const visitStatus = document.getElementById("visitStatus");
    if (!pill || !label) return;

    const { dayIndex, hhmm, formatted } = getZonedClock(RESTAURANT.timezone);
    const todaySlots = (RESTAURANT.schedule && RESTAURANT.schedule[dayIndex]) || [];
    let isOpen = false;
    let nextOpenLabel = null;

    for (const [start, end] of todaySlots) {
      if (hhmm >= start && hhmm < end) {
        isOpen = true;
        break;
      }
      if (hhmm < start && !nextOpenLabel) {
        nextOpenLabel = `opens ${formatHHMM(start)}`;
      }
    }

    if (!isOpen && !nextOpenLabel && RESTAURANT.schedule) {
      for (let offset = 1; offset <= 7; offset++) {
        const d = (dayIndex + offset) % 7;
        const slots = RESTAURANT.schedule[d] || [];
        if (slots.length > 0) {
          const dayShort = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"][d];
          nextOpenLabel = offset === 1 ? `opens ${formatHHMM(slots[0][0])}` : `opens ${dayShort} ${formatHHMM(slots[0][0])}`;
          break;
        }
      }
    }

    const statusText =
      typeof RESTAURANT.isOpenOverride === "boolean"
        ? RESTAURANT.isOpenOverride
          ? "Open now"
          : "Closed · kitchen paused"
        : isOpen
        ? "Open now"
        : `Closed · ${nextOpenLabel || "check hours"}`;
    const effectiveOpen = typeof RESTAURANT.isOpenOverride === "boolean" ? RESTAURANT.isOpenOverride : isOpen;
    pill.classList.toggle("is-open", effectiveOpen);
    label.textContent = statusText;
    if (heroAvail) heroAvail.classList.toggle("is-open", effectiveOpen);
    if (heroAvailText) heroAvailText.textContent = `${statusText} · ${RESTAURANT.hoursSummary}`;
    if (visitClock) visitClock.textContent = `${RESTAURANT.city} · ${formatted}`;
    if (visitStatus) visitStatus.textContent = statusText;
  }

  /* ------------------------------------------------------------------------
     Utility: Custom Cursor & Magnetic Controls
     ------------------------------------------------------------------------ */
  function initCursor() {
    if (isTouch || prefersReducedMotion || !hasGSAP) return;
    const cursor = document.getElementById("cursor");
    const cursorLabel = document.getElementById("cursorLabel");
    if (!cursor || !cursorLabel) return;

    const dot = cursor.querySelector(".cursor__dot");
    const ring = cursor.querySelector(".cursor__ring");

    const xDot = gsap.quickTo(dot, "left", { duration: 0.08, ease: "power2.out" });
    const yDot = gsap.quickTo(dot, "top", { duration: 0.08, ease: "power2.out" });
    const xRing = gsap.quickTo(ring, "left", { duration: 0.28, ease: "power3.out" });
    const yRing = gsap.quickTo(ring, "top", { duration: 0.28, ease: "power3.out" });

    window.addEventListener("pointermove", (e) => {
      cursor.classList.add("is-visible");
      xDot(e.clientX);
      yDot(e.clientY);
      xRing(e.clientX);
      yRing(e.clientY);

      const target = e.target.closest("[data-cursor]");
      if (target && target.dataset.cursor) {
        cursorLabel.textContent = target.dataset.cursor;
        cursor.classList.add("has-label");
      } else {
        cursor.classList.remove("has-label");
      }
    });

    document.addEventListener("pointerleave", () => {
      cursor.classList.remove("is-visible");
    });

    document.querySelectorAll("[data-magnetic]").forEach((btn) => {
      btn.addEventListener("pointermove", (e) => {
        const rect = btn.getBoundingClientRect();
        const dx = (e.clientX - (rect.left + rect.width / 2)) * 0.24;
        const dy = (e.clientY - (rect.top + rect.height / 2)) * 0.24;
        gsap.to(btn, { x: dx, y: dy, duration: 0.35, ease: "power3.out" });
      });
      btn.addEventListener("pointerleave", () => {
        gsap.to(btn, { x: 0, y: 0, duration: 0.45, ease: "elastic.out(1, 0.45)" });
      });
    });
  }

  /* ------------------------------------------------------------------------
     Section 1 · Restaurant-Branded Navigation
     ------------------------------------------------------------------------ */
  function initNav(lenis) {
    const nav = document.getElementById("nav");
    const brandName = document.getElementById("navBrandName");
    const overlayBrand = document.getElementById("overlayBrand");
    const overlayHours = document.getElementById("overlayHours");
    const overlayPhone = document.getElementById("overlayPhone");
    const burgerBtn = document.getElementById("burgerBtn");
    const overlay = document.getElementById("menuOverlay");

    if (brandName) {
      brandName.innerHTML = `<span>${RESTAURANT.namePrefix}</span><em>${RESTAURANT.nameEmphasis}</em>`;
    }
    if (overlayBrand) overlayBrand.textContent = `${RESTAURANT.name.toUpperCase()} · DIGITAL MENU`;
    if (overlayHours) overlayHours.textContent = RESTAURANT.hoursSummary;
    if (overlayPhone) {
      overlayPhone.textContent = RESTAURANT.phone;
      overlayPhone.href = RESTAURANT.phoneHref;
    }

    updateOpenStatus();
    setInterval(updateOpenStatus, 30000);

    let lastY = window.scrollY;
    const onScrollY = (y) => {
      if (!nav) return;
      if (overlay && overlay.classList.contains("is-open")) return;
      if (y > 90 && y > lastY + 4) {
        nav.classList.add("is-hidden");
      } else if (y < lastY - 4 || y <= 40) {
        nav.classList.remove("is-hidden");
      }
      lastY = y;
    };

    if (lenis) {
      lenis.on("scroll", ({ scroll }) => onScrollY(scroll));
    } else {
      window.addEventListener("scroll", () => onScrollY(window.scrollY), { passive: true });
    }

    function toggleOverlay(force) {
      if (!burgerBtn || !overlay) return;
      const open = typeof force === "boolean" ? force : !overlay.classList.contains("is-open");
      burgerBtn.setAttribute("aria-expanded", String(open));
      overlay.setAttribute("aria-hidden", String(!open));
      overlay.classList.toggle("is-open", open);
      if (nav && open) nav.classList.remove("is-hidden");
      syncScrollLock(lenis);
    }

    if (burgerBtn) {
      burgerBtn.addEventListener("click", () => toggleOverlay());
    }
    document.querySelectorAll("[data-overlay-link]").forEach((link) => {
      link.addEventListener("click", () => toggleOverlay(false));
    });

    document.querySelectorAll('a[href^="#"]').forEach((anchor) => {
      anchor.addEventListener("click", (e) => {
        const href = anchor.getAttribute("href");
        if (!href || href === "#") return;
        const target = document.querySelector(href);
        if (!target) return;
        e.preventDefault();
        if (lenis) {
          lenis.scrollTo(target, { duration: 1.05 });
        } else {
          target.scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth" });
        }
      });
    });
  }

  /* ------------------------------------------------------------------------
     Section 2 · Stage 2: Multi-Dish Restaurant Hero
     ------------------------------------------------------------------------ */
  function initHero(openDishById) {
    const heroEl = document.getElementById("hero");
    const eyebrowEl = document.getElementById("heroBrandEyebrow");
    const titleL1El = document.getElementById("heroTitleL1");
    const titleL2El = document.getElementById("heroTitleL2");
    const welcomeEl = document.getElementById("heroWelcome");
    const exploreLabelEl = document.getElementById("heroExploreLabel");
    const wordEl = document.getElementById("heroWord");
    const coursesWrap = document.getElementById("heroCoursePills");
    const mosaicEl = document.getElementById("heroMosaic");
    const heroGlowEl = heroEl?.querySelector(".hero__glow");
    const heroParticles = heroEl ? Array.from(heroEl.querySelectorAll(".hero__particle")) : [];
    const heroScrollCueEl = document.getElementById("heroScrollCue");

    const signatures = RESTAURANT.hero?.signatureClips || [];
    const dishLookup = new Map((RESTAURANT.dishes || []).map((d) => [d.id, d]));

    if (!heroEl || !signatures.length) {
      return { playIntro: () => {} };
    }

    if (eyebrowEl) eyebrowEl.textContent = `${RESTAURANT.name.toUpperCase()} · ${RESTAURANT.hero.eyebrow}`;
    if (titleL1El && RESTAURANT.hero.headlineLine1) titleL1El.textContent = RESTAURANT.hero.headlineLine1;
    if (titleL2El && RESTAURANT.hero.headlineLine2) titleL2El.textContent = RESTAURANT.hero.headlineLine2;
    if (welcomeEl) welcomeEl.textContent = RESTAURANT.hero.welcome;
    if (exploreLabelEl) exploreLabelEl.textContent = RESTAURANT.hero.ctaLabel || "Explore Menu";
    if (wordEl) wordEl.textContent = RESTAURANT.nameEmphasis || RESTAURANT.name;

    // Build featured dish entries combining signature clip metadata & actual menu dish
    const heroItems = signatures.map((sig, idx) => {
      const dish = dishLookup.get(sig.dishId) || RESTAURANT.dishes[idx % RESTAURANT.dishes.length];
      return {
        index: idx,
        dishId: dish?.id || sig.dishId,
        word: sig.word,
        label: dish?.name || `${sig.titleLine1} ${sig.titleLine2}`,
        category: dish?.category || sig.category,
        image: dish?.image || sig.still,
        price: dish ? formatPrice(dish.price) : "",
        accent: sig.accent || "var(--saffron)",
      };
    });

    let activeIdx = 0;

    // Build multi-course interactive pills
    if (coursesWrap) {
      coursesWrap.innerHTML = heroItems
        .map(
          (item, i) => `
          <button type="button" class="hero__course-pill ${i === 0 ? "is-active" : ""}" data-hero-course="${i}">
            ${item.word}
          </button>`
        )
        .join("");
    }

    // Build right-column multi-dish mosaic (1 spotlight + 4 peripheral real dishes)
    const mosaicTiles = heroItems.slice(1, 5);
    if (mosaicEl) {
      const lead = heroItems[0];
      mosaicEl.innerHTML = `
        <button type="button" class="hero-mosaic__spotlight" id="heroSpotlightBtn" data-dish-open="${lead.dishId}" data-cursor="Inspect">
          <img id="heroSpotlightImg" src="${lead.image || FALLBACK_DISH_IMAGE}" alt="${lead.label}" loading="eager" fetchpriority="high" onerror="window.__dcImgFallback(this)" />
          <div class="hero-mosaic__caption">
            <span class="hero-mosaic__cat mono" id="heroSpotlightCat">${lead.category.toUpperCase()}</span>
            <strong class="hero-mosaic__name" id="heroSpotlightName">${lead.label}</strong>
            <div class="hero-mosaic__foot mono">
              <span id="heroSpotlightPrice">${lead.price}</span>
              <span>Inspect Dish →</span>
            </div>
          </div>
        </button>

        <div class="hero-mosaic__stack" id="heroMosaicStack">
          ${mosaicTiles
            .map(
              (tile) => `
            <button type="button" class="hero-mosaic__tile" data-hero-tile="${tile.index}" data-dish-open="${tile.dishId}" data-cursor="Taste">
              <img src="${tile.image || FALLBACK_DISH_IMAGE}" alt="${tile.label}" loading="eager" onerror="window.__dcImgFallback(this)" />
              <div class="hero-mosaic__tile-meta">
                <span class="hero-mosaic__tile-tag mono">${tile.word.toUpperCase()}</span>
                <strong class="hero-mosaic__tile-name">${tile.label}</strong>
              </div>
            </button>`
            )
            .join("")}
        </div>
      `;
    }

    const spotlightBtn = document.getElementById("heroSpotlightBtn");
    const spotlightImg = document.getElementById("heroSpotlightImg");
    const spotlightCat = document.getElementById("heroSpotlightCat");
    const spotlightName = document.getElementById("heroSpotlightName");
    const spotlightPrice = document.getElementById("heroSpotlightPrice");

    function setSpotlight(idx) {
      const item = heroItems[idx];
      if (!item) return;
      activeIdx = idx;

      if (hasGSAP && !prefersReducedMotion) {
        gsap.to(heroEl, { "--accent": item.accent, duration: 0.55, ease: "power2.out" });
      } else {
        heroEl.style.setProperty("--accent", item.accent);
      }

      if (coursesWrap) {
        coursesWrap.querySelectorAll(".hero__course-pill").forEach((pill, i) => {
          pill.classList.toggle("is-active", i === idx);
        });
      }

      if (mosaicEl) {
        mosaicEl.querySelectorAll(".hero-mosaic__tile").forEach((tile) => {
          tile.classList.toggle("is-spotlight", parseInt(tile.dataset.heroTile, 10) === idx);
        });
      }

      if (spotlightBtn) spotlightBtn.dataset.dishOpen = item.dishId;
      if (spotlightCat) spotlightCat.textContent = item.category.toUpperCase();
      if (spotlightName) spotlightName.textContent = item.label;
      if (spotlightPrice) spotlightPrice.textContent = item.price;

      if (spotlightImg) {
        if (hasGSAP && !prefersReducedMotion) {
          gsap.fromTo(
            spotlightImg,
            { opacity: 0.45, scale: 1.07 },
            {
              opacity: 1,
              scale: 1,
              duration: 0.55,
              ease: "power2.out",
              onStart: () => {
                delete spotlightImg.dataset.dcFallbackDone;
                spotlightImg.src = item.image || FALLBACK_DISH_IMAGE;
                spotlightImg.alt = item.label;
              },
            }
          );
        } else {
          delete spotlightImg.dataset.dcFallbackDone;
          spotlightImg.src = item.image || FALLBACK_DISH_IMAGE;
          spotlightImg.alt = item.label;
        }
      }
    }

    if (coursesWrap) {
      coursesWrap.addEventListener("click", (e) => {
        const pill = e.target.closest("[data-hero-course]");
        if (!pill) return;
        const idx = parseInt(pill.dataset.heroCourse, 10);
        setSpotlight(idx);
      });
    }

    if (mosaicEl) {
      mosaicEl.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-dish-open]");
        if (!btn) return;
        openDishById(btn.dataset.dishOpen);
      });
      mosaicEl.addEventListener("pointerenter", (e) => {
        const tile = e.target.closest("[data-hero-tile]");
        if (tile) setSpotlight(parseInt(tile.dataset.heroTile, 10));
      }, true);
    }

    // Subtle background motion & ambient idle float on desktop
    const navEl = document.getElementById("nav");
    const introTargets = {
      titleLines: heroEl.querySelectorAll(".hero__title .line-inner"),
      staggerItems: heroEl.querySelectorAll(".hero__eyebrow-row, .hero__welcome, .hero__courses, .hero__ctas"),
      mosaicItems: mosaicEl ? mosaicEl.querySelectorAll(".hero-mosaic__spotlight, .hero-mosaic__tile") : [],
    };

    if (hasGSAP && !prefersReducedMotion) {
      if (heroGlowEl) gsap.set(heroGlowEl, { opacity: 0 });
      if (navEl) gsap.set(navEl, { y: -14, opacity: 0 });
      if (introTargets.titleLines.length) gsap.set(introTargets.titleLines, { yPercent: 110, opacity: 0 });
      if (introTargets.staggerItems.length) gsap.set(introTargets.staggerItems, { y: 18, opacity: 0 });
      if (introTargets.mosaicItems.length) gsap.set(introTargets.mosaicItems, { y: 24, scale: 0.94, opacity: 0 });
      if (heroScrollCueEl) gsap.set(heroScrollCueEl, { opacity: 0 });
    }

    function playIntro(immediate = false) {
      if (!hasGSAP || prefersReducedMotion || immediate) {
        if (hasGSAP) {
          gsap.set(
            [heroGlowEl, navEl, ...introTargets.titleLines, ...introTargets.staggerItems, ...introTargets.mosaicItems, heroScrollCueEl].filter(Boolean),
            { clearProps: "transform,opacity" }
          );
        }
        return;
      }

      const heroTl = gsap.timeline({ defaults: { ease: "expo.out" } });
      if (heroGlowEl) heroTl.to(heroGlowEl, { opacity: 1, duration: 0.65 }, 0);
      if (navEl) heroTl.to(navEl, { y: 0, opacity: 1, duration: 0.55 }, 0.05);
      if (introTargets.titleLines.length) {
        heroTl.to(introTargets.titleLines, { yPercent: 0, opacity: 1, duration: 0.78, stagger: 0.08 }, 0.12);
      }
      if (introTargets.staggerItems.length) {
        heroTl.to(introTargets.staggerItems, { y: 0, opacity: 1, duration: 0.62, stagger: 0.06 }, 0.24);
      }
      if (introTargets.mosaicItems.length) {
        heroTl.to(introTargets.mosaicItems, { y: 0, scale: 1, opacity: 1, duration: 0.75, stagger: 0.06 }, 0.18);
      }
      if (heroScrollCueEl) heroTl.to(heroScrollCueEl, { opacity: 1, duration: 0.5 }, 0.52);

      if (heroParticles.length) {
        heroParticles.forEach((p, idx) => {
          gsap.to(p, {
            y: idx % 2 === 0 ? -12 : 12,
            x: idx % 3 === 0 ? 8 : -8,
            duration: 3.2 + idx * 0.4,
            repeat: -1,
            yoyo: true,
            ease: "sine.inOut",
          });
        });
      }
    }

    return {
      playIntro,
      refreshHeroContent() {
        if (eyebrowEl) eyebrowEl.textContent = `${RESTAURANT.name.toUpperCase()} · ${RESTAURANT.hero.eyebrow}`;
        if (titleL1El && RESTAURANT.hero.headlineLine1) titleL1El.textContent = RESTAURANT.hero.headlineLine1;
        if (titleL2El && RESTAURANT.hero.headlineLine2) titleL2El.textContent = RESTAURANT.hero.headlineLine2;
        if (welcomeEl) welcomeEl.textContent = RESTAURANT.hero.welcome;
        if (wordEl) wordEl.textContent = RESTAURANT.nameEmphasis || RESTAURANT.name;
        const dishMapNow = new Map((RESTAURANT.dishes || []).map((d) => [d.id, d]));
        heroItems.forEach((h) => {
          const updated = dishMapNow.get(h.dishId);
          if (updated) {
            h.label = updated.name;
            h.category = updated.category;
            h.image = updated.image;
            h.price = formatPrice(updated.price);
          }
        });
        setSpotlight(activeIdx);
      },
    };
  }

  /* ------------------------------------------------------------------------
     Section 3 · Stage 3: Scroll-Driven Multi-Dish Culinary Showcase
     ------------------------------------------------------------------------ */
  function initShowcase(openDishById, filterMenuByCategory) {
    const overviewEl = document.getElementById("showcaseOverview");
    const chaptersEl = document.getElementById("showcaseChapters");
    if (!chaptersEl) return;

    const signatures = RESTAURANT.hero?.signatureClips || [];
    const dishes = RESTAURANT.dishes || [];
    const dishById = new Map(dishes.map((d) => [d.id, d]));

    // Phase 1: Overall multi-dish overview tiles with differing parallax speeds
    if (overviewEl && signatures.length) {
      const previewDishes = signatures.slice(0, 4);
      overviewEl.innerHTML = previewDishes
        .map((sig, i) => {
          const d = dishById.get(sig.dishId);
          return `
            <div class="showcase-float-card" data-overview-speed="${(i % 2 === 0 ? -1 : 1) * (14 + i * 6)}">
              <img src="${d?.image || sig.still || FALLBACK_DISH_IMAGE}" alt="${d?.name || sig.word}" loading="lazy" onerror="window.__dcImgFallback(this)" />
              <span class="mono">${sig.word.toUpperCase()}</span>
            </div>
          `;
        })
        .join("");
    }

    // Map non-primary category dishes cleanly once so no pairing repeats across chapters
    const primaryIds = new Set(signatures.map((s) => s.dishId));
    const pairedUsed = new Set(primaryIds);
    const categoryPartnerPrefer = [
      ["biriyani", ["nizami-goat-dum-biryani", "subz-handi-dum-biryani"]],
      ["biryani", ["nizami-goat-dum-biryani", "subz-handi-dum-biryani"]],
      ["makhani", []],
      ["tandoori", ["smoked-chilli-ghee-prawns"]],
      ["seekh", []],
      ["tikka", ["kadai-paneer-capsicum"]],
      ["dal", []],
      ["naan", ["flaky-malabar-parotta"]],
      ["lassi", ["saffron-pistachio-phirni"]],
    ];

    chaptersEl.innerHTML = signatures
      .map((sig, idx) => {
        const primaryDish = dishById.get(sig.dishId) || dishes[idx % dishes.length];
        if (!primaryDish) return "";

        const key = sig.word.toLowerCase();
        const match = categoryPartnerPrefer.find(([k]) => key.includes(k));
        const preferredIds = match ? match[1] : [];
        let pairings = preferredIds.map((id) => dishById.get(id)).filter(Boolean);

        if (!pairings.length && signatures.length <= 5) {
          pairings = dishes
            .filter((d) => d.category === primaryDish.category && !pairedUsed.has(d.id))
            .slice(0, 2);
        }
        pairings.forEach((p) => pairedUsed.add(p.id));
        const insetDish = idx === 0 && pairings.length ? pairings[0] : null;

        let layoutClass = "";
        if (signatures.length >= 8) {
          if (idx === 0) layoutClass = "showcase-chapter--wide";
          else if (idx >= 5) layoutClass = "showcase-chapter--trio";
        }

        // Choose distinct animation style per culinary course (Phase 3)
        let revealStyle = "rise";
        const wordLower = sig.word.toLowerCase();
        if (wordLower.includes("biriyani") || wordLower.includes("biryani")) revealStyle = "clip-scale";
        else if (wordLower.includes("makhani")) revealStyle = "layered";
        else if (wordLower.includes("tandoori")) revealStyle = "horizontal";
        else if (wordLower.includes("seekh") || wordLower.includes("tikka")) revealStyle = "skewer";
        else if (wordLower.includes("lassi")) revealStyle = "soft";

        return `
          <article class="showcase-chapter ${layoutClass}" data-reveal-style="${revealStyle}" style="--chapter-accent: ${sig.accent || "var(--saffron)"}">
            <div class="showcase-chapter__media">
              <span class="showcase-chapter__num mono">${String(idx + 1).padStart(2, "0")} · ${sig.word.toUpperCase()}</span>
              <div class="showcase-chapter__media-reveal">
                <img src="${primaryDish.image || FALLBACK_DISH_IMAGE}" alt="${primaryDish.name}" loading="lazy" onerror="window.__dcImgFallback(this)" />
              </div>
              ${
                insetDish
                  ? `<div class="showcase-chapter__inset" title="${insetDish.name}">
                      <img src="${insetDish.image || FALLBACK_DISH_IMAGE}" alt="${insetDish.name}" loading="lazy" onerror="window.__dcImgFallback(this)" />
                    </div>`
                  : ""
              }
            </div>

            <div class="showcase-chapter__body">
              <div class="showcase-chapter__kicker mono">
                <span>${primaryDish.category.toUpperCase()}</span>
                <span>
                  <span class="diet-dot ${primaryDish.veg ? "diet-dot--veg" : "diet-dot--nonveg"}" aria-hidden="true"></span>
                  ${primaryDish.veg ? "VEG" : "NON-VEG"}
                </span>
              </div>
              <h3 class="showcase-chapter__title">${primaryDish.name}</h3>
              <p class="showcase-chapter__desc">${sig.desc || primaryDish.shortDesc}</p>

              ${
                pairings.length
                  ? `<div class="showcase-chapter__pairings" aria-label="Related dishes in ${primaryDish.category}">
                      ${pairings
                        .map(
                          (p) => `<button type="button" class="showcase-pairing-chip mono" data-dish-open="${p.id}">+ ${p.name} · ${formatPrice(p.price)}</button>`
                        )
                        .join("")}
                    </div>`
                  : ""
              }

              <div class="showcase-chapter__foot">
                <strong class="showcase-chapter__price mono">${formatPrice(primaryDish.price)}</strong>
                <div class="showcase-chapter__actions">
                  <button type="button" class="showcase-chapter__btn mono" data-filter-cat="${primaryDish.category}">Filter Category</button>
                  <button type="button" class="showcase-chapter__btn mono" data-dish-open="${primaryDish.id}">Inspect Dish →</button>
                </div>
              </div>
            </div>
          </article>
        `;
      })
      .join("");

    chaptersEl.addEventListener("click", (e) => {
      const openBtn = e.target.closest("[data-dish-open]");
      if (openBtn) {
        openDishById(openBtn.dataset.dishOpen);
        return;
      }
      const catBtn = e.target.closest("[data-filter-cat]");
      if (catBtn && typeof filterMenuByCategory === "function") {
        filterMenuByCategory(catBtn.dataset.filterCat);
      }
    });

    if (!hasGSAP || prefersReducedMotion) return;

    const mm = gsap.matchMedia();

    // Desktop (>= 901px): Multi-speed parallax + bespoke per-category scroll entrances
    mm.add("(min-width: 901px)", () => {
      if (overviewEl) {
        overviewEl.querySelectorAll("[data-overview-speed]").forEach((tile) => {
          const speed = parseFloat(tile.dataset.overviewSpeed || "18");
          gsap.fromTo(
            tile,
            { y: -speed, opacity: 0.72 },
            {
              y: speed,
              opacity: 1,
              ease: "none",
              scrollTrigger: {
                trigger: "#showcaseIntro",
                start: "top 92%",
                end: "bottom 20%",
                scrub: 0.7,
              },
            }
          );
        });
      }

      chaptersEl.querySelectorAll(".showcase-chapter").forEach((card, i) => {
        const style = card.dataset.revealStyle || "rise";
        const media = card.querySelector(".showcase-chapter__media-reveal");
        const img = media?.querySelector("img");
        const inset = card.querySelector(".showcase-chapter__inset");

        const st = {
          trigger: card,
          start: "top 86%",
          once: true,
        };

        if (style === "clip-scale" && media && img) {
          gsap.fromTo(
            media,
            { clipPath: "inset(14% 8% 14% 8% round 22px)" },
            { clipPath: "inset(0% 0% 0% 0% round 0px)", duration: 1.0, ease: "expo.out", scrollTrigger: st }
          );
          gsap.fromTo(img, { scale: 1.16 }, { scale: 1, duration: 1.15, ease: "expo.out", scrollTrigger: st });
          if (inset) {
            gsap.from(inset, {
              y: 26,
              opacity: 0,
              duration: 0.85,
              ease: "expo.out",
              scrollTrigger: st,
            });
          }
        } else if (style === "horizontal") {
          gsap.from(card, { x: 46, opacity: 0, duration: 0.85, ease: "expo.out", scrollTrigger: st });
          if (img) gsap.from(img, { scale: 1.12, duration: 1.0, ease: "expo.out", scrollTrigger: st });
        } else if (style === "skewer") {
          const dirX = i % 2 === 0 ? -30 : 30;
          gsap.from(card, { x: dirX, y: 24, opacity: 0, duration: 0.8, ease: "expo.out", scrollTrigger: st });
          if (img) gsap.from(img, { scale: 1.1, duration: 0.95, ease: "expo.out", scrollTrigger: st });
        } else if (style === "soft") {
          gsap.from(card, { y: 24, scale: 0.96, opacity: 0, duration: 0.85, ease: "power2.out", scrollTrigger: st });
        } else {
          gsap.from(card, { y: 34, opacity: 0, duration: 0.85, ease: "expo.out", scrollTrigger: st });
          if (img) gsap.from(img, { scale: 1.1, duration: 1.0, ease: "expo.out", scrollTrigger: st });
        }
      });
    });

    // Tablet & Mobile (<= 900px): Lightweight vertical entrance without horizontal shifts or pins
    mm.add("(max-width: 900px)", () => {
      chaptersEl.querySelectorAll(".showcase-chapter").forEach((card) => {
        gsap.from(card, {
          y: 20,
          opacity: 0,
          duration: 0.65,
          ease: "power2.out",
          scrollTrigger: { trigger: card, start: "top 90%", once: true },
        });
      });
    });
  }

  /* ------------------------------------------------------------------------
     Editorial Restaurant Introduction Parallax (#about)
     ------------------------------------------------------------------------ */
  function initStorySection() {
    if (!hasGSAP || prefersReducedMotion) return;
    const mm = gsap.matchMedia();

    mm.add("(min-width: 901px)", () => {
      document.querySelectorAll("#aboutVisuals [data-parallax]").forEach((card) => {
        const factor = parseFloat(card.dataset.parallax || "0.1");
        gsap.fromTo(
          card,
          { yPercent: -12 * factor * 5 },
          {
            yPercent: 12 * factor * 5,
            ease: "none",
            scrollTrigger: {
              trigger: "#about",
              start: "top bottom",
              end: "bottom top",
              scrub: 0.7,
            },
          }
        );
      });
    });

    const facts = document.querySelectorAll(".about__facts > div");
    if (facts.length) {
      gsap.from(facts, {
        y: 20,
        opacity: 0,
        duration: 0.65,
        stagger: 0.08,
        ease: "power3.out",
        scrollTrigger: { trigger: ".about__facts", start: "top 86%", once: true },
      });
    }
  }

  /* ------------------------------------------------------------------------
     Marquee & Shared Animations
     ------------------------------------------------------------------------ */
  function initMarquee() {
    if (!hasGSAP || prefersReducedMotion) return;
    const track = document.querySelector(".marquee__track");
    if (!track) return;

    const tween = gsap.to(track, { xPercent: -50, duration: 28, ease: "none", repeat: -1 });
    let resetTimer = null;

    ScrollTrigger.create({
      trigger: document.body,
      start: "top top",
      end: "bottom bottom",
      onUpdate: (self) => {
        const vel = self.getVelocity();
        const boost = 1 + Math.min(3.5, Math.abs(vel) / 450);
        const skew = gsap.utils.clamp(-6, 6, vel / 240);
        gsap.to(tween, { timeScale: boost, duration: 0.25, overwrite: "auto" });
        gsap.to(track, { skewX: skew, duration: 0.25, overwrite: "auto" });
        clearTimeout(resetTimer);
        resetTimer = setTimeout(() => {
          gsap.to(tween, { timeScale: 1, duration: 0.7, ease: "power3.out" });
          gsap.to(track, { skewX: 0, duration: 0.7, ease: "power3.out" });
        }, 120);
      },
    });
  }

  function initHeadlineReveals() {
    if (!hasGSAP || prefersReducedMotion) return;
    document.querySelectorAll(".reveal-headline").forEach((headline) => {
      const lines = headline.querySelectorAll(".line-inner");
      if (!lines.length) return;
      gsap.from(lines, {
        yPercent: 110,
        opacity: 0,
        duration: 0.85,
        stagger: 0.08,
        ease: "expo.out",
        scrollTrigger: { trigger: headline, start: "top 86%", once: true },
      });
    });
  }

  function initViewportVideos() {
    const videos = document.querySelectorAll("video[data-viewport-video]");
    if (!videos.length) return;
    if (prefersReducedMotion || typeof IntersectionObserver === "undefined") {
      videos.forEach((v) => v.pause());
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) entry.target.play().catch(() => {});
          else entry.target.pause();
        });
      },
      { rootMargin: "200px 0px" }
    );
    videos.forEach((v) => observer.observe(v));
  }

  /* ------------------------------------------------------------------------
     Section 3 · Main Restaurant Menu (Search, Category, Veg/Non-Veg, Cards)
     ------------------------------------------------------------------------ */
  function initMenu(openDishById, lenis, cartCtrl) {
    const searchInput = document.getElementById("menuSearch");
    const searchClear = document.getElementById("menuSearchClear");
    const dietButtons = document.querySelectorAll("[data-diet]");
    const availBtn = document.getElementById("availToggle");
    const catVisualWrap = document.getElementById("menuCategoryVisuals");
    const catWrap = document.getElementById("menuCategoryTabs");
    const countEl = document.getElementById("menuResultCount");
    const gridEl = document.getElementById("dishGrid");
    const emptyEl = document.getElementById("menuEmpty");
    const emptyMsgEl = document.getElementById("menuEmptyMsg");
    const resetBtn = document.getElementById("menuResetBtn");

    let dishes = RESTAURANT.dishes || [];
    let categories = ["All", ...(RESTAURANT.categories || [])];

    const state = {
      query: "",
      diet: "all",
      availableOnly: false,
      category: "All",
    };

    function syncCategoryActiveState(cat) {
      if (catWrap) {
        catWrap.querySelectorAll(".menu-cat-btn").forEach((b) => {
          b.setAttribute("aria-selected", String(b.dataset.category === cat));
        });
      }
      if (catVisualWrap) {
        catVisualWrap.querySelectorAll(".menu-cat-visual").forEach((card) => {
          card.classList.toggle("is-active", card.dataset.category === cat);
        });
      }
    }

    function buildCategoryTabs() {
      categories = ["All", ...(RESTAURANT.categories || [])];
      if (!categories.includes(state.category)) state.category = "All";

      if (catVisualWrap) {
        const meta = RESTAURANT.categoryMeta || {};
        const rawCats = RESTAURANT.categories || [];
        catVisualWrap.innerHTML = rawCats
          .map((cat) => {
            const count = dishes.filter((d) => d.category === cat).length;
            const firstMatch = dishes.find((d) => d.category === cat && d.image);
            const catImg = meta[cat]?.image || firstMatch?.image || FALLBACK_DISH_IMAGE;
            return `
              <button type="button" class="menu-cat-visual ${state.category === cat ? "is-active" : ""}" data-category="${cat}">
                <img src="${catImg}" alt="${cat} dishes" loading="lazy" onerror="window.__dcImgFallback(this)" />
                <div class="menu-cat-visual__label">
                  <span class="menu-cat-visual__name">${cat}</span>
                  <span class="menu-cat-visual__count mono">${count} ${count === 1 ? "DISH" : "DISHES"}</span>
                </div>
              </button>
            `;
          })
          .join("");

        catVisualWrap.querySelectorAll(".menu-cat-visual").forEach((card) => {
          card.addEventListener("click", () => {
            const clicked = card.dataset.category;
            state.category = state.category === clicked ? "All" : clicked;
            syncCategoryActiveState(state.category);
            renderDishes(true);
          });
        });
      }

      if (!catWrap) return;
      catWrap.innerHTML = "";
      categories.forEach((cat) => {
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "menu-cat-btn";
        btn.role = "tab";
        btn.textContent = cat;
        btn.dataset.category = cat;
        btn.setAttribute("aria-selected", String(cat === state.category));
        btn.addEventListener("click", () => {
          state.category = cat;
          syncCategoryActiveState(cat);
          renderDishes(true);
        });
        catWrap.appendChild(btn);
      });
    }

    buildCategoryTabs();

    function matchesFilters(dish) {
      if (state.category !== "All" && dish.category !== state.category) return false;
      if (state.diet === "veg" && !dish.veg) return false;
      if (state.diet === "nonveg" && dish.veg) return false;
      if (state.availableOnly && !dish.available) return false;

      if (state.query) {
        const q = state.query.toLowerCase();
        const haystack = [
          dish.name,
          dish.shortDesc,
          dish.category,
          ...(dish.ingredients || []),
        ]
          .join(" ")
          .toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    }

    let hasRevealedMenu = false;

    function animateDishCards(immediate = false) {
      if (!gridEl || !hasGSAP || prefersReducedMotion) return;
      const cards = gridEl.querySelectorAll(".dish-card");
      const imgs = gridEl.querySelectorAll(".dish-card__media img");
      if (!cards.length) return;

      gsap.killTweensOf([...cards, ...imgs]);
      gsap.fromTo(
        cards,
        { y: immediate ? 16 : 26, opacity: 0 },
        {
          y: 0,
          opacity: 1,
          duration: 0.55,
          stagger: 0.04,
          ease: "expo.out",
          clearProps: "transform",
        }
      );
      gsap.fromTo(
        imgs,
        { scale: 1.07 },
        {
          scale: 1,
          duration: 0.75,
          stagger: 0.04,
          ease: "expo.out",
          clearProps: "transform",
        }
      );
    }

    function renderDishes(fromInteraction = false) {
      if (!gridEl) return;
      dishes = RESTAURANT.dishes || [];
      const filtered = dishes.filter(matchesFilters);

      if (countEl) {
        countEl.textContent = `SHOWING ${filtered.length} OF ${dishes.length} DISHES`;
      }

      if (!filtered.length) {
        gridEl.innerHTML = "";
        if (emptyEl) {
          emptyEl.hidden = false;
          if (emptyMsgEl) {
            emptyMsgEl.textContent = state.query
              ? `No dishes matched "${state.query}". Try another term or reset your active filters.`
              : "No dishes matched your current category or dietary filters.";
          }
        }
        if (hasGSAP) ScrollTrigger.refresh();
        return;
      }

      if (emptyEl) emptyEl.hidden = true;

      const showOrderAction = !cartCtrl || cartCtrl.enabled !== false;

      const t = (k, fb) => window.DishCheckI18n?.t?.(k, fb) || fb;
      gridEl.innerHTML = filtered
        .map(
          (dish) => `
        <article class="dish-card ${dish.available ? "" : "is-sold-out"}" data-dish-id="${dish.id}" tabindex="0" aria-label="${dish.name}, ${formatPrice(dish.price)}">
          <div class="dish-card__media">
            <img src="${dish.image || FALLBACK_DISH_IMAGE}" alt="${dish.name}" loading="lazy" width="640" height="480" onerror="window.__dcImgFallback(this)" />
            <div class="dish-card__top-tags">
              <span class="diet-badge">
                <span class="diet-dot ${dish.veg ? "diet-dot--veg" : "diet-dot--nonveg"}" aria-hidden="true"></span>
                ${dish.veg ? t("menu.veg", "VEG") : t("menu.nonVeg", "NON-VEG")}
              </span>
              <span class="avail-badge mono ${dish.available ? "" : "avail-badge--out"}">
                ${dish.available ? t("menu.available", "AVAILABLE") : t("menu.unavailable", "SOLD OUT")}
              </span>
            </div>
          </div>

          <div class="dish-card__body">
            <div class="dish-card__meta mono">
              <span>${dish.category.toUpperCase()} · ${t(`menu.spice.${dish.spiceLevel}`, dish.spiceLevel).toUpperCase()}</span>
              <span class="dish-card__rating">★ ${dish.rating.toFixed(1)} (${dish.reviewCount})</span>
            </div>
            <h3 class="dish-card__title">${dish.name}</h3>
            <p class="dish-card__desc">${dish.shortDesc}</p>
            <div class="dish-card__foot">
              <span class="dish-card__price mono">${formatPrice(dish.price)}</span>
              <div class="dish-card__actions">
                <button type="button" class="dish-card__btn js-card-details mono">${t("menu.inspectDish", "View Details")}</button>
                ${
                  showOrderAction
                    ? `<button type="button" class="dish-card__btn dish-card__btn--order js-card-add mono" ${dish.available ? "" : "disabled"}>${dish.available ? t("menu.addToOrder", "Add to Order") : t("menu.unavailable", "Sold Out")}</button>`
                    : ""
                }
              </div>
            </div>
          </div>
        </article>
      `
        )
        .join("");

      if (fromInteraction || hasRevealedMenu) {
        animateDishCards(fromInteraction);
      }
      if (hasGSAP && fromInteraction) ScrollTrigger.refresh();
    }

    if (searchInput) {
      searchInput.addEventListener("input", () => {
        state.query = searchInput.value.trim();
        if (searchClear) searchClear.hidden = !state.query;
        renderDishes(true);
      });
    }

    window.addEventListener("dishcheck:language-changed", () => {
      renderDishes(false);
      window.__dishcheckCart?.renderCart?.();
    });

    if (searchClear && searchInput) {
      searchClear.addEventListener("click", () => {
        searchInput.value = "";
        state.query = "";
        searchClear.hidden = true;
        renderDishes(true);
        searchInput.focus();
      });
    }

    dietButtons.forEach((btn) => {
      btn.addEventListener("click", () => {
        state.diet = btn.dataset.diet || "all";
        dietButtons.forEach((b) => b.classList.toggle("is-active", b === btn));
        renderDishes(true);
      });
    });

    if (availBtn) {
      availBtn.addEventListener("click", () => {
        state.availableOnly = !state.availableOnly;
        availBtn.setAttribute("aria-pressed", String(state.availableOnly));
        renderDishes(true);
      });
    }

    if (resetBtn) {
      resetBtn.addEventListener("click", () => {
        state.query = "";
        state.diet = "all";
        state.availableOnly = false;
        state.category = "All";
        if (searchInput) searchInput.value = "";
        if (searchClear) searchClear.hidden = true;
        dietButtons.forEach((b) => b.classList.toggle("is-active", b.dataset.diet === "all"));
        if (availBtn) availBtn.setAttribute("aria-pressed", "false");
        syncCategoryActiveState("All");
        renderDishes(true);
      });
    }

    if (gridEl) {
      gridEl.addEventListener("click", (e) => {
        const addBtn = e.target.closest(".js-card-add");
        if (addBtn) {
          e.stopPropagation();
          const card = addBtn.closest("[data-dish-id]");
          const dish = dishes.find((d) => d.id === card?.dataset.dishId);
          if (dish && dish.available !== false && cartCtrl?.enabled !== false) {
            cartCtrl.addItem(dish, 1);
            addBtn.textContent = "Added ✓";
            clearTimeout(addBtn._dcAddedTimer);
            addBtn._dcAddedTimer = setTimeout(() => {
              addBtn.textContent = "Add to Order";
            }, 1100);
          }
          return;
        }
        const card = e.target.closest("[data-dish-id]");
        if (card) openDishById(card.dataset.dishId);
      });
      gridEl.addEventListener("keydown", (e) => {
        if ((e.key === "Enter" || e.key === " ") && e.target === e.target.closest("[data-dish-id]")) {
          e.preventDefault();
          openDishById(e.target.dataset.dishId);
        }
      });
    }

    renderDishes(false);

    if (hasGSAP && !prefersReducedMotion) {
      const controlsEl = document.querySelector(".menu-controls");
      if (controlsEl) {
        gsap.from(controlsEl, {
          y: 22,
          opacity: 0,
          duration: 0.65,
          ease: "power3.out",
          scrollTrigger: { trigger: controlsEl, start: "top 86%", once: true },
        });
      }
      if (gridEl) {
        ScrollTrigger.create({
          trigger: gridEl,
          start: "top 84%",
          once: true,
          onEnter: () => {
            hasRevealedMenu = true;
            animateDishCards(false);
          },
        });
      }
    }

    return {
      refreshMenu() {
        dishes = RESTAURANT.dishes || [];
        buildCategoryTabs();
        renderDishes(false);
      },
      filterByCategory(catName) {
        if (!catName) return;
        state.category = catName;
        syncCategoryActiveState(catName);
        renderDishes(true);
        const menuEl = document.getElementById("menu");
        if (menuEl) {
          if (lenis) {
            lenis.scrollTo(menuEl, { duration: 1.0 });
          } else {
            menuEl.scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth" });
          }
        }
      },
    };
  }

  /* ------------------------------------------------------------------------
     Frontend Order Cart State & Drawer (Configurable via orderingEnabled)
     ------------------------------------------------------------------------ */
  function createCartController(lenis) {
    const orderingEnabled = RESTAURANT.orderingEnabled !== false;
    const navCartBtn = document.getElementById("navCartBtn");
    const navCartCount = document.getElementById("navCartCount");
    const drawer = document.getElementById("cartDrawer");
    const panel = drawer?.querySelector(".cart-drawer__panel");
    const backdrop = document.getElementById("cartBackdrop");
    const closeBtn = document.getElementById("cartClose");
    const continueBtn = document.getElementById("cartContinueBtn");
    const clearBtn = document.getElementById("cartClearBtn");
    const itemsWrap = document.getElementById("cartItemsWrap");
    const totalCountEl = document.getElementById("cartTotalCount");
    const subtotalPriceEl = document.getElementById("cartSubtotalPrice");
    const taxLabelEl = document.getElementById("cartTaxLabel");
    const taxPriceEl = document.getElementById("cartTaxPrice");
    const totalPriceEl = document.getElementById("cartTotalPrice");
    const proceedBtn = document.getElementById("cartProceedBtn");
    const restaurantLabelEl = document.getElementById("cartRestaurantLabel");

    if (restaurantLabelEl) {
      restaurantLabelEl.textContent = `${RESTAURANT.name.toUpperCase()} · CART & CHECKOUT`;
    }

    if (!orderingEnabled) {
      if (navCartBtn) navCartBtn.hidden = true;
      return {
        enabled: false,
        addItem: () => {},
        openCart: () => {},
        closeCart: () => {},
        getSummary: () => ({ items: [], count: 0, subtotal: 0, tax: 0, total: 0 }),
        clearCart: () => {},
      };
    }

    const items = [];
    let lastFocus = null;
    let onProceedToPayment = null;

    function getCounts() {
      let count = 0;
      let subtotal = 0;
      for (const it of items) {
        count += it.quantity;
        subtotal += it.price * it.quantity;
      }
      const taxRate = typeof RESTAURANT.taxRate === "number" ? RESTAURANT.taxRate : 0.05;
      const packaging = count > 0 ? Number(RESTAURANT.packagingFee || 0) : 0;
      const tax = Math.round(subtotal * taxRate) + packaging;
      const total = subtotal + tax;
      return { count, subtotal, tax, total, taxRate };
    }

    function syncBadge(bump = false) {
      const { count, subtotal, tax, total, taxRate } = getCounts();
      if (navCartCount) navCartCount.textContent = String(count);
      if (totalCountEl) totalCountEl.textContent = String(count);
      if (subtotalPriceEl) subtotalPriceEl.textContent = formatPrice(subtotal);
      if (taxLabelEl) taxLabelEl.textContent = `TAXES & CHARGES (${Math.round(taxRate * 100)}% GST)`;
      if (taxPriceEl) taxPriceEl.textContent = formatPrice(tax);
      if (totalPriceEl) totalPriceEl.textContent = formatPrice(total);
      if (clearBtn) clearBtn.hidden = count === 0;
      if (proceedBtn) proceedBtn.disabled = count === 0;
      if (bump && navCartBtn) {
        navCartBtn.classList.remove("is-bumped");
        void navCartBtn.offsetWidth;
        navCartBtn.classList.add("is-bumped");
        setTimeout(() => navCartBtn.classList.remove("is-bumped"), 260);
      }
    }

    function renderCart() {
      syncBadge(false);
      if (!itemsWrap) return;

      if (!items.length) {
        const t = (k, fb) => window.DishCheckI18n?.t?.(k, fb) || fb;
        itemsWrap.innerHTML = `
          <div class="cart-empty">
            <span class="eyebrow mono">${t("cart.emptyTray", "EMPTY TRAY")}</span>
            <p>${t("cart.emptyDesc", "Your order tray is empty. Select any dish from the menu to inspect ingredients and add it here.")}</p>
          </div>
        `;
        return;
      }

      const t = (k, fb) => window.DishCheckI18n?.t?.(k, fb) || fb;
      itemsWrap.innerHTML = items
        .map(
          (item) => `
        <article class="cart-item" data-cart-id="${item.id}">
          <img class="cart-item__img" src="${item.image || FALLBACK_DISH_IMAGE}" alt="${item.name}" width="74" height="74" onerror="window.__dcImgFallback(this)" />
          <div class="cart-item__main">
            <div class="cart-item__top">
              <h3 class="cart-item__name">${item.name}</h3>
              <button type="button" class="cart-item__remove mono" data-cart-remove="${item.id}" aria-label="Remove ${item.name} from cart">${t("cart.remove", "REMOVE")}</button>
            </div>
            <div class="cart-item__unit mono">
              <span class="diet-dot ${item.veg ? "diet-dot--veg" : "diet-dot--nonveg"}" aria-hidden="true"></span>
              ${formatPrice(item.price)} ${t("dish.each", "each")}
            </div>
            <div class="cart-item__bottom">
              <div class="qty-stepper" role="group" aria-label="Quantity for ${item.name}">
                <button type="button" class="qty-stepper__btn" data-cart-dec="${item.id}" aria-label="Decrease quantity of ${item.name}">−</button>
                <span class="qty-stepper__val mono">${item.quantity}</span>
                <button type="button" class="qty-stepper__btn" data-cart-inc="${item.id}" aria-label="Increase quantity of ${item.name}">+</button>
              </div>
              <strong class="cart-item__subtotal mono">${formatPrice(item.price * item.quantity)}</strong>
            </div>
          </div>
        </article>
      `
        )
        .join("");
    }

    function addItem(dish, quantity = 1) {
      if (!dish || dish.available === false) return;
      const qty = Math.max(1, parseInt(quantity, 10) || 1);
      const existing = items.find((i) => i.id === dish.id);
      if (existing) {
        existing.quantity += qty;
      } else {
        items.push({
          id: dish.id,
          name: dish.name,
          image: dish.image,
          price: dish.price,
          veg: Boolean(dish.veg),
          quantity: qty,
        });
      }
      renderCart();
      syncBadge(true);
    }

    function updateQuantity(dishId, delta) {
      const idx = items.findIndex((i) => i.id === dishId);
      if (idx === -1) return;
      items[idx].quantity += delta;
      if (items[idx].quantity <= 0) {
        items.splice(idx, 1);
      }
      renderCart();
    }

    function removeItem(dishId) {
      const idx = items.findIndex((i) => i.id === dishId);
      if (idx !== -1) {
        items.splice(idx, 1);
        renderCart();
      }
    }

    function openCart() {
      if (!drawer) return;
      lastFocus = document.activeElement;
      renderCart();
      const scrollBody = document.getElementById("cartScrollBody");
      if (scrollBody) scrollBody.scrollTop = 0;
      drawer.classList.add("is-open");
      drawer.setAttribute("aria-hidden", "false");
      if (navCartBtn) navCartBtn.setAttribute("aria-expanded", "true");
      syncScrollLock(lenis);
      if (panel) panel.focus();
    }

    function closeCart() {
      if (!drawer || !drawer.classList.contains("is-open")) return;
      drawer.classList.remove("is-open");
      drawer.setAttribute("aria-hidden", "true");
      if (navCartBtn) navCartBtn.setAttribute("aria-expanded", "false");
      syncScrollLock(lenis);
      if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
    }

    if (itemsWrap) {
      itemsWrap.addEventListener("click", (e) => {
        const inc = e.target.closest("[data-cart-inc]");
        if (inc) return updateQuantity(inc.dataset.cartInc, 1);
        const dec = e.target.closest("[data-cart-dec]");
        if (dec) return updateQuantity(dec.dataset.cartDec, -1);
        const rem = e.target.closest("[data-cart-remove]");
        if (rem) return removeItem(rem.dataset.cartRemove);
      });
    }

    if (navCartBtn) navCartBtn.addEventListener("click", openCart);
    if (closeBtn) closeBtn.addEventListener("click", closeCart);
    if (continueBtn) continueBtn.addEventListener("click", closeCart);
    if (backdrop) backdrop.addEventListener("click", closeCart);
    if (clearBtn) {
      clearBtn.addEventListener("click", () => {
        items.length = 0;
        renderCart();
      });
    }
    if (proceedBtn) {
      proceedBtn.addEventListener("click", () => {
        if (!items.length) return;
        closeCart();
        onProceedToPayment?.();
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && drawer?.classList.contains("is-open")) {
        const aiOpen = document.getElementById("dcChatPanel")?.classList.contains("is-open");
        if (!aiOpen) closeCart();
      }
    });

    renderCart();
    const api = {
      enabled: true,
      addItem,
      renderCart,
      openCart,
      closeCart,
      clearCart: () => {
        items.length = 0;
        renderCart();
      },
      syncFromAgentCart: (agentItems) => {
        if (!Array.isArray(agentItems)) return;
        agentItems.forEach((it) => {
          const id = it.dish_id || it.id;
          if (!id) return;
          const qty = Math.max(1, parseInt(it.quantity, 10) || 1);
          const existing = items.find((x) => x.id === id);
          if (existing) {
            existing.quantity = qty;
          } else {
            items.push({
              id,
              name: it.dish_name || it.name || id,
              image: it.image_url || it.image || FALLBACK_DISH_IMAGE,
              price: Number(it.unit_price ?? it.price ?? 0),
              veg: Boolean(it.is_veg ?? it.veg ?? true),
              quantity: qty,
            });
          }
        });
        renderCart();
        syncBadge(true);
      },
      getSummary: () => ({
        items: items.map((i) => ({ ...i })),
        ...getCounts(),
      }),
      setProceedHandler: (fn) => {
        onProceedToPayment = fn;
      },
    };
    window.__dishcheckCart = api;
    return api;
  }

  /* ------------------------------------------------------------------------
     Payment, Backend-Gated Order Confirmation, Tracking & Post-Order Reviews
     ------------------------------------------------------------------------ */
  function createCheckoutAndReviewFlow(lenis, cartCtrl) {
    const payModal = document.getElementById("paymentModal");
    const payPanel = payModal?.querySelector(".checkout-modal__panel");
    const payBackdrop = document.getElementById("paymentBackdrop");
    const payClose = document.getElementById("paymentClose");
    const payBack = document.getElementById("paymentBackBtn");
    const payConfirmBtn = document.getElementById("paymentConfirmBtn");
    const payConfirmLabel = document.getElementById("paymentConfirmLabel");
    const payConfirmAmt = document.getElementById("paymentConfirmAmount");
    const payList = document.getElementById("paymentItemsList");
    const payCount = document.getElementById("paymentItemCount");
    const paySub = document.getElementById("paymentSubtotal");
    const payTax = document.getElementById("paymentTax");
    const payTotal = document.getElementById("paymentTotal");
    const payStatusBox = document.getElementById("paymentStatusBox");
    const payRestLabel = document.getElementById("paymentRestaurantLabel");
    const codOption = document.getElementById("codPaymentOption");
    const payModeBanner = document.getElementById("paymentModeBanner");
    const selectionStage = document.getElementById("paymentSelectionStage");
    const methodPanel = document.getElementById("paymentMethodPanel");
    const demoOutcomePanel = document.getElementById("demoOutcomePanel");
    const demoOutcomeBtns = document.querySelectorAll("[data-demo-outcome]");
    const demoFailWrap = document.getElementById("demoFailureReasonWrap");
    const demoFailSelect = document.getElementById("demoFailureReasonSelect");
    const processingState = document.getElementById("paymentProcessingState");
    const processingSub = document.getElementById("paymentProcessingSub");
    const failureState = document.getElementById("paymentFailureState");
    const failureReasonText = document.getElementById("paymentFailureReasonText");
    const failureMeta = document.getElementById("paymentFailureMeta");
    const retryBtn = document.getElementById("paymentRetryBtn");
    const failBackBtn = document.getElementById("paymentFailBackBtn");

    // Confirmation view
    const confirmView = document.getElementById("orderConfirmationView");
    const confirmHeading = document.getElementById("confirmHeading");
    const confirmSubtext = document.getElementById("confirmSubtext");
    const confirmRest = document.getElementById("confirmRestaurantName");
    const confirmQuote = document.getElementById("confirmQuote");
    const confirmOrderId = document.getElementById("confirmOrderId");
    const confirmTxnId = document.getElementById("confirmTxnId");
    const confirmPayMethod = document.getElementById("confirmPayMethod");
    const confirmDateTime = document.getElementById("confirmDateTime");
    const confirmOrderStatus = document.getElementById("confirmOrderStatus");
    const confirmPaymentStatus = document.getElementById("confirmPaymentStatus");
    const confirmPrepWrap = document.getElementById("confirmPrepWrap");
    const confirmPrepTime = document.getElementById("confirmPrepTime");
    const confirmTotal = document.getElementById("confirmTotal");
    const confirmItemsList = document.getElementById("confirmItemsList");
    const orderMoreBtn = document.getElementById("confirmOrderMoreBtn");
    const viewOrderBtn = document.getElementById("confirmViewOrderBtn");
    const leaveReviewBtn = document.getElementById("confirmLeaveReviewBtn");

    // Dedicated Live Order Tracking view (/order-tracking/:orderId)
    const trackView = document.getElementById("orderTrackingView");
    const trackRestName = document.getElementById("trackRestaurantName");
    const trackOrderId = document.getElementById("trackOrderId");
    const trackSubtext = document.getElementById("trackSubtext");
    const trackKitchenStatus = document.getElementById("trackKitchenStatus");
    const trackPaymentStatus = document.getElementById("trackPaymentStatus");
    const trackProgressSteps = document.getElementById("trackProgressSteps");
    const trackMetaOrderId = document.getElementById("trackMetaOrderId");
    const trackPayMethod = document.getElementById("trackPayMethod");
    const trackTotal = document.getElementById("trackTotal");
    const trackPrepTime = document.getElementById("trackPrepTime");
    const trackItemsList = document.getElementById("trackItemsList");
    const trackTimeline = document.getElementById("trackTimeline");
    const trackRefreshBtn = document.getElementById("trackRefreshBtn");
    const trackBackConfirmBtn = document.getElementById("trackBackConfirmBtn");
    const trackOrderMoreBtn = document.getElementById("trackOrderMoreBtn");
    const trackReviewBtn = document.getElementById("trackReviewBtn");

    // Customer Order History Modal & Header Trigger
    const navOrdersBtn = document.getElementById("navOrdersBtn");
    const navOrdersCount = document.getElementById("navOrdersCount");
    const historyModal = document.getElementById("orderHistoryModal");
    const historyPanel = historyModal?.querySelector(".checkout-modal__panel");
    const historyBackdrop = document.getElementById("orderHistoryBackdrop");
    const historyClose = document.getElementById("orderHistoryClose");
    const historyBody = document.getElementById("orderHistoryBody");
    const historyRestLabel = document.getElementById("orderHistoryRestLabel");

    // Post-order review modal (/order-review/:orderId)
    const revModal = document.getElementById("postOrderReviewView");
    const revPanel = revModal?.querySelector(".checkout-modal__panel");
    const revBackdrop = document.getElementById("reviewModalBackdrop");
    const revClose = document.getElementById("reviewModalClose");
    const revForm = document.getElementById("dishReviewForm");
    const revDishSelect = document.getElementById("reviewDishSelect");
    const revAlreadyNote = document.getElementById("reviewDishAlreadyNote");
    const revOrderBar = document.getElementById("reviewOrderSummaryBar");
    const revContextEyebrow = document.getElementById("reviewOrderContextEyebrow");
    const revStatus = document.getElementById("reviewSubmitStatus");
    const revSubmitBtn = document.getElementById("reviewSubmitBtn");
    const revBackConfirmBtn = document.getElementById("reviewBackConfirmBtn");
    const googleBtn = document.getElementById("googleReviewBtn");
    const googleMissing = document.getElementById("googleReviewMissingNote");

    const RECENT_ORDERS_KEY = `dishcheck_recent_orders_${RESTAURANT.id}`;
    const KITCHEN_ORDER_STEPS = ["pending", "accepted", "preparing", "ready", "completed"];

    const QUOTES = [
      "Good food is the foundation of genuine happiness.",
      "Patience in the kitchen turns spice and fire into memory.",
      "A shared handi brings the loudest table to quiet contentment.",
    ];

    let isSubmitting = false;
    let isSubmittingReview = false;
    let idempotencyKey = null;
    let confirmedOrder = null;
    let trackedOrderReviews = [];
    let trackPollTimer = null;
    let pendingDemoOrder = null;
    let demoOutcome = "success";
    let demoSubChoices = {
      upi: "GPay (Demo) · guest.demo@okicici",
      card: "Demo Visa •••• 4242",
      netbanking: "State Bank (Demo)",
      offline: "pay_at_table",
    };

    // Interactive Optional Rating State (all start NULL — never auto-selected to 5)
    const ratingState = {
      overall: null,
      taste: null,
      presentation: null,
      portion: null,
      value: null,
      recommended: null,
    };

    function formatPaymentStatusText(status) {
      const s = String(status || "pending").toLowerCase();
      if (s === "demo_success") return "DEMO SUCCESS";
      if (s === "demo_failed") return "DEMO FAILED";
      if (s === "successful" || s === "paid") return "PAID";
      if (s === "refunded") return "REFUNDED";
      return "PENDING";
    }

    function formatKitchenStatusText(status) {
      return String(status || "pending").toUpperCase();
    }

    function readRecentOrderIds() {
      try {
        const raw = localStorage.getItem(RECENT_ORDERS_KEY);
        const parsed = raw ? JSON.parse(raw) : [];
        return Array.isArray(parsed) ? parsed : [];
      } catch (_) {
        return [];
      }
    }

    function saveRecentOrder(orderObj) {
      if (!orderObj?.order_id) return;
      try {
        const existing = readRecentOrderIds().filter((x) => x.order_id !== orderObj.order_id);
        existing.unshift({
          order_id: orderObj.order_id,
          created_at: orderObj.created_at || new Date().toISOString(),
          total_amount: orderObj.total_amount,
        });
        localStorage.setItem(RECENT_ORDERS_KEY, JSON.stringify(existing.slice(0, 10)));
      } catch (_) {}
      syncOrdersBadge();
    }

    function syncOrdersBadge() {
      const list = readRecentOrderIds();
      if (navOrdersBtn) navOrdersBtn.hidden = list.length === 0;
      if (navOrdersCount) navOrdersCount.textContent = String(list.length);
    }
    syncOrdersBadge();

    function pushSpaRoute(path) {
      if (!window.history?.pushState || !window.location?.protocol?.startsWith("http")) return;
      const search = window.location.search || "";
      const nextUrl = `${path}${search}`;
      if (`${window.location.pathname}${window.location.search}` !== nextUrl) {
        window.history.pushState({ path }, "", nextUrl);
      }
    }

    if (codOption && RESTAURANT.supportsCod === false) {
      codOption.hidden = true;
    }

    function isDemoMode() {
      const m = (window.DishCheckOrderService?.getPaymentMode?.() || RESTAURANT.paymentMode || "demo").toLowerCase();
      return m === "demo";
    }

    function getSelectedRadioValue() {
      return document.querySelector('input[name="paymentMethod"]:checked')?.value || "upi";
    }

    function resolveBackendPaymentMethod(rawVal) {
      if (rawVal === "pay_at_table" || rawVal === "cod") {
        return demoSubChoices.offline === "cod" ? "cod" : "pay_at_table";
      }
      return rawVal;
    }

    function formatMethodLabel(methodKey) {
      const demoTag = isDemoMode() ? " (Demo)" : "";
      switch (methodKey) {
        case "upi":
          return `UPI${demoTag} · ${demoSubChoices.upi.split("·")[0].trim()}`;
        case "card":
          return `Card${demoTag} · ${demoSubChoices.card}`;
        case "netbanking":
          return `Net Banking${demoTag} · ${demoSubChoices.netbanking}`;
        case "cod":
          return isDemoMode() ? "Cash on Delivery (Demo)" : "Cash on Delivery";
        case "pay_at_table":
          return isDemoMode() ? "Pay at Table (Demo)" : "Pay at Table";
        default:
          return String(methodKey || "PAYMENT").toUpperCase();
      }
    }

    function setModalStage(stage) {
      if (selectionStage) selectionStage.hidden = stage !== "select";
      if (processingState) processingState.hidden = stage !== "processing";
      if (failureState) failureState.hidden = stage !== "failed";
    }

    function renderMethodSpecificPanel() {
      const raw = getSelectedRadioValue();
      const demo = isDemoMode();
      const isOffline = raw === "pay_at_table" || raw === "cod";

      if (payModeBanner) payModeBanner.hidden = !demo;
      if (demoOutcomePanel) demoOutcomePanel.hidden = !demo || isOffline;

      if (payConfirmLabel) {
        if (isOffline) {
          payConfirmLabel.textContent =
            demoSubChoices.offline === "cod" ? "Confirm Cash on Delivery" : "Confirm Pay at Table";
        } else {
          payConfirmLabel.textContent = "Verify & Pay";
        }
      }

      if (!methodPanel) return;

      if (raw === "upi") {
        const options = [
          "GPay (Demo) · guest.demo@okicici",
          "PhonePe (Demo) · guest.demo@ybl",
          "BHIM UPI (Demo) · guest.demo@upi",
        ];
        methodPanel.innerHTML = `
          <div class="demo-method-panel__head mono">
            <span>SIMULATED UPI PROCESSING SCREEN</span>
            <span>${demo ? "DEMO MODE" : "GATEWAY"}</span>
          </div>
          <div class="demo-method-panel__pills">
            ${options
              .map(
                (opt) =>
                  `<button type="button" class="demo-sub-pill mono ${demoSubChoices.upi === opt ? "is-active" : ""}" data-sub-group="upi" data-sub-val="${opt}">${opt}</button>`
              )
              .join("")}
          </div>
          <p class="demo-method-panel__note">Select any UPI handle above and click Verify &amp; Pay to simulate instant UPI authorization.</p>
        `;
      } else if (raw === "card") {
        const cards = ["Demo Visa •••• 4242", "Demo Mastercard •••• 8810", "Demo RuPay •••• 3015"];
        methodPanel.innerHTML = `
          <div class="demo-method-panel__head mono">
            <span>SIMULATED CARD PAYMENT CONFIRMATION</span>
            <span>${demo ? "DEMO TOKEN ONLY" : "GATEWAY"}</span>
          </div>
          <div class="demo-method-panel__pills">
            ${cards
              .map(
                (c) =>
                  `<button type="button" class="demo-sub-pill mono ${demoSubChoices.card === c ? "is-active" : ""}" data-sub-group="card" data-sub-val="${c}">${c}</button>`
              )
              .join("")}
          </div>
          <div class="demo-method-panel__card">
            <strong class="mono">${demoSubChoices.card}</strong>
            <span class="mono" style="font-size:0.7rem;color:var(--saffron-bright)">NO REAL CARD DATA COLLECTED</span>
          </div>
          <p class="demo-method-panel__note">Simulated card confirmation screen for demo checkout. Actual card numbers and CVVs are never collected or stored.</p>
        `;
      } else if (raw === "netbanking") {
        const banks = ["State Bank (Demo)", "HDFC Bank (Demo)", "ICICI Bank (Demo)", "Axis Bank (Demo)"];
        methodPanel.innerHTML = `
          <div class="demo-method-panel__head mono">
            <span>SIMULATED BANK VERIFICATION SCREEN</span>
            <span>${demo ? "DEMO BANK" : "GATEWAY"}</span>
          </div>
          <div class="demo-method-panel__pills">
            ${banks
              .map(
                (b) =>
                  `<button type="button" class="demo-sub-pill mono ${demoSubChoices.netbanking === b ? "is-active" : ""}" data-sub-group="netbanking" data-sub-val="${b}">${b}</button>`
              )
              .join("")}
          </div>
          <p class="demo-method-panel__note">Proceeds through a simulated bank approval screen without leaving DishCheck or debiting any bank account.</p>
        `;
      } else {
        methodPanel.innerHTML = `
          <div class="demo-method-panel__head mono">
            <span>PAY AT TABLE OR CASH ON DELIVERY</span>
            <span>PAYMENT STATUS: PENDING</span>
          </div>
          <div class="demo-method-panel__pills">
            <button type="button" class="demo-sub-pill mono ${demoSubChoices.offline === "pay_at_table" ? "is-active" : ""}" data-sub-group="offline" data-sub-val="pay_at_table">Pay at Table (In-Dining)</button>
            <button type="button" class="demo-sub-pill mono ${demoSubChoices.offline === "cod" ? "is-active" : ""}" data-sub-group="offline" data-sub-val="cod">Cash on Delivery</button>
          </div>
          <p class="demo-method-panel__note">Creates your kitchen order immediately with payment status <strong>pending</strong> until settled at the table or upon delivery.</p>
        `;
      }
    }

    if (methodPanel) {
      methodPanel.addEventListener("click", (e) => {
        const btn = e.target.closest("[data-sub-group]");
        if (!btn) return;
        demoSubChoices[btn.dataset.subGroup] = btn.dataset.subVal;
        renderMethodSpecificPanel();
      });
    }

    document.querySelectorAll('input[name="paymentMethod"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        setPayStatus(null, "");
        renderMethodSpecificPanel();
      });
    });

    demoOutcomeBtns.forEach((btn) => {
      btn.addEventListener("click", () => {
        demoOutcome = btn.dataset.demoOutcome === "fail" ? "fail" : "success";
        demoOutcomeBtns.forEach((b) => b.classList.toggle("is-active", b === btn));
        if (demoFailWrap) demoFailWrap.hidden = demoOutcome !== "fail";
      });
    });

    function setPayStatus(kind, msg) {
      if (!payStatusBox) return;
      if (!msg) {
        payStatusBox.hidden = true;
        payStatusBox.className = "payment-status";
        payStatusBox.textContent = "";
        return;
      }
      payStatusBox.hidden = false;
      payStatusBox.className = `payment-status${kind === "pending" ? " is-pending" : kind === "success" ? " is-success" : ""}`;
      payStatusBox.textContent = msg;
    }

    function openPaymentModal() {
      if (!payModal || !cartCtrl?.enabled) return;
      const summary = cartCtrl.getSummary();
      if (!summary.count) return;

      idempotencyKey = `dc_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;
      pendingDemoOrder = null;
      setPayStatus(null, "");
      setModalStage("select");

      if (payRestLabel) {
        payRestLabel.textContent = isDemoMode()
          ? `${RESTAURANT.name.toUpperCase()} · DEMO CHECKOUT`
          : `${RESTAURANT.name.toUpperCase()} · SECURE CHECKOUT`;
      }
      if (payCount) payCount.textContent = `${summary.count} ITEM${summary.count === 1 ? "" : "S"}`;
      if (paySub) paySub.textContent = formatPrice(summary.subtotal);
      if (payTax) payTax.textContent = formatPrice(summary.tax);
      if (payTotal) payTotal.textContent = formatPrice(summary.total);
      if (payConfirmAmt) payConfirmAmt.textContent = formatPrice(summary.total);
      if (payList) {
        payList.innerHTML = summary.items
          .map((it) => `<li><span>${it.quantity} × ${it.name}</span><span class="mono">${formatPrice(it.price * it.quantity)}</span></li>`)
          .join("");
      }

      renderMethodSpecificPanel();
      window.DishCheckOrderService?.ensureBackendConnection?.();

      payModal.classList.add("is-open");
      payModal.setAttribute("aria-hidden", "false");
      syncScrollLock(lenis);
      if (payPanel) payPanel.focus();
    }

    function closePaymentModal(reopenCart = false) {
      if (!payModal) return;
      payModal.classList.remove("is-open");
      payModal.setAttribute("aria-hidden", "true");
      if (reopenCart) {
        cartCtrl.openCart();
      } else {
        syncScrollLock(lenis);
      }
    }

    function formatDisplayDateTime(isoStr) {
      try {
        const dt = isoStr ? new Date(isoStr) : new Date();
        return new Intl.DateTimeFormat("en-IN", {
          dateStyle: "medium",
          timeStyle: "short",
        }).format(dt);
      } catch (_) {
        return new Date().toLocaleString();
      }
    }

    function showConfirmedOrder(orderData, txMeta = {}, pushRoute = true) {
      confirmedOrder = orderData;
      pendingDemoOrder = null;
      saveRecentOrder(orderData);
      closePaymentModal(false);
      closeTrackingView(false);
      closeOrderHistory();
      if (revModal?.classList.contains("is-open")) {
        revModal.classList.remove("is-open");
        revModal.setAttribute("aria-hidden", "true");
        revModal.hidden = true;
      }
      cartCtrl.clearCart();

      if (!confirmView) return;
      const offline = orderData.payment_method === "cod" || orderData.payment_method === "pay_at_table";
      const demo = (txMeta.paymentMode || orderData.payment_mode || "demo") === "demo";

      if (confirmHeading) {
        if (offline) {
          confirmHeading.textContent = demo ? "Order Placed – DEMO" : "Your order is confirmed!";
        } else {
          confirmHeading.textContent = demo ? "Payment Successful – DEMO" : "Payment Successful";
        }
      }
      if (confirmSubtext) {
        confirmSubtext.textContent = offline
          ? `Order placed for ${orderData.payment_method === "cod" ? "Cash on Delivery" : "Pay at Table"} with payment pending until settlement.`
          : demo
            ? "Simulated demonstration payment completed cleanly. No real money or external bank charge occurred."
            : "Great food is on its way. Sit back, relax, and let the flavours do the talking.";
      }

      if (confirmRest) confirmRest.textContent = RESTAURANT.name.toUpperCase();
      if (confirmQuote) confirmQuote.textContent = `“${QUOTES[Math.floor(Math.random() * QUOTES.length)]}”`;
      if (confirmOrderId) confirmOrderId.textContent = orderData.order_id;
      if (confirmTxnId) {
        confirmTxnId.textContent = txMeta.transactionRef || orderData.transaction_ref || "PENDING";
      }
      if (confirmPayMethod) {
        confirmPayMethod.textContent = txMeta.methodLabel || formatMethodLabel(orderData.payment_method);
      }
      if (confirmDateTime) {
        confirmDateTime.textContent = formatDisplayDateTime(txMeta.processedAt || orderData.processed_at || orderData.created_at);
      }
      if (confirmOrderStatus) {
        confirmOrderStatus.textContent = formatKitchenStatusText(orderData.status);
      }
      if (confirmPaymentStatus) {
        confirmPaymentStatus.textContent = formatPaymentStatusText(orderData.payment_status);
      }
      if (confirmTotal) confirmTotal.textContent = formatPrice(orderData.total_amount);

      if (confirmPrepWrap && confirmPrepTime) {
        if (orderData.estimated_prep_time) {
          confirmPrepWrap.hidden = false;
          confirmPrepTime.textContent = orderData.estimated_prep_time;
        } else {
          confirmPrepWrap.hidden = true;
        }
      }

      if (confirmItemsList) {
        confirmItemsList.innerHTML = (orderData.items || [])
          .map((it) => `<li><span>${it.quantity} × ${it.name}</span><span class="mono">${formatPrice(it.line_total)}</span></li>`)
          .join("");
      }

      confirmView.hidden = false;
      confirmView.setAttribute("aria-hidden", "false");
      if (pushRoute && orderData.order_id) {
        pushSpaRoute(`/order-confirmation/${encodeURIComponent(orderData.order_id)}`);
      }
      syncScrollLock(lenis);
    }

    async function handlePaymentConfirm() {
      if (isSubmitting) return;
      const summary = cartCtrl.getSummary();
      if (!summary.count || !window.DishCheckOrderService) return;

      const rawSelection = getSelectedRadioValue();
      const backendMethod = resolveBackendPaymentMethod(rawSelection);
      const demo = isDemoMode();
      const isOffline = backendMethod === "cod" || backendMethod === "pay_at_table";
      const methodLabel = formatMethodLabel(backendMethod);

      isSubmitting = true;
      if (payConfirmBtn) payConfirmBtn.disabled = true;
      setPayStatus(null, "");

      const connected = await window.DishCheckOrderService.ensureBackendConnection?.();
      if (!connected && !window.DishCheckOrderService.isBackendConfigured()) {
        isSubmitting = false;
        if (payConfirmBtn) payConfirmBtn.disabled = false;
        setPayStatus(
          "error",
          "Backend API is not connected. Start the DishCheck FastAPI server to store demo orders and transactions."
        );
        return;
      }

      // Show animated golden processing stage immediately (and keep minimum smooth pace in demo mode)
      if (processingSub) {
        processingSub.textContent = isOffline
          ? `Registering ${methodLabel} order in kitchen backend...`
          : demo
            ? `Simulating ${methodLabel} confirmation · No real money charged`
            : "Connecting securely to Razorpay gateway...";
      }
      setModalStage("processing");

      const minAnimDelay = isOffline ? 650 : 1250;
      const delayPromise = new Promise((r) => setTimeout(r, minAnimDelay));

      // Create backend order on first attempt (reuse existing failed order on Retry Payment)
      let backendOrder = pendingDemoOrder;
      if (!backendOrder || backendOrder.payment_method !== backendMethod) {
        if (!backendOrder) {
          const orderRes = await window.DishCheckOrderService.createOrder({
            restaurant: RESTAURANT,
            items: summary.items,
            paymentMethod: backendMethod,
            idempotencyKey,
          });
          if (!orderRes.ok) {
            await delayPromise;
            isSubmitting = false;
            if (payConfirmBtn) payConfirmBtn.disabled = false;
            setModalStage("select");
            setPayStatus("error", orderRes.message);
            return;
          }
          backendOrder = orderRes.data;
        }
      }

      if (isOffline) {
        await delayPromise;
        isSubmitting = false;
        if (payConfirmBtn) payConfirmBtn.disabled = false;
        if (backendOrder?.confirmed) {
          window.DishCheckAIService?.syncSessionState?.({
            restaurant: RESTAURANT,
            items: [],
            orderIds: [backendOrder.order_id],
          });
          showConfirmedOrder(backendOrder, {
            paymentMode: backendOrder.payment_mode || (demo ? "demo" : "razorpay"),
            transactionRef: backendOrder.transaction_ref,
            methodLabel,
            processedAt: backendOrder.created_at,
          });
        } else {
          setModalStage("select");
          setPayStatus("error", "Backend did not confirm Pay at Table / Cash on Delivery order placement.");
        }
        return;
      }

      if (demo) {
        const failReason =
          demoOutcome === "fail"
            ? demoFailSelect?.value || "Simulated bank/UPI decline in Demo Mode."
            : "";

        const [demoRes] = await Promise.all([
          window.DishCheckOrderService.DemoPaymentServiceClient.complete({
            backendOrder,
            paymentMethod: backendMethod,
            simulateOutcome: demoOutcome,
            failureReason: failReason,
            methodLabel,
          }),
          delayPromise,
        ]);

        isSubmitting = false;
        if (payConfirmBtn) payConfirmBtn.disabled = false;

        if (!demoRes.ok) {
          setModalStage("select");
          setPayStatus("error", demoRes.message || "Demo payment endpoint error.");
          return;
        }

        const payload = demoRes.data;
        if (payload.paid) {
          showConfirmedOrder(payload.order || backendOrder, {
            paymentMode: "demo",
            transactionRef: payload.transaction_ref,
            methodLabel: payload.method_label || methodLabel,
            processedAt: payload.processed_at,
          });
        } else {
          // Preserve this order so "Retry Payment" updates/appends cleanly on the same order
          pendingDemoOrder = payload.order || backendOrder;
          if (failureReasonText) {
            failureReasonText.textContent =
              payload.failure_reason || "Simulated payment failure in Demo Mode. No money was deducted.";
          }
          if (failureMeta) {
            failureMeta.textContent = `ORDER: ${backendOrder.order_id} · REF: ${payload.transaction_ref} · STATUS: DEMO FAILED`;
          }
          setModalStage("failed");
        }
        return;
      }

      // Live / Test Razorpay Gateway Flow (when PAYMENT_MODE === "razorpay")
      setModalStage("select");
      const launched = window.DishCheckOrderService.RazorpayPaymentServiceClient.launchAndVerify({
        backendOrder,
        restaurantName: RESTAURANT.name,
        paymentMethod: backendMethod,
        onSuccess: (verifyData) => {
          isSubmitting = false;
          if (payConfirmBtn) payConfirmBtn.disabled = false;
          showConfirmedOrder(verifyData.order || backendOrder, {
            paymentMode: "razorpay",
            transactionRef: verifyData.order?.transaction_ref,
            methodLabel,
          });
        },
        onFailure: (reason) => {
          isSubmitting = false;
          if (payConfirmBtn) payConfirmBtn.disabled = false;
          setPayStatus("error", reason || "Payment was not completed.");
        },
      });

      if (!launched) {
        isSubmitting = false;
        if (payConfirmBtn) payConfirmBtn.disabled = false;
      }
    }

    function paintRatingWidget(key, hoverVal = null) {
      const widget = document.querySelector(`.star-widget[data-rating-key="${key}"]`);
      if (!widget) return;
      const val = ratingState[key];
      const activeUpTo = hoverVal !== null ? hoverVal : val || 0;
      widget.classList.toggle("has-value", val !== null);

      widget.querySelectorAll(".star-btn").forEach((btn) => {
        const star = parseInt(btn.dataset.star, 10);
        btn.classList.toggle("is-hover", hoverVal !== null && star <= hoverVal);
        btn.classList.toggle("is-selected", val !== null && star <= val);
        btn.setAttribute("aria-checked", String(val === star));
      });

      const stateEl = widget.querySelector(`[data-rating-state="${key}"]`);
      if (stateEl) {
        stateEl.textContent = hoverVal !== null ? `${hoverVal} / 5 ★` : val !== null ? `${val} / 5 ★` : "Not rated";
      }
      const clearBtn = widget.querySelector(`[data-star-clear="${key}"]`);
      if (clearBtn) clearBtn.hidden = val === null;
    }

    function resetReviewWidgets() {
      ["overall", "taste", "presentation", "portion", "value"].forEach((k) => {
        ratingState[k] = null;
        paintRatingWidget(k);
      });
      ratingState.recommended = null;
      document.querySelectorAll("[data-rec-choice]").forEach((b) => b.classList.remove("is-active"));
      if (revForm) {
        const cEl = document.getElementById("revComment");
        const pEl = document.getElementById("revPhoto");
        if (cEl) cEl.value = "";
        if (pEl) pEl.value = "";
      }
    }

    document.querySelectorAll(".star-widget[data-rating-key]").forEach((widget) => {
      const key = widget.dataset.ratingKey;
      widget.querySelectorAll(".star-btn").forEach((btn) => {
        const star = parseInt(btn.dataset.star, 10);
        btn.addEventListener("pointerenter", () => paintRatingWidget(key, star));
        btn.addEventListener("pointerleave", () => paintRatingWidget(key, null));
        btn.addEventListener("click", () => {
          ratingState[key] = ratingState[key] === star ? null : star;
          paintRatingWidget(key, null);
        });
      });
      const clearBtn = widget.querySelector(`[data-star-clear="${key}"]`);
      if (clearBtn) {
        clearBtn.addEventListener("click", () => {
          ratingState[key] = null;
          paintRatingWidget(key, null);
        });
      }
    });

    document.querySelectorAll("[data-rec-choice]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const val = btn.dataset.recChoice === "true";
        ratingState.recommended = ratingState.recommended === val ? null : val;
        document.querySelectorAll("[data-rec-choice]").forEach((b) => {
          const bVal = b.dataset.recChoice === "true";
          b.classList.toggle("is-active", ratingState.recommended === bVal);
        });
      });
    });

    function renderTrackingData(od) {
      if (!trackView || !od) return;
      confirmedOrder = od;
      saveRecentOrder(od);
      if (trackRestName) trackRestName.textContent = RESTAURANT.name.toUpperCase();
      if (trackOrderId) trackOrderId.textContent = od.order_id;
      if (trackMetaOrderId) trackMetaOrderId.textContent = od.order_id;
      if (trackKitchenStatus) trackKitchenStatus.textContent = formatKitchenStatusText(od.status);
      if (trackPaymentStatus) trackPaymentStatus.textContent = formatPaymentStatusText(od.payment_status);
      if (trackPayMethod) trackPayMethod.textContent = formatMethodLabel(od.payment_method);
      if (trackTotal) trackTotal.textContent = formatPrice(od.total_amount);
      if (trackPrepTime) trackPrepTime.textContent = od.estimated_prep_time || "20–25 mins";
      if (trackSubtext) {
        trackSubtext.textContent =
          od.status === "cancelled"
            ? "This order was cancelled. Contact the restaurant desk for assistance."
            : "Kitchen updates appear automatically as your dishes move from fire to table.";
      }

      if (trackProgressSteps) {
        const curIdx = KITCHEN_ORDER_STEPS.indexOf(String(od.status || "pending").toLowerCase());
        const isCancelled = String(od.status || "").toLowerCase() === "cancelled";
        trackProgressSteps.querySelectorAll("li").forEach((li) => {
          const idx = KITCHEN_ORDER_STEPS.indexOf(li.dataset.step);
          li.classList.remove("is-done", "is-current", "is-cancelled");
          if (isCancelled) {
            if (idx === 0) li.classList.add("is-cancelled");
          } else if (curIdx >= 0) {
            if (idx < curIdx) li.classList.add("is-done");
            else if (idx === curIdx) li.classList.add("is-current");
          }
        });
      }

      if (trackItemsList) {
        trackItemsList.innerHTML = (od.items || [])
          .map((it) => `<li><span>${it.quantity} × ${it.name}</span><span class="mono">${formatPrice(it.line_total)}</span></li>`)
          .join("");
      }

      if (trackTimeline) {
        const hist = Array.isArray(od.status_history) ? od.status_history : [];
        trackTimeline.innerHTML = hist.length
          ? hist
              .map(
                (entry) =>
                  `<li><strong>${String(entry.status || "").toUpperCase()}</strong> · ${entry.note || "Updated"} <span style="color:var(--cream-45)">(${formatDisplayDateTime(entry.at)})</span></li>`
              )
              .join("")
          : `<li><strong>PENDING</strong> · Order received by kitchen</li>`;
      }
    }

    function closeTrackingView(unlock = true) {
      if (trackPollTimer) {
        clearInterval(trackPollTimer);
        trackPollTimer = null;
      }
      if (!trackView) return;
      trackView.hidden = true;
      trackView.setAttribute("aria-hidden", "true");
      if (unlock) syncScrollLock(lenis);
    }

    async function openTrackingView(orderInput, pushRoute = true) {
      if (!trackView) return;
      const orderId = typeof orderInput === "string" ? orderInput : orderInput?.order_id || confirmedOrder?.order_id;
      if (!orderId) return;

      closePaymentModal(false);
      closeOrderHistory();
      if (confirmView) {
        confirmView.hidden = true;
        confirmView.setAttribute("aria-hidden", "true");
      }
      if (revModal?.classList.contains("is-open")) {
        revModal.classList.remove("is-open");
        revModal.setAttribute("aria-hidden", "true");
        revModal.hidden = true;
      }

      if (typeof orderInput === "object" && orderInput) {
        renderTrackingData(orderInput);
      } else if (confirmedOrder?.order_id === orderId) {
        renderTrackingData(confirmedOrder);
      } else if (trackOrderId) {
        trackOrderId.textContent = orderId;
      }

      trackView.hidden = false;
      trackView.setAttribute("aria-hidden", "false");
      if (pushRoute) pushSpaRoute(`/order-tracking/${encodeURIComponent(orderId)}`);
      syncScrollLock(lenis);

      const refreshTrack = async () => {
        await window.DishCheckOrderService?.ensureBackendConnection?.();
        const res = await window.DishCheckOrderService?.getOrderStatus(orderId);
        if (res?.ok && res.data) {
          renderTrackingData(res.data);
        }
      };

      await refreshTrack();
      if (trackPollTimer) clearInterval(trackPollTimer);
      trackPollTimer = setInterval(() => {
        if (!trackView.hidden && !document.hidden) refreshTrack();
      }, 12000);
    }

    function syncSelectedDishReviewStatus() {
      if (!revDishSelect || !revAlreadyNote || !revSubmitBtn) return;
      const selectedDishId = revDishSelect.value;
      const existing = trackedOrderReviews.find((r) => r.dish_id === selectedDishId);
      if (existing) {
        revAlreadyNote.hidden = false;
        revAlreadyNote.textContent = `You already reviewed this dish on Order ${confirmedOrder?.order_id || ""} (${String(existing.moderation_status || "pending").toUpperCase()}). Choose another dish from your order to review.`;
        revSubmitBtn.disabled = true;
        revSubmitBtn.textContent = "Already Reviewed";
      } else {
        revAlreadyNote.hidden = true;
        revSubmitBtn.disabled = false;
        revSubmitBtn.textContent = "Submit Dish Review";
      }
    }

    async function openPostOrderReview(orderInput, pushRoute = true) {
      if (!revModal) return;

      const targetOrderId =
        typeof orderInput === "string" ? orderInput : orderInput?.order_id || confirmedOrder?.order_id || null;

      if (targetOrderId && (!confirmedOrder || confirmedOrder.order_id !== targetOrderId)) {
        await window.DishCheckOrderService?.ensureBackendConnection?.();
        const oRes = await window.DishCheckOrderService?.getOrderStatus(targetOrderId);
        if (oRes?.ok && oRes.data) {
          confirmedOrder = oRes.data;
        }
      }

      trackedOrderReviews = [];
      if (confirmedOrder?.order_id && window.DishCheckOrderService?.getOrderReviews) {
        const revListRes = await window.DishCheckOrderService.getOrderReviews(confirmedOrder.order_id);
        if (revListRes?.ok && Array.isArray(revListRes.data?.items)) {
          trackedOrderReviews = revListRes.data.items;
        }
      }

      const sourceDishes = confirmedOrder?.items?.length
        ? confirmedOrder.items
            .filter((it) => Boolean(it.dish_id || it.id))
            .map((it) => ({ id: it.dish_id || it.id, name: it.name, qty: it.quantity || 1 }))
        : (RESTAURANT.dishes || []).map((d) => ({ id: d.id, name: d.name, qty: null }));

      const reviewedIds = new Set(trackedOrderReviews.map((r) => r.dish_id));
      if (revDishSelect) {
        revDishSelect.innerHTML = sourceDishes
          .map((d) => {
            const tag = reviewedIds.has(d.id) ? " ✓ (Already Reviewed)" : "";
            return `<option value="${d.id}">${d.name}${tag}</option>`;
          })
          .join("");
        const firstUnreviewed = sourceDishes.find((d) => !reviewedIds.has(d.id));
        if (firstUnreviewed) revDishSelect.value = firstUnreviewed.id;
      }

      if (revOrderBar) {
        if (confirmedOrder?.order_id) {
          revOrderBar.hidden = false;
          revOrderBar.innerHTML = `<span>ORDER: <strong>${confirmedOrder.order_id}</strong></span><span>ORDERED DISHES: <strong>${sourceDishes.length}</strong></span><span>KITCHEN: <strong>${formatKitchenStatusText(confirmedOrder.status)}</strong></span><span>PAYMENT: <strong>${formatPaymentStatusText(confirmedOrder.payment_status)}</strong></span>`;
        } else {
          revOrderBar.hidden = true;
        }
      }
      if (revContextEyebrow) {
        revContextEyebrow.textContent = confirmedOrder?.order_id
          ? `ORDER ${confirmedOrder.order_id} · POST-ORDER FEEDBACK`
          : "POST-ORDER FEEDBACK";
      }

      if (googleBtn && googleMissing) {
        if (RESTAURANT.googleReviewUrl) {
          googleBtn.href = RESTAURANT.googleReviewUrl;
          googleBtn.hidden = false;
          googleMissing.hidden = true;
        } else {
          googleBtn.hidden = true;
          googleMissing.hidden = false;
        }
      }

      resetReviewWidgets();
      syncSelectedDishReviewStatus();
      if (revStatus) revStatus.hidden = true;

      closeTrackingView(false);
      revModal.hidden = false;
      revModal.classList.add("is-open");
      revModal.setAttribute("aria-hidden", "false");
      if (pushRoute && confirmedOrder?.order_id) {
        pushSpaRoute(`/order-review/${encodeURIComponent(confirmedOrder.order_id)}`);
      }
      syncScrollLock(lenis);
      if (revPanel) revPanel.focus();
    }

    function closePostOrderReview(returnToConfirm = true, pushRoute = true) {
      if (!revModal) return;
      revModal.classList.remove("is-open");
      revModal.setAttribute("aria-hidden", "true");
      setTimeout(() => {
        if (!revModal.classList.contains("is-open")) revModal.hidden = true;
      }, 280);

      if (returnToConfirm && confirmedOrder?.order_id) {
        showConfirmedOrder(confirmedOrder, {}, pushRoute);
      } else {
        if (pushRoute) pushSpaRoute("/");
        syncScrollLock(lenis);
      }
    }

    function goToCustomerMenu(pushRoute = true) {
      closePaymentModal(false);
      closeTrackingView(false);
      closeOrderHistory();
      if (revModal?.classList.contains("is-open")) {
        revModal.classList.remove("is-open");
        revModal.setAttribute("aria-hidden", "true");
        revModal.hidden = true;
      }
      if (confirmView) {
        confirmView.hidden = true;
        confirmView.setAttribute("aria-hidden", "true");
      }
      if (pushRoute) pushSpaRoute("/menu");
      syncScrollLock(lenis);
      const menuEl = document.getElementById("menu");
      if (lenis) {
        lenis.scrollTo("#menu", { duration: 0.9 });
      } else if (menuEl) {
        menuEl.scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth" });
      }
    }

    async function openOrderHistory() {
      if (!historyModal || !historyBody) return;
      if (historyRestLabel) historyRestLabel.textContent = `${RESTAURANT.name.toUpperCase()} · YOUR ORDERS`;
      const saved = readRecentOrderIds();
      historyBody.innerHTML = saved.length
        ? `<p class="mono" style="font-size:0.72rem;color:var(--cream-45);">Loading latest order statuses…</p>`
        : `<p style="color:var(--cream-70);">No orders placed from this browser yet.</p>`;

      historyModal.hidden = false;
      historyModal.classList.add("is-open");
      historyModal.setAttribute("aria-hidden", "false");
      syncScrollLock(lenis);
      if (historyPanel) historyPanel.focus();

      if (!saved.length) return;
      const connected = await window.DishCheckOrderService?.ensureBackendConnection?.();
      const fetched = await Promise.all(
        saved.map(async (item) => {
          const res = await window.DishCheckOrderService?.getOrderStatus(item.order_id);
          return res;
        })
      );
      const liveOrders = fetched.filter((r) => r?.ok && r.data).map((r) => r.data);
      if (!liveOrders.length) {
        const hadNetworkFail = !connected || fetched.some((r) => !r || r.code === "NETWORK_ERROR" || r.code === "TIMEOUT" || r.status === 0 || r.status >= 500);
        historyBody.innerHTML = hadNetworkFail
          ? `<p style="color:var(--cream-70);">Could not reach the backend for live order statuses right now.</p>`
          : `<p style="color:var(--cream-70);">No orders from this browser match the current database yet.</p>`;
        return;
      }

      historyBody.innerHTML = `<div class="order-history-list">${liveOrders
        .map(
          (o) => `
          <article class="order-history-card">
            <div class="order-history-card__top">
              <strong class="mono" style="color:var(--saffron-bright)">${o.order_id}</strong>
              <span class="mono">${formatPrice(o.total_amount)}</span>
            </div>
            <div class="order-history-card__badges mono">
              <span class="status-chip status-chip--kitchen">KITCHEN: ${formatKitchenStatusText(o.status)}</span>
              <span class="status-chip status-chip--pay">PAYMENT: ${formatPaymentStatusText(o.payment_status)}</span>
              <span class="status-chip">${formatDisplayDateTime(o.created_at)}</span>
            </div>
            <div style="font-size:0.84rem;color:var(--cream-70)">${(o.items || []).map((it) => `${it.quantity}× ${it.name}`).join(", ")}</div>
            <div class="order-history-card__actions">
              <button type="button" class="btn btn--outline mono" data-hist-confirm="${o.order_id}">Confirmation</button>
              <button type="button" class="btn btn--primary mono" data-hist-track="${o.order_id}">Track Order</button>
              <button type="button" class="btn btn--outline mono" data-hist-review="${o.order_id}">Review</button>
            </div>
          </article>
        `
        )
        .join("")}</div>`;

      historyBody.querySelectorAll("[data-hist-confirm]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = liveOrders.find((o) => o.order_id === btn.dataset.histConfirm);
          if (found) showConfirmedOrder(found, {}, true);
        });
      });
      historyBody.querySelectorAll("[data-hist-track]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = liveOrders.find((o) => o.order_id === btn.dataset.histTrack);
          if (found) openTrackingView(found, true);
        });
      });
      historyBody.querySelectorAll("[data-hist-review]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const found = liveOrders.find((o) => o.order_id === btn.dataset.histReview);
          if (found) openPostOrderReview(found, true);
        });
      });
    }

    function closeOrderHistory() {
      if (!historyModal) return;
      historyModal.classList.remove("is-open");
      historyModal.setAttribute("aria-hidden", "true");
      setTimeout(() => {
        if (!historyModal.classList.contains("is-open")) historyModal.hidden = true;
      }, 240);
      syncScrollLock(lenis);
    }

    if (payClose) payClose.addEventListener("click", () => closePaymentModal(false));
    if (payBackdrop) payBackdrop.addEventListener("click", () => closePaymentModal(false));
    if (payBack) payBack.addEventListener("click", () => closePaymentModal(true));
    if (failBackBtn) failBackBtn.addEventListener("click", () => closePaymentModal(true));
    if (retryBtn) {
      retryBtn.addEventListener("click", () => {
        setPayStatus(null, "");
        setModalStage("select");
      });
    }
    if (payConfirmBtn) payConfirmBtn.addEventListener("click", handlePaymentConfirm);

    if (navOrdersBtn) navOrdersBtn.addEventListener("click", openOrderHistory);
    if (historyClose) historyClose.addEventListener("click", closeOrderHistory);
    if (historyBackdrop) historyBackdrop.addEventListener("click", closeOrderHistory);

    if (orderMoreBtn) orderMoreBtn.addEventListener("click", () => goToCustomerMenu(true));
    if (viewOrderBtn) {
      viewOrderBtn.addEventListener("click", () => {
        if (confirmedOrder) openTrackingView(confirmedOrder, true);
      });
    }
    if (leaveReviewBtn) {
      leaveReviewBtn.addEventListener("click", () => openPostOrderReview(confirmedOrder, true));
    }

    if (trackRefreshBtn) {
      trackRefreshBtn.addEventListener("click", () => {
        if (confirmedOrder?.order_id) openTrackingView(confirmedOrder.order_id, false);
      });
    }
    if (trackBackConfirmBtn) {
      trackBackConfirmBtn.addEventListener("click", () => {
        if (confirmedOrder) showConfirmedOrder(confirmedOrder, {}, true);
        else goToCustomerMenu(true);
      });
    }
    if (trackOrderMoreBtn) trackOrderMoreBtn.addEventListener("click", () => goToCustomerMenu(true));
    if (trackReviewBtn) {
      trackReviewBtn.addEventListener("click", () => openPostOrderReview(confirmedOrder, true));
    }

    if (revDishSelect) revDishSelect.addEventListener("change", syncSelectedDishReviewStatus);
    if (revClose) revClose.addEventListener("click", () => closePostOrderReview(true, true));
    if (revBackdrop) revBackdrop.addEventListener("click", () => closePostOrderReview(true, true));
    if (revBackConfirmBtn) revBackConfirmBtn.addEventListener("click", () => closePostOrderReview(true, true));

    if (revForm) {
      revForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        if (isSubmittingReview || !revStatus || !window.DishCheckOrderService) return;
        const dishId = revDishSelect?.value || "";
        const comment = document.getElementById("revComment")?.value?.trim() || "";
        const photoFile = document.getElementById("revPhoto")?.files?.[0] || null;
        const hasAnyRating = ["overall", "taste", "presentation", "portion", "value"].some(
          (k) => ratingState[k] !== null
        );

        if (!hasAnyRating && !comment && !photoFile) {
          revStatus.hidden = false;
          revStatus.className = "payment-status";
          revStatus.textContent = "Please select at least one star rating or add written feedback before submitting.";
          return;
        }

        isSubmittingReview = true;
        if (revSubmitBtn) {
          revSubmitBtn.disabled = true;
          revSubmitBtn.textContent = "Submitting Review…";
        }
        revStatus.hidden = true;

        const res = await window.DishCheckOrderService.submitDishReview({
          restaurantId: RESTAURANT.id,
          orderId: confirmedOrder?.order_id || null,
          dishId,
          review: {
            overallRating: ratingState.overall,
            tasteRating: ratingState.taste,
            presentationRating: ratingState.presentation,
            portionRating: ratingState.portion,
            valueRating: ratingState.value,
            recommended: ratingState.recommended,
            comment,
            photoFile,
          },
        });

        isSubmittingReview = false;
        revStatus.hidden = false;
        if (res.ok) {
          revStatus.className = "payment-status is-success";
          revStatus.textContent =
            res.data?.message || "Thank you! Your review has been saved and is awaiting restaurant approval.";
          if (confirmedOrder?.order_id) {
            trackedOrderReviews.push({
              id: res.data?.id,
              dish_id: dishId,
              moderation_status: res.data?.moderation_status || "pending",
            });
            const selOpt = revDishSelect?.querySelector(`option[value="${dishId}"]`);
            if (selOpt && !selOpt.textContent.includes("Already Reviewed")) {
              selOpt.textContent = `${selOpt.textContent} ✓ (Already Reviewed)`;
            }
          }
          resetReviewWidgets();
          syncSelectedDishReviewStatus();
        } else {
          revStatus.className = "payment-status";
          revStatus.textContent = res.message || "Unable to submit review. Please try again.";
          syncSelectedDishReviewStatus();
        }
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key !== "Escape") return;
      const aiOpen = document.getElementById("dcChatPanel")?.classList.contains("is-open");
      if (aiOpen) return;
      if (revModal?.classList.contains("is-open")) {
        closePostOrderReview(true, true);
        return;
      }
      if (historyModal?.classList.contains("is-open")) {
        closeOrderHistory();
        return;
      }
      if (trackView && !trackView.hidden) {
        closeTrackingView(true);
        return;
      }
      if (payModal?.classList.contains("is-open")) {
        closePaymentModal(false);
      }
    });

    async function syncRouteFromLocation() {
      const path = window.location?.pathname || "/";
      const mConfirm = path.match(/^\/order-confirmation\/([^/]+)\/?$/);
      if (mConfirm) {
        const oid = decodeURIComponent(mConfirm[1]);
        await window.DishCheckOrderService?.ensureBackendConnection?.();
        const oRes = await window.DishCheckOrderService?.getOrderStatus(oid);
        if (oRes?.ok && oRes.data) {
          showConfirmedOrder(oRes.data, {}, false);
        }
        return true;
      }
      const mTrack = path.match(/^\/order-tracking\/([^/]+)\/?$/);
      if (mTrack) {
        const oid = decodeURIComponent(mTrack[1]);
        await openTrackingView(oid, false);
        return true;
      }
      const mReview = path.match(/^\/order-review\/([^/]+)\/?$/);
      if (mReview) {
        const oid = decodeURIComponent(mReview[1]);
        await openPostOrderReview(oid, false);
        return true;
      }
      if (path === "/menu" || path === "/menu/") {
        goToCustomerMenu(false);
        return true;
      }
      // Returning to root via browser Back cleanly closes post-order overlays
      closeTrackingView(false);
      closeOrderHistory();
      if (revModal?.classList.contains("is-open")) {
        revModal.classList.remove("is-open");
        revModal.setAttribute("aria-hidden", "true");
        revModal.hidden = true;
      }
      if (confirmView && !confirmView.hidden) {
        confirmView.hidden = true;
        confirmView.setAttribute("aria-hidden", "true");
      }
      syncScrollLock(lenis);
      return false;
    }

    window.addEventListener("popstate", () => {
      syncRouteFromLocation();
    });

    cartCtrl.setProceedHandler(openPaymentModal);

    return {
      syncRouteFromLocation,
      goToCustomerMenu,
      openTrackingView,
      openPostOrderReview,
      showConfirmedOrder,
    };
  }

  /* ------------------------------------------------------------------------
     Section 4 & 5 · Individual Dish Exploration Modal + Ordering + AI Hook
     ------------------------------------------------------------------------ */
  function createDishDrawer(lenis, cartCtrl) {
    const drawer = document.getElementById("dishDrawer");
    const panel = drawer?.querySelector(".dish-drawer__panel");
    const layoutEl = drawer?.querySelector(".dish-drawer__layout");
    const infoColEl = document.getElementById("drawerScroll");
    const backdrop = document.getElementById("drawerBackdrop");
    const closeBtn = document.getElementById("drawerClose");
    const imgEl = document.getElementById("drawerImg");
    const videoEl = document.getElementById("drawerVideo");
    const explodeBtn = document.getElementById("drawerExplodeToggle");
    const vegBadge = document.getElementById("drawerVegBadge");
    const availBadge = document.getElementById("drawerAvailBadge");
    const spiceBadge = document.getElementById("drawerSpiceBadge");
    const catEl = document.getElementById("drawerCategory");
    const titleEl = document.getElementById("drawerTitle");
    const priceEl = document.getElementById("drawerPrice");
    const ratingEl = document.getElementById("drawerRating");
    const descEl = document.getElementById("drawerDesc");
    const ingEl = document.getElementById("drawerIngredients");
    const allEl = document.getElementById("drawerAllergens");
    const dietEl = document.getElementById("drawerDietary");
    const prepEl = document.getElementById("drawerPrep");
    const reviewsEl = document.getElementById("drawerReviews");

    // Ordering elements inside dish modal
    const orderSection = document.getElementById("drawerOrderSection");
    const qtyMinusBtn = document.getElementById("drawerQtyMinus");
    const qtyPlusBtn = document.getElementById("drawerQtyPlus");
    const qtyValEl = document.getElementById("drawerQtyVal");
    const orderTotalEl = document.getElementById("drawerOrderTotal");
    const addToOrderBtn = document.getElementById("drawerAddToOrder");
    const feedbackEl = document.getElementById("drawerOrderFeedback");
    const feedbackMsgEl = document.getElementById("drawerOrderFeedbackMsg");
    const viewCartBtn = document.getElementById("drawerViewCartBtn");

    function getDishById(id) {
      return (RESTAURANT.dishes || []).find((d) => d.id === id) || null;
    }
    const openAiBtn = document.getElementById("drawerOpenAiBtn");
    let currentDish = null;
    let selectedQty = 1;
    let lastFocus = null;
    let showingVideo = false;

    if (orderSection && cartCtrl && !cartCtrl.enabled) {
      orderSection.hidden = true;
    }

    function syncOrderUI() {
      if (!currentDish) return;
      if (qtyValEl) qtyValEl.textContent = String(selectedQty);
      if (orderTotalEl) orderTotalEl.textContent = formatPrice(currentDish.price * selectedQty);
      if (qtyMinusBtn) qtyMinusBtn.disabled = selectedQty <= 1 || !currentDish.available;
      if (qtyPlusBtn) qtyPlusBtn.disabled = selectedQty >= 20 || !currentDish.available;
      if (addToOrderBtn) {
        addToOrderBtn.disabled = !currentDish.available;
        const label = addToOrderBtn.querySelector("span:first-child");
        if (label) label.textContent = currentDish.available ? "Add to Order" : "Currently Sold Out";
      }
    }

    function stopDrawerVideo() {
      showingVideo = false;
      if (videoEl) {
        videoEl.pause();
        videoEl.removeAttribute("src");
        videoEl.hidden = true;
      }
      if (imgEl) imgEl.hidden = false;
      if (explodeBtn) explodeBtn.textContent = "Preview Ingredient Explosion";
    }

    function openDishById(id) {
      const dish = getDishById(id);
      if (!dish || !drawer) return;

      currentDish = dish;
      selectedQty = 1;
      if (feedbackEl) feedbackEl.hidden = true;
      window.dispatchEvent(new CustomEvent("dishcheck:dish-selected", { detail: { dish } }));

      lastFocus = document.activeElement;
      stopDrawerVideo();

      if (imgEl) {
        delete imgEl.dataset.dcFallbackDone;
        imgEl.onerror = () => window.__dcImgFallback(imgEl);
        imgEl.src = dish.image || FALLBACK_DISH_IMAGE;
        imgEl.alt = dish.name;
      }

      if (explodeBtn) {
        explodeBtn.hidden = true;
        delete explodeBtn.dataset.clipSlug;
      }

      if (vegBadge) {
        vegBadge.innerHTML = `<span class="diet-dot ${dish.veg ? "diet-dot--veg" : "diet-dot--nonveg"}" aria-hidden="true"></span> ${dish.veg ? "VEGETARIAN" : "NON-VEGETARIAN"}`;
      }
      if (availBadge) {
        availBadge.textContent = dish.available ? "AVAILABLE TODAY" : "CURRENTLY SOLD OUT";
        availBadge.style.color = dish.available ? "var(--mint)" : "#f39c99";
      }
      if (spiceBadge) spiceBadge.textContent = `SPICE: ${dish.spiceLevel.toUpperCase()}`;
      if (catEl) catEl.textContent = dish.category.toUpperCase();
      if (titleEl) titleEl.textContent = dish.name;
      if (priceEl) priceEl.textContent = formatPrice(dish.price);
      if (ratingEl) {
        ratingEl.textContent = dish.rating > 0
          ? `★ ${dish.rating.toFixed(1)} / 5.0 · ${dish.reviewCount} ${dish.reviewCount === 1 ? "review" : "reviews"}`
          : `${dish.reviewCount} ${dish.reviewCount === 1 ? "review" : "reviews"}`;
      }
      if (descEl) descEl.textContent = dish.detailedDesc || dish.shortDesc;

      if (ingEl) {
        ingEl.innerHTML = (dish.ingredients || []).map((item) => `<li>${item}</li>`).join("");
      }
      if (allEl) {
        const allergens = dish.allergens?.length
          ? dish.allergens
          : ["No major allergens listed in sample data — please confirm with kitchen staff."];
        allEl.innerHTML = allergens.map((item) => `<li>${item}</li>`).join("");
      }
      if (dietEl) {
        dietEl.innerHTML = (dish.dietarySuitability || []).map((item) => `<li>${item}</li>`).join("");
      }
      const nutStatusEl = document.getElementById("drawerNutritionStatus");
      const nutContentEl = document.getElementById("drawerNutritionContent");
      if (nutContentEl) {
        const nut = dish.nutrition || null;
        if (!nut) {
          if (nutStatusEl) nutStatusEl.textContent = "Unavailable";
          nutContentEl.innerHTML = `<p class="drawer-caution">Nutrition information not available.</p>`;
        } else {
          const isSim = nut.data_status === "simulated_demo" || nut.verification_status === "simulated_demo";
          const isUnverified = nut.verification_status !== "lab_verified";
          if (nutStatusEl) {
            nutStatusEl.textContent = isSim
              ? "Simulated demo data"
              : (isUnverified ? "Restaurant-reported · Unverified" : "Verified");
          }
          const levels = nut.levels || {};
          const badgeClass = (key, lvl) => {
            if (!lvl) return "";
            const l = String(lvl).toLowerCase();
            if (key === "protein") {
              if (l === "high") return "nut-badge--green";
              if (l === "low") return "nut-badge--amber";
              return "nut-badge--neutral";
            }
            if (l === "low") return "nut-badge--green";
            if (l === "medium") return "nut-badge--amber";
            return "nut-badge--red";
          };
          const items = [
            { key: "calories", label: "CALORIES", val: nut.calories_kcal, unit: "kcal" },
            { key: "protein", label: "PROTEIN", val: nut.protein_g, unit: "g" },
            { key: "sugar", label: "SUGAR", val: nut.sugar_g, unit: "g" },
            { key: "salt", label: isSim ? "SALT (EQUIVALENT)" : "SALT", val: nut.salt_g, unit: "g" },
          ];
          const cardsHtml = items
            .map((it) => {
              const hasVal = it.val !== null && it.val !== undefined;
              const lvl = hasVal ? levels[it.key] : null;
              const valText = hasVal ? `${it.val} ${it.unit}` : "N/A";
              const badgeHtml = lvl
                ? `<span class="nut-badge mono ${badgeClass(it.key, lvl)}">${lvl}</span>`
                : "";
              return `
                <div class="drawer-nutrition-card">
                  <div class="drawer-nutrition-card__top">
                    <span class="drawer-nutrition-card__label mono">${it.label}</span>
                    ${badgeHtml}
                  </div>
                  <span class="drawer-nutrition-card__val">${valText}</span>
                </div>`;
            })
            .join("");
          const metaHtml = isSim
            ? `
              <p class="drawer-nutrition-meta"><strong>Estimated values</strong> · Simulated demo data from generic standard recipes${nut.serving_size ? ` · Per portion (${nut.serving_size})` : ""}.</p>
              <p class="drawer-nutrition-meta">These values are simulated for an academic demonstration. They are not provided or measured by the restaurant and have not been verified against laboratory or food-composition records. Actual nutritional content may vary substantially depending on ingredients, preparation and serving size. Do not use them for allergy, medical or dietary decisions.</p>
            `
            : `<p class="drawer-nutrition-meta">${nut.serving_size ? `Serving size: ${nut.serving_size} · ` : ""}Per serving · General guidance, not medical or dietary advice.</p>`;
          nutContentEl.innerHTML = `
            <div class="drawer-nutrition-grid">${cardsHtml}</div>
            ${metaHtml}
          `;
        }
      }
      if (prepEl) {
        prepEl.textContent = `Preparation: ${dish.prepMethod} (${dish.prepTime}).`;
      }
      if (reviewsEl) {
        const revs = dish.reviews || [];
        reviewsEl.innerHTML = revs.length
          ? revs
              .map((r) => {
                const badgeText = r.rating !== null && r.rating !== undefined ? `★ ${r.rating}.0` : "Verified Feedback";
                const subRatings = [
                  r.tasteRating ? `Taste ${r.tasteRating}★` : null,
                  r.presentationRating ? `Presentation ${r.presentationRating}★` : null,
                  r.portionRating ? `Portion ${r.portionRating}★` : null,
                  r.valueRating ? `Value ${r.valueRating}★` : null,
                ]
                  .filter(Boolean)
                  .join(" · ");
                return `
              <article class="drawer-review">
                <div class="drawer-review__top mono">
                  <span>${r.author} · ${r.date}</span>
                  <span>${badgeText}</span>
                </div>
                ${subRatings ? `<div class="mono" style="font-size:0.62rem;color:var(--cream-45);">${subRatings}</div>` : ""}
                ${r.comment ? `<p>“${r.comment}”</p>` : `<p style="color:var(--cream-45);font-style:italic;">Rated without written comment.</p>`}
              </article>
            `;
              })
              .join("")
          : `<p class="drawer-caution">No approved DishCheck reviews recorded yet for this dish.</p>`;
      }

      syncOrderUI();

      if (infoColEl) infoColEl.scrollTop = 0;
      if (layoutEl) layoutEl.scrollTop = 0;

      drawer.classList.add("is-open");
      drawer.setAttribute("aria-hidden", "false");
      syncScrollLock(lenis);
      if (panel) panel.focus();
    }

    function closeDrawer() {
      if (!drawer || !drawer.classList.contains("is-open")) return;
      stopDrawerVideo();
      drawer.classList.remove("is-open");
      drawer.setAttribute("aria-hidden", "true");
      syncScrollLock(lenis);
      if (lastFocus && typeof lastFocus.focus === "function") lastFocus.focus();
    }

    if (qtyMinusBtn) {
      qtyMinusBtn.addEventListener("click", () => {
        if (selectedQty > 1) {
          selectedQty--;
          syncOrderUI();
        }
      });
    }

    if (qtyPlusBtn) {
      qtyPlusBtn.addEventListener("click", () => {
        if (selectedQty < 20) {
          selectedQty++;
          syncOrderUI();
        }
      });
    }

    if (addToOrderBtn) {
      addToOrderBtn.addEventListener("click", () => {
        if (!currentDish || !currentDish.available || !cartCtrl?.enabled) return;
        cartCtrl.addItem(currentDish, selectedQty);
        if (feedbackEl && feedbackMsgEl) {
          feedbackMsgEl.textContent = `Added ${selectedQty} × ${currentDish.name} (${formatPrice(currentDish.price * selectedQty)}) to your order.`;
          feedbackEl.hidden = false;
        }
      });
    }

    if (viewCartBtn) {
      viewCartBtn.addEventListener("click", () => {
        closeDrawer();
        cartCtrl?.openCart();
      });
    }

    if (explodeBtn && videoEl && imgEl) {
      explodeBtn.addEventListener("click", () => {
        const slug = explodeBtn.dataset.clipSlug;
        if (!slug) return;
        if (!showingVideo) {
          showingVideo = true;
          videoEl.src = `media/v/${slug}.mp4`;
          videoEl.hidden = false;
          imgEl.hidden = true;
          videoEl.play().catch(() => {});
          explodeBtn.textContent = "Show Dish Photo";
        } else {
          stopDrawerVideo();
        }
      });
    }

    if (openAiBtn) {
      openAiBtn.addEventListener("click", () => {
        window.dispatchEvent(new CustomEvent("dishcheck:open-ai", { detail: { dish: currentDish } }));
      });
    }

    window.addEventListener("dishcheck:open-dish", (e) => {
      if (e?.detail?.dishId) openDishById(e.detail.dishId);
    });

    if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
    if (backdrop) backdrop.addEventListener("click", closeDrawer);
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && drawer?.classList.contains("is-open")) {
        const aiOpen = document.getElementById("dcChatPanel")?.classList.contains("is-open");
        const cartOpen = document.getElementById("cartDrawer")?.classList.contains("is-open");
        if (!aiOpen && !cartOpen) closeDrawer();
      }
    });

    return {
      openDishById,
      closeDrawer,
      refreshOpenDish() {
        if (currentDish && drawer?.classList.contains("is-open")) {
          openDishById(currentDish.id);
        }
      },
    };
  }

  /* ------------------------------------------------------------------------
     Section 6 · Customer Reviews & Insights
     ------------------------------------------------------------------------ */
  function initReviews() {
    const scoreEl = document.getElementById("reviewsScore");
    const totalEl = document.getElementById("reviewsTotal");
    const discEl = document.getElementById("reviewsDisclosure");
    const gridEl = document.getElementById("reviewsGrid");

    const rs = RESTAURANT.reviewsSection;
    if (!rs) return;

    if (scoreEl) scoreEl.textContent = `${rs.overallRating.toFixed(1)} ★`;
    if (totalEl) totalEl.textContent = `Based on ${rs.totalReviews} sample reviews`;
    if (discEl) discEl.textContent = rs.disclosure;

    if (gridEl) {
      gridEl.innerHTML = rs.items
        .map(
          (rev) => `
        <article class="review-card">
          <div class="review-card__top mono">
            <span class="review-card__dish">${rev.dish.toUpperCase()}</span>
            <span class="review-card__rating">★ ${rev.rating}.0</span>
          </div>
          <blockquote class="review-card__quote">“${rev.quote}”</blockquote>
          <div class="review-card__foot mono">
            <span>${rev.author} · Sample Review</span>
            <span>${rev.sentiment}</span>
          </div>
        </article>
      `
        )
        .join("");
    }
  }

  /* ------------------------------------------------------------------------
     Section 7, 8 & 9 · About, Contact & Footer Hydration
     ------------------------------------------------------------------------ */
  function initRestaurantInfoAndFooter() {
    const aboutStory = document.getElementById("aboutStory");
    const aboutCuisine = document.getElementById("aboutCuisine");
    const aboutAtmos = document.getElementById("aboutAtmosphere");
    const aboutSigs = document.getElementById("aboutSignatures");
    const spicesImg = document.getElementById("aboutSpicesImg");
    const gravyImg = document.getElementById("aboutGravyImg");
    const feastImg = document.getElementById("aboutFeastImg");
    const visitBgImg = document.getElementById("visitBgImg");

    if (aboutStory) aboutStory.textContent = RESTAURANT.story;
    if (aboutCuisine) aboutCuisine.textContent = RESTAURANT.cuisineType;
    if (aboutAtmos) aboutAtmos.textContent = RESTAURANT.atmosphere;
    if (aboutSigs) {
      aboutSigs.textContent = (RESTAURANT.hero?.signatureClips || [])
        .slice(0, 4)
        .map((c) => `${c.titleLine1} ${c.titleLine2}`)
        .join(" · ");
    }

    if (RESTAURANT.media) {
      if (spicesImg) {
        delete spicesImg.dataset.dcFallbackDone;
        spicesImg.onerror = () => window.__dcImgFallback(spicesImg);
        spicesImg.src = RESTAURANT.media.spicesPoster || "public/images/restaurant/whole-spices.webp";
      }
      if (gravyImg) {
        delete gravyImg.dataset.dcFallbackDone;
        gravyImg.onerror = () => window.__dcImgFallback(gravyImg);
        gravyImg.src = RESTAURANT.media.gravyPoster || "public/images/dishes/makhani/butter-chicken.webp";
      }
      if (feastImg) {
        delete feastImg.dataset.dcFallbackDone;
        feastImg.onerror = () => window.__dcImgFallback(feastImg);
        feastImg.src = RESTAURANT.media.feastStill || "public/images/hero/royal-feast-hero.webp";
      }
      if (visitBgImg) {
        delete visitBgImg.dataset.dcFallbackDone;
        visitBgImg.onerror = () => window.__dcImgFallback(visitBgImg);
        visitBgImg.src = RESTAURANT.media.storefrontPoster || "public/images/restaurant/charcoal-embers.webp";
      }
    }

    const addrEl = document.getElementById("visitAddress");
    const hoursEl = document.getElementById("visitHours");
    const phoneEl = document.getElementById("visitPhone");
    const instaEl = document.getElementById("visitInsta");
    const mapNoteEl = document.getElementById("visitMapNote");
    const ctaCall = document.getElementById("ctaCall");
    const ctaDir = document.getElementById("ctaDirections");

    if (addrEl) addrEl.textContent = RESTAURANT.address;
    if (hoursEl) hoursEl.textContent = RESTAURANT.hoursDetail || RESTAURANT.hoursSummary;
    if (phoneEl) {
      phoneEl.textContent = RESTAURANT.phone;
      phoneEl.href = RESTAURANT.phoneHref;
    }
    if (instaEl) {
      instaEl.textContent = RESTAURANT.instagram;
      instaEl.href = RESTAURANT.instagramUrl;
    }
    if (mapNoteEl) mapNoteEl.textContent = `${RESTAURANT.neighborhood}, ${RESTAURANT.city} · Table QR Digital Menu`;
    if (ctaCall) ctaCall.href = RESTAURANT.phoneHref;
    if (ctaDir) ctaDir.href = RESTAURANT.mapUrl;

    // Footer
    const fBrand = document.getElementById("footerBrandName");
    const fTag = document.getElementById("footerTagline");
    const fPhone = document.getElementById("footerPhone");
    const fInsta = document.getElementById("footerInsta");
    const fCopy = document.getElementById("footerCopy");
    const fWord = document.getElementById("footerWordmark");

    if (fBrand) fBrand.textContent = RESTAURANT.name;
    if (fTag) fTag.textContent = RESTAURANT.tagline;
    if (fPhone) {
      fPhone.textContent = RESTAURANT.phone;
      fPhone.href = RESTAURANT.phoneHref;
    }
    if (fInsta) {
      fInsta.textContent = RESTAURANT.instagram;
      fInsta.href = RESTAURANT.instagramUrl;
    }
    if (fCopy) fCopy.textContent = `© ${new Date().getFullYear()} ${RESTAURANT.name} · ${RESTAURANT.city}`;

    if (fWord) {
      const letters = RESTAURANT.name.replace(/\s+/g, "").toUpperCase().split("");
      fWord.innerHTML = letters.map((ch) => `<span>${ch}</span>`).join("");

      if (hasGSAP && !prefersReducedMotion) {
        gsap.from(fWord.querySelectorAll("span"), {
          yPercent: 110,
          opacity: 0,
          duration: 0.85,
          stagger: { each: 0.035, from: "center" },
          ease: "expo.out",
          scrollTrigger: { trigger: "#footer", start: "top 86%", once: true },
        });
      }
    }
  }

  /* ------------------------------------------------------------------------
     00 · Stage 1: Full-Screen Cinematic Multi-Dish Intro
     ------------------------------------------------------------------------ */
  function runCinematicIntro(lenis, onIntroFinish, forceReplay = false) {
    const introEl = document.getElementById("cinematicIntro");
    const glowEl = introEl?.querySelector(".cinematic-intro__glow");
    const scene1El = document.getElementById("introScene1");
    const logoEl = introEl?.querySelector(".cinematic-intro__logo");
    const brandEl = document.getElementById("introBrandName");
    const taglineEl = document.getElementById("introTagline");
    const scene3El = document.getElementById("introScene3");
    const welcomeTitleEl = document.getElementById("introWelcomeTitle");
    const welcomeSubEl = document.getElementById("introWelcomeSub");
    const scene3Eyebrow = document.getElementById("introScene3Eyebrow");
    const topBadgeEl = document.getElementById("introTopBadge");
    const collageEl = document.getElementById("introCollage");
    const skipBtn = document.getElementById("introSkipBtn");
    const exploreBtn = document.getElementById("introExploreBtn");
    const progressEl = document.getElementById("introProgressBar");
    const embers = introEl ? Array.from(introEl.querySelectorAll(".intro-ember")) : [];

    if (!introEl) {
      onIntroFinish?.(true);
      return;
    }

    // Only skip intro on deep-link routes (/menu, /order-...) unless ?intro=1 or explicit replay
    const urlForcesIntro = new URLSearchParams(window.location.search).get("intro") === "1";
    const urlTargetsDeepRoute = /^\/(?:menu|order-(?:confirmation|tracking|review)\/[^/]+)\/?$/i.test(
      window.location?.pathname || ""
    );

    if (urlTargetsDeepRoute && !forceReplay && !urlForcesIntro) {
      introEl.classList.add("is-done");
      syncScrollLock(lenis);
      onIntroFinish?.(true);
      return;
    }

    if (prefersReducedMotion || !hasGSAP) {
      introEl.classList.remove("is-done");
      introEl.style.opacity = "1";
      if (scene1El) scene1El.style.opacity = "1";
      if (scene3El) {
        scene3El.style.opacity = "1";
        scene3El.classList.add("is-interactive");
      }
      syncScrollLock(lenis);
      let cssFinished = false;
      const doneCssIntro = () => {
        if (cssFinished) return;
        cssFinished = true;
        introEl.classList.add("is-done");
        syncScrollLock(lenis);
        onIntroFinish?.(true);
      };
      skipBtn?.addEventListener("click", doneCssIntro, { once: true });
      exploreBtn?.addEventListener("click", doneCssIntro, { once: true });
      setTimeout(doneCssIntro, 3200);
      return;
    }

    // Populate restaurant identity dynamically
    if (topBadgeEl) topBadgeEl.textContent = `${RESTAURANT.name.toUpperCase()} · DIGITAL TABLE EXPERIENCE`;
    if (brandEl) {
      brandEl.innerHTML = `<span>${RESTAURANT.namePrefix}</span><em>${RESTAURANT.nameEmphasis}</em>`;
    }
    if (taglineEl) {
      taglineEl.textContent = RESTAURANT.hero?.introTagline || "An Experience Crafted Around Every Flavour.";
    }
    if (scene3Eyebrow) {
      scene3Eyebrow.textContent = RESTAURANT.tagline ? RESTAURANT.tagline.toUpperCase() : "SIGNATURE KITCHEN";
    }
    if (welcomeTitleEl) {
      welcomeTitleEl.innerHTML = `Welcome to <em>${RESTAURANT.name}</em>`;
    }
    if (welcomeSubEl) {
      welcomeSubEl.textContent = RESTAURANT.hero?.introWelcome || "Tradition, flavour and craftsmanship served on every plate.";
    }

    // Layer multiple distinct dish images from the active restaurant menu around center
    const slots = [
      { pos: "top:10%;left:4%", rot: -6, fx: -110, fy: -70 },
      { pos: "top:9%;right:4%", rot: 6, fx: 110, fy: -70 },
      { pos: "bottom:11%;left:4%", rot: 5, fx: -110, fy: 80 },
      { pos: "bottom:10%;right:5%", rot: -5, fx: 110, fy: 80 },
      { pos: "top:41%;left:2%", rot: -4, fx: -140, fy: 10 },
      { pos: "top:40%;right:2%", rot: 4, fx: 140, fy: -10 },
      { pos: "top:13%;left:24%", rot: 3, fx: -40, fy: -110 },
      { pos: "bottom:13%;right:24%", rot: -3, fx: 40, fy: 110 },
    ];

    const sigs = RESTAURANT.hero?.signatureClips || [];
    const dishById = new Map((RESTAURANT.dishes || []).map((d) => [d.id, d]));

    if (collageEl) {
      collageEl.innerHTML = sigs
        .slice(0, 8)
        .map((sig, i) => {
          const d = dishById.get(sig.dishId);
          const s = slots[i % slots.length];
          return `
            <figure class="intro-dish-frame" style="${s.pos}" data-rot="${s.rot}" data-fx="${s.fx}" data-fy="${s.fy}">
              <img src="${d?.image || sig.still || FALLBACK_DISH_IMAGE}" alt="${d?.name || sig.word}" loading="eager" onerror="window.__dcImgFallback(this)" />
              <figcaption class="intro-dish-frame__label">${sig.word}</figcaption>
            </figure>
          `;
        })
        .join("");
    }

    const frames = collageEl ? Array.from(collageEl.querySelectorAll(".intro-dish-frame")) : [];
    const isSmallViewport = window.innerWidth <= 768;
    const totalDurationScale = isSmallViewport ? 0.72 : 1;

    let finished = false;
    let failsafeTimer = null;
    let masterTl = null;

    introEl.classList.remove("is-done");
    gsap.set(introEl, { opacity: 1, yPercent: 0 });
    syncScrollLock(lenis);

    function finishIntro(immediateReveal = false) {
      if (finished) return;
      finished = true;
      clearTimeout(failsafeTimer);

      if (masterTl) masterTl.kill();
      if (scene3El) scene3El.classList.remove("is-interactive");

      gsap.to(introEl, {
        opacity: 0,
        yPercent: -4,
        duration: immediateReveal ? 0.35 : 0.65,
        ease: "power3.inOut",
        onComplete: () => {
          introEl.classList.add("is-done");
          syncScrollLock(lenis);
          onIntroFinish?.(false);
          if (hasGSAP) ScrollTrigger.refresh();
        },
      });
    }

    if (skipBtn) {
      skipBtn.onclick = () => finishIntro(true);
    }
    if (exploreBtn) {
      exploreBtn.onclick = () => finishIntro(true);
    }

    // Never block access indefinitely
    failsafeTimer = setTimeout(() => finishIntro(true), 7800);

    const fontsReady = document.fonts && document.fonts.ready ? Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 600))]) : Promise.resolve();

    fontsReady.then(() => {
      if (finished) return;

      gsap.set(glowEl, { opacity: 0, scale: 0.9 });
      gsap.set([logoEl, brandEl, taglineEl], { opacity: 0, y: 18 });
      gsap.set(scene1El, { opacity: 1 });
      gsap.set(scene3El, { opacity: 0, y: 20 });
      if (progressEl) gsap.set(progressEl, { scaleX: 0 });

      masterTl = gsap.timeline({
        onComplete: () => finishIntro(false),
      });

      // Continuous progress line across ~5.6s desktop / ~4.0s mobile
      if (progressEl) {
        masterTl.to(progressEl, { scaleX: 1, duration: 5.5 * totalDurationScale, ease: "none" }, 0);
      }

      // Scene 1: Dark atmospheric lighting, logo, name, tagline
      masterTl
        .to(glowEl, { opacity: 1, scale: 1, duration: 1.1, ease: "power2.out" }, 0)
        .to(embers, { opacity: 0.75, y: -14, duration: 1.2, stagger: 0.08, ease: "sine.out" }, 0.15)
        .to(logoEl, { opacity: 1, y: 0, duration: 0.65, ease: "expo.out" }, 0.15)
        .to(brandEl, { opacity: 1, y: 0, duration: 0.7, ease: "expo.out" }, 0.42)
        .to(taglineEl, { opacity: 1, y: 0, duration: 0.7, ease: "power2.out" }, 0.75);

      // Scene 2: Multiple food images emerge from varied directions with rotation & depth
      frames.forEach((frame, i) => {
        const rot = parseFloat(frame.dataset.rot || "0");
        const fx = parseFloat(frame.dataset.fx || "0");
        const fy = parseFloat(frame.dataset.fy || "0");
        masterTl.fromTo(
          frame,
          { opacity: 0, x: fx, y: fy, scale: 0.74, rotate: rot * 2.2 },
          { opacity: 0.94, x: 0, y: 0, scale: 1, rotate: rot, duration: 0.95, ease: "expo.out" },
          (1.25 + i * 0.12) * totalDurationScale
        );
      });

      // Scene 3: Transition center typography into Welcome + Identity + CTA
      const s3Start = 3.1 * totalDurationScale;
      masterTl
        .to(scene1El, { opacity: 0, y: -18, duration: 0.48, ease: "power2.in" }, s3Start)
        .to(frames, { opacity: 0.68, scale: 0.95, duration: 0.85, ease: "power2.out" }, s3Start)
        .add(() => {
          if (scene3El) scene3El.classList.add("is-interactive");
        }, s3Start + 0.25)
        .to(scene3El, { opacity: 1, y: 0, duration: 0.82, ease: "expo.out" }, s3Start + 0.25)
        .to({}, { duration: 1.35 * totalDurationScale });
    });
  }

  /* ------------------------------------------------------------------------
     Boot
     ------------------------------------------------------------------------ */
  document.addEventListener("DOMContentLoaded", () => {
    applyRestaurantTheme();

    let lenis = null;
    if (!prefersReducedMotion && typeof window.Lenis !== "undefined") {
      lenis = new Lenis({
        duration: 1.1,
        easing: (t) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
        smoothWheel: true,
        prevent: (node) => Boolean(node?.closest?.("[data-lenis-prevent]")),
      });

      if (hasGSAP) {
        lenis.on("scroll", ScrollTrigger.update);
        gsap.ticker.add((time) => lenis.raf(time * 1000));
        gsap.ticker.lagSmoothing(0);
      } else {
        const raf = (time) => {
          lenis.raf(time);
          requestAnimationFrame(raf);
        };
        requestAnimationFrame(raf);
      }
    }

    initRollLinks();
    initCursor();
    initNav(lenis);
    const cartCtrl = createCartController(lenis);
    const flowCtrl = createCheckoutAndReviewFlow(lenis, cartCtrl);
    const { openDishById, refreshOpenDish } = createDishDrawer(lenis, cartCtrl);
    const heroCtrl = initHero(openDishById);
    const revealHero = heroCtrl.playIntro;
    initMarquee();
    const menuCtrl = initMenu(openDishById, lenis, cartCtrl);

    try {
      initShowcase(openDishById, menuCtrl?.filterByCategory);
    } catch (err) {
      console.error("Showcase init error:", err);
    }

    initStorySection();
    initHeadlineReveals();
    initReviews();
    initRestaurantInfoAndFooter();
    initViewportVideos();
    window.DishCheckAddToOrder = (dishId, qty = 1) => {
      const d = getDishById(dishId);
      if (d && d.available) {
        cartCtrl.addItem(d, qty);
        return true;
      }
      return false;
    };
    if (window.DishCheckAI) {
      window.DishCheckAI.mount(RESTAURANT);
    }

    async function syncFromBackend() {
      if (!window.DishCheckOrderService?.fetchRestaurantBootstrap) return;
      const live = await window.DishCheckOrderService.fetchRestaurantBootstrap(RESTAURANT.slug || RESTAURANT.id);
      if (!live) return;

      Object.assign(RESTAURANT, {
        name: live.name,
        namePrefix: live.namePrefix,
        nameEmphasis: live.nameEmphasis,
        tagline: live.tagline,
        cuisineType: live.cuisineType,
        atmosphere: live.atmosphere,
        story: live.story,
        promoBanner: live.promoBanner,
        orderingEnabled: live.orderingEnabled,
        paymentMode: live.paymentMode || RESTAURANT.paymentMode || "demo",
        taxRate: live.taxRate,
        packagingFee: live.packagingFee,
        supportsCod: live.supportsCod,
        isOpenOverride: live.isOpenOverride,
        googleReviewUrl: live.googleReviewUrl,
        address: live.address,
        phone: live.phone,
        phoneHref: live.phoneHref,
        hoursSummary: live.hoursSummary,
        hoursDetail: live.hoursDetail,
        hero: { ...(RESTAURANT.hero || {}), ...(live.hero || {}) },
        categories: live.categories || RESTAURANT.categories,
        dishes: live.dishes || RESTAURANT.dishes,
        reviewsSection: live.reviewsSection || RESTAURANT.reviewsSection,
      });

      normalizeRestaurantAssets(RESTAURANT);
      applyRestaurantTheme();
      if (live.paymentMode) {
        window.DishCheckOrderService?.setPaymentMode?.(live.paymentMode);
      }
      updateOpenStatus();
      const brandNameEl = document.getElementById("navBrandName");
      if (brandNameEl) {
        brandNameEl.innerHTML = `<span>${RESTAURANT.namePrefix}</span><em>${RESTAURANT.nameEmphasis}</em>`;
      }
      heroCtrl?.refreshHeroContent?.();
      menuCtrl?.refreshMenu?.();
      try {
        initShowcase(openDishById, menuCtrl?.filterByCategory);
      } catch (_) {}
      initReviews();
      initRestaurantInfoAndFooter();
      refreshOpenDish?.();
      if (hasGSAP) ScrollTrigger.refresh();
    }

    syncFromBackend().then(() => {
      if (window.DishCheckOrderService?.isBackendConfigured?.()) {
        if (typeof BroadcastChannel !== "undefined") {
          const ch = new BroadcastChannel("dishcheck_sync");
          ch.addEventListener("message", () => syncFromBackend());
        }
        document.addEventListener("visibilitychange", () => {
          if (!document.hidden) syncFromBackend();
        });
        setInterval(() => {
          if (!document.hidden) syncFromBackend();
        }, 15000);
      }
    });

    const replayBtn = document.getElementById("replayIntroBtn");
    if (replayBtn) {
      replayBtn.addEventListener("click", () => {
        window.scrollTo({ top: 0, behavior: "auto" });
        runCinematicIntro(lenis, revealHero, true);
      });
    }

    initSitePreloader(() => {
      runCinematicIntro(lenis, (immediate) => {
        revealHero(immediate);
        flowCtrl?.syncRouteFromLocation?.();
      }, false);
    }, lenis);

    window.addEventListener("load", () => {
      if (hasGSAP) ScrollTrigger.refresh();
    });
  });

  /* ------------------------------------------------------------------------
     00 · Initial Premium Cinematic Website Preloader
     ------------------------------------------------------------------------ */
  function initSitePreloader(onReady, lenis) {
    const preloaderEl = document.getElementById("sitePreloader");
    const statusEl = document.getElementById("preloaderStatusText");
    const titleEl = document.getElementById("preloaderBrandTitle");
    const foodImg = document.getElementById("preloaderFoodImg");

    if (window.__dcPreloaderFailsafe) {
      clearTimeout(window.__dcPreloaderFailsafe);
      window.__dcPreloaderFailsafe = null;
    }

    const isAdminRoute = window.location?.pathname?.startsWith("/admin");
    if (!preloaderEl || isAdminRoute || document.documentElement.getAttribute("data-skip-preloader") === "1") {
      if (preloaderEl) preloaderEl.classList.add("is-hidden");
      syncScrollLock(lenis);
      onReady?.();
      return;
    }

    if (titleEl && RESTAURANT?.name && RESTAURANT.slug !== "mr-biriyaniwala") {
      titleEl.textContent = RESTAURANT.name.toUpperCase();
    }

    // Never leave the loader blocking when restored from browser bfcache (Back/Forward)
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) {
        preloaderEl.classList.add("is-hidden");
        preloaderEl.classList.remove("is-leaving");
        syncScrollLock(lenis);
      }
    });

    syncScrollLock(lenis);

    const messages = [
      "Preparing your experience...",
      "Discovering the flavours...",
      "Bringing the menu to life...",
    ];
    let msgIdx = 0;
    let msgTimer = null;
    let finishTimer = null;
    let done = false;

    function swapStatusMessage(nextText) {
      if (!statusEl) return;
      statusEl.classList.add("is-swapping");
      setTimeout(() => {
        if (done) return;
        statusEl.textContent = nextText;
        statusEl.classList.remove("is-swapping");
      }, 160);
    }

    if (!prefersReducedMotion && statusEl) {
      msgTimer = setInterval(() => {
        if (msgIdx + 1 < messages.length) {
          msgIdx += 1;
          swapStatusMessage(messages[msgIdx]);
        }
      }, 780);
    }

    function waitForEssentialImage(src, capMs = 2200) {
      return new Promise((resolve) => {
        if (!src || typeof Image === "undefined") {
          resolve();
          return;
        }
        let settled = false;
        const finish = () => {
          if (settled) return;
          settled = true;
          resolve();
        };
        const t = setTimeout(finish, capMs);
        const probe = new Image();
        probe.onload = () => {
          clearTimeout(t);
          finish();
        };
        probe.onerror = () => {
          clearTimeout(t);
          finish();
        };
        probe.src = src;
        if (probe.complete) {
          clearTimeout(t);
          finish();
        }
      });
    }

    const heroLeadImg = RESTAURANT?.dishes?.[0]?.image || "public/images/dishes/biryani/chicken-dum-biryani.webp";
    const biryaniPreloadSrc = foodImg?.getAttribute("src") || "public/images/dishes/biryani/chicken-dum-biryani.webp";

    const assetsReady = Promise.all([
      waitForEssentialImage(biryaniPreloadSrc, 2200),
      heroLeadImg !== biryaniPreloadSrc ? waitForEssentialImage(heroLeadImg, 2200) : Promise.resolve(),
      document.fonts && document.fonts.ready
        ? Promise.race([document.fonts.ready, new Promise((r) => setTimeout(r, 900))])
        : Promise.resolve(),
    ]);

    const minShowMs = prefersReducedMotion ? 450 : 2450;
    const minWindow = new Promise((r) => setTimeout(r, minShowMs));

    function dismissPreloader() {
      if (done) return;
      done = true;
      clearInterval(msgTimer);
      clearTimeout(finishTimer);

      preloaderEl.classList.add("is-leaving");
      // Trigger stage reveal slightly before full fade completion to avoid blank gap
      onReady?.();

      setTimeout(() => {
        preloaderEl.classList.add("is-hidden");
        preloaderEl.classList.remove("is-leaving");
        syncScrollLock(lenis);
        if (window.location.hash) {
          const target = document.querySelector(window.location.hash);
          if (target && !document.querySelector("#cinematicIntro:not(.is-done)")) {
            target.scrollIntoView({ behavior: prefersReducedMotion ? "auto" : "smooth" });
          }
        }
      }, prefersReducedMotion ? 160 : 660);
    }

    // Hard failsafe so broken assets or slow CDNs never block access indefinitely
    finishTimer = setTimeout(dismissPreloader, 3800);

    Promise.all([assetsReady, minWindow]).then(dismissPreloader);
  }
})();
