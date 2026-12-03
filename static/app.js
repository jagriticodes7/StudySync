function isOverdue(task){
    return task.status !== "Completed" && task.due_at && new Date(task.due_at) < new Date();
}
function kindNote(task){
    return isOverdue(task) ? `<small class="kind-note">Running behind? Totally okay. Try moving it to tomorrow.</small>` : "";
}

/* =========================================
   STUDYSYNC MAIN JAVASCRIPT
   API CONNECTION + INTERACTIONS
========================================= */

const API = "/api";

let appData = {
    tasks: [],
    events: [],
    reminders: [],
    goals: [],
    progress: {}
};

const $ = (id) => document.getElementById(id);


// -----------------------------
// API HELPER
// -----------------------------

async function api(path, options = {}) {
    const response = await fetch(API + path, {
        headers: {
            "Content-Type": "application/json"
        },
        ...options
    });

    const result = await response.json().catch(() => ({}));

    if (!response.ok) {
        throw new Error(result.error || "Something went wrong.");
    }

    return result;
}

function notifyMessage(message) {
    alert(message);
}

function escapeHTML(value) {
    return String(value ?? "").replace(/[&<>"']/g, character => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    })[character]);
}

function formatDate(value) {
    if (!value) return "No date set";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) return value;

    return date.toLocaleString([], {
        dateStyle: "medium",
        timeStyle: "short"
    });
}


// -----------------------------
// NAVIGATION
// -----------------------------

const pageTitles = {
    dashboard: "Your overview",
    academic: "Academic Hub",
    calendar: "Your calendar",
    reminders: "Reminder Centre",
    pomodoro: "Focus Studio",
    goals: "Goals & Skills",
    progress: "Progress Centre",
    family: "Family Connect",
    settings: "Personalisation"
};

function openPage(pageName) {
    document.querySelectorAll(".page").forEach(page => {
        page.classList.toggle("active", page.id === pageName);
    });

    document.querySelectorAll(".nav-item").forEach(button => {
        button.classList.toggle(
            "active",
            button.dataset.page === pageName
        );
    });

    $("page-title").textContent = pageTitles[pageName] || "StudySync";

    $("sidebar").classList.remove("open");

    if (pageName === "family") loadFamilySettings();
    if (pageName === "settings") loadPreferences();
}

document.querySelectorAll(".nav-item").forEach(button => {
    button.addEventListener("click", () => {
        openPage(button.dataset.page);
    });
});

document.querySelectorAll("[data-go]").forEach(button => {
    button.addEventListener("click", () => {
        openPage(button.dataset.go);
    });
});

$("mobile-menu").addEventListener("click", () => {
    $("sidebar").classList.toggle("open");
});

$("quick-add").addEventListener("click", () => {
    openPage("academic");
    $("task-form").elements.title.focus();
});


// -----------------------------
// LOAD ALL DATA
// -----------------------------

async function loadData() {
    try {
        appData = await api("/bootstrap");
        renderEverything();
    } catch (error) {
        console.error(error);
        notifyMessage("Could not connect to StudySync. Check whether Flask is running.");
    }
}

function renderEverything() {
    renderDashboard();
    renderTasks();
    renderEvents();
    renderReminders();
    renderGoals();
    renderProgress();
    updateReminderCount();
}


// -----------------------------
// DASHBOARD
// -----------------------------

function renderDashboard() {
    const tasks = appData.tasks || [];
    const events = appData.events || [];
    const goals = appData.goals || [];

    const completed = tasks.filter(t => t.status === "Completed").length;
    const pending = tasks.filter(t => t.status !== "Completed").length;

    $("stat-completed").textContent = completed;
    $("stat-pending").textContent = pending;
    $("stat-goals").textContent = goals.filter(g => !g.completed).length;

    const hours = ((appData.progress?.study_minutes || 0) / 60);
    $("stat-hours").textContent = hours.toFixed(1) + "h";

    const pendingTasks = tasks.filter(t => t.status !== "Completed");

    $("dashboard-tasks").innerHTML = pendingTasks.length
        ? pendingTasks.slice(0, 5).map(task => `
            <div class="list-item ${isOverdue(task) ? "overdue" : ""}">
                <div>
                    <strong>${escapeHTML(task.title)}</strong>${kindNote(task)}
                    <small>${escapeHTML(task.subject)} <span class="tag ${escapeHTML(task.priority).toLowerCase()}">${escapeHTML(task.priority)}</span></small>
                </div>
                <span class="muted">${task.due_at ? formatDate(task.due_at) : ""}</span>
            </div>
        `).join("")
        : `<div class="empty-state">You're all caught up. Nice work!</div>`;

    const upcoming = events
        .filter(event => new Date(event.start_at) >= new Date())
        .slice(0, 5);

    $("dashboard-events").innerHTML = upcoming.length
        ? upcoming.map(event => `
            <div class="list-item">
                <div>
                    <strong>${escapeHTML(event.title)}</strong>
                    <small>${escapeHTML(event.category)}</small>
                </div>
                <small>${formatDate(event.start_at)}</small>
            </div>
        `).join("")
        : `<div class="empty-state">No upcoming events yet.</div>`;
}


// -----------------------------
// TASKS
// -----------------------------

$("task-form").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.target;
    const data = Object.fromEntries(new FormData(form));

    try {
        await api("/tasks", {
            method: "POST",
            body: JSON.stringify(data)
        });

        form.reset();
        await loadData();

        notifyMessage("Task added successfully!");
    } catch (error) {
        notifyMessage(error.message);
    }
});

