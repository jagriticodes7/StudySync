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
import csv
import io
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


ADMIN_BOILERPLATE_RE = re.compile(
    r"^(?:"
    r"institute\s*/?\s*school|department|programme|program\b|course\s+title|course\s+code|"
    r"session\b|semester\s*/?\s*batch|l-t-p|no\.?\s*of\s+hours|course\s+credits?|"
    r"pre-?requisite|nheqf|course\s+coordinator|sdg\s+number|course\s+plan|"
    r"course\s+handout|course\s+outcomes?\s*\(?cos?\)?|co\s*[1-9]\b|"
    r"evaluation\s+component|sessional\s+test-wise|formative|summative|total\b|"
    r"designation|prepared\s+by|verified\s+by|approved\s+by|head-academic|dean\b|"
    r"signature\b|date\s*\(dd|academic\s+integrity|reference\s+textbooks?|"
    r"refer\s+to\s+course|coding\s+policy|page\s+\d+\s*/\s*\d+|"
    r"scope\s+and\s+objectives|the\s+main\s+objectives|minimum\s+\d+%?\s+attendance|"
    r"education\s+at\s+chitkara|chitkara\s+|b\.?\s*e\.?\s*\(?computer|"
    r"component\s*[1-9]\b"
    r")",
    re.IGNORECASE,
)


