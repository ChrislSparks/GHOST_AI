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

async function sendCommand(message) {
    if (busy) return;

    busy = true;
    sendButton.disabled = true;

    setCoreState("thinking");
    response.textContent = "Processing your request...";

    try {
        const body = {
            message: message,
            input_type: "text",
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
        response.textContent = data.reply;

        setCoreState("idle");

    } catch (error) {
        console.error(error);

        response.textContent =
            "Unable to complete your request. Please try again.";

        setCoreState("error");

    } finally {
        busy = false;
        sendButton.disabled = false;
    }
}

// Command Form

form.addEventListener("submit", event => {
    event.preventDefault();

    const message = input.value.trim();

    if (!message || busy) return;

    input.value = "";
    sendCommand(message);
});