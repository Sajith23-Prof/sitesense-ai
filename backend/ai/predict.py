"""PREDICT: the idle detective + smart reallocation.

Step 1 (Python, exact): calculate idle % and idle cost for every machine.
Step 2 (Python, exact): find another site that needs the same machine type,
                        and check the move is worth it AFTER transport cost.
Step 3 (Python, rules): decide the recommended action.
Step 4 (AI): write a short, clear message for the project manager.

Numbers AND decisions come from Python. The AI only writes the words.
"""
import json
from datetime import date, timedelta

from sqlmodel import Session, select

from backend.ai.llm import ask_llm
from backend.services import already_decided
from backend.models import Alert, DailyLog, Equipment, Project, ResourceRequest

IDLE_THRESHOLD_PCT = 30         # flag machines idle more than 30% of the time
LOOKBACK_DAYS = 7               # look at the last 7 days
SHIFT_HOURS = 10                # one working day = 10 hours
EXTERNAL_HIRE_FACTOR = 1.3      # renting from outside costs ~30% more than our own rate
MOVES_PER_REALLOCATION = 2      # go to the new site + come back later (to be safe)

# Cost of ONE move (transport + loading + setup), in AED. Demo estimates.
# A tower crane must be dismantled and erected again, so it is very expensive to move.
MOVE_COST_AED = {
    "Excavator": 2500,          # low-bed trailer + escort
    "Generator": 1200,          # truck + crane to lift it
    "Concrete pump": 1500,      # drives itself, plus setup
    "Tower crane": 60000,       # dismantle + transport + erect + safety inspection
}

# Words that suggest the client/consultant caused the wait
CLIENT_WORDS = ["client", "consultant", "engineer", "drawing", "approval", "instruction"]

SYSTEM_PROMPT = """You are a construction operations assistant writing to a project manager in the UAE.
Write 2-3 short sentences. Use ONLY the facts given. Never change or invent numbers.
Say what is happening, why it matters (money), and the recommended action.
If the facts include "recommended_action", your recommendation MUST be exactly that action, in your own words.
Do not add any other action (for example, never suggest moving or reallocating a machine unless
the facts include a net saving for that move)."""


def machine_utilisation(session: Session, days: int = LOOKBACK_DAYS) -> list[dict]:
    """Hours worked, hours idle, idle % and idle cost per machine."""
    since = date.today() - timedelta(days=days)
    logs = session.exec(select(DailyLog)
                        .where(DailyLog.log_date >= since)
                        .where(DailyLog.equipment_code.is_not(None))).all()

    stats: dict[str, dict] = {}
    for log in logs:
        s = stats.setdefault(log.equipment_code,
                             {"worked": 0, "idle": 0, "days": 0, "reasons": {}, "project": log.project_code})
        s["worked"] += log.hours_worked
        s["idle"] += log.hours_idle
        s["days"] += 1
        if log.hours_idle >= 2 and log.idle_reason:          # only count real waits
            s["reasons"][log.idle_reason] = s["reasons"].get(log.idle_reason, 0) + log.hours_idle

    result = []
    for code, s in stats.items():
        machine = session.get(Equipment, code)
        if machine is None:                              # log for a machine that no longer exists
            continue
        total = s["worked"] + s["idle"]
        result.append({
            "equipment_code": code,
            "type": machine.type,
            "project_code": s["project"],
            "days_logged": s["days"],
            "hours_worked": s["worked"],
            "hours_idle": s["idle"],
            "idle_pct": round(100 * s["idle"] / total, 1) if total else 0,
            "idle_cost_aed": round(s["idle"] / SHIFT_HOURS * machine.daily_rate_aed),
            "main_idle_reason": max(s["reasons"], key=s["reasons"].get) if s["reasons"] else "",
        })
    return sorted(result, key=lambda r: r["idle_pct"], reverse=True)


def find_reallocation(session: Session, machine: Equipment, current_project: str):
    """An open request on ANOTHER project for the same machine type, with no machine assigned."""
    return session.exec(select(ResourceRequest)
                        .where(ResourceRequest.resource_type == "Equipment")
                        .where(ResourceRequest.resource_name == machine.type)
                        .where(ResourceRequest.project_code != current_project)
                        .where(ResourceRequest.status.in_(["REQUESTED", "AVAILABILITY_CHECKED"]))
                        .where(ResourceRequest.equipment_code.is_(None))).first()


