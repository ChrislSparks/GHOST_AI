// G.H.O.S.T. - visual effects: particles, boot sequence, text decoding

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------------------------------------------------------------------------
// Drifting light particles in the background
// ---------------------------------------------------------------------------
(function particles() {
  const canvas = document.getElementById("particles");
  if (!canvas || reduceMotion) return;
  const ctx = canvas.getContext("2d");
  let w, h, motes;

  function resize() {
    const dpr = window.devicePixelRatio || 1;
    w = window.innerWidth;
    h = window.innerHeight;
    canvas.width = w * dpr;
    canvas.height = h * dpr;
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const count = Math.round((w * h) / 22000);
    motes = Array.from({ length: count }, () => newMote(true));
  }

  function newMote(anywhere) {
    return {
      x: Math.random() * w,
      y: anywhere ? Math.random() * h : h + 10,
      r: Math.random() * 1.6 + 0.4,
      speed: Math.random() * 0.25 + 0.05,
      drift: (Math.random() - 0.5) * 0.15,
      phase: Math.random() * Math.PI * 2,
    };
  }

  function tick(t) {
    ctx.clearRect(0, 0, w, h);
    for (let i = 0; i < motes.length; i++) {
      const m = motes[i];
      m.y -= m.speed;
      m.x += m.drift;
      if (m.y < -10) motes[i] = newMote(false);
      const twinkle = 0.35 + 0.35 * Math.sin(t / 900 + m.phase);
      ctx.beginPath();
      ctx.arc(m.x, m.y, m.r, 0, Math.PI * 2);
      ctx.fillStyle = `rgba(140, 230, 255, ${twinkle})`;
      ctx.shadowColor = "rgba(110, 227, 255, 0.9)";
      ctx.shadowBlur = 6;
      ctx.fill();
    }
    requestAnimationFrame(tick);
  }

  window.addEventListener("resize", resize);
  resize();
  requestAnimationFrame(tick);
})();

// ---------------------------------------------------------------------------
// Boot sequence (once per browser session)
// ---------------------------------------------------------------------------
(function boot() {
  const overlay = document.getElementById("boot");
  const lines = document.getElementById("boot-lines");
  if (!overlay) return;

  let seen = false;
  try { seen = sessionStorage.getItem("ghost_booted") === "1"; } catch { /* ignore */ }
  if (seen || reduceMotion) { overlay.remove(); return; }

  const steps = [
    ["> Initializing G.H.O.S.T. core", ""],
    ["> Calibrating voice systems", ""],
    ["> Loading memory banks", ""],
    ["> Establishing secure link", ""],
    ["[ OK ] All systems online", "ok"],
  ];
  steps.forEach(([text, cls], i) => {
    const div = document.createElement("div");
    div.textContent = text;
    div.className = cls;
    div.style.animationDelay = `${i * 0.22}s`;
    lines.appendChild(div);
  });

  setTimeout(() => {
    overlay.classList.add("done");
    try { sessionStorage.setItem("ghost_booted", "1"); } catch { /* ignore */ }
    setTimeout(() => overlay.remove(), 700);
  }, steps.length * 220 + 450);
})();

// ---------------------------------------------------------------------------
// "Decode" text: scrambled characters resolve into the real message
// ---------------------------------------------------------------------------
const GLYPHS = "!<>-_\\/[]{}=+*^?#01ABCDEFX";

function decodeText(el, finalText, onDone) {
  if (reduceMotion || finalText.length > 600) {
    el.textContent = finalText;
    onDone && onDone();
    return;
  }
  const duration = Math.min(1100, 250 + finalText.length * 12);
  const start = performance.now();
  el.classList.add("decoding");

  function frame(now) {
    const p = Math.min(1, (now - start) / duration);
    const revealed = Math.floor(p * finalText.length);
    let out = finalText.slice(0, revealed);
    const tail = Math.min(8, finalText.length - revealed);
    for (let i = 0; i < tail; i++) {
      const ch = finalText[revealed + i];
      out += ch === " " || ch === "\n" ? ch : GLYPHS[(Math.random() * GLYPHS.length) | 0];
    }
    el.textContent = out;
    if (p < 1) {
      requestAnimationFrame(frame);
    } else {
      el.textContent = finalText;
      el.classList.remove("decoding");
      onDone && onDone();
    }
  }
  requestAnimationFrame(frame);
}