def _is_boilerplate_line(line):
    clean = re.sub(r"^[\s•*\-\d.)]+", "", (line or "")).strip()
    if not clean or len(clean) < 4:
        return True
    if ADMIN_BOILERPLATE_RE.search(clean):
        return True
    if re.search(r"(?:chitkara\s+university|safeguarding\s+intellectual\s+property|severe\s+academic\s+penalties|dr\.?\s+[a-z]+\s+[a-z]+$)", clean, re.I):
        return True
    if re.fullmatch(r"(?:CO\d+[\s,]*)+", clean, re.I):
        return True
    return False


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
            if first_match and not _is_boilerplate_line(lines[0]):
                current_subject = _smart_truncate(first_match.group(1), 80)
            elif len(lines[0]) <= 60 and not bullet_re.match(lines[0]) and not chapter_re.match(lines[0]) and not _is_boilerplate_line(lines[0]):
                if ":" not in lines[0] or lines[0].lower().startswith(("cs", "math", "bio", "chem", "phy", "eng", "hist", "econ")):
                    current_subject = _smart_truncate(lines[0].strip(" :#-"), 80)

        for idx, line in enumerate(lines):
            # Strip markdown bold/heading decorators gently
            clean_md = re.sub(r"\*\*(.+?)\*\*", r"\1", line).strip()
            if _is_boilerplate_line(clean_md):
                continue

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
                if cand and not _is_boilerplate_line(cand):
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
                    if topic_label and not _is_boilerplate_line(topic_label):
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
                if sub_title and not _is_boilerplate_line(sub_title):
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
                    if _is_boilerplate_line(item):
                        continue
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
                if _is_boilerplate_line(content):
                    continue
                wt = _extract_weightage(content)
                if ":" in content and len(content.split(":", 1)[0]) <= 50:
                    topic_name = content.split(":", 1)[0].strip()
                elif " - " in content and len(content.split(" - ", 1)[0]) <= 50:
                    topic_name = content.split(" - ", 1)[0].strip()
                else:
                    topic_name = _smart_truncate(content, 85)
                if _is_boilerplate_line(topic_name):
                    continue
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
                if _is_boilerplate_line(head):
                    continue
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
        # A file explicitly tagged to another subject must never leak into this quiz.
        # Untagged CHO/handout files may still match by a clear subject mention.
        if subj_low and f_subj and f_subj != subj_low:
            continue
        matches_subject = (
            not subj_low
            or f_subj == subj_low
            or (not f_subj and (subj_low in text.lower() or subj_low in fname_low))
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
    """Normalize AI output and reject malformed or unsupported questions."""
    corpus_low = notes_corpus.lower()
    verified = []
    for q in questions:
        quote = str(q.get("source_quote") or "").strip()
        q_text = str(q.get("question") or "").strip()
        ans = str(q.get("correct_answer") or "").strip()
        q_type = "tf" if str(q.get("type", "")).lower() in {"tf", "true_false", "true/false"} else "mcq"
        if not q_text or not ans or not quote:
            continue
        # A source quote must materially overlap the supplied study corpus.
        quote_tokens = [w.lower() for w in re.findall(r"[A-Za-z0-9]{3,}", quote) if w.lower() not in STOPWORDS]
        if not quote_tokens or sum(tok in corpus_low for tok in quote_tokens) < min(3, len(quote_tokens)):
            continue
        raw_options = q.get("options") or []
        options = [str(x.get("label") if isinstance(x, dict) else x).strip() for x in raw_options]
        if q_type == "tf":
            options = ["True", "False"]
            if ans.lower() not in {"true", "false"}:
                continue
            ans = "True" if ans.lower() == "true" else "False"
        else:
            # Keep only complete four-option questions with exactly one keyed answer.
            if len(options) != 4 or len({x.casefold() for x in options}) != 4:
                continue
            matches = [x for x in options if x.casefold() == ans.casefold()]
            if len(matches) != 1:
                continue
            ans = matches[0]
        verified.append({
            "type": q_type,
            "difficulty": q.get("difficulty") if q.get("difficulty") in {"Easy", "Medium", "Hard"} else "Medium",
            "topic": str(q.get("topic") or "Topic"),
            "chapter": str(q.get("chapter") or "Core"),
            "question": q_text,
            "options": options,
            "correct_answer": ans,
            "explanation": str(q.get("explanation") or f"Supported by your notes: {quote}"),
            "source_quote": quote
        })
    return verified


def generate_quiz_from_notes(subject, chapter, uploaded_files, topics, count=10):
    """
    Generate exam-style MCQ + True/False questions strictly from uploaded notes (up to 30).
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
        f"Create {count} high-quality exam-practice questions for '{subject}', chapter '{chapter or 'All'}', "
        "using ONLY the supplied notes. Aim for a balanced mix: about 20% recall, 40% conceptual understanding, "
        "and 40% application/analysis. Include realistic scenarios, compare-and-contrast, cause/effect, "
        "multi-step reasoning and common misconceptions where the notes support them. Vary Easy/Medium/Hard; "
        "at least one-third should be Hard when the material supports it. Avoid trivial wording tricks and repeated facts.\n"
        "Every MCQ must have exactly four distinct, plausible options from the same subject area and exactly one "
        "correct answer. Never use 'all of the above' or 'none of the above'. True/False claims must be precise. "
        "Give a concise but teaching-focused explanation that explains the reasoning, plus an exact supporting quote. "
        "Do not create a question if its answer cannot be proven from the notes. Do not invent missing facts. "
        "Return JSON: {\"questions\":[{\"type\":\"mcq\" or \"tf\",\"difficulty\":\"Easy\"/\"Medium\"/\"Hard\","
        "\"topic\":\"...\",\"chapter\":\"...\",\"question\":\"...\",\"options\":[...],"
        "\"correct_answer\":\"exact option text or True/False\",\"explanation\":\"...\","
        "\"source_quote\":\"verbatim supporting quote\"}]}\n\n"
        f"SOURCE NOTES:\n{notes_corpus[:22000]}"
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
                if len(desc) >= 8 and len(other_descs) >= 3:
                    distractors = [d[:110] for d in other_descs[:3]]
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
                if len(distractors) >= 3:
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
        f"Create {count} useful active-recall flashcards for '{subject}', chapter '{chapter or 'All'}', "
        "strictly from the supplied notes. Cover the breadth of the material without duplicates. "
        "Use varied prompts: define/explain, distinguish two concepts, list steps, explain why/how, "
        "complete a process, interpret a stated example, and recall key conditions. Keep each front focused "
        "on one thing and each back concise but complete; include a tiny example only when the notes provide one. "
        "Do not make vague cards such as 'what should you remember?' or introduce outside facts. "
        "Return JSON {\"flashcards\":[{\"chapter\":\"...\",\"topic\":\"...\","
        "\"front\":\"one clear recall question\",\"back\":\"accurate answer\","
        "\"source_quote\":\"exact quote from notes\"}]}\n\n"
        f"SOURCE NOTES:\n{notes_corpus[:22000]}"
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
    Legacy free-text daily plan (Gemini -> OpenAI -> basic list). The main planner now lives in
    planner_engine.py (real time blocks); this stays as a safe text fallback and never returns None.
    """
    prompt = (
        "Create a balanced, realistic daily student study plan based strictly on the context JSON below. "
        "Include academic priorities, scheduled breaks, meals, personal goals, and rest. Return clear plain text.\n\n"
        f"{json.dumps(context, default=str)}"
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

    tasks = context.get("pending_tasks") or []
    lines = [f"- {t.get('title')} ({t.get('priority')} priority, {t.get('subject')})" for t in tasks]
    return {"plan": "PRIORITY TASKS\n" + ("\n".join(lines) or "No pending tasks."), "source": "Basic planner"}


def generate_coach_note(summary):
    """
    Short, warm 2-3 sentence note shown above the day plan. The AI may only COMMENT on the plan;
    it never changes times (those come from planner_engine.py). Falls back to a local message.
    `summary` is a small dict: name, mood, study_minutes, classes, next_deadline, streak, schedule (text).
    """
    prompt = (
        "You are StudySync, an upbeat but honest study coach for a college student. Write 2-3 short "
        "sentences (max 60 words, no lists, at most one emoji) about TODAY'S plan below. Mention the most "
        "important thing to do first and one small encouragement. Do not invent tasks or times.\n\n"
        f"{json.dumps(summary, default=str)[:3500]}"
    )
    note = _call_gemini_json_or_text(prompt, expect_json=False)
    if note:
        return {"note": note.strip(), "source": "Gemini"}
    client = _get_openai_client()
    if client:
        try:
            resp = client.chat.completions.create(
                model="gpt-4.1-mini", temperature=0.5,
                messages=[{"role": "user", "content": prompt}])
            txt = (resp.choices[0].message.content or "").strip()
            if txt:
                return {"note": txt, "source": "OpenAI"}
        except Exception as err:
            print("OpenAI coach note fallback:", err)

    name = summary.get("name") or "friend"
    mins = summary.get("study_minutes", 0)
    mood = summary.get("mood")
    if mood == "low":
        return {"note": f"Easy day, {name}. Just {mins} minutes of study is planned. Do the first block and "
                        "that already counts as a win. Rest is part of the plan too.", "source": "Local"}
    first = summary.get("first_target")
    lead = f"Start with \"{first}\" while your energy is fresh. " if first else ""
    streak = summary.get("streak", 0)
    tail = f"Finish today and your {streak + 1}-day streak grows." if streak else "One finished block today starts a streak."
    return {"note": f"{lead}{mins} focused minutes are planned around your classes. {tail}", "source": "Local"}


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
        "You are an excellent exam-focused study-note editor. Use ONLY the uploaded material; do not add facts. "
        "Return JSON with: summary (a clear, detailed overview in 2-4 short paragraphs, not a generic 3-sentence blurb), "
        "key_points (8-12 specific bullets), chapter_outline (array of objects with heading and concise explanation), "
        "key_terms (array of term and definition objects using only definitions supported by the source), "
        "exam_focus (array of likely examinable ideas explicitly emphasized or repeated in the source), "
        "and revision_questions (5 short self-test questions, no answers). Preserve the source's terminology, "
        "distinguish definitions from examples, retain important steps/conditions/formulas exactly, and flag unclear "
        "or missing details rather than guessing. Do not claim something is important unless the source supports it.\n\n"
        f"FILE: {filename}\nSTUDY MATERIAL:\n{text[:26000]}"
    )
    res = _call_gemini_json_or_text(prompt, expect_json=True)
    if isinstance(res, dict) and res.get("summary"):
        return {"summary": res["summary"], "key_points": res.get("key_points") or [],
                "chapter_outline": res.get("chapter_outline") or [], "key_terms": res.get("key_terms") or [],
                "exam_focus": res.get("exam_focus") or [], "revision_questions": res.get("revision_questions") or [], "source": "Gemini"}
    client = _get_openai_client()
    if client:
        try:
            r = client.chat.completions.create(
                model="gpt-4.1-mini", response_format={"type": "json_object"}, temperature=0.2,
                messages=[{"role": "user", "content": prompt}])
            res = json.loads(r.choices[0].message.content)
            if res.get("summary"):
                return {"summary": res["summary"], "key_points": res.get("key_points") or [],
                        "chapter_outline": res.get("chapter_outline") or [], "key_terms": res.get("key_terms") or [],
                        "exam_focus": res.get("exam_focus") or [], "revision_questions": res.get("revision_questions") or [], "source": "OpenAI"}
        except Exception as err:
            print("OpenAI summary fallback:", err)
    # Offline structured revision sheet. Preserve section order and use the actual
    # material beneath each heading instead of returning an arbitrary handful of lines.
    raw_lines = [re.sub(r"\s+", " ", x).strip() for x in text.splitlines()]
    raw_lines = [x for x in raw_lines if x]
    heading_re = re.compile(r"^(?:chapter|unit|module|section|topic|lesson)\b|^[0-9]+[.)]\s+", re.I)
    heading_indexes = [i for i, line in enumerate(raw_lines)
                       if len(line) <= 110 and (heading_re.match(line) or (line.isupper() and len(line) >= 4))]
    outline = []
    for pos, idx in enumerate(heading_indexes[:18]):
        stop = heading_indexes[pos + 1] if pos + 1 < len(heading_indexes) else min(len(raw_lines), idx + 18)
        body = " ".join(raw_lines[idx + 1:stop]).strip()
        if body:
            explanation = body[:520]
            if len(body) > 520:
                explanation = explanation.rsplit(" ", 1)[0] + "…"
            outline.append({"heading": raw_lines[idx], "explanation": explanation})

    # Keep useful source paragraphs in their original order; cap only the amount shown.
    paragraphs = [re.sub(r"\s+", " ", p).strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) >= 70]
    if not paragraphs:
        paragraphs = [" ".join(raw_lines[i:i + 4]) for i in range(0, len(raw_lines), 4) if len(" ".join(raw_lines[i:i + 4])) >= 70]
    summary_parts = []
    used_chars = 0
    for para in paragraphs:
        if used_chars >= 4200:
            break
        piece = para[:1100]
        if len(para) > 1100:
            piece = piece.rsplit(" ", 1)[0] + "…"
        summary_parts.append(piece)
        used_chars += len(piece)
        if len(summary_parts) >= 5:
            break

    # Extract explicitly formatted definitions; never invent missing definitions.
    key_terms = []
    seen_terms = set()
    for line in raw_lines:
        match = re.match(r"^([A-Za-z][A-Za-z0-9 ()/-]{2,45})\s*[:–-]\s*(.{12,})$", line)
        if match and match.group(1).lower() not in seen_terms:
            seen_terms.add(match.group(1).lower())
            key_terms.append({"term": match.group(1).strip(), "definition": match.group(2).strip()[:360]})
            if len(key_terms) >= 20:
                break

    # Choose representative, substantive sentences for revision points.
    sentences = [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if len(x.strip()) >= 35]
    freq = {}
    for w in re.findall(r"[A-Za-z]{4,}", text.lower()):
        if w not in STOPWORDS:
            freq[w] = freq.get(w, 0) + 1
    ranked = sorted(sentences, key=lambda x: -sum(freq.get(w, 0) for w in re.findall(r"[A-Za-z]{4,}", x.lower())) / (len(x) ** 0.5))
    key_points = []
    for sentence in ranked:
        if not any(sentence.lower() in existing.lower() or existing.lower() in sentence.lower() for existing in key_points):
            key_points.append(sentence[:320])
        if len(key_points) >= 12:
            break
    revision_questions = [f"Explain the main ideas covered in {x['heading']}." for x in outline[:5]]
    revision_questions += [f"Define {x['term']} and explain its significance." for x in key_terms[:max(0, 5-len(revision_questions))]]
    exam_focus = [line for line in raw_lines if re.search(r"\b(important|key point|advantages|disadvantages|steps|types|features|formula|definition|difference)\b", line, re.I)][:12]
    return {
        "summary": "\n\n".join(summary_parts) or text[:1800],
        "key_points": key_points,
        "chapter_outline": outline,
        "key_terms": key_terms,
        "exam_focus": exam_focus,
        "revision_questions": revision_questions[:8],
        "source": "Local structured summariser"
    }


