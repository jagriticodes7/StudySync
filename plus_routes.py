"""StudySync Plus (server-rendered): AI Study Buddy, Semester Planner, Family call reminder, subjects.
All logic lives in Python; templates are plain Jinja. Registered from app.py via init_plus()."""
import os
import uuid
from datetime import date, datetime, timedelta

from flask import flash, jsonify, redirect, render_template, request, url_for, Response
from werkzeug.utils import secure_filename

import ai_agent

ALLOWED = {".pdf", ".docx", ".pptx", ".txt", ".md", ".csv", ".png", ".jpg", ".jpeg", ".webp"}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DIFF_RANK = {"Easy": 0, "Medium": 1, "Hard": 2}


def init_plus(app, db, Task):
    upload_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "uploads")
    os.makedirs(upload_dir, exist_ok=True)
    app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024

    # ---------------- models ----------------
    class Source(db.Model):
        id = db.Column(db.Integer, primary_key=True)
        filename = db.Column(db.String(200), nullable=False)
        kind = db.Column(db.String(20), default="notes")  # notes | handout
        subject = db.Column(db.String(100), default="")
        text = db.Column(db.Text, default="")
        summary = db.Column(db.Text, default="")
        points = db.Column(db.Text, default="")  # key points, one per line
        engine = db.Column(db.String(40), default="")

    class Subject(db.Model):
        id = db.Column(db.Integer, primary_key=True)
        name = db.Column(db.String(100), unique=True, nullable=False)

    class FamilyCall(db.Model):
        id = db.Column(db.Integer, primary_key=True)
        name = db.Column(db.String(80), default="your family")
        phone = db.Column(db.String(30), default="")
        time = db.Column(db.String(5), default="20:00")
        days = db.Column(db.String(20), default="2,5,6")  # Mon=0
        enabled = db.Column(db.Boolean, default=True)
        last_done = db.Column(db.String(10), default="")
        snooze_until = db.Column(db.String(30), default="")

    # ---------------- helpers ----------------
    def subject_names():
        return [s.name for s in Subject.query.order_by(Subject.name).all()]

    def add_subject(name):
        name = (name or "").strip()[:100]
        if name and not Subject.query.filter(db.func.lower(Subject.name) == name.lower()).first():
            db.session.add(Subject(name=name))

    def agent_files(sources):
        return [{"filename": s.filename, "extracted_text": s.text, "subject_tag": s.subject} for s in sources]

    def build_semester(sources, start, weeks, hours):
        """Spread handout topics over the semester; last 2 weeks are revision."""
        analysis = ai_agent.analyze_syllabus_files(agent_files(sources))
        topics = analysis.get("topics") or []
        if not topics:
            return None
        start -= timedelta(days=start.weekday())
        by_subject = {}
        for t in topics:
            by_subject.setdefault(t["subject_name"], []).append(t)
            add_subject(t["subject_name"])
        study_weeks = max(1, weeks - 2)
        plan = [{"week": w + 1, "starts": (start + timedelta(weeks=w)).strftime("%d %b"),
                 "revision": w >= study_weeks, "hours": hours, "focus": []} for w in range(weeks)]
        for subj, items in by_subject.items():
            per_week = max(1, -(-len(items) // study_weeks))
            for i, t in enumerate(items):
                plan[min(i // per_week, study_weeks - 1)]["focus"].append(
                    {"subject": subj, "topic": t["topic_name"], "difficulty": t.get("difficulty", "Medium")})
        for w in plan:
            if w["revision"]:
                w["focus"] = [{"subject": s, "topic": "Revision & past questions", "difficulty": "Medium"} for s in by_subject]
            else:
                w["focus"].sort(key=lambda x: -DIFF_RANK.get(x["difficulty"], 1))
        added = 0
        for d in analysis.get("deadlines") or []:
            title = f"{d.get('label', 'Deadline')} - {d.get('subject', '')}".strip(" -")[:200]
            if d.get("deadline") and title and not Task.query.filter_by(title=title).first():
                db.session.add(Task(title=title, subject=d.get("subject") or "General", category="Academic",
                                    priority="High", due_at=d["deadline"]))
                added += 1
        db.session.commit()
        return {"plan": plan, "subjects": sorted(by_subject), "added": added, "engine": analysis.get("source")}

    # ---------------- AI Study Buddy ----------------
    def buddy_page(**extra):
        return render_template("buddy.html", sources=Source.query.order_by(Source.id.desc()).all(),
                               subjects=subject_names(), **extra)

    @app.get("/buddy")
    def buddy():
        return buddy_page()

    @app.post("/buddy/upload")
    def buddy_upload():
        f = request.files.get("file")
        ext = os.path.splitext(f.filename)[1].lower() if f and f.filename else ""
        if ext not in ALLOWED:
            flash("Choose a PDF, PPTX, DOCX, TXT, MD, CSV or image file.")
            return redirect(url_for("buddy"))
        path = os.path.join(upload_dir, uuid.uuid4().hex + "_" + secure_filename(f.filename))
        f.save(path)
        try:
            text = ai_agent.extract_text_from_upload(path, f.filename)["extracted_text"]
        except Exception as err:
            flash(f"Couldn't read that file ({err.__class__.__name__}).")
            return redirect(url_for("buddy"))
        finally:
            if os.path.exists(path):
                os.remove(path)  # keep the extracted text only, not the raw upload
        if not text:
            flash("No readable text found (scanned PDF?). Try a text-based file.")
            return redirect(url_for("buddy"))
        res = ai_agent.summarize_text(text, f.filename)
        src = Source(filename=f.filename[:200], kind="handout" if request.form.get("kind") == "handout" else "notes",
                     subject=request.form.get("subject", "").strip()[:100], text=text, summary=res["summary"],
                     points="\n".join(res["key_points"]), engine=res["source"])
        add_subject(src.subject)
        db.session.add(src)
        db.session.commit()
        flash(f"Summarised {src.filename}.")
        return redirect(url_for("buddy") + f"#src{src.id}")

    @app.post("/buddy/ask")
    def buddy_ask():
        q = request.form.get("q", "").strip()
        sources = Source.query.all()
        ans = ai_agent.ask_notes_strict(q, agent_files(sources)) if sources else {"answer": "Upload a file first."}
        return buddy_page(question=q, answer=ans["answer"])

    @app.post("/buddy/delete/<int:sid>")
    def buddy_delete(sid):
        src = db.session.get(Source, sid)
        if src:
            db.session.delete(src)
            db.session.commit()
        return redirect(url_for("buddy"))

    # ---------------- Semester planner ----------------
    @app.route("/planner", methods=["GET", "POST"])
    def planner():
        sources = Source.query.filter_by(kind="handout").all() or Source.query.all()
        result, form = None, {"start": date.today().isoformat(), "weeks": 16, "hours": 10}
        if request.method == "POST":
            try:
                form = {"start": request.form.get("start") or form["start"],
                        "weeks": max(4, min(int(request.form.get("weeks", 16)), 30)),
                        "hours": max(2, min(float(request.form.get("hours", 10)), 60))}
                start = date.fromisoformat(form["start"])
            except ValueError:
                flash("Please check the date and numbers.")
                start = None
            if start and not sources:
                flash("Upload your course handout in AI Study Buddy first.")
            elif start:
                result = build_semester(sources, start, form["weeks"], form["hours"])
                if not result:
                    flash("I couldn't find topics in that file. A handout with a topic list works best.")
        return render_template("planner.html", result=result, form=form, handouts=sources)

    # ---------------- Family call reminder ----------------
    def get_call():
        fc = FamilyCall.query.first()
        if not fc:
            fc = FamilyCall(enabled=False)
            db.session.add(fc)
            db.session.commit()
        return fc

    def call_due(fc, now):
        if not fc.enabled or fc.last_done == now.date().isoformat():
            return False
        if fc.snooze_until:
            return now.isoformat() >= fc.snooze_until
        return str(now.weekday()) in fc.days.split(",") and now.strftime("%H:%M") >= fc.time

    @app.route("/family-call", methods=["GET", "POST"])
    def family_call():
        fc = get_call()
        if request.method == "POST":
            fc.name = request.form.get("name", "").strip()[:80] or "your family"
            fc.phone = request.form.get("phone", "").strip()[:30]
            fc.time = request.form.get("time") or "20:00"
            fc.days = ",".join(d for d in request.form.getlist("days") if d.isdigit()) or "5,6"
            fc.enabled = request.form.get("enabled") == "on"
            fc.last_done = fc.snooze_until = ""
            db.session.commit()
            flash(f"Saved. I'll nudge you to call {fc.name} 💛" if fc.enabled else "Saved. Reminder is off.")
            return redirect(url_for("family_call"))
        return render_template("family_call.html", fc=fc, day_names=DAY_NAMES)

    @app.get("/api/family-call/due")
    def family_call_due():
        fc = get_call()
        if request.args.get("test") or call_due(fc, datetime.now()):
            return render_template("partials/_call_banner.html", fc=fc)
        return Response(status=204)

    @app.post("/api/family-call/<action>")
    def family_call_action(action):
        fc = get_call()
        if action == "done":
            fc.last_done, fc.snooze_until = date.today().isoformat(), ""
        elif action == "snooze":
            fc.snooze_until = (datetime.now() + timedelta(minutes=30)).isoformat()
        db.session.commit()
        return jsonify({"success": True})

    return {"subject_names": subject_names, "get_call": get_call}
