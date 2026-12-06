// G.H.O.S.T. - voice
// Works in any browser (Chrome, Edge, Opera, Firefox, Safari):
//   1. Records your voice in the browser and stops automatically when you stop talking
//   2. POST /voice/transcribe  -> Gemini turns the audio into text
//   3. POST /chat              -> G.H.O.S.T. replies (same as typing)
//   4. POST /voice/speak       -> Gemini speaks the reply in a natural voice
// If the voice service is unavailable, it falls back to the browser's built-in voice.
//
// Click the mic to talk. Click again (or press Escape) to stop listening or stop G.H.O.S.T. talking.

(function voice() {
  // ----- Settings -----------------------------------------------------------
  const VOICE_EFFECTS = true;     // light "AI companion" shimmer on the voice; false = plain voice
  const SAMPLE_RATE = 16000;      // recording quality sent to Gemini (16 kHz is plenty for speech)
  const SILENCE_MS = 1300;        // stop recording after this much silence once you've spoken
  const NO_SPEECH_MS = 7000;      // give up if you don't say anything for this long
  const MAX_RECORD_MS = 30000;    // hard limit per message

  const micBtn = document.getElementById("mic-btn");

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    micBtn.disabled = true;
    micBtn.title = "Voice needs a newer browser (and http://127.0.0.1 or https)";
    return;
  }
  micBtn.disabled = false;
  micBtn.title = "Talk to G.H.O.S.T.";

  let mode = "idle"; // idle | listening | transcribing | sending | speaking
  let audioCtx = null;
  let rec = null;        // current recording session
  let playback = null;   // currently playing audio
  let levelFrame = null;

  function getAudioContext() {
    if (!audioCtx) audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume();
    return audioCtx;
  }

  // ---------------------------------------------------------------------------
  // UI
  // ---------------------------------------------------------------------------
  function setMode(next) {
    mode = next;
    micBtn.classList.toggle("active", next === "listening");
    micBtn.classList.toggle("speaking", next === "speaking");
    statusEye.classList.toggle("reactive", next === "listening" || next === "speaking");
    if (next === "listening") setStatus("listening");
    else if (next === "transcribing") setStatus("transcribing");
    else if (next === "speaking") setStatus("speaking");
    else if (next === "idle" && !busy) setStatus("online");
    if (next !== "listening" && next !== "speaking") setLevel(0);
  }

  // Makes the core pulse with the actual volume (0..1)
  function setLevel(level) {
    statusEye.style.setProperty("--level", Math.min(1, level).toFixed(3));
  }

  function watchLevel(analyser) {
    const data = new Uint8Array(analyser.fftSize);
    cancelAnimationFrame(levelFrame);
    const loop = () => {
      analyser.getByteTimeDomainData(data);
      let sum = 0;
      for (let i = 0; i < data.length; i++) {
        const v = (data[i] - 128) / 128;
        sum += v * v;
      }
      setLevel(Math.sqrt(sum / data.length) * 4);
      levelFrame = requestAnimationFrame(loop);
    };
    loop();
  }

  function stopWatchingLevel() {
    cancelAnimationFrame(levelFrame);
    setLevel(0);
  }

  function voiceError(message) {
    setMode("idle");
    setStatus("error");
    addBubble("assistant", message, { error: true });
  }

  // ---------------------------------------------------------------------------
  // Recording (raw audio -> WAV, with automatic stop on silence)
  // ---------------------------------------------------------------------------
  async function startListening() {
    if (busy) return;
    stopSpeaking();
    const ctx = getAudioContext();

    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch {
      return voiceError("Microphone access is blocked. Allow it in the browser's address bar and try again.");
    }

    const source = ctx.createMediaStreamSource(stream);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    const processor = ctx.createScriptProcessor(4096, 1, 1);
    const mute = ctx.createGain();
    mute.gain.value = 0; // processor must connect to the output to run, but we don't want to hear ourselves

    source.connect(analyser);
    source.connect(processor);
    processor.connect(mute);
    mute.connect(ctx.destination);

    rec = {
      stream, source, processor, mute,
      chunks: [],
      startedAt: performance.now(),
      lastVoiceAt: 0,
      heardSpeech: false,
      noiseFloor: 0.01,
      calibrating: true,
    };

    processor.onaudioprocess = (e) => {
      if (!rec) return;
      const samples = e.inputBuffer.getChannelData(0);
      rec.chunks.push(new Float32Array(samples));

      // Volume of this chunk
      let sum = 0;
      for (let i = 0; i < samples.length; i++) sum += samples[i] * samples[i];
      const rms = Math.sqrt(sum / samples.length);
      const now = performance.now();
      const elapsed = now - rec.startedAt;

      // First ~0.3s: learn how loud the room is
      if (rec.calibrating) {
        rec.noiseFloor = Math.max(rec.noiseFloor, rms);
        if (elapsed > 300) rec.calibrating = false;
        return;
      }

      const threshold = Math.max(0.015, rec.noiseFloor * 2.5);
      if (rms > threshold) {
        rec.heardSpeech = true;
        rec.lastVoiceAt = now;
      }

      if (rec.heardSpeech && now - rec.lastVoiceAt > SILENCE_MS) stopListening(false);
      else if (!rec.heardSpeech && elapsed > NO_SPEECH_MS) stopListening(true, "I didn't hear anything. Click the mic and try again.");
      else if (elapsed > MAX_RECORD_MS) stopListening(false);
    };

    setMode("listening");
    watchLevel(analyser);
  }

  function endRecording() {
    if (!rec) return null;
    const { stream, source, processor, mute, chunks, heardSpeech } = rec;
    processor.onaudioprocess = null;
    source.disconnect();
    processor.disconnect();
    mute.disconnect();
    stream.getTracks().forEach((t) => t.stop());
    rec = null;
    stopWatchingLevel();
    return { chunks, heardSpeech, rate: audioCtx.sampleRate };
  }

  async function stopListening(cancel, message) {
    const recording = endRecording();
    if (!recording) return;

    if (cancel || !recording.heardSpeech) {
      setMode("idle");
      if (message) addBubble("assistant", message, { error: true });
      return;
    }

    const wav = encodeWav(recording.chunks, recording.rate, SAMPLE_RATE);
    setMode("transcribing");

    let text;
    try {
      const res = await fetch("/voice/transcribe", {
        method: "POST",
        headers: { "Content-Type": "audio/wav" },
        body: wav,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.detail || "Couldn't understand the audio.");
      text = data.text;
    } catch (err) {
      return voiceError(err.message);
    }

    setMode("sending");
    const reply = await sendMessage(text, "voice");
    if (reply) speak(reply);
    else setMode("idle");
  }

  // Combine recorded chunks, downsample to 16 kHz, and build a WAV file
  function encodeWav(chunks, inputRate, outputRate) {
    const length = chunks.reduce((n, c) => n + c.length, 0);
    const input = new Float32Array(length);
    let offset = 0;
    for (const c of chunks) { input.set(c, offset); offset += c.length; }

    const ratio = inputRate / outputRate;
    const outLength = Math.floor(length / ratio);
    const pcm = new Int16Array(outLength);
    for (let i = 0; i < outLength; i++) {
      // average the samples that fall into this output sample (simple low-pass)
      const start = Math.floor(i * ratio);
      const end = Math.min(length, Math.floor((i + 1) * ratio));
      let sum = 0;
      for (let j = start; j < end; j++) sum += input[j];
      const s = Math.max(-1, Math.min(1, sum / Math.max(1, end - start)));
      pcm[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
    }

    const buffer = new ArrayBuffer(44 + pcm.length * 2);
    const view = new DataView(buffer);
    const writeStr = (pos, str) => { for (let i = 0; i < str.length; i++) view.setUint8(pos + i, str.charCodeAt(i)); };
    writeStr(0, "RIFF");
    view.setUint32(4, 36 + pcm.length * 2, true);
    writeStr(8, "WAVE");
    writeStr(12, "fmt ");
    view.setUint32(16, 16, true);
    view.setUint16(20, 1, true);              // PCM
    view.setUint16(22, 1, true);              // mono
    view.setUint32(24, outputRate, true);
    view.setUint32(28, outputRate * 2, true); // byte rate
    view.setUint16(32, 2, true);              // block align
    view.setUint16(34, 16, true);             // bits per sample
    writeStr(36, "data");
    view.setUint32(40, pcm.length * 2, true);
    new Int16Array(buffer, 44).set(pcm);
    return new Blob([buffer], { type: "audio/wav" });
  }

  // ---------------------------------------------------------------------------
  // Speaking (Gemini voice + light effects, browser voice as backup)
  // ---------------------------------------------------------------------------
  // "G.H.O.S.T." -> "Ghost" so it's spoken as a word, not spelled out (screen text is unchanged)
  function forSpeech(text) {
    return text.replace(/\bG\.?H\.?O\.?S\.?T\b\.?/g, (match, offset) => {
      const rest = text.slice(offset + match.length).trimStart();
      const endsSentence = match.endsWith(".") && (!rest || /^[A-Z]/.test(rest));
      return endsSentence ? "Ghost." : "Ghost";
    });
  }

  async function speak(text) {
    text = forSpeech(text);
    setMode("speaking");
    try {
      const res = await fetch("/voice/speak", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) throw new Error("voice service unavailable");
      if (mode !== "speaking") return; // user cancelled while it was loading

      const blob = await res.blob();
      if (mode !== "speaking") return;
      playAudio(getAudioContext(), blob);
    } catch {
      if (mode === "speaking") speakWithBrowser(text);
    }
  }

  // Plays G.H.O.S.T.'s voice through the effects chain. An <audio> element is used so the
  // speaking speed from settings can change without changing the pitch.
  function playAudio(ctx, blob) {
    const url = URL.createObjectURL(blob);
    const audio = new Audio(url);
    audio.preservesPitch = true;
    audio.webkitPreservesPitch = true;
    audio.defaultPlaybackRate = speakingRate();
    audio.playbackRate = speakingRate();

    const source = ctx.createMediaElementSource(audio);
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 1024;
    const output = VOICE_EFFECTS ? buildVoiceEffects(ctx, source) : source;
    output.connect(analyser);
    analyser.connect(ctx.destination);

    let finished = false;
    function cleanup() {
      if (finished) return;
      finished = true;
      if (output.stopEffects) output.stopEffects();
      source.disconnect();
      analyser.disconnect();
      URL.revokeObjectURL(url);
      stopWatchingLevel();
      if (playback && playback.audio === audio) playback = null;
      if (mode === "speaking") setMode("idle");
    }

    playback = { audio, stop: () => { audio.pause(); cleanup(); } };
    audio.onended = cleanup;
    audio.onerror = cleanup;
    audio.play().then(() => watchLevel(analyser)).catch(cleanup);
  }

  // Subtle companion-bot character: clean voice + slight shimmer + tiny room echo.
  // Kept light on purpose so the voice still sounds natural.
  function buildVoiceEffects(ctx, input) {
    const out = ctx.createGain();

    // Clean up low rumble and add a little presence/clarity
    const highpass = ctx.createBiquadFilter();
    highpass.type = "highpass";
    highpass.frequency.value = 110;
    const presence = ctx.createBiquadFilter();
    presence.type = "peaking";
    presence.frequency.value = 3200;
    presence.Q.value = 0.9;
    presence.gain.value = 2.5;
    input.connect(highpass);
    highpass.connect(presence);

    // Dry (natural) voice
    const dry = ctx.createGain();
    dry.gain.value = 1;
    presence.connect(dry);
    dry.connect(out);

    // Shimmer: a very short, slowly wobbling copy of the voice (chorus)
    const chorus = ctx.createDelay(0.05);
    chorus.delayTime.value = 0.012;
    const lfo = ctx.createOscillator();
    lfo.frequency.value = 0.9;
    const lfoDepth = ctx.createGain();
    lfoDepth.gain.value = 0.0018;
    lfo.connect(lfoDepth);
    lfoDepth.connect(chorus.delayTime);
    lfo.start();
    const chorusMix = ctx.createGain();
    chorusMix.gain.value = 0.22;
    presence.connect(chorus);
    chorus.connect(chorusMix);
    chorusMix.connect(out);

    // Tiny echo, like the sound is coming from a small device
    const echo = ctx.createDelay(0.5);
    echo.delayTime.value = 0.075;
    const echoMix = ctx.createGain();
    echoMix.gain.value = 0.09;
    presence.connect(echo);
    echo.connect(echoMix);
    echoMix.connect(out);

    out.stopEffects = () => { try { lfo.stop(); } catch { /* already stopped */ } };
    return out;
  }

  // Backup: the browser's built-in voice, preferring the most natural one available
  function speakWithBrowser(text) {
    const synth = window.speechSynthesis;
    if (!synth) return setMode("idle");
    synth.cancel();
    const voices = synth.getVoices().filter((v) => v.lang && v.lang.startsWith("en"));
    const voice =
      voices.find((v) => /natural/i.test(v.name)) ||          // Edge "Natural" voices
      voices.find((v) => /online/i.test(v.name)) ||
      voices.find((v) => /google/i.test(v.name)) ||
      voices[0];
    const utterance = new SpeechSynthesisUtterance(text);
    if (voice) utterance.voice = voice;
    utterance.rate = speakingRate();
    utterance.onend = () => { if (mode === "speaking") setMode("idle"); };
    utterance.onerror = () => { if (mode === "speaking") setMode("idle"); };
    playback = { stop: () => synth.cancel() };
    synth.speak(utterance);
  }

  function stopSpeaking() {
    if (playback) {
      playback.stop();
      playback = null;
    }
    window.speechSynthesis && window.speechSynthesis.cancel();
    stopWatchingLevel();
    if (mode === "speaking") setMode("idle");
  }

  // ---------------------------------------------------------------------------
  // Controls
  // ---------------------------------------------------------------------------
  micBtn.addEventListener("click", () => {
    getAudioContext(); // browsers only allow audio after a click
    if (mode === "listening") stopListening(false);
    else if (mode === "speaking") stopSpeaking();
    else if (mode === "idle") startListening();
  });

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (mode === "listening") stopListening(true);
    else if (mode === "speaking") stopSpeaking();
  });

  newChatBtn.addEventListener("click", () => {
    if (mode === "listening") stopListening(true);
    if (mode === "speaking") stopSpeaking();
  });
})();