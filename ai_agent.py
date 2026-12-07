"""
StudySync AI Agent Module
-------------------------
Handles syllabus/notes file extraction, structured syllabus analysis,
balanced study schedule generation, and strictly note-grounded quizzes
and flashcards. Works both with an OpenAI API key and completely offline
using deterministic text analysis so no feature ever breaks or hallucinates.
"""

import json
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from pypdf import PdfReader


SUPPORTED_TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log", ".py", ".html", ".htm"}
SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

HARD_KEYWORDS = {
    "algorithm", "calculus", "differential", "integral", "quantum", "thermodynamics",
    "organic", "synthesis", "theorem", "proof", "derivation", "concurrency",
    "dynamic programming", "recursion", "eigen", "matrix", "neural", "compiler",
    "electromagnetism", "kinematics", "kinetics", "equilibrium", "complexity",
    "cryptography", "distributed", "backpropagation", "architecture", "advanced"
}

EASY_KEYWORDS = {
    "intro", "introduction", "overview", "basics", "basic", "fundamental",
    "fundamentals", "definition", "definitions", "history", "terminology",
    "getting started", "setup", "installation", "summary", "review", "recap"
}

HIGH_IMPORTANCE_KEYWORDS = {
    "important", "core", "exam", "final", "midterm", "mandatory", "essential",
    "weightage", "high", "key", "must", "critical", "project", "lab"
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about",
    "your", "are", "was", "were", "have", "has", "had", "will", "would",
    "should", "could", "can", "may", "might", "must", "not", "but", "what",
    "when", "where", "which", "who", "whom", "whose", "why", "how", "all",
    "any", "each", "few", "more", "most", "other", "some", "such", "than",
    "too", "very", "just", "also", "only", "used", "using", "use", "between",
    "during", "before", "after", "above", "below", "under", "over", "then"
}


def _get_openai_client():
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from openai import OpenAI
        return OpenAI(api_key=api_key)
    except Exception:
        return None


# -----------------------------
# 1. FILE TEXT EXTRACTION
# -----------------------------

def _extract_docx_text(file_path):
    """Extract paragraph and table text from a .docx file using stdlib."""
    chunks = []
    with zipfile.ZipFile(file_path) as zf:
        if "word/document.xml" not in zf.namelist():
            return ""
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    for para in root.findall(".//w:p", ns):
        texts = [t.text for t in para.findall(".//w:t", ns) if t.text]
        line = "".join(texts).strip()
        if line:
            chunks.append(line)
    return "\n".join(chunks)


def _extract_pdf_text(file_path):
    """Extract text page-by-page from a PDF file."""
    reader = PdfReader(file_path)
    pages = []
    for idx, page in enumerate(reader.pages, start=1):
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append(txt)
    return "\n\n".join(pages)


def _extract_image_text(file_path, ext, manual_note=""):
    """
    Attempt to read text from a syllabus/notes image.
    Uses OpenAI Vision when an API key is available, and falls back cleanly
    to any user-provided caption/text without inventing content.
    """
    client = _get_openai_client()
    if client:
        try:
            import base64
            mime = f"image/{'jpeg' if ext in {'.jpg', '.jpeg'} else ext.lstrip('.')}"
            with open(file_path, "rb") as fh:
                b64 = base64.b64encode(fh.read()).decode("utf-8")
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "text",
                                "text": (
                                    "Transcribe all visible text, headings, topics, dates, "
                                    "and weightage from this syllabus/study notes image verbatim. "
                                    "Do not invent or summarize anything not visible."
                                )
                            },
                            {
                                "type": "image_url",
                                "image_url": {"url": f"data:{mime};base64,{b64}"}
                            }
                        ]
                    }
                ],
                max_tokens=1500
            )
            text = (resp.choices[0].message.content or "").strip()
            if text:
                return text
        except Exception as err:
            print("Image vision extraction fallback:", err)

    return manual_note.strip()


def extract_text_from_upload(file_path, filename, manual_note=""):
    """
    Extract readable text and preview from an uploaded syllabus/note file.
    Returns dict: {file_type, extracted_text, preview_text}.
    """
    ext = os.path.splitext(filename)[1].lower()
    extracted = ""
    file_type = "text"

    if ext == ".pdf":
        file_type = "pdf"
        extracted = _extract_pdf_text(file_path)
    elif ext == ".docx":
        file_type = "docx"
        extracted = _extract_docx_text(file_path)
    elif ext in SUPPORTED_IMAGE_EXTS:
        file_type = "image"
        extracted = _extract_image_text(file_path, ext, manual_note=manual_note)
    else:
        file_type = ext.lstrip(".") or "text"
        with open(file_path, "rb") as fh:
            raw = fh.read()
        for encoding in ("utf-8", "utf-8-sig", "latin-1"):
            try:
                extracted = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue

    if manual_note.strip() and manual_note.strip() not in extracted:
        extracted = (extracted + "\n" + manual_note.strip()).strip()

    extracted = re.sub(r"\r\n?", "\n", extracted).strip()
    preview = extracted[:600] + ("..." if len(extracted) > 600 else "")
    return {
        "file_type": file_type,
        "extracted_text": extracted,
        "preview_text": preview
    }


