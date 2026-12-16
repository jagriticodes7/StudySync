"""Study Hub: planner/timetable import, per-student syllabus scheduler, subject/chapter/topic folders,
and quizzes/flashcards built from study material (SM) only, never from the CHO (course handout)."""
import json, os, random, re, tempfile, uuid
from datetime import date, datetime, timedelta
from flask import flash, redirect, render_template, request, url_for
import ai_agent

DATE = re.compile(r"(\d{1,2}-[A-Z][a-z]{2}-\d{4})(?:\s+[A-Z]+DAY)?")
WEEKDAY_PREFIX = re.compile(
    r"^(?:MONDAY|TUESDAY|WEDNESDAY|THURSDAY|FRIDAY|SATURDAY|SUNDAY|MON|TUE|WED|THU|FRI|SAT|SUN)\b[\s:,-]*",
    re.I,
)
SKIP_PLANNER_ITEMS = {
    "", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday",
    "mon", "tue", "wed", "thu", "fri", "sat", "sun", "holiday", "no classes", "weekend", "off", "-",
}
DEFAULTS = {"wd": 2.0, "we": 4.0, "free": "17:30", "weekend": "10:00", "sleep": "22:30", "block": 45, "rest": "", "weak": ""}


def parse_planner(text):
    parts = DATE.split(text)[1:]
    for raw, body in zip(parts[::2], parts[1::2]):
        try:
            day = datetime.strptime(raw, "%d-%b-%Y").date()
        except ValueError:
            continue
        for item in re.split(r"\n|,", body):
            item = WEEKDAY_PREFIX.sub("", item.strip()).strip(" -:")
            if not item or item.lower() in SKIP_PLANNER_ITEMS or len(item) < 3:
                continue
            m = re.match(r"(.+?)(?::| - )\s*(.+)", item)
            if m:
                subj = WEEKDAY_PREFIX.sub("", m[1]).strip(" -:")
                title = m[2].strip()
            else:
                parts_w = item.split(None, 1)
                subj = parts_w[0].strip(" -:")
                title = parts_w[1].strip() if len(parts_w) > 1 else item
            if not subj or subj.lower() in SKIP_PLANNER_ITEMS or not title or title.lower() in SKIP_PLANNER_ITEMS:
                continue
            yield day, subj[:100], title[:200]


def parse_timetable(path, filename="timetable.pdf"):
    return ai_agent.extract_timetable_from_file(path, filename).get("slots") or []

def facts(text):
    """Real 'term: meaning' pairs only, so headings and admin lines never become questions."""
    found = {}
    for line in text.splitlines():
        line = re.sub(r"^[\s•*\-\d.)]+", "", line).strip()
        m = re.match(r"([A-Za-z][\w ()/+\-]{2,45}?)\s*(?::| - | is defined as | refers to )\s*(.{20,240})$", line)
        if m and not re.search(r"marks|credit|weightage|outcome|unit|module|week|faculty|email", m[1], re.I):
            found.setdefault(m[1].strip(), m[2].strip())
    return list(found.items())

def make_items(kind, text, count):
    shape = ('{"items":[{"front":"","back":""}]}' if kind == "flash" else
             '{"items":[{"question":"","options":["","","",""],"correct_answer":"","explanation":""}]}')
    res = ai_agent._call_gemini_json_or_text(
        f"Using ONLY this study material, write {count} exam-quality {'flashcards' if kind == 'flash' else 'MCQs'} that test "
        f"understanding and application, not copied sentences. For flashcards: one idea per card, front is a clear question under 18 words, "
        f"back is a plain-language answer under 35 words; skip admin details like marks or faculty. correct_answer must equal one option. Return JSON {shape}\n\n{text[:30000]}",
        expect_json=True)
    if isinstance(res, dict):
        good = [x for x in res.get("items") or [] if isinstance(x, dict) and (
            (x.get("front") and x.get("back")) if kind == "flash" else x.get("correct_answer") in (x.get("options") or []))]
        if good:
            return good[:count]
    pairs = facts(text)
    random.shuffle(pairs)
    if kind == "flash":
        return [{"front": f"What is {t}?", "back": d if len(d) <= 180 else d[:180].rsplit(" ", 1)[0] + "…"} for t, d in pairs[:count]]
    items = []
    for term, meaning in pairs[:count]:
        others = [t for t, _ in pairs if t != term]
        if len(others) < 3:
            break
        options = random.sample(others, 3) + [term]
        random.shuffle(options)
        masked = re.sub(re.escape(term), "this", meaning, flags=re.I)
        items.append({"type": "mcq", "question": f"Which term matches this? {masked}", "options": options,
                      "correct_answer": term, "explanation": f"{term}: {meaning}"})
    return items

