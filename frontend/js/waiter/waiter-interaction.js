/* ==========================================================================
   DishCheck 3D Waiter — Natural Voice Interaction (STT + TTS + Lip-Sync)
   Text interaction always works even when Web Speech API is unavailable.
   ========================================================================== */
(function (global) {
  "use strict";

  function createVoiceController(callbacks = {}) {
    const SpeechRec = global.SpeechRecognition || global.webkitSpeechRecognition || null;
    const hasTTS = Boolean(global.speechSynthesis && typeof global.SpeechSynthesisUtterance === "function");

    let voiceEnabled = false;
    let isListening = false;
    let recognition = null;
    let syllableTimer = 0;

    function stopSpeech() {
      clearInterval(syllableTimer);
      if (hasTTS) {
        try {
          global.speechSynthesis.cancel();
        } catch (_) {}
      }
      if (typeof callbacks.onSpeakEnd === "function") {
        callbacks.onSpeakEnd();
      }
    }

    function speak(text) {
      if (!voiceEnabled || !hasTTS || !text) return false;
      stopSpeech();

      const clean = String(text)
        .replace(/\n+/g, ". ")
        .replace(/\s+/g, " ")
        .trim()
        .slice(0, 650);
      if (!clean) return false;

      const utter = new global.SpeechSynthesisUtterance(clean);
      utter.lang = global.DishCheckI18n?.getVoiceLocale?.() || "en-IN";
      utter.rate = 1.0;
      utter.pitch = 0.96;

      utter.onstart = () => {
        if (typeof callbacks.onSpeakStart === "function") callbacks.onSpeakStart();
        clearInterval(syllableTimer);
        syllableTimer = setInterval(() => {
          if (typeof callbacks.onSyllable === "function") {
            callbacks.onSyllable(0.55 + Math.random() * 0.4);
          }
        }, 125);
      };

      utter.onboundary = () => {
        if (typeof callbacks.onSyllable === "function") {
          callbacks.onSyllable(0.95);
        }
      };

      const finish = () => {
        clearInterval(syllableTimer);
        if (typeof callbacks.onSpeakEnd === "function") callbacks.onSpeakEnd();
      };
      utter.onend = finish;
      utter.onerror = finish;

      try {
        global.speechSynthesis.speak(utter);
        return true;
      } catch (_) {
        finish();
        return false;
      }
    }

    function toggleVoiceOutput(nextVal) {
      voiceEnabled = typeof nextVal === "boolean" ? nextVal : !voiceEnabled;
      if (!voiceEnabled) stopSpeech();
      return voiceEnabled;
    }

    function startListening(onTranscript, onStateChange) {
      if (!SpeechRec) return false;
      if (isListening && recognition) {
        try {
          recognition.stop();
        } catch (_) {}
        return false;
      }

      recognition = new SpeechRec();
      recognition.lang = global.DishCheckI18n?.getVoiceLocale?.() || "en-IN";
      recognition.interimResults = false;
      recognition.maxAlternatives = 1;

      recognition.onstart = () => {
        isListening = true;
        if (typeof onStateChange === "function") onStateChange(true);
      };

      recognition.onresult = (event) => {
        const transcript = event?.results?.[0]?.[0]?.transcript?.trim() || "";
        if (transcript && typeof onTranscript === "function") {
          onTranscript(transcript);
        }
      };

      const done = () => {
        isListening = false;
        if (typeof onStateChange === "function") onStateChange(false);
      };
      recognition.onend = done;
      recognition.onerror = done;

      try {
        recognition.start();
        return true;
      } catch (_) {
        done();
        return false;
      }
    }

    function destroy() {
      stopSpeech();
      if (recognition && isListening) {
        try {
          recognition.abort();
        } catch (_) {}
      }
    }

    return {
      isSTTSupported: Boolean(SpeechRec),
      isTTSSupported: hasTTS,
      isVoiceEnabled: () => voiceEnabled,
      isListening: () => isListening,
      toggleVoiceOutput,
      speak,
      stopSpeech,
      startListening,
      destroy,
    };
  }

  global.WaiterInteraction = {
    createVoiceController,
  };
})(window);
