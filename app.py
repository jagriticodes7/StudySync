import os
import json
import hmac
from urllib.parse import urlsplit
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory, Response
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv(
    "SECRET_KEY", "development-key-change-before-deployment"
)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "studysync.db").replace("\\", "/")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)


# -----------------------------
# ACCESS PROTECTION
# -----------------------------

@app.before_request
def protect():
    password = os.getenv("APP_PASSWORD", "")
    if password:
        auth = request.authorization
        given = (auth.password or "") if auth else ""
        if not hmac.compare_digest(given.encode(), password.encode()):
            return Response("Login required", 401,
                            {"WWW-Authenticate": 'Basic realm="StudySync"'})
    elif (request.remote_addr not in ("127.0.0.1", "::1")
          or urlsplit("//" + request.host).hostname not in ("127.0.0.1", "localhost", "::1")):
        return Response("Set APP_PASSWORD to use StudySync from another device.", 403)

    # Stop other websites from submitting changes on the student's behalf.
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("Origin")
        if origin and urlsplit(origin).netloc != request.host:
            return Response("Cross-site request blocked", 403)


# -----------------------------
# DATABASE MODELS
# -----------------------------

class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(100), default="Personal")
    category = db.Column(db.String(50), default="Academic")
    priority = db.Column(db.String(20), default="Medium")
    due_at = db.Column(db.String(30))
    status = db.Column(db.String(30), default="Pending")
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class Event(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(50), default="Personal")
    start_at = db.Column(db.String(30), nullable=False)
    end_at = db.Column(db.String(30))
    description = db.Column(db.Text, default="")
    source = db.Column(db.String(60), default="")  # "planner:week" / "planner:rev" for Semester Planner entries


@app.before_request
def drop_past_events():
    """Delete calendar/schedule entries that ended before today."""
    if request.endpoint in (None, "static"):
        return
    today = datetime.now().strftime("%Y-%m-%d")
    last_day = db.func.substr(db.func.coalesce(db.func.nullif(Event.end_at, ""), Event.start_at), 1, 10)
    if Event.query.filter(last_day < today).delete(synchronize_session=False):
        db.session.commit()


class Reminder(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    remind_at = db.Column(db.String(30), nullable=False)
    category = db.Column(db.String(50), default="General")
    source_type = db.Column(db.String(30), default="Manual")
    source_id = db.Column(db.Integer)
    completed = db.Column(db.Boolean, default=False)
    notified = db.Column(db.Boolean, default=False)


class StudySession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(100), default="General")
    minutes = db.Column(db.Integer, default=0)
    session_date = db.Column(
        db.String(30), default=lambda: datetime.now().isoformat()
    )


class Goal(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    category = db.Column(db.String(50), default="Personal")
    target = db.Column(db.Integer, default=1)
    progress = db.Column(db.Integer, default=0)
    completed = db.Column(db.Boolean, default=False)


class Preference(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.Text, default="")


class FamilySettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    invite_code = db.Column(db.String(40), unique=True)
    share_academic_progress = db.Column(db.Boolean, default=False)
    share_calendar = db.Column(db.Boolean, default=False)
    share_goals = db.Column(db.Boolean, default=False)


class CafeSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), default="Student")
    drink = db.Column(db.String(50), default="Tea")
    duration = db.Column(db.Integer, default=25)
    task = db.Column(db.String(240), nullable=False)
    subject = db.Column(db.String(100), default="")
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


# -----------------------------
# HELPERS
# -----------------------------

def now_local():
    # This first local version uses the computer's local time.
    return datetime.now()


def make_reminder(title, remind_at, category="General",
                  source_type="Manual", source_id=None):
    if not remind_at:
        return

    reminder = Reminder(
        title=title,
        remind_at=remind_at,
        category=category,
        source_type=source_type,
        source_id=source_id
    )
    db.session.add(reminder)


def task_dict(task):
    return {
        "id": task.id,
        "title": task.title,
        "subject": task.subject,
        "category": task.category,
        "priority": task.priority,
        "due_at": task.due_at,
        "status": task.status
    }


def event_dict(event):
    return {
        "id": event.id,
        "title": event.title,
        "category": event.category,
        "start_at": event.start_at,
        "end_at": event.end_at,
        "description": event.description
    }


def reminder_dict(reminder):
    return {
        "id": reminder.id,
        "title": reminder.title,
        "remind_at": reminder.remind_at,
        "category": reminder.category,
        "completed": reminder.completed,
        "notified": reminder.notified
    }


def goal_dict(goal):
    return {
        "id": goal.id,
        "title": goal.title,
        "category": goal.category,
        "target": goal.target,
        "progress": goal.progress,
        "completed": goal.completed
    }


