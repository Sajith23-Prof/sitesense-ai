"""Database tables for SiteSense AI.

Each class = one table. Each attribute = one column.
SQLModel = SQLAlchemy (database) + Pydantic (validation), by the FastAPI author.
"""
from datetime import date, datetime, timezone
from typing import Optional

from sqlmodel import Field, SQLModel


def utc_now() -> datetime:
    """Current time in UTC (with time zone), required by new SQLModel versions."""
    return datetime.now(timezone.utc)


# 1. Projects (in real life: copied from SAP S/4HANA)
class Project(SQLModel, table=True):
    __tablename__ = "projects"

    code: str = Field(primary_key=True)          # e.g. "TWR-01"
    name: str                                    # e.g. "Al Noor Residential Tower"
    location: str                                # e.g. "Abu Dhabi"


# 2. WBS elements = parts of a project, each with a budget
class WBSElement(SQLModel, table=True):
    __tablename__ = "wbs_elements"

    code: str = Field(primary_key=True)                         # e.g. "TWR-01.02"
    project_code: str = Field(foreign_key="projects.code")      # link to the project
    description: str                                            # e.g. "Floors 1-10"
    budget_aed: float


# 3. Equipment = the company's machines
class Equipment(SQLModel, table=True):
    __tablename__ = "equipment"

    code: str = Field(primary_key=True)          # e.g. "CRN-09"
    name: str                                    # e.g. "Tower crane 10t"
    type: str                                    # e.g. "Tower crane"
    location: str                                # e.g. "Al Noor Tower" or "Yard"
    status: str = "AVAILABLE"                    # AVAILABLE / RESERVED / ON_SITE / MAINTENANCE
    daily_rate_aed: float                        # cost per day (used to calculate idle cost)
    available_from: date                         # date the machine is free


# 4. Resource requests = "I need a crane / steel / workers"
class ResourceRequest(SQLModel, table=True):
    __tablename__ = "resource_requests"

    id: Optional[int] = Field(default=None, primary_key=True)   # auto number: 1, 2, 3...
    project_code: str = Field(foreign_key="projects.code")
    wbs_code: str = Field(foreign_key="wbs_elements.code")
    resource_type: str                           # Equipment / Material / Manpower
    resource_name: str                           # e.g. "Tower crane", "Rebar 16mm", "Steel fixers"
    quantity: float
    unit: str                                    # EA (each), TO (tons), M3, PERSON
    start_date: date
    end_date: date
    requested_by: str
    status: str = "REQUESTED"                    # our 7-step flow
    equipment_code: Optional[str] = Field(default=None, foreign_key="equipment.code")
    s4_reference: Optional[str] = None           # SAP document number, e.g. purchase requisition
    created_at: datetime = Field(default_factory=utc_now)


# 5. Request events = history/timeline of each request
class RequestEvent(SQLModel, table=True):
    __tablename__ = "request_events"

    id: Optional[int] = Field(default=None, primary_key=True)
    request_id: int = Field(foreign_key="resource_requests.id")
    step: str                                    # e.g. "RESERVED"
    detail: str = ""
    created_at: datetime = Field(default_factory=utc_now)


# 6. Daily logs = what happened on site each day (fuel for all AI features)
class DailyLog(SQLModel, table=True):
    __tablename__ = "daily_logs"

    id: Optional[int] = Field(default=None, primary_key=True)
    log_date: date
    project_code: str = Field(foreign_key="projects.code")
    equipment_code: Optional[str] = Field(default=None, foreign_key="equipment.code")
    hours_worked: float = 0
    hours_idle: float = 0
    idle_reason: str = ""                        # e.g. "waiting for rebar delivery"
    workers_count: int = 0
    notes: str = ""
    source: str = "MANUAL"                       # MANUAL / VOICE / TEXT
    language: str = "English"                    # language of the original report
    raw_text: str = ""                           # original words (proof for claims)
    created_at: datetime = Field(default_factory=utc_now)


# 7. Alerts = AI warnings and suggestions (makes the app proactive)
class Alert(SQLModel, table=True):
    __tablename__ = "alerts"

    id: Optional[int] = Field(default=None, primary_key=True)
    type: str                                    # IDLE_COST / REALLOCATION / CLAIM_RISK / SUPPLIER_DELAY
    severity: str = "MEDIUM"                     # LOW / MEDIUM / HIGH
    title: str
    message: str
    project_code: Optional[str] = None
    equipment_code: Optional[str] = None
    estimated_impact_aed: Optional[float] = None # money saved or at risk
    deadline: Optional[date] = None              # e.g. claim notice deadline
    evidence: str = ""                           # log IDs / facts that support the alert
    draft_notice: str = ""                       # Protect: draft notice letter for the QS to review
    related_request_id: Optional[int] = None     # e.g. the request a reallocation would serve
    action_result: str = ""                      # what the system did when the manager accepted
    status: str = "OPEN"                         # OPEN / ACCEPTED / DISMISSED
    created_at: datetime = Field(default_factory=utc_now)