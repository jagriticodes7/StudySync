"""
StudySync AI Agent (ai_agent.py)
--------------------------------
Strictly file-grounded AI brain for StudySync:
- Reads and extracts text from uploaded PDF, DOCX, TXT, MD, CSV, JSON, HTML, and image files.
- Learns ONLY from uploaded files (never invents external syllabus content).
- Extracts Subjects, Chapters, Topics, Importance, Weightage, Difficulty (Easy/Medium/Hard), and Deadlines.
- Generates a manageable, anti-burnout weekly study schedule (max 2-3 topics/day, breaks, revision days).
- Generates Quizzes (MCQ + True/False with explanations & source quotes) and Flashcards strictly from notes.
- Answers student questions strictly from uploaded notes or replies "Not found in your notes."
"""

import base64
import json
import os
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta

try:
    from pypdf import PdfReader
except ImportError:
    PdfReader = None

SUPPORTED_TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log", ".py", ".html", ".htm"}
SUPPORTED_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

HARD_KEYWORDS = {
    "algorithm", "calculus", "differential", "integral", "quantum", "thermodynamics",
    "organic", "synthesis", "theorem", "proof", "derivation", "concurrency",
    "dynamic programming", "recursion", "eigen", "matrix", "neural", "compiler",
    "electromagnetism", "kinematics", "kinetics", "equilibrium", "complexity",
    "cryptography", "distributed", "backpropagation", "architecture", "advanced",
    "regression", "bayesian", "stochastic", "fourier", "laplace", "topology",
    "optimization", "asymptotic", "graph theory", "multithreading", "deadlock"
}

EASY_KEYWORDS = {
    "intro", "introduction", "overview", "basics", "basic", "fundamental",
    "fundamentals", "definition", "definitions", "history", "terminology",
    "getting started", "setup", "installation", "summary", "review", "recap",
    "syntax", "variables", "types", "concepts", "glossary"
}

HIGH_IMPORTANCE_KEYWORDS = {
    "important", "core", "exam", "final", "midterm", "mandatory", "essential",
    "weightage", "high", "key", "must", "critical", "project", "lab", "viva",
    "compulsory", "required", "major", "frequently asked"
}

STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "into", "about",
    "your", "are", "was", "were", "have", "has", "had", "will", "would",
    "should", "could", "can", "may", "might", "must", "not", "but", "what",
    "when", "where", "which", "who", "whom", "whose", "why", "how", "all",
    "any", "each", "few", "more", "most", "other", "some", "such", "than",
    "too", "very", "just", "also", "only", "used", "using", "use", "between",
    "during", "before", "after", "above", "below", "under", "over", "then",
    "they", "their", "them", "these", "those", "been", "being", "does", "did"
}


# -----------------------------
# PROVIDER CLIENTS (OpenAI / Gemini)
# -----------------------------

def _get_openai_client():
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from openai import OpenAI
        return OpenAI(api_key=api_key)
    except Exception:
        return None


