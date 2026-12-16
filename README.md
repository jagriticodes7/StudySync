# StudySync

A Flask + SQLite student workspace. Add your timetable and course handout (CHO), and StudySync helps plan your day, schedule exam prep, summarise notes and test you.

## Features

- **Dashboard:** tasks, deadlines, calendar, reminders, goals and progress
- **Timetable import:** upload a timetable file and review the weekly classes it finds
- **AI day planner:** time blocks built around classes, events, meals and deadlines
- **Study Hub and scheduler:** prep sessions before exams and projects, marked on the calendar
- **AI Study Buddy:** summaries, mind maps and questions answered from your own files
- **Flashcards and quizzes:** generated from your CHO and notes, with past attempts
- **Semester Planner:** week-by-week topics and revision weeks
- **Study Café:** focus timer with an animated barista scene, music and streaks
- **Family Connect and call reminder:** sharing preferences, a summary to send and call nudges
- **Python Practice Lab:** revision notes and coding exercises

## Flowchart

```mermaid
flowchart TD
    A[Open StudySync] --> B[Add timetable]
    A --> C[Upload CHO or notes]

    B --> D[Smart calendar]
    C --> E[AI Study Buddy]

    E --> F[Summary and mind map]
    E --> G[Flashcards and quizzes]
    E --> H[Semester Planner]

    H --> I[Tasks and deadlines]
    D --> J[Scheduler and day planner]
    I --> J

    J --> K[Study Café focus session]
    G --> L[Check your understanding]
    K --> M[Progress and streak]
    L --> E

    A --> N[Family Connect and call reminder]
```

## Tech stack

Python, Flask, SQLAlchemy, SQLite, Jinja, HTML, CSS and JavaScript. Gemini or OpenAI is optional.

## Run locally

```bash
git clone <your-repo-url>
cd <repo-folder>
python -m venv .venv
# Windows: .venv\Scripts\Activate.ps1
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Copy `.env.example` to `.env`, set a long random `SECRET_KEY`, then run:

```bash
python app.py
```

Open `http://127.0.0.1:5000/`.

## Environment variables

| Variable | Purpose |
| --- | --- |
| `SECRET_KEY` | Secures the app. Change the default before deploying. |
| `GEMINI_API_KEY` | Optional. Better handout parsing, summaries and image reading. |
| `OPENAI_API_KEY` | Optional. AI plans and a fallback provider. |
| `APP_PASSWORD` | Required to use the app from another device or a server. |

Without API keys, the app uses simpler offline logic where available. Reading images and scanned files needs an AI key.

## Project structure

| Path | Contents |
| --- | --- |
| `app.py` | App, database models and JSON API |
| `plus_routes.py` | Study Buddy, planner, timetable, quizzes and family call |
| `study_hub.py` | Study Hub and scheduler |
| `ai_agent.py` | Text extraction and AI logic |
| `planner_engine.py` | Daily plan engine |
| `templates/`, `static/` | Pages, styles, scripts and assets |

## Limitations

- Built for a single student: everyone with the password sees the same data.
- Browser reminders work while the app is open.
- Family Connect does not create family accounts or sync between devices.
- Review AI-generated content and imported timetables before relying on them.

Never commit `.env`, API keys or `studysync.db`.
