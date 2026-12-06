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
// Startup sound (generated in code: original, no audio files needed)
// ---------------------------------------------------------------------------
const STARTUP_SOUND_KEY = "ghost_startup_sound"; // "off" disables it (settings page)

function startupSoundEnabled() {
  try { return localStorage.getItem(STARTUP_SOUND_KEY) !== "off"; } catch { return true; }
}

// Startup sound styles: "reactor" (energy core powering up) or "classic" (sci-fi chime)
const STARTUP_STYLE_KEY = "ghost_startup_style";
const BOOT_VOICE_KEY = "ghost_boot_voice"; // "off" disables the spoken greeting

function startupStyle() {
  try { return localStorage.getItem(STARTUP_STYLE_KEY) === "classic" ? "classic" : "reactor"; } catch { return "reactor"; }
}

function bootVoiceEnabled() {
  try { return localStorage.getItem(BOOT_VOICE_KEY) !== "off"; } catch { return true; }
}

// Plays the startup sound. Returns { ctx, impact } so the spoken greeting can be lined up
// with the moment the core locks in (or null if audio isn't available).
// lineDelay: seconds between boot lines, so the sound lines up with the boot text
function playStartupSound(lineDelay = 0.26, lineCount = 5, style = startupStyle()) {
  let ctx;
  try {
    ctx = new (window.AudioContext || window.webkitAudioContext)();
  } catch {
    return null;
  }
  const impact = ctx.currentTime + 0.05 + 0.12 + (lineCount - 1) * lineDelay;
  const endsAt = style === "classic"
    ? playClassicStartup(ctx, lineDelay, lineCount)
    : playReactorStartup(ctx, lineDelay, lineCount);
  // Close the audio context once everything (including a greeting) has finished
  setTimeout(() => { if (ctx.close) ctx.close().catch(() => {}); }, (endsAt - ctx.currentTime + 4) * 1000);
  return { ctx, impact };
}

// Plays the greeting through a light "AI system" filter, starting at time `when`
function playGreeting(ctx, audioBuffer, when) {
  const src = ctx.createBufferSource();
  src.buffer = audioBuffer;
  const hp = ctx.createBiquadFilter();
  hp.type = "highpass";
  hp.frequency.value = 160;
  const presence = ctx.createBiquadFilter();
  presence.type = "peaking";
  presence.frequency.value = 3000;
  presence.gain.value = 3;
  const out = ctx.createGain();
  out.gain.value = 1.0;
  const echo = ctx.createDelay(0.5);
  echo.delayTime.value = 0.09;
  const echoGain = ctx.createGain();
  echoGain.gain.value = 0.16;
  src.connect(hp);
  hp.connect(presence);
  presence.connect(out);
  presence.connect(echo);
  echo.connect(echoGain);
  echoGain.connect(out);
  out.connect(ctx.destination);
  src.start(Math.max(when, ctx.currentTime));
}

// Downloads the spoken greeting (saved on the server after the first time).
// Returns a promise of the raw audio, or null if it isn't available.
function fetchGreeting() {
  if (!bootVoiceEnabled()) return Promise.resolve(null);
  return fetch("/voice/boot-line")
    .then((res) => (res.ok ? res.arrayBuffer() : null))
    .catch(() => null);
}

// Plays the startup sound, then the greeting when the core locks in (used by the
// boot screen and by the Play button on the settings page)
function playStartupWithGreeting(greetingPromise, lineDelay = 0.26, lineCount = 5) {
  const started = playStartupSound(lineDelay, lineCount);
  if (!started || !greetingPromise) return;
  const { ctx, impact } = started;
  const sayAt = impact + 0.35;
  greetingPromise.then((data) => {
    if (!data) return;
    // decodeAudioData consumes the buffer, so decode a copy (the promise may be reused)
    ctx.decodeAudioData(data.slice(0)).then((buffer) => {
      // Too late? (greeting took far longer than the boot) Then skip it.
      if (ctx.currentTime > sayAt + 3) return;
      playGreeting(ctx, buffer, sayAt);
    }).catch(() => {});
  });
}

