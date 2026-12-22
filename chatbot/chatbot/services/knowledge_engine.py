from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any

from django.conf import settings

STOPWORDS = {
    "a", "about", "all", "am", "an", "and", "any", "are", "as", "at", "be",
    "by", "can", "could", "describe", "did", "do", "does", "explain", "for",
    "from", "get", "give", "has", "have", "here", "how", "i", "if", "in",
    "info", "information", "is", "it", "its", "know", "like", "me", "more",
    "my", "need", "of", "on", "or", "our", "please", "provide", "show",
    "some", "tell", "that", "the", "their", "them", "there", "these", "this",
    "to", "us", "want", "was", "we", "were", "what", "when", "where", "which",
    "who", "will", "with", "would", "you", "your",
}

ALIASES = {
    "mechu": "mechi",
    "mmc": "mechi multiple campus",
    "memc": "mechi multiple campus",
    "tu": "tribhuvan university",
    "csit": "bsc csit",
    "b.sc.csit": "bsc csit",
    "b.sc": "bsc",
    "fom": "faculty of management",
    "iost": "institute of science and technology",
    "fohss": "faculty of humanities and social sciences",
    "cmat": "admission test eligibility cmat",
    "location": "official campus address bhadrapur jhapa",
    "place": "official campus bhadrapur jhapa",
    "located": "official campus bhadrapur jhapa",
    "address": "official campus bhadrapur jhapa",
    "where": "official campus bhadrapur jhapa",
    "phone": "telephone contact number",
    "call": "telephone contact",
    "number": "telephone contact",
    "mail": "email contact",
    "website": "official campus website url",
    "apply": "eligibility admission entrance",
    "admission": "eligibility entrance admission",
    "requirements": "eligibility",
    "requirement": "eligibility",
    "eligible": "eligibility",
    "criteria": "eligibility",
    "career": "scope jobs opportunities",
    "careers": "scope jobs opportunities",
    "job": "scope jobs opportunities",
    "jobs": "scope jobs opportunities",
    "opportunity": "scope",
    "opportunities": "scope",
    "syllabus": "subjects curriculum",
    "subject": "subjects curriculum",
    "credits": "credit hours",
    "length": "duration years semesters",
    "years": "duration",
    "teacher": "staff directory professor lecturer",
    "teachers": "staff directory professor lecturer",
    "faculty": "staff faculty",
    "director": "staff contact director",
    "chief": "campus chief staff",
    "hod": "department head staff",
    "head": "department head staff",
    "program": "programme programmes course courses",
    "programs": "programme programmes course courses",
    "programme": "programme programmes course courses",
    "programmes": "programme programmes course courses",
    "degree": "programme courses",
    "degrees": "programme courses",
    "course": "programme courses",
    "courses": "programme courses",
}

GREETINGS = {
    "hi", "hello", "hey", "namaste", "greetings",
    "good morning", "good afternoon", "good evening",
}
THANKS = {"thanks", "thank", "thank you", "thx", "appreciate", "bye", "goodbye"}

DEFAULT_SUGGESTED_QUESTIONS = [
    "What programmes are offered at Mechi Multiple Campus?",
    "What is the eligibility for BBA and BIM?",
    "What are the subjects in B.Sc. CSIT?",
    "What is the BCA credit structure and eligibility?",
    "Who are the campus contact persons and staff?",
    "What are the BBS subjects for each year?",
    "What MA programmes are available?",
    "What items should be confirmed directly with MMC?",
]

# Aspect keywords used to extract focused slices from long course sections.
ASPECT_RULES: list[tuple[str, set[str], list[str]]] = [
    ("eligibility", {"eligibility", "eligible", "criteria", "requirement", "requirements", "apply", "admission", "cmat", "entrance", "qualify"}, ["eligibility", "admission"]),
    ("subjects", {"subject", "subjects", "syllabus", "curriculum", "paper", "papers", "semester", "credit", "credits", "coursework"}, ["subject areas", "subjects listed", "subjects identified", "core subjects", "subjects and curriculum", "subjects specifically", "curriculum areas", "course areas", "programme focus", "credit structure", "first year", "semester 1", "specialization options", "concentration areas"]),
    ("duration", {"duration", "long", "year", "years", "semester", "semesters"}, ["duration:"]),
    ("scope", {"scope", "career", "careers", "job", "jobs", "opportunity", "opportunities", "future"}, ["scope"]),
    ("links", {"link", "links", "url", "page", "pdf", "download", "curriculum link", "website"}, ["mmc programme page", "tu curriculum", "mmc anthropology", "mmc ma programme", "mmc institute"]),
]