async function completeTask(id) {
    try {
        await api(`/tasks/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ status: "Completed" })
        });

        await loadData();
    } catch (error) {
        notifyMessage(error.message);
    }
}

async function deleteTask(id) {
    if (!confirm("Delete this task?")) return;

    try {
        await api(`/tasks/${id}`, { method: "DELETE" });
        await loadData();
    } catch (error) {
        notifyMessage(error.message);
    }
}

function renderTasks() {
    const tasks = appData.tasks || [];

    $("all-tasks").innerHTML = tasks.length
        ? tasks.map(task => `
            <div class="list-item ${isOverdue(task) ? "overdue" : ""}">
                <div>
                    <strong>${escapeHTML(task.title)}</strong>${kindNote(task)}
                    <small>
                        ${escapeHTML(task.subject)} ·
                        ${escapeHTML(task.category)} ·
                        <span class="tag ${escapeHTML(task.priority).toLowerCase()}">${escapeHTML(task.priority)}</span> ·
                        ${escapeHTML(task.status)}
                    </small>
                    <small>${task.due_at ? "Due: " + formatDate(task.due_at) : "No deadline"}</small>
                </div>

                <div class="item-actions">
                    ${task.status !== "Completed"
                        ? `<button class="small-button" onclick="completeTask(${task.id})">Done</button>`
                        : `<span class="muted">Completed</span>`}

                    <button class="small-button danger" onclick="deleteTask(${task.id})">Delete</button>
                </div>
            </div>
        `).join("")
        : `<div class="empty-state">No tasks yet. Add your first one above.</div>`;
}


// -----------------------------
// CALENDAR
// -----------------------------

$("event-form").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.target;
    const data = Object.fromEntries(new FormData(form));

    try {
        await api("/events", {
            method: "POST",
            body: JSON.stringify(data)
        });

        form.reset();
        await loadData();

        notifyMessage("Event added to your calendar!");
    } catch (error) {
        notifyMessage(error.message);
    }
});

async function deleteEvent(id) {
    if (!confirm("Delete this event?")) return;

    try {
        await api(`/events/${id}`, { method: "DELETE" });
        await loadData();
    } catch (error) {
        notifyMessage(error.message);
    }
}

function renderEvents() {
    const events = appData.events || [];

    $("calendar-events").innerHTML = events.length
        ? events.map(item => `
            <div class="list-item">
                <div>
                    <strong>${escapeHTML(item.title)}</strong>
                    <small>${escapeHTML(item.category)} · ${formatDate(item.start_at)}</small>
                    <small>${escapeHTML(item.description)}</small>
                </div>
                <button class="small-button danger" onclick="deleteEvent(${item.id})">Delete</button>
            </div>
        `).join("")
        : `<div class="empty-state">Your calendar is waiting for its first event.</div>`;
}


// -----------------------------
// REMINDERS
// -----------------------------

$("reminder-form").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.target;
    const data = Object.fromEntries(new FormData(form));

    try {
        await api("/reminders", {
            method: "POST",
            body: JSON.stringify(data)
        });

        form.reset();
        await loadData();

        notifyMessage("Reminder saved!");
    } catch (error) {
        notifyMessage(error.message);
    }
});

async function completeReminder(id) {
    try {
        await api(`/reminders/${id}/complete`, { method: "POST" });
        await loadData();
    } catch (error) {
        notifyMessage(error.message);
    }
}

async function snoozeReminder(id) {
    try {
        await api(`/reminders/${id}/snooze`, { method: "POST" });
        await loadData();
        notifyMessage("Reminder snoozed for 10 minutes.");
    } catch (error) {
        notifyMessage(error.message);
    }
}

function renderReminders() {
    const reminders = appData.reminders || [];

    const active = reminders.filter(r => !r.completed);

    $("all-reminders").innerHTML = active.length
        ? active.map(reminder => `
            <div class="list-item">
                <div>
                    <strong>${escapeHTML(reminder.title)}</strong>
                    <small>${escapeHTML(reminder.category)} · ${formatDate(reminder.remind_at)}</small>
                </div>
                <div class="item-actions">
                    <button class="small-button" onclick="completeReminder(${reminder.id})">Done</button>
                    <button class="small-button" onclick="snoozeReminder(${reminder.id})">Snooze</button>
                </div>
            </div>
        `).join("")
        : `<div class="empty-state">No pending reminders.</div>`;
}

function updateReminderCount() {
    const count = (appData.reminders || []).filter(r => !r.completed).length;
    $("reminder-count").textContent = count;
}


// -----------------------------
// GOALS
// -----------------------------

$("goal-form").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.target;
    const data = Object.fromEntries(new FormData(form));

    try {
        await api("/goals", {
            method: "POST",
            body: JSON.stringify(data)
        });

        form.reset();
        await loadData();

        notifyMessage("Goal added!");
    } catch (error) {
        notifyMessage(error.message);
    }
});

async function updateGoal(id, current, target) {
    const next = Math.min(target, current + 1);

    try {
        await api(`/goals/${id}`, {
            method: "PATCH",
            body: JSON.stringify({ progress: next })
        });

        await loadData();
    } catch (error) {
        notifyMessage(error.message);
    }
}

function renderGoals() {
    const goals = appData.goals || [];

    const markup = goals.length
        ? goals.map(goal => `
            <div class="list-item">
                <div>
                    <strong>${escapeHTML(goal.title)}</strong>
                    <small>${escapeHTML(goal.category)} · ${goal.progress}/${goal.target} milestones</small>
                    <small>${goal.completed ? "Goal completed!" : "Keep going at your own pace."}</small>
                </div>
                ${!goal.completed
                    ? `<button class="small-button" onclick="updateGoal(${goal.id}, ${goal.progress}, ${goal.target})">+1</button>`
                    : `<span class="muted">Completed</span>`}
            </div>
        `).join("")
        : `<div class="empty-state">Add a hobby or personal goal to get started.</div>`;

    $("all-goals").innerHTML = markup;
    $("progress-goals").innerHTML = markup;
}


// -----------------------------
// PROGRESS
// -----------------------------

function renderProgress() {
    const progress = appData.progress || {};
    const rate = progress.completion_rate || 0;

    $("completion-bar").style.width = rate + "%";
    $("completion-label").textContent = rate + "% completed";

    const minutes = progress.study_minutes || 0;
    $("study-total").textContent =
        `${Math.floor(minutes / 60)} hours and ${minutes % 60} minutes recorded`;
}


// -----------------------------
// AI PLANNER
// -----------------------------

$("generate-plan").addEventListener("click", async () => {
    const output = $("ai-output");

    output.textContent = "Creating your plan...";

    try {
        const result = await api("/ai-plan", {
            method: "POST",
            body: JSON.stringify({
                available_hours: 4,
                other_commitments: "Include breaks, meals, family time and personal activities."
            })
        });

        output.textContent =
            result.plan + "\n\nPlan source: " + result.source;

    } catch (error) {
        output.textContent = "Could not generate a plan: " + error.message;
    }
});


// -----------------------------
// PREFERENCES
// -----------------------------

async function loadPreferences() {
    try {
        const data = await api("/preferences");
        const form = $("preferences-form");

        Object.entries(data).forEach(([key, value]) => {
            if (form.elements[key]) {
                form.elements[key].value = value;
            }
        });
    } catch (error) {
        console.error(error);
    }
}

$("preferences-form").addEventListener("submit", async event => {
    event.preventDefault();

    const data = Object.fromEntries(new FormData(event.target));

    try {
        await api("/preferences", {
            method: "POST",
            body: JSON.stringify(data)
        });

        notifyMessage("Your preferences have been saved.");
    } catch (error) {
        notifyMessage(error.message);
    }
});


// -----------------------------
// FAMILY SETTINGS
// -----------------------------

async function loadFamilySettings() {
    try {
        const settings = await api("/family");
        const form = $("family-form");

        form.elements.share_academic_progress.checked =
            settings.share_academic_progress;

        form.elements.share_calendar.checked =
            settings.share_calendar;

        form.elements.share_goals.checked =
            settings.share_goals;

    } catch (error) {
        console.error(error);
    }
}

$("family-form").addEventListener("submit", async event => {
    event.preventDefault();

    const form = event.target;

    const data = {
        share_academic_progress: form.elements.share_academic_progress.checked,
        share_calendar: form.elements.share_calendar.checked,
        share_goals: form.elements.share_goals.checked
    };

    try {
        const result = await api("/family", {
            method: "POST",
            body: JSON.stringify(data)
        });

        $("family-message").textContent =
            "Sharing preferences saved. Invitation code: " + result.invite_code +
            ". This code is not yet a working family login invitation.";

    } catch (error) {
        notifyMessage(error.message);
    }
});


// -----------------------------
// POMODORO TIMER
// -----------------------------

let timerSeconds = 25 * 60;
let timerInterval = null;
let timerRunning = false;
let currentMode = "Focus";
let sessionStart = null;
let focusMinutes = 25;

function updateTimerDisplay() {
    const minutes = Math.floor(timerSeconds / 60);
    const seconds = timerSeconds % 60;

    $("timer-display").textContent =
        `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

function selectTimerMode(minutes, label) {
    clearInterval(timerInterval);
    timerInterval = null;
    timerRunning = false;

    currentMode = label;
    focusMinutes = minutes;
    timerSeconds = minutes * 60;
    sessionStart = null;

    $("timer-label").textContent = label + " session";
    $("timer-start").textContent = "Start";

    document.querySelectorAll(".mode-button").forEach(button => {
        button.classList.toggle(
            "active",
            Number(button.dataset.minutes) === minutes
        );
    });

    updateTimerDisplay();
}

document.querySelectorAll(".mode-button").forEach(button => {
    button.addEventListener("click", () => {
        selectTimerMode(
            Number(button.dataset.minutes),
            button.dataset.label
        );
    });
});

$("timer-start").addEventListener("click", () => {
    if (timerRunning) {
        clearInterval(timerInterval);
        timerRunning = false;
        $("timer-start").textContent = "Resume";
        return;
    }

    timerRunning = true;

    if (currentMode === "Focus" && !sessionStart) {
        sessionStart = Date.now();
    }

    $("timer-start").textContent = "Pause";
    $("timer-label").textContent = currentMode + " in progress";

    timerInterval = setInterval(() => {
        timerSeconds--;
        updateTimerDisplay();

        if (timerSeconds <= 0) {
            finishTimer();
        }
    }, 1000);
});

$("timer-reset").addEventListener("click", () => {
    selectTimerMode(focusMinutes, currentMode);
});

async function finishTimer() {
    clearInterval(timerInterval);
    timerInterval = null;
    timerRunning = false;

    if (currentMode === "Focus") {
        try {
            await api("/sessions", {
                method: "POST",
                body: JSON.stringify({
                    subject: "General",
                    minutes: focusMinutes
                })
            });

            await loadData();
        } catch (error) {
            console.error(error);
        }

        notifyStudent(
            "Focus session complete!",
            "Time to take a break. Rest your eyes and stretch."
        );

        $("focus-message").textContent =
            "Nice work. Take a short break before your next session.";

        selectTimerMode(5, "Short break");

    } else {
        notifyStudent(
            "Break complete!",
            "Ready to start another session when you are."
        );

        selectTimerMode(25, "Focus");
    }
}


// -----------------------------
// BROWSER NOTIFICATIONS
// -----------------------------

function notifyStudent(title, body) {
    if ("Notification" in window && Notification.permission === "granted") {
        new Notification(title, {
            body,
            icon: "/static/icon-192.png"
        });
    } else {
        alert(title + "\n" + body);
    }
}

$("notification-permission").addEventListener("click", async () => {
    if (!("Notification" in window)) {
        notifyMessage("Notifications are not supported by this browser.");
        return;
    }

    const permission = await Notification.requestPermission();

    notifyMessage(
        permission === "granted"
            ? "Browser notifications enabled."
            : "Notification permission was not granted."
    );
});

async function checkDueReminders() {
    if (!("Notification" in window) ||
        Notification.permission !== "granted") return;

    try {
        const due = await api("/reminders/due");

        due.forEach(reminder => {
            notifyStudent(
                "StudySync reminder",
                reminder.title
            );
        });

        if (due.length) await loadData();

    } catch (error) {
        console.error("Reminder check failed:", error);
    }
}


// -----------------------------
// SERVICE WORKER
// -----------------------------

if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
        navigator.serviceWorker.register("/service-worker.js")
            .catch(error => console.error("Service worker error:", error));
    });
}