# -----------------------------
# MAIN PAGE
# -----------------------------

@app.route("/")
def home():
    return render_template("index.html", subjects=plus["subject_names"](), family_call=plus["get_call"]())


@app.route("/cafe")
def cafe():
    return render_template("cafe.html", subjects=plus["subject_names"]())


@app.route("/cafe-assets/<path:filename>")
def cafe_assets(filename):
    return send_from_directory(os.path.join(app.static_folder, "cafe-assets"), filename)


@app.route("/assets/<path:filename>")
def cafe_images(filename):
    return send_from_directory(os.path.join(app.static_folder, "assets"), filename)


@app.route("/manifest.json")
def manifest():
    return app.send_static_file("manifest.json")


@app.route("/service-worker.js")
def service_worker():
    response = app.send_static_file("service-worker.js")
    response.headers["Service-Worker-Allowed"] = "/"
    return response


# -----------------------------
# INITIAL DATA
# -----------------------------

@app.get("/api/bootstrap")
def bootstrap():
    tasks = Task.query.order_by(Task.id.desc()).all()
    events = Event.query.order_by(Event.start_at).all()
    reminders = Reminder.query.order_by(Reminder.remind_at).all()
    goals = Goal.query.order_by(Goal.id.desc()).all()

    total_minutes = db.session.query(
        db.func.sum(StudySession.minutes)
    ).scalar() or 0

    completed_tasks = Task.query.filter_by(status="Completed").count()
    total_tasks = Task.query.count()

    return jsonify({
        "tasks": [task_dict(t) for t in tasks],
        "events": [event_dict(e) for e in events],
        "reminders": [reminder_dict(r) for r in reminders],
        "goals": [goal_dict(g) for g in goals],
        "progress": {
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "completion_rate": round(
                completed_tasks / total_tasks * 100
            ) if total_tasks else 0,
            "study_minutes": total_minutes
        }
    })


# -----------------------------
# TASKS / ACADEMIC HUB
# -----------------------------

@app.get("/api/stats")
def stats():
    today = datetime.now().date()
    per_day = {}
    for sess in StudySession.query.all():
        day = (sess.session_date or "")[:10]
        per_day[day] = per_day.get(day, 0) + (sess.minutes or 0)
    week = [
        {"date": (today - timedelta(days=i)).isoformat(),
         "minutes": per_day.get((today - timedelta(days=i)).isoformat(), 0)}
        for i in range(6, -1, -1)
    ]
    # streak: consecutive days with study; today may still be empty
    streak, d = 0, today
    if per_day.get(d.isoformat(), 0) == 0:
        d -= timedelta(days=1)
    while per_day.get(d.isoformat(), 0) > 0:
        streak += 1
        d -= timedelta(days=1)
    names = plus["subject_names"]()
    by_subject = {n: 0 for n in names}
    other = 0
    for sess in StudySession.query.all():
        key = next((n for n in names if n.lower() == (sess.subject or "").lower()), None)
        if key:
            by_subject[key] += sess.minutes or 0
        else:
            other += sess.minutes or 0
    return jsonify({"week": week, "streak": streak,
                    "today": per_day.get(today.isoformat(), 0),
                    "total": sum(per_day.values()),
                    "subjects": [{"subject": k, "minutes": v} for k, v in by_subject.items()],
                    "other_minutes": other})


@app.post("/api/tasks")
def create_task():
    data = request.json or {}

    if not data.get("title", "").strip():
        return jsonify({"error": "Task title is required"}), 400

    task = Task(
        title=data["title"].strip(),
        subject=data.get("subject", "Personal"),
        category=data.get("category", "Academic"),
        priority=data.get("priority", "Medium"),
        due_at=data.get("due_at") or None
    )

    db.session.add(task)
    db.session.flush()

    # Automatically create a deadline reminder.
    if task.due_at:
        try:
            due = datetime.fromisoformat(task.due_at)
            reminder_time = due - timedelta(hours=24)

            make_reminder(
                f"Deadline approaching: {task.title}",
                reminder_time.isoformat(),
                task.category,
                "Task",
                task.id
            )
        except ValueError:
            pass

    db.session.commit()
    return jsonify(task_dict(task)), 201


@app.patch("/api/tasks/<int:task_id>")
def update_task(task_id):
    task = db.session.get(Task, task_id)

    if not task:
        return jsonify({"error": "Task not found"}), 404

    data = request.json or {}

    for field in ["title", "subject", "category", "priority", "due_at", "status"]:
        if field in data:
            setattr(task, field, data[field])

    if not str(task.title or "").strip():
        db.session.rollback()
        return jsonify({"error": "Task title is required"}), 400

    # Keep the deadline reminder in step with the task.
    if {"title", "due_at", "status"} & data.keys():
        Reminder.query.filter_by(source_type="Task", source_id=task.id).delete()
        if task.due_at and task.status != "Completed":
            try:
                due = datetime.fromisoformat(task.due_at)
                make_reminder(f"Deadline approaching: {task.title}",
                              (due - timedelta(hours=24)).isoformat(),
                              task.category, "Task", task.id)
            except (TypeError, ValueError):
                pass

    db.session.commit()
    return jsonify(task_dict(task))


