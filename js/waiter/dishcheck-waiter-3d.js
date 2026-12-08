/* ==========================================================================
   DishCheck 3D Waiter — Persistent Section-Aware Companion
   Single fixed Three.js character accompanying visitors across Hero, Showcase,
   About Us, Menu, Reviews, and Contact without blocking forms or cards.
   ========================================================================== */
(function (global) {
  "use strict";

  const SECTION_POSITIONS = {
    hero: { x: 0, y: -10, pose: "GREETING" },
    showcase: { x: -12, y: -6, pose: "POINTING" },
    about: { x: -6, y: -8, pose: "GREETING" },
    menu: { x: 0, y: -12, pose: "SERVING" },
    reviews: { x: -10, y: -6, pose: "GREETING" },
    contact: { x: -4, y: -8, pose: "IDLE" },
  };

  function mountWaiter3D() {
    if (global.location?.pathname?.startsWith("/admin")) return;
    if (document.getElementById("dcWaiterRoot")) return;
    if (!global.THREE || !global.WaiterScene || !global.WaiterAnimations) return;

    const prefersReducedMotion =
      Boolean(global.matchMedia && global.matchMedia("(prefers-reduced-motion: reduce)").matches);

    // Mount ONE persistent fixed container on document.body inside the reserved right rail
    const root = document.createElement("div");
    root.className = "dc-waiter-root";
    root.id = "dcWaiterRoot";
    root.setAttribute("data-lenis-prevent", "");

    const stage = document.createElement("button");
    stage.type = "button";
    stage.className = "dc-waiter-stage";
    stage.id = "dcWaiterStage";
    stage.setAttribute("aria-label", "Open DishCheck AI Waiter assistant");
    stage.title = "Ask Waiter";

    const canvas = document.createElement("canvas");
    canvas.className = "dc-waiter-canvas";
    canvas.id = "dcWaiterCanvas";
    stage.appendChild(canvas);

    const badge = document.createElement("span");
    badge.className = "dc-waiter-label";
    badge.textContent = "Ask Waiter";
    stage.appendChild(badge);

    const greetingCtrl = global.WaiterGreeting.createGreetingBubble(() => {
      openAssistant();
    });

    root.appendChild(greetingCtrl.element);
    root.appendChild(stage);
    document.body.appendChild(root);

    const refs = { root, stage, canvas };
    let sceneCtrl = null;
    let integrationCtrl = null;
    let sectionObserver = null;
    let modalObserver = null;
    let activeSectionId = "hero";
    let currentWalkX = 0;
    let walkArriveTimer = 0;
    let poseResetTimer = 0;

    const voiceCtrl = global.WaiterInteraction.createVoiceController({
      onSpeakStart: () => {
        if (sceneCtrl) sceneCtrl.setState("SPEAKING");
      },
      onSyllable: (strength) => {
        if (sceneCtrl) sceneCtrl.pulseSpeechSyllable(strength);
      },
      onSpeakEnd: () => {
        if (sceneCtrl && sceneCtrl.getState() === "SPEAKING") {
          sceneCtrl.setState("IDLE");
        }
      },
    });

    function applySectionOffset(cfg) {
      root.style.setProperty("--dc-walk-x", `${cfg.x}px`);
      root.style.setProperty("--dc-walk-y", `${cfg.y}px`);
      currentWalkX = cfg.x;
    }

    function dockIntoChat() {
      clearTimeout(walkArriveTimer);
      clearTimeout(poseResetTimer);
      root.style.setProperty("--dc-walk-x", "0px");
      root.style.setProperty("--dc-walk-y", "0px");
      if (sceneCtrl) sceneCtrl.setBaseYaw(0);
      root.classList.add("is-panel-open");
      if (sceneCtrl) {
        requestAnimationFrame(() => sceneCtrl.resize());
      }
    }

    function returnToCurrentSection() {
      root.classList.remove("is-panel-open");
      const cfg = SECTION_POSITIONS[activeSectionId] || SECTION_POSITIONS.hero;
      applySectionOffset(cfg);
      if (sceneCtrl) {
        sceneCtrl.setBaseYaw(0);
        sceneCtrl.setState("IDLE");
        requestAnimationFrame(() => sceneCtrl.resize());
      }
    }

    function onAiStateSync(e) {
      const status = e?.detail?.status;
      if (status === "open") {
        dockIntoChat();
      } else if (status === "closed") {
        returnToCurrentSection();
      }
    }
    global.addEventListener("dishcheck:ai-state", onAiStateSync);

    function onDishSelected() {
      if (!sceneCtrl || root.classList.contains("is-panel-open") || root.classList.contains("is-yielded")) return;
      clearTimeout(poseResetTimer);
      sceneCtrl.setState("SERVING");
      poseResetTimer = setTimeout(() => {
        if (sceneCtrl && !root.classList.contains("is-panel-open")) {
          sceneCtrl.setState("IDLE");
        }
      }, 1800);
    }
    global.addEventListener("dishcheck:dish-selected", onDishSelected);

    function openAssistant() {
      greetingCtrl.dismiss();
      const panel = document.getElementById("dcChatPanel");
      const isCurrentlyOpen = panel && !panel.hidden && panel.classList.contains("is-open");
      if (isCurrentlyOpen && global.DishCheckAI) {
        global.DishCheckAI.closePanel();
      } else if (global.DishCheckAI) {
        global.DishCheckAI.openPanel();
      }
    }

    stage.addEventListener("click", openAssistant);

    function walkToSection(sectionId) {
      if (!sceneCtrl || !SECTION_POSITIONS[sectionId]) return;
      if (sectionId === activeSectionId) return;
      activeSectionId = sectionId;

      if (root.classList.contains("is-panel-open") || root.classList.contains("is-yielded")) return;
      const cfg = SECTION_POSITIONS[sectionId];

      if (prefersReducedMotion || global.innerWidth < 960) {
        applySectionOffset({ x: 0, y: 0 });
        return;
      }

      clearTimeout(walkArriveTimer);
      clearTimeout(poseResetTimer);

      const delta = cfg.x - currentWalkX;
      sceneCtrl.setBaseYaw(delta < 0 ? -0.45 : delta > 0 ? 0.45 : -0.25);
      sceneCtrl.setState("WALKING");
      applySectionOffset(cfg);

      walkArriveTimer = setTimeout(() => {
        if (!sceneCtrl || root.classList.contains("is-panel-open")) return;
        sceneCtrl.setBaseYaw(0);
        sceneCtrl.setState(cfg.pose || "IDLE");
        if (cfg.pose && cfg.pose !== "IDLE") {
          poseResetTimer = setTimeout(() => {
            if (sceneCtrl && !root.classList.contains("is-panel-open")) {
              sceneCtrl.setState("IDLE");
            }
          }, 1800);
        }
      }, 1250);
    }

    function initSectionObserver() {
      if (typeof IntersectionObserver === "undefined") return;
      sectionObserver = new IntersectionObserver(
        (entries) => {
          let best = null;
          entries.forEach((entry) => {
            if (entry.isIntersecting && (!best || entry.intersectionRatio > best.intersectionRatio)) {
              best = entry;
            }
          });
          if (best && best.target && best.target.id) {
            walkToSection(best.target.id);
          }
        },
        { threshold: [0.28, 0.5] }
      );

      Object.keys(SECTION_POSITIONS).forEach((id) => {
        const el = document.getElementById(id);
        if (el) sectionObserver.observe(el);
      });
    }

    function syncCriticalFormYield() {
      const paymentModal = document.getElementById("paymentModal");
      const cartDrawer = document.getElementById("cartDrawer");
      const reviewSection = document.getElementById("reviewFlowSection");
      const dishDrawer = document.getElementById("dishDrawer");
      const paymentOpen = Boolean(paymentModal && paymentModal.getAttribute("aria-hidden") === "false");
      const cartOpen = Boolean(cartDrawer && cartDrawer.getAttribute("aria-hidden") === "false");
      const reviewOpen = Boolean(reviewSection && !reviewSection.hidden);
      const dishOpen = Boolean(dishDrawer && dishDrawer.classList.contains("is-open"));
      const shouldYield = paymentOpen || cartOpen || reviewOpen;
      root.classList.toggle("is-yielded", shouldYield);
      root.classList.toggle("is-drawer-open", dishOpen && !shouldYield);
      if (sceneCtrl) {
        requestAnimationFrame(() => sceneCtrl.resize());
      }
    }

    function initModalYieldObserver() {
      if (typeof MutationObserver === "undefined") return;
      modalObserver = new MutationObserver(syncCriticalFormYield);
      ["paymentModal", "cartDrawer", "reviewFlowSection", "dishDrawer"].forEach((id) => {
        const el = document.getElementById(id);
        if (el) {
          modalObserver.observe(el, { attributes: true, attributeFilter: ["aria-hidden", "hidden", "class"] });
        }
      });
      syncCriticalFormYield();
    }

    function playInitialEntrance() {
      if (!sceneCtrl) return;
      if (prefersReducedMotion || global.innerWidth < 720) {
        sceneCtrl.setBaseYaw(0);
        sceneCtrl.setState("GREETING");
        greetingCtrl.show();
        poseResetTimer = setTimeout(() => {
          if (sceneCtrl && !root.classList.contains("is-panel-open")) {
            sceneCtrl.setState("IDLE");
          }
        }, 2000);
        return;
      }

      root.style.setProperty("--dc-walk-x", "48px");
      void root.offsetWidth;
      sceneCtrl.setBaseYaw(-0.42);
      sceneCtrl.setState("WALKING");

      requestAnimationFrame(() => {
        applySectionOffset(SECTION_POSITIONS.hero);
      });

      walkArriveTimer = setTimeout(() => {
        if (!sceneCtrl || root.classList.contains("is-panel-open")) return;
        sceneCtrl.setBaseYaw(0);
        sceneCtrl.setState("GREETING");
        greetingCtrl.show();
        poseResetTimer = setTimeout(() => {
          if (sceneCtrl && !root.classList.contains("is-panel-open")) {
            sceneCtrl.setState("IDLE");
          }
        }, 2000);
      }, 1250);
    }

    function startAfterIntro() {
      if (sceneCtrl) return;
      sceneCtrl = global.WaiterScene.createWaiterScene(canvas, {
        initialState: "IDLE",
        onReady: () => {
          document.body.classList.add("dc-waiter-active");
          root.classList.add("is-ready");
          initSectionObserver();
          initModalYieldObserver();
          playInitialEntrance();
        },
        onError: (err) => {
          console.error("DishCheck 3D Waiter failed to load:", err);
        },
      });

      if (sceneCtrl) {
        sceneCtrl.loadModel();
        integrationCtrl = global.WaiterChatIntegration.attachIntegration({
          sceneCtrl,
          greetingCtrl,
          voiceCtrl,
          refs,
        });
      }
    }

    function isIntroComplete() {
      const preloader = document.getElementById("sitePreloader");
      const cinematic = document.getElementById("cinematicIntro");
      const preDone = !preloader || preloader.classList.contains("is-hidden") || preloader.classList.contains("is-leaving");
      const cineDone = !cinematic || cinematic.classList.contains("is-done");
      return preDone && cineDone;
    }

    if (isIntroComplete()) {
      setTimeout(startAfterIntro, 250);
    } else {
      const preloader = document.getElementById("sitePreloader");
      const cinematic = document.getElementById("cinematicIntro");
      const checkAndStart = () => {
        if (isIntroComplete()) {
          obs.disconnect();
          setTimeout(startAfterIntro, 250);
        }
      };
      const obs = new MutationObserver(checkAndStart);
      if (preloader) obs.observe(preloader, { attributes: true, attributeFilter: ["class"] });
      if (cinematic) obs.observe(cinematic, { attributes: true, attributeFilter: ["class"] });
    }

    function destroy() {
      clearTimeout(walkArriveTimer);
      clearTimeout(poseResetTimer);
      global.removeEventListener("dishcheck:ai-state", onAiStateSync);
      global.removeEventListener("dishcheck:dish-selected", onDishSelected);
      if (sectionObserver) sectionObserver.disconnect();
      if (modalObserver) modalObserver.disconnect();
      stage.removeEventListener("click", openAssistant);
      if (integrationCtrl) integrationCtrl.destroy();
      if (voiceCtrl) voiceCtrl.destroy();
      if (greetingCtrl) greetingCtrl.destroy();
      if (sceneCtrl) sceneCtrl.dispose();
      document.body.classList.remove("dc-waiter-active");
      root.remove();
    }

    global.DishCheckWaiter3D = {
      openAssistant,
      walkToSection,
      getActiveSection: () => activeSectionId,
      setState: (s) => sceneCtrl && sceneCtrl.setState(s),
      setExpression: (e) => sceneCtrl && sceneCtrl.setExpression(e),
      getAvailableClips: () => (sceneCtrl ? sceneCtrl.getAvailableClips() : []),
      getState: () => (sceneCtrl ? sceneCtrl.getState() : "IDLE"),
      destroy,
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => setTimeout(mountWaiter3D, 120));
  } else {
    setTimeout(mountWaiter3D, 120);
  }
})(window);