function makeNoise(ctx, seconds) {
  const b = ctx.createBuffer(1, Math.floor(ctx.sampleRate * seconds), ctx.sampleRate);
  const d = b.getChannelData(0);
  for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
  return b;
}

// "Reactor": an energy core spinning up (accelerating pulse + rising whine + crackles),
// locking in with a heavy thump and zap, then a glowing, pulsing hum
function playReactorStartup(ctx, lineDelay, lineCount) {
  const now = ctx.currentTime + 0.05;
  const impact = now + 0.12 + (lineCount - 1) * lineDelay;

  const master = ctx.createGain();
  master.gain.value = 0.3;
  const comp = ctx.createDynamicsCompressor();
  comp.threshold.value = -16;
  comp.ratio.value = 4;
  master.connect(comp);
  comp.connect(ctx.destination);

  function env(g, t, a, peak, r) {
    g.gain.setValueAtTime(0.0001, t);
    g.gain.exponentialRampToValueAtTime(peak, t + a);
    g.gain.exponentialRampToValueAtTime(0.0001, t + a + r);
  }

  // 1) Turbine spin-up through a resonant filter, with an accelerating pulse
  const filt = ctx.createBiquadFilter();
  filt.type = "lowpass";
  filt.Q.value = 9;
  filt.frequency.setValueAtTime(140, now);
  filt.frequency.exponentialRampToValueAtTime(2400, impact);
  const gate = ctx.createGain();
  gate.gain.value = 0.5;
  const lfo = ctx.createOscillator();
  lfo.type = "square";
  lfo.frequency.setValueAtTime(5, now);
  lfo.frequency.exponentialRampToValueAtTime(32, impact);
  const lfoDepth = ctx.createGain();
  lfoDepth.gain.value = 0.45;
  lfo.connect(lfoDepth);
  lfoDepth.connect(gate.gain);
  const tg = ctx.createGain();
  tg.gain.setValueAtTime(0.0001, now);
  tg.gain.exponentialRampToValueAtTime(0.12, now + 0.15);
  tg.gain.exponentialRampToValueAtTime(0.6, impact - 0.03);
  tg.gain.exponentialRampToValueAtTime(0.0001, impact + 0.08);
  [["sawtooth", 1], ["square", 0.5]].forEach(([type, mult]) => {
    const o = ctx.createOscillator();
    o.type = type;
    o.frequency.setValueAtTime(76 * mult, now);
    o.frequency.exponentialRampToValueAtTime(460 * mult, impact);
    o.connect(filt);
    o.start(now);
    o.stop(impact + 0.15);
  });
  filt.connect(gate);
  gate.connect(tg);
  tg.connect(master);
  lfo.start(now);
  lfo.stop(impact + 0.15);

  // 2) Energy whine charging up, with a little shimmer
  const whine = ctx.createOscillator();
  const whineVib = ctx.createOscillator();
  const whineVibDepth = ctx.createGain();
  const wg = ctx.createGain();
  whine.type = "sine";
  whine.frequency.setValueAtTime(420, now);
  whine.frequency.exponentialRampToValueAtTime(3400, impact);
  whineVib.frequency.value = 11;
  whineVibDepth.gain.value = 25;
  whineVib.connect(whineVibDepth);
  whineVibDepth.connect(whine.frequency);
  wg.gain.setValueAtTime(0.0001, now);
  wg.gain.exponentialRampToValueAtTime(0.05, now + 0.4);
  wg.gain.exponentialRampToValueAtTime(0.11, impact - 0.02);
  wg.gain.exponentialRampToValueAtTime(0.0001, impact + 0.06);
  whine.connect(wg);
  wg.connect(master);
  [whine, whineVib].forEach((o) => { o.start(now); o.stop(impact + 0.1); });

  // 3) Electric crackles while it charges (more of them as it builds)
  let seed = 11;
  const rand = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const crackleBuf = makeNoise(ctx, 0.03);
  for (let i = 0; i < 16; i++) {
    const t = now + (impact - now) * Math.sqrt(rand()) - 0.02;
    const n = ctx.createBufferSource();
    n.buffer = crackleBuf;
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 3000 + rand() * 4000;
    bp.Q.value = 2;
    const g = ctx.createGain();
    env(g, t, 0.001, 0.25 + rand() * 0.3, 0.015);
    const pan = ctx.createStereoPanner();
    pan.pan.value = rand() * 1.4 - 0.7;
    n.connect(bp);
    bp.connect(g);
    g.connect(pan);
    pan.connect(master);
    n.start(t);
    n.stop(t + 0.03);
  }

  // 4) Mechanical clicks on each boot line
  const clickBuf = makeNoise(ctx, 0.05);
  for (let i = 0; i < lineCount - 1; i++) {
    const t = now + 0.12 + i * lineDelay;
    const n = ctx.createBufferSource();
    n.buffer = clickBuf;
    const bp = ctx.createBiquadFilter();
    bp.type = "bandpass";
    bp.frequency.value = 2600 + i * 500;
    bp.Q.value = 3;
    const g = ctx.createGain();
    env(g, t, 0.002, 0.6, 0.04);
    n.connect(bp);
    bp.connect(g);
    g.connect(master);
    n.start(t);
    n.stop(t + 0.06);
  }

  // 5) Lock-in: heavy thump + crack + zap
  const thump = ctx.createOscillator();
  const thg = ctx.createGain();
  thump.type = "sine";
  thump.frequency.setValueAtTime(140, impact);
  thump.frequency.exponentialRampToValueAtTime(38, impact + 0.3);
  env(thg, impact, 0.004, 0.8, 0.45);
  thump.connect(thg);
  thg.connect(master);
  thump.start(impact);
  thump.stop(impact + 0.6);

  const crack = ctx.createBufferSource();
  crack.buffer = makeNoise(ctx, 0.3);
  const crf = ctx.createBiquadFilter();
  crf.type = "lowpass";
  crf.frequency.setValueAtTime(6000, impact);
  crf.frequency.exponentialRampToValueAtTime(400, impact + 0.2);
  const crg = ctx.createGain();
  env(crg, impact, 0.002, 0.5, 0.2);
  crack.connect(crf);
  crf.connect(crg);
  crg.connect(master);
  crack.start(impact);
  crack.stop(impact + 0.3);

  const zap = ctx.createOscillator();
  const zg = ctx.createGain();
  zap.type = "sawtooth";
  zap.frequency.setValueAtTime(3200, impact + 0.02);
  zap.frequency.exponentialRampToValueAtTime(180, impact + 0.22);
  env(zg, impact + 0.02, 0.003, 0.08, 0.2);
  zap.connect(zg);
  zg.connect(master);
  zap.start(impact);
  zap.stop(impact + 0.3);

  // 6) Powered-on glow: a pulsing low hum with a soft high resonance, fading out
  const hum = ctx.createGain();
  hum.gain.setValueAtTime(0.0001, impact + 0.05);
  hum.gain.exponentialRampToValueAtTime(0.16, impact + 0.25);
  hum.gain.setValueAtTime(0.16, impact + 0.9);
  hum.gain.exponentialRampToValueAtTime(0.0001, impact + 2.6);
  const pulse = ctx.createOscillator();
  const pulseDepth = ctx.createGain();
  pulse.frequency.value = 2.2; // slow "breathing" glow
  pulseDepth.gain.value = 0.05;
  pulse.connect(pulseDepth);
  pulseDepth.connect(hum.gain);
  const humF = ctx.createBiquadFilter();
  humF.type = "lowpass";
  humF.frequency.value = 900;
  [[55, "sawtooth", 0.5], [110, "sine", 1], [165, "sine", 0.4]].forEach(([f, type, a]) => {
    const o = ctx.createOscillator();
    const og = ctx.createGain();
    o.type = type;
    o.frequency.value = f;
    og.gain.value = a;
    o.connect(og);
    og.connect(humF);
    o.start(impact);
    o.stop(impact + 2.8);
  });
  humF.connect(hum);
  hum.connect(master);
  pulse.start(impact);
  pulse.stop(impact + 2.8);

  const glow = ctx.createOscillator();
  const glowGain = ctx.createGain();
  glow.type = "sine";
  glow.frequency.value = 1760;
  glowGain.gain.setValueAtTime(0.0001, impact + 0.1);
  glowGain.gain.exponentialRampToValueAtTime(0.025, impact + 0.4);
  glowGain.gain.exponentialRampToValueAtTime(0.0001, impact + 2.2);
  glow.connect(glowGain);
  glowGain.connect(master);
  glow.start(impact);
  glow.stop(impact + 2.4);

  return impact + 2.8;
}

