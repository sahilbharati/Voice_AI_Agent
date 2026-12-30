"""PostgreSQL layer: models + engine/session helpers.

Postgres stores the *commitments* (customers, visits, technicians, waiting
list, call responses, final schedule). The UNIQUE constraint on
(technician_id, visit_date, slot_start) makes double-booking impossible
at the database level, whatever the application code does.
"""
from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Time,
    UniqueConstraint,
    create_engine,
    select,
)
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from voice_agent.config import get_settings


def utcnow() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Technician(Base):
    __tablename__ = "technicians"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), unique=True, nullable=False)
    skills = Column(JSON, nullable=False, default=list)  # e.g. ["washing_machine", ...]
    is_active = Column(Boolean, nullable=False, default=True)


class Customer(Base):
    __tablename__ = "customers"

    id = Column(Integer, primary_key=True)
    name = Column(String(100), nullable=False)
    phone = Column(String(20), unique=True, nullable=False)  # mock numbers only
    language_pref = Column(String(10), nullable=False, default="en")  # en | hi
    do_not_call = Column(Boolean, nullable=False, default=False)  # Test case 8


class Visit(Base):
    __tablename__ = "visits"

    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    appliance_type = Column(String(50), nullable=False)
    problem_summary = Column(String(255), nullable=False)
    landmark = Column(String(255))
    preferred_slot_raw = Column(String(100))  # customer's own words, e.g. "kal dopahar"
    time_window = Column(String(50))  # normalised window, e.g. "afternoon" (never invented)
    visit_date = Column(Date, nullable=False)
    status = Column(String(30), nullable=False, default="BOOKED")
    created_at = Column(DateTime, nullable=False, default=utcnow)


class WaitingListEntry(Base):
    __tablename__ = "waiting_list"

    id = Column(Integer, primary_key=True)
    customer_id = Column(Integer, ForeignKey("customers.id"), nullable=False)
    appliance_type = Column(String(50), nullable=False)
    problem_summary = Column(String(255), nullable=False)
    preferred_slot_raw = Column(String(100))
    priority = Column(Integer, nullable=False, default=1)  # 1 = highest
    status = Column(String(30), nullable=False, default="WAITING")
    created_at = Column(DateTime, nullable=False, default=utcnow)


class CallResponse(Base):
    """One row per call ATTEMPT — including no-answer and wrong key (Task 1)."""

    __tablename__ = "call_responses"

    id = Column(Integer, primary_key=True)
    visit_id = Column(Integer, ForeignKey("visits.id"), nullable=False)
    attempt_no = Column(Integer, nullable=False, default=1)
    raw_key = Column(String(10))  # what was pressed, e.g. "1", "7"; None if no answer
    outcome = Column(String(30), nullable=False)  # CONFIRM/CANCEL/RESCHEDULE/NO_ANSWER/INVALID_KEY/OPT_OUT
    started_at = Column(DateTime, nullable=False, default=utcnow)
    ended_at = Column(DateTime)


class ScheduleAssignment(Base):
    __tablename__ = "schedule_assignments"
    __table_args__ = (
        # THE anti-double-booking rule: one technician, one slot, once.
        UniqueConstraint("technician_id", "visit_date", "slot_start", name="uq_technician_slot"),
    )

    id = Column(Integer, primary_key=True)
    visit_id = Column(Integer, ForeignKey("visits.id"), unique=True, nullable=False)
    technician_id = Column(Integer, ForeignKey("technicians.id"), nullable=False)
    visit_date = Column(Date, nullable=False)
    slot_start = Column(Time, nullable=False)
    slot_end = Column(Time, nullable=False)
    status = Column(String(30), nullable=False, default="BOOKED")


def get_engine(url: str | None = None):
    return create_engine(url or get_settings().postgres_url, future=True)


def get_session_factory(url: str | None = None):
    return sessionmaker(bind=get_engine(url), future=True)


def create_tables(url: str | None = None) -> None:
    Base.metadata.create_all(get_engine(url))


def get_schedule_rows(session, visit_date: date):
    """Tomorrow's schedule by technician (the required demo query, ORM form)."""
    stmt = (
        select(Technician.name, ScheduleAssignment.slot_start, ScheduleAssignment.slot_end,
               Customer.name, Visit.appliance_type, Visit.landmark, ScheduleAssignment.status)
        .join(Technician, Technician.id == ScheduleAssignment.technician_id)
        .join(Visit, Visit.id == ScheduleAssignment.visit_id)
        .join(Customer, Customer.id == Visit.customer_id)
        .where(ScheduleAssignment.visit_date == visit_date)
        .order_by(Technician.name, ScheduleAssignment.slot_start)
    )
    return session.execute(stmt).all()
