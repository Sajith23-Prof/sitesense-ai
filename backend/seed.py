"""Fill the database with sample data (Al Noor Tower + Saadiyat Villas).

Run from the sitesense-ai folder:   python -m backend.seed

All companies, people and numbers are made up.
Dates are relative to today, so the demo always looks current.
Hidden problems for the AI to find:
  1. EXC-05 is idle ~50% on Al Noor while Saadiyat plans to hire an excavator  -> Predict
  2. CRN-07 idle 3 days waiting for CLIENT drawings (claim event)               -> Protect
  3. CRN-09 idle waiting for rebar from SUPPLIER (not a client claim)           -> Predict/Protect
"""
import random
from datetime import date, timedelta

from sqlmodel import Session, SQLModel

from backend.database import engine
from backend.models import (DailyLog, Equipment, Project, RequestEvent, ResourceRequest,
                            WBSElement)


def days_ago(n: int) -> date:
    return date.today() - timedelta(days=n)


def days_ahead(n: int) -> date:
    return date.today() + timedelta(days=n)


# ---------------------------------------------------------------- master data
# These are FUNCTIONS that build NEW objects every time.
# (Re-using the same objects twice in one running server breaks the second reset.)
def make_projects() -> list[Project]:
    return [
        Project(code="TWR-01", name="Al Noor Residential Tower (20 floors)", location="Al Reem Island, Abu Dhabi"),
        Project(code="VIL-02", name="Saadiyat Villas Phase 2", location="Saadiyat Island, Abu Dhabi"),
    ]


def make_wbs() -> list[WBSElement]:
    return [
        WBSElement(code="TWR-01.01", project_code="TWR-01", description="Foundation", budget_aed=5_000_000),
        WBSElement(code="TWR-01.02", project_code="TWR-01", description="Floors 1-10", budget_aed=18_000_000),
        WBSElement(code="TWR-01.03", project_code="TWR-01", description="Floors 11-20", budget_aed=18_000_000),
        WBSElement(code="TWR-01.04", project_code="TWR-01", description="MEP", budget_aed=6_000_000),
        WBSElement(code="VIL-02.01", project_code="VIL-02", description="Infrastructure and earthworks", budget_aed=3_500_000),
        WBSElement(code="VIL-02.02", project_code="VIL-02", description="Villa shells (Blocks A-C)", budget_aed=9_000_000),
    ]


def make_equipment() -> list[Equipment]:
    return [
        Equipment(code="CRN-07", name="Tower crane 12t", type="Tower crane", location="Saadiyat Villas",
                  status="ON_SITE", daily_rate_aed=2800, available_from=days_ahead(90)),
        Equipment(code="CRN-09", name="Tower crane 10t", type="Tower crane", location="Al Noor Tower",
                  status="ON_SITE", daily_rate_aed=2500, available_from=days_ahead(60)),
        Equipment(code="EXC-03", name="Excavator 30t", type="Excavator", location="Yard (Mussafah)",
                  status="MAINTENANCE", daily_rate_aed=1600, available_from=days_ahead(30)),
        Equipment(code="EXC-05", name="Excavator 20t", type="Excavator", location="Al Noor Tower",
                  status="ON_SITE", daily_rate_aed=1400, available_from=days_ahead(25)),
        Equipment(code="GEN-11", name="Generator 250kVA", type="Generator", location="Al Noor Tower",
                  status="ON_SITE", daily_rate_aed=450, available_from=days_ahead(60)),
        Equipment(code="GEN-12", name="Generator 500kVA", type="Generator", location="Yard (Mussafah)",
                  status="AVAILABLE", daily_rate_aed=700, available_from=date.today()),
        Equipment(code="PMP-02", name="Concrete pump 42m", type="Concrete pump", location="Yard (Mussafah)",
                  status="AVAILABLE", daily_rate_aed=1900, available_from=date.today()),
    ]


# ---------------------------------------------------------------- helpers
def reset_database() -> None:
    """Delete all tables and create them again (fresh start)."""
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)


def add_request(session: Session, events: list[tuple[str, str]], **fields) -> ResourceRequest:
    """Add one request plus its history events."""
    req = ResourceRequest(**fields)
    session.add(req)
    session.flush()                     # flush = send to DB now, so req.id gets a number
    for step, detail in events:
        session.add(RequestEvent(request_id=req.id, step=step, detail=detail))
    return req