// "Classic": the original power-up sweep, blips and chime
function playClassicStartup(ctx, lineDelay, lineCount) {
  const now = ctx.currentTime + 0.05;

  // Master chain: gentle compression so nothing clips
  const master = ctx.createGain();
  master.gain.value = 0.38;
  const comp = ctx.createDynamicsCompressor();
  master.connect(comp);
  comp.connect(ctx.destination);

  // Small echo for a "spacious" feel
  const echo = ctx.createDelay(1);
  echo.delayTime.value = 0.18;
  const echoGain = ctx.createGain();
  echoGain.gain.value = 0.22;
  echo.connect(echoGain);
  echoGain.connect(echo);
  echoGain.connect(master);

  function env(gainNode, start, attack, peak, decay) {
    gainNode.gain.setValueAtTime(0.0001, start);
    gainNode.gain.exponentialRampToValueAtTime(peak, start + attack);
    gainNode.gain.exponentialRampToValueAtTime(0.0001, start + attack + decay);
  }

  // 1) Low "thump" as the core powers on
  const thump = ctx.createOscillator();
  const thumpGain = ctx.createGain();
  thump.type = "sine";
  thump.frequency.setValueAtTime(90, now);
  thump.frequency.exponentialRampToValueAtTime(38, now + 0.5);
  env(thumpGain, now, 0.01, 0.9, 0.55);
  thump.connect(thumpGain);
  thumpGain.connect(master);
  thump.start(now);
  thump.stop(now + 0.7);

  // 2) Rising power-up sweep through an opening filter
  const sweep = ctx.createOscillator();
  const sweep2 = ctx.createOscillator();
  const sweepFilter = ctx.createBiquadFilter();
  const sweepGain = ctx.createGain();
  sweep.type = "sawtooth";
  sweep2.type = "sawtooth";
  sweep.frequency.setValueAtTime(70, now);
  sweep.frequency.exponentialRampToValueAtTime(420, now + 1.3);
  sweep2.frequency.setValueAtTime(70 * 1.006, now); // slight detune = thicker sound
  sweep2.frequency.exponentialRampToValueAtTime(420 * 1.006, now + 1.3);
  sweepFilter.type = "lowpass";
  sweepFilter.Q.value = 6;
  sweepFilter.frequency.setValueAtTime(180, now);
  sweepFilter.frequency.exponentialRampToValueAtTime(2800, now + 1.2);
  sweepGain.gain.setValueAtTime(0.0001, now);
  sweepGain.gain.exponentialRampToValueAtTime(0.16, now + 0.35);
  sweepGain.gain.exponentialRampToValueAtTime(0.0001, now + 1.45);
  sweep.connect(sweepFilter);
  sweep2.connect(sweepFilter);
  sweepFilter.connect(sweepGain);
  sweepGain.connect(master);
  sweepGain.connect(echo);
  [sweep, sweep2].forEach((o) => { o.start(now); o.stop(now + 1.5); });

  // 3) Data blips, one per boot line, rising in pitch
  for (let i = 0; i < lineCount - 1; i++) {
    const t = now + 0.12 + i * lineDelay;
    const blip = ctx.createOscillator();
    const blipGain = ctx.createGain();
    blip.type = "square";
    blip.frequency.setValueAtTime(900 + i * 180, t);
    blip.frequency.setValueAtTime(1350 + i * 180, t + 0.035);
    env(blipGain, t, 0.004, 0.05, 0.07);
    blip.connect(blipGain);
    blipGain.connect(master);
    blipGain.connect(echo);
    blip.start(t);
    blip.stop(t + 0.12);
  }

  // 4) "All systems online" chime: a bright, airy chord
  const chimeAt = now + 0.12 + (lineCount - 1) * lineDelay;
  [659.25, 987.77, 1318.51, 1975.53].forEach((freq, i) => {
    const t = chimeAt + i * 0.045; // slight strum
    const osc = ctx.createOscillator();
    const shimmer = ctx.createOscillator();
    const g = ctx.createGain();
    osc.type = "sine";
    shimmer.type = "triangle";
    osc.frequency.value = freq;
    shimmer.frequency.value = freq * 2.003;
    env(g, t, 0.012, i === 0 ? 0.22 : 0.14, 1.6 - i * 0.15);
    const sg = ctx.createGain();
    sg.gain.value = 0.25;
    osc.connect(g);
    shimmer.connect(sg);
    sg.connect(g);
    g.connect(master);
    g.connect(echo);
    [osc, shimmer].forEach((o) => { o.start(t); o.stop(t + 1.9); });
  });

  return chimeAt + 2.5; // when the sound has finished
}


