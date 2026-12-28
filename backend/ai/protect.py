"""PROTECT: claim and delay early-warning.

Step 1 (Python): find days where machines waited 2+ hours, with a reason.
Step 2 (AI):     decide WHO caused each wait: CLIENT, SUPPLIER, INTERNAL, WEATHER or OTHER.
                 (works with English, Arabic or Hindi reasons and voice-note text)
Step 3 (Python): group days in a row into one "delay event", add up hours and cost,
                 and calculate the notice deadline (28 days from the first day).
Step 4 (AI):     draft a notice letter for the QS to check (CLIENT events only).

The AI classifies and writes. Python does dates, hours and money. A human sends the letter.
"""
import json
import re
from datetime import date, timedelta

from sqlmodel import Session, select

from backend.ai.llm import ask_llm
from backend.services import already_decided
from backend.models import Alert, DailyLog, Equipment, Project

MIN_IDLE_HOURS = 2              # ignore short normal waits
LOOKBACK_DAYS = 30
SHIFT_HOURS = 10
NOTICE_PERIOD_DAYS = 28         # FIDIC 2017 Sub-Clause 20.2.1 (typical; check the actual contract)
URGENT_DAYS_LEFT = 14

RESPONSIBLE = ["CLIENT", "SUPPLIER", "INTERNAL", "WEATHER", "OTHER"]

CLASSIFY_PROMPT = """You classify the cause of delays on construction sites in the UAE.
The text may be in English, Arabic, Hindi or another language.
Choose who is responsible:
- CLIENT: the employer, client, consultant or engineer (late drawings, late approvals, instructions, changes, no site access)
- SUPPLIER: a supplier or subcontractor of the contractor (late delivery, wrong material)
- INTERNAL: the contractor's own planning, crew or equipment
- WEATHER: weather conditions
- OTHER: anything else
Answer ONLY with JSON: {"responsible": "...", "explanation": "one short sentence"}"""

NOTICE_PROMPT = """You are a contracts assistant for a construction contractor in the UAE.
Draft a short, formal notice letter from the Contractor to the Engineer about a delay event,
under the contract's claims clause (FIDIC 2017 Sub-Clause 20.2.1 style).
Use ONLY the facts given. Never invent numbers, dates or names. Use [square brackets] for anything unknown.
Structure: subject line, reference to the event, facts (dates, hours, machines), statement that the
Contractor gives notice of its entitlement to an extension of time and/or additional cost,
and that detailed particulars will follow. Keep it under 200 words."""


def classify_rule_based(text: str) -> dict:
    """Simple keyword fallback when the AI is not available."""
    t = text.lower()
    if any(k in t for k in ["client", "consultant", "engineer", "drawing", "approval", "instruction",
                            "العميل", "المخططات"]):
        return {"responsible": "CLIENT", "explanation": "Keywords point to the client or consultant."}
    if any(k in t for k in ["supplier", "delivery", "subcontractor", "डिलीवरी"]):
        return {"responsible": "SUPPLIER", "explanation": "Keywords point to a supplier."}
    if any(k in t for k in ["rain", "wind", "storm", "heat", "sandstorm"]):
        return {"responsible": "WEATHER", "explanation": "Keywords point to weather."}
    return {"responsible": "INTERNAL", "explanation": "No external cause found."}


def classify(reason: str, raw_text: str = "") -> dict:
    """Ask the AI who is responsible; fall back to keywords if AI is not available."""
    text = f"Reason: {reason}\nOriginal words: {raw_text}".strip()
    reply = ask_llm(CLASSIFY_PROMPT, text)
    if reply:
        match = re.search(r"\{.*\}", reply, re.S)           # take the JSON part of the answer
        try:
            data = json.loads(match.group(0)) if match else {}
            if data.get("responsible") in RESPONSIBLE:
                data["method"] = "AI"
                return data
        except json.JSONDecodeError:
            pass
    data = classify_rule_based(text)
    data["method"] = "rules"
    return data


def find_delay_events(session: Session) -> list[dict]:
    """Group long waits into events: same project + same reason + days in a row."""
    since = date.today() - timedelta(days=LOOKBACK_DAYS)
    logs = session.exec(select(DailyLog)
                        .where(DailyLog.log_date >= since)
                        .where(DailyLog.hours_idle >= MIN_IDLE_HOURS)
                        .where(DailyLog.idle_reason != "")
                        .order_by(DailyLog.log_date)).all()

    groups: dict[tuple, list[DailyLog]] = {}
    for log in logs:
        groups.setdefault((log.project_code, log.idle_reason), []).append(log)

    events = []
    for (project_code, reason), group in groups.items():
        current = [group[0]]
        for log in group[1:]:
            if (log.log_date - current[-1].log_date).days <= 1:     # next day -> same event
                current.append(log)
            else:
                events.append(_summarise(session, project_code, reason, current))
                current = [log]
        events.append(_summarise(session, project_code, reason, current))
    return events


