"""M2 tests: seed counts, the demo schedule query, and the anti-double-booking rule.

Runs against in-memory SQLite (same models/constraints) so tests need no
Docker. The identical models run on PostgreSQL via docker-compose locally.
"""
from datetime import date, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from voice_agent.simulation.seed import seed_database, tomorrow_schedule
from voice_agent.storage.postgres import Base, ScheduleAssignment, Technician, Visit


@pytest.fixture()
def session():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    s = sessionmaker(bind=engine)()
    yield s
    s.close()


def test_seed_counts(session):
    counts = seed_database(session)
    assert counts["technicians"] == 3
    assert counts["visits"] == 10
    assert counts["waiting_list"] == 4
    assert counts["assignments"] == 10


def test_tomorrow_schedule_by_technician(session):
    counts = seed_database(session)
    rows = tomorrow_schedule(session, date.fromisoformat(counts["visit_date"]))
    assert len(rows) == 10
    # Ordered by technician name, then slot start
    techs = [r[0] for r in rows]
    assert techs == sorted(techs)


def test_same_technician_slot_cannot_be_booked_twice(session):
    seed_database(session)
    tech = session.query(Technician).first()
    visit = session.query(Visit).first()
    # Reuse an already-booked slot for the same technician -> must fail.
    first = session.query(ScheduleAssignment).filter_by(technician_id=tech.id).first()
    other_visit = session.query(Visit).filter(Visit.id != visit.id).first()
    session.add(ScheduleAssignment(
        visit_id=other_visit.id, technician_id=tech.id, visit_date=first.visit_date,
        slot_start=first.slot_start, slot_end=time(23, 0), status="BOOKED",
    ))
    with pytest.raises(IntegrityError):
        session.commit()