def recommended_action(u: dict) -> str:
    """Business rule (Python, not AI): what should the manager do about an idle machine?"""
    reason = u["main_idle_reason"].lower()
    if any(word in reason for word in CLIENT_WORDS):
        return ("Possible client-caused delay: ask the claim team to review it (see the claim alert). "
                "Keep the machine on site; moving it would not pay back.")
    move_cost = MOVE_COST_AED.get(u["type"], 5000) * MOVES_PER_REALLOCATION
    if move_cost > u["idle_cost_aed"] * 4:
        return f"Fix the cause on site; moving this machine costs about {move_cost:,} AED, so it should stay."
    return "Check the cause with the site team and plan work to use the machine fully."


def write_message(facts: dict, fallback: str) -> str:
    """AI writes the message; if AI is not available, use the template."""
    return ask_llm(SYSTEM_PROMPT, json.dumps(facts, default=str)) or fallback


def run_predict(session: Session) -> list[Alert]:
    # remove old open Predict alerts, so running twice doesn't create duplicates
    old = session.exec(select(Alert).where(Alert.status == "OPEN")
                       .where(Alert.type.in_(["IDLE_COST", "REALLOCATION"]))).all()
    for alert in old:
        session.delete(alert)

    new_alerts = []
    for u in machine_utilisation(session):
        if u["idle_pct"] < IDLE_THRESHOLD_PCT:
            continue
        machine = session.get(Equipment, u["equipment_code"])
        if machine.status != "ON_SITE":
            continue                                     # already moved or released: nothing to flag
        request = find_reallocation(session, machine, u["project_code"])

        alert = None
        if request:
            # Smart reallocation: move our idle machine instead of renting one
            days = (request.end_date - request.start_date).days
            external_rate = machine.daily_rate_aed * EXTERNAL_HIRE_FACTOR
            rental_avoided = round(days * external_rate)
            move_cost = MOVE_COST_AED.get(machine.type, 5000) * MOVES_PER_REALLOCATION
            saving = rental_avoided - move_cost              # NET saving

            if saving > 0 and already_decided(session, "REALLOCATION", u["project_code"], machine.code):
                continue                                     # the manager already decided on this
            if saving > 0:                                   # only suggest if it's worth it
                target = session.get(Project, request.project_code)
                facts = {**u, "other_project": target.name, "request_id": request.id,
                         "needed_from": request.start_date, "needed_days": days,
                         "external_hire_rate_aed_per_day": round(external_rate),
                         "rental_avoided_aed": rental_avoided,
                         "transport_cost_aed": move_cost,
                         "net_saving_aed": saving}
                fallback = (f"{machine.code} was idle {u['idle_pct']}% in the last {LOOKBACK_DAYS} days "
                            f"({u['main_idle_reason']}). {target.name} needs one {machine.type.lower()} from "
                            f"{request.start_date} (request #{request.id}) and plans external hire. "
                            f"Moving {machine.code} avoids about {rental_avoided:,} AED of rental; after "
                            f"{move_cost:,} AED transport (there and back), the net saving is about {saving:,} AED.")
                alert = Alert(type="REALLOCATION", severity="HIGH",
                              title=f"Move idle {machine.code} to {target.name}",
                              message=write_message(facts, fallback),
                              project_code=u["project_code"], equipment_code=machine.code,
                              estimated_impact_aed=saving,
                              related_request_id=request.id,
                              evidence=f"Idle {u['hours_idle']}h of {u['hours_worked'] + u['hours_idle']}h "
                                       f"over {u['days_logged']} days; open request #{request.id}; "
                                       f"rental avoided {rental_avoided:,} - transport {move_cost:,} = {saving:,} AED")

        if alert is None and already_decided(session, "IDLE_COST", u["project_code"], machine.code):
            continue                                         # the manager already decided on this
        if alert is None:
            # No worthwhile move: report the idle cost, with an action decided by Python
            action = recommended_action(u)
            facts = {**u, "recommended_action": action}
            fallback = (f"{machine.code} was idle {u['idle_pct']}% in the last {LOOKBACK_DAYS} days, "
                        f"costing about {u['idle_cost_aed']:,} AED. Main reason: "
                        f"{u['main_idle_reason'] or 'not recorded'}. {action}")
            alert = Alert(type="IDLE_COST", severity="HIGH" if u["idle_pct"] >= 40 else "MEDIUM",
                          title=f"{machine.code} idle {u['idle_pct']}% this week",
                          message=write_message(facts, fallback),
                          project_code=u["project_code"], equipment_code=machine.code,
                          estimated_impact_aed=u["idle_cost_aed"],
                          evidence=f"Idle {u['hours_idle']}h over {u['days_logged']} days; "
                                   f"reason: {u['main_idle_reason']}; action rule: {action}")

        session.add(alert)
        new_alerts.append(alert)

    session.commit()
    for alert in new_alerts:
        session.refresh(alert)
    return new_alerts