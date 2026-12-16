"""
planner_engine.py - StudySync daily plan engine (pure Python, no database access).

Builds a realistic, time-blocked day around things that CANNOT move
(timetable classes, calendar events, family call, meals) and then fills the free gaps with
study work ranked by deadline urgency, priority and how long a subject has been neglected.

Input is a plain dict (see build_day_plan) so it is easy to test and the AI layer can
add a friendly coach note on top without being allowed to move any times.
"""
from datetime import date as _date

PRIORITY_W = {"High": 3, "Medium": 2, "Low": 1}
BANDS = {"Morning": (6 * 60, 12 * 60), "Afternoon": (12 * 60, 17 * 60), "Evening": (17 * 60, 22 * 60)}
MIN_BLOCK = 20  # never schedule a study block shorter than this (minutes)

TYPE_ICONS = {
    "class": "🎓", "event": "📌", "study": "📖", "review": "🔁", "flash": "🃏", "break": "☕",
    "meal": "🍽", "family": "📞", "hobby": "🎨", "rest": "🌙",
}


def to_min(value, default):
    """'HH:MM' -> minutes since midnight."""
    try:
        h, m = str(value).split(":")[:2]
        return max(0, min(int(h) * 60 + int(m), 24 * 60 - 1))
    except Exception:
        return default


def fmt(minutes):
    minutes = max(0, min(int(minutes), 24 * 60))
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _overlaps(a_s, a_e, b_s, b_e):
    return a_s < b_e and b_s < a_e


def _urgency(due_date, today):
    """Higher = more urgent. due_date is a date or None."""
    if not due_date:
        return 0.0
    days = (due_date - today).days
    if days < 0:
        return 6.0
    if days == 0:
        return 5.0
    if days == 1:
        return 4.5
    if days <= 3:
        return 3.0
    if days <= 7:
        return 1.5
    return 0.3


def _block(start, end, kind, title, subject="", detail="", task_id=None, fixed=False):
    return {"start": fmt(start), "end": fmt(end), "_s": start, "_e": end, "type": kind,
            "icon": TYPE_ICONS.get(kind, "•"), "title": title, "subject": subject,
            "detail": detail, "task_id": task_id, "minutes": end - start, "fixed": fixed}