@dataclass
class KnowledgeSection:
    title: str
    body: str
    category: str = "general"  # "course" | "general"
    short_name: str = ""
    level: str = ""
    faculty: str = ""
    keywords: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    tokens: list[str] = field(default_factory=list)
    title_tokens: list[str] = field(default_factory=list)
    keyword_tokens: list[str] = field(default_factory=list)


def _normalize(text: str) -> str:
    text = text.lower()
    text = text.replace("b.sc.", "bsc").replace("b.sc", "bsc")
    text = text.replace("–", "-").replace("—", "-").replace("’", "'")
    text = re.sub(r"[^a-z0-9\s]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _stem(word: str) -> str:
    if len(word) <= 3:
        return word
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    if word.endswith("ing") and len(word) > 5:
        return word[:-3]
    if word.endswith("ers") and len(word) > 5:
        return word[:-3]
    if word.endswith("ed") and len(word) > 4:
        return word[:-2]
    if word.endswith("es") and len(word) > 4:
        return word[:-2]
    if word.endswith("s") and not word.endswith("ss") and len(word) > 3:
        return word[:-1]
    return word


def _tokenize(text: str, expand_aliases: bool = False) -> list[str]:
    norm = _normalize(text)
    if not norm:
        return []
    raw_words = norm.split()
    tokens: list[str] = []
    for w in raw_words:
        if expand_aliases and w in ALIASES:
            for extra in _normalize(ALIASES[w]).split():
                if extra not in STOPWORDS:
                    tokens.append(_stem(extra))
        if w not in STOPWORDS:
            tokens.append(_stem(w))
    return tokens


def get_knowledge_path() -> Path:
    path = Path(settings.CAMPUS_INFO_FILE)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _infer_course_meta(title: str, faculty: str) -> tuple[str, str, str]:
    clean = title.replace("–", "-").replace("—", "-").strip()
    if " - " in clean:
        short, full = clean.split(" - ", 1)
        short = short.strip()
    else:
        short = clean
        full = clean

    upper = short.upper()
    if upper.startswith("M") or "MASTER" in full.upper():
        level = "Master's"
    elif upper.startswith("B") or "BACHELOR" in full.upper():
        level = "Bachelor's"
    else:
        level = "Programme"

    return short, level, faculty or "General"


def _make_section(
    title: str,
    body: str,
    category: str = "general",
    short_name: str = "",
    level: str = "",
    faculty: str = "",
    keywords: list[str] | None = None,
    questions: list[str] | None = None,
) -> KnowledgeSection:
    body = body.strip()
    kw_list = keywords or []
    q_list = questions or []
    display_title = title.split(":", 1)[1].strip() if title.lower().startswith("course:") else title.strip()
    title_tokens = _tokenize(display_title + " " + short_name)
    keyword_tokens = _tokenize(" ".join(kw_list))
    body_tokens = _tokenize(body)
    return KnowledgeSection(
        title=title.strip(),
        body=body,
        category=category,
        short_name=short_name,
        level=level,
        faculty=faculty,
        keywords=kw_list,
        questions=q_list,
        tokens=title_tokens + keyword_tokens + body_tokens,
        title_tokens=title_tokens,
        keyword_tokens=keyword_tokens,
    )


def _parse_bracket_sections(raw_text: str) -> list[KnowledgeSection]:
    """Parse optional [Section Title] format if an admin edits using bracket headers."""
    lines = raw_text.splitlines()
    sections: list[KnowledgeSection] = []
    current_title: str | None = None
    current_lines: list[str] = []
    header_re = re.compile(r"^\s*\[([^\]]+)\]\s*$")

    def finalize(title: str, block_lines: list[str]) -> None:
        meta: dict[str, str] = {}
        body_lines: list[str] = []
        reading_meta = True
        for line in block_lines:
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if reading_meta and ":" in stripped:
                key, value = stripped.split(":", 1)
                key_low = key.strip().lower()
                if key_low in {"keywords", "questions", "short", "level", "faculty"}:
                    meta[key_low] = value.strip()
                    continue
            if stripped or body_lines:
                reading_meta = False
                body_lines.append(line.rstrip())
        body = "\n".join(body_lines).strip()
        if not body:
            return
        is_course = title.lower().startswith("course:")
        display_title = title.split(":", 1)[1].strip() if is_course else title.strip()
        short_name = meta.get("short", display_title if is_course else "")
        keywords = [k.strip() for k in meta.get("keywords", "").split(",") if k.strip()]
        questions = [q.strip() for q in meta.get("questions", "").split("|") if q.strip()]
        sections.append(
            _make_section(
                title=title,
                body=body,
                category="course" if is_course else "general",
                short_name=short_name,
                level=meta.get("level", ""),
                faculty=meta.get("faculty", ""),
                keywords=keywords,
                questions=questions,
            )
        )

    for line in lines:
        if line.strip().startswith("#"):
            continue
        match = header_re.match(line)
        if match:
            if current_title is not None:
                finalize(current_title, current_lines)
            current_title = match.group(1).strip()
            current_lines = []
        elif current_title is not None:
            current_lines.append(line)

    if current_title is not None:
        finalize(current_title, current_lines)
    return sections


def _parse_structured_document(raw_text: str) -> list[KnowledgeSection]:
    """Parse structured plain-text guide with ===== numbered divisions, A./B./C. programmes, and 1. MA sub-programmes."""
    lines = raw_text.splitlines()
    sections: list[KnowledgeSection] = []

    major_re = re.compile(r"^(\d+)\.\s+([A-Z][A-Z0-9\s,&/\-]+)$")
    letter_prog_re = re.compile(r"^([A-D])\.\s+([A-Z][A-Za-z.\s]+?[–—-]\s*[A-Z][A-Za-z\s,&()\-]+)$")
    ma_sub_re = re.compile(r"^(\d+)\.\s+(MA\s+[A-Z][A-Z\s]+)$")
    rule_re = re.compile(r"^={10,}\s*$")

    # Known top-level headings in the MMC document.
    named_headers = {
        "IMPORTANT VERIFICATION NOTE": "Important Verification Note",
        "OFFICIAL CAMPUS": "Official Campus and Contact",
        "ACADEMIC AND PROGRAMME CONTACTS IDENTIFIED": "Academic and Programme Contacts",
        "OTHER STAFF IDENTIFIED IN THE DIRECTORY": "Other Staff Directory",
    }

    current_faculty = ""
    current_title = "Overview"
    current_category = "general"
    current_short = ""
    current_level = ""
    current_buf: list[str] = []
    in_major_banner = False

    def flush() -> None:
        nonlocal current_buf
        text = "\n".join(l for l in current_buf if l.strip() != "END OF DOCUMENT").strip()
        # Strip trailing decorative === rules
        text = re.sub(r"\n?={10,}\s*$", "", text).strip()
        if not text:
            current_buf = []
            return
        kw: list[str] = []
        qs: list[str] = []
        low_title = current_title.lower()

        if current_category == "course":
            short_clean = current_short
            kw.extend([short_clean, current_faculty])
            qs.extend([
                f"What is the eligibility for {short_clean}?",
                f"What are the subjects in {short_clean}?",
                f"What is the scope of {short_clean}?",
            ])
        elif "official campus" in low_title:
            kw.extend(["contact", "phone", "telephone", "email", "website", "address", "location", "bhadrapur", "jhapa", "divisions", "faculties"])
            qs.extend(["What programmes are offered at Mechi Multiple Campus?", "Who are the campus contact persons and staff?"])
        elif "staff" in low_title or "contact persons" in low_title:
            kw.extend(["staff", "contacts", "director", "head", "chief", "information officer", "professor", "lecturer", "raju poudel", "krishna prasad acharya", "romnath", "sushil kumar khanal", "iswor luitel", "devi prasad acharya"])
            qs.extend(["What is the official campus contact information?", "What is the eligibility for BCA?"])
        elif "other programmes" in low_title:
            kw.extend(["bsw", "bitm", "tea technology", "law", "environmental studies", "sociology", "older programmes", "social work"])
            qs.extend(["What items should be confirmed directly with MMC?", "What programmes are offered at Mechi Multiple Campus?"])
        elif "verification status" in low_title:
            kw.extend(["verification", "verified", "status", "summary", "table"])
            qs.extend(["What items should be confirmed directly with MMC?"])
        elif "items to confirm" in low_title:
            kw.extend(["confirm", "confirmation", "unverified", "direct", "check", "pending"])
            qs.extend(["What is the official campus contact information?"])
        elif "official tu academic resources" in low_title:
            kw.extend(["tu", "resources", "portal", "fom", "iost", "fohss", "links", "official website"])
            qs.extend(["What programmes are offered at Mechi Multiple Campus?"])

        sections.append(
            _make_section(
                title=current_title,
                body=text,
                category=current_category,
                short_name=current_short,
                level=current_level,
                faculty=current_faculty,
                keywords=kw,
                questions=qs,
            )
        )
        current_buf = []

    i = 0
    while i < len(lines):
        raw_line = lines[i]
        stripped = raw_line.strip()

        if rule_re.match(stripped):
            # Look ahead to see if next non-empty line is a numbered major section heading.
            j = i + 1
            while j < len(lines) and not lines[j].strip():
                j += 1
            if j < len(lines) and major_re.match(lines[j].strip()):
                flush()
                m = major_re.match(lines[j].strip())
                sec_name = m.group(2).strip().title()
                if "Faculty Of Management" in sec_name:
                    current_faculty = "Management"
                    current_title = "Faculty of Management Overview"
                elif "Institute Of Science" in sec_name:
                    current_faculty = "Science and Technology"
                    current_title = "Institute of Science and Technology Overview"
                elif "Humanities" in sec_name:
                    current_faculty = "Humanities and Social Sciences"
                    current_title = "Faculty of Humanities and Social Sciences Overview"
                else:
                    current_faculty = ""
                    current_title = sec_name
                current_category = "general"
                current_short = ""
                current_level = ""
                # Skip closing === rule right after heading
                k = j + 1
                while k < len(lines) and not lines[k].strip():
                    k += 1
                if k < len(lines) and rule_re.match(lines[k].strip()):
                    i = k + 1
                else:
                    i = j + 1
                in_major_banner = False
                continue
            i += 1
            continue

        if stripped == "END OF DOCUMENT":
            flush()
            break

        if stripped in named_headers:
            flush()
            current_title = named_headers[stripped]
            current_category = "general"
            current_short = ""
            current_level = ""
            i += 1
            continue

        letter_match = letter_prog_re.match(stripped)
        if letter_match:
            flush()
            full_prog = letter_match.group(2).strip()
            short, level, fac = _infer_course_meta(full_prog, current_faculty)
            # Treat parent "MA – MASTER OF ARTS" as a general overview section since MA sub-programmes follow.
            if short.upper() == "MA":
                current_title = "MA – Master of Arts Overview"
                current_category = "general"
                current_short = "MA"
                current_level = "Master's"
            else:
                current_title = f"{short} – {full_prog.split('–', 1)[-1].split('-', 1)[-1].strip()}" if ("–" in full_prog or "-" in full_prog) else full_prog
                current_category = "course"
                current_short = short
                current_level = level
                current_faculty = fac
            i += 1
            continue

        ma_match = ma_sub_re.match(stripped)
        if ma_match:
            flush()
            ma_name = ma_match.group(2).strip().title().replace("Ma ", "MA ")
            current_title = ma_name
            current_category = "course"
            current_short = ma_name
            current_level = "Master's"
            current_faculty = "Humanities and Social Sciences"
            i += 1
            continue

        current_buf.append(raw_line)
        i += 1

    flush()
    return sections


def parse_knowledge_text(raw_text: str) -> list[KnowledgeSection]:
    if not raw_text.strip():
        return []

    # 1. If the user/admin uses explicit [Section Title] headings, honor those first.
    if re.search(r"(?m)^\s*\[[^\]]+\]\s*$", raw_text):
        sections = _parse_bracket_sections(raw_text)
        if sections:
            return sections

    # 2. If the document uses ==== banners or lettered programme sections, parse structurally.
    if "========" in raw_text or re.search(r"(?m)^[A-D]\.\s+[A-Z]", raw_text):
        sections = _parse_structured_document(raw_text)
        if sections:
            return sections

    # 3. Fallback: plain paragraphs.
    sections = []
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw_text) if p.strip()]
    for idx, para in enumerate(paragraphs, start=1):
        label = para.splitlines()[0][:55].strip() or f"Section {idx}"
        sections.append(_make_section(title=label, body=para))
    return sections


