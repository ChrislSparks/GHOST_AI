// G.H.O.S.T. - conversation log page
// Lists past conversations (GET /conversations), lets you search, read a full
// transcript, rename, delete, or continue a conversation in the chat page.

const CONVO_KEY = "ghost_conversation_id"; // same key chat.js uses for the active chat

const list = document.getElementById("log-list");
const empty = document.getElementById("log-empty");
const searchInput = document.getElementById("search");
const resultCount = document.getElementById("result-count");
const statLogs = document.getElementById("stat-logs");
const statMessages = document.getElementById("stat-messages");
const statVoice = document.getElementById("stat-voice");
const statSince = document.getElementById("stat-since");

let searchTimer = null;
let lastQuery = "";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function toDate(value) {
  // Backend stores UTC without a "Z", so add it before converting to local time
  return new Date(value.endsWith("Z") ? value : value + "Z");
}

function relativeTime(date) {
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return "just now";
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} hr ago`;
  const days = Math.round(hours / 24);
  if (days === 1) return "yesterday";
  if (days < 7) return `${days} days ago`;
  return date.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
}

function fullTime(date) {
  return date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text; // textContent only: messages can't inject HTML
  return node;
}

function activeId() {
  return storage.get(CONVO_KEY);
}

// ---------------------------------------------------------------------------
// Loading
// ---------------------------------------------------------------------------
async function loadStats() {
  try {
    const all = await api("/conversations");
    statLogs.textContent = all.length;
    statMessages.textContent = all.reduce((n, c) => n + c.message_count, 0);
    statVoice.textContent = all.reduce((n, c) => n + c.voice_count, 0);
    const oldest = all.reduce((min, c) => Math.min(min, toDate(c.created_at).getTime()), Infinity);
    statSince.textContent = isFinite(oldest)
      ? new Date(oldest).toLocaleDateString([], { month: "short", day: "numeric" })
      : "--";
  } catch {
    /* stats are optional */
  }
}

async function loadList(query = "") {
  lastQuery = query;
  try {
    const path = query ? `/conversations?q=${encodeURIComponent(query)}` : "/conversations";
    const conversations = await api(path);
    if (query !== lastQuery) return; // a newer search started while this one loaded
    render(conversations, query);
  } catch (err) {
    showEmpty("// Signal lost", "Can't load logs", err.message || "Is the server running?");
    resultCount.textContent = "Error";
  }
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------
function showEmpty(kicker, title, sub) {
  list.querySelectorAll(".log-entry").forEach((e) => e.remove());
  document.getElementById("log-empty-kicker").textContent = kicker;
  document.getElementById("log-empty-title").textContent = title;
  document.getElementById("log-empty-sub").textContent = sub;
  empty.hidden = false;
}

function render(conversations, query) {
  list.querySelectorAll(".log-entry").forEach((e) => e.remove());
  resultCount.textContent = `${conversations.length} ${conversations.length === 1 ? "entry" : "entries"}`;

  if (conversations.length === 0) {
    if (query) showEmpty("// No match", "Nothing found", `No conversations mention "${query}".`);
    else showEmpty("// Archive empty", "No logs yet", "Conversations you have with G.H.O.S.T. will appear here.");
    return;
  }
  empty.hidden = true;
  conversations.forEach((c, i) => list.appendChild(buildEntry(c, i)));
}

function buildEntry(c, index) {
  const entry = el("article", "log-entry");
  entry.dataset.id = c.conversation_id;
  entry.style.animationDelay = `${Math.min(index, 12) * 40}ms`;
  if (String(c.conversation_id) === activeId()) entry.classList.add("is-active");

  // ----- Header row (click to expand) -----
  const head = el("button", "log-head");
  head.type = "button";
  head.setAttribute("aria-expanded", "false");

  const idTag = el("span", "log-id", "#" + String(c.conversation_id).padStart(4, "0"));
  const main = el("span", "log-main");
  const title = el("span", "log-title", c.title || "Untitled");
  const preview = el("span", "log-preview", c.preview || "No messages");
  main.append(title, preview);

  const meta = el("span", "log-meta");
  const when = el("time", "log-when", relativeTime(toDate(c.last_activity)));
  when.title = fullTime(toDate(c.last_activity));
  const counts = el("span", "log-counts", `${c.message_count} msg`);
  if (c.voice_count > 0) counts.append(el("span", "log-voice", ` · ${c.voice_count} voice`));
  meta.append(when, counts);
  if (entry.classList.contains("is-active")) meta.prepend(el("span", "log-badge", "Active"));

  head.append(idTag, main, meta);
  head.addEventListener("click", () => toggle(entry, c));

  // ----- Expanded body -----
  const body = el("div", "log-body");
  body.hidden = true;

  entry.append(head, body);
  return entry;
}

async function toggle(entry, c) {
  const head = entry.querySelector(".log-head");
  const body = entry.querySelector(".log-body");
  const open = body.hidden;

  // Only one open at a time
  list.querySelectorAll(".log-entry.open").forEach((other) => {
    if (other !== entry) {
      other.classList.remove("open");
      other.querySelector(".log-body").hidden = true;
      other.querySelector(".log-head").setAttribute("aria-expanded", "false");
    }
  });

  entry.classList.toggle("open", open);
  body.hidden = !open;
  head.setAttribute("aria-expanded", String(open));
  if (!open || body.dataset.loaded) return;

  body.replaceChildren(el("div", "log-loading", "Decrypting transcript..."));
  try {
    const data = await api(`/conversations/${c.conversation_id}`);
    body.dataset.loaded = "1";
    body.replaceChildren(buildTranscript(data), buildActions(entry, c));
  } catch (err) {
    body.replaceChildren(el("div", "log-loading error", err.message || "Couldn't load this conversation."));
  }
}

function buildTranscript(data) {
  const transcript = el("div", "transcript");
  data.messages.forEach((m) => {
    const line = el("div", `t-line ${m.role}`);
    const label = el("span", "t-label", m.role === "user" ? "You" : "G.H.O.S.T.");
    if (m.input_type === "voice") label.append(el("span", "t-voice", " · voice"));
    const time = el("time", "t-time", toDate(m.created_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }));
    const text = el("p", "t-text", m.content);
    line.append(label, time, text);
    transcript.appendChild(line);
  });
  if (!data.messages.length) transcript.appendChild(el("p", "t-empty", "This conversation has no messages."));
  return transcript;
}

function buildActions(entry, c) {
  const actions = el("div", "log-actions");

  const resume = el("button", "btn-primary small", "Continue in chat");
  resume.type = "button";
  resume.addEventListener("click", () => {
    storage.set(CONVO_KEY, String(c.conversation_id));
    window.location.href = "/";
  });

  const rename = el("button", "btn-ghost", "Rename");
  rename.type = "button";
  rename.addEventListener("click", () => startRename(entry, c));

  const del = el("button", "btn-ghost danger", "Delete");
  del.type = "button";
  del.addEventListener("click", () => confirmDelete(entry, c, del));

  actions.append(resume, rename, del);
  return actions;
}

// ---------------------------------------------------------------------------
// Rename (inline, no pop-ups)
// ---------------------------------------------------------------------------
function startRename(entry, c) {
  const titleEl = entry.querySelector(".log-title");
  if (entry.querySelector(".rename-input")) return;

  const input = el("input", "rename-input");
  input.type = "text";
  input.maxLength = 200;
  input.value = titleEl.textContent;
  input.setAttribute("aria-label", "Conversation title");
  titleEl.replaceWith(input);
  input.focus();
  input.select();

  let done = false;
  async function finish(save) {
    if (done) return;
    done = true;
    const newTitle = input.value.trim();
    const restored = el("span", "log-title", titleEl.textContent);
    if (save && newTitle && newTitle !== titleEl.textContent) {
      try {
        const res = await api(`/conversations/${c.conversation_id}`, {
          method: "PATCH",
          body: JSON.stringify({ title: newTitle }),
        });
        restored.textContent = res.title;
        c.title = res.title;
      } catch {
        /* keep the old title */
      }
    }
    input.replaceWith(restored);
  }

  // Clicks inside the input shouldn't toggle the entry
  input.addEventListener("click", (e) => e.stopPropagation());
  input.addEventListener("keydown", (e) => {
    e.stopPropagation();
    if (e.key === "Enter") finish(true);
    if (e.key === "Escape") finish(false);
  });
  input.addEventListener("blur", () => finish(true));
}

// ---------------------------------------------------------------------------
// Delete (two-step confirm on the button itself)
// ---------------------------------------------------------------------------
function confirmDelete(entry, c, button) {
  if (button.dataset.armed) {
    deleteEntry(entry, c);
    return;
  }
  button.dataset.armed = "1";
  button.textContent = "Confirm delete";
  button.classList.add("armed");
  setTimeout(() => {
    if (!button.isConnected) return;
    delete button.dataset.armed;
    button.textContent = "Delete";
    button.classList.remove("armed");
  }, 3500);
}

async function deleteEntry(entry, c) {
  try {
    await api(`/conversations/${c.conversation_id}`, { method: "DELETE" });
  } catch (err) {
    if (err.status !== 404) return;
  }
  if (String(c.conversation_id) === activeId()) storage.remove(CONVO_KEY);
  entry.classList.add("removing");
  setTimeout(() => {
    entry.remove();
    loadStats();
    const remaining = list.querySelectorAll(".log-entry").length;
    resultCount.textContent = `${remaining} ${remaining === 1 ? "entry" : "entries"}`;
    if (remaining === 0) loadList(lastQuery);
  }, 280);
}

// ---------------------------------------------------------------------------
// Search
// ---------------------------------------------------------------------------
searchInput.addEventListener("input", () => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => loadList(searchInput.value.trim()), 250);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "/" && document.activeElement !== searchInput && !e.target.closest("input, textarea")) {
    e.preventDefault();
    searchInput.focus();
  }
});

// "New chat" link clears the active conversation first
document.getElementById("new-chat-link").addEventListener("click", () => storage.remove(CONVO_KEY));

loadStats();
loadList();