_DAY_ALIASES = {
    "mo": 0, "mon": 0, "monday": 0,
    "tu": 1, "tue": 1, "tues": 1, "tuesday": 1,
    "we": 2, "wed": 2, "wednesday": 2,
    "th": 3, "thu": 3, "thur": 3, "thurs": 3, "thursday": 3,
    "fr": 4, "fri": 4, "friday": 4,
    "sa": 5, "sat": 5, "saturday": 5,
    "su": 6, "sun": 6, "sunday": 6,
}

_SKIP_CELLS = {
    "", "x", "-", "--", "---", "na", "n/a", "none", "free", "break",
    "lunch", "lunch break", "tea break", "short break", "recess", "holiday",
}


def _parse_day_token(value):
    clean = re.sub(r"[^a-z]", "", (value or "").strip().lower())
    if clean in _DAY_ALIASES:
        return _DAY_ALIASES[clean]
    first_word = re.sub(r"[^a-z]", "", (value or "").strip().split()[0].lower()) if (value or "").strip() else ""
    return _DAY_ALIASES.get(first_word)


def _to_24h(raw, infer_pm=False):
    value = re.sub(r"\s+", "", (raw or "").strip().upper()).replace(".", ":")
    if not value:
        return None
    ampm = value[-2:] if value.endswith(("AM", "PM")) else ""
    core = value[:-2] if ampm else value
    if not re.fullmatch(r"\d{1,2}(?::\d{2})?", core):
        return None
    hh, _, mm = core.partition(":")
    hour, minute = int(hh), int(mm or 0)
    if minute < 0 or minute >= 60:
        return None
    if ampm == "PM" and hour != 12:
        hour += 12
    elif ampm == "AM" and hour == 12:
        hour = 0
    elif not ampm and infer_pm and 1 <= hour <= 7:
        hour += 12
    if not (0 <= hour <= 23):
        return None
    return f"{hour:02d}:{minute:02d}"