def _call_gemini_json_or_text(prompt, system_instruction="", expect_json=False, image_b64=None, image_mime=None):
    """Lightweight Gemini REST call using stdlib urllib so no extra Python dependency is needed."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"

    parts = [{"text": prompt}]
    if image_b64 and image_mime:
        parts.append({"inline_data": {"mime_type": image_mime, "data": image_b64}})

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {"temperature": 0.1}
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    if expect_json:
        payload["generationConfig"]["responseMimeType"] = "application/json"

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        candidates = body.get("candidates") or []
        if not candidates:
            return None
        out_parts = candidates[0].get("content", {}).get("parts", [])
        text = "".join(p.get("text", "") for p in out_parts).strip()
        if not text:
            return None
        if expect_json:
            cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
            return json.loads(cleaned)
        return text
    except Exception as err:
        print("Gemini fallback:", err)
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


def _extract_pptx_text(file_path):
    """Extract slide text from a .pptx using stdlib only (slide order preserved)."""
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    out = []
    with zipfile.ZipFile(file_path) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)),
        )
        for i, name in enumerate(slides, 1):
            root = ET.fromstring(zf.read(name))
            lines = []
            for para in root.findall(".//a:p", ns):
                line = "".join(t.text or "" for t in para.findall(".//a:t", ns)).strip()
                if line:
                    lines.append(line)
            if lines:
                out.append("\n".join(lines))
    return "\n\n".join(out)


def _extract_pdf_text(file_path):
    """Extract text page-by-page from a PDF file."""
    if PdfReader is None:
        raise RuntimeError("pypdf is required to parse PDF files. Run: pip install -r requirements.txt")
    reader = PdfReader(file_path)
    pages = []
    for page in reader.pages:
        txt = (page.extract_text() or "").strip()
        if txt:
            pages.append(txt)
    return "\n\n".join(pages)


def _extract_image_text(file_path, ext, manual_note=""):
    """
    Read text from an uploaded syllabus/notes image.
    Uses Gemini Vision or OpenAI Vision when configured, and falls back cleanly
    to any user-provided caption/text without inventing content.
    """
    mime = f"image/{'jpeg' if ext in {'.jpg', '.jpeg'} else ext.lstrip('.')}"
    try:
        with open(file_path, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("utf-8")
    except Exception:
        return manual_note.strip()

    prompt = (
        "Transcribe all visible text, headings, subjects, chapters, topics, dates, "
        "and weightage from this syllabus or study notes image verbatim. "
        "Do not invent, infer, or summarize anything not visibly written."
    )

    # Try Gemini Vision first if GEMINI_API_KEY is available
    gem_text = _call_gemini_json_or_text(prompt, expect_json=False, image_b64=b64, image_mime=mime)
    if gem_text:
        return gem_text

    client = _get_openai_client()
    if client:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}
                        ]
                    }
                ],
                max_tokens=1800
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
    elif ext == ".pptx":
        file_type = "pptx"
        extracted = _extract_pptx_text(file_path)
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
    preview = extracted[:650] + ("..." if len(extracted) > 650 else "")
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
    if any(k in lower for k in HARD_KEYWORDS) or len(text.split()) >= 16:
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


def _normalize_deadline_iso(raw_date):
    raw = (raw_date or "").strip()
    if not raw:
        return ""
    if re.match(r"^20\d{2}-\d{2}-\d{2}$", raw):
        return raw
    for fmt in ("%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%m-%d-%Y", "%b %d, %Y", "%B %d, %Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return raw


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
            return _normalize_deadline_iso(m.group(1).strip())
    return ""


def _smart_truncate(text, limit=120):
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].strip()
    return cut if len(cut) >= limit // 2 else text[:limit].strip()


def _clean_subject_from_filename(filename):
    base = os.path.splitext(os.path.basename(filename))[0]
    cleaned = re.sub(r"[_\-]+", " ", base).strip()
    cleaned = re.sub(r"\b(syllabus|notes|outline|study\s*guide|pdf|final)\b", "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned.title() if cleaned else "Uploaded Course"


def _expand_text_lines(text):
    """
    Normalize single-paragraph, markdown, or semicolon-packed syllabi into clean lines
    so inline 'Unit 1: ...; ...; Unit 2: ...' parses cleanly into chapters and topics.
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
        if ";" in ln:
            parts = [p.strip() for p in ln.split(";") if p.strip()]
            out.extend(parts)
        else:
            out.append(ln)
    return out


