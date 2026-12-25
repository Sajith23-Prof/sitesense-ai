"""Business rules for the resource request flow.

Kept separate from main.py so that BOTH the API and (later) the AI agent
can use the same rules. One place for the logic = no duplicated bugs.

Flow: REQUESTED -> AVAILABILITY_CHECKED -> RESERVED -> MOBILISED
      -> IN_OPERATION -> DEMOBILISED -> CLOSED
"""
from datetime import date
from typing import Optional

from sqlmodel import Session, select

from backend.models import Equipment, Project, RequestEvent, ResourceRequest

STEPS = ["REQUESTED", "AVAILABILITY_CHECKED", "RESERVED", "MOBILISED",
         "IN_OPERATION", "DEMOBILISED", "CLOSED"]


def add_event(session: Session, request_id: int, step: str, detail: str = "") -> None:
    """Write one line in the request's history (timeline)."""
    session.add(RequestEvent(request_id=request_id, step=step, detail=detail))


def find_available_equipment(session: Session, req: ResourceRequest) -> list[Equipment]:
    """Machines of the requested type that are free on the start date."""
    if req.resource_type != "Equipment":
        return []                                   # materials are bought, not taken from the fleet
    query = (select(Equipment)
             .where(Equipment.type == req.resource_name)
             .where(Equipment.status != "MAINTENANCE")
             .where(Equipment.available_from <= req.start_date))
    return list(session.exec(query).all())


def create_request(session: Session, req: ResourceRequest) -> tuple[ResourceRequest, list[Equipment]]:
    """Save a new request, then immediately check availability."""
    req.status = "REQUESTED"
    session.add(req)
    session.flush()                                 # gives req an id
    add_event(session, req.id, "REQUESTED",
              f"{req.quantity:g} {req.unit} {req.resource_name} for {req.wbs_code} by {req.requested_by}")
    options = check_availability(session, req)
    session.commit()
    session.refresh(req)
    for machine in options:                         # reload after commit so the data is visible
        session.refresh(machine)
    return req, options


def check_availability(session: Session, req: ResourceRequest) -> list[Equipment]:
    options = find_available_equipment(session, req)
    if req.resource_type != "Equipment":
        detail = "Material: will be purchased through SAP S/4HANA (purchase requisition)"
    elif options:
        detail = "Available: " + ", ".join(e.code for e in options)
    else:
        detail = "No machine of this type is free on the start date. External hire needed."
    if req.status == "REQUESTED":
        req.status = "AVAILABILITY_CHECKED"
        add_event(session, req.id, "AVAILABILITY_CHECKED", detail)
    return options


def advance_request(session: Session, req: ResourceRequest,
                    equipment_code: Optional[str] = None, note: str = "") -> ResourceRequest:
    """Move a request to the next step, applying the rules of each step."""
    if req.status == "CLOSED":
        raise ValueError("Request is already closed.")
    next_step = STEPS[STEPS.index(req.status) + 1]
    machine = session.get(Equipment, req.equipment_code) if req.equipment_code else None

    if next_step == "AVAILABILITY_CHECKED":
        check_availability(session, req)
        session.commit()
        session.refresh(req)
        return req

    if next_step == "RESERVED":
        if req.resource_type == "Equipment":
            if not equipment_code:
                raise ValueError("Choose a machine (equipment_code) to reserve.")
            if equipment_code not in [e.code for e in find_available_equipment(session, req)]:
                raise ValueError(f"{equipment_code} is not available for this request.")
            machine = session.get(Equipment, equipment_code)
            machine.status = "RESERVED"
            machine.available_from = req.end_date
            req.equipment_code = equipment_code
            note = note or f"{equipment_code} reserved until {req.end_date}"
        else:
            req.s4_reference = "PR-PENDING"         # a later step will create the real SAP document
            note = note or "Purchase requisition to be created in SAP S/4HANA"

    elif next_step == "MOBILISED" and machine:
        project = session.get(Project, req.project_code)
        machine.status = "ON_SITE"
        machine.location = project.name if project else req.project_code
        note = note or f"{machine.code} moved to site"

    elif next_step == "DEMOBILISED" and machine:
        machine.status = "AVAILABLE"
        machine.location = "Yard (Mussafah)"
        machine.available_from = date.today()
        note = note or f"{machine.code} returned to yard"

    req.status = next_step
    add_event(session, req.id, next_step, note)
    session.commit()
    session.refresh(req)
    return req