def _parse_time_range(text):
    pat = r"(\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)\s*(?:-|–|—|to)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)"
    m = re.search(pat, text or "", re.IGNORECASE)
    if not m:
        return None
    a_raw, b_raw = m.group(1), m.group(2)
    # Propagate trailing AM/PM to start if only end specifies it (e.g. "1:00 - 2:00 PM")
    end_ampm = re.search(r"(AM|PM)\s*$", b_raw, re.I)
    if end_ampm and not re.search(r"(AM|PM)\s*$", a_raw, re.I):
        a_hm = _to_24h(a_raw)
        b_hm = _to_24h(b_raw)
        if a_hm and b_hm and a_hm >= b_hm:
            a_raw = f"{a_raw} {end_ampm.group(1)}"
    start = _to_24h(a_raw, infer_pm=True)
    end = _to_24h(b_raw, infer_pm=True)
    if not start or not end or start >= end:
        return None
    return start, end


def _parse_cell_slot(cell_text):
    lines = [ln.strip(" *|") for ln in re.split(r"[\r\n]+", cell_text or "") if ln.strip(" *|")]
    if not lines:
        return None
    joined = " ".join(lines)
    if re.sub(r"\s+", " ", joined.strip().lower()) in _SKIP_CELLS:
        return None
    if re.fullmatch(r"(?:lunch|break|recess)(?:\s+break)?", joined.strip(), re.I):
        return None
    kind = "Lecture"
    if re.search(r"\((?:L|Lab|P|Practical)\)|\bLab\b|\bPractical\b", joined, re.I):
        kind = "Lab"
    elif re.search(r"\((?:T|Tut|Tutorial)\)|\bTutorial\b", joined, re.I):
        kind = "Tutorial"
    elif re.search(r"\bSeminar\b", joined, re.I):
        kind = "Seminar"

    room = ""
    if len(lines) > 1:
        tail = " ".join(lines[1:]).strip()
        if re.search(r"\b(?:room|rm|lab|hall|block|lt|lh|cr|cl|[a-z]{1,3}-?\d{2,4})\b", tail, re.I) and len(tail) <= 45:
            room = tail
    if not room:
        rm = re.search(r"(?:\(|\[|,|\s-\s)\s*((?:Room|Rm|Hall|Block|LT|LH|CR|Lab)\s*[-:#]?\s*[A-Za-z0-9\-]+)\s*[\)\]]?$", lines[0], re.I)
        if rm:
            room = rm.group(1).strip()

    subj = lines[0]
    subj = re.sub(r"\((?:L|Lab|P|Practical|T|Tut|Tutorial)\)", "", subj, flags=re.I)
    if room and room in subj:
        subj = subj.replace(room, "")
    subj = re.sub(r"\s*[\(\[]\s*[\)\]]\s*", " ", subj)
    subj = re.sub(r"\s+", " ", subj).strip(" -,:|*")
    if not subj or subj.lower() in _SKIP_CELLS:
        return None
    return {"subject": subj[:100], "kind": kind[:30], "room": room[:60]}


