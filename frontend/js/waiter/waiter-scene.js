/* ==========================================================================
   DishCheck 3D Waiter — Real-Time Three.js Scene (DishCheck_Waiter_v2.fbx)
   ========================================================================== */
(function (global) {
  "use strict";

  const MODEL_URL = "/public/models/DishCheck_Waiter_v2.fbx";

  function loadWaiterModel(url, onSuccess, onError) {
    const THREE = global.THREE;
    if (!THREE || !THREE.FBXLoader) {
      if (typeof onError === "function") {
        onError(new Error("THREE.FBXLoader is unavailable"));
      }
      return;
    }

    const loader = new THREE.FBXLoader();
    loader.load(
      url,
      (fbx) => {
        onSuccess({
          scene: fbx,
          animations: Array.isArray(fbx.animations) ? fbx.animations : [],
        });
      },
      undefined,
      onError
    );
  }

  function createWaiterScene(canvas, options = {}) {
    if (!canvas || !global.THREE) {
      return null;
    }

    const THREE = global.THREE;
    const renderer = new THREE.WebGLRenderer({
      canvas,
      alpha: true,
      antialias: true,
      powerPreference: "high-performance",
    });
    renderer.setPixelRatio(Math.min(global.devicePixelRatio || 1, 2));
    renderer.outputEncoding = THREE.sRGBEncoding || THREE.LinearEncoding;
    if (THREE.ACESFilmicToneMapping !== undefined) {
      renderer.toneMapping = THREE.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 0.92;
    }
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(34, 1, 0.05, 40);
    camera.position.set(0.0, 1.0, 3.4);
    camera.lookAt(0.0, 0.9, 0.0);

    // Warm dark-restaurant studio lighting (black, warm brown, gold, amber accents)
    const ambient = new THREE.AmbientLight(0xfff1dc, 0.30);
    scene.add(ambient);

    const hemi = new THREE.HemisphereLight(0xffe8c2, 0x1c140d, 0.85);
    scene.add(hemi);

    const keyLight = new THREE.DirectionalLight(0xffcf87, 1.35);
    keyLight.position.set(2.0, 3.2, 3.0);
    keyLight.castShadow = true;
    keyLight.shadow.mapSize.width = 512;
    keyLight.shadow.mapSize.height = 512;
    scene.add(keyLight);

    const fillLight = new THREE.DirectionalLight(0xfde68a, 0.52);
    fillLight.position.set(-2.2, 1.4, 2.4);
    scene.add(fillLight);

    const rimLight = new THREE.DirectionalLight(0xf59e0b, 0.72);
    rimLight.position.set(-1.8, 2.4, -2.2);
    scene.add(rimLight);

    const shadowPlane = new THREE.Mesh(
      new THREE.CircleGeometry(0.55, 28),
      new THREE.ShadowMaterial({ opacity: 0.25 })
    );
    shadowPlane.rotation.x = -Math.PI / 2;
    shadowPlane.position.y = 0.01;
    shadowPlane.receiveShadow = true;
    scene.add(shadowPlane);

    let animator = null;
    let modelRoot = null;
    let fittedSize = new THREE.Vector3(0.8, 1.75, 0.5);
    let fittedCenterY = 0.9;
    const pivotGroup = new THREE.Group();
    scene.add(pivotGroup);

    let rafId = 0;
    let lastTs = 0;
    let isDisposed = false;
    let isVisible = true;
    let pendingState = options.initialState || "IDLE";
    let baseYaw = 0;
    let targetYaw = 0;
    let isDragging = false;
    let lastPointerX = 0;

    function onPointerDown(e) {
      isDragging = true;
      lastPointerX = e.clientX || 0;
    }
    function onPointerMove(e) {
      if (!isDragging) return;
      const dx = (e.clientX || 0) - lastPointerX;
      lastPointerX = e.clientX || 0;
      targetYaw = Math.max(-1.5, Math.min(1.5, targetYaw + dx * 0.012));
    }
    function onPointerUp() {
      isDragging = false;
    }

    const parentEl = canvas.parentElement;
    if (parentEl) {
      parentEl.addEventListener("pointerdown", onPointerDown);
      global.addEventListener("pointermove", onPointerMove);
      global.addEventListener("pointerup", onPointerUp);
    }

    function fitCameraToModel() {
      const fovRad = (camera.fov * Math.PI) / 180;
      const aspect = Math.max(0.45, camera.aspect || 0.72);
      const distY = (fittedSize.y * 0.5) / Math.tan(fovRad * 0.5);
      const halfFovX = Math.atan(Math.tan(fovRad * 0.5) * aspect);
      const distX = (fittedSize.x * 0.5) / Math.tan(halfFovX);
      const dist = Math.max(distY, distX) * 1.14 + fittedSize.z * 0.5;

      camera.position.set(0.0, fittedCenterY + 0.04, dist);
      camera.lookAt(0.0, fittedCenterY, 0.0);
    }

    function resize() {
      if (isDisposed || !canvas.parentElement) return;
      const w = Math.max(120, canvas.parentElement.clientWidth || 180);
      const h = Math.max(160, canvas.parentElement.clientHeight || 252);
      renderer.setSize(w, h, false);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      fitCameraToModel();
    }

    const resizeObserver =
      typeof ResizeObserver !== "undefined" ? new ResizeObserver(resize) : null;
    if (resizeObserver && canvas.parentElement) {
      resizeObserver.observe(canvas.parentElement);
    }
    resize();

    function onVisibilityChange() {
      isVisible = !document.hidden;
      if (isVisible) lastTs = performance.now();
    }
    document.addEventListener("visibilitychange", onVisibilityChange);

    function tick(now) {
      if (isDisposed) return;
      rafId = requestAnimationFrame(tick);
      if (!isVisible) return;
      const dt = lastTs ? (now - lastTs) / 1000 : 0.016;
      lastTs = now;
      if (animator) animator.update(dt);
      if (pivotGroup) {
        if (!isDragging) {
          targetYaw += (baseYaw - targetYaw) * Math.min(1, dt * 3.2);
        }
        pivotGroup.rotation.y += (targetYaw - pivotGroup.rotation.y) * Math.min(1, dt * 10);
      }
      renderer.render(scene, camera);
    }

    function normalizeModelScaleAndGround(root) {
      const box = new THREE.Box3().setFromObject(root);
      const size = new THREE.Vector3();
      box.getSize(size);

      if (size.y > 0.001) {
        const targetHeight = 1.75;
        const scale = targetHeight / size.y;
        root.scale.multiplyScalar(scale);

        const scaledBox = new THREE.Box3().setFromObject(root);
        const scaledCenter = new THREE.Vector3();
        scaledBox.getCenter(scaledCenter);
        root.position.x -= scaledCenter.x;
        root.position.z -= scaledCenter.z;
        root.position.y -= scaledBox.min.y - 0.02;

        const finalBox = new THREE.Box3().setFromObject(root);
        finalBox.getSize(fittedSize);
        const finalCenter = new THREE.Vector3();
        finalBox.getCenter(finalCenter);
        fittedCenterY = finalCenter.y;
        fitCameraToModel();
      }
    }

    function loadModel() {
      loadWaiterModel(
        MODEL_URL,
        (asset) => {
          if (isDisposed) return;
          modelRoot = asset.scene;
          modelRoot.traverse((obj) => {
            if (obj && obj.isMesh) {
              obj.castShadow = true;
              obj.receiveShadow = true;
              const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
              mats.forEach((m) => {
                if (!m) return;
                if (m.map && THREE.sRGBEncoding) {
                  m.map.encoding = THREE.sRGBEncoding;
                }
                // Prevent blown-out white mannequin highlights on FBX Phong/Standard materials
                if (m.shininess !== undefined) {
                  m.shininess = Math.min(m.shininess, 14);
                }
                if (m.specular && m.specular.setHex) {
                  m.specular.setHex(0x221a12);
                }
                if (!m.map && m.color && m.color.setHex) {
                  const mn = (m.name || obj.name || "").toLowerCase();
                  if (mn.includes("outfit") || mn.includes("suit") || mn.includes("waist")) m.color.setHex(0x181512);
                  else if (mn.includes("sneaker") || mn.includes("shoe") || mn.includes("sole")) m.color.setHex(0x141210);
                  else if (mn.includes("hair") || mn.includes("brow") || mn.includes("lash")) m.color.setHex(0x2b1910);
                  else if (mn.includes("skin")) m.color.setHex(0xc98f68);
                  else if (mn.includes("hat")) m.color.setHex(0xe8e2d6);
                }
                m.needsUpdate = true;
              });
            }
          });

          normalizeModelScaleAndGround(modelRoot);
          pivotGroup.add(modelRoot);

          if (global.WaiterAnimations) {
            animator = global.WaiterAnimations.createAnimator(modelRoot, asset.animations || []);
            animator.setState(pendingState);
          }

          lastTs = performance.now();
          rafId = requestAnimationFrame(tick);
          if (typeof options.onReady === "function") options.onReady();
        },
        (err) => {
          if (typeof options.onError === "function") options.onError(err);
        }
      );
    }

    function setState(stateName) {
      pendingState = stateName;
      if (animator) animator.setState(stateName);
    }

    function setExpression(exprName) {
      if (animator && animator.setExpression) animator.setExpression(exprName);
    }

    function getAvailableClips() {
      return animator && animator.getAvailableClips ? animator.getAvailableClips() : [];
    }

    function pulseSpeechSyllable(strength) {
      if (animator) animator.pulseSpeechSyllable(strength);
    }

    function dispose() {
      isDisposed = true;
      cancelAnimationFrame(rafId);
      document.removeEventListener("visibilitychange", onVisibilityChange);
      if (parentEl) parentEl.removeEventListener("pointerdown", onPointerDown);
      global.removeEventListener("pointermove", onPointerMove);
      global.removeEventListener("pointerup", onPointerUp);
      if (resizeObserver) resizeObserver.disconnect();
      if (modelRoot) {
        modelRoot.traverse((obj) => {
          if (obj.geometry) obj.geometry.dispose();
          if (obj.material) {
            const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
            mats.forEach((m) => m.dispose());
          }
        });
      }
      shadowPlane.geometry.dispose();
      shadowPlane.material.dispose();
      renderer.dispose();
    }

    function setBaseYaw(yaw) {
      baseYaw = Number.isFinite(yaw) ? yaw : 0;
    }

    return {
      loadModel,
      setState,
      setBaseYaw,
      setExpression,
      getAvailableClips,
      getState: () => (animator ? animator.getState() : pendingState),
      pulseSpeechSyllable,
      resize,
      dispose,
    };
  }

  global.WaiterModel = { loadWaiterModel, MODEL_URL };
  global.WaiterScene = {
    createWaiterScene,
    MODEL_URL,
  };
})(window);
