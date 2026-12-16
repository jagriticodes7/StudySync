"""StudySync Plus (server-rendered): AI Study Buddy, Semester Planner, Family call reminder, subjects,
timetable, quiz/flashcard folders, smart calendar feed and the AI day planner.
All logic lives in Python; templates are plain Jinja. Registered from app.py via init_plus()."""
import json
import os
import re
import tempfile
import uuid
from datetime import date, datetime, timedelta

from flask import flash, jsonify, redirect, render_template, request, url_for, Response
from werkzeug.utils import secure_filename

import ai_agent
import planner_engine

ALLOWED = {".pdf", ".docx", ".pptx", ".txt", ".md", ".csv", ".tsv", ".png", ".jpg", ".jpeg", ".webp"}
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DIFF_RANK = {"Easy": 0, "Medium": 1, "Hard": 2}
FULL_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# One colour per kind of thing on the calendar (also drives the legend).
LEGEND = [
    ("Class", "#7c8cff"), ("Academic", "#60a5fa"), ("Exam / Deadline", "#fb7185"),
    ("Study plan", "#34d399"), ("Revision", "#fb923c"), ("Personal", "#c084fc"),
    ("Family", "#f472b6"), ("Hobby", "#fbbf24"), ("Extracurricular", "#2dd4bf"),
]
COLORS = dict(LEGEND)
KIND_OF_CATEGORY = {"Exam": "Exam / Deadline", "Deadline": "Exam / Deadline"}