def _merge_consecutive_slots(slots):
    slots.sort(key=lambda s: (s["day"], s["start"], s["end"], s["subject"].lower()))
    merged = []
    for s in slots:
        if (
            merged
            and merged[-1]["day"] == s["day"]
            and merged[-1]["end"] == s["start"]
            and merged[-1]["subject"].lower() == s["subject"].lower()
            and merged[-1]["kind"] == s["kind"]
            and merged[-1]["room"] == s["room"]
        ):
            merged[-1]["end"] = s["end"]
        else:
            merged.append(dict(s))
    return merged


def _parse_timetable_grid(raw_rows):
    """Parse a 2D table in columnar (row-per-class), day-row matrix, or day-column matrix layout."""
    rows = [[re.sub(r"[ \t]+", " ", str(c or "").strip()) for c in r] for r in (raw_rows or [])]
    rows = [r for r in rows if any(cell for cell in r)]
    if not rows:
        return []

    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]

    # 1. Columnar table: Day | Start/Time | End | Subject | Kind | Room
    for h_idx, h_row in enumerate(rows[:4]):
        low = [c.lower() for c in h_row]
        day_col = next((i for i, c in enumerate(low) if re.search(r"\b(day|weekday)\b", c)), None)
        subj_col = next((i for i, c in enumerate(low) if re.search(r"\b(subject|course|module|class|title)\b", c)), None)
        if day_col is not None and subj_col is not None:
            start_col = next((i for i, c in enumerate(low) if re.search(r"\b(start|from|begin)\b", c)), None)
            end_col = next((i for i, c in enumerate(low) if re.search(r"\b(end|to|finish)\b", c)), None)
            time_col = next((i for i, c in enumerate(low) if re.search(r"\b(time|slot|timing|hours?)\b", c)), None)
            kind_col = next((i for i, c in enumerate(low) if re.search(r"\b(kind|type|mode)\b", c)), None)
            room_col = next((i for i, c in enumerate(low) if re.search(r"\b(room|venue|hall|location)\b", c)), None)
            out = []
            for r in rows[h_idx + 1:]:
                day = _parse_day_token(r[day_col])
                if day is None:
                    continue
                if start_col is not None and end_col is not None:
                    s_t = _to_24h(r[start_col], infer_pm=True)
                    e_t = _to_24h(r[end_col], infer_pm=True)
                    times = (s_t, e_t) if (s_t and e_t and s_t < e_t) else _parse_time_range(f"{r[start_col]}-{r[end_col]}")
                elif time_col is not None:
                    times = _parse_time_range(r[time_col])
                else:
                    times = next((_parse_time_range(c) for c in r if _parse_time_range(c)), None)
                if not times:
                    continue
                parsed = _parse_cell_slot(r[subj_col])
                if not parsed:
                    continue
                if kind_col is not None and r[kind_col]:
                    parsed["kind"] = r[kind_col][:30]
                if room_col is not None and r[room_col]:
                    parsed["room"] = r[room_col][:60]
                out.append({"day": day, "start": times[0], "end": times[1], **parsed})
            if out:
                return _merge_consecutive_slots(out)

    # 2. Time-rows x Day-columns (e.g. Time | Mon | Tue | Wed | Thu | Fri | Sat)
    for h_idx, h_row in enumerate(rows[:4]):
        day_cols = {i: _parse_day_token(c) for i, c in enumerate(h_row) if _parse_day_token(c) is not None}
        if len(day_cols) >= 3:
            out = []
            for r_idx, r in enumerate(rows[h_idx + 1:]):
                time_col = next((i for i in range(width) if i not in day_cols and _parse_time_range(r[i])), None)
                times = _parse_time_range(r[time_col]) if time_col is not None else None
                if not times:
                    # Fallback: period number in col 0
                    p_m = re.fullmatch(r"(?:slot|period|p)?\s*([1-9])", r[0].strip(), re.I)
                    if p_m:
                        h = 8 + int(p_m.group(1))
                        times = (f"{h:02d}:00", f"{h + 1:02d}:00")
                if not times:
                    continue
                for col, day in day_cols.items():
                    parsed = _parse_cell_slot(r[col])
                    if parsed:
                        out.append({"day": day, "start": times[0], "end": times[1], **parsed})
            if out:
                return _merge_consecutive_slots(out)

    # 3. Day-rows x Time-columns (e.g. Mo | 09:00-10:00 | 10:00-11:00 ...)
    day_rows = [(idx, _parse_day_token(r[0]), r) for idx, r in enumerate(rows) if _parse_day_token(r[0]) is not None]
    if day_rows:
        first_day_idx = day_rows[0][0]
        col_times = {}
        for h_row in rows[:max(1, first_day_idx)]:
            for col in range(1, width):
                if col not in col_times:
                    tr = _parse_time_range(h_row[col])
                    if tr:
                        col_times[col] = tr
        if not col_times:
            for col in range(1, width):
                h = 8 + col
                if h < 22:
                    col_times[col] = (f"{h:02d}:00", f"{h + 1:02d}:00")
        out = []
        for _, day, r in day_rows:
            for col, times in col_times.items():
                if col >= len(r):
                    continue
                parsed = _parse_cell_slot(r[col])
                if parsed:
                    out.append({"day": day, "start": times[0], "end": times[1], **parsed})
        if out:
            return _merge_consecutive_slots(out)

    return []


