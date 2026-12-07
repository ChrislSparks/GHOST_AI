
// G.H.O.S.T. - Conversation Sidebar
// Handles conversation history, search, selection,
// renaming, and deletion through the existing API.

const conversationList =
    document.getElementById("conversation-list");

const conversationSearch =
    document.getElementById("conversation-search");

let searchTimer;
let historyRequest = 0;
let switchingConversation = false;
let modifyingConversation = false;


// --------------------------------------------------
// Conversation Availability
// --------------------------------------------------

function conversationLocked() {
    return busy ||
        switchingConversation ||
        modifyingConversation ||
        (window.ghostVoice &&
         window.ghostVoice.mode() !== "idle");
}


// --------------------------------------------------
// Date Formatting
// --------------------------------------------------

function conversationDate(value) {
    const timestamp = /Z$|[+-]\d{2}:\d{2}$/.test(value)
        ? value
        : value + "Z";

    return new Date(timestamp);
}

function getDateGroup(value) {
    const date = conversationDate(value);
    const today = new Date();

    const yesterday = new Date();
    yesterday.setDate(yesterday.getDate() - 1);

    if (date.toDateString() === today.toDateString()) {
        return "Today";
    }

    if (date.toDateString() === yesterday.toDateString()) {
        return "Yesterday";
    }

    return "Earlier";
}


// --------------------------------------------------
// Load Conversations
// --------------------------------------------------

async function loadConversations() {
    const request = ++historyRequest;

    try {
        const query = conversationSearch.value.trim();

        const endpoint = query
            ? `/conversations?q=${encodeURIComponent(query)}`
            : "/conversations";

        const conversations = await api(endpoint);

        // Ignore outdated search results.
        if (request !== historyRequest) return;

        renderConversations(conversations);

    } catch (error) {
        if (request !== historyRequest) return;

        conversationList.textContent =
            "Unable to load conversations.";

        console.error(error);
    }
}


// --------------------------------------------------
// Render Conversation List
// --------------------------------------------------

function renderConversations(conversations) {
    conversationList.replaceChildren();

    if (conversations.length === 0) {
        const message = document.createElement("p");

        message.className = "sidebar-empty";
        message.textContent = "No conversations found.";

        conversationList.appendChild(message);
        return;
    }

    let currentGroup = null;

    conversations.forEach(conversation => {
        const group = getDateGroup(
            conversation.last_activity
        );

        if (group !== currentGroup) {
            const heading = document.createElement("h3");

            heading.className = "conversation-group";
            heading.textContent = group;

            conversationList.appendChild(heading);

            currentGroup = group;
        }

        conversationList.appendChild(
            createConversationItem(conversation)
        );
    });
}


// --------------------------------------------------
// Create Conversation Item
// --------------------------------------------------

function createConversationItem(conversation) {
    const item = document.createElement("div");

    item.className = "conversation-item";

    const id = String(conversation.conversation_id);

    if (id === String(conversationId)) {
        item.classList.add("active");
    }

    // Conversation selection button
    const selectButton = document.createElement("button");

    selectButton.type = "button";
    selectButton.className = "conversation-select";

    const title = document.createElement("span");

    title.className = "conversation-title";
    title.textContent =
        conversation.title || "Untitled conversation";

    const preview = document.createElement("span");

    preview.className = "conversation-preview";
    preview.textContent =
        conversation.preview || "No messages";

    selectButton.append(title, preview);

    selectButton.addEventListener("click", () => {
        openConversation(id);
    });

    // Conversation action buttons
    const actions = document.createElement("div");

    actions.className = "conversation-actions";

    const renameButton = document.createElement("button");

    renameButton.type = "button";
    renameButton.textContent = "✎";
    renameButton.title = "Rename conversation";
    renameButton.setAttribute("aria-label", "Rename conversation");

    renameButton.addEventListener("click", () => {
        renameConversation(id, conversation.title);
    });

    const deleteButton = document.createElement("button");

    deleteButton.type = "button";
    deleteButton.textContent = "×";
    deleteButton.title = "Delete conversation";
    deleteButton.setAttribute("aria-label", "Delete conversation");

    deleteButton.className = "delete-conversation";

    deleteButton.addEventListener("click", () => {
        deleteConversation(id);
    });

    actions.append(renameButton, deleteButton);
    item.append(selectButton, actions);

    return item;
}


// --------------------------------------------------
// Open Existing Conversation
// --------------------------------------------------

async function openConversation(id) {
    if (conversationLocked()) return;

    if (String(conversationId) === id) return;

    switchingConversation = true;
    sendBtn.disabled = true;

    try {
        const data = await api(`/conversations/${id}`);

        conversationId = id;

        storage.set(CONVO_KEY, id);

        clearChat();

        data.messages.forEach(message => {
            addBubble(
                message.role,
                message.content,
                {
                    time: conversationDate(
                        message.created_at
                    )
                }
            );
        });

        readoutLatency.textContent = "-- ms";

        updateReadouts();
        setStatus("online");

        await loadConversations();

        input.focus();

    } catch (error) {
        console.error(error);

        alert("Unable to open conversation.");

    } finally {
        switchingConversation = false;
        sendBtn.disabled = false;
    }
}


// --------------------------------------------------
// Rename Conversation
// --------------------------------------------------

async function renameConversation(id, currentTitle) {
    if (conversationLocked()) return;

    const title = prompt(
        "Enter a new conversation name:",
        currentTitle
    );

    if (title === null || !title.trim()) return;

    modifyingConversation = true;

    try {
        await api(`/conversations/${id}`, {
            method: "PATCH",
            body: JSON.stringify({
                title: title.trim()
            })
        });

        await loadConversations();

    } catch (error) {
        alert(error.message || "Unable to rename conversation.");

    } finally {
        modifyingConversation = false;
    }
}


// --------------------------------------------------
// Delete Conversation
// --------------------------------------------------

async function deleteConversation(id) {
    if (conversationLocked()) return;

    const confirmed = confirm(
        "Permanently delete this conversation?"
    );

    if (!confirmed) return;

    modifyingConversation = true;
    sendBtn.disabled = true;

    try {
        await api(`/conversations/${id}`, {
            method: "DELETE"
        });

        if (String(conversationId) === id) {
            startNewChat();
        }

        await loadConversations();

    } catch (error) {
        alert(error.message || "Unable to delete conversation.");

    } finally {
        modifyingConversation = false;
        sendBtn.disabled = false;
    }
}


// --------------------------------------------------
// Search Conversations
// --------------------------------------------------

conversationSearch.addEventListener("input", () => {
    clearTimeout(searchTimer);

    searchTimer = setTimeout(() => {
        loadConversations();
    }, 300);
});


// --------------------------------------------------
// Conversation Events
// --------------------------------------------------

document.addEventListener(
    "ghost:conversation-changed",
    loadConversations
);


// --------------------------------------------------
// Initialize Sidebar
// --------------------------------------------------

loadConversations();
