// G.H.O.S.T. - shared frontend helpers
// Every page can use api() to talk to the backend.

const API_BASE = ""; // same server that serves this page

async function api(path, options = {}) {
  const res = await fetch(API_BASE + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });

  let data = null;
  try {
    data = await res.json();
  } catch {
    // some responses have no body
  }

  if (!res.ok) {
    let message = (data && data.detail) || `Request failed (${res.status})`;
    // Validation errors come back as a list; show the first one's message
    if (Array.isArray(message)) message = (message[0] && message[0].msg || "Invalid request").replace(/^Value error, /, "");
    const error = new Error(typeof message === "string" ? message : "Invalid request");
    error.status = res.status;
    throw error;
  }
  return data;
}

// localStorage can fail in some browsers/private modes, so wrap it
const storage = {
  get(key) {
    try { return localStorage.getItem(key); } catch { return null; }
  },
  set(key, value) {
    try { localStorage.setItem(key, value); } catch { /* ignore */ }
  },
  remove(key) {
    try { localStorage.removeItem(key); } catch { /* ignore */ }
  },
};

// ---------------------------------------------------------------------------
// User settings (from the settings page), shared by every page.
// Cached so pages can use them instantly, then refreshed from the server.
// ---------------------------------------------------------------------------
const SETTINGS_KEY = "ghost_settings";

function readCachedSettings() {
  try { return JSON.parse(storage.get(SETTINGS_KEY)) || {}; } catch { return {}; }
}

let ghostSettings = readCachedSettings();

function saveSettingsCache(settings) {
  ghostSettings = settings;
  storage.set(SETTINGS_KEY, JSON.stringify(settings));
  document.dispatchEvent(new CustomEvent("ghost:settings", { detail: settings }));
}

api("/settings").then(saveSettingsCache).catch(() => { /* server offline: keep the cache */ });

// "You" unless the user set a display name
function userLabel() {
  const name = (ghostSettings.display_name || "").trim();
  return name && name.toLowerCase() !== "user" ? name : "You";
}

function speakingRate() {
  const rate = Number(ghostSettings.speaking_rate);
  return rate >= 0.5 && rate <= 2 ? rate : 1;
}