@app.delete("/api/tasks/<int:task_id>")
def delete_task(task_id):
    task = db.session.get(Task, task_id)

    if not task:
        return jsonify({"error": "Task not found"}), 404

    Reminder.query.filter_by(
        source_type="Task", source_id=task_id
    ).delete()

    db.session.delete(task)
    db.session.commit()

    return jsonify({"success": True})


# -----------------------------
# CALENDAR
# -----------------------------

@app.post("/api/events")
def create_event():
    data = request.json or {}

    if not data.get("title") or not data.get("start_at"):
        return jsonify({"error": "Title and start time are required"}), 400

    event = Event(
        title=data["title"],
        category=data.get("category", "Personal"),
        start_at=data["start_at"],
        end_at=data.get("end_at"),
        description=data.get("description", "")
    )

    db.session.add(event)
    db.session.flush()

    try:
        start = datetime.fromisoformat(event.start_at)
        alert_time = start - timedelta(minutes=15)

        make_reminder(
            f"Coming up: {event.title}",
            alert_time.isoformat(),
            event.category,
            "Event",
            event.id
        )
    except ValueError:
        pass

    db.session.commit()
    return jsonify(event_dict(event)), 201


@app.delete("/api/events/<int:event_id>")
def delete_event(event_id):
    event = db.session.get(Event, event_id)

    if not event:
        return jsonify({"error": "Event not found"}), 404

    Reminder.query.filter_by(
        source_type="Event", source_id=event_id
    ).delete()

    db.session.delete(event)
    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# UNIVERSAL REMINDERS
# -----------------------------

@app.post("/api/reminders")
def create_reminder():
    data = request.json or {}

    if not data.get("title") or not data.get("remind_at"):
        return jsonify({"error": "Title and reminder time are required"}), 400

    reminder = Reminder(
        title=data["title"],
        remind_at=data["remind_at"],
        category=data.get("category", "General")
    )

    db.session.add(reminder)
    db.session.commit()

    return jsonify(reminder_dict(reminder)), 201


@app.get("/api/reminders/due")
def due_reminders():
    current = now_local().isoformat(timespec="minutes")

    due = Reminder.query.filter(
        Reminder.completed.is_(False),
        Reminder.notified.is_(False),
        Reminder.remind_at <= current
    ).all()

    results = []

    for reminder in due:
        results.append(reminder_dict(reminder))
        reminder.notified = True

    db.session.commit()
    return jsonify(results)


@app.post("/api/reminders/<int:reminder_id>/complete")
def complete_reminder(reminder_id):
    reminder = db.session.get(Reminder, reminder_id)

    if not reminder:
        return jsonify({"error": "Reminder not found"}), 404

    reminder.completed = True
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/reminders/<int:reminder_id>/snooze")
def snooze_reminder(reminder_id):
    reminder = db.session.get(Reminder, reminder_id)

    if not reminder:
        return jsonify({"error": "Reminder not found"}), 404

    reminder.remind_at = (
        now_local() + timedelta(minutes=10)
    ).isoformat()
    reminder.notified = False

    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# STUDY SESSIONS / PROGRESS
# -----------------------------

NO_SUBJECT_MSG = "Pick one of your subjects first. Add subjects on the Timetable page."


@app.post("/api/sessions")
def save_session():
    data = request.json or {}
    subject = plus["canonical_subject"](data.get("subject"))
    if not subject:
        return jsonify({"error": NO_SUBJECT_MSG}), 400
    try:
        minutes = max(0, min(int(data.get("minutes", 0)), 1440))
    except (TypeError, ValueError):
        return jsonify({"error": "Minutes must be a number."}), 400

    db.session.add(StudySession(subject=subject, minutes=minutes))
    db.session.commit()
    return jsonify({"success": True}), 201


# -----------------------------
# PERSONAL GOALS / HOBBIES
# -----------------------------

@app.post("/api/goals")
def create_goal():
    data = request.json or {}

    if not data.get("title"):
        return jsonify({"error": "Goal title is required"}), 400

    try:
        target = max(1, int(data.get("target", 1)))
    except (TypeError, ValueError):
        return jsonify({"error": "Target must be a number."}), 400

    goal = Goal(
        title=data["title"],
        category=data.get("category", "Personal"),
        target=target
    )

    db.session.add(goal)
    db.session.commit()
    return jsonify(goal_dict(goal)), 201


