// STUDYSYNC CAFE TIMER

let selectedDrink = "";
let selectedDuration = 25;
let remainingSeconds = 25 * 60;
let timerInterval = null;
let isRunning = false;
let completedTask = "";
let selectedSubject = "";

const scenes = [
    "A little café moment ☕",
    "Rainy afternoon by the window 🌧",
    "A cosy evening café 🌙",
    "Quiet study corner 📖"
];

let currentScene = 0;


// NAVIGATION

function showScreen(screenId) {
    document.querySelectorAll(".screen").forEach(screen => {
        screen.classList.remove("active");
    });

    document.getElementById(screenId).classList.add("active");
}


// DRINK SELECTION

function selectDrink(element) {
    document.querySelectorAll(".drink").forEach(drink => {
        drink.classList.remove("selected");
    });

    element.classList.add("selected");

    selectedDrink = element.dataset.drink;

    const nextButton = document.getElementById("drinkNext");

    nextButton.disabled = false;
    nextButton.textContent = "Next →";
}


// DURATION SELECTION

document.querySelectorAll(".size-option").forEach(option => {
    option.addEventListener("click", () => {

        document.querySelectorAll(".size-option").forEach(item => {
            item.classList.remove("selected");
        });

        option.classList.add("selected");

        selectedDuration = Number(option.dataset.minutes);
    });
});


// RECEIPT

function showReceipt() {
    document.getElementById("receiptDrink").textContent =
        selectedDrink.toUpperCase();

    document.getElementById("receiptSize").textContent =
        selectedDuration + " MINUTES";

    showScreen("receipt");
}


// START SESSION

function startSession() {

    const name = document.getElementById("studentName").value.trim();
    const subject = document.getElementById("cafeSubject").value;
    const note = document.getElementById("studyTask").value.trim();

    if (!name) {
        alert("Please enter your name!");
        return;
    }

    if (!subject) {
        alert("Pick one of your subjects first. Add subjects on the Timetable page if the list is empty.");
        return;
    }

    try { localStorage.setItem("ss-cafe-name", name); } catch (e) {}

    selectedSubject = subject;
    completedTask = note || subject + " study";

    remainingSeconds = selectedDuration * 60;

    document.getElementById("currentTask").textContent =
        "Studying " + subject + (note ? ": " + note : "");

    document.getElementById("mainCup").src =
        "/assets/" + getDrinkImage();

    document.getElementById("pauseButton").textContent = "Ⅱ";

    document.getElementById("timerStatus").textContent =
        "Your session is in progress.";

    updateDisplay();

    showScreen("timer");

    startTimer();
}


function getDrinkImage() {
    const images = {
        "Americano": "americano.png",
        "Matcha": "matcha.png",
        "Cappuccino": "cappuccino.png",
        "Latte": "latte.png",
        "Mocha": "mocha.png",
        "Black tea": "black_tea.png"
    };

    return images[selectedDrink];
}


// TIMER

function startTimer() {

    if (timerInterval !== null) {
        clearInterval(timerInterval);
    }

    isRunning = true;

    timerInterval = setInterval(() => {

        if (remainingSeconds > 0) {
            remainingSeconds--;
            updateDisplay();
        } else {
            finishTimer();
        }

    }, 1000);
}


function updateDisplay() {

    const minutes = Math.floor(remainingSeconds / 60);
    const seconds = remainingSeconds % 60;

    document.getElementById("countdown").textContent =
        String(minutes).padStart(2, "0") + ":" +
        String(seconds).padStart(2, "0");
}


// PAUSE AND RESUME

function toggleTimer() {

    if (isRunning) {

        clearInterval(timerInterval);
        timerInterval = null;
        isRunning = false;

        document.getElementById("pauseButton").textContent = "▶";
        document.getElementById("timerStatus").textContent =
            "Session paused.";

    } else {

        document.getElementById("pauseButton").textContent = "Ⅱ";
        document.getElementById("timerStatus").textContent =
            "Back to studying.";

        startTimer();
    }
}


// STOP SESSION

async function stopSession() {

    const elapsedMin = Math.floor((selectedDuration * 60 - remainingSeconds) / 60);
    const keep = elapsedMin >= 5;

    const confirmStop = confirm(
        keep
            ? "End this session now? Your " + elapsedMin + " minutes of " + selectedSubject + " will still be saved."
            : "Do you want to end this session?"
    );

    if (!confirmStop) return;

    clearInterval(timerInterval);
    timerInterval = null;
    isRunning = false;

    if (keep) {
        try {
            await fetch("/api/session", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    name: document.getElementById("studentName").value.trim(),
                    drink: selectedDrink,
                    duration: elapsedMin,
                    subject: selectedSubject,
                    task: completedTask
                })
            });
        } catch (error) {
            console.error(error);
        }
    }

    document.getElementById("timerStatus").textContent =
        "Session stopped.";

    showScreen("welcome");
}


