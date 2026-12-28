"""SiteSense AI - backend API (FastAPI).

Run from the sitesense-ai folder:
    uvicorn backend.main:app --reload
Then open http://127.0.0.1:8000/docs
"""
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Annotated, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from sqlmodel import Session, SQLModel, select

from backend import s4_client, seed, services
from backend.ai import predict, protect, speak
from backend.database import create_db, get_session, is_empty
from backend.models import (Alert, DailyLog, Equipment, Project, RequestEvent, ResourceRequest,
                            WBSElement)


@asynccontextmanager
async def lifespan(app: FastAPI):
    create_db()                     # make sure tables exist when the server starts
    if is_empty():                  # a fresh server (e.g. on Render) starts with no data
        seed.main()
    yield


app = FastAPI(title="SiteSense AI API", version="0.1",
              description="Construction resource management with AI, connected to SAP S/4HANA",
              lifespan=lifespan)

SessionDep = Annotated[Session, Depends(get_session)]   # "give me a database session"


# ---------- request bodies (what the client sends) ----------
class RequestCreate(SQLModel):
    project_code: str
    wbs_code: str
    resource_type: str = "Equipment"        # Equipment / Material / Manpower
    resource_name: str                      # e.g. "Excavator"
    quantity: float = 1
    unit: str = "EA"
    start_date: date
    end_date: date
    requested_by: str


class AdvanceBody(SQLModel):
    equipment_code: Optional[str] = None    # needed when reserving equipment
    note: str = ""


# ---------- health ----------
@app.get("/")
def home():
    return {"app": "SiteSense AI", "status": "running", "docs": "/docs"}


@app.post("/demo/reset")
def reset_demo():
    """Put the demo data back to the start (fresh dates, no alerts). Sample data only."""
    seed.main()
    return {"status": "reset", "message": "Demo data reloaded"}


# ---------- projects & WBS ----------
@app.get("/projects", response_model=list[Project])
def list_projects(session: SessionDep):
    return session.exec(select(Project)).all()


@app.get("/projects/{project_code}/wbs", response_model=list[WBSElement])
def list_wbs(project_code: str, session: SessionDep):
    return session.exec(select(WBSElement).where(WBSElement.project_code == project_code)).all()


# ---------- equipment ----------
@app.get("/equipment", response_model=list[Equipment])
def list_equipment(session: SessionDep):
    return session.exec(select(Equipment).order_by(Equipment.code)).all()


# ---------- resource requests ----------
@app.get("/requests", response_model=list[ResourceRequest])
def list_requests(session: SessionDep, status: Optional[str] = None, project_code: Optional[str] = None):
    query = select(ResourceRequest)
    if status:
        query = query.where(ResourceRequest.status == status)
    if project_code:
        query = query.where(ResourceRequest.project_code == project_code)
    return session.exec(query.order_by(ResourceRequest.id.desc())).all()


