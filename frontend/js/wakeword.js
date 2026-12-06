// G.H.O.S.T. - hands-free wake word ("Hey Jarvis" now, a custom "Hey Ghost" later)
// When hands-free is on, the page streams microphone audio to your own G.H.O.S.T. server
// (it never leaves your computer), where openWakeWord listens for the wake word.
// When it's heard, G.H.O.S.T. starts listening exactly like the mic button.
// Setup: pip install openwakeword (see backend/voice/wakeword_models/README.md).

(function wakeword() {
  const button = document.getElementById("wake-btn");
  const indicator = document.getElementById("wake-indicator");
  if (!button) return;

  const WAKE_KEY = "ghost_wakeword"; // "on" = hands-free mode was left on
  const TARGET_RATE = 16000;         // openWakeWord expects 16 kHz audio
  const CHUNK_SAMPLES = 1280;        // send 80 ms at a time

  let phrase = "Hey Jarvis";
  let state = "off";   // off | loading | armed | paused | error
  let paused = false;  // true while G.H.O.S.T. is listening or talking
  let ws = null;
  let audio = null;    // { ctx, stream, source, processor, mute }
  let pending = [];    // 16 kHz samples waiting to be sent
  let reconnectTimer = null;
  let lastError = "";

  // ---------------------------------------------------------------------------
  // UI
  // ---------------------------------------------------------------------------
  function setState(next, message = "") {
    state = next;
    button.dataset.state = next;
    button.setAttribute("aria-pressed", String(next === "armed" || next === "paused" || next === "loading"));
    button.title = {
      off: "Hands-free off",
      loading: "Starting hands-free...",
      armed: `Hands-free on: say "${phrase}"`,
      paused: "Hands-free (paused while G.H.O.S.T. talks)",
      error: message || "Hands-free unavailable",
    }[next];
    if (indicator) {
      indicator.textContent =
        next === "armed" ? `Wake: "${phrase}"` :
        next === "paused" ? "Wake: paused" :
        next === "loading" ? "Wake: starting" : "";
      indicator.hidden = !indicator.textContent;
    }
  }

  function showProblem(message) {
    if (message === lastError) return; // don't repeat the same message
    lastError = message;
    addBubble("assistant", message, { error: true });
  }

  function fail(message) {
    stopAll();
    setState("error", message);
    showProblem(message);
    storage.set(WAKE_KEY, "off");
  }

  // ---------------------------------------------------------------------------
  // Microphone -> 16 kHz 16-bit audio chunks
  // ---------------------------------------------------------------------------
  async function startMic() {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
    const ctx = new (window.AudioContext || window.webkitAudioContext)();
    if (ctx.state === "suspended") await ctx.resume();
    const source = ctx.createMediaStreamSource(stream);
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    const mute = ctx.createGain();
    mute.gain.value = 0; // the processor must be connected to run, but we don't want to hear it
    source.connect(processor);
    processor.connect(mute);
    mute.connect(ctx.destination);

    const ratio = ctx.sampleRate / TARGET_RATE;
    processor.onaudioprocess = (e) => {
      if (paused || !ws || ws.readyState !== WebSocket.OPEN) return;
      const input = e.inputBuffer.getChannelData(0);
      // Downsample by averaging, and convert to 16-bit integers
      const outLength = Math.floor(input.length / ratio);
      for (let i = 0; i < outLength; i++) {
        const start = Math.floor(i * ratio);
        const end = Math.min(input.length, Math.floor((i + 1) * ratio));
        let sum = 0;
        for (let j = start; j < end; j++) sum += input[j];
        const s = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
        pending.push(s < 0 ? s * 0x8000 : s * 0x7fff);
      }
      while (pending.length >= CHUNK_SAMPLES) {
        ws.send(Int16Array.from(pending.splice(0, CHUNK_SAMPLES)).buffer);
      }
    };
    audio = { ctx, stream, source, processor, mute };
  }

  // Opening the mic takes a moment, and G.H.O.S.T. can go busy/idle quickly in a row.
  // So instead of opening/closing directly, we say whether we WANT the mic on, and
  // this one routine makes it so, one step at a time (never two mics at once).
  let micWanted = false;
  let micSyncing = false;
  async function syncMic() {
    if (micSyncing) return; // already running: it will pick up the latest wish
    micSyncing = true;
    try {
      while (true) {
        if (micWanted && !audio) await startMic();
        else if (!micWanted && audio) stopMic();
        else break;
      }
    } finally {
      micSyncing = false;
    }
  }

  function stopMic() {
    if (!audio) return;
    audio.processor.onaudioprocess = null;
    audio.source.disconnect();
    audio.processor.disconnect();
    audio.mute.disconnect();
    audio.stream.getTracks().forEach((t) => t.stop());
    audio.ctx.close().catch(() => {});
    audio = null;
    pending = [];
  }

  // ---------------------------------------------------------------------------
  // Connection to the server's wake word detector
  // ---------------------------------------------------------------------------
  function connect() {
    return new Promise((resolve, reject) => {
      const scheme = location.protocol === "https:" ? "wss" : "ws";
      const socket = new WebSocket(`${scheme}://${location.host}/wakeword/listen`);
      socket.binaryType = "arraybuffer";
      let settled = false;

      socket.onmessage = (e) => {
        let msg;
        try { msg = JSON.parse(e.data); } catch { return; }
        if (msg.event === "ready") {
          phrase = msg.phrase || phrase;
          settled = true;
          resolve(socket);
        } else if (msg.event === "error") {
          settled = true;
          reject(new Error(msg.detail));
        } else if (msg.event === "wake") {
          onWakeWord();
        }
      };
      socket.onerror = () => {
        if (!settled) { settled = true; reject(new Error("Couldn't connect to the wake word service.")); }
      };
      socket.onclose = () => {
        if (ws === socket) {
          ws = null;
          // Server restarted or connection dropped: quietly reconnect if still on
          if (state === "armed" || state === "paused") scheduleReconnect();
        }
      };
    });
  }

  function scheduleReconnect() {
    clearTimeout(reconnectTimer);
    reconnectTimer = setTimeout(async () => {
      if (state !== "armed" && state !== "paused") return;
      try {
        ws = await connect();
      } catch {
        scheduleReconnect();
      }
    }, 2000);
  }

  function stopAll() {
    clearTimeout(reconnectTimer);
    const socket = ws;
    ws = null;
    if (socket) socket.close();
    micWanted = false;
    stopMic(); // (if the mic is still opening, syncMic closes it once it's ready)
  }

  // ---------------------------------------------------------------------------
  // On / off
  // ---------------------------------------------------------------------------
  async function turnOn() {
    setState("loading");
    try {
      const config = await api("/wakeword/config");
      phrase = config.phrase || phrase;
      if (!config.available) {
        throw new Error("Hands-free isn't set up on this computer yet. Missing: " + config.missing.join(", ") +
          ". See backend/voice/wakeword_models/README.md.");
      }
      ws = await connect();
      paused = window.ghostVoice ? window.ghostVoice.mode() !== "idle" : false;
      micWanted = !paused; // if G.H.O.S.T. is busy, the mic opens once it's idle
      await syncMic();
      setState(paused ? "paused" : "armed");
      storage.set(WAKE_KEY, "on");
      lastError = "";
    } catch (err) {
      console.error(err);
      const text = String((err && err.message) || err);
      fail(/permission|notallowed/i.test(text)
        ? "Hands-free: microphone access is blocked. Allow it in the address bar and try again."
        : text);
    }
  }

  function turnOff() {
    stopAll();
    setState("off");
    storage.set(WAKE_KEY, "off");
  }

  // Heard the wake word
  function onWakeWord() {
    if (paused || busy) return;
    const mode = window.ghostVoice ? window.ghostVoice.mode() : "idle";
    if (mode !== "idle") return;
    acknowledgeChirp();
    setTimeout(() => window.ghostVoice && window.ghostVoice.listen(), 180);
  }

  // Short rising two-note chirp so you know it heard you
  function acknowledgeChirp() {
    try {
      const ctx = new (window.AudioContext || window.webkitAudioContext)();
      const t = ctx.currentTime + 0.01;
      [[880, 0], [1320, 0.08]].forEach(([freq, delay]) => {
        const o = ctx.createOscillator();
        const g = ctx.createGain();
        o.type = "sine";
        o.frequency.value = freq;
        g.gain.setValueAtTime(0.0001, t + delay);
        g.gain.exponentialRampToValueAtTime(0.18, t + delay + 0.01);
        g.gain.exponentialRampToValueAtTime(0.0001, t + delay + 0.12);
        o.connect(g);
        g.connect(ctx.destination);
        o.start(t + delay);
        o.stop(t + delay + 0.15);
      });
      setTimeout(() => ctx.close().catch(() => {}), 600);
    } catch { /* sound is optional */ }
  }

  // While G.H.O.S.T. is listening or talking, fully close the hands-free mic.
  // That way it can't wake itself, and laptops don't switch their speakers into
  // "voice call" mode (which makes G.H.O.S.T.'s voice sound different).
  // Once G.H.O.S.T. is idle again, reopen the mic and start fresh.
  document.addEventListener("ghost:voice-mode", async (e) => {
    if (state !== "armed" && state !== "paused") return;
    if (e.detail === "idle") {
      paused = false;
      micWanted = true;
      setState("armed");
      pending = [];
      if (ws && ws.readyState === WebSocket.OPEN) ws.send("reset");
      try {
        await syncMic();
      } catch {
        fail("Hands-free: couldn't reopen the microphone. Turn hands-free off and on again.");
      }
    } else {
      paused = true;
      micWanted = false;
      setState("paused");
      syncMic();
    }
  });

  button.addEventListener("click", () => {
    if (state === "off" || state === "error") turnOn();
    else if (state !== "loading") turnOff();
  });

  // Hands-free stays on between visits. Browsers need a click before using audio,
  // so it re-arms on the first click or key press on the page.
  setState("off");
  if (storage.get(WAKE_KEY) === "on") {
    const resume = () => {
      document.removeEventListener("pointerdown", resume, true);
      document.removeEventListener("keydown", resume, true);
      if (state === "off") turnOn();
    };
    document.addEventListener("pointerdown", resume, true);
    document.addEventListener("keydown", resume, true);
  }
})();