def build_day_plan(ctx):
    """
    ctx keys (all optional except date):
      date: datetime.date          now_min: int|None (minutes since midnight if date is today)
      wake, sleep: 'HH:MM'         study_time: Morning|Afternoon|Evening|Flexible
      focus, brk: ints (minutes)   cap_minutes: int|None   mood: low|ok|great|None
      classes: [{start,end,subject,room,kind}]   events: [{start,end,title,category}]
      call: {time,name}|None       tasks: [{id,title,subject,priority,due(date|None),category}]
      recent: {subject: minutes last 7 days}     subjects: [names]
      flash_subjects: [names]      hobbies: [{title, ratio}]     week_focus: {subject: [topics]}
    Returns {"blocks": [...], "overflow": [...], "summary": {...}}
    """
    today = ctx.get("date") or _date.today()
    now_min = ctx.get("now_min")
    wake = to_min(ctx.get("wake"), 7 * 60)
    sleep = to_min(ctx.get("sleep"), 22 * 60 + 30)
    if sleep <= wake + 120:
        wake, sleep = 7 * 60, 22 * 60 + 30
    focus = max(15, min(int(ctx.get("focus") or 25), 90))
    brk = max(5, min(int(ctx.get("brk") or 5), 30))
    study_time = ctx.get("study_time") if ctx.get("study_time") in BANDS else "Flexible"
    mood = ctx.get("mood")
    week_focus = ctx.get("week_focus") or {}

    cap = ctx.get("cap_minutes")
    cap = int(cap) if cap else 240
    cap = int(cap * {"low": 0.6, "great": 1.2}.get(mood, 1.0))
    cap = max(30, min(cap, 600))

    blocks = []

    # ---------- 1. fixed commitments ----------
    for c in ctx.get("classes") or []:
        s, e = to_min(c.get("start"), 9 * 60), to_min(c.get("end"), 10 * 60)
        if e <= s:
            e = s + 60
        room = f" · {c['room']}" if c.get("room") else ""
        blocks.append(_block(s, e, "class", f"{c.get('subject', 'Class')} {c.get('kind', '')}".strip(),
                             c.get("subject", ""), f"Timetable{room}", fixed=True))
    for ev in ctx.get("events") or []:
        s = to_min(ev.get("start"), 9 * 60)
        e = to_min(ev.get("end"), s + 60) if ev.get("end") else s + 60
        if e <= s:
            e = s + 60
        blocks.append(_block(s, e, "event", ev.get("title", "Event"), "", ev.get("category", ""), fixed=True))
    scheduled_blocks = ctx.get("scheduled_blocks") or []
    for sb in scheduled_blocks:
        s = to_min(sb.get("start"), 17 * 60)
        e = to_min(sb.get("end"), s + focus) if sb.get("end") else s + focus
        if e <= s:
            e = s + focus
        blocks.append(_block(s, e, "study", sb.get("title", "Study session"), sb.get("subject", ""),
                             sb.get("detail", "From your study scheduler"), fixed=True))
    call = ctx.get("call")
    if call:
        s = to_min(call.get("time"), 20 * 60)
        blocks.append(_block(s, s + 20, "family", f"Call {call.get('name', 'family')}",
                             "", "A short call keeps everyone close 💛", fixed=True))

    def free_of(s, e):
        return not any(_overlaps(s, e, b["_s"], b["_e"]) for b in blocks)

    def place_soft(kind, title, want_start, dur, detail="", latest=None):
        """Place a movable block (meal etc.) at the first free 15-min step at/after want_start."""
        latest = latest or sleep - 30
        s = want_start
        while s + dur <= latest:
            if free_of(s, s + dur):
                blocks.append(_block(s, s + dur, kind, title, detail=detail, fixed=True))
                return True
            s += 15
        return False

    # ---------- 2. meals ----------
    place_soft("meal", "Breakfast", wake + 15, 30, "Fuel up before the day starts", latest=11 * 60)
    place_soft("meal", "Lunch", 13 * 60, 45, "Step away from the screen", latest=16 * 60)
    place_soft("meal", "Dinner", 20 * 60, 45, "Eat properly, you earned it", latest=23 * 60)

    # ---------- 3. free windows ----------
    start_from = wake + 45
    if now_min is not None:
        start_from = max(start_from, ((now_min + 14) // 15) * 15)
    end_at = sleep - 45  # wind-down starts here
    busy = sorted((b["_s"], b["_e"]) for b in blocks)
    free, cursor = [], start_from
    for s, e in busy:
        if e <= cursor:
            continue
        if s > cursor and s - cursor >= MIN_BLOCK:
            free.append([cursor, min(s, end_at)])
        cursor = max(cursor, e)
    if end_at - cursor >= MIN_BLOCK:
        free.append([cursor, end_at])
    free = [w for w in free if w[1] - w[0] >= MIN_BLOCK]

    band = BANDS.get(study_time)

    def window_rank(w):
        if not band:
            return (0, w[0])
        overlap = max(0, min(w[1], band[1]) - max(w[0], band[0]))
        return (-overlap, w[0])

    def take(duration, earliest=0, latest_start=None):
        """Carve `duration` minutes out of the best free window. Returns start or None."""
        for w in sorted(free, key=window_rank):
            s = max(w[0], earliest)
            if latest_start is not None and s > latest_start:
                continue
            room = w[1] - s
            if room < MIN_BLOCK:
                continue
            d = min(duration, room)
            if d < min(duration, MIN_BLOCK + 5) and duration > MIN_BLOCK + 5:
                continue
            free.remove(w)
            if s - w[0] >= MIN_BLOCK:
                free.append([w[0], s])
            if w[1] - (s + d) >= MIN_BLOCK:
                free.append([s + d, w[1]])
            return s, d
        return None

    # ---------- 4. what to study ----------
    targets = []
    for t in ctx.get("tasks") or []:
        urg = _urgency(t.get("due"), today)
        score = PRIORITY_W.get(t.get("priority"), 2) + urg
        want = focus * 2 if (urg >= 4.5 or t.get("priority") == "High") else focus
        due = t.get("due")
        when = ""
        if due:
            d = (due - today).days
            when = "overdue" if d < 0 else "due today" if d == 0 else "due tomorrow" if d == 1 else f"due in {d} days"
        targets.append({"kind": "study", "title": t.get("title", "Task"), "subject": t.get("subject", ""),
                        "score": score, "want": want, "task_id": t.get("id"),
                        "detail": " · ".join(x for x in [t.get("priority", "") + " priority", when] if x.strip()),
                        "earliest": 0})

    subjects = ctx.get("subjects") or []
    recent = ctx.get("recent") or {}
    covered = {t["subject"] for t in targets}
    for b in [b for b in blocks if b["type"] == "class" and b["subject"]]:
        targets.append({"kind": "review", "title": f"Review today's {b['subject']} class", "subject": b["subject"],
                        "score": 2.6, "want": max(20, focus), "task_id": None,
                        "detail": "Rewrite your notes while it is fresh (fastest way to remember it)",
                        "earliest": b["_e"] + 10})
        covered.add(b["subject"])
    for s in subjects:
        if not scheduled_blocks and s not in covered and recent.get(s, 0) == 0:
            targets.append({"kind": "study", "title": f"Catch up on {s}", "subject": s, "score": 2.0,
                            "want": focus, "task_id": None, "earliest": 0,
                            "detail": "No study logged for 7 days. One session gets you moving again"})
    flash_pool = [s for s in (ctx.get("flash_subjects") or []) if s in subjects]
    if flash_pool:
        pick = sorted(flash_pool, key=lambda s: recent.get(s, 0))[0]
        targets.append({"kind": "flash", "title": f"Flashcard sprint: {pick}", "subject": pick, "score": 1.8,
                        "want": 15, "task_id": None, "earliest": 0,
                        "detail": "Quick active recall. 15 minutes beats 1 hour of rereading"})
    for tgt in targets:
        topics = week_focus.get(tgt["subject"])
        if topics and tgt["kind"] in ("study", "review"):
            tgt["detail"] = (tgt["detail"] + " · " if tgt["detail"] else "") + "This week: " + ", ".join(topics[:2])
    targets.sort(key=lambda x: -x["score"])
    targets = targets[:8]

    # ---------- 5. place study blocks ----------
    planned, overflow = 0, []
    for tgt in targets:
        if planned >= cap:
            overflow.append(tgt["title"])
            continue
        want = min(tgt["want"], cap - planned)
        slot = take(want, earliest=tgt["earliest"])
        if not slot:
            overflow.append(tgt["title"])
            continue
        s, d = slot
        label = f"{d // focus} x {focus} min focus" if (d >= focus * 2 and tgt["kind"] == "study") else f"{d} min"
        detail = f"{label} · {tgt['detail']}" if tgt["detail"] else label
        blocks.append(_block(s, s + d, tgt["kind"], tgt["title"], tgt["subject"], detail, tgt.get("task_id")))
        planned += d if tgt["kind"] != "flash" else d
        if free_of(s + d, s + d + brk):
            got = take(brk, earliest=s + d, latest_start=s + d)
            if got:
                blocks.append(_block(got[0], got[0] + got[1], "break", "Break",
                                     detail="Stretch, water, no phone doom-scrolling"))

    # ---------- 6. life, not just study ----------
    hobbies = ctx.get("hobbies") or []
    if hobbies:
        h = sorted(hobbies, key=lambda x: x.get("ratio", 0))[0]
        evening = BANDS["Evening"]
        got = None
        for w in sorted(free, key=lambda w: w[0]):
            s = max(w[0], evening[0])
            if w[1] - s >= 30:
                got = (s, min(40, w[1] - s))
                break
        if got:
            blocks.append(_block(got[0], got[0] + got[1], "hobby", f"Free time: {h['title']}",
                                 detail="Your goals count too. Rest and passion make you better at studying"))
    wind_start = max(end_at, max((b["_e"] for b in blocks if b["type"] == "meal"), default=end_at))
    wind_end = max(sleep - 15, min(sleep, wind_start + 20))
    if wind_start < wind_end:
        blocks.append(_block(wind_start, wind_end, "rest", "Wind down",
                             detail="Screens off, pack your bag, prepare tomorrow"))

    blocks.sort(key=lambda b: (b["_s"], b["_e"]))
    out = []
    for i, b in enumerate(blocks):
        b["id"] = f"{today.isoformat()}-{b['start']}-{b['type']}-{i}"
        b["past"] = now_min is not None and b["_e"] <= now_min
        out.append({k: v for k, v in b.items() if not k.startswith("_")})

    study_min = sum(b["minutes"] for b in out if b["type"] in ("study", "review", "flash"))
    return {"blocks": out, "overflow": overflow,
            "summary": {"study_minutes": study_min, "classes": sum(1 for b in out if b["type"] == "class"),
                        "cap_minutes": cap, "mood": mood or "", "focus": focus}}


def plan_to_text(result, name="", day_label="today"):
    """Readable plain-text version (used as the offline plan and as input to the AI coach)."""
    lines = [f"{name + ', h' if name else 'H'}ere is your plan for {day_label}.\n"]
    for b in result["blocks"]:
        lines.append(f"{b['start']}-{b['end']}  {b['icon']} {b['title']}" + (f"  ({b['detail']})" if b["detail"] else ""))
    if result["overflow"]:
        lines.append("\nDidn't fit today (move to tomorrow): " + "; ".join(result["overflow"]))
    return "\n".join(lines)
