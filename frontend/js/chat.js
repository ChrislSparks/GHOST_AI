// G.H.O.S.T. - chat page
// Sends messages to POST /chat and keeps the conversation_id so G.H.O.S.T. remembers context.

const CONVO_KEY = "ghost_conversation_id";

const chatLog = document.getElementById("chat-log");
const emptyState = document.getElementById("empty-state");
const form = document.getElementById("chat-form");
const input = document.getElementById("message-input");
const sendBtn = document.getElementById("send-btn");
const newChatBtn = document.getElementById("new-chat-btn");
const statusText = document.getElementById("status-text");
const statusEye = document.getElementById("status-eye");
const consoleEl = document.getElementById("console");
const readoutSession = document.getElementById("readout-session");
const readoutCount = document.getElementById("readout-count");
const readoutLatency = document.getElementById("readout-latency");

let conversationId = storage.get(CONVO_KEY);
let busy = false;

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------
function formatTime(date) {
  return date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function addBubble(role, text, { error = false, time = new Date(), decode = false } = {}) {
  emptyState.hidden = true;
  const bubble = document.createElement("div");
  bubble.className = `bubble ${role}${error ? " error" : ""}`;

  // Small header like "G.H.O.S.T.  10:42 AM"
  const label = document.createElement("span");
  label.className = "label";
  label.append(error ? "Signal lost" : role === "user" ? userLabel() : "G.H.O.S.T.");
  const stamp = document.createElement("time");
  stamp.textContent = formatTime(time);
  label.appendChild(stamp);

  const body = document.createElement("span");
  body.className = "text";
  bubble.append(label, body);
  chatLog.appendChild(bubble);

  // textContent only (never innerHTML), so replies can't inject HTML
  if (decode) {
    decodeText(body, text, scrollToBottom);
  } else {
    body.textContent = text;
  }
  scrollToBottom();
  updateReadouts();
  return bubble;
}

function showTyping() {
  emptyState.hidden = true;
  const bubble = document.createElement("div");
  bubble.className = "bubble assistant typing";
  bubble.innerHTML = '<span class="scan-label">Processing</span><span class="scan"></span>';
  chatLog.appendChild(bubble);
  scrollToBottom();
  return bubble;
}

function scrollToBottom() {
  chatLog.scrollTop = chatLog.scrollHeight;
}

function clearChat() {
  chatLog.querySelectorAll(".bubble").forEach((b) => b.remove());
  emptyState.hidden = false;
  updateReadouts();
}

function setStatus(state) {
  const labels = {
    online: "Online", thinking: "Processing", error: "Signal lost",
    listening: "Listening", transcribing: "Transcribing", speaking: "Speaking",
  };
  statusText.textContent = labels[state];
  statusEye.dataset.state = state === "transcribing" ? "thinking" : state;
  document.body.classList.toggle("is-thinking", state === "thinking" || state === "transcribing");
  document.body.classList.toggle("is-error", state === "error");
  document.body.classList.toggle("is-listening", state === "listening");
  document.body.classList.toggle("is-speaking", state === "speaking");
}

function setBusy(value) {
  busy = value;
  sendBtn.disabled = value;
  setStatus(value ? "thinking" : "online");
}

function updateReadouts() {
  readoutSession.textContent = conversationId ? "#" + String(conversationId).padStart(4, "0") : "----";
  readoutCount.textContent = chatLog.querySelectorAll(".bubble:not(.typing):not(.error)").length;
}

function glitch() {
  consoleEl.classList.remove("glitch");
  void consoleEl.offsetWidth; // restart the animation
  consoleEl.classList.add("glitch");
}

// ---------------------------------------------------------------------------
// Running tasks
// ---------------------------------------------------------------------------
const TASK_POLL_MS = 1500;
const TASK_GIVE_UP_MS = 5 * 60 * 1000;

// Checks on a started task until it finishes, then swaps the bubble text for the final result
function trackTask(taskId, bubble) {
  const body = bubble.querySelector(".text");
  const started = Date.now();
  bubble.classList.add("task-working");

  async function check() {
    // The user switched conversations, so stop checking (the popup still appears)
    if (!bubble.isConnected) return;

    try {
      const task = await api(`/tasks/${taskId}`);
      if (task.status === "completed" || task.status === "failed") {
        bubble.classList.remove("task-working");
        decodeText(body, task.message, scrollToBottom);
        // refresh the sidebar so its preview shows the final message
        document.dispatchEvent(new Event("ghost:conversation-changed"));
        return;
      }
    } catch {
      // a temporary network problem: try again on the next check
    }

    if (Date.now() - started < TASK_GIVE_UP_MS) {
      setTimeout(check, TASK_POLL_MS);
    } else {
      bubble.classList.remove("task-working");
    }
  }

  setTimeout(check, TASK_POLL_MS);
}

// ---------------------------------------------------------------------------
// Actions
// ---------------------------------------------------------------------------
// Returns G.H.O.S.T.'s reply text, or null if something went wrong.
// voice.js calls this with inputType "voice" and then speaks the reply.
// Returns G.H.O.S.T.'s reply text, or null if something went wrong.
// With { deferReply: true } (used for voice), the "processing" indicator stays up and the
// reply isn't shown yet: it returns { reply, reveal } and voice.js calls reveal() the moment
// G.H.O.S.T. starts speaking, so the text and the voice appear together.
async function sendMessage(text, inputType = "text", { deferReply = false } = {}) {
  if (busy || (typeof switchingConversation !== "undefined" && switchingConversation) || (typeof modifyingConversation !== "undefined" && modifyingConversation)
  ) {
      return null;
  }
  addBubble("user", text);
  const typing = showTyping();
  setBusy(true);
  const started = performance.now();

  try {
    const body = { message: text, input_type: inputType, timezone_offset_minutes: -new Date().getTimezoneOffset() };
    if (conversationId) body.conversation_id = Number(conversationId);

    const data = await api("/chat", { method: "POST", body: JSON.stringify(body) });

    readoutLatency.textContent = Math.round(performance.now() - started) + " ms";
    conversationId = String(data.conversation_id);
    document.dispatchEvent(new Event("ghost:conversation-changed"));
    const show = () => {
      typing.remove();
      const bubble = addBubble("assistant", data.reply, { decode: true });
      if (data.task_id) trackTask(data.task_id, bubble);
    };

    if (deferReply) {
      let shown = false;
      const reveal = () => {
        if (shown) return;
        shown = true;
        busy = false;               // let the user type again, but leave the status to voice.js
        sendBtn.disabled = false;
        show();
      };
      return { reply: data.reply, reveal };
    }

    setBusy(false);
    show();
    return data.reply;
  } catch (err) {
    typing.remove();
    if (err.status === 404) {
      // Saved conversation no longer exists (database was reset): start fresh
      conversationId = null;
      storage.remove(CONVO_KEY);
    }
    setBusy(false);
    setStatus("error");
    glitch();
    addBubble("assistant", err.message || "Something went wrong.", { error: true });
    return null;
  }
}

async function loadHistory() {
  if (!conversationId) return updateReadouts();
  try {
    const data = await api(`/conversations/${conversationId}`);
    data.messages.forEach((m) => {
      // Backend stores UTC without a "Z", so add it before converting to local time
      const t = new Date(m.created_at.endsWith("Z") ? m.created_at : m.created_at + "Z");
      addBubble(m.role, m.content, { time: isNaN(t) ? new Date() : t });
    });
  } catch {
    conversationId = null;
    storage.remove(CONVO_KEY);
  }
  updateReadouts();
}

function startNewChat() {
    conversationId = null;
    storage.remove(CONVO_KEY);
    clearChat();
    setStatus("online");
    readoutLatency.textContent = "-- ms";
    document.dispatchEvent(new Event("ghost:conversation-changed"));
    input.focus();
}

// ---------------------------------------------------------------------------
// Events
// ---------------------------------------------------------------------------
form.addEventListener("submit", (e) => {
  e.preventDefault();
  const text = input.value.trim();
  if (!text || busy) return;
  input.value = "";
  autoResize();
  sendMessage(text);
});

// Enter sends, Shift+Enter makes a new line
input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    form.requestSubmit();
  }
});

function autoResize() {
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 160) + "px";
}
input.addEventListener("input", autoResize);

newChatBtn.addEventListener("click", () => {
    if (typeof conversationLocked === "function" && conversationLocked()) 
      return;
    if (busy) return;
    startNewChat();
  });
loadHistory();
input.focus();

// When fresh settings arrive (e.g. display name changed), relabel your messages
document.addEventListener("ghost:settings", () => {
  chatLog.querySelectorAll(".bubble.user .label").forEach((label) => {
    if (label.firstChild && label.firstChild.nodeType === Node.TEXT_NODE) label.firstChild.textContent = userLabel();
  });
});