def init_plus(app, db, M):
    Task, Event, Reminder = M["Task"], M["Event"], M["Reminder"]
    StudySession, Goal, Preference = M["StudySession"], M["Goal"], M["Preference"]
    upload_dir = tempfile.gettempdir()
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

    class TimetableSlot(db.Model):
        id = db.Column(db.Integer, primary_key=True)
        day = db.Column(db.Integer, nullable=False)  # Mon=0
        start = db.Column(db.String(5), nullable=False)
        end = db.Column(db.String(5), nullable=False)
        subject = db.Column(db.String(100), nullable=False)
        kind = db.Column(db.String(30), default="Lecture")
        room = db.Column(db.String(60), default="")

    def sync_timetable_reminders():
        """Rebuild the next 30 days of class alerts from the uploaded weekly timetable."""
        Reminder.query.filter_by(source_type="TimetableSlot").delete(synchronize_session=False)
        prefs = get_prefs()
        try:
            term_start = date.fromisoformat(prefs.get("term_start", ""))
        except ValueError:
            term_start = date.today()
        try:
            term_end = date.fromisoformat(prefs.get("term_end", ""))
        except ValueError:
            term_end = None
        today = max(date.today(), term_start)
        horizon = min(today + timedelta(days=30), term_end) if term_end else today + timedelta(days=30)
        now = datetime.now()
        slots = TimetableSlot.query.order_by(TimetableSlot.day, TimetableSlot.start).all()
        day = today
        while day <= horizon:
            for slot in slots:
                if slot.day != day.weekday():
                    continue
                try:
                    starts = datetime.combine(day, datetime.strptime(slot.start, "%H:%M").time())
                except ValueError:
                    continue
                alert_at = starts - timedelta(minutes=15)
                if alert_at <= now:
                    continue
                room = f" · {slot.room}" if slot.room else ""
                db.session.add(Reminder(
                    title=f"Class in 15 minutes: {slot.subject}{room} ({slot.start})",
                    remind_at=alert_at.isoformat(timespec="minutes"),
                    category="Class", source_type="TimetableSlot", source_id=slot.id
                ))
            day += timedelta(days=1)
        db.session.commit()

    class StudySet(db.Model):
        """A saved quiz or flashcard deck. Grouped into one 'folder' per subject."""
        id = db.Column(db.Integer, primary_key=True)
        kind = db.Column(db.String(10), nullable=False)  # quiz | flash
        subject = db.Column(db.String(100), nullable=False)
        chapter = db.Column(db.String(120), default="")
        title = db.Column(db.String(200), default="")
        payload = db.Column(db.Text, default="[]")  # JSON list of questions / cards
        created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat(timespec="seconds"))

    class StudyAttempt(db.Model):
        id = db.Column(db.Integer, primary_key=True)
        set_id = db.Column(db.Integer, nullable=False)
        score = db.Column(db.Integer, default=0)
        total = db.Column(db.Integer, default=0)
        taken_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat(timespec="seconds"))

    class AskLog(db.Model):
        """History of questions asked to the Study Buddy."""
        id = db.Column(db.Integer, primary_key=True)
        subject = db.Column(db.String(100), default="")
        question = db.Column(db.Text, nullable=False)
        answer = db.Column(db.Text, default="")
        created_at = db.Column(db.String(30), default=lambda: datetime.now().isoformat(timespec="seconds"))

    # ---------------- helpers ----------------
    def get_prefs():
        return {p.key: p.value for p in Preference.query.all()}

    def set_pref(key, value):
        item = Preference.query.filter_by(key=key).first() or Preference(key=key)
        item.value = str(value)
        db.session.add(item)

    def canonical_subject(name):
        """Return the student's own spelling of a subject, or None if it is not one of their subjects."""
        name = (name or "").strip().lower()
        for sub in Subject.query.all():
            if sub.name.lower() == name:
                return sub.name
        return None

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
        # Keep weekly plan on /planner without cluttering the calendar with multi-day week paragraphs.
        Event.query.filter(Event.source.like("planner:%")).delete(synchronize_session=False)
        added = 0
        for d in analysis.get("deadlines") or []:
            title = f"{d.get('label', 'Deadline')} - {d.get('subject', '')}".strip(" -")[:200]
            if d.get("deadline") and title and not Task.query.filter_by(title=title).first():
                task = Task(title=title, subject=d.get("subject") or "General", category="Academic",
                            priority="High", due_at=d["deadline"])
                db.session.add(task)
                db.session.flush()
                try:  # same 24h reminder that tasks made from the task form get
                    due = datetime.fromisoformat(task.due_at)
                    db.session.add(Reminder(title=f"Deadline approaching: {task.title}",
                                            remind_at=(due - timedelta(hours=24)).isoformat(),
                                            category="Academic", source_type="Task", source_id=task.id))
                except ValueError:
                    pass
                added += 1
        db.session.commit()
        return {"plan": plan, "subjects": sorted(by_subject), "added": added, "engine": analysis.get("source")}

    # ---------------- AI Study Buddy ----------------
    def buddy_page(**extra):
        return render_template("buddy.html", sources=Source.query.order_by(Source.id.desc()).all(),
                               subjects=subject_names(),
                               history=AskLog.query.order_by(AskLog.id.desc()).limit(8).all(), **extra)

    @app.get("/python-lab")
    def python_lab():
        return render_template("python_lab.html")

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
        key_points = res.get("key_points") if isinstance(res.get("key_points"), list) else []
        outline = res.get("chapter_outline") if isinstance(res.get("chapter_outline"), list) else []
        terms = res.get("key_terms") if isinstance(res.get("key_terms"), list) else []
        exam_focus = res.get("exam_focus") if isinstance(res.get("exam_focus"), list) else []
        revision_questions = res.get("revision_questions") if isinstance(res.get("revision_questions"), list) else []
        structured_points = [str(x) for x in key_points]
        if outline:
            structured_points += ["CHAPTER OUTLINE"] + [f"{x.get('heading', 'Section')}: {x.get('explanation', '')}" for x in outline if isinstance(x, dict)]
        if terms:
            structured_points += ["KEY TERMS"] + [f"{x.get('term', '')}: {x.get('definition', '')}" for x in terms if isinstance(x, dict)]
        if exam_focus:
            structured_points += ["EXAM FOCUS"] + [str(x) for x in exam_focus]
        if revision_questions:
            structured_points += ["SELF-TEST QUESTIONS"] + [f"{i+1}. {q}" for i, q in enumerate(revision_questions)]
        raw_subj = request.form.get("subject", "").strip()[:100]
        norm_subj = canonical_subject(raw_subj) or raw_subj
        kind = "handout" if request.form.get("kind") == "handout" else "notes"
        src = Source.query.filter_by(filename=f.filename[:200], subject=norm_subj, kind=kind).first()
        if src:
            src.text = text
            src.summary = res["summary"]
            src.points = "\n".join(str(x) for x in structured_points if str(x).strip())
            src.engine = res["source"]
        else:
            src = Source(filename=f.filename[:200], kind=kind,
                         subject=norm_subj, text=text, summary=res["summary"],
                         points="\n".join(str(x) for x in structured_points if str(x).strip()), engine=res["source"])
            db.session.add(src)
        add_subject(src.subject)
        db.session.commit()
        added_deadlines = 0
        if src.kind == "handout":
            try:
                syllabus = ai_agent.analyze_syllabus_files(agent_files([src]))
                for d in (syllabus.get("deadlines") or [])[:10]:
                    dl = str(d.get("deadline") or "").strip()
                    label = str(d.get("label") or "").strip()
                    d_subj = canonical_subject(d.get("subject") or src.subject) or src.subject or "General"
                    if dl and label and re.fullmatch(r"20\d{2}-\d{2}-\d{2}", dl):
                        title = f"{d_subj}: {label}"[:200]
                        if not Task.query.filter_by(title=title).first():
                            db.session.add(Task(title=title, subject=d_subj, category="Academic", priority="High", due_at=dl))
                            added_deadlines += 1
                db.session.commit()
            except Exception as err:
                print("Handout deadline fallback:", err)
        flash(f"Summarised {src.filename}." + (f" Added {added_deadlines} deadline task(s)." if added_deadlines else ""))
        return redirect(url_for("buddy") + f"#src{src.id}")

    @app.post("/buddy/ask")
    def buddy_ask():
        q = request.form.get("q", "").strip()
        subj = canonical_subject(request.form.get("subject")) or ""
        sources = Source.query.all()
        if subj:
            sources = [x for x in sources if (x.subject or "").lower() == subj.lower()]
        if not Source.query.count():
            ans = {"answer": "Upload a file first."}
        elif not sources:
            ans = {"answer": f"No files are tagged with {subj} yet. Upload notes for it first."}
        else:
            ans = ai_agent.ask_notes_strict(q, agent_files(sources))
            if q:
                db.session.add(AskLog(subject=subj, question=q[:500], answer=ans["answer"][:4000]))
                db.session.commit()
        return buddy_page(question=q, answer=ans["answer"], asked_subject=subj)

    @app.post("/buddy/log/delete/<int:lid>")
    def buddy_log_delete(lid):
        row = db.session.get(AskLog, lid)
        if row:
            db.session.delete(row)
            db.session.commit()
        return redirect(request.referrer or url_for("study"))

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
        result, form = None, {"start": date.today().isoformat(), "weeks": 16, "hours": 8}
        if request.method == "POST":
            try:
                form = {"start": request.form.get("start") or form["start"],
                        "weeks": max(4, min(int(request.form.get("weeks", 16)), 30)),
                        "hours": max(2, min(float(request.form.get("hours", 8)), 30))}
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


    # ---------------- Subjects + timetable ----------------
    def go_back(default="timetable"):
        return redirect(request.form.get("next") or url_for(default))

    @app.post("/subjects/add")
    def subject_add():
        name = request.form.get("name", "").strip()
        if not name:
            flash("Type a subject name first.")
        elif canonical_subject(name):
            flash(f"{name} is already in your subjects.")
        else:
            add_subject(name)
            db.session.commit()
            flash(f"Added {name}.")
        return go_back()

    @app.post("/subjects/delete/<int:sid>")
    def subject_delete(sid):
        sub = db.session.get(Subject, sid)
        if sub:
            TimetableSlot.query.filter(db.func.lower(TimetableSlot.subject) == sub.name.lower()).delete(synchronize_session=False)
            db.session.delete(sub)
            db.session.commit()
            flash(f"Removed {sub.name}. Its past study history is kept.")
        return go_back()

    @app.get("/timetable")
    def timetable():
        sync_timetable_reminders()  # also seeds reminders for timetables already saved in older databases
        slots = TimetableSlot.query.order_by(TimetableSlot.day, TimetableSlot.start).all()
        week = [{"name": FULL_DAYS[i], "slots": [x for x in slots if x.day == i]} for i in range(7)]
        prefs = get_prefs()
        return render_template("timetable.html", week=week, subs=Subject.query.order_by(Subject.name).all(),
                               full_days=FULL_DAYS, term_start=prefs.get("term_start", ""),
                               term_end=prefs.get("term_end", ""))

    @app.post("/timetable/upload")
    def timetable_upload():
        f = request.files.get("timetable_file")
        ext = os.path.splitext(f.filename)[1].lower() if f and f.filename else ""
        if not f or ext not in ALLOWED:
            flash("Upload a PDF, CSV/TSV, Word document, PowerPoint, text file, or image timetable.")
            return redirect(url_for("timetable"))
        path = os.path.join(upload_dir, uuid.uuid4().hex + "_" + secure_filename(f.filename or "timetable" + ext))
        f.save(path)
        try:
            res = ai_agent.extract_timetable_from_file(path, f.filename)
        except Exception as err:
            flash(f"Could not read timetable ({err.__class__.__name__}).")
            return redirect(url_for("timetable"))
        finally:
            if os.path.exists(path):
                os.remove(path)
        slots = res.get("slots") or []
        if not slots:
            flash(res.get("error") or "I couldn't reliably identify class days and times. Try a clearer timetable file.")
            return redirect(url_for("timetable"))
        if request.form.get("replace") == "on":
            TimetableSlot.query.delete()
            db.session.flush()
        existing = list(TimetableSlot.query.all())
        added, skipped = 0, 0
        for item in slots:
            subj = canonical_subject(item["subject"]) or item["subject"]
            add_subject(subj)
            overlap = any(x.day == item["day"] and x.start < item["end"] and item["start"] < x.end for x in existing)
            duplicate = any(
                x.day == item["day"] and x.start == item["start"] and x.end == item["end"] and x.subject.lower() == subj.lower()
                for x in existing
            )
            if overlap or duplicate:
                skipped += 1
                continue
            row = TimetableSlot(day=item["day"], start=item["start"], end=item["end"],
                                subject=subj, kind=item["kind"], room=item["room"])
            db.session.add(row)
            existing.append(row)
            added += 1
        db.session.commit()
        sync_timetable_reminders()
        flash(f"Imported {added} class slot(s) from {f.filename}. {skipped} overlapping or duplicate slot(s) skipped. Calendar entries and 15-minute class reminders have been refreshed.")
        return redirect(url_for("timetable"))

    @app.post("/timetable/clear")
    def timetable_clear():
        TimetableSlot.query.delete()
        db.session.commit()
        sync_timetable_reminders()
        flash("Cleared all timetable classes and refreshed reminders.")
        return redirect(url_for("timetable"))

    @app.post("/timetable/add")
    def timetable_add():
        try:
            day = int(request.form.get("day"))
            start, end = request.form.get("start", ""), request.form.get("end", "")
            planner_engine.to_min(start, -1)
            ok = 0 <= day <= 6 and len(start) == 5 and len(end) == 5 and start < end
        except (TypeError, ValueError):
            ok = False
        subj = canonical_subject(request.form.get("subject"))
        if not ok:
            flash("Check the day and times. The class must end after it starts.")
        elif not subj:
            flash("Pick one of your subjects (add it below first).")
        elif any(x.day == day and x.start < end and start < x.end for x in TimetableSlot.query.all()):
            flash("That overlaps another class on the same day.")
        else:
            db.session.add(TimetableSlot(day=day, start=start, end=end, subject=subj,
                                         kind=request.form.get("kind", "Lecture")[:30],
                                         room=request.form.get("room", "").strip()[:60]))
            db.session.commit()
            sync_timetable_reminders()
            flash(f"Added {subj} on {FULL_DAYS[day]}; calendar and class reminders updated.")
        return redirect(url_for("timetable"))

    @app.post("/timetable/delete/<int:tid>")
    def timetable_delete(tid):
        row = db.session.get(TimetableSlot, tid)
        if row:
            db.session.delete(row)
            db.session.commit()
            sync_timetable_reminders()
        return redirect(url_for("timetable"))

    @app.post("/timetable/term")
    def timetable_term():
        for key in ("term_start", "term_end"):
            val = request.form.get(key, "")
            try:
                if val:
                    date.fromisoformat(val)
                set_pref(key, val)
            except ValueError:
                flash("Dates must look like 2026-08-01.")
        db.session.commit()
        sync_timetable_reminders()
        flash("Term dates saved. Calendar and class reminders refreshed for the term.")
        return redirect(url_for("timetable"))

    # ---------------- Quiz + flashcard folders ----------------
    def attempt_stats(set_ids):
        out = {i: {"n": 0, "best": None, "last": None} for i in set_ids}
        for a in StudyAttempt.query.filter(StudyAttempt.set_id.in_(set_ids or [0])).order_by(StudyAttempt.id).all():
            pct = round(a.score / a.total * 100) if a.total else 0
            o = out[a.set_id]
            o["n"] += 1
            o["last"] = pct
            o["best"] = pct if o["best"] is None else max(o["best"], pct)
        return out

    @app.get("/study")
    def study():
        subs = subject_names()
        sets = StudySet.query.order_by(StudySet.id.desc()).all()
        stats = attempt_stats([x.id for x in sets])
        folders = []
        for name in subs:
            mine = [x for x in sets if x.subject.lower() == name.lower()]
            bests = [stats[x.id]["best"] for x in mine if x.kind == "quiz" and stats[x.id]["best"] is not None]
            folders.append({"name": name, "quizzes": sum(1 for x in mine if x.kind == "quiz"),
                            "decks": sum(1 for x in mine if x.kind == "flash"),
                            "best": max(bests) if bests else None, "last": mine[0].created_at[:10] if mine else ""})
        recent = [{"set": x, "st": stats[x.id]} for x in sets[:6]]
        return render_template("study.html", folders=folders, subjects=subs, recent=recent,
                               asks=AskLog.query.order_by(AskLog.id.desc()).limit(6).all())

    @app.get("/study/folder")
    def study_folder():
        subj = canonical_subject(request.args.get("s"))
        if not subj:
            return redirect(url_for("study"))
        sets = StudySet.query.filter(db.func.lower(StudySet.subject) == subj.lower()).order_by(StudySet.id.desc()).all()
        stats = attempt_stats([x.id for x in sets])
        rows = [{"set": x, "st": stats[x.id], "count": len(json.loads(x.payload or "[]"))} for x in sets]
        asks = AskLog.query.filter(db.func.lower(AskLog.subject) == subj.lower()).order_by(AskLog.id.desc()).limit(30).all()
        return render_template("study_folder.html", subject=subj, quizzes=[r for r in rows if r["set"].kind == "quiz"],
                               decks=[r for r in rows if r["set"].kind == "flash"], asks=asks)

    @app.get("/study/set/<int:sid>")
    def study_set(sid):
        row = db.session.get(StudySet, sid)
        if not row:
            return redirect(url_for("study"))
        attempts = StudyAttempt.query.filter_by(set_id=sid).order_by(StudyAttempt.id.desc()).limit(8).all()
        return render_template("study_set.html", s=row, items=json.loads(row.payload or "[]"), attempts=attempts)

    @app.post("/study/delete/<int:sid>")
    def study_delete(sid):
        row = db.session.get(StudySet, sid)
        subj = row.subject if row else ""
        if row:
            StudyAttempt.query.filter_by(set_id=sid).delete()
            db.session.delete(row)
            db.session.commit()
        return redirect(url_for("study_folder", s=subj) if subj else url_for("study"))

    @app.post("/api/study/attempt")
    def study_attempt():
        d = request.get_json(silent=True) or {}
        try:
            sid, score, total = int(d.get("set_id")), int(d.get("score")), int(d.get("total"))
        except (TypeError, ValueError):
            return jsonify({"error": "Bad attempt"}), 400
        if not db.session.get(StudySet, sid) or total < 1 or not 0 <= score <= total:
            return jsonify({"error": "Bad attempt"}), 400
        db.session.add(StudyAttempt(set_id=sid, score=score, total=total))
        db.session.commit()
        rows = StudyAttempt.query.filter_by(set_id=sid).all()
        best = max(round(a.score / a.total * 100) for a in rows)
        return jsonify({"success": True, "attempts": len(rows), "best": best})

    # ---------------- Smart calendar feed ----------------
    def kind_of_event(e):
        if (e.source or "").startswith("planner:rev"):
            return "Revision"
        if (e.source or "").startswith("planner:"):
            return "Study plan"
        return KIND_OF_CATEGORY.get(e.category, e.category if e.category in COLORS else "Personal")

    def term_range():
        prefs = get_prefs()
        out = []
        for k in ("term_start", "term_end"):
            try:
                out.append(date.fromisoformat(prefs.get(k, "")))
            except ValueError:
                out.append(None)
        return out

    def calendar_items(start, end):
        items = []

        def add(day, **kw):
            kw["date"] = day.isoformat()
            kw["color"] = COLORS.get(kw["kind"], "#94a3b8")
            kw.setdefault("start", "")
            kw.setdefault("end", "")
            kw.setdefault("detail", "")
            kw.setdefault("done", False)
            items.append(kw)

        lo, hi = start.isoformat(), (end + timedelta(days=1)).isoformat()
        for e in Event.query.filter(Event.start_at < hi).all():
            if (e.source or "").startswith("planner:"):
                continue
            try:
                ev_start = datetime.fromisoformat(e.start_at)
                ev_end = datetime.fromisoformat(e.end_at) if e.end_at else ev_start
            except ValueError:
                continue
            if ev_end.date() < start or ev_start.date() > end:
                continue
            multi = ev_end.date() > ev_start.date()
            day = max(ev_start.date(), start)
            while day <= min(ev_end.date(), end):
                add(day, id=e.id, source="event", title=e.title, kind=kind_of_event(e), detail=e.description or "",
                    start="" if multi else e.start_at[11:16], end="" if multi else (e.end_at or "")[11:16],
                    span=multi)
                day += timedelta(days=1)
        for t in Task.query.filter(Task.due_at.isnot(None), Task.due_at >= lo, Task.due_at < hi).all():
            add(date.fromisoformat(t.due_at[:10]), id=t.id, source="task", title="Due: " + t.title,
                kind="Exam / Deadline", detail=f"{t.subject} · {t.priority} priority",
                start=t.due_at[11:16], done=t.status == "Completed")
        t_start, t_end = term_range()
        slots = TimetableSlot.query.all()
        day = start
        while day <= end:
            if (not t_start or day >= t_start) and (not t_end or day <= t_end):
                for x in slots:
                    if x.day == day.weekday():
                        add(day, id=x.id, source="class", title=f"{x.subject} {x.kind}", kind="Class",
                            start=x.start, end=x.end, detail=x.room)
            day += timedelta(days=1)
        fc = get_call()
        if fc.enabled:
            day = start
            while day <= end:
                if str(day.weekday()) in fc.days.split(","):
                    add(day, id=fc.id, source="call", title=f"Call {fc.name}", kind="Family", start=fc.time)
                day += timedelta(days=1)
        items.sort(key=lambda i: (i["date"], i["start"] or "00:00"))
        return items

    @app.get("/api/calendar")
    def api_calendar():
        try:
            start, end = date.fromisoformat(request.args["start"]), date.fromisoformat(request.args["end"])
        except (KeyError, ValueError):
            return jsonify({"error": "start and end dates are required (YYYY-MM-DD)"}), 400
        if (end - start).days > 70:
            return jsonify({"error": "Range too long"}), 400
        sync_timetable_reminders()  # maintain the rolling class-alert window as the calendar is used
        return jsonify({"items": calendar_items(start, end), "legend": [{"kind": k, "color": c} for k, c in LEGEND]})

    # ---------------- AI day planner ----------------
    def study_streak():
        days = {(x.session_date or "")[:10] for x in StudySession.query.filter(StudySession.minutes > 0).all()}
        d, n = date.today(), 0
        if d.isoformat() not in days:
            d -= timedelta(days=1)
        while d.isoformat() in days:
            n += 1
            d -= timedelta(days=1)
        return n

    def day_context(d, data):
        prefs = get_prefs()
        subs = subject_names()
        t_start, t_end = term_range()
        in_term = (not t_start or d >= t_start) and (not t_end or d <= t_end)
        classes = [{"start": x.start, "end": x.end, "subject": x.subject, "room": x.room, "kind": x.kind}
                   for x in TimetableSlot.query.filter_by(day=d.weekday()).order_by(TimetableSlot.start).all()] if in_term else []
        events, scheduled_blocks, week_focus = [], [], {}
        for e in Event.query.filter(Event.start_at < (d + timedelta(days=1)).isoformat()).all():
            try:
                s_dt = datetime.fromisoformat(e.start_at)
                e_dt = datetime.fromisoformat(e.end_at) if e.end_at else s_dt
            except ValueError:
                continue
            if not (s_dt.date() <= d <= e_dt.date()):
                continue
            if (e.source or "").startswith("planner:"):
                for line in (e.description or "").splitlines():
                    if " — " in line:
                        sj, tp = line.split(" — ", 1)
                        week_focus.setdefault(sj, []).append(tp)
            elif (e.source or "").startswith("sched:") and s_dt.date() == d:
                raw_subj = e.title.split(": ", 1)[0].strip() if ": " in e.title else ""
                subj = canonical_subject(raw_subj) or raw_subj
                scheduled_blocks.append({
                    "start": e.start_at[11:16],
                    "end": (e.end_at or "")[11:16],
                    "title": e.title,
                    "subject": subj,
                    "detail": e.description or "Scheduled in Study Hub",
                })
            elif s_dt.date() == d and e_dt.date() == d:
                events.append({"start": e.start_at[11:16], "end": (e.end_at or "")[11:16], "title": e.title, "category": e.category})
        fc = get_call()
        call = {"time": fc.time, "name": fc.name} if fc.enabled and str(d.weekday()) in fc.days.split(",") else None
        tasks = []
        for t in Task.query.filter(Task.status != "Completed").all():
            try:
                due = date.fromisoformat(t.due_at[:10]) if t.due_at else None
            except ValueError:
                due = None
            tasks.append({"id": t.id, "title": t.title, "subject": canonical_subject(t.subject) or t.subject,
                          "priority": t.priority, "due": due, "category": t.category})
        recent = {}
        since = (d - timedelta(days=7)).isoformat()
        for x in StudySession.query.filter(StudySession.session_date >= since).all():
            recent[x.subject] = recent.get(x.subject, 0) + (x.minutes or 0)
        hobbies = [{"title": g.title, "ratio": g.progress / max(1, g.target)} for g in Goal.query.filter_by(completed=False).all()]
        flash_subjects = sorted({x.subject for x in StudySet.query.filter_by(kind="flash").all()})
        today = date.today()
        try:
            cap = float(data.get("available_hours") or 0) * 60 or None
        except ValueError:
            cap = None
        focus_pref = "".join(c for c in prefs.get("focus_length", "25") if c.isdigit())[:2] or "25"
        brk_pref = "".join(c for c in prefs.get("break_length", "5") if c.isdigit())[:2] or "5"
        now = datetime.now()
        return {"date": d, "now_min": now.hour * 60 + now.minute if d == today else None,
                "wake": prefs.get("wake_time", "07:00"), "sleep": prefs.get("sleep_time", "22:30"),
                "study_time": prefs.get("study_time", "Flexible"), "focus": int(focus_pref), "brk": int(brk_pref),
                "cap_minutes": cap, "mood": data.get("mood") if data.get("mood") in ("low", "ok", "great") else None,
                "classes": classes, "events": events, "scheduled_blocks": scheduled_blocks, "call": call, "tasks": tasks, "recent": recent,
                "subjects": subs, "flash_subjects": flash_subjects, "hobbies": hobbies, "week_focus": week_focus}

    @app.post("/api/ai-plan")
    def ai_plan():
        data = request.get_json(silent=True) or {}
        try:
            d = date.fromisoformat(data.get("date") or "")
        except ValueError:
            d = date.today()
        ctx = day_context(d, data)
        name = get_prefs().get("name", "")
        result = planner_engine.build_day_plan(ctx)
        label = "today" if d == date.today() else d.strftime("%A %d %b")
        text = planner_engine.plan_to_text(result, name, label)
        first = next((b["title"] for b in result["blocks"] if b["type"] in ("study", "review") and not b["past"]), "")
        coach = ai_agent.generate_coach_note({
            "name": name, "mood": ctx["mood"], "study_minutes": result["summary"]["study_minutes"],
            "classes": result["summary"]["classes"], "first_target": first, "streak": study_streak(),
            "schedule": text, "note_from_student": str(data.get("note", ""))[:300]})
        return jsonify({"date": d.isoformat(), "day_label": label, "blocks": result["blocks"],
                        "overflow": result["overflow"], "summary": result["summary"], "coach": coach["note"],
                        "source": coach["source"], "plan": text, "has_subjects": bool(ctx["subjects"]),
                        "has_timetable": bool(ctx["classes"]), "streak": study_streak()})

    import study_hub
    study_hub.init_hub(app, db, {"Event": Event, "Preference": Preference, "Source": Source, "Subject": Subject,
        "Slot": TimetableSlot, "StudySet": StudySet, "add_subject": add_subject, "sync": sync_timetable_reminders})

    return {"subject_names": subject_names, "get_call": get_call, "canonical_subject": canonical_subject}
