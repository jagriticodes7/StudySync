# StudySync

A responsive Flask + SQLite student workspace with tasks, deadlines, calendar, reminders, Pomodoro focus sessions, goals, progress, family-sharing preferences, an AI Study Buddy, a Semester Planner and a family call reminder.

<<<<<<< HEAD
## Access

Without `APP_PASSWORD` the app only answers on this computer. To host it, set `APP_PASSWORD` (any username), use HTTPS, and set `TZ` to your time zone. It is a single-student app: everyone with the password shares the same data.

## What's new in v2

- **Subjects first.** Café sessions, the focus timer, tasks, quizzes and plans only accept the student's own subjects (add them on `/timetable`, or they are created from an uploaded handout). Study stats are now clean, with a per-subject breakdown on the Progress page. Stopping a Café session early saves the minutes studied (5+).
- **Timetable** (`/timetable`): weekly classes, optional term dates, and timetable-file import. Upload a timetable PDF, image, DOCX, PPTX or text file; StudySync extracts weekly class slots, creates missing subjects, skips overlaps and asks you to review the imported week.
- **Smart calendar**: one colour per kind (Class, Academic, Exam/Deadline, Study plan, Revision, Personal, Family, Hobby, Extracurricular), clickable legend filters, day panel with "Plan this day". Timetable uploads feed recurring class entries into `/api/calendar`; StudySync also creates rolling 30-day reminders 15 minutes before each class. Reminders are refreshed when timetable slots or term dates change.
- **AI day planner** (`planner_engine.py`): time-blocked plan around classes, events, meals and the family call; fills gaps by deadline urgency, priority and neglected subjects; honours study-time preference, energy and wake/sleep times; tick blocks off, "▶ Start" opens the Café on that subject. The AI (Gemini/OpenAI) only writes the coach note, so times never break offline.
- **Quiz & Flashcards folders** (`/study`): generate up to 30 questions or cards from uploaded material. Subject-tagged files are isolated so one subject's quiz cannot accidentally pull notes tagged to another subject.
- **Python Practice Lab** (`/python-lab`): concise revision notes and code-writing/output-prediction exercises covering functions, OOP, file handling and exceptions.
- Quiz prompts target conceptual understanding, application, scenario reasoning and harder questions; invalid or unsupported AI questions are rejected. Flashcards use active recall and are saved by subject with attempts and best scores.
- Fixes: planner deadline tasks now get reminders; Café history dates; `generate_daily_plan` no longer returns nothing without a key; existing databases are upgraded automatically.

=======
>>>>>>> 28b1e17467ef36e13d810872e6de5a40c2d9e55c
## Contents

