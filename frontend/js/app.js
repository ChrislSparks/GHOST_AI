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
    const message = (data && data.detail) || `Request failed (${res.status})`;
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