# -----------------------------
# 2. SYLLABUS / NOTES RESEARCH
# -----------------------------

def _guess_difficulty(text):
    lower = text.lower()
    if any(k in lower for k in HARD_KEYWORDS) or len(text.split()) >= 14:
        return "Hard"
    if any(k in lower for k in EASY_KEYWORDS):
        return "Easy"
    return "Medium"


def _guess_importance(text, weightage=""):
    lower = text.lower()
    if weightage:
        m = re.search(r"(\d+)", weightage)
        if m and int(m.group(1)) >= 20:
            return "High"
    if any(k in lower for k in HIGH_IMPORTANCE_KEYWORDS):
        return "High"
    if "optional" in lower or "bonus" in lower:
        return "Low"
    return "Medium"


def _extract_weightage(line):
    m = re.search(
        r"(?:weightage|weight|marks?|credits?)?\s*[:\-]?\s*(\d{1,3}\s*%|"
        r"\d{1,3}\s*marks?|\d+(?:\.\d+)?\s*credits?)",
        line,
        re.IGNORECASE
    )
    return m.group(1).strip() if m else ""


def _extract_deadline(line):
    patterns = [
        r"\b(20\d{2}-\d{2}-\d{2})\b",
        r"\b(\d{1,2}[/-]\d{1,2}[/-]20\d{2})\b",
        r"\b((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{1,2}(?:,\s*20\d{2})?)\b",
        r"\b(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*(?:\s+20\d{2})?)\b"
    ]
    for pat in patterns:
        m = re.search(pat, line, re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def _smart_truncate(text, limit=120):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= limit // 2 else text[:limit].strip()


def _expand_text_lines(text):
    """
    Normalize single-paragraph or semicolon-packed syllabi into clean lines
    so inline 'Unit 1: ...; ...; Unit 2: ...' parses into chapters and topics.
    """
    normalized = re.sub(
        r"(?:,\s*|;\s+|\s{2,})(?=(?:Subject|Course|Chapter|Unit|Module|Week|Section)\s*(?:[ivxlcdm]+|\d+)?\s*[:\.\-])",
        "\n",
        text,
        flags=re.IGNORECASE
    )
    out = []
    for raw_line in normalized.split("\n"):
        ln = raw_line.strip()
        if not ln:
            continue
        # Split semicolon-separated facts into distinct lines
        if ";" in ln:
            parts = [p.strip() for p in ln.split(";") if p.strip()]
            out.extend(parts)
        else:
            out.append(ln)
    return out


def _clean_subject_from_filename(filename):
    stem = os.path.splitext(os.path.basename(filename))[0]
    cleaned = re.sub(r"(syllabus|notes|outline|study|guide|unit|chapter)[_\-\s]*", " ", stem, flags=re.IGNORECASE)
    cleaned = re.sub(r"[_\-]+", " ", cleaned).strip()
    return cleaned.title() if len(cleaned) >= 2 else "General Studies"


def _local_parse_syllabus(files_data):
    """
    Deterministic, content-grounded syllabus & notes parser.
    Extracts subjects, chapters/units, topics, weightage, deadlines,
    difficulty, and exact source excerpts directly from uploaded text.
    """
    extracted_topics = []
    detected_deadlines = []

    subject_re = re.compile(
        r"^(?:subject|course|module\s+title|paper)\s*[:\-]\s*(.+)$", re.IGNORECASE
    )
    chapter_re = re.compile(
        r"^(?:chapter|unit|module|week|section|part|topic\s+group)\s*"
        r"(?:[ivxlcdm]+|\d+)?\s*[:\.\-\)]*\s*(.*)$",
        re.IGNORECASE
    )
    bullet_re = re.compile(r"^(?:[-*•▪◦‣]|\d+[\.\)]\s+|[a-zA-Z][\.\)]\s+)(.+)$")

    for file_item in files_data:
        filename = file_item.get("filename", "notes.txt")
        subject_tag = (file_item.get("subject_tag") or "").strip()
        text = (file_item.get("extracted_text") or "").strip()
        if not text:
            continue

        lines = _expand_text_lines(text)
        current_subject = subject_tag or _clean_subject_from_filename(filename)
        current_chapter = "Core Topics"
        file_deadline = ""

        # Check first line for an explicit subject header if no subject_tag given
        if not subject_tag and lines:
            first_match = subject_re.match(lines[0])
            if first_match:
                current_subject = _smart_truncate(first_match.group(1), 80)
            elif len(lines[0]) <= 60 and not bullet_re.match(lines[0]) and not chapter_re.match(lines[0]):
                if ":" not in lines[0] or lines[0].lower().startswith(("cs", "math", "bio", "chem", "phy")):
                    current_subject = _smart_truncate(lines[0].strip(" :#-"), 80)

        for idx, line in enumerate(lines):
            # Capture explicit deadline lines
            dl = _extract_deadline(line)
            if dl:
                file_deadline = dl
                if any(w in line.lower() for w in ("exam", "midterm", "final", "due", "deadline", "submission", "project", "quiz")):
                    detected_deadlines.append({
                        "subject": current_subject,
                        "label": _smart_truncate(line, 120),
                        "deadline": dl
                    })

            subj_m = subject_re.match(line)
            if subj_m:
                current_subject = _smart_truncate(subj_m.group(1), 80)
                current_chapter = "Core Topics"
                continue

            chap_m = chapter_re.match(line)
            if chap_m:
                chap_body = chap_m.group(1).strip()
                wt = _extract_weightage(line)
                # Handle "Unit 1: Kinematics - Velocity is ..."
                if " - " in chap_body:
                    chap_name, first_topic = chap_body.split(" - ", 1)
                    prefix = line.split(":", 1)[0].strip() if ":" in line else line.split(" ", 2)[0]
                    current_chapter = _smart_truncate(f"{prefix}: {chap_name.strip()}", 100)
                    topic_label = first_topic.split(":", 1)[0].strip() if (":" in first_topic and len(first_topic.split(":", 1)[0]) <= 45) else _smart_truncate(first_topic, 90)
                    if topic_label:
                        extracted_topics.append({
                            "subject_name": current_subject,
                            "chapter_title": current_chapter,
                            "topic_name": topic_label,
                            "importance": _guess_importance(first_topic, wt),
                            "weightage": wt,
                            "deadline": dl or file_deadline,
                            "difficulty": _guess_difficulty(first_topic),
                            "source_file": filename,
                            "source_excerpt": _smart_truncate(first_topic, 260)
                        })
                else:
                    current_chapter = _smart_truncate(line, 100)
                continue

            # Handle "Topics: A, B, C" or "Subtopics: ..."
            topics_line_m = re.match(r"^(?:topics?|subtopics?|contents?|key\s+concepts?)\s*[:\-]\s*(.+)$", line, re.IGNORECASE)
            if topics_line_m:
                items = [t.strip() for t in re.split(r"[,;|]", topics_line_m.group(1)) if t.strip()]
                wt = _extract_weightage(line)
                for item in items:
                    extracted_topics.append({
                        "subject_name": current_subject,
                        "chapter_title": current_chapter,
                        "topic_name": _smart_truncate(item, 110),
                        "importance": _guess_importance(line, wt),
                        "weightage": wt,
                        "deadline": dl or file_deadline,
                        "difficulty": _guess_difficulty(item),
                        "source_file": filename,
                        "source_excerpt": _smart_truncate(line, 260)
                    })
                continue

            # Handle bulleted / numbered items
            b_m = bullet_re.match(line)
            if b_m:
                content = b_m.group(1).strip()
                wt = _extract_weightage(content)
                if ":" in content and len(content.split(":", 1)[0]) <= 50:
                    topic_name = content.split(":", 1)[0].strip()
                elif " - " in content and len(content.split(" - ", 1)[0]) <= 50:
                    topic_name = content.split(" - ", 1)[0].strip()
                else:
                    topic_name = _smart_truncate(content, 85)
                extracted_topics.append({
                    "subject_name": current_subject,
                    "chapter_title": current_chapter,
                    "topic_name": _smart_truncate(topic_name, 110),
                    "importance": _guess_importance(content, wt),
                    "weightage": wt,
                    "deadline": dl or file_deadline,
                    "difficulty": _guess_difficulty(content),
                    "source_file": filename,
                    "source_excerpt": _smart_truncate(content, 260)
                })
                continue

            # Treat short standalone heading-like lines as chapter changes if followed by prose
            if len(line) <= 65 and line.endswith(":") and idx + 1 < len(lines):
                current_chapter = _smart_truncate(line.rstrip(":"), 100)
                continue

            # Handle prose study notes: "Concept: explanation" or "Concept is ..."
            if len(line) >= 15 and not line.lower().startswith(("page ", "note:", "date:")):
                wt = _extract_weightage(line)
                if ":" in line and len(line.split(":", 1)[0]) <= 55:
                    head = line.split(":", 1)[0].strip()
                elif " is " in line and len(line.split(" is ", 1)[0]) <= 40:
                    head = line.split(" is ", 1)[0].strip()
                else:
                    words = [w for w in re.findall(r"[A-Za-z0-9\-]+", line) if w.lower() not in STOPWORDS]
                    head = " ".join(words[:5]).strip() or _smart_truncate(line, 60)
                extracted_topics.append({
                    "subject_name": current_subject,
                    "chapter_title": current_chapter,
                    "topic_name": _smart_truncate(head, 110),
                    "importance": _guess_importance(line, wt),
                    "weightage": wt,
                    "deadline": dl or file_deadline,
                    "difficulty": _guess_difficulty(line),
                    "source_file": filename,
                    "source_excerpt": _smart_truncate(line, 260)
                })

        # Fallback if a plain prose note had no bullets/colons/chapters
        file_has_topics = any(t["source_file"] == filename for t in extracted_topics)
        if not file_has_topics:
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 18]
            for s_idx, sent in enumerate(sentences[:15]):
                words = [w for w in re.findall(r"[A-Za-z0-9\-]+", sent) if w.lower() not in STOPWORDS]
                label = " ".join(words[:5]).strip() or f"Key Concept {s_idx + 1}"
                extracted_topics.append({
                    "subject_name": current_subject,
                    "chapter_title": current_chapter,
                    "topic_name": label[:100],
                    "importance": _guess_importance(sent),
                    "weightage": _extract_weightage(sent),
                    "deadline": _extract_deadline(sent) or file_deadline,
                    "difficulty": _guess_difficulty(sent),
                    "source_file": filename,
                    "source_excerpt": sent[:260]
                })

    # Deduplicate (subject, chapter, topic)
    seen = set()
    unique_topics = []
    for t in extracted_topics:
        key = (t["subject_name"].lower(), t["chapter_title"].lower(), t["topic_name"].lower())
        if key not in seen:
            seen.add(key)
            unique_topics.append(t)

    return unique_topics, detected_deadlines


