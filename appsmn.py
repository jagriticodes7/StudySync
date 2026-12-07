import os
import json
import secrets
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.utils import secure_filename
from dotenv import load_dotenv

import ai_agent

load_dotenv()

app = Flask(__name__)

app.config["SECRET_KEY"] = os.getenv(
    "SECRET_KEY", "development-key-change-before-deployment"
)
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app.config["SQLALCHEMY_DATABASE_URI"] = (
    "sqlite:///" + os.path.join(BASE_DIR, "studysync.db").replace("\\", "/")
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024  # 25 MB upload limit

db = SQLAlchemy(app)

SUBJECT_PALETTE = [
    "#4f7d5f", "#5b7bb2", "#b96e59", "#8c6bb1",
    "#c28d38", "#3f8d8d", "#b55d7c", "#6f7f48"
]


# -----------------------------
# DATABASE MODELS
# -----------------------------

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    color = db.Column(db.String(20), default="#4f7d5f")
    exam_date = db.Column(db.String(30), default="")
    is_ai_generated = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(100), default="General")
    description = db.Column(db.Text, default="")
    deadline = db.Column(db.String(30), default="")
    progress = db.Column(db.Integer, default=0)
    status = db.Column(db.String(30), default="In Progress")
    is_ai_generated = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class Task(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    subject = db.Column(db.String(100), default="Personal")
    category = db.Column(db.String(50), default="Academic")
    priority = db.Column(db.String(20), default="Medium")
    due_at = db.Column(db.String(30))
    status = db.Column(db.String(30), default="Pending")
    is_ai_generated = db.Column(db.Boolean, default=False)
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
    task_id = db.Column(db.Integer, nullable=True)
    session_type = db.Column(db.String(30), default="Focus")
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
    contact_name = db.Column(db.String(100), default="")
    contact_phone = db.Column(db.String(40), default="")
    support_note = db.Column(db.Text, default="Hey! Feeling a bit overwhelmed with studies today. Can we talk for a few minutes?")


class CafeSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), default="Student")
    drink = db.Column(db.String(50), default="Tea")
    duration = db.Column(db.Integer, default=25)
    task = db.Column(db.String(240), nullable=False)
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class UploadedFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject_tag = db.Column(db.String(100), default="")
    filename = db.Column(db.String(200), nullable=False)
    stored_name = db.Column(db.String(240), default="")
    file_type = db.Column(db.String(30), default="text")
    preview_text = db.Column(db.Text, default="")
    extracted_text = db.Column(db.Text, default="")
    file_size = db.Column(db.Integer, default=0)
    uploaded_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class SyllabusTopic(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject_name = db.Column(db.String(100), nullable=False)
    chapter_title = db.Column(db.String(140), default="Core Topics")
    topic_name = db.Column(db.String(160), nullable=False)
    importance = db.Column(db.String(20), default="Medium")
    weightage = db.Column(db.String(50), default="")
    deadline = db.Column(db.String(50), default="")
    difficulty = db.Column(db.String(20), default="Medium")
    source_file = db.Column(db.String(200), default="")
    source_excerpt = db.Column(db.Text, default="")
    is_weak = db.Column(db.Boolean, default=False)
    confirmed = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class StudyScheduleBlock(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    day_index = db.Column(db.Integer, default=0)
    day_date = db.Column(db.String(20), default="")
    day_label = db.Column(db.String(40), default="")
    block_type = db.Column(db.String(30), default="Study")  # Study | Break | Revision
    subject = db.Column(db.String(100), default="General")
    topic = db.Column(db.String(180), default="")
    difficulty = db.Column(db.String(20), default="Medium")
    start_time = db.Column(db.String(15), default="09:00")
    end_time = db.Column(db.String(15), default="09:50")
    duration_minutes = db.Column(db.Integer, default=50)
    completed = db.Column(db.Boolean, default=False)
    notes = db.Column(db.Text, default="")


class SavedQuiz(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(100), nullable=False)
    chapter = db.Column(db.String(140), default="All chapters")
    questions_json = db.Column(db.Text, nullable=False)
    last_score = db.Column(db.Integer, nullable=True)
    total_questions = db.Column(db.Integer, default=0)
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


class SavedFlashcard(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    subject = db.Column(db.String(100), nullable=False)
    chapter = db.Column(db.String(140), default="Core Topics")
    topic = db.Column(db.String(160), default="Key Concept")
    front = db.Column(db.Text, nullable=False)
    back = db.Column(db.Text, nullable=False)
    source_quote = db.Column(db.Text, default="")
    status = db.Column(db.String(30), default="Still Learning")  # Still Learning | Known
    created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat())


# -----------------------------
# HELPERS & SCHEMA MIGRATION
# -----------------------------

def ensure_schema():
    """Safely add new columns to pre-existing SQLite tables without losing old data."""
    migrations = [
        ("task", "is_ai_generated", "BOOLEAN DEFAULT 0"),
        ("study_session", "task_id", "INTEGER"),
        ("study_session", "session_type", "VARCHAR(30) DEFAULT 'Focus'"),
        ("family_settings", "contact_name", "VARCHAR(100) DEFAULT ''"),
        ("family_settings", "contact_phone", "VARCHAR(40) DEFAULT ''"),
        ("family_settings", "support_note", "TEXT DEFAULT ''"),
    ]
    for table, col, col_def in migrations:
        try:
            cols = [row[1] for row in db.session.execute(text(f"PRAGMA table_info({table})")).fetchall()]
            if cols and col not in cols:
                db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {col_def}"))
                db.session.commit()
        except Exception as exc:
            db.session.rollback()
            print(f"Schema check skipped for {table}.{col}: {exc}")


def now_local():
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


def ensure_subject_exists(name, color=None, exam_date="", is_ai=False):
    clean = (name or "").strip()
    if not clean or clean.lower() in {"personal", "general", "rest & recharge"}:
        return None
    existing = Subject.query.filter(db.func.lower(Subject.name) == clean.lower()).first()
    if existing:
        if exam_date and not existing.exam_date:
            existing.exam_date = exam_date
        return existing
    count = Subject.query.count()
    chosen_color = color or SUBJECT_PALETTE[count % len(SUBJECT_PALETTE)]
    subj = Subject(
        name=clean,
        color=chosen_color,
        exam_date=exam_date or "",
        is_ai_generated=is_ai
    )
    db.session.add(subj)
    return subj


def subject_dict(s):
    return {
        "id": s.id,
        "name": s.name,
        "color": s.color,
        "exam_date": s.exam_date,
        "is_ai_generated": bool(s.is_ai_generated)
    }


def project_dict(p):
    return {
        "id": p.id,
        "title": p.title,
        "subject": p.subject,
        "description": p.description,
        "deadline": p.deadline,
        "progress": p.progress,
        "status": p.status,
        "is_ai_generated": bool(p.is_ai_generated)
    }


def task_dict(task):
    return {
        "id": task.id,
        "title": task.title,
        "subject": task.subject,
        "category": task.category,
        "priority": task.priority,
        "due_at": task.due_at,
        "status": task.status,
        "is_ai_generated": bool(getattr(task, "is_ai_generated", False))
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


def upload_dict(u, include_full=False):
    d = {
        "id": u.id,
        "subject_tag": u.subject_tag,
        "filename": u.filename,
        "file_type": u.file_type,
        "preview_text": u.preview_text,
        "file_size": u.file_size,
        "uploaded_at": u.uploaded_at,
        "raw_url": f"/api/ai/uploads/{u.id}/raw" if u.stored_name else ""
    }
    if include_full:
        d["extracted_text"] = u.extracted_text
    return d


def topic_dict(t):
    return {
        "id": t.id,
        "subject_name": t.subject_name,
        "chapter_title": t.chapter_title,
        "topic_name": t.topic_name,
        "importance": t.importance,
        "weightage": t.weightage,
        "deadline": t.deadline,
        "difficulty": t.difficulty,
        "source_file": t.source_file,
        "source_excerpt": t.source_excerpt,
        "is_weak": bool(t.is_weak),
        "confirmed": bool(t.confirmed)
    }


def schedule_dict(b):
    return {
        "id": b.id,
        "day_index": b.day_index,
        "day_date": b.day_date,
        "day_label": b.day_label,
        "block_type": b.block_type,
        "subject": b.subject,
        "topic": b.topic,
        "difficulty": b.difficulty,
        "start_time": b.start_time,
        "end_time": b.end_time,
        "duration_minutes": b.duration_minutes,
        "completed": bool(b.completed),
        "notes": b.notes
    }


def quiz_dict(q):
    try:
        questions = json.loads(q.questions_json or "[]")
    except Exception:
        questions = []
    return {
        "id": q.id,
        "subject": q.subject,
        "chapter": q.chapter,
        "questions": questions,
        "last_score": q.last_score,
        "total_questions": q.total_questions,
        "created_at": q.created_at
    }


def flashcard_dict(c):
    return {
        "id": c.id,
        "subject": c.subject,
        "chapter": c.chapter,
        "topic": c.topic,
        "front": c.front,
        "back": c.back,
        "source_quote": c.source_quote,
        "status": c.status
    }


# -----------------------------
# MAIN PAGES & STATIC ROUTES
# -----------------------------

@app.route("/")
def home():
    return render_template("index.html")


@app.route("/cafe")
def cafe():
    return render_template("cafe.html")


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
# INITIAL BOOTSTRAP DATA
# -----------------------------

@app.get("/api/bootstrap")
def bootstrap():
    subjects = Subject.query.order_by(Subject.name).all()
    projects = Project.query.order_by(Project.id.desc()).all()
    tasks = Task.query.order_by(Task.id.desc()).all()
    events = Event.query.order_by(Event.start_at).all()
    reminders = Reminder.query.order_by(Reminder.remind_at).all()
    goals = Goal.query.order_by(Goal.id.desc()).all()

    uploads = UploadedFile.query.order_by(UploadedFile.id.desc()).all()
    topics = SyllabusTopic.query.order_by(SyllabusTopic.subject_name, SyllabusTopic.id).all()
    schedule_blocks = StudyScheduleBlock.query.order_by(
        StudyScheduleBlock.day_index, StudyScheduleBlock.start_time, StudyScheduleBlock.id
    ).all()
    quizzes = SavedQuiz.query.order_by(SavedQuiz.id.desc()).all()
    flashcards = SavedFlashcard.query.order_by(SavedFlashcard.id).all()

    today_prefix = datetime.now().date().isoformat()
    focus_sessions = StudySession.query.filter(
        (StudySession.session_type == "Focus") | (StudySession.session_type.is_(None))
    ).all()
    total_minutes = sum(s.minutes or 0 for s in focus_sessions)
    today_minutes = sum((s.minutes or 0) for s in focus_sessions if (s.session_date or "").startswith(today_prefix))
    today_sessions = sum(1 for s in focus_sessions if (s.session_date or "").startswith(today_prefix))

    completed_tasks = Task.query.filter_by(status="Completed").count()
    total_tasks = Task.query.count()

    return jsonify({
        "subjects": [subject_dict(s) for s in subjects],
        "projects": [project_dict(p) for p in projects],
        "tasks": [task_dict(t) for t in tasks],
        "events": [event_dict(e) for e in events],
        "reminders": [reminder_dict(r) for r in reminders],
        "goals": [goal_dict(g) for g in goals],
        "ai": {
            "unlocked": len(uploads) > 0,
            "uploads": [upload_dict(u) for u in uploads],
            "topics": [topic_dict(t) for t in topics],
            "schedule": [schedule_dict(b) for b in schedule_blocks],
            "quizzes": [quiz_dict(q) for q in quizzes],
            "flashcards": [flashcard_dict(c) for c in flashcards]
        },
        "progress": {
            "total_tasks": total_tasks,
            "completed_tasks": completed_tasks,
            "completion_rate": round(
                completed_tasks / total_tasks * 100
            ) if total_tasks else 0,
            "study_minutes": total_minutes,
            "today_minutes": today_minutes,
            "today_sessions": today_sessions,
            "total_sessions": len(focus_sessions)
        }
    })


# -----------------------------
# SUBJECTS CRUD
# -----------------------------

@app.get("/api/subjects")
def list_subjects():
    return jsonify([subject_dict(s) for s in Subject.query.order_by(Subject.name).all()])


@app.post("/api/subjects")
def create_subject():
    data = request.json or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "Subject name is required"}), 400
    existing = Subject.query.filter(db.func.lower(Subject.name) == name.lower()).first()
    if existing:
        return jsonify({"error": "A subject with this name already exists"}), 400

    subj = Subject(
        name=name[:100],
        color=data.get("color") or SUBJECT_PALETTE[Subject.query.count() % len(SUBJECT_PALETTE)],
        exam_date=data.get("exam_date", "")
    )
    db.session.add(subj)
    db.session.commit()
    return jsonify(subject_dict(subj)), 201


@app.patch("/api/subjects/<int:subject_id>")
def update_subject(subject_id):
    subj = db.session.get(Subject, subject_id)
    if not subj:
        return jsonify({"error": "Subject not found"}), 404
    data = request.json or {}
    old_name = subj.name
    if "name" in data and data["name"].strip():
        new_name = data["name"].strip()[:100]
        subj.name = new_name
        # Keep existing tasks/projects in sync when a subject is renamed
        if new_name != old_name:
            Task.query.filter_by(subject=old_name).update({"subject": new_name})
            Project.query.filter_by(subject=old_name).update({"subject": new_name})
    if "color" in data and data["color"]:
        subj.color = data["color"][:20]
    if "exam_date" in data:
        subj.exam_date = data["exam_date"] or ""
    db.session.commit()
    return jsonify(subject_dict(subj))


@app.delete("/api/subjects/<int:subject_id>")
def delete_subject(subject_id):
    subj = db.session.get(Subject, subject_id)
    if not subj:
        return jsonify({"error": "Subject not found"}), 404
    db.session.delete(subj)
    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# PROJECTS CRUD
# -----------------------------

@app.post("/api/projects")
def create_project():
    data = request.json or {}
    title = (data.get("title") or "").strip()
    if not title:
        return jsonify({"error": "Project title is required"}), 400

    progress = max(0, min(100, int(data.get("progress", 0) or 0)))
    subj_name = (data.get("subject") or "General").strip()
    ensure_subject_exists(subj_name)

    proj = Project(
        title=title[:200],
        subject=subj_name[:100],
        description=(data.get("description") or "").strip(),
        deadline=data.get("deadline") or "",
        progress=progress,
        status="Completed" if progress >= 100 else "In Progress"
    )
    db.session.add(proj)
    db.session.commit()
    return jsonify(project_dict(proj)), 201


@app.patch("/api/projects/<int:project_id>")
def update_project(project_id):
    proj = db.session.get(Project, project_id)
    if not proj:
        return jsonify({"error": "Project not found"}), 404
    data = request.json or {}
    for field in ("title", "subject", "description", "deadline"):
        if field in data:
            setattr(proj, field, (data[field] or "").strip())
    if "progress" in data:
        proj.progress = max(0, min(100, int(data["progress"])))
        proj.status = "Completed" if proj.progress >= 100 else "In Progress"
    elif "status" in data:
        proj.status = data["status"]
        if proj.status == "Completed":
            proj.progress = 100
    db.session.commit()
    return jsonify(project_dict(proj))


@app.delete("/api/projects/<int:project_id>")
def delete_project(project_id):
    proj = db.session.get(Project, project_id)
    if not proj:
        return jsonify({"error": "Project not found"}), 404
    db.session.delete(proj)
    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# TASKS / ACADEMIC HUB
# -----------------------------

@app.get("/api/stats")
def stats():
    today = datetime.now().date()
    per_day = {}
    for sess in StudySession.query.all():
        if sess.session_type and sess.session_type != "Focus":
            continue
        day = (sess.session_date or "")[:10]
        per_day[day] = per_day.get(day, 0) + (sess.minutes or 0)
    week = [
        {"date": (today - timedelta(days=i)).isoformat(),
         "minutes": per_day.get((today - timedelta(days=i)).isoformat(), 0)}
        for i in range(6, -1, -1)
    ]
    streak, d = 0, today
    if per_day.get(d.isoformat(), 0) == 0:
        d -= timedelta(days=1)
    while per_day.get(d.isoformat(), 0) > 0:
        streak += 1
        d -= timedelta(days=1)
    return jsonify({
        "week": week,
        "streak": streak,
        "today": per_day.get(today.isoformat(), 0),
        "total": sum(per_day.values())
    })


@app.post("/api/tasks")
def create_task():
    data = request.json or {}

    if not data.get("title", "").strip():
        return jsonify({"error": "Task title is required"}), 400

    subj = (data.get("subject") or "Personal").strip()
    ensure_subject_exists(subj)

    task = Task(
        title=data["title"].strip(),
        subject=subj,
        category=data.get("category", "Academic"),
        priority=data.get("priority", "Medium"),
        due_at=data.get("due_at") or None
    )

    db.session.add(task)
    db.session.flush()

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

    if "subject" in data and data["subject"]:
        ensure_subject_exists(data["subject"])

    db.session.commit()
    return jsonify(task_dict(task))


@app.delete("/api/tasks/<int:task_id>")
def delete_task(task_id):
    task = db.session.get(Task, task_id)
    if not task:
        return jsonify({"error": "Task not found"}), 404

    Reminder.query.filter_by(source_type="Task", source_id=task_id).delete()
    db.session.delete(task)
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/tasks/reschedule-today")
def reschedule_today_tasks():
    """
    Kind support action: gently moves pending tasks due today or overdue to tomorrow
    so overwhelmed students can take a guilt-free break.
    """
    now = datetime.now()
    today_str = now.date().isoformat()
    tomorrow_date = now.date() + timedelta(days=1)

    pending = Task.query.filter(Task.status != "Completed").all()
    moved = 0
    for t in pending:
        due_str = (t.due_at or "")[:10]
        if due_str and due_str <= today_str:
            time_part = (t.due_at or "")[11:16] or "17:00"
            t.due_at = f"{tomorrow_date.isoformat()}T{time_part}"
            moved += 1

    db.session.commit()
    return jsonify({
        "success": True,
        "rescheduled_count": moved,
        "new_date": tomorrow_date.isoformat()
    })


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

    Reminder.query.filter_by(source_type="Event", source_id=event_id).delete()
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
    reminder.remind_at = (now_local() + timedelta(minutes=10)).isoformat()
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
    task_id = data.get("task_id")

    session = StudySession(
        subject=data.get("subject", "General") or "General",
        task_id=int(task_id) if task_id else None,
        session_type=data.get("session_type", "Focus"),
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
# FAMILY CONNECT & SUPPORT
# -----------------------------

@app.get("/api/family")
def get_family_settings():
    settings = FamilySettings.query.first()
    if not settings:
        return jsonify({
            "connected": False,
            "share_academic_progress": False,
            "share_calendar": False,
            "share_goals": False,
            "contact_name": "",
            "contact_phone": "",
            "support_note": "Hey! Feeling a bit overwhelmed with studies today. Can we talk for a few minutes?"
        })

    return jsonify({
        "connected": bool(settings.contact_phone),
        "invite_code": settings.invite_code,
        "share_academic_progress": settings.share_academic_progress,
        "share_calendar": settings.share_calendar,
        "share_goals": settings.share_goals,
        "contact_name": settings.contact_name or "",
        "contact_phone": settings.contact_phone or "",
        "support_note": settings.support_note or "Hey! Feeling a bit overwhelmed with studies today. Can we talk for a few minutes?"
    })


@app.post("/api/family")
def save_family_settings():
    settings = FamilySettings.query.first()
    if not settings:
        settings = FamilySettings(invite_code=secrets.token_urlsafe(12))
        db.session.add(settings)

    data = request.json or {}
    if "share_academic_progress" in data:
        settings.share_academic_progress = bool(data["share_academic_progress"])
    if "share_calendar" in data:
        settings.share_calendar = bool(data["share_calendar"])
    if "share_goals" in data:
        settings.share_goals = bool(data["share_goals"])
    if "contact_name" in data:
        settings.contact_name = (data.get("contact_name") or "").strip()[:100]
    if "contact_phone" in data:
        settings.contact_phone = (data.get("contact_phone") or "").strip()[:40]
    if "support_note" in data:
        settings.support_note = (data.get("support_note") or "").strip()[:500]

    db.session.commit()
    return jsonify({
        "success": True,
        "invite_code": settings.invite_code,
        "contact_name": settings.contact_name,
        "contact_phone": settings.contact_phone,
        "support_note": settings.support_note
    })


# -----------------------------
# AI SYLLABUS UPLOAD -> RESEARCH -> SCHEDULE -> QUIZ & FLASHCARDS
# -----------------------------

@app.post("/api/ai/upload")
def ai_upload_files():
    """Step 1: Upload syllabus/notes (PDF, TXT, MD, DOCX, Images, or pasted text)."""
    saved = []

    if request.content_type and "multipart/form-data" in request.content_type:
        subject_tag = (request.form.get("subject_tag") or "").strip()
        manual_note = (request.form.get("manual_note") or "").strip()
        files = request.files.getlist("files") or request.files.getlist("file")

        for f in files:
            if not f or not f.filename:
                continue
            orig_name = os.path.basename(f.filename)
            safe_name = f"{secrets.token_hex(4)}_{secure_filename(orig_name) or 'upload'}"
            save_path = os.path.join(UPLOAD_DIR, safe_name)
            f.save(save_path)
            size = os.path.getsize(save_path)

            parsed = ai_agent.extract_text_from_upload(save_path, orig_name, manual_note=manual_note)
            rec = UploadedFile(
                subject_tag=subject_tag,
                filename=orig_name,
                stored_name=safe_name,
                file_type=parsed["file_type"],
                preview_text=parsed["preview_text"] or (f"Image uploaded: {orig_name}" if parsed["file_type"] == "image" else ""),
                extracted_text=parsed["extracted_text"],
                file_size=size
            )
            db.session.add(rec)
            db.session.flush()
            saved.append(upload_dict(rec))

        # Allow pasted text alongside or without files
        pasted = (request.form.get("pasted_text") or "").strip()
        if pasted and not saved:
            fname = (request.form.get("filename") or f"{subject_tag or 'Syllabus'}_Notes.txt").strip()
            rec = UploadedFile(
                subject_tag=subject_tag,
                filename=fname,
                stored_name="",
                file_type="text",
                preview_text=pasted[:600] + ("..." if len(pasted) > 600 else ""),
                extracted_text=pasted,
                file_size=len(pasted.encode("utf-8"))
            )
            db.session.add(rec)
            db.session.flush()
            saved.append(upload_dict(rec))
    else:
        data = request.json or {}
        pasted = (data.get("pasted_text") or "").strip()
        subject_tag = (data.get("subject_tag") or "").strip()
        if not pasted:
            return jsonify({"error": "Please select a file or paste your syllabus text first."}), 400
        fname = (data.get("filename") or f"{subject_tag or 'Syllabus'}_Notes.txt").strip()
        rec = UploadedFile(
            subject_tag=subject_tag,
            filename=fname,
            stored_name="",
            file_type="text",
            preview_text=pasted[:600] + ("..." if len(pasted) > 600 else ""),
            extracted_text=pasted,
            file_size=len(pasted.encode("utf-8"))
        )
        db.session.add(rec)
        db.session.flush()
        saved.append(upload_dict(rec))

    if not saved:
        return jsonify({"error": "No valid file or syllabus text was uploaded."}), 400

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "File uploaded successfully",
        "uploads": saved
    }), 201


