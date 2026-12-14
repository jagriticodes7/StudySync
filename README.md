# StudySync — Improved Edition

A responsive Flask + SQLite student workspace with tasks, deadlines, calendar, reminders, Pomodoro focus sessions, goals, progress, family-sharing preferences and an optional AI planner.

## Run locally

1. Open this folder in VS Code.
2. Create and activate a virtual environment:
   - Windows PowerShell: `py -m venv .venv` then `.venv\\Scripts\\Activate.ps1`
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env`. Add an `OPENAI_API_KEY` only if you want AI-generated plans. The built-in planner works without it.
5. Start the app: `python app.py`
6. Open `http://127.0.0.1:5000/`.

## Main files

- `app.py` — Flask routes, SQLite models and planner endpoint.
- `templates/index.html` — complete application interface.
- `static/style.css` — responsive light theme.
- `static/app.js` — navigation, forms, calendar, reminders, notifications and Pomodoro logic.
- `static/manifest.json` and `static/service-worker.js` — installable app shell and basic offline caching.

## Important notes

- Browser notifications require permission and a secure context; localhost is supported for development.
- Browser reminders are checked while the app is open. True background/push reminders when the browser is closed need a deployed push-notification service and user subscription.
- Family Connect currently saves local sharing preferences; it does not yet create authenticated family accounts or share data across devices.
- AI planning uses the OpenAI API when a key is configured and otherwise falls back to a local planner.
- Do not commit `.env`, API keys, database files containing personal information, or private music/assets to a public repository.

## Pomodoro Café

The Café is preserved as a connected companion experience at `/cafe`. Its drink-selection flow, session timer and session-history screen are included. Completed Café sessions are saved in the same StudySync database and also count toward total study time.

<<<<<<< HEAD
## New in this version

- `plus_routes.py` — Python/Flask routes (server-rendered Jinja pages) connecting `ai_agent.py` to the app.
- **AI Study Buddy** (`/buddy`): upload PDF / PPTX / DOCX / TXT / image, get a summary + key points, ask questions answered only from your files.
- **Semester Planner** (`/planner`): upload a course handout (mark it "My course handout"), then build a week-by-week plan. Subjects feed the Café and task form; exam/assignment dates become tasks.
- **Family call reminder** (`/family-call`): the server decides when a call is due (days, time, snooze, done); a tiny script shows it as a banner/notification with Call and WhatsApp buttons. Works while StudySync is open in a browser.
- `static/plus.css` — refreshed theme (light + dark).
- Fixed a stray `a[p]` line at the end of `app.py`.
- Add `GEMINI_API_KEY` (or `OPENAI_API_KEY`) to `.env` for better parsing; without a key a basic offline parser is used.
=======


## Study Task Management
- Add study tasks.
- Organize academic deadlines.
- Track pending activities.
>>>>>>> 70c0c0abe3d85eb2f2d2e9ed75ec8ab424d9c92e