def _local_parse_syllabus(files_data):
    """
    Deterministic, strictly file-grounded parser that extracts Subjects, Chapters,
    Topics, Importance, Weightage, Deadlines, and Difficulty from uploaded files.
    """
    extracted_topics = []
    detected_deadlines = []

    subject_re = re.compile(r"^(?:#\s+|(?:subject|course|module\s+code|paper)\s*[:\-]\s*)(.+)$", re.IGNORECASE)
    chapter_re = re.compile(
        r"^(?:##\s+|(?:chapter|unit|module|week|section|part)\s*(?:[ivxlcdm]+|\d+(?:\.\d+)?)\s*[:\.\-]?\s*)(.+)$",
        re.IGNORECASE
    )
    bullet_re = re.compile(r"^(?:[-*•▪◦]+|\d+(?:\.\d+)*[\.\)])\s+(.+)$")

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

        if not subject_tag and lines:
            first_match = subject_re.match(lines[0])
            if first_match:
                current_subject = _smart_truncate(first_match.group(1), 80)
            elif len(lines[0]) <= 60 and not bullet_re.match(lines[0]) and not chapter_re.match(lines[0]):
                if ":" not in lines[0] or lines[0].lower().startswith(("cs", "math", "bio", "chem", "phy", "eng", "hist", "econ")):
                    current_subject = _smart_truncate(lines[0].strip(" :#-"), 80)

        for idx, line in enumerate(lines):
            # Strip markdown bold/heading decorators gently
            clean_md = re.sub(r"\*\*(.+?)\*\*", r"\1", line).strip()

            dl = _extract_deadline(clean_md)
            if dl:
                file_deadline = dl
                if any(w in clean_md.lower() for w in ("exam", "midterm", "final", "due", "deadline", "submission", "project", "quiz", "assignment", "test")):
                    detected_deadlines.append({
                        "subject": current_subject,
                        "label": _smart_truncate(clean_md, 120),
                        "deadline": dl
                    })

            subj_m = subject_re.match(clean_md)
            if subj_m:
                cand = re.sub(r"^#+\s*", "", subj_m.group(1)).strip()
                if cand:
                    current_subject = _smart_truncate(cand, 80)
                    current_chapter = "Core Topics"
                continue

            chap_m = chapter_re.match(clean_md)
            if chap_m:
                chap_body = chap_m.group(1).strip()
                wt = _extract_weightage(clean_md)
                if " - " in chap_body:
                    chap_name, first_topic = chap_body.split(" - ", 1)
                    prefix = clean_md.split(":", 1)[0].strip() if ":" in clean_md else clean_md.split(" ", 2)[0]
                    current_chapter = _smart_truncate(f"{prefix}: {chap_name.strip()}", 100)
                    topic_label = (
                        first_topic.split(":", 1)[0].strip()
                        if (":" in first_topic and len(first_topic.split(":", 1)[0]) <= 45)
                        else _smart_truncate(first_topic, 90)
                    )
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
                    current_chapter = _smart_truncate(re.sub(r"^#+\s*", "", clean_md), 100)
                continue

            # Markdown ### subheadings as topics or chapters
            if clean_md.startswith("### "):
                sub_title = clean_md[4:].strip()
                if sub_title:
                    extracted_topics.append({
                        "subject_name": current_subject,
                        "chapter_title": current_chapter,
                        "topic_name": _smart_truncate(sub_title, 110),
                        "importance": _guess_importance(sub_title),
                        "weightage": _extract_weightage(sub_title),
                        "deadline": dl or file_deadline,
                        "difficulty": _guess_difficulty(sub_title),
                        "source_file": filename,
                        "source_excerpt": _smart_truncate(sub_title, 260)
                    })
                continue

            topics_line_m = re.match(r"^(?:topics?|subtopics?|contents?|key\s+concepts?|syllabus)\s*[:\-]\s*(.+)$", clean_md, re.IGNORECASE)
            if topics_line_m:
                items = [t.strip() for t in re.split(r"[,;|]", topics_line_m.group(1)) if t.strip()]
                wt = _extract_weightage(clean_md)
                for item in items:
                    extracted_topics.append({
                        "subject_name": current_subject,
                        "chapter_title": current_chapter,
                        "topic_name": _smart_truncate(item, 110),
                        "importance": _guess_importance(clean_md, wt),
                        "weightage": wt,
                        "deadline": dl or file_deadline,
                        "difficulty": _guess_difficulty(item),
                        "source_file": filename,
                        "source_excerpt": _smart_truncate(clean_md, 260)
                    })
                continue

            b_m = bullet_re.match(clean_md)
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

            if len(clean_md) <= 65 and clean_md.endswith(":") and idx + 1 < len(lines):
                current_chapter = _smart_truncate(clean_md.rstrip(":"), 100)
                continue

            if len(clean_md) >= 15 and not clean_md.lower().startswith(("page ", "note:", "date:", "instructor:", "professor:")):
                wt = _extract_weightage(clean_md)
                if ":" in clean_md and len(clean_md.split(":", 1)[0]) <= 55:
                    head = clean_md.split(":", 1)[0].strip()
                elif " is " in clean_md and len(clean_md.split(" is ", 1)[0]) <= 45:
                    head = clean_md.split(" is ", 1)[0].strip()
                else:
                    words = [w for w in re.findall(r"[A-Za-z0-9\-]+", clean_md) if w.lower() not in STOPWORDS]
                    head = " ".join(words[:5]).strip() or _smart_truncate(clean_md, 60)
                extracted_topics.append({
                    "subject_name": current_subject,
                    "chapter_title": current_chapter,
                    "topic_name": _smart_truncate(head, 110),
                    "importance": _guess_importance(clean_md, wt),
                    "weightage": wt,
                    "deadline": dl or file_deadline,
                    "difficulty": _guess_difficulty(clean_md),
                    "source_file": filename,
                    "source_excerpt": _smart_truncate(clean_md, 260)
                })

        file_has_topics = any(t["source_file"] == filename for t in extracted_topics)
        if not file_has_topics:
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 16]
            for s_idx, sent in enumerate(sentences[:18]):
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

    seen = set()
    unique_topics = []
    for t in extracted_topics:
        key = (t["subject_name"].lower(), t["chapter_title"].lower(), t["topic_name"].lower())
        if key not in seen:
            seen.add(key)
            unique_topics.append(t)

    return unique_topics, detected_deadlines


