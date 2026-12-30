"""Seed mock data: 3 technicians, 10 visits for tomorrow, 4 waiting-list customers.

Run:  python -m voice_agent.simulation.seed
This RESETS the mock tables (demo data only) and re-inserts them, so it is
safe to run repeatedly. visit_date = today + 1 ("tomorrow") so the demo
works on any day. All phone numbers are fake mock numbers.
"""
from datetime import date, time, timedelta

from sqlalchemy import text

from voice_agent.storage.postgres import (
    CallResponse,
    Customer,
    ScheduleAssignment,
    Technician,
    Visit,
    WaitingListEntry,
    create_tables,
    get_schedule_rows,
    get_session_factory,
    utcnow,
)

# (name, skills)
TECHNICIANS = [
    ("Ramesh Kumar", ["washing_machine", "refrigerator"]),
    ("Suresh Patil", ["air_conditioner", "washing_machine"]),
    ("Amit Verma", ["refrigerator", "microwave", "air_conditioner"]),
]

# (customer, lang, appliance, problem, landmark, preferred_raw, window, tech_idx, slot_start_hour)
VISITS = [
    ("Meena Joshi", "hi", "washing_machine", "Washing machine not draining water",
     "Near City Mall, FC Road", "Tomorrow morning", "morning", 0, 9),
    ("Rajesh Shinde", "en", "refrigerator", "Fridge not cooling",
     "Opposite Railway Station", "Tomorrow 11 am", "morning", 0, 11),
    ("Sunita Pawar", "hi", "air_conditioner", "AC blowing warm air",
     "Kothrud Stand ke paas", "Kal dopahar ko", "afternoon", 1, 11),
    ("Anil Deshmukh", "en", "washing_machine", "Loud noise while spinning",
     "Near Karve Nagar bus depot", "Tomorrow afternoon", "afternoon", 0, 13),
    ("Priya Nair", "en", "microwave", "Microwave not heating food",
     "Baner Main Road", "Tomorrow morning", "morning", 2, 9),
    ("Vikram Yadav", "hi", "air_conditioner", "Water dripping from indoor unit",
     "Near Hinjewadi Phase 1 gate", "Kal shaam ko", "evening", 1, 17),
    ("Kavita Mane", "hi", "refrigerator", "Freezer icing too much",
     "Near FC Road chowk", "Tomorrow dopahar", "afternoon", 2, 13),
    ("Sanjay Kulkarni", "en", "washing_machine", "Door lock error E2",
     "Aundh IT Park ke saamne", "Tomorrow evening", "evening", 0, 17),
    ("Rekha Chavan", "hi", "air_conditioner", "Weak cooling, remote not responding",
     "Near Paud Road school", "Tomorrow morning", "morning", 1, 9),
    ("Deepak Bhosale", "en", "microwave", "Sparks inside the oven",
     "Near Koregaon Park signal", "Tomorrow afternoon", "afternoon", 2, 15),
]

# (customer, lang, appliance, problem, preferred_raw, priority)
WAITING = [
    ("Farhan Sheikh", "en", "refrigerator", "Cooling very slow", "Tomorrow anytime", 1),
    ("Geeta Iyer", "hi", "washing_machine", "Paani nahi bhar raha hai", "Kal dopahar", 2),
    ("Manoj Tiwari", "en", "air_conditioner", "AC gas refill needed", "Tomorrow morning", 3),
    ("Asha Khanna", "hi", "microwave", "Display band hai", "Kal shaam", 4),
]


def _slot(start_hour: int) -> tuple[time, time]:
    return time(start_hour, 0), time(start_hour + 2, 0)  # 2-hour slots: 9,11,13,15,17


def seed_database(session, visit_date: date | None = None) -> dict:
    """Reset + insert all mock data in one transaction. Returns counts."""
    visit_date = visit_date or (date.today() + timedelta(days=1))
    now = utcnow()

    # Reset (child tables first). Mock demo data only. On Postgres also reset
    # the ID sequences so visit IDs restart at 1 for a clean demo run.
    if session.bind is not None and session.bind.dialect.name == "postgresql":
        session.execute(text(
            "TRUNCATE technicians, customers, visits, waiting_list, "
            "call_responses, schedule_assignments RESTART IDENTITY CASCADE"))
    else:
        for model in (ScheduleAssignment, CallResponse, Visit, WaitingListEntry, Customer, Technician):
            session.query(model).delete()

    techs = [Technician(name=n, skills=s, is_active=True) for n, s in TECHNICIANS]
    session.add_all(techs)
    session.flush()

    seq = 0

    def new_customer(name: str, lang: str) -> Customer:
        nonlocal seq
        seq += 1
        c = Customer(name=name, phone=f"+919000000{seq:03d}", language_pref=lang, do_not_call=False)
        session.add(c)
        session.flush()
        return c

    visits = []
    for i, (name, lang, appliance, problem, landmark, raw, window, tech_idx, hour) in enumerate(VISITS):
        customer = new_customer(name, lang)
        visit = Visit(
            customer_id=customer.id, appliance_type=appliance, problem_summary=problem,
            landmark=landmark, preferred_slot_raw=raw, time_window=window,
            visit_date=visit_date, status="BOOKED", created_at=now + timedelta(minutes=i),
        )
        session.add(visit)
        session.flush()
        start, end = _slot(hour)
        session.add(ScheduleAssignment(
            visit_id=visit.id, technician_id=techs[tech_idx].id,
            visit_date=visit_date, slot_start=start, slot_end=end, status="BOOKED",
        ))
        visits.append(visit)

    for i, (name, lang, appliance, problem, raw, priority) in enumerate(WAITING):
        customer = new_customer(name, lang)
        session.add(WaitingListEntry(
            customer_id=customer.id, appliance_type=appliance, problem_summary=problem,
            preferred_slot_raw=raw, priority=priority, status="WAITING",
            created_at=now + timedelta(minutes=100 + i),
        ))

    session.commit()
    return {
        "technicians": len(TECHNICIANS),
        "visits": len(VISITS),
        "waiting_list": len(WAITING),
        "assignments": len(VISITS),
        "visit_date": visit_date.isoformat(),
    }


def tomorrow_schedule(session, visit_date: date):
    """Demo query (shared implementation in db_postgres.get_schedule_rows)."""
    return get_schedule_rows(session, visit_date)


def main() -> None:
    create_tables()
    try:  # keep Mongo evidence in sync with the Postgres reset (stale docs would confuse demos)
        from voice_agent.storage.mongo import DECISIONS, EXTRACTED, TRANSCRIPTS
        from voice_agent.storage.mongo_store import get_database_if_available
        mongo_db = get_database_if_available()
        if mongo_db is not None:
            for name in (TRANSCRIPTS, EXTRACTED, DECISIONS):
                mongo_db[name].delete_many({})
    except Exception as exc:  # noqa: BLE001 — Mongo is optional evidence; Postgres seed must not fail
        print(f"  [Mongo clear skipped: {exc}]")
    session = get_session_factory()()
    try:
        counts = seed_database(session)
        print("Seeded:", counts)
        print(f"\nTomorrow's schedule ({counts['visit_date']}) by technician:")
        for tech, start, end, cust, appliance, landmark, status in tomorrow_schedule(
            session, date.fromisoformat(counts["visit_date"])
        ):
            print(f"  {tech:<15} {start:%H:%M}-{end:%H:%M}  {cust:<16} {appliance:<16} {landmark}  [{status}]")
    finally:
        session.close()


if __name__ == "__main__":
    main()