def _summarise(session: Session, project_code: str, reason: str, logs: list[DailyLog]) -> dict:
    idle_cost = 0
    for log in logs:
        machine = session.get(Equipment, log.equipment_code) if log.equipment_code else None
        if machine:
            idle_cost += log.hours_idle / SHIFT_HOURS * machine.daily_rate_aed
    voice = [log for log in logs if log.source == "VOICE"]
    return {
        "project_code": project_code,
        "reason": reason,
        "first_date": logs[0].log_date,
        "last_date": logs[-1].log_date,
        "days": len({log.log_date for log in logs}),
        "idle_hours": sum(log.hours_idle for log in logs),
        "machines": sorted({log.equipment_code for log in logs if log.equipment_code}),
        "max_workers_on_site": max(log.workers_count for log in logs),
        "equipment_idle_cost_aed": round(idle_cost),
        "log_ids": [log.id for log in logs],
        "notes": [log.notes for log in logs if log.notes],
        "voice_notes": [f"{log.log_date} ({log.language}): {log.raw_text}" for log in voice],
        "raw_text": " ".join(log.raw_text for log in logs if log.raw_text),
    }


def draft_notice(event: dict, project_name: str) -> str:
    facts = {**event, "project": project_name}
    letter = ask_llm(NOTICE_PROMPT, json.dumps(facts, default=str, ensure_ascii=False))
    if letter:
        return letter
    return (f"Subject: Notice of Claim - delay to {project_name}\n\n"
            f"To: The Engineer, [name]\n\n"
            f"We hereby give notice under Sub-Clause 20.2.1 of the Contract of an event giving rise "
            f"to a claim. From {event['first_date']} to {event['last_date']} ({event['days']} days), "
            f"works were delayed because of: {event['reason']}. Equipment affected: "
            f"{', '.join(event['machines'])}, with {event['idle_hours']:g} idle hours recorded in the "
            f"daily site logs. The Contractor considers itself entitled to an extension of time and/or "
            f"additional cost, and will submit fully detailed particulars in due course.\n\n"
            f"For and on behalf of the Contractor\n[name, title]")


def run_protect(session: Session) -> list[Alert]:
    old = session.exec(select(Alert).where(Alert.status == "OPEN")
                       .where(Alert.type.in_(["CLAIM_RISK", "SUPPLIER_DELAY"]))).all()
    for alert in old:
        session.delete(alert)

    cache: dict[str, dict] = {}             # classify each different reason only once
    new_alerts = []
    for ev in find_delay_events(session):
        key = ev["reason"]
        if key not in cache:
            cache[key] = classify(ev["reason"], ev["raw_text"])
        result = cache[key]
        project = session.get(Project, ev["project_code"])
        evidence = (f"Daily log IDs {ev['log_ids']}; {ev['idle_hours']:g} idle hours on "
                    f"{', '.join(ev['machines'])}; classified as {result['responsible']} "
                    f"by {result['method']}: {result.get('explanation', '')}")
        if ev["voice_notes"]:
            evidence += " | Voice notes: " + " ; ".join(ev["voice_notes"])

        machines = ", ".join(ev["machines"])
        if result["responsible"] == "CLIENT":
            deadline = ev["first_date"] + timedelta(days=NOTICE_PERIOD_DAYS)
            if already_decided(session, "CLAIM_RISK", ev["project_code"], machines, deadline):
                continue                    # the manager already decided on this
            days_left = (deadline - date.today()).days
            alert = Alert(
                type="CLAIM_RISK",
                severity="HIGH" if days_left <= URGENT_DAYS_LEFT else "MEDIUM",
                title=f"Possible claim: {ev['days']}-day delay on {project.name}",
                message=(f"From {ev['first_date']} to {ev['last_date']}, work was delayed because of "
                         f"\"{ev['reason']}\". This looks like a CLIENT-caused event, so the company may be "
                         f"entitled to extra time and cost. Send a notice to the Engineer by {deadline} "
                         f"({days_left} days left). Equipment idle cost so far: about "
                         f"{ev['equipment_idle_cost_aed']:,} AED."),
                project_code=ev["project_code"],
                equipment_code=", ".join(ev["machines"]),
                estimated_impact_aed=ev["equipment_idle_cost_aed"],
                deadline=deadline,
                evidence=evidence,
                draft_notice=draft_notice(ev, project.name))
        elif result["responsible"] == "SUPPLIER":
            if already_decided(session, "SUPPLIER_DELAY", ev["project_code"], machines):
                continue                    # the manager already decided on this
            alert = Alert(
                type="SUPPLIER_DELAY",
                severity="MEDIUM",
                title=f"Supplier delay on {project.name}: {ev['days']} days",
                message=(f"From {ev['first_date']} to {ev['last_date']}: \"{ev['reason']}\". This is a "
                         f"SUPPLIER issue, not a claim against the client. Follow up with the supplier and "
                         f"check the purchase order terms for delay penalties or back-charges. Equipment idle "
                         f"cost: about {ev['equipment_idle_cost_aed']:,} AED."),
                project_code=ev["project_code"],
                equipment_code=", ".join(ev["machines"]),
                estimated_impact_aed=ev["equipment_idle_cost_aed"],
                evidence=evidence)
        else:
            continue                        # INTERNAL / WEATHER / OTHER: Predict handles idle cost
        session.add(alert)
        new_alerts.append(alert)

    session.commit()
    for alert in new_alerts:
        session.refresh(alert)
    return new_alerts