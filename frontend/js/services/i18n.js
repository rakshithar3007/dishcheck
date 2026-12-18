/* ==========================================================================
   DishCheck Internationalization (i18n) Service
   Supports English (en), Kannada (kn), Hindi (hi), and Marathi (mr)
   ========================================================================== */
(function (global) {
  "use strict";

  const SUPPORTED = ["en", "kn", "hi", "mr"];
  const STORAGE_KEY = "dishcheck_lang";
  const VOICE_LOCALE_MAP = {
    en: "en-IN",
    kn: "kn-IN",
    hi: "hi-IN",
    mr: "mr-IN",
  };

  const cache = {};
  let currentLang = "en";

  function normalizeLang(code) {
    const clean = String(code || "en").trim().toLowerCase().slice(0, 2);
    return SUPPORTED.includes(clean) ? clean : "en";
  }

  function detectInitialLang() {
    try {
      const saved = global.localStorage?.getItem(STORAGE_KEY);
      if (saved && SUPPORTED.includes(saved)) return saved;
    } catch (_) {}
    const navLang = normalizeLang(global.navigator?.language || "en");
    return SUPPORTED.includes(navLang) ? navLang : "en";
  }

  async function loadLocale(lang) {
    const code = normalizeLang(lang);
    if (cache[code]) return cache[code];
    try {
      const res = await fetch(`/locales/${code}/common.json`, { cache: "no-store" });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      cache[code] = data;
      return data;
    } catch (_) {
      return cache.en || {};
    }
  }

  function lookup(dict, key) {
    return String(key || "")
      .split(".")
      .reduce((acc, part) => (acc && acc[part] !== undefined ? acc[part] : undefined), dict);
  }

  function applyTranslations(dict) {
    if (!dict || typeof dict !== "object") return;
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      const val = lookup(dict, el.getAttribute("data-i18n"));
      if (typeof val === "string") el.textContent = val;
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => {
      const val = lookup(dict, el.getAttribute("data-i18n-placeholder"));
      if (typeof val === "string") el.setAttribute("placeholder", val);
    });
  }

  async function setLanguage(lang, { persist = true } = {}) {
    const code = normalizeLang(lang);
    currentLang = code;
    document.documentElement.setAttribute("lang", code);
    if (persist) {
      try {
        global.localStorage?.setItem(STORAGE_KEY, code);
      } catch (_) {}
    }
    document.querySelectorAll("[data-dc-lang-select], #langSelect").forEach((sel) => {
      if (sel.value !== code) sel.value = code;
    });

    const dict = await loadLocale(code);
    applyTranslations(dict);

    // Sync waiter label if mounted
    const waiterLbl = document.querySelector(".dc-waiter-label");
    const askLabel = lookup(dict, "nav.askWaiter");
    if (waiterLbl && typeof askLabel === "string") waiterLbl.textContent = askLabel;

    global.dispatchEvent(new CustomEvent("dishcheck:language-changed", { detail: { language: code, dict } }));

    // Sync language to active backend dining session if available
    if (global.DishCheckAIService?.syncSessionState) {
      global.DishCheckAIService.syncSessionState({ language: code });
    }
    return code;
  }

  function t(key, fallback = "") {
    const dict = cache[currentLang] || cache.en || {};
    const val = lookup(dict, key);
    return typeof val === "string" ? val : fallback || key;
  }

  function init() {
    currentLang = detectInitialLang();
    loadLocale("en");
    document.addEventListener("change", (e) => {
      const target = e.target;
      if (target && (target.id === "langSelect" || target.hasAttribute("data-dc-lang-select"))) {
        setLanguage(target.value, { persist: true });
      }
    });
    setLanguage(currentLang, { persist: false });
    global.addEventListener("load", () => {
      setLanguage(currentLang, { persist: false });
    });
  }

  global.DishCheckI18n = {
    SUPPORTED,
    getLanguage: () => currentLang,
    getVoiceLocale: (lang) => VOICE_LOCALE_MAP[normalizeLang(lang || currentLang)] || "en-IN",
    setLanguage,
    t,
    applyTranslations,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})(window);
