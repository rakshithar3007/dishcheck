/* ==========================================================================
   DishCheck 3D Waiter — Animation Controller
   Supports DishCheck_Waiter.fbx (Idle/Walk/Run AnimationMixer clips + 34 BlendShapes
   + additive skeletal bone poses for Greeting/Listening/Thinking/Speaking/Explaining/Pointing/Goodbye)
   ========================================================================== */
(function (global) {
  "use strict";

  const STATES = {
    ENTERING: "ENTERING",
    NAMASKAR: "NAMASKAR",
    GREETING: "GREETING",
    WALKING: "WALKING",
    SERVING: "SERVING",
    IDLE: "IDLE",
    LISTENING: "LISTENING",
    THINKING: "THINKING",
    SPEAKING: "SPEAKING",
    EXPLAINING: "EXPLAINING",
    POINTING: "POINTING",
    GOODBYE: "GOODBYE",
  };

  const EXPRESSIONS = {
    friendly: { mouthSmile: 0.45, browInnerUp: 0.1, browDownLeft: 0, browDownRight: 0 },
    happy: { mouthSmile: 0.9, browInnerUp: 0.25, browDownLeft: 0, browDownRight: 0 },
    excited: { mouthSmile: 1.0, browInnerUp: 0.55, browOuterUpLeft: 0.4, browOuterUpRight: 0.4 },
    thinking: { mouthSmile: 0.05, browInnerUp: 0.5, browDownLeft: 0.35, browDownRight: 0.15 },
    surprised: { mouthSmile: 0.0, browInnerUp: 0.85, eyeWideLeft: 0.5, eyeWideRight: 0.5 },
    winking: { mouthSmile: 0.75, eyeBlinkLeft: 1.0 },
    talking: { mouthSmile: 0.35, browInnerUp: 0.15 },
  };

  function createAnimator(rootObject, animationsList) {
    const THREE = global.THREE;
    const bones = {};
    const morphTargets = [];

    rootObject.traverse((obj) => {
      if (obj && obj.name && !bones[obj.name]) {
        bones[obj.name] = obj;
      }
      if (obj && obj.isMesh && obj.morphTargetDictionary && obj.morphTargetInfluences) {
        morphTargets.push(obj);
      }
    });

    function getBone(candidates) {
      for (let i = 0; i < candidates.length; i++) {
        if (bones[candidates[i]]) return bones[candidates[i]];
      }
      return null;
    }

    const rig = {
      hips: getBone(["Hips"]),
      spine: getBone(["Spine1", "Spine"]),
      head: getBone(["Head"]),
      jaw: getBone(["Jaw"]),
      eyelids: getBone(["Eyelids"]),
      leftArm: getBone(["LeftArm", "LeftUpperArm"]),
      leftForeArm: getBone(["LeftForeArm", "LeftForearm"]),
      rightArm: getBone(["RightArm", "RightUpperArm"]),
      rightForeArm: getBone(["RightForeArm", "RightForearm"]),
    };

    const restPos = {};
    Object.keys(bones).forEach((name) => {
      restPos[name] = bones[name].position.clone();
    });

    // THREE.AnimationMixer for native clips (DishCheck_Waiter.fbx has Idle, Walk, Run)
    let mixer = null;
    const actions = {};
    let activeAction = null;

    if (THREE && Array.isArray(animationsList) && animationsList.length > 0) {
      mixer = new THREE.AnimationMixer(rootObject);
      animationsList.forEach((clip) => {
        const rawName = (clip.name || "").split("|").pop().trim().toUpperCase();
        if (rawName) {
          actions[rawName] = mixer.clipAction(clip);
        }
      });
      if (actions.IDLE) {
        activeAction = actions.IDLE;
        activeAction.play();
      }
    }

    let currentState = STATES.IDLE;
    let currentExpression = "friendly";
    let stateTime = 0;
    let totalTime = 0;
    let speechLevel = 0;
    let speechTarget = 0;
    let blinkTimer = 2.6;
    let blinkAmount = 0;

    // Smooth additive pose offsets layered over base Idle clip
    const poseOffset = {
      headX: 0, headY: 0, headZ: 0,
      spineY: 0, spineX: 0,
      rArmX: 0, rArmY: 0, rArmZ: 0,
      rForeX: 0, rForeZ: 0,
      lArmX: 0, lArmY: 0, lArmZ: 0,
      lForeX: 0, lForeZ: 0,
    };

    const prefersReducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function setMorph(names, value) {
      for (let i = 0; i < morphTargets.length; i++) {
        const mesh = morphTargets[i];
        for (let j = 0; j < names.length; j++) {
          const idx = mesh.morphTargetDictionary[names[j]];
          if (idx !== undefined) {
            mesh.morphTargetInfluences[idx] = Math.max(0, Math.min(1, value));
          }
        }
      }
    }

    function setExpression(exprName) {
      if (EXPRESSIONS[exprName]) {
        currentExpression = exprName;
      }
    }

    function setState(nextState) {
      if (!STATES[nextState]) return;
      if (currentState !== nextState) {
        currentState = nextState;
        stateTime = 0;

        if (nextState === STATES.GREETING || nextState === STATES.NAMASKAR) currentExpression = "happy";
        else if (nextState === STATES.THINKING) currentExpression = "thinking";
        else if (nextState === STATES.SPEAKING || nextState === STATES.EXPLAINING) currentExpression = "talking";
        else if (nextState === STATES.POINTING || nextState === STATES.SERVING) currentExpression = "excited";
        else currentExpression = "friendly";

        // Map WALKING -> native FBX "WALK" clip; other states -> native "IDLE" base + additive pose
        const desiredClip = nextState === STATES.WALKING ? "WALK" : nextState;
        const clipKey = actions[desiredClip] ? desiredClip : (actions.IDLE ? "IDLE" : null);
        if (mixer && clipKey && actions[clipKey] !== activeAction) {
          actions[clipKey].reset().play();
          if (activeAction) {
            activeAction.crossFadeTo(actions[clipKey], 0.35, true);
          }
          activeAction = actions[clipKey];
        }
      }
    }

    function pulseSpeechSyllable(strength) {
      speechTarget = Math.max(speechTarget, Math.min(1, strength || 0.85));
    }

    function update(dt) {
      const step = Math.min(dt || 0.016, 0.05);
      stateTime += step;
      totalTime += step;

      if (mixer) {
        mixer.update(step);
      }

      // Natural periodic blinking via FBX BlendShapes + fallback bone
      blinkTimer -= step;
      if (blinkTimer <= 0) {
        blinkAmount = 1;
        blinkTimer = 2.6 + Math.random() * 2.5;
      }
      blinkAmount = Math.max(0, blinkAmount - step * 8.5);
      const blinkCurve = blinkAmount > 0.5 ? (1 - blinkAmount) * 2 : blinkAmount * 2;

      const expr = EXPRESSIONS[currentExpression] || EXPRESSIONS.friendly;
      setMorph(["eyeBlinkLeft"], expr.eyeBlinkLeft !== undefined ? expr.eyeBlinkLeft : blinkCurve);
      setMorph(["eyeBlinkRight"], blinkCurve);
      setMorph(["eyeWideLeft"], expr.eyeWideLeft || 0);
      setMorph(["eyeWideRight"], expr.eyeWideRight || 0);
      setMorph(["browInnerUp"], expr.browInnerUp || 0);
      setMorph(["browDownLeft"], expr.browDownLeft || 0);
      setMorph(["browDownRight"], expr.browDownRight || 0);
      setMorph(["browOuterUpLeft"], expr.browOuterUpLeft || 0);
      setMorph(["browOuterUpRight"], expr.browOuterUpRight || 0);

      if (rig.eyelids && restPos.Eyelids) {
        rig.eyelids.scale.y = 1 + blinkCurve * 1.6;
        rig.eyelids.position.y = restPos.Eyelids.y - blinkCurve * 0.012;
      }

      // Speech lip-sync envelope
      if (currentState === STATES.SPEAKING || currentState === STATES.EXPLAINING) {
        const autoCadence = 0.32 + 0.48 * Math.abs(Math.sin(totalTime * 11.5) * Math.cos(totalTime * 4.3));
        const target = Math.max(speechTarget, autoCadence);
        speechLevel += (target - speechLevel) * Math.min(1, step * 22);
        speechTarget *= Math.pow(0.08, step);
      } else {
        speechTarget = 0;
        speechLevel += (0 - speechLevel) * Math.min(1, step * 14);
      }

      setMorph(["jawOpen", "mouthOpen", "viseme_aa"], speechLevel * 0.78);
      setMorph(["mouthSmile", "smile"], expr.mouthSmile || 0.35);
      if (rig.jaw) {
        rig.jaw.rotation.x += speechLevel * 0.18;
      }

      // Auto-advance timed entrance/greeting/goodbye transitions
      if (currentState === STATES.ENTERING && stateTime >= 1.25) setState(STATES.GREETING);
      else if (currentState === STATES.NAMASKAR && stateTime >= 2.8) setState(STATES.IDLE);
      else if (currentState === STATES.GREETING && stateTime >= 2.3) setState(STATES.IDLE);
      else if (currentState === STATES.GOODBYE && stateTime >= 1.6) setState(STATES.IDLE);

      // Compute additive gesture offsets (so native Idle breathing stays alive!)
      const smooth = prefersReducedMotion ? 1 : Math.min(1, step * 7.5);
      const t = {
        headX: 0, headY: 0, headZ: 0,
        spineY: 0, spineX: 0,
        rArmX: 0, rArmY: 0, rArmZ: 0,
        rForeX: 0, rForeZ: 0,
        lArmX: 0, lArmY: 0, lArmZ: 0,
        lForeX: 0, lForeZ: 0,
      };

      if (currentState === STATES.WALKING && actions.WALK) {
        // Let native FBX Walk AnimationClip drive full-body walking & foot placement cleanly
        t.headX = 0.02;
      } else if (currentState === STATES.SERVING) {
        t.spineX = 0.06;
        t.headX = 0.02;
        t.lArmX = -0.58;
        t.lArmZ = 0.16;
        t.rArmX = -0.46;
        t.rArmZ = -0.18;
        t.rForeX = -0.78;
      } else if (currentState === STATES.ENTERING) {
        const p = Math.min(1, stateTime / 1.1);
        t.spineX = 0.14 * Math.sin(p * Math.PI);
        t.headX = 0.10 * Math.sin(p * Math.PI);
      } else if (currentState === STATES.NAMASKAR) {
        const rise = Math.min(1, stateTime / 0.55);
        const fall = Math.min(1, Math.max(0, (2.8 - stateTime) / 0.55));
        const env = prefersReducedMotion ? 1 : (0.5 - 0.5 * Math.cos(Math.PI * Math.min(rise, fall)));
        t.spineX = 0.08 * env;
        t.headX = 0.14 * env;
        t.rArmX = -0.52 * env;
        t.rArmY = 0.38 * env;
        t.rArmZ = -0.14 * env;
        t.rForeX = -1.25 * env;
        t.rForeZ = 0.35 * env;
        t.lArmX = -0.52 * env;
        t.lArmY = -0.38 * env;
        t.lArmZ = 0.14 * env;
        t.lForeX = -1.25 * env;
        t.lForeZ = -0.35 * env;
      } else if (currentState === STATES.GREETING) {
        const wave = prefersReducedMotion ? 0 : Math.sin(stateTime * 7.2) * 0.25;
        t.headZ = 0.08;
        t.rArmX = -0.35;
        t.rArmZ = -1.05;
        t.rForeX = -0.85;
        t.rForeZ = wave;
      } else if (currentState === STATES.LISTENING) {
        t.spineX = 0.04;
        t.headX = -0.04;
        t.headZ = -0.11;
      } else if (currentState === STATES.THINKING) {
        t.headX = -0.06;
        t.headY = -0.12;
        t.headZ = 0.10;
        t.rArmX = -0.78;
        t.rArmZ = -0.22;
        t.rForeX = -1.35;
      } else if (currentState === STATES.SPEAKING) {
        const g = prefersReducedMotion ? 0 : Math.sin(totalTime * 4.2);
        t.headX = Math.sin(totalTime * 3.1) * 0.05;
        t.headY = Math.sin(totalTime * 1.8) * 0.08;
        t.rArmX = -0.34 + g * 0.12;
        t.rArmZ = -0.24 - Math.abs(g) * 0.14;
        t.rForeX = -0.75 + g * 0.18;
      } else if (currentState === STATES.EXPLAINING) {
        const g = prefersReducedMotion ? 0 : Math.sin(totalTime * 3.6);
        t.headY = Math.sin(totalTime * 1.6) * 0.09;
        t.lArmX = -0.38 + g * 0.12;
        t.lArmZ = 0.24;
        t.rArmX = -0.42 - g * 0.12;
        t.rArmZ = -0.28;
        t.rForeX = -0.72;
      } else if (currentState === STATES.POINTING) {
        t.spineY = -0.14;
        t.headY = -0.16;
        t.rArmX = -0.88;
        t.rArmZ = -0.48;
      } else if (currentState === STATES.GOODBYE) {
        const wave = prefersReducedMotion ? 0 : Math.sin(stateTime * 6.5) * 0.24;
        t.spineX = 0.06;
        t.rArmX = -0.35;
        t.rArmZ = -1.0;
        t.rForeX = -0.82;
        t.rForeZ = wave;
      }

      Object.keys(poseOffset).forEach((k) => {
        poseOffset[k] += (t[k] - poseOffset[k]) * smooth;
      });

      if (rig.spine) {
        rig.spine.rotation.x += poseOffset.spineX;
        rig.spine.rotation.y += poseOffset.spineY;
      }
      if (rig.head) {
        rig.head.rotation.x += poseOffset.headX;
        rig.head.rotation.y += poseOffset.headY;
        rig.head.rotation.z += poseOffset.headZ;
      }
      if (rig.leftArm) {
        rig.leftArm.rotation.x += poseOffset.lArmX;
        rig.leftArm.rotation.y += poseOffset.lArmY;
        rig.leftArm.rotation.z += poseOffset.lArmZ;
      }
      if (rig.leftForeArm) {
        rig.leftForeArm.rotation.x += poseOffset.lForeX;
        rig.leftForeArm.rotation.z += poseOffset.lForeZ;
      }
      if (rig.rightArm) {
        rig.rightArm.rotation.x += poseOffset.rArmX;
        rig.rightArm.rotation.z += poseOffset.rArmZ;
      }
      if (rig.rightForeArm) {
        rig.rightForeArm.rotation.x += poseOffset.rForeX;
        rig.rightForeArm.rotation.z += poseOffset.rForeZ;
      }
    }

    return {
      STATES,
      EXPRESSIONS: Object.keys(EXPRESSIONS),
      setState,
      setExpression,
      getExpression: () => currentExpression,
      getState: () => currentState,
      getAvailableClips: () => Object.keys(actions),
      pulseSpeechSyllable,
      update,
    };
  }

  global.WaiterAnimations = {
    STATES,
    createAnimator,
  };
  global.WaiterAnimationController = global.WaiterAnimations;
})(window);
