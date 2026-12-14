import os
import json
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory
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
    return jsonify({"week": week, "streak": streak,
                    "today": per_day.get(today.isoformat(), 0),
                    "total": sum(per_day.values())})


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

@app.post("/api/sessions")
def save_session():
    data = request.json or {}
    minutes = max(0, min(int(data.get("minutes", 0)), 1440))

    session = StudySession(
        subject=data.get("subject", "General"),
        minutes=minutes
    )

    db.session.add(session)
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

    goal = Goal(
        title=data["title"],
        category=data.get("category", "Personal"),
        target=max(1, int(data.get("target", 1)))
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
        goal.progress = max(0, int(data["progress"]))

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
# AI STUDY + LIFE PLANNER
# -----------------------------

@app.post("/api/ai-plan")
def ai_plan():
    data = request.json or {}

    tasks = Task.query.filter(
        Task.status != "Completed"
    ).all()

    goals = Goal.query.filter_by(completed=False).all()

    preferences = {
        item.key: item.value
        for item in Preference.query.all()
    }

    context = {
        "pending_tasks": [task_dict(t) for t in tasks],
        "personal_goals": [goal_dict(g) for g in goals],
        "preferences": preferences,
        "available_hours": data.get("available_hours", 4),
        "other_commitments": data.get("other_commitments", "")
    }

    api_key = os.getenv("OPENAI_API_KEY")

    if api_key:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key)

            response = client.responses.create(
                model="gpt-4.1-mini",
                instructions=(
                    "You are StudySync, a practical student life assistant. "
                    "Create a balanced, realistic schedule. Include academic "
                    "work, hobbies, family time, meals, rest and short breaks "
                    "when appropriate. Prioritise urgent deadlines. Never "
                    "schedule every minute. Return clear plain text."
                ),
                input=json.dumps(context)
            )

            return jsonify({
                "plan": response.output_text,
                "source": "AI"
            })

        except Exception as error:
            print("AI error:", error)

    # Fallback when no API key is configured.
    pending = [
        f"- {t.title} ({t.priority} priority, {t.subject})"
        for t in tasks
    ]

    hobby_list = [
        f"- {g.title} ({g.category})"
        for g in goals
    ]

    plan = "YOUR STUDYSYNC PLAN\n\n"

    plan += "PRIORITY TASKS\n"
    plan += "\n".join(pending) if pending else "No pending tasks."

    plan += "\n\nPERSONAL GOALS\n"
    plan += "\n".join(hobby_list) if hobby_list else "Add a personal goal."

    plan += (
        "\n\nRemember to include breaks, meals, family time "
        "and free time in your day."
    )

    return jsonify({"plan": plan, "source": "Basic planner"})


# -----------------------------
# POMODORO CAFE HISTORY
# -----------------------------

@app.post("/api/session")
def save_cafe_session():
    data = request.json or {}
    task = str(data.get("task", "")).strip()
    if not task:
        return jsonify({"error": "Please enter the task you completed."}), 400
    session = CafeSession(
        name=str(data.get("name", "Student"))[:100],
        drink=str(data.get("drink", "Tea"))[:50],
        duration=max(1, min(int(data.get("duration", 25)), 240)),
        task=task[:240]
    )
    db.session.add(session)
    db.session.add(StudySession(subject=task[:100], minutes=session.duration))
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
        "created_at": item.created_at
    } for item in sessions])


# -----------------------------
# DATABASE INITIALISATION
# -----------------------------

from plus_routes import init_plus
plus = init_plus(app, db, Task)

with app.app_context():
    db.create_all()


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