@app.get("/requests/{request_id}")
def get_request(request_id: int, session: SessionDep):
    req = session.get(ResourceRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    events = session.exec(select(RequestEvent).where(RequestEvent.request_id == request_id)
                          .order_by(RequestEvent.id)).all()
    return {"request": req, "events": events}


@app.post("/requests", status_code=201)
def create_request(body: RequestCreate, session: SessionDep):
    if not session.get(WBSElement, body.wbs_code):
        raise HTTPException(status_code=400, detail=f"Unknown WBS element {body.wbs_code}")
    if body.end_date < body.start_date:
        raise HTTPException(status_code=400, detail="end_date must be after start_date")
    req, options = services.create_request(session, ResourceRequest(**body.model_dump()))
    return {"request": req, "available_equipment": options}


@app.get("/requests/{request_id}/availability", response_model=list[Equipment])
def availability(request_id: int, session: SessionDep):
    req = session.get(ResourceRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    return services.find_available_equipment(session, req)


@app.post("/requests/{request_id}/advance")
def advance(request_id: int, body: AdvanceBody, session: SessionDep):
    req = session.get(ResourceRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    try:
        req = services.advance_request(session, req, body.equipment_code, body.note)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return req


# ---------- daily logs & alerts ----------
@app.get("/logs", response_model=list[DailyLog])
def list_logs(session: SessionDep, equipment_code: Optional[str] = None, days: int = 14):
    query = select(DailyLog).where(DailyLog.log_date >= date.today() - timedelta(days=days))
    if equipment_code:
        query = query.where(DailyLog.equipment_code == equipment_code)
    return session.exec(query.order_by(DailyLog.log_date.desc())).all()


@app.get("/alerts", response_model=list[Alert])
def list_alerts(session: SessionDep, status: str = "OPEN"):
    return session.exec(select(Alert).where(Alert.status == status)
                        .order_by(Alert.created_at.desc())).all()


# ---------- AI: Predict (idle detective) ----------
@app.get("/ai/utilisation")
def utilisation(session: SessionDep, days: int = 7):
    """Idle % and idle cost per machine (calculated, no AI)."""
    return predict.machine_utilisation(session, days)


@app.post("/ai/predict/run")
def run_predict(session: SessionDep):
    """Scan all machines, find idle ones, suggest moves, save alerts."""
    alerts = predict.run_predict(session)
    return {"alerts_created": len(alerts), "alerts": alerts}


# ---------- AI: Protect (claim and delay early-warning) ----------
@app.post("/ai/protect/run")
def run_protect(session: SessionDep):
    """Find delays, decide who caused them, warn about claim deadlines, draft notices."""
    alerts = protect.run_protect(session)
    return {"alerts_created": len(alerts), "alerts": alerts}


class AlertUpdate(SQLModel):
    status: str                             # ACCEPTED or DISMISSED


@app.patch("/alerts/{alert_id}", response_model=Alert)
def update_alert(alert_id: int, body: AlertUpdate, session: SessionDep):
    """The manager accepts or dismisses an AI alert."""
    if body.status not in ("OPEN", "ACCEPTED", "DISMISSED"):
        raise HTTPException(status_code=400, detail="status must be OPEN, ACCEPTED or DISMISSED")
    alert = session.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    alert.status = body.status
    session.add(alert)
    session.commit()
    session.refresh(alert)
    return alert


@app.post("/alerts/{alert_id}/accept", response_model=Alert)
def accept_alert(alert_id: int, session: SessionDep):
    """Smart Accept: the manager approves an AI alert and the system does the matching action."""
    alert = session.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    try:
        return services.accept_alert(session, alert)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/alerts/{alert_id}", response_model=Alert)
def get_alert(alert_id: int, session: SessionDep):
    alert = session.get(Alert, alert_id)
    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")
    return alert


# ---------- AI: Speak (voice note -> daily log) ----------
class SpeakText(SQLModel):
    project_code: str
    text: str                               # the note as text (any language)


@app.post("/ai/speak/text", response_model=speak.LogDraft)
def speak_text(body: SpeakText, session: SessionDep):
    """Typed note in any language -> draft daily log (NOT saved yet)."""
    try:
        return speak.extract_log(session, body.text, body.project_code, source="TEXT")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except RuntimeError as e:
        raise HTTPException(status_code=503, detail=str(e))


@app.post("/ai/speak/voice", response_model=speak.LogDraft)
async def speak_voice(session: SessionDep, project_code: str = Form(...), file: UploadFile = File(...)):
    """Voice note (mp3, m4a, wav, ogg...) -> transcribe -> draft daily log (NOT saved yet)."""
    audio = await file.read()
    if len(audio) > 20 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Audio file is too big (max 20 MB).")
    try:
        text, language = speak.transcribe(audio, file.filename or "note.m4a")
        return speak.extract_log(session, text, project_code, source="VOICE", language_hint=language)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Speech or AI error: {e}")


@app.post("/ai/speak/confirm", response_model=list[DailyLog])
def speak_confirm(draft: speak.LogDraft, session: SessionDep):
    """The human checked the draft -> save it as daily logs."""
    if not draft.entries:
        raise HTTPException(status_code=400, detail="Nothing to save.")
    return speak.save_draft(session, draft)


# ---------- SAP S/4HANA ----------
@app.get("/s4/status")
def s4_status():
    """LIVE (SAP sandbox) or DEMO (sample data)."""
    return s4_client.status()


@app.get("/s4/purchase-orders")
def s4_purchase_orders(supplier: Optional[str] = None, top: int = 20):
    return s4_client.purchase_orders(supplier, top)


@app.get("/s4/purchase-orders/{purchase_order}/items")
def s4_purchase_order_items(purchase_order: str):
    return s4_client.purchase_order_items(purchase_order)


@app.get("/s4/suppliers")
def s4_suppliers(search: Optional[str] = None, top: int = 20):
    return s4_client.suppliers(search, top)


@app.post("/requests/{request_id}/send-to-s4")
def send_to_s4(request_id: int, session: SessionDep):
    """Material request -> purchase requisition for SAP S/4HANA, charged to the WBS."""
    req = session.get(ResourceRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    if req.resource_type == "Equipment":
        raise HTTPException(status_code=400, detail="Equipment comes from our fleet. Only materials go to SAP purchasing.")
    if req.status != "AVAILABILITY_CHECKED":
        raise HTTPException(status_code=400, detail=f"Request must be at AVAILABILITY_CHECKED (now {req.status}).")
    result = s4_client.create_purchase_requisition(req)
    req = services.advance_request(session, req, note=f"Purchase requisition {result['reference']} "
                                                      f"prepared for SAP S/4HANA (WBS {req.wbs_code})")
    req.s4_reference = result["reference"]
    session.add(req)
    session.commit()
    session.refresh(req)
    return {"request": req, "s4": result}