// TIMER COMPLETED

function finishTimer() {

    clearInterval(timerInterval);
    timerInterval = null;
    isRunning = false;

    document.getElementById("pauseButton").textContent = "▶";

    document.getElementById("completedCup").src =
        "/assets/" + getDrinkImage();

    document.getElementById("completedTask").value =
        completedTask;

    document.getElementById("completionModal").classList.add("show");
}


// SAVE COMPLETED SESSION

async function completeSession() {

    const task = document.getElementById("completedTask").value.trim() || completedTask;

    const data = {
        name: document.getElementById("studentName").value.trim(),
        drink: selectedDrink,
        duration: selectedDuration,
        subject: selectedSubject,
        task: task
    };

    try {

        const response = await fetch("/api/session", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify(data)
        });

        const result = await response.json();

        if (!response.ok) {
            throw new Error(result.error || "Could not save session");
        }

        completedTask = task;

        closeModal("completionModal");

        document.getElementById("nextModal").classList.add("show");

    } catch (error) {

        alert(error.message);
    }
}


// NEXT CUPPA

function newSession() {

    closeModal("nextModal");

    selectedDrink = "";
    selectedDuration = 25;

    document.querySelectorAll(".drink").forEach(item => {
        item.classList.remove("selected");
    });

    document.querySelectorAll(".size-option").forEach(item => {
        item.classList.remove("selected");
    });

    document.querySelector('[data-minutes="25"]').classList.add("selected");

    document.getElementById("studyTask").value = "";
    document.getElementById("completedTask").value = "";
    document.getElementById("cafeSubject").value = "";

    const button = document.getElementById("drinkNext");
    button.disabled = true;
    button.textContent = "Choose a drink first";

    showScreen("drinks");
}


// SCENE SWITCHING

function changeScene(direction) {

    currentScene =
        (currentScene + direction + scenes.length) % scenes.length;

    document.getElementById("sceneCaption").textContent =
        scenes[currentScene];
}


// MODALS

function closeModal(id) {
    document.getElementById(id).classList.remove("show");
}


// VOLUME SLIDER

document.getElementById("volume").addEventListener("input", event => {
    const volume = event.target.value;

    document.getElementById("timerStatus").textContent =
        "Volume setting: " + volume + "%";
});


// STUDY HISTORY

async function showHistory() {

    closeModal("nextModal");

    const historyList = document.getElementById("historyList");

    historyList.innerHTML = "<p>Loading your sessions...</p>";

    document.getElementById("historyModal").classList.add("show");

    try {

        const response = await fetch("/api/history");

        if (!response.ok) {
            throw new Error("Could not load history");
        }

        const sessions = await response.json();

        if (sessions.length === 0) {
            historyList.innerHTML = "<p>No completed sessions yet.</p>";
            return;
        }

        historyList.innerHTML = "";

        sessions.forEach(session => {

            const entry = document.createElement("div");
            entry.className = "history-entry";

            const title = document.createElement("strong");
            title.textContent = (session.subject ? session.subject + " · " : "") + session.task;

            const details = document.createElement("p");
            details.textContent =
                session.drink + " · " +
                session.duration + " minutes";

            const date = document.createElement("small");
            date.textContent = new Date(session.completed_at).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

            entry.append(title, details, date);
            historyList.appendChild(entry);
        });

    } catch (error) {

        historyList.textContent = error.message;
    }
}

// DEEP LINK FROM THE DAILY PLAN: /cafe?subject=Physics&minutes=45
(function () {
    try {
        const name = localStorage.getItem("ss-cafe-name");
        if (name) document.getElementById("studentName").value = name;
    } catch (e) {}

    const params = new URLSearchParams(location.search);
    const subject = params.get("subject");
    const minutes = Number(params.get("minutes"));
    const select = document.getElementById("cafeSubject");

    if (subject && [...select.options].some(o => o.value === subject)) {
        select.value = subject;
        if (minutes >= 5 && minutes <= 240) {
            selectedDuration = minutes;
            document.querySelectorAll(".size-option").forEach(o =>
                o.classList.toggle("selected", Number(o.dataset.minutes) === minutes));
        }
        showScreen("drinks");
    }
})();
