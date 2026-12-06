// Checks for triggered reminders and displays dismissible alerts.

(function reminders() {
  const shownReminderIds = new Set();

  const alertContainer = document.createElement("div");
  alertContainer.className = "reminder-alerts";
  alertContainer.setAttribute("aria-live", "assertive");

  document.body.appendChild(alertContainer);

  function formatReminderTime(value) {
    const date = new Date(
      value.endsWith("Z") ? value : value + "Z"
    );

    return date.toLocaleString([], {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }

  function displayReminder(reminder) {
    if (shownReminderIds.has(reminder.id)) {
      return;
    }

    shownReminderIds.add(reminder.id);

    const alert = document.createElement("article");
    alert.className = "reminder-alert";

    const heading = document.createElement("strong");
    heading.textContent = "Reminder triggered";

    const message = document.createElement("p");
    message.textContent = reminder.message;

    const time = document.createElement("small");
    time.textContent = formatReminderTime(reminder.remind_at);

    const dismissButton = document.createElement("button");
    dismissButton.type = "button";
    dismissButton.textContent = "Dismiss";

    dismissButton.addEventListener("click", async () => {
      dismissButton.disabled = true;

      try {
        await api(
          `/reminders/${reminder.id}/acknowledge`,
          {
            method: "POST",
          }
        );

        alert.remove();
      } catch {
        dismissButton.disabled = false;
      }
    });

    alert.append(
      heading,
      message,
      time,
      dismissButton
    );

    alertContainer.appendChild(alert);
  }

  async function checkForAlerts() {
    try {
      const reminders = await api("/reminders/alerts");

      reminders.forEach(displayReminder);
    } catch {
      // Ignore temporary polling failures so chat remains usable.
    }
  }

  checkForAlerts();

  // Check for triggered reminders every three seconds.
  window.setInterval(checkForAlerts, 3000);
})();