def _extract_aspect_slice(body: str, raw_tokens: set[str]) -> str | None:
    """If the user asks specifically about eligibility, subjects, duration, scope, or links, return that focused slice."""
    matched_aspects: list[tuple[str, list[str]]] = []
    for name, triggers, markers in ASPECT_RULES:
        if raw_tokens & triggers:
            matched_aspects.append((name, markers))

    # Only slice when the user asked for a single focused aspect (and the body is reasonably long).
    if len(matched_aspects) != 1 or len(body.splitlines()) < 10:
        return None

    aspect_name, markers = matched_aspects[0]
    lines = body.splitlines()

    if aspect_name == "duration":
        for line in lines:
            if line.strip().lower().startswith("duration:"):
                return line.strip()
        return None

    if aspect_name == "links":
        link_lines = [l for l in lines if "http://" in l or "https://" in l or l.strip().lower().startswith(("mmc ", "tu curriculum"))]
        return "\n".join(link_lines).strip() or None

    # Block extraction for eligibility / subjects / scope.
    stop_markers = (
        "duration:", "programme overview:", "subject areas", "subjects listed",
        "subjects identified", "subjects and curriculum", "subjects specifically",
        "core subjects", "curriculum areas", "course areas", "programme focus",
        "credit structure", "eligibility", "general eligibility", "scope",
        "mmc programme page", "tu curriculum", "mmc anthropology",
        "mmc ma programme", "mmc institute", "important:", "concentration areas",
    )

    extracted: list[str] = []
    capturing = False
    for line in lines:
        low = line.strip().lower()
        if not capturing:
            if any(low.startswith(m) for m in markers):
                capturing = True
                extracted.append(line)
        else:
            # Stop when hitting the next distinct top-level label that isn't part of the same aspect.
            is_new_label = any(low.startswith(sm) for sm in stop_markers)
            if is_new_label and not any(low.startswith(m) for m in markers):
                # Keep continuation labels like "first year:" or "semester 2:" inside subjects.
                if aspect_name == "subjects" and re.match(r"^(first|second|third|fourth|semester\s+\d|concentration|specialization|credit|core)", low):
                    extracted.append(line)
                else:
                    capturing = False
            else:
                extracted.append(line)

    result = "\n".join(extracted).strip()
    if len(result) >= 40:
        return result
    return None