@app.get("/api/ai/uploads/<int:upload_id>/raw")
def ai_upload_raw(upload_id):
    rec = db.session.get(UploadedFile, upload_id)
    if not rec or not rec.stored_name:
        return jsonify({"error": "File not found"}), 404
    return send_from_directory(UPLOAD_DIR, rec.stored_name)


@app.delete("/api/ai/uploads/<int:upload_id>")
def ai_delete_upload(upload_id):
    rec = db.session.get(UploadedFile, upload_id)
    if not rec:
        return jsonify({"error": "File not found"}), 404
    if rec.stored_name:
        path = os.path.join(UPLOAD_DIR, rec.stored_name)
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass
    db.session.delete(rec)
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/ai/analyze")
def ai_analyze_syllabus():
    """Step 2: Read and analyze ONLY the uploaded syllabus/notes files."""
    uploads = UploadedFile.query.order_by(UploadedFile.id).all()
    if not uploads:
        return jsonify({
            "error": "Please upload your syllabus first to unlock AI features"
        }), 400

    files_payload = [
        {
            "filename": u.filename,
            "subject_tag": u.subject_tag,
            "extracted_text": u.extracted_text
        }
        for u in uploads
    ]

    result = ai_agent.analyze_syllabus_files(files_payload)
    topics_data = result.get("topics") or []

    if not topics_data:
        return jsonify({
            "error": "Could not find readable text in your uploaded file. If you uploaded an image without text recognition, please add a quick text transcript in the notes field."
        }), 400

    # Replace previous extracted topics with fresh analysis of current uploads
    SyllabusTopic.query.delete()
    created_topics = []
    for item in topics_data:
        row = SyllabusTopic(
            subject_name=item["subject_name"],
            chapter_title=item["chapter_title"],
            topic_name=item["topic_name"],
            importance=item["importance"],
            weightage=item["weightage"],
            deadline=item["deadline"],
            difficulty=item["difficulty"],
            source_file=item["source_file"],
            source_excerpt=item["source_excerpt"],
            is_weak=False,
            confirmed=False
        )
        db.session.add(row)
        db.session.flush()
        created_topics.append(topic_dict(row))

    db.session.commit()
    return jsonify({
        "success": True,
        "message": "AI understood your syllabus",
        "source": result.get("source", "StudySync AI"),
        "topics": created_topics,
        "deadlines": result.get("deadlines", [])
    })


