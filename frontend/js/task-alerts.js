// Shows a dismissible alert when a task finishes (completed or failed).
// Works like reminders.js: it checks the server every few seconds.

(function taskAlerts() {
  const shownTaskIds = new Set();

  // Share the reminder alerts container so reminder and task alerts stack
  let alertContainer = document.querySelector(".reminder-alerts");
  if (!alertContainer) {
    alertContainer = document.createElement("div");
    alertContainer.className = "reminder-alerts";
    alertContainer.setAttribute("aria-live", "assertive");
    document.body.appendChild(alertContainer);
  }

  function formatTaskTime(value) {
    const date = new Date(
      value.endsWith("Z") ? value : value + "Z"
    );

    return date.toLocaleString([], {
      dateStyle: "medium",
      timeStyle: "short",
    });
  }

  function displayTask(task) {
    if (shownTaskIds.has(task.id)) {
      return;
    }

    shownTaskIds.add(task.id);

    const failed = task.status === "failed";

    const alert = document.createElement("article");
    alert.className = "reminder-alert task-alert" + (failed ? " failed" : "");

    const heading = document.createElement("strong");
    heading.textContent = failed ? "Task failed" : "Task completed";

    const title = document.createElement("p");
    title.className = "task-title";
    title.textContent = task.title;

    const detail = document.createElement("p");
    detail.className = "task-detail";
    detail.textContent = (failed ? task.failure_reason : task.result) || "";

    const time = document.createElement("small");
    time.textContent = task.completed_at ? formatTaskTime(task.completed_at) : "";

    const dismissButton = document.createElement("button");
    dismissButton.type = "button";
    dismissButton.textContent = "Dismiss";

    dismissButton.addEventListener("click", async () => {
      dismissButton.disabled = true;

      try {
        await api(
          `/tasks/${task.id}/acknowledge`,
          {
            method: "POST",
          }
        );

        alert.remove();
      } catch {
        dismissButton.disabled = false;
      }
    });

    alert.append(heading, title);
    if (detail.textContent) {
      alert.append(detail);
    }
    alert.append(time, dismissButton);

    alertContainer.appendChild(alert);
  }

  async function checkForAlerts() {
    try {
      const tasks = await api("/tasks/alerts");

      tasks.forEach(displayTask);
    } catch {
      // Ignore temporary polling failures so chat remains usable.
    }
  }

  checkForAlerts();

  // Check for finished tasks every three seconds.
  window.setInterval(checkForAlerts, 3000);
})();