def _extract_docx_tables(file_path):
    ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
    tables = []
    with zipfile.ZipFile(file_path) as zf:
        if "word/document.xml" not in zf.namelist():
            return []
        root = ET.fromstring(zf.read("word/document.xml"))
    for tbl in root.findall(".//w:tbl", ns):
        grid = []
        for tr in tbl.findall("./w:tr", ns):
            row = []
            for tc in tr.findall("./w:tc", ns):
                paras = ["".join(t.text or "" for t in p.findall(".//w:t", ns)).strip() for p in tc.findall(".//w:p", ns)]
                row.append("\n".join(p for p in paras if p))
            if any(row):
                grid.append(row)
        if grid:
            tables.append(grid)
    return tables


def _extract_pptx_tables(file_path):
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    tables = []
    with zipfile.ZipFile(file_path) as zf:
        slides = sorted(
            (n for n in zf.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
            key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)),
        )
        for name in slides:
            root = ET.fromstring(zf.read(name))
            for tbl in root.findall(".//a:tbl", ns):
                grid = []
                for tr in tbl.findall("./a:tr", ns):
                    row = []
                    for tc in tr.findall("./a:tc", ns):
                        paras = ["".join(t.text or "" for t in p.findall(".//a:t", ns)).strip() for p in tc.findall(".//a:p", ns)]
                        row.append("\n".join(p for p in paras if p))
                    if any(row):
                        grid.append(row)
                if grid:
                    tables.append(grid)
    return tables