def analyze_syllabus_files(files_data):
    """
    Analyze all uploaded syllabus/notes files.
    Uses OpenAI if OPENAI_API_KEY is available (strictly grounded in files),
    otherwise uses the local deterministic parser.
    Returns {topics: [...], deadlines: [...], source: "AI"|"Local Analyzer"}.
    """
    if not files_data:
        return {"topics": [], "deadlines": [], "source": "None"}

    combined_payload = []
    for f in files_data:
        combined_payload.append(
            f"=== FILE: {f.get('filename')} (Subject tag: {f.get('subject_tag') or 'auto'}) ===\n"
            f"{(f.get('extracted_text') or '')[:8000]}"
        )
    combined_text = "\n\n".join(combined_payload)

    client = _get_openai_client()
    if client and combined_text.strip():
        try:
            prompt = (
                "You are StudySync's syllabus research AI. Read ONLY the uploaded syllabus/notes below "
                "and extract structured study data. NEVER invent topics, dates, or weightages that are not in the text.\n"
                "Return valid JSON object with keys:\n"
                '1. "topics": array of objects with keys: '
                '"subject_name", "chapter_title", "topic_name", "importance" ("High"|"Medium"|"Low"), '
                '"weightage" (string or ""), "deadline" (string or ""), "difficulty" ("Easy"|"Medium"|"Hard"), '
                '"source_file", "source_excerpt" (exact short quote from the uploaded text).\n'
                '2. "deadlines": array of {"subject", "label", "deadline"} found in the text.\n\n'
                f"UPLOADED FILES:\n{combined_text[:18000]}"
            )
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.1
            )
            parsed = json.loads(resp.choices[0].message.content)
            topics = parsed.get("topics") or []
            if topics:
                cleaned = []
                for t in topics:
                    diff = t.get("difficulty", "Medium")
                    if diff not in {"Easy", "Medium", "Hard"}:
                        diff = "Medium"
                    imp = t.get("importance", "Medium")
                    if imp not in {"High", "Medium", "Low"}:
                        imp = "Medium"
                    cleaned.append({
                        "subject_name": str(t.get("subject_name", "General"))[:80],
                        "chapter_title": str(t.get("chapter_title", "Core Topics"))[:100],
                        "topic_name": str(t.get("topic_name", "Topic"))[:120],
                        "importance": imp,
                        "weightage": str(t.get("weightage", ""))[:40],
                        "deadline": str(t.get("deadline", ""))[:40],
                        "difficulty": diff,
                        "source_file": str(t.get("source_file", files_data[0]["filename"]))[:120],
                        "source_excerpt": str(t.get("source_excerpt", ""))[:260]
                    })
                return {
                    "topics": cleaned,
                    "deadlines": parsed.get("deadlines") or [],
                    "source": "OpenAI Syllabus Agent"
                }
        except Exception as err:
            print("OpenAI syllabus analysis fallback:", err)

    topics, deadlines = _local_parse_syllabus(files_data)
    return {
        "topics": topics,
        "deadlines": deadlines,
        "source": "StudySync Local Research Agent"
    }