def _verify_ai_topics_grounded(ai_topics, full_corpus, fallback_filename):
    """Ensure LLM-extracted topics actually trace back to uploaded files and normalize fields."""
    corpus_lower = full_corpus.lower()
    verified = []
    for item in ai_topics:
        topic_name = str(item.get("topic_name") or "").strip()
        if not topic_name:
            continue
        excerpt = str(item.get("source_excerpt") or "").strip()
        # Grounding check: verify key tokens from topic_name or excerpt appear in the corpus
        tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", f"{topic_name} {excerpt}") if w.lower() not in STOPWORDS]
        if tokens and not any(tok in corpus_lower for tok in tokens[:5]):
            continue

        diff = str(item.get("difficulty") or "Medium").strip().title()
        if diff not in {"Easy", "Medium", "Hard"}:
            diff = _guess_difficulty(f"{topic_name} {excerpt}")
        imp = str(item.get("importance") or "Medium").strip().title()
        if imp not in {"High", "Medium", "Low"}:
            imp = "Medium"

        verified.append({
            "subject_name": str(item.get("subject_name") or "Uploaded Course").strip()[:100],
            "chapter_title": str(item.get("chapter_title") or "Core Topics").strip()[:140],
            "topic_name": topic_name[:160],
            "importance": imp,
            "weightage": str(item.get("weightage") or "").strip()[:50],
            "deadline": _normalize_deadline_iso(str(item.get("deadline") or "").strip())[:50],
            "difficulty": diff,
            "source_file": str(item.get("source_file") or fallback_filename).strip()[:180],
            "source_excerpt": excerpt[:300]
        })
    return verified


def analyze_syllabus_files(files_data):
    """
    Analyze all uploaded syllabus/notes files.
    Uses Gemini or OpenAI if configured (strictly grounded in files),
    otherwise uses the deterministic local parser.
    """
    local_topics, local_deadlines = _local_parse_syllabus(files_data)
    combined_corpus = "\n\n".join(
        f"=== FILE: {f.get('filename')} (Subject tag: {f.get('subject_tag') or 'auto'}) ===\n{f.get('extracted_text', '')}"
        for f in files_data if (f.get("extracted_text") or "").strip()
    )
    if not combined_corpus.strip():
        return {"topics": [], "deadlines": [], "source": "No text extracted", "summary": {}}

    fallback_fn = files_data[0].get("filename", "notes.txt") if files_data else "notes.txt"
    prompt = (
        "You are StudySync AI. Analyze ONLY the uploaded syllabus/notes below. "
        "NEVER invent subjects, chapters, deadlines, or topics that do not appear in the text.\n"
        "Extract a structured JSON object with key 'topics' (list) and 'deadlines' (list).\n"
        "Each topic object MUST have: subject_name, chapter_title, topic_name, "
        "importance ('High'|'Medium'|'Low'), weightage (e.g. '25%' or ''), "
        "deadline (YYYY-MM-DD or ''), difficulty ('Easy'|'Medium'|'Hard'), "
        "source_file, source_excerpt (verbatim quote <= 180 chars from the file).\n"
        "Each deadline object MUST have: subject, label, deadline (YYYY-MM-DD).\n\n"
        f"UPLOADED FILES:\n{combined_corpus[:18000]}"
    )

    # 1) Try Gemini if configured
    gem_res = _call_gemini_json_or_text(prompt, expect_json=True)
    if isinstance(gem_res, dict) and gem_res.get("topics"):
        verified = _verify_ai_topics_grounded(gem_res["topics"], combined_corpus, fallback_fn)
        if verified:
            return {
                "topics": verified,
                "deadlines": gem_res.get("deadlines") or local_deadlines,
                "source": "StudySync AI (Gemini Grounded)",
                "summary": _build_syllabus_summary(verified, gem_res.get("deadlines") or local_deadlines)
            }

    # 2) Try OpenAI if configured
    client = _get_openai_client()
    if client:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": "Extract structured study topics strictly from the provided text. Return valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.1
            )
            parsed = json.loads(resp.choices[0].message.content)
            ai_topics = parsed.get("topics") or []
            verified = _verify_ai_topics_grounded(ai_topics, combined_corpus, fallback_fn)
            if verified:
                dls = parsed.get("deadlines") or local_deadlines
                return {
                    "topics": verified,
                    "deadlines": dls,
                    "source": "StudySync AI (Grounded)",
                    "summary": _build_syllabus_summary(verified, dls)
                }
        except Exception as err:
            print("OpenAI syllabus analysis fallback:", err)

    return {
        "topics": local_topics,
        "deadlines": local_deadlines,
        "source": "StudySync Grounded Analyzer",
        "summary": _build_syllabus_summary(local_topics, local_deadlines)
    }


def _build_syllabus_summary(topics, deadlines):
    subjects = sorted({t["subject_name"] for t in topics})
    chapters = sorted({(t["subject_name"], t["chapter_title"]) for t in topics})
    return {
        "subjects_count": len(subjects),
        "chapters_count": len(chapters),
        "topics_count": len(topics),
        "important_count": sum(1 for t in topics if t.get("importance") == "High"),
        "hard_count": sum(1 for t in topics if t.get("difficulty") == "Hard"),
        "medium_count": sum(1 for t in topics if t.get("difficulty") == "Medium"),
        "easy_count": sum(1 for t in topics if t.get("difficulty") == "Easy"),
        "deadlines_count": len(deadlines)
    }


# -----------------------------
# 3. MANAGEABLE STUDY SCHEDULE
# -----------------------------

