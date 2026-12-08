/* LeQutis presence: 2D canvas with manual 3D projection. No libraries. */
(function () {
  "use strict";

  const FRAME_MS = 1000 / 60;
  const FOCAL = 180;
  const RAINBOW_PERIOD = 4.8;
  const FLARE_MS = 1300;

  // Three tilted rings (atom / gyroscope). Speeds are rad/s at calm.
  const RINGS = [
    /* Inner: slightly tilted face-on circle. Mid: wide horizontal ellipse.
       Outer: tall vertical ellipse. Together they read as a gyroscope. */
    { n: 6,  r: 30, size: 6.6, tiltX: 0.38, tiltY: 0.16, tiltZ: 0.05, speed:  0.48 },
    { n: 8,  r: 50, size: 8.0, tiltX: 0.95, tiltY: 0.12, tiltZ: 0.06, speed: -0.32 },
    { n: 10, r: 64, size: 9.4, tiltX: 0.18, tiltY: 1.02, tiltZ: -0.10, speed:  0.22 }
  ];

  // Per-dot star-flicker periods (s) and phases, 24 entries, document order.
  const FLICK = [
    [2.3, 0.1], [3.1, 1.4], [2.7, 0.8], [3.8, 2.1], [2.1, 0.5], [3.4, 2.6],
    [2.9, 0.2], [3.6, 1.8], [2.4, 1.1], [4.1, 0.4], [2.6, 2.9], [3.2, 1.6],
    [2.2, 2.3], [3.9, 0.7], [3.3, 0.9], [2.5, 2.4], [4.0, 0.3], [2.8, 1.3],
    [3.7, 3.0], [2.0, 0.6], [3.5, 1.9], [2.6, 1.2], [4.2, 2.7], [2.4, 0.5]
  ];

  const STATE = {
    calm:     { spin: 1.00, pulse: 0.08, breath: 7.0, core: ["#ffffff", "#c8fff6", "#13ffd8"] },
    alert:    { spin: 2.05, pulse: 0.16, breath: 4.0, core: ["#ffffff", "#ffe566", "#ff6b3d"] },
    urgent:   { spin: 3.20, pulse: 0.24, breath: 2.8, core: ["#ffffff", "#ffd000", "#ff3d6e"] },
    speaking: { spin: 2.55, pulse: 0.26, breath: 1.5, core: ["#ffffff", "#e8fff9", "#13ffd8"] },
    thinking: { spin: 1.70, pulse: 0.20, breath: 2.2, core: ["#ffffff", "#d7fff6", "#7ee7d8"] },
    listening: { spin: 2.80, pulse: 0.30, breath: 1.1, core: ["#ffffff", "#ffd1dc", "#ff3d6e"] }
  };

  function rotX(p, a) {
    const c = Math.cos(a), s = Math.sin(a);
    return { x: p.x, y: p.y * c - p.z * s, z: p.y * s + p.z * c };
  }
  function rotY(p, a) {
    const c = Math.cos(a), s = Math.sin(a);
    return { x: p.x * c + p.z * s, y: p.y, z: -p.x * s + p.z * c };
  }
  function rotZ(p, a) {
    const c = Math.cos(a), s = Math.sin(a);
    return { x: p.x * c - p.y * s, y: p.x * s + p.y * c, z: p.z };
  }

  function hslToRgb(h, s, l) {
    h = ((h % 360) + 360) % 360 / 360;
    const a = s * Math.min(l, 1 - l);
    const f = (n) => {
      const k = (n + h * 12) % 12;
      return l - a * Math.max(Math.min(k - 3, 9 - k, 1), -1);
    };
    return [Math.round(f(0) * 255), Math.round(f(8) * 255), Math.round(f(4) * 255)];
  }

  function rainbow(t, offset) {
    /* Walk a full hue circle, starting at blue, so every saturated hue appears. */
    const hue = 220 + ((t / RAINBOW_PERIOD) + offset) * 360;
    return hslToRgb(hue, 1, 0.56);
  }

  function readState(el) {
    if (el.classList.contains("is-recording")) return "listening";
    if (el.classList.contains("is-speaking")) return "speaking";
    if (el.classList.contains("is-thinking")) return "thinking";
    if (el.classList.contains("is-urgent")) return "urgent";
    if (el.classList.contains("is-alert")) return "alert";
    return "calm";
  }

  function init() {
    const root = document.getElementById("presence");
    const canvas = document.getElementById("presenceCanvas");
    if (!root || !canvas) return;
    const ctx = canvas.getContext("2d", { alpha: true });
    if (!ctx) return;

    const reduceMq = window.matchMedia("(prefers-reduced-motion: reduce)");
    let reduced = reduceMq.matches;
    let visible = !document.hidden;
    let running = false;
    let lastTs = 0;
    let rafId = 0;
    let flareOn = false;
    let flareStart = 0;
    const STILL_T = 1.15; /* a pose where the three tilts read clearly */

    function fit() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const rect = canvas.getBoundingClientRect();
      const w = Math.max(1, Math.round(rect.width * dpr));
      const h = Math.max(1, Math.round(rect.height * dpr));
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return { cssW: rect.width, cssH: rect.height };
    }

    function drawDot(x, y, radius, rgb, bright) {
      const [r, g, b] = rgb;
      const grd = ctx.createRadialGradient(
        x - radius * 0.22, y - radius * 0.22, 0,
        x, y, radius
      );
      grd.addColorStop(0, "rgba(255,255,255," + (0.92 * bright).toFixed(3) + ")");
      grd.addColorStop(0.28, "rgba(" + r + "," + g + "," + b + "," + (0.98 * bright).toFixed(3) + ")");
      grd.addColorStop(0.62, "rgba(" + r + "," + g + "," + b + "," + (0.5 * bright).toFixed(3) + ")");
      grd.addColorStop(1, "rgba(" + r + "," + g + "," + b + ",0)");
      ctx.fillStyle = grd;
      ctx.beginPath();
      ctx.arc(x, y, radius, 0, Math.PI * 2);
      ctx.fill();
    }

    function drawCentre(x, y, radius, colors, bright) {
      const [c0, c1, c2] = colors;
      const hex = (h) => parseInt(h.slice(1), 16);
      const rgb = (h) => { const n = hex(h); return [(n >> 16) & 255, (n >> 8) & 255, n & 255]; };
      const a = rgb(c0), b = rgb(c1), c = rgb(c2);
      const grd = ctx.createRadialGradient(
        x - radius * 0.25, y - radius * 0.25, 0,
        x, y, radius * 1.15
      );
      const A = (col, al) => "rgba(" + col[0] + "," + col[1] + "," + col[2] + "," + al + ")";
      grd.addColorStop(0, A(a, (1 * bright).toFixed(3)));
      grd.addColorStop(0.4, A(b, (0.95 * bright).toFixed(3)));
      grd.addColorStop(0.72, A(c, (0.7 * bright).toFixed(3)));
      grd.addColorStop(1, A(c, "0"));
      ctx.fillStyle = grd;
      ctx.beginPath();
      ctx.arc(x, y, radius * 1.15, 0, Math.PI * 2);
      ctx.fill();
    }

    function render(tSec, nowMs) {
      const { cssW, cssH } = fit();
      ctx.clearRect(0, 0, cssW, cssH);
      const cx = cssW / 2, cy = cssH / 2;
      const stateName = readState(root);
      const cfg = STATE[stateName];

      const flaring = root.classList.contains("is-flare");
      if (flaring && !flareOn) flareStart = nowMs;
      flareOn = flaring;
      let flareK = 0;
      if (flaring) {
        const u = Math.min(1, Math.max(0, (nowMs - flareStart) / FLARE_MS));
        flareK = Math.sin(Math.min(1, u / 0.35) * Math.PI * 0.5) * (1 - u) * 1.15;
      }

      const pulseAmp = cfg.pulse * (reduced ? 0 : 1);
      const pulse = 1 + pulseAmp * Math.sin((tSec / cfg.breath) * Math.PI * 2) + flareK * 0.35;
      const spinMul = reduced ? 0 : cfg.spin;

      const items = [];
      items.push({
        kind: "core",
        z: 0,
        x: 0,
        y: 0,
        scale: 1,
        pulse: pulse
      });

      let di = 0;
      for (let ri = 0; ri < RINGS.length; ri++) {
        const ring = RINGS[ri];
        const spin = tSec * ring.speed * spinMul;
        for (let i = 0; i < ring.n; i++, di++) {
          const ang = (i / ring.n) * Math.PI * 2 + spin;
          let p = { x: ring.r * Math.cos(ang), y: ring.r * Math.sin(ang), z: 0 };
          p = rotX(p, ring.tiltX);
          p = rotY(p, ring.tiltY);
          p = rotZ(p, ring.tiltZ);
          const [period, phase] = FLICK[di];
          const flick = reduced
            ? 1
            : 0.78 + 0.32 * (0.5 + 0.5 * Math.sin((tSec + phase) / period * Math.PI * 2));
          items.push({
            kind: "dot",
            z: p.z,
            x: p.x,
            y: p.y,
            size: ring.size,
            flick: flick,
            hueOffset: di / 24
          });
        }
      }

      /* Farther (smaller z, away from camera) first, so front dots paint on top
         and can pass in front of or behind the centre at z = 0. */
      items.sort((a, b) => a.z - b.z);

      for (let i = 0; i < items.length; i++) {
        const it = items[i];
        const scale = FOCAL / (FOCAL - it.z);
        const x = cx + it.x * scale;
        const y = cy + it.y * scale;
        const depth = Math.min(1, Math.max(0, (scale - 0.72) / 0.70));
        const bright = 0.38 + 0.62 * depth;
        if (it.kind === "core") {
          drawCentre(x, y, 8.2 * it.pulse, cfg.core, 0.85 + 0.15 * it.pulse);
        } else {
          const radius = it.size * scale * it.flick * (1 + flareK * 0.55);
          drawDot(x, y, radius, rainbow(tSec, it.hueOffset), bright);
        }
      }
    }

    function tick(now) {
      rafId = 0;
      if (!running) return;
      if (now - lastTs < FRAME_MS - 1) {
        rafId = requestAnimationFrame(tick);
        return;
      }
      lastTs = now;
      render((now / 1000), now);
      if (running && !reduced) rafId = requestAnimationFrame(tick);
    }

    function start() {
      running = visible && !reduced;
      if (reduced) {
        render(STILL_T, performance.now());
        return;
      }
      if (running && !rafId) rafId = requestAnimationFrame(tick);
    }

    function stopLoop() {
      running = false;
      if (rafId) {
        cancelAnimationFrame(rafId);
        rafId = 0;
      }
    }

    reduceMq.addEventListener("change", (e) => {
      reduced = e.matches;
      stopLoop();
      start();
    });
    document.addEventListener("visibilitychange", () => {
      visible = !document.hidden;
      if (!visible) stopLoop();
      else start();
    });
    window.addEventListener("resize", () => {
      if (reduced || !running) render(reduced ? STILL_T : lastTs / 1000 || STILL_T, performance.now());
    });

    start();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