# -----------------------------
# 3. SCHEDULE GENERATOR
# -----------------------------

def generate_study_schedule(topics, hours_per_day=3.0, exam_date="", weak_topics=None):
    """
    Generate a balanced 7-day study schedule from extracted syllabus topics:
    - Max 2-3 subjects/topics per day
    - Mix Easy + Hard topics
    - No Hard topics back-to-back
    - Includes study blocks + breaks + dedicated revision days
    - Prioritizes weak topics & High importance items
    """
    if not topics:
        return []

    weak_set = {str(w).strip().lower() for w in (weak_topics or []) if str(w).strip()}
    hours_per_day = max(1.0, min(float(hours_per_day or 3.0), 10.0))
    daily_study_minutes = int(round(hours_per_day * 60))

    # Score topics for priority ordering
    scored = []
    for t in topics:
        is_weak = bool(t.get("is_weak")) or (t.get("topic_name", "").lower() in weak_set) or (str(t.get("id", "")) in weak_set)
        imp_score = {"High": 3, "Medium": 2, "Low": 1}.get(t.get("importance", "Medium"), 2)
        score = (5 if is_weak else 0) + imp_score
        scored.append({**t, "_weak": is_weak, "_score": score})

    scored.sort(key=lambda x: (-x["_score"], x.get("subject_name", "")))

    hard_pool = [t for t in scored if t.get("difficulty") == "Hard"]
    medium_pool = [t for t in scored if t.get("difficulty") == "Medium"]
    easy_pool = [t for t in scored if t.get("difficulty") == "Easy"]

    # Determine revision day indices in the 7-day week:
    # Include Day 3 (index 3) light revision if >= 4 topics, and Day 6 (index 6) weekly revision.
    revision_days = {6}
    if len(scored) >= 4:
        revision_days.add(3)

    # Also check if exam_date falls inside the next 7 days -> day before exam is revision
    today = datetime.now().date()
    if exam_date:
        try:
            ex_d = datetime.fromisoformat(exam_date[:10]).date()
            diff_days = (ex_d - today).days
            if 1 <= diff_days <= 6:
                revision_days.add(diff_days - 1)
        except ValueError:
            pass

    schedule_blocks = []
    h_idx = m_idx = e_idx = 0

    def _pick_next(pool_name):
        nonlocal h_idx, m_idx, e_idx
        if pool_name == "Hard" and hard_pool:
            item = hard_pool[h_idx % len(hard_pool)]
            h_idx += 1
            return item
        if pool_name == "Medium" and medium_pool:
            item = medium_pool[m_idx % len(medium_pool)]
            m_idx += 1
            return item
        if pool_name == "Easy" and easy_pool:
            item = easy_pool[e_idx % len(easy_pool)]
            e_idx += 1
            return item
        return None

    for day_offset in range(7):
        day_date = today + timedelta(days=day_offset)
        day_label = day_date.strftime("%a, %b %d")
        is_revision_day = day_offset in revision_days

        # Pick 2-3 topics for this day, mixing Easy/Medium with Hard, never back-to-back Hard
        max_topics_today = 2 if (is_revision_day or daily_study_minutes <= 120) else 3
        chosen = []
        used_keys = set()

        if is_revision_day:
            # Revision day focuses on weak topics + light review
            weak_candidates = [t for t in scored if t["_weak"]] or scored
            for cand in weak_candidates:
                k = (cand["subject_name"], cand["topic_name"])
                if k not in used_keys:
                    chosen.append(cand)
                    used_keys.add(k)
                if len(chosen) >= max_topics_today:
                    break
        else:
            # Pattern ensures Hard is separated by Easy/Medium: [Hard, Easy/Medium, Medium/Easy]
            pattern = ["Hard", "Easy", "Medium"]
            for desired in pattern:
                if len(chosen) >= max_topics_today:
                    break
                # Avoid back-to-back Hard
                if chosen and chosen[-1].get("difficulty") == "Hard" and desired == "Hard":
                    desired = "Easy"
                picked = _pick_next(desired)
                if not picked:
                    picked = _pick_next("Medium") or _pick_next("Easy") or _pick_next("Hard")
                if picked:
                    k = (picked["subject_name"], picked["topic_name"])
                    if k not in used_keys or len(scored) < max_topics_today:
                        # Ensure no back-to-back Hard
                        if chosen and chosen[-1].get("difficulty") == "Hard" and picked.get("difficulty") == "Hard":
                            alt = _pick_next("Easy") or _pick_next("Medium")
                            if alt:
                                picked = alt
                        chosen.append(picked)
                        used_keys.add((picked["subject_name"], picked["topic_name"]))

        if not chosen:
            chosen = [scored[day_offset % len(scored)]]

        # Allocate study blocks + breaks across daily_study_minutes starting at 09:00 (or 16:00 if preferred)
        cursor = datetime.combine(day_date, datetime.strptime("09:00", "%H:%M").time())
        per_topic_min = max(25, min(60, daily_study_minutes // len(chosen)))
        # Round to nearest 5 mins
        per_topic_min = max(25, (per_topic_min // 5) * 5)

        for idx, topic in enumerate(chosen):
            block_end = cursor + timedelta(minutes=per_topic_min)
            block_type = "Revision" if is_revision_day else "Study"
            note = "Weak topic priority review" if topic["_weak"] else (
                "Revision & active recall" if is_revision_day else f"Chapter: {topic.get('chapter_title', 'Core')}"
            )
            schedule_blocks.append({
                "day_index": day_offset,
                "day_date": day_date.isoformat(),
                "day_label": day_label,
                "block_type": block_type,
                "subject": topic.get("subject_name", "General"),
                "topic": topic.get("topic_name", "Study Topic"),
                "difficulty": topic.get("difficulty", "Medium"),
                "start_time": cursor.strftime("%H:%M"),
                "end_time": block_end.strftime("%H:%M"),
                "duration_minutes": per_topic_min,
                "completed": False,
                "notes": note
            })
            cursor = block_end

            # Insert a 10 or 15 min break after each block
            if idx < len(chosen) - 1:
                break_mins = 15 if topic.get("difficulty") == "Hard" else 10
                break_end = cursor + timedelta(minutes=break_mins)
                schedule_blocks.append({
                    "day_index": day_offset,
                    "day_date": day_date.isoformat(),
                    "day_label": day_label,
                    "block_type": "Break",
                    "subject": "Rest & Recharge",
                    "topic": "Short Break — hydrate, stretch, rest eyes",
                    "difficulty": "Easy",
                    "start_time": cursor.strftime("%H:%M"),
                    "end_time": break_end.strftime("%H:%M"),
                    "duration_minutes": break_mins,
                    "completed": False,
                    "notes": "Scheduled break to avoid burnout"
                })
                cursor = break_end

    return schedule_blocks


# -----------------------------
# 4. NOTE-GROUNDED QUIZZES & FLASHCARDS
# -----------------------------

def _gather_grounded_sentences(subject, chapter, uploaded_files, topics):
    """
    Gather ONLY sentences/lines from uploaded files & excerpts matching the subject/chapter.
    """
    subj_low = (subject or "").strip().lower()
    chap_low = (chapter or "").strip().lower()

    candidate_lines = []
    # 1) Excerpts from matching topics
    for t in topics:
        if subj_low and t.get("subject_name", "").lower() != subj_low:
            continue
        if chap_low and chap_low != "all chapters" and t.get("chapter_title", "").lower() != chap_low:
            continue
        exc = (t.get("source_excerpt") or "").strip()
        if exc:
            candidate_lines.append((exc, t.get("chapter_title", "Core"), t.get("topic_name", "Topic")))

    # 2) Full uploaded text for matching files
    for f in uploaded_files:
        f_subj = (f.get("subject_tag") or "").strip().lower()
        text = (f.get("extracted_text") or "").strip()
        if not text:
            continue
        # Include file if subject tag matches, or subject name appears in text/filename
        fname_low = (f.get("filename") or "").lower()
        matches_subject = (
            not subj_low
            or f_subj == subj_low
            or subj_low in text.lower()
            or subj_low in fname_low
        )
        if not matches_subject:
            continue

        lines = [ln.strip() for ln in re.split(r"\n+|(?<=[.!?])\s+", text) if len(ln.strip()) >= 18]
        current_chap = "Uploaded Notes"
        for ln in lines:
            if re.match(r"^(chapter|unit|module|week|section)\b", ln, re.IGNORECASE):
                current_chap = ln[:80]
                continue
            if chap_low and chap_low != "all chapters":
                # Filter closer to selected chapter if chapter string isn't generic
                if chap_low not in current_chap.lower() and chap_low not in ln.lower():
                    # still allow if we don't have enough from excerpts
                    continue
            candidate_lines.append((ln, current_chap, current_chap))

    # Deduplicate keeping order
    seen = set()
    unique = []
    for line, chap, top in candidate_lines:
        norm = line.lower()
        if norm not in seen:
            seen.add(norm)
            unique.append((line, chap, top))
    return unique


def _extract_key_terms(lines):
    """Collect real terms appearing in the uploaded notes to serve as distractors."""
    terms = []
    for line, _, _ in lines:
        for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,22}\b", line):
            if w.lower() not in STOPWORDS and w not in terms:
                terms.append(w)
    return terms


def generate_quiz_from_notes(subject, chapter, uploaded_files, topics, count=10):
    """
    Generate up to 10 MCQ + True/False questions strictly from uploaded notes.
    Returns {"found": bool, "message": str, "questions": [...]}.
    """
    lines = _gather_grounded_sentences(subject, chapter, uploaded_files, topics)
    if not lines:
        # Retry ignoring chapter filter only if chapter was "All chapters"
        if chapter and chapter.lower() != "all chapters":
            lines = _gather_grounded_sentences(subject, "All chapters", uploaded_files, topics)

    if not lines:
        return {
            "found": False,
            "message": "Not found in your notes. Please upload notes covering this subject/chapter first.",
            "questions": []
        }

    notes_corpus = "\n".join(f"[{chap} / {top}] {ln}" for ln, chap, top in lines[:80])

    client = _get_openai_client()
    if client and len(notes_corpus) >= 40:
        try:
            prompt = (
                f"Create a quiz of up to {count} questions (mix of MCQ and True/False, mixed Easy/Medium/Hard) "
                f"for Subject '{subject}' (Chapter: '{chapter or 'All'}') STRICTLY and ONLY from the notes below.\n"
                "RULES:\n"
                "1. NEVER use outside knowledge. If a fact is not in the notes, do not ask about it.\n"
                "2. If there are not enough facts for 10 questions, return only the questions supported by the notes.\n"
                "3. Return valid JSON: {\"questions\": [{\"type\": \"mcq\"|\"tf\", \"difficulty\": \"Easy\"|\"Medium\"|\"Hard\", "
                "\"topic\": \"...\", \"chapter\": \"...\", \"question\": \"...\", \"options\": [...], "
                "\"correct_answer\": \"...\", \"explanation\": \"...\", \"source_quote\": \"exact quote from notes\"}]}\n\n"
                f"UPLOADED NOTES:\n{notes_corpus[:12000]}"
            )
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2
            )
            parsed = json.loads(resp.choices[0].message.content)
            qs = parsed.get("questions") or []
            if qs:
                return {"found": True, "message": "Quiz generated from your uploaded notes.", "questions": qs[:count]}
        except Exception as err:
            print("OpenAI quiz fallback:", err)

    # Local deterministic note-grounded quiz builder
    terms_pool = _extract_key_terms(lines)
    questions = []
    difficulties = ["Easy", "Medium", "Hard"]

    # Build questions directly from extracted note lines
    idx = 0
    while len(questions) < count and idx < len(lines) * 2:
        line, chap, top = lines[idx % len(lines)]
        idx += 1
        clean_line = re.sub(r"^[-*•\d\.\)\s]+", "", line).strip()
        if len(clean_line) < 12:
            continue

        q_num = len(questions) + 1
        diff = difficulties[(q_num - 1) % 3]

        # Alternate MCQ and True/False
        if q_num % 2 == 1:
            # Try "Term: Definition" or "X is Y" or blank-out key word MCQ
            if ":" in clean_line and len(clean_line.split(":", 1)[0]) <= 45:
                term, desc = [p.strip() for p in clean_line.split(":", 1)]
                if len(desc) >= 8 and len(term) >= 2:
                    distractors = [t for t in terms_pool if t.lower() != term.lower()][:3]
                    while len(distractors) < 3:
                        distractors.append(f"Other concept {len(distractors) + 1}")
                    options = [term] + distractors[:3]
                    # Deterministic rotation so correct answer isn't always option A
                    shift = q_num % 4
                    options = options[shift:] + options[:shift]
                    questions.append({
                        "type": "mcq",
                        "difficulty": diff,
                        "topic": top,
                        "chapter": chap,
                        "question": f"According to your notes ({chap}), which concept matches: \"{desc[:140]}\"?",
                        "options": options,
                        "correct_answer": term,
                        "explanation": f"From your notes ({chap} — {top}): \"{clean_line[:180]}\"",
                        "source_quote": clean_line[:180]
                    })
                    continue

            # Blank-out key term in sentence
            words_in_line = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,20}\b", clean_line) if w.lower() not in STOPWORDS]
            if words_in_line:
                target_word = max(words_in_line, key=len)
                blanked = re.sub(rf"\b{re.escape(target_word)}\b", "______", clean_line, count=1)
                distractors = [t for t in terms_pool if t.lower() != target_word.lower()][:3]
                if len(distractors) >= 2:
                    while len(distractors) < 3:
                        distractors.append("None of the above")
                    options = [target_word] + distractors[:3]
                    shift = q_num % 4
                    options = options[shift:] + options[:shift]
                    questions.append({
                        "type": "mcq",
                        "difficulty": diff,
                        "topic": top,
                        "chapter": chap,
                        "question": f"Complete the statement from your notes: \"{blanked[:160]}\"",
                        "options": options,
                        "correct_answer": target_word,
                        "explanation": f"From your notes ({chap} — {top}): \"{clean_line[:180]}\"",
                        "source_quote": clean_line[:180]
                    })
                    continue

        # True/False grounded directly in note line
        is_true = (q_num % 4 != 0)
        statement = clean_line[:170]
        if not is_true:
            words_in_line = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{4,20}\b", clean_line) if w.lower() not in STOPWORDS]
            swap = next((t for t in terms_pool if t.lower() not in clean_line.lower()), None)
            if words_in_line and swap:
                statement = re.sub(rf"\b{re.escape(words_in_line[-1])}\b", swap, clean_line, count=1)[:170]
            else:
                is_true = True

        questions.append({
            "type": "tf",
            "difficulty": diff,
            "topic": top,
            "chapter": chap,
            "question": f"True or False (from your notes): {statement}",
            "options": ["True", "False"],
            "correct_answer": "True" if is_true else "False",
            "explanation": f"From your notes ({chap} — {top}): \"{clean_line[:180]}\"",
            "source_quote": clean_line[:180]
        })

    if not questions:
        return {
            "found": False,
            "message": "Not found in your notes. Add more detail to your uploaded file for this topic.",
            "questions": []
        }

    return {
        "found": True,
        "message": f"Generated {len(questions)} grounded question(s) from your uploaded notes.",
        "questions": questions[:count]
    }


def generate_flashcards_from_notes(subject, chapter, uploaded_files, topics, count=10):
    """
    Generate flashcards ONLY from uploaded notes for the chosen subject/chapter.
    Returns {"found": bool, "message": str, "flashcards": [...]}.
    """
    lines = _gather_grounded_sentences(subject, chapter, uploaded_files, topics)
    if not lines and chapter and chapter.lower() != "all chapters":
        lines = _gather_grounded_sentences(subject, "All chapters", uploaded_files, topics)

    if not lines:
        return {
            "found": False,
            "message": "Not found in your notes. Upload syllabus or study notes for this subject first.",
            "flashcards": []
        }

    notes_corpus = "\n".join(f"[{chap} / {top}] {ln}" for ln, chap, top in lines[:60])

    client = _get_openai_client()
    if client and len(notes_corpus) >= 40:
        try:
            prompt = (
                f"Create up to {count} study flashcards for Subject '{subject}' (Chapter: '{chapter or 'All'}') "
                "STRICTLY from the uploaded notes below. Never include facts not present in the notes.\n"
                "Return valid JSON: {\"flashcards\": [{\"chapter\": \"...\", \"topic\": \"...\", "
                "\"front\": \"question or prompt\", \"back\": \"answer from notes\", \"source_quote\": \"exact quote\"}]}\n\n"
                f"UPLOADED NOTES:\n{notes_corpus[:12000]}"
            )
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2
            )
            parsed = json.loads(resp.choices[0].message.content)
            cards = parsed.get("flashcards") or []
            if cards:
                return {"found": True, "message": "Flashcards generated from your uploaded notes.", "flashcards": cards[:count]}
        except Exception as err:
            print("OpenAI flashcard fallback:", err)

    flashcards = []
    for line, chap, top in lines:
        if len(flashcards) >= count:
            break
        clean_line = re.sub(r"^[-*•\d\.\)\s]+", "", line).strip()
        if len(clean_line) < 10:
            continue

        if ":" in clean_line and len(clean_line.split(":", 1)[0]) <= 50:
            term, desc = [p.strip() for p in clean_line.split(":", 1)]
            front = f"What do your notes say about \"{term}\"?"
            back = desc if len(desc) >= 4 else clean_line
        elif " - " in clean_line and len(clean_line.split(" - ", 1)[0]) <= 50:
            term, desc = [p.strip() for p in clean_line.split(" - ", 1)]
            front = f"Explain: {term}"
            back = desc
        else:
            front = f"Key point in {top} ({chap}): What should you remember?"
            back = clean_line

        flashcards.append({
            "chapter": chap,
            "topic": top,
            "front": front[:180],
            "back": back[:260],
            "source_quote": clean_line[:200]
        })

    if not flashcards:
        return {
            "found": False,
            "message": "Not found in your notes.",
            "flashcards": []
        }

    return {
        "found": True,
        "message": f"Created {len(flashcards)} flashcard(s) from your uploaded notes.",
        "flashcards": flashcards
    }