@app.post("/api/ai/topics")
def ai_add_topic():
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    data = request.json or {}
    if not (data.get("subject_name") or "").strip() or not (data.get("topic_name") or "").strip():
        return jsonify({"error": "Subject and topic name are required"}), 400
    row = SyllabusTopic(
        subject_name=data["subject_name"].strip()[:100],
        chapter_title=(data.get("chapter_title") or "Core Topics").strip()[:140],
        topic_name=data["topic_name"].strip()[:160],
        importance=data.get("importance", "Medium"),
        weightage=(data.get("weightage") or "").strip()[:50],
        deadline=(data.get("deadline") or "").strip()[:50],
        difficulty=data.get("difficulty", "Medium"),
        source_file="Manual edit",
        source_excerpt=(data.get("source_excerpt") or "").strip(),
        is_weak=bool(data.get("is_weak", False)),
        confirmed=True
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(topic_dict(row)), 201


@app.patch("/api/ai/topics/<int:topic_id>")
def ai_update_topic(topic_id):
    row = db.session.get(SyllabusTopic, topic_id)
    if not row:
        return jsonify({"error": "Topic not found"}), 404
    data = request.json or {}
    for field in ("subject_name", "chapter_title", "topic_name", "importance", "weightage", "deadline", "difficulty"):
        if field in data:
            setattr(row, field, str(data[field]).strip())
    if "is_weak" in data:
        row.is_weak = bool(data["is_weak"])
    if "confirmed" in data:
        row.confirmed = bool(data["confirmed"])
    db.session.commit()
    return jsonify(topic_dict(row))


@app.delete("/api/ai/topics/<int:topic_id>")
def ai_delete_topic(topic_id):
    row = db.session.get(SyllabusTopic, topic_id)
    if not row:
        return jsonify({"error": "Topic not found"}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/ai/confirm-sync")
def ai_confirm_and_sync():
    """
    Confirm the analyzed syllabus and auto-fill Subjects, Tasks, Deadlines, and Projects
    into the main workspace so Dashboard & Tasks reflect the learned syllabus.
    """
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400

    topics = SyllabusTopic.query.all()
    if not topics:
        return jsonify({"error": "Please analyze your uploaded syllabus first."}), 400

    for t in topics:
        t.confirmed = True
        ensure_subject_exists(t.subject_name, exam_date=t.deadline, is_ai=True)

    # Auto-create tasks for chapters/topics that aren't already in Task table
    existing_titles = {t.title.lower() for t in Task.query.all()}
    today = datetime.now().date()
    added_tasks = 0

    for idx, t in enumerate(topics):
        task_title = f"{t.chapter_title}: {t.topic_name}" if t.chapter_title and t.chapter_title != "Core Topics" else t.topic_name
        task_title = task_title[:180]
        if task_title.lower() in existing_titles:
            continue

        # Spread initial AI tasks across upcoming days or use extracted deadline
        due_iso = None
        if t.deadline:
            try:
                # Attempt standard ISO parse
                dt = datetime.fromisoformat(t.deadline[:10])
                due_iso = f"{dt.date().isoformat()}T18:00"
            except ValueError:
                due_iso = f"{(today + timedelta(days=idx % 7)).isoformat()}T18:00"
        else:
            due_iso = f"{(today + timedelta(days=idx % 7)).isoformat()}T18:00"

        prio = "High" if (t.is_weak or t.importance == "High") else ("Low" if t.importance == "Low" else "Medium")
        new_task = Task(
            title=task_title,
            subject=t.subject_name,
            category="Academic",
            priority=prio,
            due_at=due_iso,
            status="Pending",
            is_ai_generated=True
        )
        db.session.add(new_task)
        existing_titles.add(task_title.lower())
        added_tasks += 1

    # Also auto-create a Project per subject if none exists yet for that subject
    existing_proj_subjects = {p.subject.lower() for p in Project.query.all()}
    added_projects = 0
    for subj_name in {t.subject_name for t in topics}:
        if subj_name.lower() not in existing_proj_subjects:
            subj_topics = [t for t in topics if t.subject_name == subj_name]
            deadline = next((t.deadline for t in subj_topics if t.deadline), "")
            db.session.add(Project(
                title=f"{subj_name} Exam & Syllabus Mastery",
                subject=subj_name,
                description=f"Covers {len(subj_topics)} extracted topic(s) from your uploaded syllabus.",
                deadline=deadline,
                progress=0,
                status="In Progress",
                is_ai_generated=True
            ))
            added_projects += 1

    db.session.commit()
    return jsonify({
        "success": True,
        "added_tasks": added_tasks,
        "added_projects": added_projects
    })


@app.post("/api/ai/schedule")
def ai_generate_schedule():
    """Step 3: Generate a manageable weekly schedule from the analyzed syllabus."""
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400

    topics = SyllabusTopic.query.all()
    if not topics:
        return jsonify({"error": "Please analyze your uploaded syllabus first."}), 400

    data = request.json or {}
    hours_per_day = float(data.get("hours_per_day", 3) or 3)
    exam_date = (data.get("exam_date") or "").strip()
    weak_ids = set(str(x) for x in (data.get("weak_topic_ids") or []))
    weak_names = set(str(x).strip().lower() for x in (data.get("weak_topics") or []))

    for t in topics:
        if str(t.id) in weak_ids or t.topic_name.lower() in weak_names:
            t.is_weak = True
        elif "weak_topic_ids" in data:
            t.is_weak = False
        ensure_subject_exists(t.subject_name, exam_date=exam_date or t.deadline, is_ai=True)

    blocks = ai_agent.generate_study_schedule(
        [topic_dict(t) for t in topics],
        hours_per_day=hours_per_day,
        exam_date=exam_date,
        weak_topics=list(weak_ids | weak_names)
    )

    StudyScheduleBlock.query.delete()
    saved_blocks = []
    for b in blocks:
        row = StudyScheduleBlock(**b)
        db.session.add(row)
        db.session.flush()
        saved_blocks.append(schedule_dict(row))

    db.session.commit()
    return jsonify({
        "success": True,
        "schedule": saved_blocks
    })


@app.post("/api/ai/schedule/block")
def ai_add_schedule_block():
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    data = request.json or {}
    day_index = max(0, min(6, int(data.get("day_index", 0))))
    day_date = (datetime.now().date() + timedelta(days=day_index))
    row = StudyScheduleBlock(
        day_index=day_index,
        day_date=day_date.isoformat(),
        day_label=day_date.strftime("%a, %b %d"),
        block_type=data.get("block_type", "Study"),
        subject=(data.get("subject") or "General").strip(),
        topic=(data.get("topic") or "Study Session").strip(),
        difficulty=data.get("difficulty", "Medium"),
        start_time=data.get("start_time", "16:00"),
        end_time=data.get("end_time", "16:50"),
        duration_minutes=max(10, int(data.get("duration_minutes", 50))),
        completed=False,
        notes=(data.get("notes") or "").strip()
    )
    db.session.add(row)
    db.session.commit()
    return jsonify(schedule_dict(row)), 201


@app.patch("/api/ai/schedule/<int:block_id>")
def ai_update_schedule_block(block_id):
    row = db.session.get(StudyScheduleBlock, block_id)
    if not row:
        return jsonify({"error": "Schedule block not found"}), 404
    data = request.json or {}
    for field in ("subject", "topic", "block_type", "difficulty", "start_time", "end_time", "notes"):
        if field in data:
            setattr(row, field, str(data[field]).strip())
    if "duration_minutes" in data:
        row.duration_minutes = max(5, int(data["duration_minutes"]))
    if "completed" in data:
        row.completed = bool(data["completed"])
    db.session.commit()
    return jsonify(schedule_dict(row))


@app.delete("/api/ai/schedule/<int:block_id>")
def ai_delete_schedule_block(block_id):
    row = db.session.get(StudyScheduleBlock, block_id)
    if not row:
        return jsonify({"error": "Schedule block not found"}), 404
    db.session.delete(row)
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/ai/quiz")
def ai_generate_quiz():
    """Step 4a: Generate a 10-question quiz ONLY from uploaded syllabus/notes."""
    uploads = UploadedFile.query.all()
    if not uploads:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400

    data = request.json or {}
    subject = (data.get("subject") or "").strip()
    chapter = (data.get("chapter") or "All chapters").strip()

    if not subject:
        return jsonify({"error": "Please choose a subject from your uploaded syllabus."}), 400

    topics = SyllabusTopic.query.all()
    res = ai_agent.generate_quiz_from_notes(
        subject=subject,
        chapter=chapter,
        uploaded_files=[upload_dict(u, include_full=True) for u in uploads],
        topics=[topic_dict(t) for t in topics],
        count=10
    )

    if not res.get("found"):
        return jsonify({
            "found": False,
            "message": res.get("message", "Not found in your notes")
        }), 200

    quiz = SavedQuiz(
        subject=subject,
        chapter=chapter,
        questions_json=json.dumps(res["questions"]),
        total_questions=len(res["questions"])
    )
    db.session.add(quiz)
    db.session.commit()
    return jsonify({
        "found": True,
        "message": res.get("message"),
        "quiz": quiz_dict(quiz)
    }), 201


@app.patch("/api/ai/quiz/<int:quiz_id>/score")
def ai_save_quiz_score(quiz_id):
    quiz = db.session.get(SavedQuiz, quiz_id)
    if not quiz:
        return jsonify({"error": "Quiz not found"}), 404
    data = request.json or {}
    quiz.last_score = int(data.get("score", 0))
    db.session.commit()
    return jsonify(quiz_dict(quiz))


@app.post("/api/ai/flashcards")
def ai_generate_flashcards():
    """Step 4b: Generate flashcards ONLY from uploaded syllabus/notes."""
    uploads = UploadedFile.query.all()
    if not uploads:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400

    data = request.json or {}
    subject = (data.get("subject") or "").strip()
    chapter = (data.get("chapter") or "All chapters").strip()

    if not subject:
        return jsonify({"error": "Please choose a subject from your uploaded syllabus."}), 400

    topics = SyllabusTopic.query.all()
    res = ai_agent.generate_flashcards_from_notes(
        subject=subject,
        chapter=chapter,
        uploaded_files=[upload_dict(u, include_full=True) for u in uploads],
        topics=[topic_dict(t) for t in topics],
        count=10
    )

    if not res.get("found"):
        return jsonify({
            "found": False,
            "message": res.get("message", "Not found in your notes")
        }), 200

    created = []
    for item in res["flashcards"]:
        card = SavedFlashcard(
            subject=subject,
            chapter=item.get("chapter", chapter),
            topic=item.get("topic", "Key Concept"),
            front=item.get("front", ""),
            back=item.get("back", ""),
            source_quote=item.get("source_quote", ""),
            status="Still Learning"
        )
        db.session.add(card)
        db.session.flush()
        created.append(flashcard_dict(card))

    db.session.commit()
    return jsonify({
        "found": True,
        "message": res.get("message"),
        "flashcards": created
    }), 201


@app.patch("/api/ai/flashcards/<int:card_id>")
def ai_update_flashcard(card_id):
    card = db.session.get(SavedFlashcard, card_id)
    if not card:
        return jsonify({"error": "Flashcard not found"}), 404
    data = request.json or {}
    if data.get("status") in {"Known", "Still Learning"}:
        card.status = data["status"]
    db.session.commit()
    return jsonify(flashcard_dict(card))


@app.delete("/api/ai/flashcards/clear")
def ai_clear_flashcards():
    subject = (request.args.get("subject") or "").strip()
    if subject:
        SavedFlashcard.query.filter_by(subject=subject).delete()
    else:
        SavedFlashcard.query.delete()
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/ai/ask-notes")
def ai_ask_notes():
    uploads = UploadedFile.query.all()
    if not uploads:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    data = request.json or {}
    question = (data.get("question") or "").strip()
    res = ai_agent.ask_notes_strict(
        question,
        [upload_dict(u, include_full=True) for u in uploads]
    )
    return jsonify(res)


# -----------------------------
# EXISTING AI PLANNER ENDPOINT (Kept for backwards compatibility)
# -----------------------------

@app.post("/api/ai-plan")
def ai_plan():
    data = request.json or {}
    tasks = Task.query.filter(Task.status != "Completed").all()
    goals = Goal.query.filter_by(completed=False).all()
    preferences = {item.key: item.value for item in Preference.query.all()}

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
            return jsonify({"plan": response.output_text, "source": "AI"})
        except Exception as error:
            print("AI error:", error)

    pending = [f"- {t.title} ({t.priority} priority, {t.subject})" for t in tasks]
    hobby_list = [f"- {g.title} ({g.category})" for g in goals]
    plan = "YOUR STUDYSYNC PLAN\n\nPRIORITY TASKS\n"
    plan += "\n".join(pending) if pending else "No pending tasks."
    plan += "\n\nPERSONAL GOALS\n"
    plan += "\n".join(hobby_list) if hobby_list else "Add a personal goal."
    plan += "\n\nRemember to include breaks, meals, family time and free time in your day."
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
    db.session.add(StudySession(subject=task[:100], session_type="Focus", minutes=session.duration))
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

with app.app_context():
    db.create_all()
    ensure_schema()


if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
