
// G.H.O.S.T. - AI Companion Controls
// Connects the companion sidebar to the existing
// voice engine and wake-word detection.

const handsfreeToggle =
    document.getElementById("handsfree-toggle");

const voiceToggle =
    document.getElementById("voice-toggle");

const wakeStatus =
    document.getElementById("wake-status");

const microphoneStatus =
    document.getElementById("microphone-status");

const microphoneLight =
    document.getElementById("microphone-light");

const originalWakeButton =
    document.getElementById("wake-btn");

const VOICE_RESPONSE_KEY = "ghost_voice_responses";


// --------------------------------------------------
// Toggle Appearance
// --------------------------------------------------

function updateToggle(button, enabled) {
    button.setAttribute(
        "aria-pressed",
        String(enabled)
    );
}


// --------------------------------------------------
// Voice Response Preferences
// --------------------------------------------------

function voiceResponsesEnabled() {
    return storage.get(VOICE_RESPONSE_KEY) !== "off";
}

updateToggle(
    voiceToggle,
    voiceResponsesEnabled()
);

voiceToggle.addEventListener("click", () => {

    const enabled = !voiceResponsesEnabled();

    storage.set(
        VOICE_RESPONSE_KEY,
        enabled ? "on" : "off"
    );

    updateToggle(voiceToggle, enabled);
});


// --------------------------------------------------
// Hands-Free Mode
// --------------------------------------------------

handsfreeToggle.addEventListener("click", () => {
    originalWakeButton.click();
});

function updateHandsfreeStatus() {

    const state =
        originalWakeButton.dataset.state || "off";

    const enabled = [
        "armed",
        "paused",
        "loading"
    ].includes(state);

    const labels = {
        off: "Disabled",
        loading: "Initializing...",
        armed: "Wake word active",
        paused: "Temporarily paused",
        error: "Unavailable"
    };

    updateToggle(handsfreeToggle, enabled);

    wakeStatus.textContent =
        labels[state] || "Unknown";

    handsfreeToggle.disabled =
        state === "loading";
}

// Monitor the original wake-word button.
// Both controls remain synchronized.

const wakeObserver = new MutationObserver(
    updateHandsfreeStatus
);

wakeObserver.observe(originalWakeButton, {
    attributes: true,
    attributeFilter: ["data-state"]
});

updateHandsfreeStatus();


// --------------------------------------------------
// Microphone Status
// --------------------------------------------------

function updateMicrophoneStatus(mode) {

    const labels = {
        idle: "Standby",
        listening: "Listening...",
        transcribing: "Transcribing...",
        sending: "Processing...",
        speaking: "Speaking..."
    };

    microphoneStatus.textContent =
        labels[mode] || "Standby";

    microphoneLight.dataset.state = mode;
}

document.addEventListener(
    "ghost:voice-mode",
    event => {
        updateMicrophoneStatus(event.detail);
    }
);

updateMicrophoneStatus(
    window.ghostVoice
        ? window.ghostVoice.mode()
        : "idle"
);