def ask_notes_strict(question, uploaded_files):
    """
    Answer a student's question strictly from uploaded files.
    If no supporting content is found, returns 'Not found in your notes'.
    """
    q = (question or "").strip()
    if not q or not uploaded_files:
        return {"found": False, "answer": "Not found in your notes."}

    q_words = {w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", q) if w.lower() not in STOPWORDS}
    if not q_words:
        return {"found": False, "answer": "Not found in your notes."}

    matches = []
    for f in uploaded_files:
        text = (f.get("extracted_text") or "")
        for sent in re.split(r"\n+|(?<=[.!?])\s+", text):
            s_low = sent.lower()
            hits = sum(1 for w in q_words if w in s_low)
            if hits > 0:
                matches.append((hits, sent.strip(), f.get("filename", "notes")))

    matches.sort(key=lambda x: -x[0])
    if not matches or matches[0][0] == 0:
        return {"found": False, "answer": "Not found in your notes."}

    top_snippets = matches[:3]
    client = _get_openai_client()
    if client:
        try:
            ctx = "\n".join(f"[{fn}] {s}" for _, s, fn in top_snippets)
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                messages=[{
                    "role": "user",
                    "content": (
                        "Answer ONLY using the excerpts below. If the excerpts do not answer the question, "
                        "reply with the exact string: Not found in your notes.\n\n"
                        f"Excerpts:\n{ctx}\n\nQuestion: {q}"
                    )
                }],
                temperature=0
            )
            ans = (resp.choices[0].message.content or "").strip()
            return {"found": "not found in your notes" not in ans.lower(), "answer": ans}
        except Exception:
            pass

    formatted = "\n".join(f"• ({fn}) {s}" for _, s, fn in top_snippets)
    return {
        "found": True,
        "answer": f"Found in your uploaded notes:\n{formatted}"
    }
