import json
import os
import secrets
from datetime import datetime, timedelta

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, render_template_string, request, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import text
from werkzeug.utils import secure_filename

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
    "#2563eb", "#059669", "#d97706", "#7c3aed",
    "#db2777", "#0891b2", "#dc2626", "#4f46e5"
]


# -----------------------------
# DATABASE MODELS
# -----------------------------

class Subject(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    color = db.Column(db.String(20), default="#2563eb")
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
    support_note = db.Column(
        db.Text,
        default="Hey! Feeling a bit overwhelmed with studies today. Can we talk for a few minutes?"
    )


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


def make_reminder(title, remind_at, category="General", source_type="Manual", source_id=None):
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


def recompute_subject_project_progress(subject_name):
    """Keep AI-created subject projects synced with scheduled blocks and tasks."""
    if not subject_name:
        return
    blocks = StudyScheduleBlock.query.filter(
        StudyScheduleBlock.subject == subject_name,
        StudyScheduleBlock.block_type != "Break"
    ).all()
    tasks = Task.query.filter(Task.subject == subject_name).all()
    total = len(blocks) if blocks else len(tasks)
    if total == 0:
        return
    done = sum(1 for b in blocks if b.completed) if blocks else sum(1 for t in tasks if t.status == "Completed")
    pct = round((done / total) * 100)
    proj = Project.query.filter(Project.subject == subject_name, Project.is_ai_generated.is_(True)).first()
    if proj:
        proj.progress = pct
        proj.status = "Completed" if pct >= 100 else "In Progress"


def sync_tasks_with_schedule(blocks):
    """
    Replace previous AI-scheduled tasks with tasks directly matching the generated
    study schedule so Dashboard & Tasks stay 100% aligned with the schedule.
    """
    Task.query.filter_by(is_ai_generated=True).delete()
    Reminder.query.filter_by(source_type="Task").delete()
    added = 0
    for b in blocks:
        if b.block_type == "Break":
            continue
        due_iso = f"{b.day_date}T{b.end_time}" if b.day_date and b.end_time else None
        prio = "High" if (b.difficulty == "Hard" or b.block_type == "Revision") else "Medium"
        title = f"[{b.block_type}] {b.topic}" if b.block_type == "Revision" else b.topic
        t = Task(
            title=title[:190],
            subject=b.subject,
            category="Academic",
            priority=prio,
            due_at=due_iso,
            status="Completed" if b.completed else "Pending",
            is_ai_generated=True
        )
        db.session.add(t)
        added += 1
    return added


def subject_dict(s):
    blocks = StudyScheduleBlock.query.filter(
        StudyScheduleBlock.subject == s.name,
        StudyScheduleBlock.block_type != "Break"
    ).all()
    tasks = Task.query.filter(Task.subject == s.name).all()
    total_items = len(blocks) if blocks else len(tasks)
    done_items = (
        sum(1 for b in blocks if b.completed)
        if blocks else sum(1 for t in tasks if t.status == "Completed")
    )
    pct = round((done_items / total_items) * 100) if total_items else 0
    return {
        "id": s.id,
        "name": s.name,
        "color": s.color,
        "exam_date": s.exam_date,
        "is_ai_generated": bool(s.is_ai_generated),
        "progress": pct,
        "total_items": total_items,
        "completed_items": done_items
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
    return render_template_string(APP_HTML)


@app.route("/cafe")
def cafe():
    cafe_path = os.path.join(app.root_path, "templates", "cafe.html")
    if os.path.exists(cafe_path):
        return render_template("cafe.html")
    return render_template_string(APP_HTML)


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
    return app.send_static_file("service-worker.js")


# -----------------------------
# BOOTSTRAP & SCHEDULE-SYNCED DASHBOARD
# -----------------------------

@app.get("/api/bootstrap")
def bootstrap():
    subjects = Subject.query.order_by(Subject.name).all()
    projects = Project.query.order_by(Project.id.desc()).all()
    tasks = Task.query.order_by(Task.due_at.asc().nullslast(), Task.id.desc()).all()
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
    today_schedule = [
        schedule_dict(b) for b in schedule_blocks
        if b.day_date == today_prefix or (not any(x.day_date == today_prefix for x in schedule_blocks) and b.day_index == 0)
    ]

    focus_sessions = StudySession.query.filter(
        (StudySession.session_type == "Focus") | (StudySession.session_type.is_(None))
    ).all()
    total_minutes = sum(s.minutes or 0 for s in focus_sessions)
    today_minutes = sum((s.minutes or 0) for s in focus_sessions if (s.session_date or "").startswith(today_prefix))
    today_sessions = sum(1 for s in focus_sessions if (s.session_date or "").startswith(today_prefix))
    completed_tasks = Task.query.filter_by(status="Completed").count()
    total_tasks = Task.query.count()

    # Unified deadlines from subjects, projects, tasks, and topics
    deadlines = []
    for s in subjects:
        if s.exam_date:
            deadlines.append({"type": "Exam", "title": f"{s.name} Exam", "subject": s.name, "color": s.color, "date": s.exam_date})
    for p in projects:
        if p.deadline and p.status != "Completed":
            deadlines.append({"type": "Project", "title": p.title, "subject": p.subject, "color": "#4f46e5", "date": p.deadline})
    for t in tasks:
        if t.due_at and t.status != "Completed":
            deadlines.append({"type": "Task", "title": t.title, "subject": t.subject, "color": "#2563eb", "date": t.due_at})
    deadlines.sort(key=lambda d: d["date"])

    return jsonify({
        "subjects": [subject_dict(s) for s in subjects],
        "projects": [project_dict(p) for p in projects],
        "tasks": [task_dict(t) for t in tasks],
        "events": [event_dict(e) for e in events],
        "reminders": [reminder_dict(r) for r in reminders],
        "goals": [goal_dict(g) for g in goals],
        "deadlines": deadlines[:12],
        "today_schedule": today_schedule,
        "recent_sessions": [
            {
                "id": s.id,
                "subject": s.subject,
                "session_type": s.session_type or "Focus",
                "minutes": s.minutes,
                "session_date": s.session_date
            }
            for s in sorted(focus_sessions, key=lambda x: x.id, reverse=True)[:10]
        ],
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
            "completion_rate": round(completed_tasks / total_tasks * 100) if total_tasks else 0,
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
        if new_name != old_name:
            Task.query.filter_by(subject=old_name).update({"subject": new_name})
            Project.query.filter_by(subject=old_name).update({"subject": new_name})
            StudyScheduleBlock.query.filter_by(subject=old_name).update({"subject": new_name})
            SyllabusTopic.query.filter_by(subject_name=old_name).update({"subject_name": new_name})
            SavedQuiz.query.filter_by(subject=old_name).update({"subject": new_name})
            SavedFlashcard.query.filter_by(subject=old_name).update({"subject": new_name})
            StudySession.query.filter_by(subject=old_name).update({"subject": new_name})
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
        {
            "date": (today - timedelta(days=i)).isoformat(),
            "minutes": per_day.get((today - timedelta(days=i)).isoformat(), 0)
        }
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
    if "status" in data:
        is_done = data["status"] == "Completed"
        clean_title = task.title.replace("[Revision] ", "").strip()
        matching_blocks = StudyScheduleBlock.query.filter(
            StudyScheduleBlock.subject == task.subject,
            StudyScheduleBlock.topic == clean_title
        ).all()
        for blk in matching_blocks:
            blk.completed = is_done
        recompute_subject_project_progress(task.subject)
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
    """Gently move pending tasks & today's schedule blocks to tomorrow so overwhelmed students can rest."""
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
    for blk in StudyScheduleBlock.query.filter(
        StudyScheduleBlock.day_date == today_str,
        StudyScheduleBlock.completed.is_(False),
        StudyScheduleBlock.block_type != "Break"
    ).all():
        blk.day_date = tomorrow_date.isoformat()
        blk.day_label = tomorrow_date.strftime("%a, %b %d")
        blk.day_index = min(6, blk.day_index + 1)
    db.session.commit()
    return jsonify({
        "success": True,
        "rescheduled_count": moved,
        "new_date": tomorrow_date.isoformat()
    })


# -----------------------------
# CALENDAR & REMINDERS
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


@app.delete("/api/reminders/<int:reminder_id>")
def delete_reminder(reminder_id):
    reminder = db.session.get(Reminder, reminder_id)
    if not reminder:
        return jsonify({"error": "Reminder not found"}), 404
    db.session.delete(reminder)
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


@app.delete("/api/goals/<int:goal_id>")
def delete_goal(goal_id):
    goal = db.session.get(Goal, goal_id)
    if not goal:
        return jsonify({"error": "Goal not found"}), 404
    db.session.delete(goal)
    db.session.commit()
    return jsonify({"success": True})


# -----------------------------
# PERSONALISATION & FAMILY CONNECT
# -----------------------------

@app.get("/api/preferences")
def get_preferences():
    return jsonify({item.key: item.value for item in Preference.query.all()})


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
# (All AI logic delegated cleanly to ai_agent.py)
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
        return jsonify({"error": "No valid file or syllabus text received."}), 400
    db.session.commit()
    return jsonify({"success": True, "uploads": saved}), 201


@app.get("/api/ai/uploads/<int:upload_id>/raw")
def ai_serve_uploaded_raw(upload_id):
    rec = db.session.get(UploadedFile, upload_id)
    if not rec or not rec.stored_name:
        return jsonify({"error": "File not found"}), 404
    return send_from_directory(UPLOAD_DIR, rec.stored_name)


@app.delete("/api/ai/uploads/<int:upload_id>")
def ai_delete_upload(upload_id):
    rec = db.session.get(UploadedFile, upload_id)
    if not rec:
        return jsonify({"error": "Upload not found"}), 404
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
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    files_payload = [
        {"filename": u.filename, "subject_tag": u.subject_tag, "extracted_text": u.extracted_text}
        for u in uploads
    ]
    result = ai_agent.analyze_syllabus_files(files_payload)
    topics_data = result.get("topics") or []
    if not topics_data:
        return jsonify({
            "error": "Could not find readable text in your uploaded file. If you uploaded an image without text recognition, please add a quick transcript in the notes field."
        }), 400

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
        "summary": result.get("summary", {}),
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
    Confirm the analyzed syllabus and auto-fill Subjects, Projects, and Tasks
    (aligning with the generated schedule if one exists).
    """
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    topics = SyllabusTopic.query.all()
    if not topics:
        return jsonify({"error": "Please analyze your uploaded syllabus first."}), 400

    for t in topics:
        t.confirmed = True
        ensure_subject_exists(t.subject_name, exam_date=t.deadline, is_ai=True)

    existing_blocks = StudyScheduleBlock.query.all()
    added_tasks = 0
    if existing_blocks:
        added_tasks = sync_tasks_with_schedule(existing_blocks)
    else:
        existing_titles = {t.title.lower() for t in Task.query.all()}
        today = datetime.now().date()
        for idx, t in enumerate(topics):
            task_title = (
                f"{t.chapter_title}: {t.topic_name}"
                if t.chapter_title and t.chapter_title != "Core Topics"
                else t.topic_name
            )[:180]
            if task_title.lower() in existing_titles:
                continue
            due_iso = f"{(today + timedelta(days=idx % 7)).isoformat()}T18:00"
            if t.deadline:
                try:
                    dt = datetime.fromisoformat(t.deadline[:10])
                    due_iso = f"{dt.date().isoformat()}T18:00"
                except ValueError:
                    pass
            prio = "High" if (t.is_weak or t.importance == "High") else ("Low" if t.importance == "Low" else "Medium")
            db.session.add(Task(
                title=task_title,
                subject=t.subject_name,
                category="Academic",
                priority=prio,
                due_at=due_iso,
                status="Pending",
                is_ai_generated=True
            ))
            existing_titles.add(task_title.lower())
            added_tasks += 1

    existing_proj_subjects = {p.subject.lower() for p in Project.query.all()}
    added_projects = 0
    for subj_name in {t.subject_name for t in topics}:
        if subj_name.lower() not in existing_proj_subjects:
            subj_topics = [t for t in topics if t.subject_name == subj_name]
            deadline = next((t.deadline for t in subj_topics if t.deadline), "")
            db.session.add(Project(
                title=f"{subj_name} Syllabus Mastery",
                subject=subj_name,
                description=f"Tracks {len(subj_topics)} topic(s) extracted from your uploaded syllabus.",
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
    """Step 3: Generate a manageable weekly schedule from the analyzed syllabus and sync Dashboard & Tasks."""
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    topics = SyllabusTopic.query.all()
    if not topics:
        return jsonify({"error": "Please analyze your uploaded syllabus first."}), 400
    data = request.json or {}
    hours_per_day = float(data.get("hours_per_day", 3) or 3)
    exam_date = (data.get("exam_date") or "").strip()
    preferred_start = (data.get("preferred_start") or "09:00").strip()
    max_topics_per_day = int(data.get("max_topics_per_day", 3) or 3)
    weak_ids = set(str(x) for x in (data.get("weak_topic_ids") or []))
    weak_names = set(str(x).strip().lower() for x in (data.get("weak_topics") or []))

    for t in topics:
        t.confirmed = True
        if str(t.id) in weak_ids or t.topic_name.lower() in weak_names:
            t.is_weak = True
        elif "weak_topic_ids" in data:
            t.is_weak = False
        ensure_subject_exists(t.subject_name, exam_date=exam_date or t.deadline, is_ai=True)

    blocks = ai_agent.generate_study_schedule(
        [topic_dict(t) for t in topics],
        hours_per_day=hours_per_day,
        exam_date=exam_date,
        weak_topics=list(weak_ids | weak_names),
        preferred_start=preferred_start,
        max_topics_per_day=max_topics_per_day
    )
    StudyScheduleBlock.query.delete()
    saved_rows = []
    for b in blocks:
        row = StudyScheduleBlock(**b)
        db.session.add(row)
        db.session.flush()
        saved_rows.append(row)

    # Sync tasks and subjects directly to the generated schedule
    sync_tasks_with_schedule(saved_rows)
    for subj_name in {t.subject_name for t in topics}:
        recompute_subject_project_progress(subj_name)

    db.session.commit()
    return jsonify({
        "success": True,
        "schedule": [schedule_dict(r) for r in saved_rows]
    })


@app.post("/api/ai/schedule/block")
def ai_add_schedule_block():
    if UploadedFile.query.count() == 0:
        return jsonify({"error": "Please upload your syllabus first to unlock AI features"}), 400
    data = request.json or {}
    day_index = max(0, min(6, int(data.get("day_index", 0))))
    day_date = datetime.now().date() + timedelta(days=day_index)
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
    db.session.flush()
    if row.block_type != "Break":
        ensure_subject_exists(row.subject, is_ai=True)
        sync_tasks_with_schedule(StudyScheduleBlock.query.all())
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
        if row.block_type != "Break":
            matching_tasks = Task.query.filter(
                Task.subject == row.subject,
                Task.is_ai_generated.is_(True),
                Task.title.contains(row.topic)
            ).all()
            for t in matching_tasks:
                t.status = "Completed" if row.completed else "Pending"
            recompute_subject_project_progress(row.subject)
    db.session.commit()
    return jsonify(schedule_dict(row))


@app.delete("/api/ai/schedule/<int:block_id>")
def ai_delete_schedule_block(block_id):
    row = db.session.get(StudyScheduleBlock, block_id)
    if not row:
        return jsonify({"error": "Schedule block not found"}), 404
    subj = row.subject
    db.session.delete(row)
    db.session.flush()
    sync_tasks_with_schedule(StudyScheduleBlock.query.all())
    recompute_subject_project_progress(subj)
    db.session.commit()
    return jsonify({"success": True})


@app.post("/api/ai/quiz")
def ai_generate_quiz():
    """Step 4a: Generate an interactive MCQ + True/False quiz ONLY from uploaded notes."""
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
        return jsonify({"found": False, "message": res.get("message", "Not found in your notes")}), 200
    quiz = SavedQuiz(
        subject=subject,
        chapter=chapter,
        questions_json=json.dumps(res["questions"]),
        total_questions=len(res["questions"])
    )
    db.session.add(quiz)
    db.session.commit()
    return jsonify({"found": True, "message": res.get("message"), "quiz": quiz_dict(quiz)}), 201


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
        return jsonify({"found": False, "message": res.get("message", "Not found in your notes")}), 200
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
    return jsonify({"found": True, "message": res.get("message"), "flashcards": created}), 201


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


@app.post("/api/ai-plan")
def ai_plan():
    """Delegate daily plan generation to ai_agent.py."""
    data = request.json or {}
    tasks = Task.query.filter(Task.status != "Completed").all()
    goals = Goal.query.filter_by(completed=False).all()
    preferences = {item.key: item.value for item in Preference.query.all()}
    today_str = datetime.now().date().isoformat()
    today_blocks = StudyScheduleBlock.query.filter_by(day_date=today_str).all()
    context = {
        "pending_tasks": [task_dict(t) for t in tasks],
        "personal_goals": [goal_dict(g) for g in goals],
        "today_schedule": [schedule_dict(b) for b in today_blocks],
        "preferences": preferences,
        "available_hours": data.get("available_hours", 4),
        "other_commitments": data.get("other_commitments", "")
    }
    return jsonify(ai_agent.generate_daily_plan(context))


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
# SELF-CONTAINED MODERN STUDENT UI (app_smn.py exclusive)
# -----------------------------

APP_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>StudySync — Student Productivity & Syllabus AI</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&family=Plus+Jakarta+Sans:wght@600;700;800&display=swap" rel="stylesheet">
<style>
:root {
  --bg: #f6f8fb;
  --surface: #ffffff;
  --surface-2: #f1f5f9;
  --border: #e2e8f0;
  --text: #0f172a;
  --muted: #64748b;
  --accent: #2563eb;
  --accent-soft: #eff6ff;
  --success: #059669;
  --success-soft: #ecfdf5;
  --warn: #d97706;
  --warn-soft: #fffbeb;
  --danger: #dc2626;
  --danger-soft: #fef2f2;
  --radius: 14px;
}
html.dark {
  --bg: #0b1120;
  --surface: #111827;
  --surface-2: #1e293b;
  --border: #1f2937;
  --text: #f8fafc;
  --muted: #94a3b8;
  --accent: #3b82f6;
  --accent-soft: #172554;
  --success-soft: #064e3b;
  --warn-soft: #451a03;
  --danger-soft: #450a0a;
}
* { box-sizing: border-box; }
body {
  margin: 0;
  font-family: 'DM Sans', system-ui, -apple-system, sans-serif;
  background: var(--bg);
  color: var(--text);
  line-height: 1.5;
}
h1, h2, h3, h4 { font-family: 'Plus Jakarta Sans', system-ui, sans-serif; margin: 0; }
.mono { font-family: 'JetBrains Mono', monospace; font-variant-numeric: tabular-nums; }
.layout { display: flex; min-height: 100vh; }
.sidebar {
  width: 264px; flex-shrink: 0; background: var(--surface); border-right: 1px solid var(--border);
  padding: 20px 14px; display: flex; flex-direction: column; gap: 5px; position: sticky; top: 0; height: 100vh; overflow-y: auto;
}
.sidebar-backdrop {
  display: none; position: fixed; inset: 0; background: rgba(15,23,42,.45); z-index: 45;
}
.sidebar-backdrop.open { display: block; }
.brand { display: flex; align-items: center; gap: 10px; padding: 6px 10px 16px; border-bottom: 1px solid var(--border); margin-bottom: 8px; }
.brand-mark { width: 36px; height: 36px; border-radius: 10px; background: var(--accent); color: #fff; display: grid; place-items: center; font-weight: 800; font-family: 'Plus Jakarta Sans', sans-serif; }
.nav-btn {
  display: flex; align-items: center; justify-content: space-between; width: 100%; padding: 10px 12px;
  border: none; border-radius: 10px; background: transparent; color: var(--muted);
  font: inherit; font-weight: 600; font-size: 14px; cursor: pointer; text-align: left; text-decoration: none;
  transition: background .15s, color .15s;
}
.nav-btn:hover { background: var(--surface-2); color: var(--text); }
.nav-btn.active { background: var(--accent-soft); color: var(--accent); }
.nav-count { font-size: 11px; padding: 2px 7px; border-radius: 6px; background: var(--surface-2); color: var(--muted); }
.nav-btn.active .nav-count { background: var(--accent); color: #fff; }
.main { flex: 1; min-width: 0; padding: 24px 28px 64px; max-width: 1260px; margin: 0 auto; width: 100%; }
.topbar { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 22px; flex-wrap: wrap; }
.mobile-toggle { display: none; border: 1px solid var(--border); background: var(--surface); color: var(--text); border-radius: 10px; padding: 8px 12px; cursor: pointer; font-weight: 600; }
.btn {
  border: 1px solid var(--border); background: var(--surface); color: var(--text);
  padding: 8px 14px; border-radius: 10px; font: inherit; font-weight: 600; font-size: 13px;
  cursor: pointer; display: inline-flex; align-items: center; justify-content: center; gap: 6px; white-space: nowrap; text-decoration: none;
  transition: background .15s, border-color .15s;
}
.btn:hover { background: var(--surface-2); }
.btn-sm { padding: 5px 10px; font-size: 12px; border-radius: 8px; }
.btn-primary { background: var(--accent); color: #fff; border-color: var(--accent); }
.btn-primary:hover { filter: brightness(1.06); background: var(--accent); }
.btn-danger { color: var(--danger); border-color: rgba(220,38,38,.3); }
.btn-danger:hover { background: var(--danger-soft); }
.btn-calm { background: var(--success-soft); color: var(--success); border-color: rgba(5,150,105,.35); }
.grid-4 { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; margin-bottom: 18px; }
.grid-2 { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 18px; margin-bottom: 18px; }
.grid-3 { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.card {
  background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 18px 20px;
}
.card-head { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; flex-wrap: wrap; }
.card-title { font-size: 16px; font-weight: 700; margin-bottom: 2px; }
.muted { color: var(--muted); font-size: 13px; }
.stat-val { font-size: 28px; font-weight: 800; font-family: 'Plus Jakarta Sans', sans-serif; margin: 6px 0 2px; font-variant-numeric: tabular-nums; }
.bar-track { height: 8px; background: var(--surface-2); border-radius: 999px; overflow: hidden; margin-top: 8px; }
.bar-fill { height: 100%; border-radius: 999px; transition: width .25s ease; }
.list { display: flex; flex-direction: column; gap: 10px; margin-top: 12px; }
.row-item {
  display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 11px 13px; border: 1px solid var(--border); border-radius: 10px; background: var(--surface);
}
.row-item.done { opacity: .64; }
.row-item.done strong { text-decoration: line-through; }
.page { display: none; }
.page.active { display: block; }
input, select, textarea {
  width: 100%; padding: 9px 12px; border: 1px solid var(--border); border-radius: 10px;
  background: var(--surface); color: var(--text); font: inherit; font-size: 14px;
}
input[type="checkbox"], input[type="radio"] { width: auto; }
.form-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(165px, 1fr)); gap: 10px; margin-top: 12px; align-items: center; }
.tabs { display: inline-flex; gap: 4px; background: var(--surface-2); padding: 4px; border-radius: 10px; margin-bottom: 16px; flex-wrap: wrap; }
.tab-btn { border: none; background: transparent; color: var(--muted); padding: 8px 14px; border-radius: 8px; font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; }
.tab-btn.active { background: var(--surface); color: var(--text); box-shadow: 0 1px 2px rgba(0,0,0,.06); }
.tag {
  display: inline-block; font-size: 11px; font-weight: 600; padding: 2px 8px; border-radius: 6px;
  background: var(--surface-2); color: var(--text);
}
.tag-hard { background: var(--danger-soft); color: var(--danger); }
.tag-medium { background: var(--warn-soft); color: var(--warn); }
.tag-easy { background: var(--success-soft); color: var(--success); }
.tag-high { background: var(--accent-soft); color: var(--accent); }
.subject-group { border: 1px solid var(--border); border-radius: 12px; padding: 14px; margin-top: 14px; background: var(--bg); }
.chapter-group { margin-top: 10px; padding-left: 10px; border-left: 3px solid var(--border); }
.edit-drawer { margin-top: 10px; padding: 12px; border-radius: 10px; background: var(--surface-2); width: 100%; }
.week-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(235px, 1fr)); gap: 12px; margin-top: 14px; }
.day-col { border: 1px solid var(--border); border-radius: 12px; padding: 12px; background: var(--surface); }
.block-item { border: 1px solid var(--border); border-radius: 10px; padding: 10px; margin-top: 8px; font-size: 13px; background: var(--bg); }
.block-item.break { background: var(--surface-2); border-style: dashed; opacity: .88; }
.block-item.done { opacity: .62; }
.flashcard {
  border: 1px solid var(--border); border-radius: 14px; padding: 22px 18px; min-height: 195px;
  display: flex; flex-direction: column; justify-content: space-between; align-items: center; text-align: center;
  cursor: pointer; background: var(--surface); transition: transform .16s ease, border-color .16s;
}
.flashcard:hover { transform: translateY(-2px); border-color: var(--accent); }
.chart-bars { display: flex; align-items: flex-end; gap: 10px; height: 110px; margin-top: 14px; padding-top: 12px; }
.chart-col { flex: 1; display: flex; flex-direction: column; align-items: center; gap: 6px; height: 100%; justify-content: flex-end; }
.chart-bar { width: 100%; max-width: 34px; border-radius: 6px 6px 2px 2px; background: var(--accent); min-height: 4px; transition: height .25s ease; }
.breath-ring {
  width: 165px; height: 165px; border-radius: 999px; margin: 18px auto;
  display: grid; place-items: center; font-weight: 700; font-size: 18px;
  background: radial-gradient(circle, rgba(5,150,105,.18), rgba(37,99,235,.08));
  border: 3px solid var(--success); transition: transform 4s ease-in-out;
}
.dropzone {
  border: 2px dashed var(--border); border-radius: 12px; padding: 16px; text-align: center;
  background: var(--bg); transition: border-color .15s, background .15s;
}
.dropzone.dragover { border-color: var(--accent); background: var(--accent-soft); }
.due-banner {
  display: none; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
  padding: 12px 16px; border-radius: 12px; background: var(--warn-soft); border: 1px solid rgba(217,119,6,.35);
  margin-bottom: 16px; font-size: 13px; font-weight: 600;
}
.toast {
  position: fixed; bottom: 20px; right: 20px; background: var(--text); color: var(--bg);
  padding: 10px 16px; border-radius: 10px; font-size: 13px; font-weight: 600; z-index: 60; display: none;
  box-shadow: 0 8px 24px rgba(15,23,42,.22);
}
@media (max-width: 960px) {
  .grid-4 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid-2, .grid-3 { grid-template-columns: 1fr; }
  .sidebar { position: fixed; left: -275px; z-index: 50; transition: left .2s ease; }
  .sidebar.open { left: 0; }
  .mobile-toggle { display: inline-flex; }
  .main { padding: 16px 16px 64px; }
}
@media (max-width: 520px) {
  .grid-4 { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<div class="sidebar-backdrop" id="sidebar-backdrop"></div>
<div class="layout">
  <aside class="sidebar" id="sidebar">
    <div class="brand">
      <div class="brand-mark">S</div>
      <div>
        <div style="font-weight:800;font-size:16px">StudySync</div>
        <div class="muted" style="font-size:12px">Student Productivity</div>
      </div>
    </div>
    <button class="nav-btn active" data-page="dashboard"><span>Dashboard</span><span class="nav-count" id="nav-today-count">0</span></button>
    <button class="nav-btn" data-page="ai"><span>Syllabus AI Studio</span><span class="nav-count" id="nav-topic-count">0</span></button>
    <button class="nav-btn" data-page="academic"><span>Subjects &amp; Tasks</span><span class="nav-count" id="nav-task-count">0</span></button>
    <button class="nav-btn" data-page="pomodoro"><span>Focus Timer</span></button>
    <button class="nav-btn" data-page="calendar"><span>Calendar &amp; Plan</span></button>
    <button class="nav-btn" data-page="goals"><span>Goals &amp; Settings</span></button>
    <button class="nav-btn" data-page="calm"><span>Overwhelmed &amp; Family</span></button>
    <a class="nav-btn" href="/cafe"><span>Pomodoro Café</span></a>
  </aside>

  <main class="main">
    <header class="topbar">
      <div style="display:flex;align-items:center;gap:10px">
        <button class="mobile-toggle" id="menu-btn">Menu</button>
        <div>
          <h1 id="view-title" style="font-size:22px">Dashboard</h1>
          <div class="muted" id="today-date"></div>
        </div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap">
        <button class="btn btn-calm" data-jump="calm">Feeling Overwhelmed?</button>
        <button class="btn" id="theme-btn">Dark / Light</button>
        <button class="btn btn-primary" data-jump="ai">Upload Syllabus</button>
      </div>
    </header>

    <div class="due-banner" id="due-banner">
      <span id="due-banner-text"></span>
      <div style="display:flex;gap:8px">
        <button class="btn btn-sm" id="due-snooze-btn">Snooze 10m</button>
        <button class="btn btn-sm btn-primary" id="due-done-btn">Dismiss</button>
      </div>
    </div>

    <!-- DASHBOARD -->
    <section class="page active" id="page-dashboard">
      <div class="grid-4">
        <div class="card"><div class="muted">Today's Study Plan</div><div class="stat-val" id="d-sched-count">0</div><div class="muted">Scheduled study blocks</div></div>
        <div class="card"><div class="muted">Focus Tracked</div><div class="stat-val" id="d-focus-mins">0m</div><div class="muted" id="d-focus-sub">0 sessions today</div></div>
        <div class="card"><div class="muted">Tasks Completed</div><div class="stat-val" id="d-task-rate">0%</div><div class="muted" id="d-task-sub">0 of 0 done</div></div>
        <div class="card"><div class="muted">Syllabus Topics</div><div class="stat-val" id="d-topics-count">0</div><div class="muted" id="d-streak-sub">0-day study streak</div></div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head">
            <div><h3 class="card-title">Today's Schedule</h3><div class="muted">Aligned directly with your weekly syllabus schedule</div></div>
            <button class="btn btn-sm" data-jump="ai" data-aitab-jump="schedule">Edit Schedule</button>
          </div>
          <div class="list" id="d-today-schedule"></div>
        </div>

        <div class="card">
          <div class="card-head">
            <div><h3 class="card-title">Subjects Progress</h3><div class="muted">Color-coded mastery from scheduled blocks</div></div>
            <button class="btn btn-sm" data-jump="academic">Manage Subjects</button>
          </div>
          <div class="list" id="d-subjects"></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head">
            <div><h3 class="card-title">Scheduled Tasks</h3><div class="muted">Synced from your syllabus plan and deadlines</div></div>
            <button class="btn btn-sm" data-jump="academic">View All</button>
          </div>
          <div class="list" id="d-tasks"></div>
        </div>

        <div class="card">
          <div class="card-head">
            <div><h3 class="card-title">Upcoming Deadlines</h3><div class="muted">Exams, syllabus deadlines, projects &amp; tasks</div></div>
          </div>
          <div class="list" id="d-deadlines"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div><h3 class="card-title">7-Day Focus Trend</h3><div class="muted" id="d-chart-sub">Daily focus minutes logged with Pomodoro timer</div></div>
          <button class="btn btn-sm btn-primary" data-jump="pomodoro">Open Focus Timer</button>
        </div>
        <div class="chart-bars" id="d-focus-chart"></div>
      </div>
    </section>

    <!-- AI SYLLABUS STUDIO -->
    <section class="page" id="page-ai">
      <div class="tabs">
        <button class="tab-btn active" data-aitab="upload">1. Upload Syllabus</button>
        <button class="tab-btn" data-aitab="understood">2. AI Understood Syllabus</button>
        <button class="tab-btn" data-aitab="schedule">3. Weekly Schedule</button>
        <button class="tab-btn" data-aitab="quiz">4. Quiz &amp; Flashcards</button>
        <button class="tab-btn" data-aitab="ask">5. Ask Notes</button>
      </div>

      <div id="ai-tab-upload" class="card">
        <h3 class="card-title">Upload Syllabus or Study Notes</h3>
        <div class="muted">Supports PDF, DOCX, TXT, MD, CSV, JSON, Images, or pasted syllabus text. AI learns strictly from your uploaded files.</div>
        <form id="upload-form" style="margin-top:14px">
          <div class="dropzone" id="dropzone">
            <div style="font-weight:600;margin-bottom:6px">Drop syllabus or notes files here, or pick files below</div>
            <div class="form-row">
              <input name="subject_tag" placeholder="Subject name (optional, e.g. Physics)">
              <input id="file-input" type="file" name="files" multiple accept=".pdf,.docx,.txt,.md,.csv,.json,.html,.htm,.png,.jpg,.jpeg,.webp">
            </div>
          </div>
          <textarea name="pasted_text" rows="5" placeholder="Or paste your syllabus / lecture notes here..." style="margin-top:10px"></textarea>
          <input name="manual_note" placeholder="Optional transcript or notes for uploaded images" style="margin-top:10px">
          <div style="display:flex;gap:10px;margin-top:12px;flex-wrap:wrap">
            <button type="submit" class="btn btn-primary">Upload &amp; Save Notes</button>
            <button type="button" class="btn" id="analyze-btn">Analyze Uploaded Files</button>
          </div>
        </form>
        <div class="list" id="uploads-list"></div>
      </div>

      <div id="ai-tab-understood" class="card" style="display:none">
        <div class="card-head">
          <div>
            <h3 class="card-title">AI Understood Your Syllabus</h3>
            <div class="muted" id="syllabus-summary-line">Review subjects, chapters, topics, difficulty &amp; importance — edit anything before syncing.</div>
          </div>
          <div style="display:flex;gap:8px;flex-wrap:wrap">
            <button class="btn" id="reanalyze-btn">Re-analyze Files</button>
            <button class="btn btn-primary" id="confirm-sync-btn">Confirm &amp; Sync Workspace</button>
          </div>
        </div>
        <div id="syllabus-summary-tags" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:12px"></div>
        <form id="add-topic-form" class="form-row" style="margin-top:14px">
          <input name="subject_name" placeholder="Subject" required>
          <input name="chapter_title" placeholder="Chapter / Unit">
          <input name="topic_name" placeholder="Topic name" required>
          <select name="difficulty"><option>Easy</option><option selected>Medium</option><option>Hard</option></select>
          <select name="importance"><option>High</option><option selected>Medium</option><option>Low</option></select>
          <input name="weightage" placeholder="Weightage (e.g. 20%)">
          <button class="btn btn-primary" type="submit">+ Add Topic</button>
        </form>
        <div id="topics-list"></div>
      </div>

      <div id="ai-tab-schedule" class="card" style="display:none">
        <div class="card-head">
          <div>
            <h3 class="card-title">Manageable Weekly Study Schedule</h3>
            <div class="muted">Max 2–3 topics/day · automatic breaks · mid-week &amp; weekend revision · synced directly to Dashboard.</div>
          </div>
        </div>
        <form id="schedule-gen-form" style="margin-top:12px">
          <div class="form-row">
            <div>
              <label class="muted" style="font-size:12px">Hours per day</label>
              <input name="hours_per_day" type="number" step="0.5" min="1" max="8" value="3">
            </div>
            <div>
              <label class="muted" style="font-size:12px">Daily topic limit</label>
              <select name="max_topics_per_day"><option value="2">Max 2 topics/day</option><option value="3" selected>Max 3 topics/day</option></select>
            </div>
            <div>
              <label class="muted" style="font-size:12px">Start time</label>
              <select name="preferred_start"><option value="08:00">08:00 AM</option><option value="09:00" selected>09:00 AM</option><option value="14:00">02:00 PM</option><option value="17:00">05:00 PM</option></select>
            </div>
            <div>
              <label class="muted" style="font-size:12px">Target exam date (optional)</label>
              <input name="exam_date" type="date">
            </div>
          </div>
          <div id="weak-picker" style="margin-top:12px"></div>
          <div style="margin-top:12px;display:flex;gap:10px;flex-wrap:wrap">
            <button class="btn btn-primary" type="submit">Generate Balanced Weekly Schedule</button>
          </div>
        </form>

        <details style="margin-top:14px">
          <summary style="cursor:pointer;font-weight:600;font-size:13px">+ Add Custom Study / Break Block</summary>
          <form id="add-block-form" class="form-row" style="margin-top:10px">
            <select name="day_index">
              <option value="0">Day 1 (Today)</option><option value="1">Day 2</option><option value="2">Day 3</option>
              <option value="3">Day 4</option><option value="4">Day 5</option><option value="5">Day 6</option><option value="6">Day 7</option>
            </select>
            <select name="block_type"><option>Study</option><option>Revision</option><option>Break</option></select>
            <input name="subject" placeholder="Subject" required>
            <input name="topic" placeholder="Topic / Focus" required>
            <select name="difficulty"><option>Easy</option><option selected>Medium</option><option>Hard</option></select>
            <input name="start_time" type="time" value="16:00">
            <input name="end_time" type="time" value="16:50">
            <button class="btn btn-primary" type="submit">Add Block</button>
          </form>
        </details>

        <div class="week-grid" id="schedule-calendar"></div>
      </div>

      <div id="ai-tab-quiz" class="card" style="display:none">
        <div class="card-head">
          <div>
            <h3 class="card-title">Note-Grounded Quiz &amp; Flashcards</h3>
            <div class="muted">Generated strictly from your uploaded files. Says "Not found in your notes" if unsupported.</div>
          </div>
          <button class="btn btn-sm btn-danger" id="clear-cards-btn">Clear Flashcards</button>
        </div>
        <div class="form-row" style="margin-top:12px">
          <select id="qf-subject"></select>
          <select id="qf-chapter"><option value="All chapters">All chapters</option></select>
          <button class="btn btn-primary" id="gen-quiz-btn">Generate Quiz (MCQ + T/F)</button>
          <button class="btn" id="gen-cards-btn">Generate Flashcards</button>
        </div>
        <div id="quiz-history-bar" style="display:flex;gap:8px;flex-wrap:wrap;margin-top:14px"></div>
        <div id="quiz-area" style="margin-top:14px"></div>
        <div id="cards-area" style="margin-top:20px"></div>
      </div>

      <div id="ai-tab-ask" class="card" style="display:none">
        <h3 class="card-title">Ask Your Uploaded Notes</h3>
        <div class="muted">Answers strictly from your uploaded syllabus and notes with verbatim excerpts, or replies "Not found in your notes."</div>
        <form id="ask-form" class="form-row" style="margin-top:12px">
          <input id="ask-input" placeholder="Ask a question about your uploaded notes..." required>
          <button class="btn btn-primary" type="submit">Search Notes</button>
        </form>
        <div id="ask-output" class="card" style="margin-top:14px;background:var(--surface-2);display:none;white-space:pre-wrap"></div>
      </div>
    </section>

    <!-- SUBJECTS, DEADLINES, TASKS, PROJECTS -->
    <section class="page" id="page-academic">
      <div class="grid-2">
        <div class="card">
          <h3 class="card-title">Subjects</h3>
          <div class="muted">Color-coded subjects synced with your syllabus and focus timer</div>
          <form id="subject-form" class="form-row">
            <input name="name" placeholder="Subject name" required>
            <input name="color" type="color" value="#2563eb" style="height:40px;padding:4px">
            <input name="exam_date" type="date" title="Exam date">
            <button class="btn btn-primary" type="submit">Add Subject</button>
          </form>
          <div class="list" id="subjects-list"></div>
        </div>

        <div class="card">
          <h3 class="card-title">Projects &amp; Coursework</h3>
          <div class="muted">Track coursework milestones and adjust progress anytime</div>
          <form id="project-form" class="form-row">
            <input name="title" placeholder="Project title" required>
            <input name="subject" placeholder="Subject">
            <input name="deadline" type="date">
            <button class="btn btn-primary" type="submit">Add Project</button>
          </form>
          <div class="list" id="projects-list"></div>
        </div>
      </div>

      <div class="grid-2">
        <div class="card">
          <div class="card-head">
            <div><h3 class="card-title">Tasks &amp; Assignments</h3><div class="muted">Includes schedule-synced study tasks and custom items</div></div>
          </div>
          <form id="task-form" class="form-row">
            <input name="title" placeholder="Task title" required>
            <input name="subject" placeholder="Subject">
            <select name="priority"><option>High</option><option selected>Medium</option><option>Low</option></select>
            <input name="due_at" type="datetime-local">
            <button class="btn btn-primary" type="submit">Add Task</button>
          </form>
          <div class="form-row" style="margin-top:10px">
            <input id="task-search" placeholder="Search tasks...">
            <select id="task-filter-prio"><option value="">All priorities</option><option>High</option><option>Medium</option><option>Low</option></select>
            <select id="task-filter-status"><option value="">All statuses</option><option value="Pending">Pending</option><option value="Completed">Completed</option></select>
          </div>
          <div class="list" id="tasks-list"></div>
        </div>

        <div class="card">
          <h3 class="card-title">Deadlines Timeline</h3>
          <div class="muted">All upcoming exams, project due dates, and scheduled task deadlines</div>
          <div class="list" id="academic-deadlines"></div>
        </div>
      </div>
    </section>

    <!-- POMODORO FOCUS TIMER -->
    <section class="page" id="page-pomodoro">
      <div class="grid-2">
        <div class="card" style="text-align:center">
          <h3 class="card-title">Pomodoro Focus Timer</h3>
          <div class="muted">Track focus minutes per subject and build your daily streak</div>
          <div class="form-row" style="margin-top:12px">
            <select id="pomo-subject"><option value="General">General Study</option></select>
            <select id="pomo-mode">
              <option value="25">Focus · 25 min</option>
              <option value="50">Deep Work · 50 min</option>
              <option value="5">Short Break · 5 min</option>
              <option value="15">Long Break · 15 min</option>
            </select>
          </div>
          <div class="stat-val mono" id="pomo-display" style="font-size:60px;margin:22px 0 10px">25:00</div>
          <div class="bar-track" style="max-width:340px;margin:0 auto 20px"><div class="bar-fill" id="pomo-progress" style="width:0%;background:var(--accent)"></div></div>
          <div style="display:flex;justify-content:center;gap:10px;flex-wrap:wrap">
            <button class="btn btn-primary" id="pomo-start">Start</button>
            <button class="btn" id="pomo-reset">Reset</button>
            <button class="btn" id="pomo-log-now">Save Session</button>
          </div>
        </div>

        <div class="card">
          <div class="card-head">
            <div>
              <h3 class="card-title">Focus Analytics &amp; History</h3>
              <div class="muted" id="pomo-stats-summary">0m logged today</div>
            </div>
            <span class="tag tag-high" id="pomo-streak-badge">0-day streak</span>
          </div>
          <div class="chart-bars" id="pomo-focus-chart"></div>
          <div class="list" id="pomo-history"></div>
        </div>
      </div>
    </section>

    <!-- CALENDAR, REMINDERS & DAILY PLAN -->
    <section class="page" id="page-calendar">
      <div class="grid-2">
        <div class="card">
          <h3 class="card-title">Events</h3>
          <form id="event-form" class="form-row">
            <input name="title" placeholder="Event title" required>
            <input name="start_at" type="datetime-local" required>
            <button class="btn btn-primary" type="submit">Add Event</button>
          </form>
          <div class="list" id="events-list"></div>
        </div>

        <div class="card">
          <h3 class="card-title">Reminders</h3>
          <form id="reminder-form" class="form-row">
            <input name="title" placeholder="Reminder" required>
            <input name="remind_at" type="datetime-local" required>
            <button class="btn btn-primary" type="submit">Add Reminder</button>
          </form>
          <div class="list" id="reminders-list"></div>
        </div>
      </div>

      <div class="card">
        <div class="card-head">
          <div><h3 class="card-title">Today's AI Balanced Action Plan</h3><div class="muted">Combines your scheduled blocks, pending tasks, personal goals, and breaks</div></div>
        </div>
        <form id="daily-plan-form" class="form-row" style="margin-top:12px">
          <input name="available_hours" type="number" min="1" max="14" step="0.5" value="4" placeholder="Available study hours today">
          <input name="other_commitments" placeholder="Classes, commute, family time...">
          <button class="btn btn-primary" type="submit">Build Today's Plan</button>
        </form>
        <div id="daily-plan-output" class="card" style="margin-top:12px;background:var(--surface-2);display:none;white-space:pre-wrap"></div>
      </div>
    </section>

    <!-- GOALS & SETTINGS -->
    <section class="page" id="page-goals">
      <div class="grid-2">
        <div class="card">
          <h3 class="card-title">Personal Goals &amp; Skills</h3>
          <div class="muted">Track habits, reading, fitness, or skill milestones alongside academics</div>
          <form id="goal-form" class="form-row">
            <input name="title" placeholder="Goal title" required>
            <select name="category"><option>Skill</option><option>Hobby</option><option>Fitness</option><option>Reading</option></select>
            <input name="target" type="number" min="1" value="5" placeholder="Target steps">
            <button class="btn btn-primary" type="submit">Add Goal</button>
          </form>
          <div class="list" id="goals-list"></div>
        </div>

        <div class="card">
          <h3 class="card-title">Study Preferences</h3>
          <div class="muted">Personalize your greeting, default focus block length, and preferred study window</div>
          <form id="prefs-form" class="list">
            <div>
              <label class="muted">Your Name</label>
              <input name="student_name" placeholder="e.g. Sam">
            </div>
            <div>
              <label class="muted">Default Focus Timer (minutes)</label>
              <select name="default_focus_minutes"><option value="25">25 min</option><option value="50">50 min</option></select>
            </div>
            <div>
              <label class="muted">Preferred Study Start Time</label>
              <select name="preferred_start"><option value="08:00">08:00 AM</option><option value="09:00">09:00 AM</option><option value="14:00">02:00 PM</option><option value="17:00">05:00 PM</option></select>
            </div>
            <button class="btn btn-primary" type="submit">Save Preferences</button>
          </form>
        </div>
      </div>
    </section>

    <!-- OVERWHELMED & FAMILY CONNECT -->
    <section class="page" id="page-calm">
      <div class="grid-2">
        <div class="card" style="text-align:center">
          <h3 class="card-title">Guided Breathing Reset</h3>
          <div class="muted">4-4-4-4 Box Breathing · Slow down before deciding what comes next</div>
          <div class="breath-ring" id="breath-ring">Ready</div>
          <div class="muted" id="breath-cue">Press Start to begin a calming reset.</div>
          <div style="display:flex;justify-content:center;gap:10px;margin-top:16px;flex-wrap:wrap">
            <button class="btn btn-primary" id="breath-toggle">Start Breathing</button>
            <button class="btn btn-calm" id="reschedule-btn">Move Today's Pending Work to Tomorrow</button>
          </div>
        </div>

        <div class="card">
          <h3 class="card-title">Connect With Family</h3>
          <div class="muted">Save a trusted contact &amp; reach out quickly whenever studying feels too heavy.</div>
          <form id="family-form" class="list">
            <input name="contact_name" placeholder="Family contact name (e.g. Mom, Dad, Sister)">
            <input name="contact_phone" placeholder="Phone or WhatsApp number (include country code for WhatsApp)">
            <textarea name="support_note" rows="3" placeholder="Message to share when feeling overwhelmed..."></textarea>
            <label><input type="checkbox" name="share_academic_progress"> Share academic progress summary</label>
            <label><input type="checkbox" name="share_calendar"> Share upcoming exam dates</label>
            <label><input type="checkbox" name="share_goals"> Share personal goals</label>
            <div style="display:flex;gap:8px;flex-wrap:wrap">
              <button class="btn btn-primary" type="submit">Save Family Contact</button>
              <button class="btn" type="button" id="copy-support-btn">Copy Message</button>
              <a class="btn" id="sms-link" href="#">Text (SMS)</a>
              <a class="btn btn-calm" id="wa-link" href="#" target="_blank" rel="noopener">WhatsApp</a>
            </div>
          </form>
        </div>
      </div>
    </section>
  </main>
</div>

<div class="toast" id="toast"></div>

<script>
const $ = (id) => document.getElementById(id);
let STATE = null;
let STATS = { week: [], streak: 0, today: 0, total: 0 };
let PREFS = {};
let pomoTimer = null;
let pomoSeconds = 25 * 60;
let pomoTotalSeconds = 25 * 60;
let breathTimer = null;
let flashFilter = "All";
let editingTopicId = null;
let editingBlockId = null;
let editingSubjectId = null;
let activeDueReminderId = null;

function esc(v) {
  return String(v ?? "").replace(/[&<>"']/g, ch => ({ "&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;" }[ch]));
}

function toast(msg) {
  const t = $("toast");
  t.textContent = msg;
  t.style.display = "block";
  clearTimeout(window._toastTid);
  window._toastTid = setTimeout(() => { t.style.display = "none"; }, 2800);
}

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || "Request failed");
  return data;
}

function daysUntil(dateStr) {
  if (!dateStr) return "";
  const d = new Date(String(dateStr).slice(0, 10) + "T00:00:00");
  if (isNaN(d.getTime())) return "";
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diff = Math.round((d - today) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  if (diff < 0) return `${Math.abs(diff)}d ago`;
  return `In ${diff}d`;
}

function showPage(page) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  document.querySelectorAll(".nav-btn[data-page]").forEach(b => b.classList.toggle("active", b.dataset.page === page));
  const el = $("page-" + page);
  if (el) el.classList.add("active");
  const baseName = PREFS.student_name ? `Welcome, ${PREFS.student_name}` : "Dashboard";
  const titles = {
    dashboard: baseName, ai: "Syllabus AI Studio", academic: "Subjects, Deadlines & Tasks",
    pomodoro: "Focus Timer", calendar: "Calendar, Reminders & Daily Plan", goals: "Goals & Preferences", calm: "Overwhelmed & Family Connect"
  };
  $("view-title").textContent = titles[page] || "StudySync";
  $("sidebar").classList.remove("open");
  $("sidebar-backdrop").classList.remove("open");
}

function showAiTab(tab) {
  ["upload", "understood", "schedule", "quiz", "ask"].forEach(k => {
    $("ai-tab-" + k).style.display = (k === tab) ? "block" : "none";
  });
  document.querySelectorAll(".tab-btn[data-aitab]").forEach(b => b.classList.toggle("active", b.dataset.aitab === tab));
}

document.querySelectorAll(".nav-btn[data-page]").forEach(b => b.addEventListener("click", () => showPage(b.dataset.page)));
document.querySelectorAll("[data-jump]").forEach(b => b.addEventListener("click", () => {
  showPage(b.dataset.jump);
  if (b.dataset.aitabJump) showAiTab(b.dataset.aitabJump);
}));
document.querySelectorAll(".tab-btn[data-aitab]").forEach(b => b.addEventListener("click", () => showAiTab(b.dataset.aitab)));
$("menu-btn").addEventListener("click", () => {
  $("sidebar").classList.toggle("open");
  $("sidebar-backdrop").classList.toggle("open");
});
$("sidebar-backdrop").addEventListener("click", () => {
  $("sidebar").classList.remove("open");
  $("sidebar-backdrop").classList.remove("open");
});

if (localStorage.getItem("studysync_theme") === "dark") document.documentElement.classList.add("dark");
$("theme-btn").addEventListener("click", () => {
  const isDark = document.documentElement.classList.toggle("dark");
  localStorage.setItem("studysync_theme", isDark ? "dark" : "light");
});
$("today-date").textContent = new Date().toLocaleDateString(undefined, { weekday: "long", month: "long", day: "numeric" });

// Drag & drop upload polish
const dz = $("dropzone");
["dragenter", "dragover"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add("dragover"); }));
["dragleave", "drop"].forEach(ev => dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("dragover"); }));
dz.addEventListener("drop", e => {
  if (e.dataTransfer.files && e.dataTransfer.files.length) {
    $("file-input").files = e.dataTransfer.files;
    toast(`${e.dataTransfer.files.length} file(s) ready to upload`);
  }
});

async function refresh() {
  const [boot, statsRes, prefsRes, fam] = await Promise.all([
    api("/api/bootstrap"),
    api("/api/stats"),
    api("/api/preferences"),
    api("/api/family")
  ]);
  STATE = boot;
  STATS = statsRes;
  PREFS = prefsRes || {};

  // Sync preferences into UI
  const pf = $("prefs-form");
  pf.student_name.value = PREFS.student_name || "";
  if (PREFS.default_focus_minutes) {
    pf.default_focus_minutes.value = PREFS.default_focus_minutes;
    if (!pomoTimer) {
      $("pomo-mode").value = PREFS.default_focus_minutes;
      pomoSeconds = Number(PREFS.default_focus_minutes) * 60;
      pomoTotalSeconds = pomoSeconds;
      paintPomo();
    }
  }
  if (PREFS.preferred_start) {
    pf.preferred_start.value = PREFS.preferred_start;
    const schedStart = $("schedule-gen-form").preferred_start;
    if (schedStart) schedStart.value = PREFS.preferred_start;
  }

  // Update active page header if on dashboard
  if ($("page-dashboard").classList.contains("active") && PREFS.student_name) {
    $("view-title").textContent = `Welcome, ${PREFS.student_name}`;
  }

  renderDashboard();
  renderAI();
  renderAcademic();
  renderPomodoroHistory();
  renderCalendar();
  renderGoals();

  const fForm = $("family-form");
  fForm.contact_name.value = fam.contact_name || "";
  fForm.contact_phone.value = fam.contact_phone || "";
  fForm.support_note.value = fam.support_note || "";
  fForm.share_academic_progress.checked = !!fam.share_academic_progress;
  fForm.share_calendar.checked = !!fam.share_calendar;
  fForm.share_goals.checked = !!fam.share_goals;
  const cleanDigits = (fam.contact_phone || "").replace(/[^\d+]/g, "").replace(/^\+/, "");
  const fullNote = buildSupportShareText(fam.support_note || "");
  $("sms-link").href = fam.contact_phone ? `sms:${encodeURIComponent(fam.contact_phone)}?body=${encodeURIComponent(fullNote)}` : "#";
  $("wa-link").href = cleanDigits ? `https://wa.me/${cleanDigits}?text=${encodeURIComponent(fullNote)}` : "#";
}

function buildSupportShareText(baseNote) {
  let msg = baseNote || "Hey! Feeling a bit overwhelmed with studies today. Can we talk for a few minutes?";
  const fForm = $("family-form");
  if (STATE && fForm.share_academic_progress.checked) {
    msg += ` (Progress: ${STATE.progress.completed_tasks}/${STATE.progress.total_tasks} tasks done, ${STATE.progress.study_minutes}m focus logged)`;
  }
  if (STATE && fForm.share_calendar.checked && (STATE.deadlines || []).length) {
    const nextDl = STATE.deadlines[0];
    msg += ` (Next deadline: ${nextDl.title} on ${String(nextDl.date).slice(0, 10)})`;
  }
  return msg;
}

function renderBarChart(containerId) {
  const el = $(containerId);
  if (!el) return;
  const week = STATS.week || [];
  const maxVal = Math.max(30, ...week.map(d => d.minutes || 0));
  el.innerHTML = week.map(d => {
    const pct = Math.round(((d.minutes || 0) / maxVal) * 100);
    const label = new Date(d.date + "T00:00:00").toLocaleDateString(undefined, { weekday: "short" });
    return `
      <div class="chart-col" title="${esc(d.date)}: ${d.minutes}m">
        <div class="muted mono" style="font-size:11px">${d.minutes}m</div>
        <div class="chart-bar" style="height:${Math.max(4, pct)}%;opacity:${d.minutes ? 1 : 0.25}"></div>
        <div class="muted" style="font-size:11px">${esc(label)}</div>
      </div>`;
  }).join("");
}

function renderDashboard() {
  const s = STATE;
  const todayBlocks = (s.today_schedule || []).filter(b => b.block_type !== "Break");
  $("d-sched-count").textContent = todayBlocks.length;
  $("d-focus-mins").textContent = s.progress.today_minutes + "m";
  $("d-focus-sub").textContent = `${s.progress.today_sessions} sessions · ${s.progress.study_minutes}m total`;
  $("d-task-rate").textContent = s.progress.completion_rate + "%";
  $("d-task-sub").textContent = `${s.progress.completed_tasks} of ${s.progress.total_tasks} done`;
  $("d-topics-count").textContent = s.ai.topics.length;
  $("d-streak-sub").textContent = `${STATS.streak || 0}-day focus streak`;
  $("nav-today-count").textContent = todayBlocks.filter(b => !b.completed).length;
  $("nav-topic-count").textContent = s.ai.topics.length;
  $("nav-task-count").textContent = s.tasks.filter(t => t.status !== "Completed").length;

  $("d-today-schedule").innerHTML = (s.today_schedule || []).length
    ? s.today_schedule.map(b => `
      <div class="row-item ${b.completed ? "done" : ""}">
        <div>
          <strong>${esc(b.topic)}</strong>
          <div class="muted">${esc(b.start_time)}–${esc(b.end_time)} · ${esc(b.subject)} · ${esc(b.block_type)}</div>
        </div>
        ${b.block_type !== "Break"
          ? `<div style="display:flex;gap:6px">
              <button class="btn btn-sm" onclick="focusOnSubject('${esc(b.subject)}')">Focus</button>
              <button class="btn btn-sm ${b.completed ? "" : "btn-primary"}" onclick="toggleScheduleBlock(${b.id}, ${!b.completed})">${b.completed ? "Done ✓" : "Mark Done"}</button>
            </div>`
          : `<span class="tag">Break · ${b.duration_minutes}m</span>`}
      </div>`).join("")
    : `<div class="muted">No scheduled blocks yet. Upload a syllabus in Syllabus AI Studio to generate your plan.</div>`;

  $("d-subjects").innerHTML = s.subjects.length
    ? s.subjects.map(sub => `
      <div class="card" style="padding:12px">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <span style="display:flex;align-items:center;gap:8px;font-weight:700">
            <span style="width:10px;height:10px;border-radius:3px;background:${esc(sub.color)}"></span>${esc(sub.name)}
          </span>
          <span class="mono muted">${sub.progress}% ${sub.exam_date ? "· " + esc(daysUntil(sub.exam_date)) : ""}</span>
        </div>
        <div class="bar-track"><div class="bar-fill" style="width:${sub.progress}%;background:${esc(sub.color)}"></div></div>
      </div>`).join("")
    : `<div class="muted">No subjects yet. Confirm your syllabus or add a subject.</div>`;

  $("d-tasks").innerHTML = s.tasks.slice(0, 6).length
    ? s.tasks.slice(0, 6).map(t => `
      <div class="row-item ${t.status === "Completed" ? "done" : ""}">
        <div><strong>${esc(t.title)}</strong><div class="muted">${esc(t.subject)} · ${esc(t.priority)} · ${esc((t.due_at || "").slice(0, 10) || "Flexible")}</div></div>
        <button class="btn btn-sm" onclick="toggleTask(${t.id}, '${t.status === "Completed" ? "Pending" : "Completed"}')">${t.status === "Completed" ? "Undo" : "Done"}</button>
      </div>`).join("")
    : `<div class="muted">No tasks yet.</div>`;

  $("d-deadlines").innerHTML = (s.deadlines || []).length
    ? s.deadlines.slice(0, 6).map(d => `
      <div class="row-item">
        <div><strong>${esc(d.title)}</strong><div class="muted">${esc(d.type)} · ${esc(d.subject)}</div></div>
        <span class="tag mono">${esc(String(d.date).slice(0, 10))} (${esc(daysUntil(d.date))})</span>
      </div>`).join("")
    : `<div class="muted">No upcoming deadlines recorded.</div>`;

  renderBarChart("d-focus-chart");
}

function renderAI() {
  const { uploads, topics, schedule, quizzes, flashcards } = STATE.ai;

  $("uploads-list").innerHTML = uploads.map(u => `
    <div class="row-item">
      <div style="flex:1;min-width:220px">
        <strong>${esc(u.filename)}</strong>
        <div class="muted">${esc(u.subject_tag || "Auto-detected")} · ${esc(u.file_type)} · ${Math.max(1, Math.round(u.file_size / 1024))} KB</div>
        ${u.preview_text ? `<details style="margin-top:6px"><summary class="muted" style="cursor:pointer;font-size:12px">Preview extracted text</summary><div class="muted" style="font-size:12px;margin-top:4px;white-space:pre-wrap">${esc(u.preview_text)}</div></details>` : ""}
      </div>
      <button class="btn btn-sm btn-danger" onclick="deleteUpload(${u.id})">Remove</button>
    </div>`).join("");

  // Summary tags & grouped Subject -> Chapter -> Topics view
  const subjectsCount = new Set(topics.map(t => t.subject_name)).size;
  const chaptersCount = new Set(topics.map(t => t.subject_name + "||" + t.chapter_title)).size;
  const highCount = topics.filter(t => t.importance === "High").length;
  const hardCount = topics.filter(t => t.difficulty === "Hard").length;
  $("syllabus-summary-tags").innerHTML = topics.length
    ? `<span class="tag">${subjectsCount} Subjects</span>
       <span class="tag">${chaptersCount} Chapters</span>
       <span class="tag">${topics.length} Topics</span>
       <span class="tag tag-high">${highCount} High Importance</span>
       <span class="tag tag-hard">${hardCount} Hard</span>`
    : "";

  if (!topics.length) {
    $("topics-list").innerHTML = `<div class="muted" style="margin-top:14px">Upload a syllabus and click Analyze Uploaded Files first.</div>`;
  } else {
    const tree = {};
    topics.forEach(t => {
      tree[t.subject_name] = tree[t.subject_name] || {};
      tree[t.subject_name][t.chapter_title] = tree[t.subject_name][t.chapter_title] || [];
      tree[t.subject_name][t.chapter_title].push(t);
    });
    $("topics-list").innerHTML = Object.entries(tree).map(([subj, chaps]) => `
      <div class="subject-group">
        <div style="display:flex;justify-content:space-between;align-items:center">
          <strong style="font-size:15px">${esc(subj)}</strong>
          <span class="muted">${Object.keys(chaps).length} chapter(s)</span>
        </div>
        ${Object.entries(chaps).map(([chap, list]) => `
          <div class="chapter-group">
            <div style="font-weight:700;font-size:13px;margin-bottom:6px">${esc(chap)}</div>
            <div class="list" style="margin-top:4px">
              ${list.map(t => {
                const diffTag = t.difficulty === "Hard" ? "tag-hard" : (t.difficulty === "Easy" ? "tag-easy" : "tag-medium");
                const isEd = editingTopicId === t.id;
                return `
                <div class="row-item">
                  <div style="flex:1;min-width:220px">
                    <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap">
                      <strong>${esc(t.topic_name)}</strong>
                      <span class="tag ${diffTag}">${esc(t.difficulty)}</span>
                      <span class="tag">${esc(t.importance)} priority</span>
                      ${t.weightage ? `<span class="tag">${esc(t.weightage)}</span>` : ""}
                      ${t.deadline ? `<span class="tag mono">Due ${esc(t.deadline)}</span>` : ""}
                      ${t.is_weak ? `<span class="tag tag-hard">Weak</span>` : ""}
                    </div>
                    ${t.source_excerpt ? `<div class="muted" style="font-size:12px;margin-top:4px">From ${esc(t.source_file)}: "${esc(t.source_excerpt)}"</div>` : ""}
                  </div>
                  <div style="display:flex;gap:6px;flex-wrap:wrap">
                    <button class="btn btn-sm" onclick="toggleWeak(${t.id}, ${!t.is_weak})">${t.is_weak ? "Weak ✓" : "Mark Weak"}</button>
                    <button class="btn btn-sm" onclick="toggleEditTopic(${t.id})">${isEd ? "Cancel" : "Edit"}</button>
                    <button class="btn btn-sm btn-danger" onclick="deleteTopic(${t.id})">Delete</button>
                  </div>
                  ${isEd ? `
                  <form class="edit-drawer" onsubmit="saveTopicEdit(event, ${t.id})">
                    <div class="form-row" style="margin-top:0">
                      <input name="subject_name" value="${esc(t.subject_name)}" placeholder="Subject" required>
                      <input name="chapter_title" value="${esc(t.chapter_title)}" placeholder="Chapter" required>
                      <input name="topic_name" value="${esc(t.topic_name)}" placeholder="Topic" required>
                      <select name="difficulty">
                        <option ${t.difficulty==="Easy"?"selected":""}>Easy</option>
                        <option ${t.difficulty==="Medium"?"selected":""}>Medium</option>
                        <option ${t.difficulty==="Hard"?"selected":""}>Hard</option>
                      </select>
                      <select name="importance">
                        <option ${t.importance==="High"?"selected":""}>High</option>
                        <option ${t.importance==="Medium"?"selected":""}>Medium</option>
                        <option ${t.importance==="Low"?"selected":""}>Low</option>
                      </select>
                      <input name="weightage" value="${esc(t.weightage)}" placeholder="Weightage">
                      <input name="deadline" type="date" value="${esc((t.deadline||"").slice(0,10))}">
                      <button class="btn btn-sm btn-primary" type="submit">Save Changes</button>
                    </div>
                  </form>` : ""}
                </div>`;
              }).join("")}
            </div>
          </div>`).join("")}
      </div>`).join("");
  }

  // Weak topic selector inside Schedule generator
  $("weak-picker").innerHTML = topics.length
    ? `<div class="muted" style="font-size:12px;margin-bottom:6px">Topics needing extra focus (checked topics are prioritized early + reviewed):</div>
       <div style="display:flex;gap:8px;flex-wrap:wrap">
         ${topics.slice(0, 24).map(t => `
           <label style="display:inline-flex;align-items:center;gap:6px;padding:4px 10px;border:1px solid var(--border);border-radius:8px;font-size:12px;background:var(--bg);cursor:pointer">
             <input type="checkbox" class="weak-topic-cb" value="${t.id}" ${t.is_weak ? "checked" : ""}> ${esc(t.topic_name)}
           </label>`).join("")}
       </div>`
    : "";

  // Group schedule by day
  const byDay = {};
  schedule.forEach(b => {
    const label = b.day_label || ("Day " + (b.day_index + 1));
    (byDay[label] = byDay[label] || []).push(b);
  });
  $("schedule-calendar").innerHTML = Object.keys(byDay).length
    ? Object.entries(byDay).map(([day, blocks]) => `
      <div class="day-col">
        <div style="font-weight:700;margin-bottom:6px;display:flex;justify-content:space-between">
          <span>${esc(day)}</span>
          <span class="muted" style="font-size:12px">${blocks.filter(x => x.block_type !== "Break").length} topics</span>
        </div>
        ${blocks.map(b => {
          const isEd = editingBlockId === b.id;
          return `
          <div class="block-item ${b.block_type === "Break" ? "break" : ""} ${b.completed ? "done" : ""}">
            <div class="mono muted" style="font-size:11px">${esc(b.start_time)}–${esc(b.end_time)} · ${esc(b.block_type)}</div>
            <div style="font-weight:600;margin-top:2px">${esc(b.topic)}</div>
            <div class="muted">${esc(b.subject)} · ${esc(b.difficulty)}</div>
            ${b.block_type !== "Break" ? `
              <div style="margin-top:8px;display:flex;gap:6px;flex-wrap:wrap">
                <button class="btn btn-sm ${b.completed ? "" : "btn-primary"}" onclick="toggleScheduleBlock(${b.id}, ${!b.completed})">${b.completed ? "Done ✓" : "Complete"}</button>
                <button class="btn btn-sm" onclick="toggleEditBlock(${b.id})">${isEd ? "Cancel" : "Edit"}</button>
                <button class="btn btn-sm btn-danger" onclick="deleteScheduleBlock(${b.id})">Remove</button>
              </div>` : `
              <div style="margin-top:6px"><button class="btn btn-sm btn-danger" onclick="deleteScheduleBlock(${b.id})">Remove</button></div>`}
            ${isEd ? `
            <form class="edit-drawer" onsubmit="saveBlockEdit(event, ${b.id})">
              <div style="display:grid;gap:6px">
                <input name="topic" value="${esc(b.topic)}" required>
                <input name="subject" value="${esc(b.subject)}" required>
                <div style="display:flex;gap:6px">
                  <input name="start_time" type="time" value="${esc(b.start_time)}">
                  <input name="end_time" type="time" value="${esc(b.end_time)}">
                </div>
                <select name="difficulty">
                  <option ${b.difficulty==="Easy"?"selected":""}>Easy</option>
                  <option ${b.difficulty==="Medium"?"selected":""}>Medium</option>
                  <option ${b.difficulty==="Hard"?"selected":""}>Hard</option>
                </select>
                <button class="btn btn-sm btn-primary" type="submit">Save Block</button>
              </div>
            </form>` : ""}
          </div>`;
        }).join("")}
      </div>`).join("")
    : `<div class="muted" style="margin-top:14px">Generate a schedule after analyzing your syllabus.</div>`;

  // Quiz & flashcards selectors
  const subjs = [...new Set(topics.map(t => t.subject_name))];
  const prevSubj = $("qf-subject").value;
  $("qf-subject").innerHTML = subjs.length
    ? subjs.map(s => `<option value="${esc(s)}">${esc(s)}</option>`).join("")
    : `<option value="">Upload &amp; analyze syllabus first</option>`;
  if (prevSubj && subjs.includes(prevSubj)) $("qf-subject").value = prevSubj;
  updateChapterDropdown();

  $("quiz-history-bar").innerHTML = quizzes.length
    ? `<span class="muted" style="align-self:center;font-size:12px">Saved quizzes:</span>` + quizzes.slice(0, 6).map(qz => `
        <button class="btn btn-sm" onclick="openSavedQuiz(${qz.id})">${esc(qz.subject)} · ${esc(qz.chapter)} ${qz.last_score !== null ? `(${qz.last_score}/${qz.total_questions})` : ""}</button>
      `).join("")
    : "";

  renderFlashcards(flashcards);
  if (quizzes.length && !window._ACTIVE_QUIZ) renderQuiz(quizzes[0]);
}

function updateChapterDropdown() {
  const subj = $("qf-subject").value;
  const chaps = [...new Set(STATE.ai.topics.filter(t => t.subject_name === subj).map(t => t.chapter_title))];
  $("qf-chapter").innerHTML = `<option value="All chapters">All chapters</option>` + chaps.map(c => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
}
$("qf-subject").addEventListener("change", updateChapterDropdown);

window.openSavedQuiz = (quizId) => {
  const qz = STATE.ai.quizzes.find(q => q.id === quizId);
  if (qz) renderQuiz(qz);
};

function renderQuiz(quiz) {
  if (!quiz || !quiz.questions || !quiz.questions.length) return;
  window._ACTIVE_QUIZ = quiz;
  $("quiz-area").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
      <div style="font-weight:700">Quiz: ${esc(quiz.subject)} (${esc(quiz.chapter)})</div>
      ${quiz.last_score !== null ? `<span class="tag tag-high">Last Score: ${quiz.last_score}/${quiz.total_questions}</span>` : ""}
    </div>
    ${quiz.questions.map((q, idx) => `
      <div class="card" style="margin-bottom:10px;background:var(--bg)">
        <div class="muted">${idx + 1}. ${q.type === "tf" ? "True / False" : "Multiple Choice"} · ${esc(q.difficulty)} · ${esc(q.topic)}</div>
        <div style="font-weight:600;margin:6px 0">${esc(q.question)}</div>
        <div style="display:grid;gap:6px">
          ${(q.options || []).map(opt => `
            <label style="display:flex;align-items:center;gap:8px;cursor:pointer">
              <input type="radio" name="q_${idx}" value="${esc(opt)}"> <span>${esc(opt)}</span>
            </label>`).join("")}
        </div>
        <div id="q_fb_${idx}" class="muted" style="margin-top:8px;display:none;font-size:13px"></div>
      </div>`).join("")}
    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap">
      <button class="btn btn-primary" onclick="gradeQuiz(${quiz.id})">Submit Quiz</button>
      <span id="quiz-score-out" style="font-weight:700"></span>
    </div>`;
}

window.gradeQuiz = async (quizId) => {
  const qz = window._ACTIVE_QUIZ;
  if (!qz) return;
  let score = 0;
  qz.questions.forEach((q, idx) => {
    const sel = document.querySelector(`input[name="q_${idx}"]:checked`);
    const ok = sel && sel.value === q.correct_answer;
    if (ok) score++;
    const fb = $("q_fb_" + idx);
    fb.style.display = "block";
    fb.style.color = ok ? "var(--success)" : "var(--danger)";
    fb.textContent = `${ok ? "Correct!" : "Incorrect. Correct answer: " + q.correct_answer} — ${q.explanation}${q.source_quote ? ' (Note quote: "' + q.source_quote + '")' : ""}`;
  });
  $("quiz-score-out").textContent = `Score: ${score} / ${qz.questions.length} (${Math.round((score / qz.questions.length) * 100)}%)`;
  await api(`/api/ai/quiz/${quizId}/score`, { method: "PATCH", headers: {"Content-Type": "application/json"}, body: JSON.stringify({ score }) });
};

function renderFlashcards(cards) {
  if (!cards || !cards.length) { $("cards-area").innerHTML = ""; return; }
  const knownCount = cards.filter(c => c.status === "Known").length;
  const visible = cards.filter(c => flashFilter === "All" || c.status === flashFilter);
  $("cards-area").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:10px;flex-wrap:wrap;gap:8px">
      <div style="font-weight:700">Flashcards (${knownCount}/${cards.length} Known)</div>
      <div style="display:flex;gap:6px">
        ${["All", "Still Learning", "Known"].map(f => `
          <button class="btn btn-sm ${flashFilter === f ? "btn-primary" : ""}" onclick="setFlashFilter('${f}')">${f}</button>
        `).join("")}
      </div>
    </div>
    <div class="grid-3">
      ${visible.map(c => `
        <div class="flashcard" onclick="var f=this.querySelector('.fc-front'),b=this.querySelector('.fc-back');var showB=f.style.display!=='none';f.style.display=showB?'none':'block';b.style.display=showB?'block':'none';">
          <div class="muted" style="font-size:12px">${esc(c.subject)} · ${esc(c.status)}</div>
          <div class="fc-front" style="margin:12px 0"><div style="font-weight:700">${esc(c.front)}</div><div class="muted" style="margin-top:8px;font-size:12px">Click card to flip</div></div>
          <div class="fc-back" style="display:none;margin:12px 0"><div>${esc(c.back)}</div>${c.source_quote ? `<div class="muted" style="margin-top:8px;font-size:12px">Source: "${esc(c.source_quote)}"</div>` : ""}</div>
          <div style="display:flex;gap:8px" onclick="event.stopPropagation()">
            <button class="btn btn-sm ${c.status === "Known" ? "btn-calm" : ""}" onclick="setCardStatus(${c.id}, 'Known')">Known</button>
            <button class="btn btn-sm ${c.status === "Still Learning" ? "btn-primary" : ""}" onclick="setCardStatus(${c.id}, 'Still Learning')">Still Learning</button>
          </div>
        </div>`).join("")}
    </div>`;
}

window.setFlashFilter = (f) => { flashFilter = f; renderFlashcards(STATE.ai.flashcards); };

function renderAcademic() {
  $("subjects-list").innerHTML = STATE.subjects.length
    ? STATE.subjects.map(s => {
        const isEd = editingSubjectId === s.id;
        return `
        <div class="row-item">
          <div style="flex:1;min-width:200px">
            <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap">
              <span style="width:12px;height:12px;border-radius:3px;background:${esc(s.color)}"></span>
              <strong>${esc(s.name)}</strong>
              <span class="muted">${s.exam_date ? "Exam: " + esc(s.exam_date) + " (" + esc(daysUntil(s.exam_date)) + ")" : ""}</span>
              <span class="mono muted">${s.progress}%</span>
            </div>
            <div class="bar-track"><div class="bar-fill" style="width:${s.progress}%;background:${esc(s.color)}"></div></div>
          </div>
          <div style="display:flex;gap:6px">
            <button class="btn btn-sm" onclick="toggleEditSubject(${s.id})">${isEd ? "Cancel" : "Edit"}</button>
            <button class="btn btn-sm btn-danger" onclick="deleteSubject(${s.id})">Delete</button>
          </div>
          ${isEd ? `
          <form class="edit-drawer" onsubmit="saveSubjectEdit(event, ${s.id})">
            <div class="form-row" style="margin-top:0">
              <input name="name" value="${esc(s.name)}" required>
              <input name="color" type="color" value="${esc(s.color)}" style="height:38px;padding:3px">
              <input name="exam_date" type="date" value="${esc((s.exam_date||"").slice(0,10))}">
              <button class="btn btn-sm btn-primary" type="submit">Save</button>
            </div>
          </form>` : ""}
        </div>`;
      }).join("")
    : `<div class="muted">No subjects yet.</div>`;

  $("projects-list").innerHTML = STATE.projects.length
    ? STATE.projects.map(p => `
      <div class="row-item">
        <div style="flex:1;min-width:210px">
          <strong>${esc(p.title)}</strong>
          <div class="muted">${esc(p.subject)} · ${esc(p.status)} (${p.progress}%) ${p.deadline ? "· Due " + esc(p.deadline) : ""}</div>
          <div style="display:flex;align-items:center;gap:8px;margin-top:6px">
            <input type="range" min="0" max="100" value="${p.progress}" onchange="bumpProject(${p.id}, Number(this.value))" style="flex:1;padding:0">
            <span class="mono muted" style="font-size:12px">${p.progress}%</span>
          </div>
        </div>
        <div style="display:flex;gap:6px">
          <button class="btn btn-sm" onclick="bumpProject(${p.id}, ${Math.min(100, p.progress + 25)})">+25%</button>
          <button class="btn btn-sm btn-danger" onclick="deleteProject(${p.id})">Delete</button>
        </div>
      </div>`).join("")
    : `<div class="muted">No projects yet.</div>`;

  renderFilteredTasks();

  $("academic-deadlines").innerHTML = (STATE.deadlines || []).length
    ? STATE.deadlines.map(d => `
      <div class="row-item">
        <div>
          <strong>${esc(d.title)}</strong>
          <div class="muted">${esc(d.type)} · ${esc(d.subject)}</div>
        </div>
        <span class="tag mono">${esc(String(d.date).slice(0, 10))} · ${esc(daysUntil(d.date))}</span>
      </div>`).join("")
    : `<div class="muted">No upcoming deadlines.</div>`;

  const prevPomo = $("pomo-subject").value;
  $("pomo-subject").innerHTML = `<option value="General">General Study</option>` + STATE.subjects.map(s => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join("");
  if (prevPomo) $("pomo-subject").value = prevPomo;
}

function renderFilteredTasks() {
  if (!STATE) return;
  const q = ($("task-search").value || "").trim().toLowerCase();
  const pr = $("task-filter-prio").value;
  const st = $("task-filter-status").value;
  const filtered = STATE.tasks.filter(t => {
    if (q && !t.title.toLowerCase().includes(q) && !t.subject.toLowerCase().includes(q)) return false;
    if (pr && t.priority !== pr) return false;
    if (st && t.status !== st) return false;
    return true;
  });
  $("tasks-list").innerHTML = filtered.length
    ? filtered.map(t => `
      <div class="row-item ${t.status === "Completed" ? "done" : ""}">
        <div>
          <strong>${esc(t.title)}</strong>
          <div class="muted">${esc(t.subject)} · ${esc(t.priority)} · ${esc((t.due_at || "").replace("T", " ").slice(0, 16) || "Flexible")}</div>
        </div>
        <div style="display:flex;gap:6px">
          <button class="btn btn-sm" onclick="toggleTask(${t.id}, '${t.status === "Completed" ? "Pending" : "Completed"}')">${t.status === "Completed" ? "Undo" : "Complete"}</button>
          <button class="btn btn-sm btn-danger" onclick="deleteTask(${t.id})">Delete</button>
        </div>
      </div>`).join("")
    : `<div class="muted">No matching tasks found.</div>`;
}
$("task-search").addEventListener("input", renderFilteredTasks);
$("task-filter-prio").addEventListener("change", renderFilteredTasks);
$("task-filter-status").addEventListener("change", renderFilteredTasks);

function renderPomodoroHistory() {
  $("pomo-stats-summary").textContent = `${STATE.progress.today_minutes}m logged today · ${STATE.progress.study_minutes}m all-time`;
  $("pomo-streak-badge").textContent = `${STATS.streak || 0}-day streak`;
  renderBarChart("pomo-focus-chart");
  $("pomo-history").innerHTML = (STATE.recent_sessions || []).length
    ? STATE.recent_sessions.map(s => `
      <div class="row-item">
        <div><strong>${esc(s.subject)}</strong><div class="muted">${esc((s.session_date || "").slice(0, 10))}</div></div>
        <span class="mono tag">${s.minutes}m</span>
      </div>`).join("")
    : `<div class="muted">Complete or save a timer session to log focus time.</div>`;
}

function renderCalendar() {
  $("events-list").innerHTML = STATE.events.length
    ? STATE.events.map(e => `
      <div class="row-item">
        <div><strong>${esc(e.title)}</strong><div class="muted">${esc((e.start_at || "").replace("T", " ").slice(0, 16))}</div></div>
        <button class="btn btn-sm btn-danger" onclick="deleteEvent(${e.id})">Delete</button>
      </div>`).join("")
    : `<div class="muted">No events yet.</div>`;

  $("reminders-list").innerHTML = STATE.reminders.length
    ? STATE.reminders.map(r => `
      <div class="row-item ${r.completed ? "done" : ""}">
        <div><strong>${esc(r.title)}</strong><div class="muted">${esc((r.remind_at || "").replace("T", " ").slice(0, 16))}</div></div>
        <div style="display:flex;gap:6px">
          ${!r.completed ? `<button class="btn btn-sm" onclick="snoozeReminder(${r.id})">+10m</button>` : ""}
          <button class="btn btn-sm" onclick="completeReminder(${r.id})">${r.completed ? "Done ✓" : "Done"}</button>
          <button class="btn btn-sm btn-danger" onclick="deleteReminder(${r.id})">Delete</button>
        </div>
      </div>`).join("")
    : `<div class="muted">No reminders set.</div>`;
}

function renderGoals() {
  $("goals-list").innerHTML = STATE.goals.length
    ? STATE.goals.map(g => {
        const pct = Math.min(100, Math.round((g.progress / Math.max(1, g.target)) * 100));
        return `
        <div class="row-item ${g.completed ? "done" : ""}">
          <div style="flex:1;min-width:190px">
            <strong>${esc(g.title)}</strong> <span class="muted">· ${esc(g.category)} (${g.progress}/${g.target})</span>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:var(--success)"></div></div>
          </div>
          <div style="display:flex;gap:6px">
            <button class="btn btn-sm" onclick="incGoal(${g.id}, ${g.progress + 1})">+1 Step</button>
            <button class="btn btn-sm btn-danger" onclick="deleteGoal(${g.id})">Delete</button>
          </div>
        </div>`;
      }).join("")
    : `<div class="muted">No personal goals yet.</div>`;
}

// Form & Action handlers
$("upload-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const fd = new FormData(e.target);
  try {
    await api("/api/ai/upload", { method: "POST", body: fd });
    e.target.reset();
    toast("Syllabus & notes saved!");
    await refresh();
  } catch (err) { toast(err.message); }
});

async function runAnalyze() {
  try {
    toast("Reading your uploaded files...");
    const res = await api("/api/ai/analyze", { method: "POST" });
    toast(res.message || "AI understood your syllabus!");
    await refresh();
    showAiTab("understood");
  } catch (err) { toast(err.message); }
}
$("analyze-btn").addEventListener("click", runAnalyze);
$("reanalyze-btn").addEventListener("click", runAnalyze);

$("add-topic-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  try {
    await api("/api/ai/topics", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
    e.target.reset();
    toast("Topic added!");
    await refresh();
  } catch (err) { toast(err.message); }
});

$("confirm-sync-btn").addEventListener("click", async () => {
  try {
    const res = await api("/api/ai/confirm-sync", { method: "POST" });
    toast(`Synced ${res.added_tasks} task(s) & ${res.added_projects} project(s)!`);
    await refresh();
    showAiTab("schedule");
  } catch (err) { toast(err.message); }
});

$("schedule-gen-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  body.weak_topic_ids = [...document.querySelectorAll(".weak-topic-cb:checked")].map(cb => Number(cb.value));
  try {
    await api("/api/ai/schedule", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
    toast("Weekly schedule generated & synced to Dashboard!");
    await refresh();
  } catch (err) { toast(err.message); }
});

$("add-block-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  try {
    await api("/api/ai/schedule/block", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
    e.target.reset();
    toast("Study block added to schedule!");
    await refresh();
  } catch (err) { toast(err.message); }
});

$("gen-quiz-btn").addEventListener("click", async () => {
  const subject = $("qf-subject").value, chapter = $("qf-chapter").value;
  try {
    const res = await api("/api/ai/quiz", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ subject, chapter }) });
    if (!res.found) { $("quiz-area").innerHTML = `<div class="card">${esc(res.message)}</div>`; return; }
    await refresh();
    renderQuiz(res.quiz);
  } catch (err) { toast(err.message); }
});

$("gen-cards-btn").addEventListener("click", async () => {
  const subject = $("qf-subject").value, chapter = $("qf-chapter").value;
  try {
    const res = await api("/api/ai/flashcards", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ subject, chapter }) });
    if (!res.found) { $("cards-area").innerHTML = `<div class="card">${esc(res.message)}</div>`; return; }
    await refresh();
    renderFlashcards(res.flashcards);
  } catch (err) { toast(err.message); }
});

$("clear-cards-btn").addEventListener("click", async () => {
  await api("/api/ai/flashcards/clear", { method: "DELETE" });
  toast("Flashcards cleared");
  refresh();
});

$("ask-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/ai/ask-notes", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ question: $("ask-input").value }) });
    $("ask-output").style.display = "block";
    $("ask-output").textContent = res.answer;
  } catch (err) { toast(err.message); }
});

$("subject-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/subjects", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("project-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/projects", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("task-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/tasks", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("event-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/events", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("reminder-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/reminders", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("daily-plan-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  try {
    const res = await api("/api/ai-plan", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
    $("daily-plan-output").style.display = "block";
    $("daily-plan-output").textContent = res.plan;
  } catch (err) { toast(err.message); }
});
$("goal-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    await api("/api/goals", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
    e.target.reset(); refresh();
  } catch (err) { toast(err.message); }
});
$("prefs-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/preferences", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(Object.fromEntries(new FormData(e.target))) });
  toast("Preferences saved!");
  refresh();
});

$("family-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target;
  await api("/api/family", {
    method: "POST",
    headers: {"Content-Type":"application/json"},
    body: JSON.stringify({
      contact_name: f.contact_name.value,
      contact_phone: f.contact_phone.value,
      support_note: f.support_note.value,
      share_academic_progress: f.share_academic_progress.checked,
      share_calendar: f.share_calendar.checked,
      share_goals: f.share_goals.checked
    })
  });
  toast("Family contact saved!");
  refresh();
});

$("copy-support-btn").addEventListener("click", () => {
  navigator.clipboard?.writeText(buildSupportShareText($("family-form").support_note.value || ""));
  toast("Support message copied!");
});

$("reschedule-btn").addEventListener("click", async () => {
  const res = await api("/api/tasks/reschedule-today", { method: "POST" });
  toast(`Moved ${res.rescheduled_count} pending item(s) to tomorrow. Take care of yourself.`);
  refresh();
});

// Breathing exercise
$("breath-toggle").addEventListener("click", () => {
  if (breathTimer) {
    clearInterval(breathTimer); breathTimer = null;
    $("breath-toggle").textContent = "Start Breathing";
    $("breath-ring").textContent = "Ready"; $("breath-ring").style.transform = "scale(1)";
    $("breath-cue").textContent = "Press Start whenever you need a calming pause.";
    return;
  }
  const phases = [
    ["Inhale · 4s", "scale(1.18)", "Breathe in slowly through your nose for 4 seconds"],
    ["Hold · 4s", "scale(1.18)", "Hold gently without tension for 4 seconds"],
    ["Exhale · 4s", "scale(0.92)", "Breathe out slowly and drop your shoulders"],
    ["Rest · 4s", "scale(0.92)", "Pause quietly for 4 seconds"]
  ];
  let i = 0;
  const step = () => {
    const [label, scale, cue] = phases[i % 4];
    $("breath-ring").textContent = label;
    $("breath-ring").style.transform = scale;
    $("breath-cue").textContent = cue;
    i++;
  };
  step();
  breathTimer = setInterval(step, 4000);
  $("breath-toggle").textContent = "Stop Breathing";
});

// Pomodoro timer
function paintPomo() {
  const m = String(Math.floor(pomoSeconds / 60)).padStart(2, "0");
  const s = String(pomoSeconds % 60).padStart(2, "0");
  $("pomo-display").textContent = `${m}:${s}`;
  const pct = pomoTotalSeconds > 0 ? Math.round(((pomoTotalSeconds - pomoSeconds) / pomoTotalSeconds) * 100) : 0;
  $("pomo-progress").style.width = `${Math.max(0, Math.min(100, pct))}%`;
}
$("pomo-mode").addEventListener("change", () => {
  clearInterval(pomoTimer); pomoTimer = null; $("pomo-start").textContent = "Start";
  pomoSeconds = Number($("pomo-mode").value) * 60;
  pomoTotalSeconds = pomoSeconds;
  paintPomo();
});
$("pomo-start").addEventListener("click", () => {
  if (pomoTimer) { clearInterval(pomoTimer); pomoTimer = null; $("pomo-start").textContent = "Resume"; return; }
  $("pomo-start").textContent = "Pause";
  pomoTimer = setInterval(async () => {
    if (pomoSeconds > 0) { pomoSeconds--; paintPomo(); return; }
    clearInterval(pomoTimer); pomoTimer = null; $("pomo-start").textContent = "Start";
    const mins = Number($("pomo-mode").value);
    if (mins >= 25) {
      await api("/api/sessions", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ subject: $("pomo-subject").value, minutes: mins, session_type: "Focus" }) });
      toast(`Completed & saved ${mins}m focus session!`);
      refresh();
    } else {
      toast("Break finished — ready when you are!");
    }
  }, 1000);
});
$("pomo-reset").addEventListener("click", () => {
  clearInterval(pomoTimer); pomoTimer = null; $("pomo-start").textContent = "Start";
  pomoSeconds = Number($("pomo-mode").value) * 60;
  pomoTotalSeconds = pomoSeconds;
  paintPomo();
});
$("pomo-log-now").addEventListener("click", async () => {
  const total = Number($("pomo-mode").value);
  const elapsed = Math.max(1, Math.round((pomoTotalSeconds - pomoSeconds) / 60) || total);
  await api("/api/sessions", { method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ subject: $("pomo-subject").value, minutes: elapsed, session_type: "Focus" }) });
  toast(`Logged ${elapsed}m focus session!`);
  refresh();
});

// Due reminder polling
async function checkDueReminders() {
  try {
    const due = await api("/api/reminders/due");
    if (due.length) {
      const r = due[0];
      activeDueReminderId = r.id;
      $("due-banner-text").textContent = `Reminder due: ${r.title} (${(r.remind_at || "").replace("T", " ").slice(0, 16)})`;
      $("due-banner").style.display = "flex";
    }
  } catch (e) {}
}
$("due-snooze-btn").addEventListener("click", async () => {
  if (!activeDueReminderId) return;
  await api(`/api/reminders/${activeDueReminderId}/snooze`, { method: "POST" });
  $("due-banner").style.display = "none";
  toast("Snoozed for 10 minutes");
  refresh();
});
$("due-done-btn").addEventListener("click", async () => {
  if (activeDueReminderId) {
    await api(`/api/reminders/${activeDueReminderId}/complete`, { method: "POST" });
  }
  $("due-banner").style.display = "none";
  refresh();
});

// Global actions
window.focusOnSubject = (subjectName) => {
  showPage("pomodoro");
  const sel = $("pomo-subject");
  if ([...sel.options].some(o => o.value === subjectName)) sel.value = subjectName;
};
window.toggleEditTopic = (id) => { editingTopicId = (editingTopicId === id) ? null : id; renderAI(); };
window.saveTopicEdit = async (e, id) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  await api(`/api/ai/topics/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
  editingTopicId = null;
  toast("Topic updated!");
  refresh();
};
window.toggleEditBlock = (id) => { editingBlockId = (editingBlockId === id) ? null : id; renderAI(); };
window.saveBlockEdit = async (e, id) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  await api(`/api/ai/schedule/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
  editingBlockId = null;
  toast("Schedule block updated!");
  refresh();
};
window.toggleEditSubject = (id) => { editingSubjectId = (editingSubjectId === id) ? null : id; renderAcademic(); };
window.saveSubjectEdit = async (e, id) => {
  e.preventDefault();
  const body = Object.fromEntries(new FormData(e.target));
  await api(`/api/subjects/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body) });
  editingSubjectId = null;
  toast("Subject updated!");
  refresh();
};
window.toggleScheduleBlock = async (id, completed) => { await api(`/api/ai/schedule/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ completed }) }); refresh(); };
window.deleteScheduleBlock = async (id) => { await api(`/api/ai/schedule/${id}`, { method: "DELETE" }); refresh(); };
window.toggleTask = async (id, status) => { await api(`/api/tasks/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ status }) }); refresh(); };
window.deleteTask = async (id) => { await api(`/api/tasks/${id}`, { method: "DELETE" }); refresh(); };
window.deleteSubject = async (id) => { await api(`/api/subjects/${id}`, { method: "DELETE" }); refresh(); };
window.bumpProject = async (id, progress) => { await api(`/api/projects/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ progress }) }); refresh(); };
window.deleteProject = async (id) => { await api(`/api/projects/${id}`, { method: "DELETE" }); refresh(); };
window.deleteEvent = async (id) => { await api(`/api/events/${id}`, { method: "DELETE" }); refresh(); };
window.completeReminder = async (id) => { await api(`/api/reminders/${id}/complete`, { method: "POST" }); refresh(); };
window.snoozeReminder = async (id) => { await api(`/api/reminders/${id}/snooze`, { method: "POST" }); toast("Snoozed 10m"); refresh(); };
window.deleteReminder = async (id) => { await api(`/api/reminders/${id}`, { method: "DELETE" }); refresh(); };
window.incGoal = async (id, progress) => { await api(`/api/goals/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ progress }) }); refresh(); };
window.deleteGoal = async (id) => { await api(`/api/goals/${id}`, { method: "DELETE" }); refresh(); };
window.deleteUpload = async (id) => { await api(`/api/ai/uploads/${id}`, { method: "DELETE" }); refresh(); };
window.toggleWeak = async (id, is_weak) => { await api(`/api/ai/topics/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ is_weak }) }); refresh(); };
window.deleteTopic = async (id) => { await api(`/api/ai/topics/${id}`, { method: "DELETE" }); refresh(); };
window.setCardStatus = async (id, status) => { await api(`/api/ai/flashcards/${id}`, { method: "PATCH", headers: {"Content-Type":"application/json"}, body: JSON.stringify({ status }) }); refresh(); };

paintPomo();
refresh();
checkDueReminders();
setInterval(checkDueReminders, 60000);
</script>
</body>
</html>
"""


# -----------------------------
# DATABASE INITIALISATION
# -----------------------------

with app.app_context():
    db.create_all()
    ensure_schema()

if __name__ == "__main__":
    app.run(debug=True, host="127.0.0.1", port=5000)
