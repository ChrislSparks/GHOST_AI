// G.H.O.S.T. - Command Center
// Controls dashboard states, clock and chat communication.

const core = document.getElementById("ai-core");
const coreStatus = document.getElementById("core-status");
const activityLog = document.getElementById("activity-log");
const response = document.getElementById("latest-response");

const form = document.getElementById("command-form");
const input = document.getElementById("command-input");
const sendButton = document.getElementById("send-command");

let conversationId = null;
let busy = false;

// AI States

const states = {
    idle: "AWAITING COMMAND",
    listening: "LISTENING",
    thinking: "PROCESSING REQUEST",
    speaking: "DELIVERING RESPONSE",
    executing: "EXECUTING ACTION",
    error: "SIGNAL LOST"
};

function setCoreState(state) {
    if (!(state in states)) return;

    core.dataset.state = state;
    coreStatus.textContent = states[state];

    activityLog.textContent =
        new Date().toLocaleTimeString() + " — " + states[state];
}

// Temporary State Testing

document.querySelectorAll("[data-mode]").forEach(button => {
    button.addEventListener("click", () => {
        if (!busy) setCoreState(button.dataset.mode);
    });
});

// Live Clock

function updateClock() {
    const now = new Date();

    document.getElementById("clock").textContent =
        now.toLocaleTimeString([], {
            hour: "2-digit",
            minute: "2-digit"
        });

    document.getElementById("date").textContent =
        now.toLocaleDateString([], {
            weekday: "long",
            month: "long",
            day: "numeric",
            year: "numeric"
        });
}

updateClock();
setInterval(updateClock, 1000);

// Backend Health Check

async function checkHealth() {
    const connection = document.querySelector(".connection");
    const status = document.getElementById("connection-status");

    try {
        const result = await fetch("/health");

        if (!result.ok) {
            throw new Error("Backend unavailable");
        }

        connection.classList.add("online");
        status.textContent = "ONLINE";

    } catch (error) {
        connection.classList.remove("online");
        status.textContent = "OFFLINE";
    }
}

checkHealth();
setInterval(checkHealth, 30000);

// Send Commands to G.H.O.S.T.

async function sendMessage(
    message,
    inputType = "text",
    { deferReply = false } = {}
) {
    if (busy) return null;

    busy = true;
    sendButton.disabled = true;

    // Track the total request processing time.
    const startTime = performance.now();

    setCoreState("thinking");
    response.textContent = "Processing your request...";

    try {
        const body = {
            message: message,
            input_type: inputType,
            timezone_offset_minutes:
                -new Date().getTimezoneOffset()
        };

        if (conversationId !== null) {
            body.conversation_id = conversationId;
        }

        const result = await fetch("/chat", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(body)
        });

        if (!result.ok) {
            if (result.status === 404) {
                conversationId = null;
            }

            throw new Error("Request failed: " + result.status);
        }

        const data = await result.json();
        conversationId = data.conversation_id;
        const elapsedTime = Math.round(performance.now() - startTime);
        const reveal = () => {
            response.textContent = data.reply;
        };

        if (deferReply) {
            return {
                reply: data.reply,
                reveal: reveal
            };
        }

        reveal();
        setCoreState("idle");
        // Display request latency in the system activity panel.
        activityLog.textContent =
            new Date().toLocaleTimeString() +
            " — RESPONSE COMPLETED IN " +
            elapsedTime + " ms";
        return data.reply;

    } catch (error) {
        console.error(error);

        response.textContent =
            "Unable to complete your request.";

        setCoreState("error");
        return null;

    } finally {
        busy = false;
        sendButton.disabled = false;
    }
}

// Command Form

form.addEventListener("submit", event => {
    event.preventDefault();

    const message = input.value.trim();

    if (!message || busy ||
    (window.ghostVoice &&
     window.ghostVoice.mode() !== "idle")) return;

    input.value = "";
    send(message);
});

// --------------------------------------------------
// Voice Engine Compatibility
// Connects the existing voice.js to the dashboard.
// --------------------------------------------------

const statusEye = core;
const newChatBtn = document.getElementById("new-chat-btn");

// Translate voice engine states into dashboard states.

function setStatus(state) {
    const stateMap = {
        online: "idle",
        listening: "listening",
        transcribing: "thinking",
        thinking: "thinking",
        speaking: "speaking",
        error: "error"
    };

    setCoreState(stateMap[state] || "idle");
}

// Display messages from the voice engine.

function addBubble(role, text, options = {}) {
    if (role === "assistant") {
        response.textContent = text;
    }

    if (options.error) {
        setCoreState("error");
    }
}

// Use the default speaking speed for now.

function speakingRate() {
    return 1.0;
}

// Reset the active conversation.

newChatBtn.addEventListener("click", () => {
    if (busy) return;

    conversationId = null;

    response.textContent =
        "New conversation initialized.";

    setCoreState("idle");
    input.focus();
});

// Prevent typed commands during voice activity.

document.addEventListener("ghost:voice-mode", event => {
    const mode = event.detail;

    sendButton.disabled = busy || mode !== "idle";

    if (mode === "transcribing" || mode === "sending") {
        setCoreState("thinking");
    }
});