"""SPEAK: a foreman's voice note (any language) becomes a daily log.

Step 1 (AI, speech-to-text): Groq Whisper turns the audio into text and detects the language.
Step 2 (AI, extraction):     the LLM reads the text (Hindi, Arabic, Urdu, Malayalam, English...)
                             and fills a structured draft: machine, hours, idle reason, workers.
Step 3 (Python, checks):     Pydantic checks the shape; Python checks the machine exists and hours make sense.
Step 4 (Human):              the foreman/engineer checks the draft and confirms. Only then is it saved.
"""
import json
import os
import re
from datetime import date, timedelta
from typing import Optional

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, select

from backend.ai.llm import ask_llm
from backend.models import DailyLog, Equipment, Project, ResourceRequest

STT_MODEL = os.getenv("GROQ_STT_MODEL", "whisper-large-v3")      # speech-to-text model on Groq


# ---------- the shape of a draft (Pydantic checks it) ----------
class LogEntry(BaseModel):
    equipment_code: Optional[str] = None                 # None = a manpower-only line
    hours_worked: float = Field(0, ge=0, le=24)          # ge = greater or equal, le = less or equal
    hours_idle: float = Field(0, ge=0, le=24)
    idle_reason: str = ""                                # always in English
    workers_count: int = Field(0, ge=0)
    notes: str = ""


class LogDraft(BaseModel):
    project_code: str
    log_date: date
    source: str = "TEXT"                                 # TEXT or VOICE
    language: str = "Unknown"
    original_text: str                                   # the foreman's own words (proof)
    english_translation: str = ""
    entries: list[LogEntry] = []
    warnings: list[str] = []                             # things the human should double-check


EXTRACT_PROMPT = """You turn a construction foreman's daily voice note into a structured site log.
The note can be in any language (Hindi, Arabic, Urdu, Malayalam, Tamil, Bengali, English...).
Today is {today}. If the note says "today", use today's date; "yesterday" = the day before.
Machines on this project (use these exact codes; match "the crane", "excavator" etc. to them):
{machines}

Rules:
- Use ONLY what the note says. Never invent hours or machines. If unsure, leave it out.
- One entry per machine mentioned. Put worker counts on the machine they work with, or in an entry with equipment_code null.
- idle_reason and notes must be in clear English. Keep the cause (client, supplier, weather...) exactly as said.
Answer ONLY with JSON in this shape:
{{"log_date": "YYYY-MM-DD", "language": "...", "english_translation": "...",
  "entries": [{{"equipment_code": "CRN-09", "hours_worked": 6, "hours_idle": 4,
               "idle_reason": "...", "workers_count": 0, "notes": "..."}}]}}"""


# ---------- step 1: speech to text ----------
def transcribe(audio: bytes, filename: str) -> tuple[str, str]:
    """Audio file -> (text, language). Uses Groq Whisper."""
    from groq import Groq

    client = Groq()                                       # reads GROQ_API_KEY from the environment
    result = client.audio.transcriptions.create(
        file=(filename, audio), model=STT_MODEL, response_format="verbose_json")
    return result.text.strip(), (getattr(result, "language", None) or "Unknown")


# ---------- step 2 + 3: text to checked draft ----------
def project_machines(session: Session, project_code: str) -> list[Equipment]:
    """Machines working on this project: from active requests and recent logs."""
    codes = set(session.exec(select(ResourceRequest.equipment_code)
                             .where(ResourceRequest.project_code == project_code)
                             .where(ResourceRequest.equipment_code.is_not(None))
                             .where(ResourceRequest.status.in_(["MOBILISED", "IN_OPERATION"]))).all())
    codes |= set(session.exec(select(DailyLog.equipment_code)
                              .where(DailyLog.project_code == project_code)
                              .where(DailyLog.equipment_code.is_not(None))
                              .where(DailyLog.log_date >= date.today() - timedelta(days=14))).all())
    return [session.get(Equipment, c) for c in sorted(codes)]


def extract_log(session: Session, text: str, project_code: str,
                source: str = "TEXT", language_hint: str = "") -> LogDraft:
    if not session.get(Project, project_code):
        raise ValueError(f"Unknown project {project_code}")
    machines = project_machines(session, project_code)
    machine_list = "\n".join(f"- {m.code}: {m.name} ({m.type})" for m in machines) or "- (none)"

    prompt = EXTRACT_PROMPT.format(today=date.today().isoformat(), machines=machine_list)
    reply = ask_llm(prompt, text)
    if not reply:
        raise RuntimeError("AI is not available. Check GROQ_API_KEY and the server log.")

    match = re.search(r"\{.*\}", reply, re.S)             # take only the JSON part
    try:
        data = json.loads(match.group(0)) if match else {}
        draft = LogDraft(project_code=project_code, source=source, original_text=text,
                         log_date=data.get("log_date") or date.today(),
                         language=data.get("language") or language_hint or "Unknown",
                         english_translation=data.get("english_translation", ""),
                         entries=data.get("entries", []))
    except (json.JSONDecodeError, ValidationError) as e:
        raise RuntimeError(f"AI answer could not be read: {e}")

    # Python checks (the AI can make mistakes, so we never trust it blindly)
    known = {m.code for m in machines}
    for entry in draft.entries:
        if entry.equipment_code and entry.equipment_code not in known:
            draft.warnings.append(f"Machine {entry.equipment_code} is not on this project. Please check.")
            entry.equipment_code = None
        if entry.hours_worked + entry.hours_idle > 16:
            draft.warnings.append(f"{entry.equipment_code or 'Entry'}: more than 16 hours in one day. Please check.")
    if draft.log_date > date.today():
        draft.warnings.append("Log date is in the future. Please check.")
    if not draft.entries:
        draft.warnings.append("No machine or worker information found in the note.")
    return draft


# ---------- step 4: human confirmed -> save ----------
def save_draft(session: Session, draft: LogDraft) -> list[DailyLog]:
    logs = [DailyLog(log_date=draft.log_date, project_code=draft.project_code,
                     equipment_code=e.equipment_code, hours_worked=e.hours_worked,
                     hours_idle=e.hours_idle, idle_reason=e.idle_reason,
                     workers_count=e.workers_count, notes=e.notes, source=draft.source,
                     language=draft.language, raw_text=draft.original_text)
            for e in draft.entries]
    session.add_all(logs)
    session.commit()
    for log in logs:
        session.refresh(log)
    return logs