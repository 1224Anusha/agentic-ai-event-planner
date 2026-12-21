/**
 * 3D Animated AI Event Planner Robot & Ambient Blue/Cyan Particle Engine.
 * Supports real-time Three.js WebGL 3D glossy robot + smooth SVG-3D fallback.
 * Modeled after /static/assets/images/hero-robot.jpg.
 */
(function () {
  if (window.__Robot3DInitialized) return;
  window.__Robot3DInitialized = true;

  let uidCounter = 0;
  const activeThreeScenes = [];
  let globalGesture = { state: "idle", until: 0 };

  function buildRobotSvg(options = {}) {
    uidCounter += 1;
    const id = `r3d_${uidCounter}`;
    const variant = options.variant || "full"; // "full" | "compact" | "badge"
    const showHolo = variant === "full";
    const width = options.width || (variant === "full" ? 310 : variant === "compact" ? 76 : 62);
    const height = options.height || (variant === "full" ? 280 : variant === "compact" ? 76 : 62);

    return `
      <div class="robot-3d-scene" data-robot-id="${id}" data-state="idle">
        <div class="robot-3d-body">
          <svg width="${width}" height="${height}" viewBox="${showHolo ? "0 0 320 290" : "45 35 230 215"}" fill="none" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="3D Agentic AI Event Planner Robot">
            <defs>
              <radialGradient id="${id}_whiteHead" cx="38%" cy="28%" r="72%">
                <stop offset="0%" stop-color="#ffffff" />
                <stop offset="55%" stop-color="#e2edff" />
                <stop offset="88%" stop-color="#9cb7e8" />
                <stop offset="100%" stop-color="#607db8" />
              </radialGradient>
              <radialGradient id="${id}_whiteTorso" cx="42%" cy="25%" r="75%">
                <stop offset="0%" stop-color="#ffffff" />
                <stop offset="60%" stop-color="#dbeafe" />
                <stop offset="100%" stop-color="#6b89c9" />
              </radialGradient>
              <linearGradient id="${id}_visor" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#0a1633" />
                <stop offset="50%" stop-color="#020614" />
                <stop offset="100%" stop-color="#0b1f48" />
              </linearGradient>
              <linearGradient id="${id}_royalBlue" x1="0%" y1="0%" x2="100%" y2="100%">
                <stop offset="0%" stop-color="#00e5ff" />
                <stop offset="48%" stop-color="#1d4ed8" />
                <stop offset="100%" stop-color="#0c1c47" />
              </linearGradient>
              <linearGradient id="${id}_holoPanel" x1="0%" y1="0%" x2="0%" y2="100%">
                <stop offset="0%" stop-color="rgba(0, 212, 255, 0.34)" />
                <stop offset="100%" stop-color="rgba(29, 78, 216, 0.52)" />
              </linearGradient>
              <filter id="${id}_cyanGlow" x="-45%" y="-45%" width="190%" height="190%">
                <feGaussianBlur stdDeviation="4" result="blur" />
                <feMerge>
                  <feMergeNode in="blur" />
                  <feMergeNode in="SourceGraphic" />
                </feMerge>
              </filter>
            </defs>

            ${showHolo ? `
            <g class="robot-holo-badge" opacity="0.95">
              <circle cx="52" cy="76" r="19" fill="rgba(10, 25, 68, 0.86)" stroke="#00d4ff" stroke-width="1.6" />
              <rect x="43" y="68" width="18" height="16" rx="3" stroke="#7eeeff" stroke-width="1.7" />
              <line x1="43" y1="73" x2="61" y2="73" stroke="#00d4ff" stroke-width="1.5" />

              <circle cx="160" cy="24" r="19" fill="rgba(10, 25, 68, 0.86)" stroke="#00d4ff" stroke-width="1.6" />
              <circle cx="155" cy="21" r="3" fill="#7eeeff" />
              <circle cx="165" cy="21" r="3" fill="#7eeeff" />
              <path d="M149 31c1.5-4 9.5-4 11 0M159 31c1.2-3.3 7.8-3.3 9 0" stroke="#00d4ff" stroke-width="1.7" stroke-linecap="round" />

              <circle cx="268" cy="76" r="19" fill="rgba(10, 25, 68, 0.86)" stroke="#00d4ff" stroke-width="1.6" />
              <path d="M260 76l5 5 11-11" stroke="#00e5ff" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" />

              <path d="M74 62 Q112 34 137 28" stroke="rgba(0,212,255,0.45)" stroke-width="1.4" stroke-dasharray="4 4" />
              <path d="M183 28 Q210 34 246 62" stroke="rgba(0,212,255,0.45)" stroke-width="1.4" stroke-dasharray="4 4" />
            </g>` : ""}

            <ellipse cx="160" cy="252" rx="88" ry="15" fill="rgba(0, 212, 255, 0.2)" filter="url(#${id}_cyanGlow)" />

            <g class="robot-arm-left">
              <ellipse cx="110" cy="176" rx="14" ry="13" fill="#1e3a8a" stroke="#38bdf8" stroke-width="1.4" />
              <path d="M104 176 C84 180, 68 176, 56 168" stroke="url(#${id}_whiteTorso)" stroke-width="18" stroke-linecap="round" />
              <circle cx="52" cy="166" r="11" fill="url(#${id}_whiteHead)" stroke="#93c5fd" stroke-width="1.2" />
              <path d="M44 164 L32 160" stroke="#e2edff" stroke-width="6" stroke-linecap="round" />
            </g>

            <g class="robot-arm-right">
              <ellipse cx="210" cy="176" rx="14" ry="13" fill="#1e3a8a" stroke="#38bdf8" stroke-width="1.4" />
              <path d="M216 176 C234 170, 247 154, 254 138" stroke="url(#${id}_whiteTorso)" stroke-width="18" stroke-linecap="round" />
              <circle cx="256" cy="133" r="11" fill="url(#${id}_whiteHead)" stroke="#93c5fd" stroke-width="1.2" />
              <circle cx="256" cy="133" r="4.5" fill="#00e5ff" filter="url(#${id}_cyanGlow)" />
            </g>

            <rect x="116" y="156" width="88" height="72" rx="34" fill="url(#${id}_whiteTorso)" stroke="#bfdbfe" stroke-width="1.4" />
            <path d="M126 170 C145 162, 175 162, 194 170" stroke="rgba(29, 78, 216, 0.25)" stroke-width="2" />
            <circle cx="160" cy="192" r="20" fill="#061233" stroke="#00d4ff" stroke-width="2" />
            <path class="robot-chest-star" d="M160 179 L164 188 L173 192 L164 196 L160 205 L156 196 L147 192 L156 188 Z" fill="#00f0ff" filter="url(#${id}_cyanGlow)" />

            <rect x="142" y="146" width="36" height="14" rx="7" fill="#0f2559" stroke="#38bdf8" stroke-width="1.2" />

            <g class="robot-head-group">
              <path d="M98 106 C98 56, 222 56, 222 106" stroke="url(#${id}_royalBlue)" stroke-width="11" stroke-linecap="round" fill="none" />
              <rect x="85" y="92" width="22" height="40" rx="11" fill="url(#${id}_royalBlue)" stroke="#00e5ff" stroke-width="1.8" />
              <circle cx="96" cy="112" r="7" fill="#00e5ff" filter="url(#${id}_cyanGlow)" />
              <rect x="213" y="92" width="22" height="40" rx="11" fill="url(#${id}_royalBlue)" stroke="#00e5ff" stroke-width="1.8" />
              <circle cx="224" cy="112" r="7" fill="#00e5ff" filter="url(#${id}_cyanGlow)" />

              <rect x="100" y="64" width="120" height="88" rx="44" fill="url(#${id}_whiteHead)" stroke="#dbeafe" stroke-width="1.5" />
              <path d="M126 74 C146 66, 174 66, 194 74" stroke="rgba(255,255,255,0.85)" stroke-width="4" stroke-linecap="round" />
              <rect x="112" y="84" width="96" height="54" rx="26" fill="url(#${id}_visor)" stroke="#1d4ed8" stroke-width="2.2" />

              <g class="robot-eyes-track">
                <ellipse class="robot-eye-glow-halo" cx="141" cy="111" rx="13" ry="16" fill="rgba(0, 229, 255, 0.24)" filter="url(#${id}_cyanGlow)" />
                <ellipse class="robot-eye-glow-halo" cx="179" cy="111" rx="13" ry="16" fill="rgba(0, 229, 255, 0.24)" filter="url(#${id}_cyanGlow)" />
                <rect class="robot-eye-shape" x="133" y="99" width="16" height="23" rx="8" fill="#00f0ff" filter="url(#${id}_cyanGlow)" />
                <rect class="robot-eye-shape" x="171" y="99" width="16" height="23" rx="8" fill="#00f0ff" filter="url(#${id}_cyanGlow)" />
                <circle cx="138" cy="105" r="3" fill="#ffffff" opacity="0.85" />
                <circle cx="176" cy="105" r="3" fill="#ffffff" opacity="0.85" />
              </g>
            </g>

            ${showHolo ? `
            <g class="robot-holo-badge">
              <rect x="78" y="218" width="164" height="56" rx="11" fill="url(#${id}_holoPanel)" stroke="#00e5ff" stroke-width="1.6" />
              <circle cx="98" cy="237" r="7.5" fill="rgba(0,229,255,0.22)" stroke="#00f0ff" stroke-width="1.6" />
              <path d="M94.5 237l2.5 2.5 4.5-4.5" stroke="#00f0ff" stroke-width="1.8" stroke-linecap="round" />
              <text x="112" y="241" fill="#ffffff" font-size="11.5" font-weight="700" font-family="Inter, Segoe UI, sans-serif">Event Plan Ready!</text>
              <text x="93" y="258" fill="#bae6fd" font-size="8.6" font-weight="600" font-family="Inter, Segoe UI, sans-serif">✓ Budget  ✓ Venues  ✓ Schedule</text>
            </g>` : ""}
          </svg>
        </div>
      </div>
    `;
  }

  /**
   * Real-time Three.js WebGL 3D Event Planner Robot Scene
   * Falls back cleanly to buildRobotSvg() if THREE or WebGL is unavailable.
   */
  function mountThreeRobot(container, options = {}) {
    if (!container || typeof window.THREE === "undefined") {
      return false;
    }

    let renderer;
    try {
      renderer = new window.THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: "high-performance" });
    } catch (_) {
      return false;
    }

    const THREE = window.THREE;
    const width = container.clientWidth || options.width || 480;
    const height = container.clientHeight || options.height || 340;
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;

    container.innerHTML = "";
    container.appendChild(renderer.domElement);
    renderer.domElement.style.width = "100%";
    renderer.domElement.style.height = "100%";
    renderer.domElement.style.display = "block";

    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(36, width / height, 0.1, 50);
    camera.position.set(0, 0.28, 5.25);

    // Studio Royal-Blue & Electric-Cyan Lighting
    const ambientLight = new THREE.AmbientLight(0xbbe6ff, 1.15);
    scene.add(ambientLight);

    const keyLight = new THREE.DirectionalLight(0xffffff, 1.85);
    keyLight.position.set(3.2, 4.5, 4.5);
    scene.add(keyLight);

    const cyanRimLight = new THREE.PointLight(0x00e5ff, 3.4, 12);
    cyanRimLight.position.set(-2.6, 1.6, 2.2);
    scene.add(cyanRimLight);

    const royalRimLight = new THREE.PointLight(0x2563eb, 3.0, 12);
    royalRimLight.position.set(2.8, -0.6, 2.0);
    scene.add(royalRimLight);

    // Materials matching uploaded Event Planner Robot
    const pearlWhiteMat = new THREE.MeshStandardMaterial({
      color: 0xf4f8ff,
      roughness: 0.18,
      metalness: 0.14,
    });
    const darkVisorMat = new THREE.MeshStandardMaterial({
      color: 0x050b1f,
      roughness: 0.08,
      metalness: 0.45,
    });
    const royalCobaltMat = new THREE.MeshStandardMaterial({
      color: 0x1d4ed8,
      roughness: 0.24,
      metalness: 0.55,
      emissive: 0x0a2566,
      emissiveIntensity: 0.45,
    });
    const eyeGlowMat = new THREE.MeshBasicMaterial({
      color: 0x00f0ff,
    });
    const holoMat = new THREE.MeshBasicMaterial({
      color: 0x00d4ff,
      transparent: true,
      opacity: 0.45,
      side: THREE.DoubleSide,
    });

    const robotRoot = new THREE.Group();
    scene.add(robotRoot);

    // Torso
    const torsoGroup = new THREE.Group();
    robotRoot.add(torsoGroup);

    const torsoGeo = new THREE.CapsuleGeometry(0.54, 0.52, 16, 32);
    const torso = new THREE.Mesh(torsoGeo, pearlWhiteMat);
    torso.position.y = -0.35;
    torso.scale.set(1.06, 0.94, 0.86);
    torsoGroup.add(torso);

    // Chest Core Medallion
    const coreRing = new THREE.Mesh(new THREE.TorusGeometry(0.21, 0.028, 16, 48), eyeGlowMat);
    coreRing.position.set(0, -0.3, 0.46);
    torsoGroup.add(coreRing);

    const corePlate = new THREE.Mesh(new THREE.CircleGeometry(0.19, 32), darkVisorMat);
    corePlate.position.set(0, -0.3, 0.455);
    torsoGroup.add(corePlate);

    const coreStar = new THREE.Mesh(new THREE.OctahedronGeometry(0.095, 0), eyeGlowMat);
    coreStar.position.set(0, -0.3, 0.48);
    coreStar.scale.set(1, 1.15, 0.35);
    torsoGroup.add(coreStar);

    // Neck Collar
    const neck = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.25, 0.18, 24), royalCobaltMat);
    neck.position.y = 0.25;
    torsoGroup.add(neck);

    // Head Group
    const headGroup = new THREE.Group();
    headGroup.position.y = 0.78;
    robotRoot.add(headGroup);

    const headSphere = new THREE.Mesh(new THREE.SphereGeometry(0.66, 36, 32), pearlWhiteMat);
    headSphere.scale.set(1.12, 0.92, 0.98);
    headGroup.add(headSphere);

    // Curved Obsidian Visor
    const visorMesh = new THREE.Mesh(new THREE.SphereGeometry(0.62, 32, 24), darkVisorMat);
    visorMesh.scale.set(1.04, 0.7, 0.94);
    visorMesh.position.set(0, -0.02, 0.14);
    headGroup.add(visorMesh);

    // Glowing Cyan Eyes (blinking & cursor tracking)
    const eyeGeo = new THREE.CapsuleGeometry(0.075, 0.13, 12, 16);
    const leftEye = new THREE.Mesh(eyeGeo, eyeGlowMat);
    leftEye.position.set(-0.2, -0.01, 0.72);
    headGroup.add(leftEye);

    const rightEye = new THREE.Mesh(eyeGeo, eyeGlowMat);
    rightEye.position.set(0.2, -0.01, 0.72);
    headGroup.add(rightEye);

    // Glowing Royal-Blue Headphones + Cyan Rings
    const band = new THREE.Mesh(new THREE.TorusGeometry(0.75, 0.065, 16, 48, Math.PI), royalCobaltMat);
    band.position.y = 0.05;
    headGroup.add(band);

    [-1, 1].forEach((side) => {
      const cup = new THREE.Mesh(new THREE.CylinderGeometry(0.21, 0.21, 0.14, 28), royalCobaltMat);
      cup.rotation.z = Math.PI / 2;
      cup.position.set(side * 0.77, -0.01, 0);
      headGroup.add(cup);

      const cupRing = new THREE.Mesh(new THREE.TorusGeometry(0.14, 0.024, 12, 32), eyeGlowMat);
      cupRing.rotation.y = Math.PI / 2;
      cupRing.position.set(side * 0.845, -0.01, 0);
      headGroup.add(cupRing);
    });

    // Articulated Left Arm (Pointing / Gesturing)
    const leftArmPivot = new THREE.Group();
    leftArmPivot.position.set(-0.68, -0.1, 0);
    robotRoot.add(leftArmPivot);

    const leftShoulder = new THREE.Mesh(new THREE.SphereGeometry(0.15, 20, 20), royalCobaltMat);
    leftArmPivot.add(leftShoulder);
    const leftForearm = new THREE.Mesh(new THREE.CapsuleGeometry(0.11, 0.42, 12, 20), pearlWhiteMat);
    leftForearm.position.set(-0.24, -0.14, 0.14);
    leftForearm.rotation.z = -Math.PI / 3.2;
    leftForearm.rotation.x = Math.PI / 6;
    leftArmPivot.add(leftForearm);
    const leftHand = new THREE.Mesh(new THREE.SphereGeometry(0.13, 20, 20), pearlWhiteMat);
    leftHand.position.set(-0.49, -0.26, 0.26);
    leftArmPivot.add(leftHand);

    // Articulated Right Arm (Interactive Wave / Raise)
    const rightArmPivot = new THREE.Group();
    rightArmPivot.position.set(0.68, -0.1, 0);
    robotRoot.add(rightArmPivot);

    const rightShoulder = new THREE.Mesh(new THREE.SphereGeometry(0.15, 20, 20), royalCobaltMat);
    rightArmPivot.add(rightShoulder);
    const rightForearm = new THREE.Mesh(new THREE.CapsuleGeometry(0.11, 0.42, 12, 20), pearlWhiteMat);
    rightForearm.position.set(0.24, 0.06, 0.16);
    rightForearm.rotation.z = Math.PI / 3.6;
    rightForearm.rotation.x = -Math.PI / 8;
    rightArmPivot.add(rightForearm);
    const rightHand = new THREE.Mesh(new THREE.SphereGeometry(0.13, 20, 20), pearlWhiteMat);
    rightHand.position.set(0.46, 0.22, 0.26);
    rightArmPivot.add(rightHand);

    const handCore = new THREE.Mesh(new THREE.SphereGeometry(0.055, 16, 16), eyeGlowMat);
    handCore.position.set(0.46, 0.22, 0.36);
    rightArmPivot.add(handCore);

    // Orbiting Holographic Rings + Planning Nodes
    const orbitGroup = new THREE.Group();
    scene.add(orbitGroup);

    const ring1 = new THREE.Mesh(new THREE.TorusGeometry(1.55, 0.012, 10, 96), holoMat);
    ring1.rotation.x = Math.PI / 2.35;
    ring1.position.y = -0.82;
    orbitGroup.add(ring1);

    const ring2 = new THREE.Mesh(new THREE.TorusGeometry(1.22, 0.01, 10, 80), holoMat);
    ring2.rotation.x = Math.PI / 2.1;
    ring2.rotation.y = 0.25;
    ring2.position.y = 0.85;
    orbitGroup.add(ring2);

    const floatingNodes = [];
    for (let i = 0; i < 5; i += 1) {
      const node = new THREE.Mesh(new THREE.OctahedronGeometry(0.075, 1), eyeGlowMat);
      const angle = (i / 5) * Math.PI * 2;
      node.position.set(Math.cos(angle) * 1.48, 0.4 + Math.sin(i) * 0.4, Math.sin(angle) * 0.9);
      orbitGroup.add(node);
      floatingNodes.push({ mesh: node, angle, radius: 1.48, baseY: 0.35 + (i % 3) * 0.28 });
    }

    // Mouse / Scroll interactivity state
    let targetLookX = 0;
    let targetLookY = 0;
    window.addEventListener("mousemove", (e) => {
      const vw = window.innerWidth || 1280;
      const vh = window.innerHeight || 720;
      targetLookX = (e.clientX / vw - 0.5) * 0.45;
      targetLookY = -(e.clientY / vh - 0.5) * 0.25;
    }, { passive: true });

    const onResize = () => {
      const w = container.clientWidth || width;
      const h = container.clientHeight || height;
      if (w > 20 && h > 20) {
        camera.aspect = w / h;
        camera.updateProjectionMatrix();
        renderer.setSize(w, h);
      }
    };
    window.addEventListener("resize", onResize, { passive: true });

    const startTime = performance.now();
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    function animate(now) {
      requestAnimationFrame(animate);
      if (document.hidden || container.classList.contains("d-none")) return;
      const t = (now - startTime) * 0.001;

      if (!reduced) {
        // Smooth 3D floating & gentle swivel
        robotRoot.position.y = Math.sin(t * 1.9) * 0.1;
        robotRoot.rotation.y += ((Math.sin(t * 0.7) * 0.22 + targetLookX) - robotRoot.rotation.y) * 0.06;
        robotRoot.rotation.x += ((targetLookY * 0.4) - robotRoot.rotation.x) * 0.06;

        // Subtle head nod & look
        headGroup.rotation.y += ((targetLookX * 0.55) - headGroup.rotation.y) * 0.08;
        headGroup.rotation.x += ((Math.sin(t * 1.4) * 0.04 - targetLookY * 0.45) - headGroup.rotation.x) * 0.08;

        // Realistic periodic eye blink
        const blinkCycle = t % 4.4;
        const isBlinking = blinkCycle > 4.22;
        const eyeScaleY = isBlinking ? 0.12 : 1;
        leftEye.scale.y += (eyeScaleY - leftEye.scale.y) * 0.45;
        rightEye.scale.y += (eyeScaleY - rightEye.scale.y) * 0.45;

        // Core star pulse
        coreStar.rotation.z = t * 0.85;
        const pulse = 1 + Math.sin(t * 3.2) * 0.09;
        coreStar.scale.set(pulse, pulse * 1.15, 0.35);

        // Gesturing arms (idle vs active wave/point/celebrate)
        const nowMs = Date.now();
        const isGesturing = globalGesture.until > nowMs;
        if (isGesturing && globalGesture.state === "wave") {
          rightArmPivot.rotation.z = 0.55 + Math.sin(t * 9.5) * 0.32;
          leftArmPivot.rotation.z = Math.sin(t * 2) * 0.08;
        } else if (isGesturing && globalGesture.state === "point") {
          leftArmPivot.rotation.z = -0.25 + Math.sin(t * 4.5) * 0.12;
          rightArmPivot.rotation.z = Math.sin(t * 2) * 0.08;
        } else if (isGesturing && globalGesture.state === "celebrate") {
          rightArmPivot.rotation.z = 0.65 + Math.sin(t * 8) * 0.25;
          leftArmPivot.rotation.z = -0.55 - Math.sin(t * 8) * 0.25;
        } else {
          rightArmPivot.rotation.z = Math.sin(t * 1.8) * 0.12;
          leftArmPivot.rotation.z = -Math.sin(t * 1.6) * 0.08;
        }

        // Orbiting rings & nodes
        ring1.rotation.z = t * 0.35;
        ring2.rotation.z = -t * 0.42;
        floatingNodes.forEach((n, idx) => {
          const a = n.angle + t * (0.42 + idx * 0.04);
          n.mesh.position.x = Math.cos(a) * n.radius;
          n.mesh.position.z = Math.sin(a) * 0.72;
          n.mesh.position.y = n.baseY + Math.sin(t * 2.1 + idx) * 0.14;
          n.mesh.rotation.y = t * 1.4;
        });
      }

      renderer.render(scene, camera);
    }

    requestAnimationFrame(animate);
    activeThreeScenes.push({ container, resize: onResize });
    return true;
  }

  function triggerRobotGesture(state = "wave", customText = null) {
    globalGesture = { state, until: Date.now() + 2400 };

    document.querySelectorAll(".robot-3d-scene").forEach((el) => {
      el.setAttribute("data-state", state);
      clearTimeout(el.__gestureTimer);
      el.__gestureTimer = setTimeout(() => {
        el.setAttribute("data-state", "idle");
      }, 2200);
    });
    if (customText) {
      const bubble = document.getElementById("robotDockBubbleText");
      if (bubble) bubble.textContent = customText;
    }
  }

  function initCursorEyeTracking() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let rafPending = false;
    let lastX = 0;
    let lastY = 0;

    window.addEventListener("mousemove", (e) => {
      lastX = e.clientX;
      lastY = e.clientY;
      if (rafPending) return;
      rafPending = true;
      requestAnimationFrame(() => {
        rafPending = false;
        const vw = window.innerWidth || 1280;
        const vh = window.innerHeight || 720;
        const nx = (lastX / vw - 0.5) * 2;
        const ny = (lastY / vh - 0.5) * 2;

        document.querySelectorAll(".robot-eyes-track").forEach((eyes) => {
          eyes.style.transform = `translate(${(nx * 4).toFixed(1)}px, ${(ny * 3).toFixed(1)}px)`;
        });

        const heroStage = document.querySelector(".hero-robot-stage");
        if (heroStage) {
          heroStage.style.transform = `rotateY(${(nx * 5.5).toFixed(2)}deg) rotateX(${(-ny * 4).toFixed(2)}deg)`;
        }
      });
    }, { passive: true });
  }

  function initParticleCanvas() {
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const bg = document.querySelector(".ai-bg-canvas");
    if (!bg || document.getElementById("aiParticlesCanvas")) return;

    const canvas = document.createElement("canvas");
    canvas.id = "aiParticlesCanvas";
    bg.appendChild(canvas);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let width = 0;
    let height = 0;
    const particles = [];
    const count = window.innerWidth < 768 ? 26 : 52;

    function resize() {
      width = canvas.width = window.innerWidth;
      height = canvas.height = window.innerHeight;
    }
    resize();
    window.addEventListener("resize", resize, { passive: true });

    for (let i = 0; i < count; i += 1) {
      particles.push({
        x: Math.random() * width,
        y: Math.random() * height,
        r: 1.2 + Math.random() * 2.2,
        vx: (Math.random() - 0.5) * 0.42,
        vy: -0.16 - Math.random() * 0.36,
        cyan: i % 2 === 0,
        alpha: 0.28 + Math.random() * 0.48,
      });
    }

    function tick() {
      if (!document.hidden) {
        ctx.clearRect(0, 0, width, height);
        for (let i = 0; i < particles.length; i += 1) {
          const p = particles[i];
          p.x += p.vx;
          p.y += p.vy;
          if (p.y < -12) {
            p.y = height + 12;
            p.x = Math.random() * width;
          }
          if (p.x < -12) p.x = width + 12;
          if (p.x > width + 12) p.x = -12;

          ctx.beginPath();
          ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
          ctx.fillStyle = p.cyan ? `rgba(0, 212, 255, ${p.alpha})` : `rgba(59, 130, 246, ${p.alpha})`;
          ctx.fill();

          for (let j = i + 1; j < particles.length; j += 1) {
            const q = particles[j];
            const dx = p.x - q.x;
            const dy = p.y - q.y;
            const dist2 = dx * dx + dy * dy;
            if (dist2 < 15500) {
              ctx.beginPath();
              ctx.moveTo(p.x, p.y);
              ctx.lineTo(q.x, q.y);
              ctx.strokeStyle = `rgba(56, 189, 248, ${0.1 * (1 - dist2 / 15500)})`;
              ctx.lineWidth = 0.85;
              ctx.stroke();
            }
          }
        }
      }
      requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
  }

  function initScrollRevealAndSections() {
    const targets = document.querySelectorAll(".reveal-on-scroll");
    if (!targets.length) return;
    if (!("IntersectionObserver" in window)) {
      targets.forEach((el) => el.classList.add("is-visible"));
      return;
    }
    const io = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          const msg = entry.target.getAttribute("data-robot-tip");
          if (msg) triggerRobotGesture("point", msg);
          io.unobserve(entry.target);
        }
      });
    }, { threshold: 0.12 });

    targets.forEach((el) => io.observe(el));
  }

  function initHeroRobotStage() {
    const card = document.getElementById("heroRobotCard");
    const frameStage = document.getElementById("heroRobotImageStage");
    const live3dStage = document.getElementById("heroRobot3DStage");
    const toggleBtn = document.getElementById("toggleHero3DBtn");
    if (!card || !frameStage || !live3dStage || !toggleBtn) return;

    // Populate SVG-3D fallback immediately, upgrade seamlessly to Three.js WebGL when available
    live3dStage.innerHTML = buildRobotSvg({ variant: "full", width: 320, height: 285 });
    const webglOk = mountThreeRobot(live3dStage, { width: 480, height: 345 });

    // Start in Interactive 3D Robot Mode by default when Three.js/3D stage is ready,
    // while keeping hero-robot.jpg accessible cleanly via Reference toggle & preview badge
    let showingLive3D = true;
    frameStage.classList.add("d-none");
    live3dStage.classList.remove("d-none");
    toggleBtn.innerHTML = `<i data-lucide="image" style="width:14px;height:14px;"></i> Robot Reference`;
    if (window.lucide) window.lucide.createIcons();

    if (webglOk) {
      activeThreeScenes.forEach((s) => s.resize());
    }

    toggleBtn.addEventListener("click", () => {
      showingLive3D = !showingLive3D;
      if (showingLive3D) {
        frameStage.classList.add("d-none");
        live3dStage.classList.remove("d-none");
        toggleBtn.innerHTML = `<i data-lucide="image" style="width:14px;height:14px;"></i> Robot Reference`;
        activeThreeScenes.forEach((s) => s.resize());
        triggerRobotGesture("wave", "Interactive 3D AI Coordinator ready to plan your event!");
      } else {
        live3dStage.classList.add("d-none");
        frameStage.classList.remove("d-none");
        toggleBtn.innerHTML = `<i data-lucide="box" style="width:14px;height:14px;"></i> 3D Live Mode`;
        triggerRobotGesture("point", "Displaying original Event Planner Robot visual reference.");
      }
      if (window.lucide) window.lucide.createIcons();
    });
  }

  function mountInlineRobots() {
    document.querySelectorAll("[data-robot-slot]").forEach((slot) => {
      if (slot.dataset.mounted === "1") return;
      slot.dataset.mounted = "1";
      const variant = slot.getAttribute("data-robot-variant") || "compact";
      const width = Number(slot.getAttribute("data-robot-width") || 0) || undefined;
      const height = Number(slot.getAttribute("data-robot-height") || 0) || undefined;
      slot.innerHTML = buildRobotSvg({ variant, width, height });
    });

    document.querySelectorAll("#agents .glass-card").forEach((card) => {
      card.addEventListener("mouseenter", () => {
        const title = card.querySelector(".fw-semibold")?.textContent?.trim();
        if (title) triggerRobotGesture("point", `${title} active & synchronized with Coordinator!`);
      });
    });
  }

  function getContextualTip() {
    const p = window.location.pathname;
    if (p === "/" || p === "/home") return "Click any event category or Start Planning — I orchestrate all AI agents automatically!";
    if (p.startsWith("/login")) return "Sign in to unlock your AI Event Planner workspace or pick a category to continue.";
    if (p.startsWith("/register")) return "Verify with Email or +91 Mobile OTP to activate your verified organizer workspace.";
    if (p.startsWith("/dashboard")) return "All event analytics & budget metrics sync live across your AI agents.";
    if (p.startsWith("/create-event") || p.startsWith("/category/")) return "Enter your budget (₹100–₹1Cr) and 12h start time once — I coordinate every stage!";
    if (p.startsWith("/agents")) return "Click Execute All Agents to watch Coordinator dispatch Budget, Resource, Venue & Schedule agents.";
    if (p.startsWith("/budget")) return "Budget Agent keeps total estimates safely inside your entered event budget.";
    if (p.startsWith("/payment")) return "Scan the amount-embedded UPI QR and upload screenshot proof for verification.";
    return "AI Coordinator online — ask me to guide your budget, venues, resources, or schedule!";
  }

  function mountFloatingAssistant() {
    if (document.getElementById("robotAssistantDock")) return;
    const dock = document.createElement("div");
    dock.id = "robotAssistantDock";
    dock.className = "robot-dock";
    dock.innerHTML = `
      <div id="robotDockBubble" class="robot-dock-bubble d-none" role="status" aria-live="polite">
        <div class="d-flex justify-content-between align-items-center mb-1">
          <span class="fw-bold text-cyan" style="font-size:12.5px;">AI Planner Assistant</span>
          <button type="button" id="robotDockCloseBtn" class="btn-close btn-close-white" style="font-size:9px;" aria-label="Minimize Assistant"></button>
        </div>
        <div id="robotDockBubbleText">${getContextualTip()}</div>
      </div>
      <button type="button" id="robotDockLauncher" class="robot-dock-launcher" title="AI Event Planner Assistant" aria-label="Toggle 3D AI Assistant">
        <span class="robot-dock-status-dot"></span>
        ${buildRobotSvg({ variant: "badge", width: 64, height: 64 })}
      </button>
    `;
    document.body.appendChild(dock);

    const bubble = document.getElementById("robotDockBubble");
    const launcher = document.getElementById("robotDockLauncher");
    const closeBtn = document.getElementById("robotDockCloseBtn");

    launcher.addEventListener("click", () => {
      const hidden = bubble.classList.contains("d-none");
      bubble.classList.toggle("d-none");
      if (hidden) triggerRobotGesture("wave", getContextualTip());
    });

    closeBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      bubble.classList.add("d-none");
    });

    let lastScrollMilestone = 0;
    window.addEventListener("scroll", () => {
      const y = window.scrollY;
      if (Math.abs(y - lastScrollMilestone) > 380) {
        lastScrollMilestone = y;
        triggerRobotGesture("point");
      }
    }, { passive: true });
  }

  function boot() {
    initParticleCanvas();
    initHeroRobotStage();
    mountInlineRobots();
    mountFloatingAssistant();
    initCursorEyeTracking();
    initScrollRevealAndSections();
  }

  window.Robot3D = {
    buildRobotSvg,
    mountThreeRobot,
    triggerGesture: triggerRobotGesture,
    mountInlineRobots,
    boot,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
