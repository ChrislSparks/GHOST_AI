// G.H.O.S.T. - settings page
// Loads the choices (GET /settings/options) and current values (GET /settings),
// lets you change them, preview voices, and saves with PUT /settings.

const form = document.getElementById("settings-form");
const nameInput = document.getElementById("display-name");
const voiceGrid = document.getElementById("voice-grid");
const styleGrid = document.getElementById("style-grid");
const lengthGrid = document.getElementById("length-grid");
const lengthHelp = document.getElementById("length-help");
const rateInput = document.getElementById("speaking-rate");
const rateOut = document.getElementById("rate-out");
const saveBtn = document.getElementById("save-btn");
const resetBtn = document.getElementById("reset-btn");
const saveState = document.getElementById("save-state");
const formError = document.getElementById("form-error");

const DEFAULTS = {
  display_name: "User",
  voice_name: null,
  speaking_rate: 1.0,
  response_style: "balanced",
  response_length: "medium",
};
const DEFAULT_VOICE = "Puck"; // used by the server when voice_name is empty
const PREVIEW_LINE = "Hey, I'm Ghost. This is how I'll sound when I talk to you.";

let options = null;
let saved = null;   // what's on the server
let draft = null;   // what's on screen
let previewAudio = null;

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function isDirty() {
  return JSON.stringify(saved) !== JSON.stringify(draft);
}

function setSaveState(text, kind = "") {
  saveState.textContent = text;
  saveState.dataset.kind = kind;
}

function refreshDirty() {
  const dirty = isDirty();
  saveBtn.disabled = !dirty;
  if (dirty) setSaveState("Unsaved changes", "dirty");
  else setSaveState("All changes saved", "ok");
}

function showError(message) {
  formError.textContent = message;
  formError.hidden = !message;
}

function labelFor(list, id) {
  const item = list.find((x) => x.id === id);
  return item ? item.label : id;
}

function updateReadouts(s) {
  document.getElementById("ro-voice").textContent = s.voice_name || DEFAULT_VOICE;
  document.getElementById("ro-speed").textContent = Number(s.speaking_rate).toFixed(2) + "×";
  document.getElementById("ro-style").textContent = labelFor(options.styles, s.response_style);
  document.getElementById("ro-length").textContent = labelFor(options.lengths, s.response_length);
}

// ---------------------------------------------------------------------------
// Building the choices
// ---------------------------------------------------------------------------
function buildVoices() {
  voiceGrid.replaceChildren();
  options.voices.forEach((v) => {
    const card = el("div", "voice-card");
    card.dataset.voice = v.id;
    card.setAttribute("role", "radio");
    card.tabIndex = 0;

    const text = el("div", "voice-text");
    text.append(el("span", "voice-name", v.label), el("span", "voice-desc", v.description));
    if (v.id === DEFAULT_VOICE) text.append(el("span", "voice-default", "Default"));

    const play = el("button", "voice-play");
    play.type = "button";
    play.title = `Preview ${v.label}`;
    play.setAttribute("aria-label", `Preview ${v.label}`);
    play.innerHTML = '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path fill="currentColor" d="M8 5v14l11-7z"/></svg>';
    play.addEventListener("click", (e) => { e.stopPropagation(); previewVoice(v.id, play); });

    card.append(text, play);
    const choose = () => {
      // Picking the default voice stores "no preference" so it follows the server default
      draft.voice_name = v.id === DEFAULT_VOICE ? null : v.id;
      renderSelection();
    };
    card.addEventListener("click", choose);
    card.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(); }
    });
    voiceGrid.appendChild(card);
  });
}

function buildChoices(container, list, field, className) {
  container.replaceChildren();
  list.forEach((item) => {
    const btn = el("button", className);
    btn.type = "button";
    btn.dataset.value = item.id;
    btn.setAttribute("role", "radio");
    if (className === "choice-card") {
      btn.append(el("span", "choice-title", item.label), el("span", "choice-desc", item.description));
    } else {
      btn.textContent = item.label;
    }
    btn.addEventListener("click", () => {
      draft[field] = item.id;
      renderSelection();
    });
    container.appendChild(btn);
  });
}

