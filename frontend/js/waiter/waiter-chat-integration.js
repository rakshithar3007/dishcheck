/* ==========================================================================
   DishCheck 3D Waiter — Bridge to Existing DishCheckAI & RAG Pipeline
   ========================================================================== */
(function (global) {
  "use strict";

  function attachIntegration({ sceneCtrl, greetingCtrl, voiceCtrl, refs }) {
    let speakIdleTimer = 0;

    function setWaiterState(stateName) {
      if (sceneCtrl) sceneCtrl.setState(stateName);
    }

    function onAssistantStatusEvent(e) {
      const detail = e?.detail || {};
      const status = detail.status;
      clearTimeout(speakIdleTimer);

      if (status === "listening") {
        setWaiterState("LISTENING");
      } else if (status === "thinking") {
        voiceCtrl.stopSpeech();
        setWaiterState("THINKING");
      } else if (status === "speaking") {
        const ans = detail.answer || "";
        const nextAnim = ans.length > 140 ? "EXPLAINING" : "SPEAKING";
        setWaiterState(nextAnim);
        if (detail.fromTTS) return;
        const spokeWithTTS = voiceCtrl.speak(ans);
        if (!spokeWithTTS) {
          speakIdleTimer = setTimeout(() => {
            if (sceneCtrl && (sceneCtrl.getState() === "SPEAKING" || sceneCtrl.getState() === "EXPLAINING")) {
              setWaiterState("IDLE");
            }
          }, 3000);
        }
      } else if (status === "goodbye") {
        voiceCtrl.stopSpeech();
        setWaiterState("GOODBYE");
      } else if (status === "open") {
        greetingCtrl.dismiss();
        if (refs.root) refs.root.classList.add("is-panel-open");
        setWaiterState("LISTENING");
      } else if (status === "closed") {
        voiceCtrl.stopSpeech();
        if (refs.root) refs.root.classList.remove("is-panel-open");
        setWaiterState("GOODBYE");
      } else {
        setWaiterState("IDLE");
      }
    }

    global.addEventListener("dishcheck:ai-state", onAssistantStatusEvent);

    // Wire optional voice controls inside the existing DishCheck AI panel header/composer
    function injectVoiceControlsIntoPanel() {
      const panel = document.getElementById("dcChatPanel");
      if (!panel || panel.dataset.waiterVoiceBound === "1") return;
      panel.dataset.waiterVoiceBound = "1";

      const controls = panel.querySelector(".dc-panel__controls");
      if (controls && voiceCtrl.isTTSSupported && !panel.querySelector("#dcMuteBtn")) {
        const voiceBtn = document.createElement("button");
        voiceBtn.type = "button";
        voiceBtn.className = "dc-icon-btn dc-waiter-voice-btn";
        voiceBtn.id = "dcWaiterVoiceToggle";
        voiceBtn.setAttribute("aria-label", "Enable waiter voice responses");
        voiceBtn.setAttribute("aria-pressed", "false");
        voiceBtn.title = "Toggle Waiter Voice";
        voiceBtn.innerHTML = `<span aria-hidden="true">🔇</span>`;
        voiceBtn.addEventListener("click", () => {
          const enabled = voiceCtrl.toggleVoiceOutput();
          voiceBtn.setAttribute("aria-pressed", enabled ? "true" : "false");
          voiceBtn.setAttribute("aria-label", enabled ? "Mute waiter voice responses" : "Enable waiter voice responses");
          voiceBtn.innerHTML = `<span aria-hidden="true">${enabled ? "🔊" : "🔇"}</span>`;
        });
        controls.insertBefore(voiceBtn, controls.firstChild);
      }

      const composerRow = panel.querySelector(".dc-composer__row");
      const input = panel.querySelector("#dcComposerInput");
      const form = panel.querySelector("#dcComposerInput")?.closest("form");
      if (composerRow && input && voiceCtrl.isSTTSupported && !panel.querySelector("#dcVoiceMicBtn")) {
        const micBtn = document.createElement("button");
        micBtn.type = "button";
        micBtn.className = "dc-waiter-mic-btn";
        micBtn.id = "dcWaiterMicBtn";
        micBtn.setAttribute("aria-label", "Speak your question");
        micBtn.title = "Speak your question";
        micBtn.innerHTML = `<span aria-hidden="true">🎙</span>`;
        micBtn.addEventListener("click", () => {
          voiceCtrl.startListening(
            (transcript) => {
              input.value = transcript;
              if (form) {
                form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
              }
            },
            (active) => {
              micBtn.classList.toggle("is-listening", active);
              setWaiterState(active ? "LISTENING" : "IDLE");
            }
          );
        });
        const sendBtn = composerRow.querySelector("#dcSendBtn");
        if (sendBtn) composerRow.insertBefore(micBtn, sendBtn);
        else composerRow.appendChild(micBtn);
      }

      if (input) {
        input.addEventListener("focus", () => {
          if (sceneCtrl && sceneCtrl.getState() === "IDLE") {
            setWaiterState("LISTENING");
          }
        });
      }
    }

    injectVoiceControlsIntoPanel();

    function destroy() {
      clearTimeout(speakIdleTimer);
      global.removeEventListener("dishcheck:ai-state", onAssistantStatusEvent);
    }

    return {
      injectVoiceControlsIntoPanel,
      destroy,
    };
  }

  global.WaiterChatIntegration = {
    attachIntegration,
  };
})(window);