@app.patch("/api/goals/<int:goal_id>")
def update_goal(goal_id):
    goal = db.session.get(Goal, goal_id)

    if not goal:
        return jsonify({"error": "Goal not found"}), 404

    data = request.json or {}

    if "progress" in data:
        try:
            goal.progress = max(0, int(data["progress"]))
        except (TypeError, ValueError):
            return jsonify({"error": "Progress must be a number."}), 400

    goal.completed = goal.progress >= goal.target

    db.session.commit()
    return jsonify(goal_dict(goal))


# -----------------------------
# PERSONALISATION
# -----------------------------

@app.get("/api/preferences")
def get_preferences():
    return jsonify({
        item.key: item.value
        for item in Preference.query.all()
    })


@app.post("/api/preferences")
def save_preferences():
    data = request.json or {}

    for key, value in data.items():
        item = Preference.query.filter_by(key=key).first()

        if not item:
            item = Preference(key=key)
            db.session.add(item)

        item.value = str(value)

    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# FAMILY CONNECT
# -----------------------------

@app.get("/api/family")
def get_family_settings():
    settings = FamilySettings.query.first()

    if not settings:
        return jsonify({
            "connected": False,
            "share_academic_progress": False,
            "share_calendar": False,
            "share_goals": False
        })

    return jsonify({
        "connected": False,
        "invite_code": settings.invite_code,
        "share_academic_progress": settings.share_academic_progress,
        "share_calendar": settings.share_calendar,
        "share_goals": settings.share_goals
    })


@app.post("/api/family")
def save_family_settings():
    import secrets

    settings = FamilySettings.query.first()

    if not settings:
        settings = FamilySettings(
            invite_code=secrets.token_urlsafe(12)
        )
        db.session.add(settings)

    data = request.json or {}

    settings.share_academic_progress = bool(
        data.get("share_academic_progress", False)
    )
    settings.share_calendar = bool(
        data.get("share_calendar", False)
    )
    settings.share_goals = bool(
        data.get("share_goals", False)
    )

    db.session.commit()

    return jsonify({
        "success": True,
        "invite_code": settings.invite_code
    })


# -----------------------------
# POMODORO CAFE HISTORY
# -----------------------------

@app.post("/api/session")
def save_cafe_session():
    data = request.json or {}
    subject = plus["canonical_subject"](data.get("subject"))
    if not subject:
        return jsonify({"error": NO_SUBJECT_MSG}), 400
    try:
        duration = max(1, min(int(data.get("duration", 25)), 240))
    except (TypeError, ValueError):
        return jsonify({"error": "Duration must be a number."}), 400
    task = str(data.get("task", "")).strip() or f"{subject} study"
    session = CafeSession(
        name=str(data.get("name", "Student"))[:100] or "Student",
        drink=str(data.get("drink", "Tea"))[:50],
        duration=duration, task=task[:240], subject=subject
    )
    db.session.add(session)
    # Only the student's own subject is recorded, so study stats stay clean.
    db.session.add(StudySession(subject=subject, minutes=duration))
    db.session.commit()
    return jsonify({"success": True, "id": session.id}), 201


@app.get("/api/history")
def cafe_history():
    sessions = CafeSession.query.order_by(CafeSession.id.desc()).limit(50).all()
    return jsonify([{
        "id": item.id,
        "name": item.name,
        "drink": item.drink,
        "duration": item.duration,
        "task": item.task,
        "subject": item.subject or "",
        "created_at": item.created_at,
        "completed_at": item.created_at
    } for item in sessions])


# -----------------------------
# DATABASE INITIALISATION
# -----------------------------

from plus_routes import init_plus
plus = init_plus(app, db, {
    "Task": Task, "Event": Event, "Reminder": Reminder, "StudySession": StudySession,
    "Goal": Goal, "Preference": Preference, "CafeSession": CafeSession,
})


def ensure_columns():
    """Tiny migration: add columns introduced after a student's database was first created."""
    from sqlalchemy import inspect, text
    wanted = {
        "cafe_session": [("subject", "VARCHAR(100) DEFAULT ''")],
        "event": [("source", "VARCHAR(60) DEFAULT ''")],
    }
    insp = inspect(db.engine)
    for table, cols in wanted.items():
        if table not in insp.get_table_names():
            continue
        have = {c["name"] for c in insp.get_columns(table)}
        for name, ddl in cols:
            if name not in have:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}"))
    db.session.commit()


with app.app_context():
    db.create_all()
    ensure_columns()


if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG") == "1", host="127.0.0.1", port=5000)