def _extract_pdf_grids(file_path):
    grids = []
    try:
        import pdfplumber  # optional: use when available
        with pdfplumber.open(file_path) as pdf:
            for page in pdf.pages:
                found = page.extract_tables() or []
                if not found:
                    found = page.extract_tables({"vertical_strategy": "text", "horizontal_strategy": "text"}) or []
                grids.extend(found)
    except ImportError:
        pass
    except Exception as err:
        print("pdfplumber fallback:", err)

    if PdfReader is not None:
        reader = PdfReader(file_path)
        for page in reader.pages:
            # 1) Spatial coordinate clustering via pypdf visitor_text (works with zero external deps)
            spans = []

            def _visit(text, cm, tm, font_dict, font_size):
                cleaned = (text or "").strip()
                if cleaned:
                    spans.append((float(tm[4]), float(tm[5]), cleaned))

            try:
                page.extract_text(visitor_text=_visit)
            except Exception:
                spans = []

            if spans:
                # Cluster into horizontal rows by descending Y coordinate
                spans.sort(key=lambda s: (-round(s[1], 1), s[0]))
                y_rows = []
                for x, y, txt in spans:
                    if not y_rows or abs(y_rows[-1][0] - y) > 5.0:
                        y_rows.append([y, [(x, txt)]])
                    else:
                        y_rows[-1][1].append((x, txt))

                # Determine column anchor X positions from rows with the most distinct X clusters
                all_xs = sorted(x for _, items in y_rows for x, _ in items)
                col_xs = []
                for x in all_xs:
                    if not col_xs or x - col_xs[-1] > 28.0:
                        col_xs.append(x)
                if len(col_xs) >= 3:
                    grid = []
                    for _, items in y_rows:
                        row = [""] * len(col_xs)
                        for x, txt in sorted(items, key=lambda it: it[0]):
                            col = min(range(len(col_xs)), key=lambda i: abs(col_xs[i] - x))
                            row[col] = (row[col] + " " + txt).strip() if row[col] else txt
                        if any(row):
                            grid.append(row)
                    if grid:
                        grids.append(grid)

            # 2) Layout-mode text split into columns
            try:
                layout_txt = page.extract_text(extraction_mode="layout") or ""
            except Exception:
                layout_txt = ""
            if layout_txt:
                layout_grid = [re.split(r"\s{2,}", ln.strip()) for ln in layout_txt.splitlines() if ln.strip()]
                if layout_grid:
                    grids.append(layout_grid)
    return grids


def extract_timetable_slots(text):
    """Extract weekly class slots from OCR/text. Returns only rows with valid day and time ranges."""
    text = (text or "").strip()
    if not text:
        return []
    prompt = (
        "Extract recurring weekly class timetable entries from the text below. Return JSON only: "
        "{\"slots\":[{\"day\":\"Monday\",\"start\":\"09:00\",\"end\":\"10:00\","
        "\"subject\":\"Data Structures\",\"kind\":\"Lecture\",\"room\":\"\"}]}. "
        "Use 24-hour HH:MM times. Expand a day range only when each day is explicitly indicated. "
        "Do not treat exam dates, deadlines, breaks, or personal events as recurring classes. "
        "Do not guess missing subjects or times. Keep the subject name as written.\n\nTIMETABLE:\n" + text[:18000]
    )
    result = _call_gemini_json_or_text(prompt, expect_json=True)
    if not isinstance(result, dict) or not isinstance(result.get("slots"), list):
        client = _get_openai_client()
        if client:
            try:
                response = client.chat.completions.create(
                    model="gpt-4.1-mini", response_format={"type": "json_object"}, temperature=0,
                    messages=[{"role": "user", "content": prompt}])
                result = json.loads(response.choices[0].message.content)
            except Exception as err:
                print("Timetable extraction fallback:", err)
                result = {}
    raw_slots = result.get("slots", []) if isinstance(result, dict) else []
    if not raw_slots:
        # Try delimited table rows first (pipe, tab, CSV, or multi-space)
        for sep in (r"\|", r"\t", r",", r"\s{2,}"):
            grid = [re.split(sep, ln.strip()) for ln in text.splitlines() if ln.strip()]
            if grid and max(len(r) for r in grid) >= 3:
                parsed_grid = _parse_timetable_grid(grid)
                if parsed_grid:
                    return parsed_grid

        # Offline line-by-line parser: supports "Day | 09:00-10:00 | Subject",
        # "09:00-10:00 | Day | Subject", and "Monday:\n  09:00-10:00 Subject"
        day_pat = r"\b(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|Mon|Tue|Tues|Wed|Thu|Thur|Thurs|Fri|Sat|Sun)\b"
        time_pat = r"(\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)\s*(?:-|–|—|to)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:AM|PM)?)"
        current_day = None
        for line in text.splitlines():
            clean = line.strip()
            if not clean:
                continue
            standalone_day = _parse_day_token(clean.rstrip(":"))
            if standalone_day is not None and not re.search(time_pat, clean, re.I):
                current_day = standalone_day
                continue

            dm = re.search(day_pat, clean, re.I)
            tm = re.search(time_pat, clean, re.I)
            if tm and (dm or current_day is not None):
                day_val = _parse_day_token(dm.group(1)) if dm else current_day
                times = _parse_time_range(tm.group(0))
                if day_val is None or not times:
                    continue
                rem = clean
                if dm:
                    rem = rem[:dm.start()] + " " + rem[dm.end():]
                rem = re.sub(time_pat, " ", rem, count=1, flags=re.I)
                rem = re.sub(r"^[\s|,:-]+|[\s|,:-]+$", "", rem)
                parts = [p.strip() for p in re.split(r"[|,]", rem) if p.strip()]
                cell = _parse_cell_slot("\n".join(parts) if parts else rem)
                if cell:
                    raw_slots.append({"day": day_val, "start": times[0], "end": times[1], **cell})

    cleaned, seen = [], set()
    for item in raw_slots:
        day_raw = item.get("day")
        day_idx = day_raw if isinstance(day_raw, int) and 0 <= day_raw <= 6 else _parse_day_token(str(day_raw or ""))
        start, end = str(item.get("start", "")).strip(), str(item.get("end", "")).strip()
        subject = re.sub(r"\s+", " ", str(item.get("subject", "")).strip())[:100]
        if day_idx is None or not subject or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", end) or start >= end:
            continue
        key = (day_idx, start, end, subject.lower())
        if key in seen:
            continue
        seen.add(key)
        cleaned.append({
            "day": day_idx, "start": start, "end": end, "subject": subject,
            "kind": str(item.get("kind") or "Lecture")[:30], "room": str(item.get("room") or "")[:60]
        })
    return _merge_consecutive_slots(cleaned)