// ---------------------------------------------------------------------------
// Showing the current draft
// ---------------------------------------------------------------------------
function renderSelection() {
  if (document.activeElement !== nameInput) nameInput.value = draft.display_name;

  const activeVoice = draft.voice_name || DEFAULT_VOICE;
  voiceGrid.querySelectorAll(".voice-card").forEach((card) => {
    const on = card.dataset.voice === activeVoice;
    card.classList.toggle("selected", on);
    card.setAttribute("aria-checked", String(on));
  });

  rateInput.value = draft.speaking_rate;
  rateOut.textContent = Number(draft.speaking_rate).toFixed(2) + "×";

  [[styleGrid, "response_style"], [lengthGrid, "response_length"]].forEach(([grid, field]) => {
    grid.querySelectorAll("button").forEach((b) => {
      const on = b.dataset.value === draft[field];
      b.classList.toggle("selected", on);
      b.setAttribute("aria-checked", String(on));
    });
  });
  const length = options.lengths.find((l) => l.id === draft.response_length);
  lengthHelp.textContent = length ? length.description : "";

  refreshDirty();
}

// ---------------------------------------------------------------------------
// Voice preview
// ---------------------------------------------------------------------------
function stopPreview() {
  if (previewAudio) {
    previewAudio.pause();
    URL.revokeObjectURL(previewAudio.src);
    previewAudio = null;
  }
  voiceGrid.querySelectorAll(".voice-play").forEach((b) => b.classList.remove("loading", "playing"));
  document.getElementById("status-eye").dataset.state = "online";
}

async function previewVoice(voice, button) {
  const wasPlaying = button.classList.contains("playing") || button.classList.contains("loading");
  stopPreview();
  if (wasPlaying) return; // second click stops it

  button.classList.add("loading");
  document.getElementById("status-eye").dataset.state = "thinking";
  try {
    const res = await fetch("/voice/speak", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: PREVIEW_LINE, voice }),
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.detail || "Voice preview unavailable");
    }
    const blob = await res.blob();
    if (!button.classList.contains("loading")) return; // stopped while loading

    const audio = new Audio(URL.createObjectURL(blob));
    audio.preservesPitch = true;
    audio.webkitPreservesPitch = true;
    audio.defaultPlaybackRate = Number(draft.speaking_rate);
    audio.playbackRate = Number(draft.speaking_rate);
    audio.onended = stopPreview;
    previewAudio = audio;
    button.classList.remove("loading");
    button.classList.add("playing");
    document.getElementById("status-eye").dataset.state = "speaking";
    await audio.play();
  } catch (err) {
    stopPreview();
    showError(err.message || "Voice preview unavailable. Gemini may be busy, try again in a moment.");
  }
}

// ---------------------------------------------------------------------------
// Saving
// ---------------------------------------------------------------------------
async function save() {
  showError("");
  const name = nameInput.value.trim();
  if (!name) {
    showError("Display name can't be empty.");
    nameInput.focus();
    return;
  }
  draft.display_name = name;

  saveBtn.disabled = true;
  setSaveState("Saving", "dirty");
  try {
    const result = await api("/settings", { method: "PUT", body: JSON.stringify(draft) });
    saved = { ...result };
    draft = { ...result };
    saveSettingsCache(result); // shared with the chat page
    updateReadouts(result);
    renderSelection();
    setSaveState("Saved", "ok");
    document.getElementById("console").classList.add("saved-flash");
    setTimeout(() => document.getElementById("console").classList.remove("saved-flash"), 700);
  } catch (err) {
    showError(err.message || "Couldn't save settings.");
    refreshDirty();
  }
}

form.addEventListener("submit", (e) => {
  e.preventDefault();
  if (isDirty()) save();
});

// Ctrl+S / Cmd+S saves
document.addEventListener("keydown", (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
    e.preventDefault();
    if (isDirty()) save();
  }
});

nameInput.addEventListener("input", () => {
  draft.display_name = nameInput.value.trim() || "";
  showError("");
  refreshDirty();
});

rateInput.addEventListener("input", () => {
  draft.speaking_rate = Number(rateInput.value);
  rateOut.textContent = draft.speaking_rate.toFixed(2) + "×";
  if (previewAudio) previewAudio.playbackRate = draft.speaking_rate;
  refreshDirty();
});

resetBtn.addEventListener("click", () => {
  draft = { ...DEFAULTS };
  showError("");
  renderSelection();
});

// Warn before leaving with unsaved changes
window.addEventListener("beforeunload", (e) => {
  if (draft && saved && isDirty()) {
    e.preventDefault();
    e.returnValue = "";
  }
});