// ---------------------------------------------------------------------------
// Boot sequence (once per browser session)
// With sound on, it starts with a "PRESS TO ACTIVATE" screen: browsers only allow
// audio after a click or key press, and that press is what plays the sound.
// ---------------------------------------------------------------------------
(function boot() {
  const overlay = document.getElementById("boot");
  const lines = document.getElementById("boot-lines");
  const activate = document.getElementById("boot-activate");
  if (!overlay) return;

  let seen = false;
  try { seen = sessionStorage.getItem("ghost_booted") === "1"; } catch { /* ignore */ }
  if (seen || reduceMotion) { overlay.remove(); return; }

  const LINE_DELAY = 0.26;
  const steps = [
    ["> Initializing G.H.O.S.T. core", ""],
    ["> Calibrating voice systems", ""],
    ["> Loading memory banks", ""],
    ["> Establishing secure link", ""],
    ["[ OK ] All systems online", "ok"],
  ];

  let greeting = null; // loaded in the background while "press to activate" is showing

  function runBoot(withSound) {
    if (activate) activate.remove();
    overlay.classList.add("booting");
    if (withSound) playStartupWithGreeting(greeting, LINE_DELAY, steps.length);

    steps.forEach(([text, cls], i) => {
      const div = document.createElement("div");
      div.textContent = text;
      div.className = cls;
      div.style.animationDelay = `${0.12 + i * LINE_DELAY}s`;
      lines.appendChild(div);
    });

    setTimeout(() => {
      overlay.classList.add("done");
      try { sessionStorage.setItem("ghost_booted", "1"); } catch { /* ignore */ }
      setTimeout(() => overlay.remove(), 700);
      const input = document.getElementById("message-input");
      if (input) input.focus();
    }, (0.12 + steps.length * LINE_DELAY) * 1000 + 600);
  }

  // Sound off (or no activate screen in the page): boot right away, like before
  if (!startupSoundEnabled() || !activate) {
    runBoot(false);
    return;
  }

  overlay.classList.add("waiting");
  greeting = fetchGreeting();
  const button = activate.querySelector("button");
  let started = false;
  function start(e) {
    if (started) return;
    if (e && e.type === "keydown" && ["Shift", "Control", "Alt", "Meta", "Tab"].includes(e.key)) return;
    if (e) e.preventDefault();
    started = true;
    document.removeEventListener("keydown", start);
    overlay.classList.remove("waiting");
    overlay.classList.add("activated");
    setTimeout(() => runBoot(true), 260); // let the press flash play first
  }
  button.addEventListener("click", start);
  document.addEventListener("keydown", start);
  button.focus();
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