def generate_study_schedule(
    topics,
    hours_per_day=3.0,
    exam_date="",
    weak_topics=None,
    preferred_start="09:00",
    max_topics_per_day=3
):
    """
    Generate a realistic, non-overwhelming weekly study plan strictly from analyzed topics:
    - Max 2-3 topics per day (never overloads)
    - Balances Easy/Medium/Hard (avoids back-to-back Hard topics)
    - Includes 10-15 min scheduled breaks between study blocks
    - Includes dedicated Revision days (Day 4 mid-week review + Day 7 full recall)
    - Prioritizes weak topics & high-importance topics
    """
    if not topics:
        return []

    weak_set = {str(w).strip().lower() for w in (weak_topics or []) if str(w).strip()}
    hours_per_day = max(1.0, min(float(hours_per_day or 3.0), 8.0))
    daily_study_minutes = int(hours_per_day * 60)
    capped_max = max(2, min(int(max_topics_per_day or 3), 3))
    max_topics_today = 2 if hours_per_day <= 2.5 else capped_max

    try:
        datetime.strptime(preferred_start, "%H:%M")
    except Exception:
        preferred_start = "09:00"

    scored = []
    for idx, t in enumerate(topics):
        t_copy = dict(t)
        is_weak = bool(t_copy.get("is_weak")) or (
            t_copy.get("topic_name", "").lower() in weak_set
            or str(t_copy.get("id", "")) in weak_set
        )
        imp_score = {"High": 30, "Medium": 15, "Low": 5}.get(t_copy.get("importance", "Medium"), 15)
        diff_score = {"Hard": 12, "Medium": 8, "Easy": 4}.get(t_copy.get("difficulty", "Medium"), 8)
        weak_score = 40 if is_weak else 0
        dl_score = 20 if t_copy.get("deadline") else 0
        t_copy["_priority_score"] = weak_score + imp_score + diff_score + dl_score - (idx * 0.01)
        t_copy["_weak"] = is_weak
        scored.append(t_copy)

    scored.sort(key=lambda x: -x["_priority_score"])

    today = datetime.now().date()
    days_count = 7
    if exam_date:
        try:
            ex = datetime.fromisoformat(exam_date[:10]).date()
            diff_days = (ex - today).days + 1
            if 2 <= diff_days <= 14:
                days_count = diff_days
        except ValueError:
            pass

    schedule_blocks = []
    used_keys = set()

    def _pick_next(preferred_diff=None, allow_repeat=False):
        for t in scored:
            key = (t["subject_name"], t["topic_name"])
            if not allow_repeat and key in used_keys:
                continue
            if preferred_diff and t.get("difficulty") != preferred_diff:
                continue
            return t
        return None

    for day_offset in range(days_count):
        day_date = today + timedelta(days=day_offset)
        day_label = day_date.strftime("%a, %b %d")
        is_revision_day = (day_offset == days_count - 1) or (days_count >= 6 and day_offset == 3)

        chosen = []
        if is_revision_day:
            # Review weak, hard, or previously studied high-importance topics
            rev_pool = [t for t in scored if t["_weak"] or t.get("importance") == "High"] or scored
            for t in rev_pool:
                if len(chosen) >= min(2, max_topics_today):
                    break
                if t not in chosen:
                    chosen.append(t)
        else:
            for slot_idx in range(max_topics_today):
                # Alternate difficulty so Hard topics never sit back-to-back
                if slot_idx > 0 and chosen[-1].get("difficulty") == "Hard":
                    picked = _pick_next("Easy") or _pick_next("Medium") or _pick_next()
                elif slot_idx == 0:
                    picked = _pick_next()
                else:
                    picked = _pick_next("Medium") or _pick_next("Easy") or _pick_next()

                if not picked:
                    picked = _pick_next(allow_repeat=True)
                if picked and (picked not in chosen or len(scored) < max_topics_today):
                    if chosen and chosen[-1].get("difficulty") == "Hard" and picked.get("difficulty") == "Hard":
                        alt = _pick_next("Easy") or _pick_next("Medium")
                        if alt and alt not in chosen:
                            picked = alt
                    chosen.append(picked)
                    used_keys.add((picked["subject_name"], picked["topic_name"]))

        if not chosen:
            chosen = [scored[day_offset % len(scored)]]

        cursor = datetime.combine(day_date, datetime.strptime(preferred_start, "%H:%M").time())
        per_topic_min = max(25, min(60, daily_study_minutes // len(chosen)))
        per_topic_min = max(25, (per_topic_min // 5) * 5)

        for idx, topic in enumerate(chosen):
            block_end = cursor + timedelta(minutes=per_topic_min)
            block_type = "Revision" if is_revision_day else "Study"
            note = (
                "Weak topic priority review"
                if topic["_weak"]
                else (
                    "Revision & active recall"
                    if is_revision_day
                    else f"Chapter: {topic.get('chapter_title', 'Core Topics')}"
                )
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
                    "notes": "Scheduled break to prevent burnout"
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

    for t in topics:
        if subj_low and t.get("subject_name", "").lower() != subj_low:
            continue
        if chap_low and chap_low != "all chapters" and t.get("chapter_title", "").lower() != chap_low:
            continue
        exc = (t.get("source_excerpt") or "").strip()
        if exc:
            candidate_lines.append((exc, t.get("chapter_title", "Core"), t.get("topic_name", "Topic")))

    for f in uploaded_files:
        f_subj = (f.get("subject_tag") or "").strip().lower()
        text = (f.get("extracted_text") or "").strip()
        if not text:
            continue
        fname_low = (f.get("filename") or "").lower()
        matches_subject = (
            not subj_low
            or f_subj == subj_low
            or subj_low in text.lower()
            or subj_low in fname_low
        )
        if not matches_subject:
            continue
        lines = [ln.strip() for ln in re.split(r"\n+|(?<=[.!?])\s+", text) if len(ln.strip()) >= 16]
        current_chap = "Uploaded Notes"
        for ln in lines:
            if re.match(r"^(chapter|unit|module|week|section)\b", ln, re.IGNORECASE):
                current_chap = ln[:80]
                continue
            if chap_low and chap_low != "all chapters":
                if chap_low not in current_chap.lower() and chap_low not in ln.lower():
                    continue
            candidate_lines.append((ln, current_chap, current_chap))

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


def _verify_questions_grounded(questions, notes_corpus):
    corpus_low = notes_corpus.lower()
    verified = []
    for q in questions:
        quote = str(q.get("source_quote") or "").strip()
        q_text = str(q.get("question") or "").strip()
        ans = str(q.get("correct_answer") or "").strip()
        if not q_text or not ans:
            continue
        check_tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", quote or q_text) if w.lower() not in STOPWORDS]
        if check_tokens and not any(tok in corpus_low for tok in check_tokens[:4]):
            continue
        verified.append({
            "type": "tf" if str(q.get("type", "")).lower() == "tf" else "mcq",
            "difficulty": q.get("difficulty") if q.get("difficulty") in {"Easy", "Medium", "Hard"} else "Medium",
            "topic": str(q.get("topic") or "Topic"),
            "chapter": str(q.get("chapter") or "Core"),
            "question": q_text,
            "options": q.get("options") or (["True", "False"] if str(q.get("type", "")).lower() == "tf" else [ans]),
            "correct_answer": ans,
            "explanation": str(q.get("explanation") or f"Supported by your notes: {quote}"),
            "source_quote": quote
        })
    return verified


def generate_quiz_from_notes(subject, chapter, uploaded_files, topics, count=10):
    """
    Generate up to 10 MCQ + True/False questions strictly from uploaded notes.
    Returns {"found": bool, "message": str, "questions": [...]}.
    """
    lines = _gather_grounded_sentences(subject, chapter, uploaded_files, topics)
    if not lines and chapter and chapter.lower() != "all chapters":
        lines = _gather_grounded_sentences(subject, "All chapters", uploaded_files, topics)
    if not lines:
        return {
            "found": False,
            "message": "Not found in your notes. Please upload syllabus or study notes covering this subject/chapter first.",
            "questions": []
        }

    notes_corpus = "\n".join(f"[{chap} / {top}] {ln}" for ln, chap, top in lines[:85])
    prompt = (
        f"Create a quiz of up to {count} questions (mix of MCQ and True/False, mixed Easy/Medium/Hard) "
        f"for Subject '{subject}' (Chapter: '{chapter or 'All'}') STRICTLY and ONLY from the uploaded notes below.\n"
        "RULES:\n"
        "1. NEVER use outside knowledge. If a fact is not in the notes, do NOT ask about it.\n"
        "2. If there are fewer facts than requested, return only questions supported by the notes.\n"
        "3. Return valid JSON: {\"questions\": [{\"type\": \"mcq\"|\"tf\", \"difficulty\": \"Easy\"|\"Medium\"|\"Hard\", "
        "\"topic\": \"...\", \"chapter\": \"...\", \"question\": \"...\", \"options\": [...], "
        "\"correct_answer\": \"...\", \"explanation\": \"...\", \"source_quote\": \"exact quote from notes\"}]}\n\n"
        f"UPLOADED NOTES:\n{notes_corpus[:14000]}"
    )

    gem_res = _call_gemini_json_or_text(prompt, expect_json=True)
    if isinstance(gem_res, dict) and gem_res.get("questions"):
        qs = _verify_questions_grounded(gem_res["questions"], notes_corpus)
        if qs:
            return {"found": True, "message": f"Generated {len(qs[:count])} grounded question(s) from your uploaded notes.", "questions": qs[:count]}

    client = _get_openai_client()
    if client and len(notes_corpus) >= 40:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2
            )
            parsed = json.loads(resp.choices[0].message.content)
            qs = _verify_questions_grounded(parsed.get("questions") or [], notes_corpus)
            if qs:
                return {"found": True, "message": f"Generated {len(qs[:count])} grounded question(s) from your uploaded notes.", "questions": qs[:count]}
        except Exception as err:
            print("OpenAI quiz fallback:", err)

    # Local deterministic note-grounded quiz builder
    terms_pool = _extract_key_terms(lines)
    questions = []
    # Pre-collect definitions ("Term: Explanation" or "Term - Explanation") for realistic MCQ distractors
    def_pairs = []
    for ln, ch, tp in lines:
        cl = re.sub(r"^[-*•\d\.\)\s]+", "", ln).strip()
        if ":" in cl and 3 <= len(cl.split(":", 1)[0].strip()) <= 50 and len(cl.split(":", 1)[1].strip()) >= 8:
            def_pairs.append((cl.split(":", 1)[0].strip(), cl.split(":", 1)[1].strip(), ch, tp, cl))

    for q_num, (line, chap, top) in enumerate(lines):
        if len(questions) >= count:
            break
        clean_line = re.sub(r"^[-*•\d\.\)\s]+", "", line).strip()
        if len(clean_line) < 12:
            continue
        diff = _guess_difficulty(clean_line)

        if q_num % 3 != 2:  # Build MCQ (~2/3 of questions)
            # Strategy A: Definition MCQ using real uploaded descriptions as distractors
            if ":" in clean_line and len(clean_line.split(":", 1)[0].strip()) <= 50:
                term, desc = [p.strip() for p in clean_line.split(":", 1)]
                other_descs = [d for t, d, _, _, _ in def_pairs if t.lower() != term.lower() and d.lower() != desc.lower()]
                if len(desc) >= 8 and len(other_descs) >= 2:
                    distractors = [d[:110] for d in other_descs[:3]]
                    while len(distractors) < 3:
                        distractors.append("Not described in this section of your notes")
                    ans_text = desc[:110]
                    options = [ans_text] + distractors[:3]
                    shift = q_num % 4
                    options = options[shift:] + options[:shift]
                    questions.append({
                        "type": "mcq",
                        "difficulty": diff,
                        "topic": top,
                        "chapter": chap,
                        "question": f"According to your uploaded notes, what describes \"{term}\"?",
                        "options": options,
                        "correct_answer": ans_text,
                        "explanation": f"From your notes ({chap} — {top}): \"{clean_line[:180]}\"",
                        "source_quote": clean_line[:180]
                    })
                    continue

            # Strategy B: Blank-out key term in note sentence
            words_in_line = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{3,20}\b", clean_line) if w.lower() not in STOPWORDS]
            if words_in_line:
                target_word = max(words_in_line, key=len)
                blanked = re.sub(rf"\b{re.escape(target_word)}\b", "______", clean_line, count=1)
                distractors = [t for t in terms_pool if t.lower() != target_word.lower() and t.lower() not in clean_line.lower()][:3]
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
                        "question": f"Complete the statement from your notes: \"{blanked[:165]}\"",
                        "options": options,
                        "correct_answer": target_word,
                        "explanation": f"From your notes ({chap} — {top}): \"{clean_line[:180]}\"",
                        "source_quote": clean_line[:180]
                    })
                    continue

        # Strategy C: True/False grounded directly in note line
        is_true = (q_num % 2 == 0)
        statement = clean_line[:175]
        if not is_true:
            words_in_line = [w for w in re.findall(r"\b[A-Za-z][A-Za-z0-9\-]{4,20}\b", clean_line) if w.lower() not in STOPWORDS]
            swap = next((t for t in terms_pool if t.lower() not in clean_line.lower()), None)
            if words_in_line and swap:
                candidate = re.sub(rf"\b{re.escape(words_in_line[-1])}\b", swap, clean_line, count=1)[:175]
                if candidate.lower() != statement.lower():
                    statement = candidate
                else:
                    is_true = True
            else:
                is_true = True

        questions.append({
            "type": "tf",
            "difficulty": diff,
            "topic": top,
            "chapter": chap,
            "question": f"True or False (based on your notes): {statement}",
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

    notes_corpus = "\n".join(f"[{chap} / {top}] {ln}" for ln, chap, top in lines[:65])
    prompt = (
        f"Create up to {count} study flashcards for Subject '{subject}' (Chapter: '{chapter or 'All'}') "
        "STRICTLY from the uploaded notes below. Never include facts not present in the notes.\n"
        "Return valid JSON: {\"flashcards\": [{\"chapter\": \"...\", \"topic\": \"...\", "
        "\"front\": \"question or prompt\", \"back\": \"answer from notes\", \"source_quote\": \"exact quote\"}]}\n\n"
        f"UPLOADED NOTES:\n{notes_corpus[:14000]}"
    )

    gem_res = _call_gemini_json_or_text(prompt, expect_json=True)
    if isinstance(gem_res, dict) and gem_res.get("flashcards"):
        cards = [c for c in gem_res["flashcards"] if c.get("front") and c.get("back")]
        if cards:
            return {"found": True, "message": "Flashcards generated from your uploaded notes.", "flashcards": cards[:count]}

    client = _get_openai_client()
    if client and len(notes_corpus) >= 40:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                response_format={"type": "json_object"},
                messages=[{"role": "user", "content": prompt}],
                temperature=0.2
            )
            parsed = json.loads(resp.choices[0].message.content)
            cards = [c for c in (parsed.get("flashcards") or []) if c.get("front") and c.get("back")]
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
    If no supporting content is found, returns 'Not found in your notes.'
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
            s_clean = sent.strip()
            if len(s_clean) < 6:
                continue
            s_low = s_clean.lower()
            hits = sum(1 for w in q_words if w in s_low)
            if hits > 0:
                matches.append((hits, s_clean, f.get("filename", "notes")))

    matches.sort(key=lambda x: -x[0])
    if not matches or matches[0][0] == 0:
        return {"found": False, "answer": "Not found in your notes."}

    top_snippets = matches[:4]
    ctx = "\n".join(f"[{fn}] {s}" for _, s, fn in top_snippets)
    strict_prompt = (
        "Answer ONLY using the excerpts below from the student's uploaded notes. "
        "If the excerpts do not answer the question, reply with the exact string: Not found in your notes.\n\n"
        f"Excerpts:\n{ctx}\n\nQuestion: {q}"
    )

    gem_ans = _call_gemini_json_or_text(strict_prompt, expect_json=False)
    if gem_ans:
        return {"found": "not found in your notes" not in gem_ans.lower(), "answer": gem_ans}

    client = _get_openai_client()
    if client:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                messages=[{"role": "user", "content": strict_prompt}],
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


def generate_daily_plan(context):
    """
    Generate a balanced daily student plan delegating AI work to ai_agent.py.
    """
    prompt = (
        "Create a balanced, realistic daily student study plan based strictly on the context JSON below. "
        "Include academic priorities, scheduled breaks, meals, personal goals, and rest. Return clear plain text.\n\n"
        f"{json.dumps(context)}"
    )
    gem_plan = _call_gemini_json_or_text(prompt, expect_json=False)
    if gem_plan:
        return {"plan": gem_plan, "source": "StudySync AI (Gemini)"}

    client = _get_openai_client()
    if client:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini",
                messages=[{"role": "user", "content": prompt}],
                temperature=0.3
            )
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return {"plan": txt, "source": "StudySync AI"}
        except Exception as err:
            print("OpenAI daily plan fallback:", err)
##Improvement much needed


# -----------------------------
# SUMMARISER (used by the AI Study Buddy upload flow)
# -----------------------------

def summarize_text(text, filename="notes"):
    """Summarise an uploaded file. Gemini -> OpenAI -> local extractive fallback.
    Only uses the file's own text. Returns {summary, key_points, source}."""
    text = (text or "").strip()
    if not text:
        return {"summary": "I couldn't read any text in this file.", "key_points": [], "source": "none"}
    prompt = (
        "Summarise ONLY the study material below for a student. Return JSON with keys "
        "'summary' (3-5 sentences) and 'key_points' (5-8 short bullet strings). "
        "Do not add facts that are not in the text.\n\n"
        f"FILE: {filename}\n{text[:16000]}"
    )
    res = _call_gemini_json_or_text(prompt, expect_json=True)
    if isinstance(res, dict) and res.get("summary"):
        return {"summary": res["summary"], "key_points": res.get("key_points") or [], "source": "Gemini"}
    client = _get_openai_client()
    if client:
        try:
            r = client.chat.completions.create(
                model="gpt-4.1-mini", response_format={"type": "json_object"}, temperature=0.2,
                messages=[{"role": "user", "content": prompt}])
            res = json.loads(r.choices[0].message.content)
            if res.get("summary"):
                return {"summary": res["summary"], "key_points": res.get("key_points") or [], "source": "OpenAI"}
        except Exception as err:
            print("OpenAI summary fallback:", err)
    # local extractive summary: rank sentences by keyword frequency
    sents = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if 25 <= len(x.strip()) <= 260]
    freq = {}
    for w in re.findall(r"[A-Za-z]{4,}", text.lower()):
        if w not in STOPWORDS:
            freq[w] = freq.get(w, 0) + 1
    ranked = sorted(sents, key=lambda x: -sum(freq.get(w, 0) for w in re.findall(r"[A-Za-z]{4,}", x.lower())) / (len(x) ** 0.5))
    top = ranked[:6]
    top.sort(key=sents.index)
    return {"summary": " ".join(top[:3]) or text[:400], "key_points": top[:6], "source": "Local summariser"}