class KnowledgeEngine:
    def __init__(self) -> None:
        self._signature: tuple[float, int] | None = None
        self._sections: list[KnowledgeSection] = []
        self._idf: dict[str, float] = {}
        self._raw_text: str = ""

    def _ensure_loaded(self) -> None:
        path = get_knowledge_path()
        if not path.exists():
            self._sections = []
            self._idf = {}
            self._raw_text = ""
            self._signature = None
            return

        stat = os.stat(path)
        sig = (stat.st_mtime, stat.st_size)
        if self._signature == sig:
            return

        raw = path.read_text(encoding="utf-8")
        sections = parse_knowledge_text(raw)

        df: dict[str, int] = {}
        for sec in sections:
            for tok in set(sec.tokens):
                df[tok] = df.get(tok, 0) + 1

        total_docs = max(len(sections), 1)
        idf = {tok: math.log((total_docs + 1) / (count + 1)) + 1.0 for tok, count in df.items()}

        self._raw_text = raw
        self._sections = sections
        self._idf = idf
        self._signature = sig

    def reload(self) -> None:
        self._signature = None
        self._ensure_loaded()

    def get_sections(self) -> list[KnowledgeSection]:
        self._ensure_loaded()
        return list(self._sections)

    def get_suggested_courses(self) -> list[dict[str, str]]:
        self._ensure_loaded()
        courses = []
        for sec in self._sections:
            if sec.category == "course":
                name = sec.short_name or sec.title.split(":", 1)[-1].strip()
                clean_title = sec.title.split("–", 1)[-1].strip() if "–" in sec.title else sec.title
                courses.append(
                    {
                        "name": name,
                        "title": clean_title,
                        "level": sec.level or "Programme",
                        "faculty": sec.faculty or "General",
                        "prompt": f"Tell me about {name}",
                        "summary": sec.body,
                    }
                )
        return courses

    def get_suggested_questions(self, limit: int = 8) -> list[str]:
        self._ensure_loaded()
        collected: list[str] = []
        seen: set[str] = set()

        def add_q(q: str) -> None:
            q_clean = q.strip()
            key = q_clean.lower()
            if q_clean and key not in seen:
                seen.add(key)
                collected.append(q_clean)

        for q in DEFAULT_SUGGESTED_QUESTIONS:
            add_q(q)
        for sec in self._sections:
            for q in sec.questions:
                add_q(q)
        return collected[:limit]

    def get_file_stats(self) -> dict[str, Any]:
        self._ensure_loaded()
        path = get_knowledge_path()
        exists = path.exists()
        modified = None
        size_bytes = 0
        if exists:
            stat = os.stat(path)
            size_bytes = stat.st_size
            modified = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
        courses = [s for s in self._sections if s.category == "course"]
        return {
            "path": str(path),
            "filename": path.name,
            "exists": exists,
            "size_bytes": size_bytes,
            "char_count": len(self._raw_text),
            "line_count": len(self._raw_text.splitlines()),
            "section_count": len(self._sections),
            "course_count": len(courses),
            "modified_at": modified,
        }

    def _is_greeting(self, norm_query: str) -> bool:
        if norm_query in GREETINGS:
            return True
        words = norm_query.split()
        return len(words) <= 2 and any(w in {"hi", "hello", "hey", "namaste"} for w in words)

    def _is_thanks(self, norm_query: str) -> bool:
        if norm_query in THANKS:
            return True
        words = set(norm_query.split())
        return len(words) <= 4 and bool(words & {"thanks", "thank", "bye", "goodbye"})

    def _is_list_courses_query(self, norm_query: str) -> bool:
        # Don't intercept specific MA / faculty requests.
        if any(w in norm_query.split() for w in {"ma", "bba", "bim", "bbs", "mbs", "bca", "ba", "bsc", "csit"}):
            return False
        phrases = [
            "what courses", "which courses", "list courses", "all courses",
            "courses offered", "available courses", "what programmes",
            "which programmes", "list programmes", "all programmes",
            "programmes offered", "available programmes", "what programs",
            "which programs", "list programs", "all programs",
            "programs offered", "available programs", "suggested courses",
            "what degrees", "courses available",
        ]
        if any(p in norm_query for p in phrases):
            return True
        words = set(norm_query.split())
        return words in ({"courses"}, {"programs"}, {"programmes"}, {"degrees"})

    def _is_staff_query(self, norm_query: str) -> bool:
        staff_terms = {
            "staff", "contact persons", "contacts", "directory", "teachers",
            "campus chief", "information officer", "department head",
            "director", "raju poudel", "krishna prasad", "romnath",
            "sushil kumar", "iswor luitel", "devi prasad",
        }
        return any(term in norm_query for term in staff_terms)

    def _find_exact_courses(self, norm_query: str) -> list[KnowledgeSection]:
        matches: list[KnowledgeSection] = []
        # Check longest short names first so "bsc csit" wins over "bsc", "ma english" wins over "ma".
        candidates = sorted(
            [s for s in self._sections if s.category == "course" and s.short_name],
            key=lambda s: len(_normalize(s.short_name)),
            reverse=True,
        )
        matched_spans: list[tuple[int, int]] = []
        for sec in candidates:
            short_norm = _normalize(sec.short_name)
            pattern = rf"(?<![a-z0-9]){re.escape(short_norm)}(?![a-z0-9])"
            m = re.search(pattern, norm_query)
            if m:
                span = m.span()
                # Avoid matching "bsc" inside "bsc csit".
                if any(span[0] >= s0 and span[1] <= s1 for s0, s1 in matched_spans):
                    continue
                matched_spans.append(span)
                matches.append(sec)
        # Also catch bare "csit" -> B.Sc. CSIT.
        if re.search(r"(?<![a-z0-9])csit(?![a-z0-9])", norm_query):
            for sec in candidates:
                if "csit" in _normalize(sec.short_name) and sec not in matches:
                    matches.append(sec)
        return matches

    def _score_section(self, query_norm: str, query_tokens: list[str], raw_query_tokens: list[str], sec: KnowledgeSection) -> float:
        if not query_tokens:
            return 0.0

        sec_tok_set = set(sec.tokens)
        title_set = set(sec.title_tokens)
        kw_set = set(sec.keyword_tokens)

        score = 0.0
        for tok in set(query_tokens):
            weight = self._idf.get(tok, 1.0)
            if tok in title_set:
                score += weight * 3.6
            if tok in kw_set:
                score += weight * 2.5
            if tok in sec_tok_set:
                tf = sec.tokens.count(tok)
                score += weight * (1.0 + math.log1p(tf) * 0.35)

        short_norm = _normalize(sec.short_name) if sec.short_name else ""
        if short_norm:
            pattern = rf"(?<![a-z0-9]){re.escape(short_norm)}(?![a-z0-9])"
            if re.search(pattern, query_norm):
                score += 12.0 + len(short_norm) * 0.25

        for kw in sec.keywords:
            kw_norm = _normalize(kw)
            if kw_norm and len(kw_norm) >= 3 and kw_norm in query_norm:
                score += 3.5

        # Direct substring match for staff names or specific terms in body.
        body_norm = _normalize(sec.body)
        for qtok in set(raw_query_tokens):
            if len(qtok) >= 5 and qtok in body_norm and qtok not in {"mechi", "campus", "multiple", "tribhuvan", "programme", "program"}:
                score += 1.4

        candidates = title_set | kw_set
        for qtok in set(raw_query_tokens):
            if len(qtok) < 4 or qtok in sec_tok_set:
                continue
            best_ratio = 0.0
            for ctok in candidates:
                if len(ctok) < 4:
                    continue
                ratio = SequenceMatcher(None, qtok, ctok).ratio()
                if ratio > best_ratio:
                    best_ratio = ratio
            if best_ratio >= 0.82:
                score += 1.8 * best_ratio

        norm_factor = max(math.sqrt(len(set(raw_query_tokens)) or 1), 1.0)
        return score / norm_factor

    def answer_question(self, query: str) -> dict[str, Any]:
        self._ensure_loaded()
        cleaned = (query or "").strip()
        if not cleaned:
            return {
                "answer": "Please enter a question about Mechi Multiple Campus.",
                "source_section": "System",
                "confidence": 0.0,
                "is_matched": False,
                "suggestions": self.get_suggested_questions(limit=4),
            }

        norm_query = _normalize(cleaned)
        raw_words_set = set(norm_query.split())

        if self._is_greeting(norm_query):
            return {
                "answer": (
                    "Hello. I can help you with information about Mechi Multiple Campus from the "
                    "campus guide file, including programmes, subjects, eligibility, duration, "
                    "career scope, staff contacts, and TU academic resources. Select a suggested "
                    "course or question, or type your own below."
                ),
                "source_section": "Greeting",
                "confidence": 1.0,
                "is_matched": True,
                "suggestions": self.get_suggested_questions(limit=4),
            }

        if self._is_thanks(norm_query):
            return {
                "answer": (
                    "You are welcome. Feel free to ask another question about Mechi Multiple Campus "
                    "whenever you need information."
                ),
                "source_section": "Closing",
                "confidence": 1.0,
                "is_matched": True,
                "suggestions": self.get_suggested_questions(limit=3),
            }

        if not self._sections:
            return {
                "answer": (
                    "The campus knowledge file is currently empty. An administrator can add "
                    "information in Admin Panel -> Knowledge Base."
                ),
                "source_section": "Knowledge Base",
                "confidence": 0.0,
                "is_matched": False,
                "suggestions": [],
            }

        if self._is_list_courses_query(norm_query):
            courses = self.get_suggested_courses()
            if courses:
                grouped: dict[str, list[str]] = {}
                for c in courses:
                    lvl = c["level"] or "Programmes"
                    grouped.setdefault(lvl, []).append(f"- {c['name']} ({c['faculty']})")
                parts = ["Based on the Mechi Multiple Campus guide file, the listed programmes are:"]
                for level, items in grouped.items():
                    parts.append(f"\n{level} Programmes:\n" + "\n".join(items))
                parts.append(
                    "\nNote: Always verify current intake availability directly with MMC. "
                    "Click any course in the Suggested Courses panel or ask about a specific programme."
                )
                follow_ups = [f"Tell me about {c['name']}" for c in courses[:3]] + ["What items should be confirmed directly with MMC?"]
                return {
                    "answer": "\n".join(parts),
                    "source_section": "Programmes Directory",
                    "confidence": 0.98,
                    "is_matched": True,
                    "suggestions": follow_ups[:4],
                }

        # Combined staff response when asking broadly for staff / contact persons.
        if self._is_staff_query(norm_query):
            staff_secs = [s for s in self._sections if "contact" in s.title.lower() or "staff" in s.title.lower()]
            if staff_secs:
                combined = "\n\n".join(f"{s.title}\n{s.body}" for s in staff_secs)
                return {
                    "answer": combined,
                    "source_section": "Campus Contacts and Staff",
                    "confidence": 0.94,
                    "is_matched": True,
                    "suggestions": [
                        "What programmes are offered at Mechi Multiple Campus?",
                        "What is the eligibility for BCA?",
                        "What items should be confirmed directly with MMC?",
                    ],
                }

        # Exact multi-course comparison/lookup (e.g., "What is the eligibility for BBA and BIM?").
        exact_courses = self._find_exact_courses(norm_query)
        if len(exact_courses) >= 2 and len(exact_courses) <= 3:
            blocks = []
            titles = []
            for sec in exact_courses:
                focused = _extract_aspect_slice(sec.body, raw_words_set)
                blocks.append(f"{sec.title}\n{focused or sec.body}")
                titles.append(sec.short_name or sec.title)
            follow_ups = []
            for sec in exact_courses:
                for q in sec.questions:
                    if q.lower() != cleaned.lower() and q not in follow_ups:
                        follow_ups.append(q)
            return {
                "answer": "\n\n".join(blocks),
                "source_section": " + ".join(titles),
                "confidence": 0.95,
                "is_matched": True,
                "suggestions": follow_ups[:4] or self.get_suggested_questions(limit=4),
            }

        raw_tokens = _tokenize(cleaned, expand_aliases=False)
        expanded_tokens = _tokenize(cleaned, expand_aliases=True)

        scored: list[tuple[float, KnowledgeSection]] = []
        for sec in self._sections:
            score = self._score_section(norm_query, expanded_tokens, raw_tokens, sec)
            if score > 0:
                scored.append((score, sec))

        scored.sort(key=lambda item: item[0], reverse=True)

        # Prefer exact single course match if user explicitly named it (unless asking specifically about a staff member).
        if len(exact_courses) == 1 and not (raw_words_set & {"director", "head", "chief", "email", "phone", "teacher", "staff", "raju", "krishna", "iswor"}):
            target = exact_courses[0]
            focused = _extract_aspect_slice(target.body, raw_words_set)
            answer_text = f"{target.title}\n{focused}" if focused else target.body
            follow_ups = [q for q in target.questions if q.lower() != cleaned.lower()]
            if focused:
                follow_ups.insert(0, f"Tell me about {target.short_name}")
            return {
                "answer": answer_text,
                "source_section": target.title,
                "confidence": 0.96,
                "is_matched": True,
                "suggestions": list(dict.fromkeys(follow_ups))[:4] or self.get_suggested_questions(limit=4),
            }

        if not scored and ("mechi" in norm_query or "campus" in norm_query):
            for sec in self._sections:
                if "official campus" in sec.title.lower() or "overview" in sec.title.lower():
                    scored.append((3.0, sec))
                    break

        if not scored or scored[0][0] < 2.2:
            return {
                "answer": (
                    "I could not find a direct answer to that question in the Mechi Multiple Campus "
                    "information file. Try rephrasing your question or select one of the suggested "
                    "courses or questions. This query has been recorded so an administrator can "
                    "review it and update the text file if needed."
                ),
                "source_section": "Not found in knowledge base",
                "confidence": round(min(scored[0][0] / 10.0, 0.35), 2) if scored else 0.0,
                "is_matched": False,
                "suggestions": self.get_suggested_questions(limit=4),
            }

        best_score, best_sec = scored[0]
        confidence = round(min(0.45 + (best_score / 18.0), 0.99), 2)

        focused = _extract_aspect_slice(best_sec.body, raw_words_set) if best_sec.category == "course" else None
        answer_text = f"{best_sec.title}\n{focused}" if focused else best_sec.body

        follow_ups = [q for q in best_sec.questions if q.lower() != cleaned.lower()]
        for _, other_sec in scored[1:4]:
            candidate = f"Tell me about {other_sec.short_name}" if other_sec.category == "course" else f"Tell me about {other_sec.title}"
            if candidate not in follow_ups:
                follow_ups.append(candidate)
        for q in self.get_suggested_questions(limit=6):
            if q not in follow_ups and len(follow_ups) < 4:
                follow_ups.append(q)

        return {
            "answer": answer_text,
            "source_section": best_sec.title,
            "confidence": confidence,
            "is_matched": True,
            "suggestions": follow_ups[:4],
        }


knowledge_engine = KnowledgeEngine()


def read_raw_text() -> str:
    path = get_knowledge_path()
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8")


def save_raw_text(content: str) -> dict[str, Any]:
    """Atomically write updated text to campus_info.txt and reload the engine."""
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    path = get_knowledge_path()
    tmp_path = path.with_suffix(".txt.tmp")
    tmp_path.write_text(normalized, encoding="utf-8")
    os.replace(tmp_path, path)
    knowledge_engine.reload()
    return knowledge_engine.get_file_stats()