// -----------------------------
// INITIALISE
// -----------------------------

$("current-date").textContent = new Date().toLocaleDateString(
    undefined,
    {
        weekday: "long",
        day: "numeric",
        month: "long",
        year: "numeric"
    }
);

loadData();
loadPreferences();

// Check reminders while the app is open.
checkDueReminders();
setInterval(checkDueReminders, 20000);

// -----------------------------
// INTERACTIVE MONTH CALENDAR
// -----------------------------

let calendarDate = new Date();
let selectedCalendarDate = new Date();

function dateKey(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");

    return `${year}-${month}-${day}`;
}

function renderMonthCalendar() {
    const year = calendarDate.getFullYear();
    const month = calendarDate.getMonth();

    $("calendar-month-title").textContent =
        calendarDate.toLocaleDateString(undefined, {
            month: "long",
            year: "numeric"
        });

    const firstDay = new Date(year, month, 1).getDay();
    const daysInMonth = new Date(year, month + 1, 0).getDate();

    const weekdays = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

    let html = weekdays.map(day =>
        `<div class="calendar-day-name">${day}</div>`
    ).join("");

    const todayKey = dateKey(new Date());
    const selectedKey = dateKey(selectedCalendarDate);

    for (let i = 0; i < 42; i++) {
        const dayNumber = i - firstDay + 1;

        let cellDate;
        let outside = false;

        if (dayNumber < 1) {
            cellDate = new Date(year, month, dayNumber);
            outside = true;
        } else if (dayNumber > daysInMonth) {
            cellDate = new Date(year, month, dayNumber);
            outside = true;
        } else {
            cellDate = new Date(year, month, dayNumber);
        }

        const key = dateKey(cellDate);

        const hasEvent = appData.events.some(event =>
            event.start_at.slice(0, 10) === key
        );

        const classes = [
            "calendar-cell",
            outside ? "muted-day" : "",
            key === todayKey ? "today" : "",
            key === selectedKey ? "selected" : ""
        ].join(" ");

        html += `
            <button class="${classes}" data-date="${key}">
                <strong>${cellDate.getDate()}</strong>
                ${hasEvent ? '<span class="calendar-dot"></span>' : ""}
            </button>
        `;
    }

    $("calendar-grid").innerHTML = html;

    $("calendar-grid").querySelectorAll("[data-date]").forEach(button => {
        button.addEventListener("click", () => {
            const [y, m, d] = button.dataset.date.split("-").map(Number);
            selectedCalendarDate = new Date(y, m - 1, d);
            renderMonthCalendar();
            renderSelectedCalendarDay();
        });
    });

    renderSelectedCalendarDay();
}