// ---------------------------------------------------------------------------
// Interface: startup sound (stored in this browser, applies immediately)
// ---------------------------------------------------------------------------
const startupSwitch = document.getElementById("startup-sound");
const testStartup = document.getElementById("test-startup");

function renderStartupSwitch() {
  const on = startupSoundEnabled();
  startupSwitch.setAttribute("aria-checked", String(on));
  startupSwitch.classList.toggle("on", on);
}

startupSwitch.addEventListener("click", () => {
  const on = !startupSoundEnabled();
  storage.set(STARTUP_SOUND_KEY, on ? "on" : "off");
  renderStartupSwitch();
});

const styleButtons = document.querySelectorAll("#sound-style .seg-btn");
const styleHelp = document.getElementById("sound-style-help");
const STYLE_DESCRIPTIONS = {
  reactor: "Reactor: an energy core spins up, crackles, and locks in with a heavy thump and a glowing hum.",
  classic: "Classic: a sci-fi power-up sweep with a bright chime.",
};

function renderStyle() {
  const current = startupStyle();
  styleButtons.forEach((b) => {
    const on = b.dataset.value === current;
    b.classList.toggle("selected", on);
    b.setAttribute("aria-checked", String(on));
  });
  styleHelp.textContent = STYLE_DESCRIPTIONS[current];
}

styleButtons.forEach((b) => b.addEventListener("click", () => {
  storage.set(STARTUP_STYLE_KEY, b.dataset.value);
  renderStyle();
  playStartupWithGreeting(fetchGreeting()); // preview the style you just picked
}));

testStartup.addEventListener("click", () => playStartupWithGreeting(fetchGreeting()));

const bootVoiceSwitch = document.getElementById("boot-voice");
function renderBootVoiceSwitch() {
  const on = bootVoiceEnabled();
  bootVoiceSwitch.setAttribute("aria-checked", String(on));
  bootVoiceSwitch.classList.toggle("on", on);
}
bootVoiceSwitch.addEventListener("click", () => {
  storage.set(BOOT_VOICE_KEY, bootVoiceEnabled() ? "off" : "on");
  renderBootVoiceSwitch();
});
renderBootVoiceSwitch();
renderStartupSwitch();
renderStyle();

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
(async function init() {
  try {
    [options, saved] = await Promise.all([api("/settings/options"), api("/settings")]);
  } catch (err) {
    setSaveState("Offline", "error");
    showError("Can't reach the server. Is it running?");
    return;
  }
  saved = {
    display_name: saved.display_name,
    voice_name: saved.voice_name,
    speaking_rate: saved.speaking_rate,
    response_style: saved.response_style,
    response_length: saved.response_length,
  };
  draft = { ...saved };
  rateInput.min = options.speaking_rate.min;
  rateInput.max = options.speaking_rate.max;

  buildVoices();
  buildChoices(styleGrid, options.styles, "response_style", "choice-card");
  buildChoices(lengthGrid, options.lengths, "response_length", "seg-btn");
  updateReadouts(saved);
  renderSelection();
})();

// Privacy and Data Control
const deleteDataBtn = document.getElementById("delete-data-btn");
const privacyStatus = document.getElementById("privacy-status");

deleteDataBtn.addEventListener("click", async () => {
  const confirmed = window.confirm(
    "Are you sure you want to delete your stored data? " +
    "This action cannot be undone."
  );

  if (!confirmed) {
    privacyStatus.textContent = "Deletion cancelled.";
    return;
  }

  deleteDataBtn.disabled = true;
  privacyStatus.textContent = "Deleting stored data...";

  try {
    const response = await fetch("/privacy/data", {
      method: "DELETE",
      headers: {
        "Content-Type": "application/json"
      },
      body: JSON.stringify({ confirm: true })
    });

    const result = await response.json();

    if (!response.ok || !result.success) {
      throw new Error(result.detail || "Deletion failed.");
    }

    saved = { ...DEFAULTS };
    draft = { ...DEFAULTS };
    saveSettingsCache(DEFAULTS);

    if (options) {
      updateReadouts(saved);
      renderSelection();
    }

    privacyStatus.style.color = "#00ff88";
    privacyStatus.textContent = "Stored data deleted successfully.";

  } catch (error) {
    privacyStatus.style.color = "#ff5555";
    privacyStatus.textContent = error.message;
  } finally {
    deleteDataBtn.disabled = false;
  }
});