def extract_timetable_from_file(file_path, filename):
    """
    Unified timetable importer for PDF, CSV/TSV, DOCX, PPTX, TXT/MD, and images.
    Returns {"slots": [...], "error": "..."}.
    """
    ext = os.path.splitext(filename or "")[1].lower()
    if ext in {".csv", ".tsv"}:
        with open(file_path, "rb") as fh:
            raw = fh.read()
        text = ""
        for enc in ("utf-8-sig", "utf-8", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        delim = "\t" if ext == ".tsv" else (";" if text.count(";") > text.count(",") else ",")
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
        slots = _parse_timetable_grid(rows) or extract_timetable_slots(text)
        return {"slots": slots, "error": "" if slots else "Could not find day, time, and subject columns in that CSV/TSV file."}

    if ext == ".docx":
        for table in _extract_docx_tables(file_path):
            slots = _parse_timetable_grid(table)
            if slots:
                return {"slots": slots, "error": ""}
        text = _extract_docx_text(file_path)
        slots = extract_timetable_slots(text)
        return {"slots": slots, "error": "" if slots else "No timetable table or Day/Time/Subject rows found in that Word document."}

    if ext == ".pptx":
        for table in _extract_pptx_tables(file_path):
            slots = _parse_timetable_grid(table)
            if slots:
                return {"slots": slots, "error": ""}
        text = _extract_pptx_text(file_path)
        slots = extract_timetable_slots(text)
        return {"slots": slots, "error": "" if slots else "No timetable table or Day/Time/Subject slides found in that PowerPoint."}

    if ext == ".pdf":
        for grid in _extract_pdf_grids(file_path):
            slots = _parse_timetable_grid(grid)
            if slots:
                return {"slots": slots, "error": ""}
        text = _extract_pdf_text(file_path)
        if not text:
            return {"slots": [], "error": "This PDF appears to be a scanned image with no selectable text. Export it as a text PDF, CSV, or DOCX, or configure GEMINI_API_KEY / OPENAI_API_KEY for OCR."}
        slots = extract_timetable_slots(text)
        return {"slots": slots, "error": "" if slots else "Couldn't detect a weekly timetable grid or Day + Time + Subject rows in that PDF."}

    if ext in SUPPORTED_IMAGE_EXTS:
        text = _extract_image_text(file_path, ext)
        if not text:
            return {"slots": [], "error": "Image timetable OCR requires GEMINI_API_KEY or OPENAI_API_KEY in .env. Please upload a PDF, CSV, DOCX, PPTX, or TXT timetable instead."}
        slots = extract_timetable_slots(text)
        return {"slots": slots, "error": "" if slots else "Could not read weekly class days and times from that image."}

    text = extract_text_from_upload(file_path, filename).get("extracted_text", "")
    slots = extract_timetable_slots(text)
    return {"slots": slots, "error": "" if slots else "Couldn't detect Day, Time range (e.g. 09:00-10:00), and Subject in that file."}