- [Run locally](#run-locally)
- [Main files](#main-files)
- [Workflows](#workflows)
  - [1. Daily workflow](#1-daily-workflow)
  - [2. Tasks and deadline reminders](#2-tasks-and-deadline-reminders)
  - [3. Focus sessions (Pomodoro and Café)](#3-focus-sessions-pomodoro-and-café)
  - [4. AI Study Buddy](#4-ai-study-buddy)
  - [5. Semester Planner](#5-semester-planner)
  - [6. Family call reminder](#6-family-call-reminder)
<<<<<<< HEAD
  - Python Practice Lab: `/python-lab`
=======
>>>>>>> 28b1e17467ef36e13d810872e6de5a40c2d9e55c
  - [7. AI daily plan](#7-ai-daily-plan)
  - [8. AI engine fallback chain](#8-ai-engine-fallback-chain)
  - [9. End-to-end semester workflow](#9-end-to-end-semester-workflow)
- [Important notes](#important-notes)
- [Pomodoro Café](#pomodoro-café)
- [Developer workflow](#developer-workflow)

## Run locally

1. Open this folder in VS Code.
2. Create and activate a virtual environment:
   - Windows PowerShell: `py -m venv .venv` then `.venv\Scripts\Activate.ps1`
   - macOS / Linux: `python3 -m venv .venv` then `source .venv/bin/activate`
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set `SECRET_KEY`. Add `GEMINI_API_KEY` and/or `OPENAI_API_KEY` only if you want AI features. Everything works without a key using the built-in offline logic.
5. Start the app: `python app.py`
6. Open `http://127.0.0.1:5000/`.

## Main files

| File | Purpose |
| --- | --- |
| `app.py` | Flask app, SQLite models (Task, Event, Reminder, StudySession, Goal, Preference, FamilySettings, CafeSession), JSON API, AI daily plan endpoint |
| `plus_routes.py` | Server-rendered pages: AI Study Buddy, Semester Planner, Family call reminder, subjects. Registered from `app.py` through `init_plus()` |
| `ai_agent.py` | Text extraction, summaries, grounded Q&A, syllabus analysis, with the Gemini → OpenAI → local fallback chain |
| `templates/index.html` | Main application interface |
| `static/style.css`, `static/plus.css` | Responsive theme (light + dark) |
| `static/app.js` | Navigation, forms, calendar, reminders, notifications and Pomodoro logic |
| `static/manifest.json`, `static/service-worker.js` | Installable app shell and basic offline caching |

## Workflows

### 1. Daily workflow

The typical day in StudySync:

```mermaid
flowchart LR
    A[Open StudySync] --> B[Check dashboard: tasks, events, goals]
    B --> C{Anything due soon?}
    C -- yes --> D[Handle reminder: Complete or Snooze]
    C -- no --> E[Pick a task]
    D --> E
    E --> F[Start a focus session]
    F --> G[Session saved to study time]
    G --> H[Progress and stats update]
    H --> I{Family call due?}
    I -- yes --> J[Call or WhatsApp, then mark Done]
    I -- no --> K[Done for the day]
    J --> K
```

<<<<<<< HEAD
1. Open the app. `/api/bootstrap` loads tasks, events, reminders, goals and preferences, and `/api/stats` loads progress. The day planner now generates today's plan automatically from the saved timetable, pending tasks (including topics seeded from a course handout), calendar events and study preferences.
=======
1. Open the app. `/api/bootstrap` loads tasks, events, reminders, goals and preferences, and `/api/stats` loads progress.
>>>>>>> 28b1e17467ef36e13d810872e6de5a40c2d9e55c
2. Browser reminders and the family call banner are polled while the app is open.
3. Work through tasks using a Pomodoro or Café focus session.
4. Review progress, then wrap up.

### 2. Tasks and deadline reminders

1. Create a task with a title, subject, category, priority and optional due date.
2. If a due date is set, StudySync automatically creates a reminder **24 hours before** the deadline.
3. When the reminder time passes, `/api/reminders/due` returns it once and marks it as notified. The browser shows a notification.
4. Choose **Complete** to dismiss it, or **Snooze** to bring it back in **10 minutes**.
5. Update (`PATCH`) or delete tasks at any time. Events and goals work the same way through `/api/events` and `/api/goals`.

### 3. Focus sessions (Pomodoro and Café)

1. Start a Pomodoro from the main app, or open `/cafe` and choose a drink, a duration (1–240 minutes) and the task you are working on.
2. Run the timer.
3. When it finishes, the session is saved:
   - Pomodoro: `POST /api/sessions` stores the subject and minutes (capped at 1440).
   - Café: `POST /api/session` stores a Café record **and** a matching study session, so Café time counts toward total study time.
4. Café history is available from `/api/history`.

### 4. AI Study Buddy

Page: `/buddy`

```mermaid
flowchart TD
    A[Upload file] --> B{Allowed type?}
    B -- no --> X[Show error]
    B -- yes --> C[Extract text]
    C --> D{Text found?}
    D -- no --> Y[Warn: scanned PDF or unreadable]
    D -- yes --> E[Delete raw upload, keep extracted text only]
    E --> F[Summarise: summary + key points]
    F --> G[Save as Source in database]
    G --> H[Ask questions answered only from your files]
```

1. **Upload** a PDF, DOCX, PPTX, TXT, MD, CSV, PNG, JPG or WEBP (max 15 MB). Optionally set a subject and mark it **notes** or **handout**.
2. StudySync extracts the text. Images use Gemini Vision when a Gemini key is set. The raw file is **deleted immediately**; only the extracted text is stored.
<<<<<<< HEAD
3. A detailed revision sheet is generated: multi-paragraph overview, key points, chapter outline, key terms, source-supported exam focus and self-test questions. The engine used is shown on the card. Local-only mode uses extractive notes and cannot provide AI-level explanations.
4. **Ask a question.** The answer is built only from your uploaded files. If nothing relevant is found, the reply is `Not found in your notes.`
5. **Delete** a source at any time to remove its text from the database.

Scanned PDFs with no text layer need a configured Gemini/OpenAI vision key for OCR. Upload a clear photo of the page if needed. Timetable image extraction also needs a vision-capable provider; plain-text timetable rows have a local parser fallback.
=======
3. A summary (3–5 sentences) and 5–8 key points are generated and saved with the file. The engine used is shown on the card.
4. **Ask a question.** The answer is built only from your uploaded files. If nothing relevant is found, the reply is `Not found in your notes.`
5. **Delete** a source at any time to remove its text from the database.

Scanned PDFs with no text layer cannot be read. Upload a text-based version or a photo of the page instead.
>>>>>>> 28b1e17467ef36e13d810872e6de5a40c2d9e55c

### 5. Semester Planner

Page: `/planner`

```mermaid
flowchart TD
    A[Upload course handout in Study Buddy, kind = handout] --> B[Open Planner]
    B --> C[Set start date, weeks 4-30, hours per week 2-60]
    C --> D[Analyse handout: topics, difficulty, deadlines]
    D --> E[Group topics by subject]
    E --> F[Spread topics across study weeks]
    F --> G[Last 2 weeks become revision]
    G --> H[Subjects added to Café and task form]
    G --> I[Exam and assignment dates become tasks]
```

1. In `/buddy`, upload your handout and set the kind to **My course handout**. If no handout exists, the planner falls back to all uploaded sources.
2. In `/planner`, choose the start date, number of weeks and weekly study hours.
3. The planner analyses the text and extracts topics (with difficulty) and deadlines.
4. Topics are grouped by subject and spread evenly across the study weeks. Within each week, harder topics are listed first.
5. The **final two weeks are revision** weeks ("Revision & past questions" for every subject).
6. Side effects:
   - New subjects are added to the subject list used by the Café and the task form.
   - Each deadline found becomes a **High-priority Academic task**, skipping duplicates by title.

If no topics are found, the planner asks for a handout with a clear topic list.

### 6. Family call reminder

Page: `/family-call`

1. Set who to call, their phone number, the time, and the days of the week. The reminder is **off by default** until you enable it.
2. While StudySync is open, the page polls `/api/family-call/due`. The server decides whether a call is due:
   - The reminder is enabled and has not been marked done today.
   - Today is one of the chosen days and the current time is past the chosen time (or a snooze has expired).
3. When due, a banner and notification appear with **Call** and **WhatsApp** buttons.
4. Choose an action:
   - **Done** records today's date, so it will not nag again until the next scheduled day.
   - **Snooze** delays it by **30 minutes**.
5. Saving the form resets "done" and "snooze". Add `?test=1` to `/api/family-call/due` to preview the banner.

### 7. AI daily plan

1. From the planner section of the main app, enter your available hours and other commitments.
2. `POST /api/ai-plan` gathers pending tasks, active goals and saved preferences.
3. With an `OPENAI_API_KEY`, the plan is written by the model and includes study, hobbies, family time, meals and breaks. Without one (or if the call fails), a basic plan listing priority tasks and goals is returned.

### 8. AI engine fallback chain

Every AI feature tries the best available engine and degrades gracefully:

```mermaid
flowchart LR
    A[Request] --> B{GEMINI_API_KEY?}
    B -- yes --> C[Gemini]
    B -- no --> D{OPENAI_API_KEY?}
    C -- fails or empty --> D
    D -- yes --> E[OpenAI]
    D -- no --> F[Local offline logic]
    E -- fails --> F
```

| Feature | Gemini | OpenAI | Offline fallback |
| --- | --- | --- | --- |
| Summaries | yes | yes | Extractive keyword-ranked summary |
| Q&A | yes | yes | Returns the best matching sentences from your files |
| Syllabus analysis | yes (verified against your text) | yes (verified against your text) | Rule-based parser |
| Image text | Gemini Vision | no | Manual note only |
| Daily plan | no | yes | Basic task and goal list |

AI-extracted topics are checked against your uploaded text, so invented topics are discarded.

### 9. End-to-end semester workflow

1. **Setup:** configure `.env` and start the app.
2. **Upload:** add your course handout and any lecture notes in `/buddy`.
3. **Plan:** generate the week-by-week plan in `/planner`. Deadlines become tasks.
4. **Review reminders:** tasks with due dates trigger a reminder 24 hours before.
5. **Study:** run Pomodoro or Café sessions against each week's focus topics.
6. **Check understanding:** ask the Study Buddy questions grounded in your notes.
7. **Stay connected:** keep your family call reminder on.
8. **Track:** watch progress and study time grow. Use the last two weeks for revision.

## Important notes

- Browser notifications require permission and a secure context; localhost is supported for development.
- Browser reminders are checked while the app is open. True background/push reminders when the browser is closed need a deployed push-notification service and user subscription.
- Tasks created by the Semester Planner are added directly to the database and do **not** get the automatic 24-hour reminder that tasks created from the task form receive.
- Family Connect currently saves local sharing preferences; it does not yet create authenticated family accounts or share data across devices.
- AI features use Gemini or OpenAI when a key is configured and otherwise fall back to local logic.
- Do not commit `.env`, API keys, database files containing personal information, or private music/assets to a public repository. The provided `.gitignore` already excludes `.env`, `*.db`, `instance/` and `.venv/`.
- Set a long random `SECRET_KEY` before any deployment. The default is for development only.

## Pomodoro Café

The Café is a connected companion experience at `/cafe`. Its drink-selection flow, session timer and session-history screen are included. Completed Café sessions are saved in the same StudySync database and also count toward total study time.

## Developer workflow

1. Create the virtual environment and install `requirements.txt`.
2. Run `python app.py`. Database tables are created on startup in `studysync.db`.
3. Add new pages in `plus_routes.py` inside `init_plus()`, and keep AI logic in `ai_agent.py` so each feature keeps its offline fallback.
4. Keep templates plain Jinja and styles in `static/plus.css`.
5. Before committing, check that no `.env`, API key or `.db` file is staged.