def mins(value):
    h, m = value.split(":")
    return int(h) * 60 + int(m)

def build_schedule(prefs, evals, topics, classes, today):
    """evals: (date, subject, title). topics: (subject, label). classes: (weekday, end)."""
    weak = [w.strip().lower() for w in prefs["weak"].split(",") if w.strip()]
    jobs = []
    for due, subj, title in evals:
        if due <= today:
            continue
        need = 6 if re.search("end ?term|exam|test", title, re.I) else 4 if re.search("project|final", title, re.I) else 2
        if subj.lower() in weak:
            need = round(need * 1.5)
        jobs.append(dict(due=due, subj=subj, title=title, need=need, done=0))
    queue, sessions, day = list(topics), [], today
    end = max([j["due"] for j in jobs] + [today + timedelta(days=14)])
    while day < end:
        weekend = day.weekday() >= 5
        if str(day.weekday()) != prefs["rest"]:
            clock = mins(prefs["weekend"] if weekend else prefs["free"])
            if not weekend:  # one hour to travel and eat after the last class
                clock = max([clock] + [mins(e) + 60 for d, e in classes if d == day.weekday()])
            left, today_count = int(float(prefs["we" if weekend else "wd"]) * 60), {}
            block = int(prefs["block"])
            while left >= block and clock + block <= mins(prefs["sleep"]):
                open_jobs = [j for j in jobs if 0 < (j["due"] - day).days <= 10 and j["done"] < j["need"]]
                if open_jobs:
                    job = max(open_jobs, key=lambda j: (j["need"] - j["done"]) / (j["due"] - day).days / (1 + today_count.get(j["subj"], 0)))
                    job["done"] += 1
                    subj, label = job["subj"], f"{job['title']} prep {job['done']}/{job['need']} (due {job['due']:%d %b})"
                elif queue:
                    subj, label = queue.pop(0)
                else:
                    break
                today_count[subj] = today_count.get(subj, 0) + 1
                sessions.append((day, clock, clock + block, subj, label))
                clock, left = clock + block + 15, left - block
        day += timedelta(days=1)
    short = [f"{j['subj']} {j['title']} ({j['done']}/{j['need']})" for j in jobs if j["done"] < j["need"]]
    return sessions, short