function renderSelectedCalendarDay() {
    const key = dateKey(selectedCalendarDate);

    const events = appData.events.filter(event =>
        event.start_at.slice(0, 10) === key
    );

    let info = document.getElementById("selected-calendar-info");

    if (!info) {
        info = document.createElement("div");
        info.id = "selected-calendar-info";
        info.className = "calendar-selected-info";
        $("calendar-grid").after(info);
    }

    info.innerHTML = `
        <strong>${selectedCalendarDate.toDateString()}</strong>
        <br>
        ${events.length
            ? events.map(event =>
                `${escapeHTML(event.title)} · ${formatDate(event.start_at)}`
              ).join("<br>")
            : "No events scheduled for this day."}
    `;
}

$("calendar-prev").addEventListener("click", () => {
    calendarDate.setMonth(calendarDate.getMonth() - 1);
    renderMonthCalendar();
});

$("calendar-next").addEventListener("click", () => {
    calendarDate.setMonth(calendarDate.getMonth() + 1);
    renderMonthCalendar();
});

$("calendar-today").addEventListener("click", () => {
    calendarDate = new Date();
    selectedCalendarDate = new Date();
    renderMonthCalendar();
});

// Redraw the calendar whenever fresh events load.
const originalRenderEverything = renderEverything;

renderEverything = function() {
    originalRenderEverything();
    renderMonthCalendar();
};

renderMonthCalendar();


/* ---- Greeting + dark mode ---- */
(function(){
  const h=new Date().getHours();
  const g=h<12?"Good morning":h<18?"Good afternoon":"Good evening";
  const el=document.getElementById("welcome-greeting");
  if(el) el.textContent=g+". Make today count.";
  const root=document.documentElement, btn=document.getElementById("theme-toggle");
  try{ if(localStorage.getItem("ss-theme")==="dark") root.dataset.theme="dark"; }catch(e){}
  if(btn){
    btn.textContent=root.dataset.theme==="dark"?"☀":"☾";
    btn.addEventListener("click",()=>{
      const dark=root.dataset.theme!=="dark";
      root.dataset.theme=dark?"dark":"light";
      btn.textContent=dark?"☀":"☾";
      try{ localStorage.setItem("ss-theme",root.dataset.theme); }catch(e){}
    });
  }
})();