def add_requests(session: Session) -> None:
    add_request(session,
                [("REQUESTED", "1 tower crane for Floors 1-10"), ("AVAILABILITY_CHECKED", "CRN-09 free in yard"),
                 ("RESERVED", "CRN-09 reserved"), ("MOBILISED", "CRN-09 erected on site"),
                 ("IN_OPERATION", "Daily logging started")],
                project_code="TWR-01", wbs_code="TWR-01.02", resource_type="Equipment",
                resource_name="Tower crane", quantity=1, unit="EA",
                start_date=days_ago(30), end_date=days_ahead(60),
                requested_by="Ahmed (Site Engineer)", status="IN_OPERATION", equipment_code="CRN-09")

    add_request(session,
                [("REQUESTED", "1 excavator for foundation works"), ("AVAILABILITY_CHECKED", "EXC-05 free"),
                 ("RESERVED", "EXC-05 reserved"), ("MOBILISED", "EXC-05 delivered"),
                 ("IN_OPERATION", "Daily logging started")],
                project_code="TWR-01", wbs_code="TWR-01.01", resource_type="Equipment",
                resource_name="Excavator", quantity=1, unit="EA",
                start_date=days_ago(20), end_date=days_ahead(25),
                requested_by="Ahmed (Site Engineer)", status="IN_OPERATION", equipment_code="EXC-05")

    add_request(session,
                [("REQUESTED", "1 tower crane for villa shells"), ("AVAILABILITY_CHECKED", "CRN-07 free"),
                 ("RESERVED", "CRN-07 reserved"), ("MOBILISED", "CRN-07 erected on site"),
                 ("IN_OPERATION", "Daily logging started")],
                project_code="VIL-02", wbs_code="VIL-02.02", resource_type="Equipment",
                resource_name="Tower crane", quantity=1, unit="EA",
                start_date=days_ago(40), end_date=days_ahead(90),
                requested_by="Fatima (Site Engineer)", status="IN_OPERATION", equipment_code="CRN-07")

    # Hidden problem 1: Saadiyat needs an excavator and plans external hire
    add_request(session,
                [("REQUESTED", "1 excavator for road earthworks"),
                 ("AVAILABILITY_CHECKED", "No excavator free on start date. External hire planned (approx. 1,800 AED/day)")],
                project_code="VIL-02", wbs_code="VIL-02.01", resource_type="Equipment",
                resource_name="Excavator", quantity=1, unit="EA",
                start_date=days_ahead(7), end_date=days_ahead(60),
                requested_by="Fatima (Site Engineer)", status="AVAILABILITY_CHECKED")

    add_request(session, [("REQUESTED", "200 tons rebar 16mm for Level 5-6 slabs")],
                project_code="TWR-01", wbs_code="TWR-01.02", resource_type="Material",
                resource_name="Rebar 16mm", quantity=200, unit="TO",
                start_date=days_ahead(10), end_date=days_ahead(10),
                requested_by="Ahmed (Site Engineer)", status="REQUESTED")


def add_daily_logs(session: Session) -> None:
    for n in range(14, 0, -1):          # 14 days ago ... yesterday
        d = days_ago(n)

        # CRN-09 (Al Noor): normal, but last 4 days waiting for rebar from SUPPLIER
        if n <= 4:
            idle = random.choice([3, 3.5, 4])
            session.add(DailyLog(
                log_date=d, project_code="TWR-01", equipment_code="CRN-09",
                hours_worked=10 - idle, hours_idle=idle,
                idle_reason="waiting for rebar delivery from supplier (Gulf Steel)",
                workers_count=random.randint(40, 46),
                source="VOICE" if n == 2 else "MANUAL",
                language="Hindi" if n == 2 else "English",
                raw_text=("क्रेन ने 6 घंटे काम किया, सरिया की डिलीवरी के लिए 4 घंटे इंतज़ार किया।"
                          if n == 2 else "")))
        else:
            idle = random.choice([0.5, 1, 1.5])
            session.add(DailyLog(
                log_date=d, project_code="TWR-01", equipment_code="CRN-09",
                hours_worked=10 - idle, hours_idle=idle, idle_reason="short waits between lifts",
                workers_count=random.randint(40, 46)))

        # EXC-05 (Al Noor): Hidden problem 1 -> idle about half the day, every day
        idle = random.choice([4.5, 5, 5.5, 6])
        session.add(DailyLog(
            log_date=d, project_code="TWR-01", equipment_code="EXC-05",
            hours_worked=10 - idle, hours_idle=idle,
            idle_reason="foundation excavation mostly finished, only small backfilling left",
            workers_count=0))

        # GEN-11 (Al Noor): healthy machine
        session.add(DailyLog(
            log_date=d, project_code="TWR-01", equipment_code="GEN-11",
            hours_worked=random.choice([10, 11, 12]), hours_idle=0))

        # CRN-07 (Saadiyat): Hidden problem 2 -> 3 days waiting for CLIENT drawings
        if n in (6, 5, 4):
            arabic = (n == 5)
            session.add(DailyLog(
                log_date=d, project_code="VIL-02", equipment_code="CRN-07",
                hours_worked=1 if n != 4 else 2, hours_idle=9 if n != 4 else 8,
                idle_reason="waiting for client's revised structural drawings for Villa Block C",
                workers_count=random.randint(28, 32),
                notes="Formwork crew also standing. Consultant informed by phone." if n == 6 else "",
                source="VOICE" if arabic else "MANUAL",
                language="Arabic" if arabic else "English",
                raw_text=("الرافعة عملت ساعة واحدة فقط، وننتظر المخططات المعدلة من العميل لمبنى الفلل C"
                          if arabic else "")))
        else:
            idle = random.choice([0.5, 1, 1.5])
            session.add(DailyLog(
                log_date=d, project_code="VIL-02", equipment_code="CRN-07",
                hours_worked=10 - idle, hours_idle=idle, idle_reason="short waits between lifts",
                workers_count=random.randint(28, 32)))


# ---------------------------------------------------------------- main
def main() -> None:
    random.seed(42)            # same "random" numbers every time -> same demo every time
    reset_database()
    projects, wbs, equipment = make_projects(), make_wbs(), make_equipment()
    with Session(engine) as session:
        session.add_all(projects + wbs + equipment)
        add_requests(session)
        add_daily_logs(session)
        session.commit()                # commit = save everything permanently
    print("Sample data loaded:")
    print(f"  {len(projects)} projects, {len(wbs)} WBS elements, {len(equipment)} machines")
    print("  5 resource requests, 14 days of daily logs (56 rows)")


if __name__ == "__main__":
    main()