def init_hub(app, db, M):
    Event, Preference, Source, Subject = M["Event"], M["Preference"], M["Source"], M["Subject"]
    Slot, StudySet, add_subject, sync = M["Slot"], M["StudySet"], M["add_subject"], M["sync"]

    class Folder(db.Model):  # source_id empty = the folder itself
        id = db.Column(db.Integer, primary_key=True)
        subject = db.Column(db.String(100), nullable=False)
        chapter = db.Column(db.String(120), default="")
        topic = db.Column(db.String(120), default="")
        source_id = db.Column(db.Integer)

    with app.app_context():
        db.create_all()

    def prefs():
        saved = {p.key[4:]: p.value for p in Preference.query.filter(Preference.key.like("hub_%"))}
        return {**DEFAULTS, **saved}

    def folder(subj, chapter, topic):
        row = Folder.query.filter_by(subject=subj, chapter=chapter, topic=topic, source_id=None).first()
        if not row:
            db.session.add(Folder(subject=subj, chapter=chapter, topic=topic))

    def read_upload(field):
        f = request.files.get(field)
        if not f or not f.filename:
            return None
        ext = os.path.splitext(f.filename)[1].lower()
        path = os.path.join(tempfile.gettempdir(), uuid.uuid4().hex + ext)
        f.save(path)
        try:
            if field == "timetable":
                res = ai_agent.extract_timetable_from_file(path, f.filename)
                return f.filename[:200], "", res.get("slots") or [], res.get("error") or ""
            text = ai_agent.extract_text_from_upload(path, f.filename)["extracted_text"]
            return f.filename[:200], text, [], ""
        except Exception as err:
            flash(f"Couldn't read {f.filename} ({err.__class__.__name__}).")
            return None
        finally:
            if os.path.exists(path):
                os.remove(path)

    @app.get("/hub")
    def hub():
        tree, names = {}, {s.id: s.filename for s in Source.query}
        for r in Folder.query.order_by(Folder.subject, Folder.chapter, Folder.topic):
            key = (r.chapter, r.topic)
            entry = tree.setdefault(r.subject, {}).setdefault(key, {"id": r.id, "files": []})
            if r.source_id is None:
                entry["id"] = r.id
            if r.source_id in names and names[r.source_id] not in entry["files"]:
                entry["files"].append(names[r.source_id])
        scheduled = Event.query.filter(Event.source.like("sched:%")).order_by(Event.start_at).limit(20).all()
        evals = Event.query.filter(Event.source.like("acad:%")).order_by(Event.start_at).all()
        return render_template(
            "hub.html",
            tree=tree,
            p=prefs(),
            subjects=[s.name for s in Subject.query.order_by(Subject.name)],
            scheduled=scheduled,
            eval_count=len(evals),
        )

    @app.post("/hub/import")
    def hub_import():
        planner, table = read_upload("planner"), read_upload("timetable")
        if planner:
            rows = list(parse_planner(planner[1]))
            if rows:
                Event.query.filter(Event.source.like("acad:%")).delete(synchronize_session=False)
                for day, subj, title in rows:
                    add_subject(subj)
                    db.session.add(Event(title=f"{subj}: {title}"[:200], category="Exam", description=subj,
                                         start_at=f"{day}T09:00", end_at=f"{day}T10:00", source="acad:planner"))
                flash(f"Added {len(rows)} evaluations to your calendar.")
            else:
                flash("No dated evaluations found in that planner.")
        if table:
            slots, err = table[2], table[3]
            if slots:
                Slot.query.delete()
                for s in slots:
                    add_subject(s["subject"])
                    db.session.add(Slot(**s))
                flash(f"Imported {len(slots)} class slot(s) to your timetable from {table[0]}.")
            else:
                flash(err or "No timetable classes found. Upload a PDF, CSV, DOCX, PPTX, or text timetable.")
        db.session.commit()
        if table and table[2]:
            sync()
        return redirect(url_for("hub"))

    @app.post("/hub/schedule")
    def hub_schedule():
        for key, default in DEFAULTS.items():
            value = request.form.get(key, "").strip() or str(default)
            item = Preference.query.filter_by(key="hub_" + key).first() or Preference(key="hub_" + key)
            item.value = value
            db.session.add(item)
        db.session.commit()
        evals = []
        for e in Event.query.filter(Event.source.like("acad:%")):
            subj = WEEKDAY_PREFIX.sub("", (e.description or "").strip()).strip()
            title = e.title.split(": ", 1)[-1].strip()
            if not subj or subj.lower() in SKIP_PLANNER_ITEMS or not title or title.lower() in SKIP_PLANNER_ITEMS:
                continue
            evals.append((date.fromisoformat(e.start_at[:10]), subj, title))
        topics = [(r.subject, "Learn " + " / ".join(x for x in (r.chapter, r.topic) if x))
                  for r in Folder.query.filter(Folder.source_id.is_(None), Folder.chapter != "")]
        sessions, short = build_schedule(prefs(), evals, topics, [(s.day, s.end) for s in Slot.query], date.today() + timedelta(days=1))
        Event.query.filter(Event.source.like("sched:%")).delete(synchronize_session=False)
        for day, a, b, subj, label in sessions:
            db.session.add(Event(title=f"{subj}: {label}"[:200], category="Study plan", description=label, source="sched:hub",
                                 start_at=f"{day}T{a//60:02d}:{a%60:02d}", end_at=f"{day}T{b//60:02d}:{b%60:02d}"))
        db.session.commit()
        flash(f"Put {len(sessions)} study sessions on your calendar.")
        if short:
            flash("Not enough time to fully cover: " + "; ".join(short[:6]))
        return redirect(url_for("hub"))

    @app.post("/hub/schedule/clear")
    def hub_schedule_clear():
        Event.query.filter(Event.source.like("sched:%")).delete(synchronize_session=False)
        db.session.commit()
        flash("Cleared scheduled study sessions.")
        return redirect(url_for("hub"))

    @app.post("/hub/folder")
    def hub_folder():
        subj, chapter, topic = (request.form.get(k, "").strip()[:100] for k in ("subject", "chapter", "topic"))
        if not subj:
            flash("Name the subject first.")
            return redirect(url_for("hub"))
        add_subject(subj)
        folder(subj, chapter, topic)
        kind = request.form.get("kind", "notes")
        got = read_upload("file")
        if got and got[1]:
            existing = Source.query.filter_by(filename=got[0], subject=subj, kind=kind).first()
            if existing:
                existing.text = got[1]
                src = existing
            else:
                src = Source(filename=got[0], subject=subj, text=got[1], kind=kind)
                db.session.add(src)
                db.session.flush()
            if kind == "handout":  # CHO: only creates real chapter folders for the scheduler
                topics = ai_agent.analyze_syllabus_files([{"filename": got[0], "extracted_text": got[1], "subject_tag": subj}]).get("topics") or []
                seen_chaps = set()
                for t in topics[:20]:
                    chap = (t.get("chapter_title") or t.get("topic_name") or "").strip()[:120]
                    if chap and chap.lower() != "core topics" and chap.lower() not in seen_chaps and not ai_agent._is_boilerplate_line(chap):
                        seen_chaps.add(chap.lower())
                        folder(subj, chap, "")
            else:
                if not Folder.query.filter_by(subject=subj, chapter=chapter, topic=topic, source_id=src.id).first():
                    db.session.add(Folder(subject=subj, chapter=chapter, topic=topic, source_id=src.id))
        db.session.commit()
        flash(f"Saved folder for {subj}.")
        return redirect(url_for("hub"))

    @app.post("/hub/folder/delete/<int:fid>")
    def hub_folder_delete(fid):
        row = db.session.get(Folder, fid)
        if row:
            Folder.query.filter_by(subject=row.subject, chapter=row.chapter, topic=row.topic).delete(synchronize_session=False)
            db.session.commit()
            flash(f"Removed folder {row.subject} / {row.chapter or 'General'}.")
        return redirect(url_for("hub"))

    @app.post("/study/generate")
    def study_generate():
        f = request.form
        subj, chapter, topic = f.get("subject", ""), f.get("chapter", "").strip(), f.get("topic", "").strip()
        kind = "flash" if f.get("kind") == "flash" else "quiz"
        q = Folder.query.filter(Folder.subject == subj, Folder.source_id.isnot(None))
        if chapter:
            q = q.filter(Folder.chapter == chapter)
        if topic:
            q = q.filter(Folder.topic == topic)
        ids = [r.source_id for r in q]
        sources = Source.query.filter(Source.kind != "handout", Source.id.in_(ids) if ids else Source.subject == subj).all()
        if chapter and not ids:
            sources = []
        items = make_items(kind, "\n".join(s.text for s in sources), max(3, min(f.get("count", 10, type=int), 30)))
        if not items:
            flash("Not enough study material here. Add notes with definitions, or set GEMINI_API_KEY for AI questions.")
            return redirect(url_for("hub"))
        row = StudySet(kind=kind, subject=subj, chapter=chapter, payload=json.dumps(items),
                       title=f"{'Quiz' if kind == 'quiz' else 'Flashcards'}: {topic or chapter or 'all topics'} ({len(items)})")
        db.session.add(row)
        db.session.commit()
        return redirect(url_for("study_set", sid=row.id))
