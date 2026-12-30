"""Decision Agent: deterministic scheduler. Rules decide, reasons are templated.

The LLM is never asked to assign slots. Occupancy is read from Postgres and
the UNIQUE(technician, date, slot) constraint is the final backstop, so the
same technician slot can never be booked twice.
"""
from datetime import date, time

from voice_agent.agents.guardrails import classify_window
from voice_agent.storage.mongo_store import save_decision_log
from voice_agent.storage.postgres import (
    Customer,
    ScheduleAssignment,
    Technician,
    Visit,
    WaitingListEntry,
    get_schedule_rows,
)

SLOT_STARTS = [9, 11, 13, 15, 17]  # 2-hour slots
WINDOW_SLOTS = {"morning": [9, 11], "afternoon": [13, 15], "evening": [17]}


def _slot_end(start_hour: int) -> time:
    return time(start_hour + 2, 0)


def _techs_for(session, visit_date: date, appliance: str | None):
    """Skill-matched technicians, least-loaded that day first (then by id)."""
    techs = session.query(Technician).filter(Technician.is_active.is_(True)).all()
    matched = [t for t in techs if not appliance or appliance in (t.skills or [])]
    if appliance and not matched:
        matched = techs  # no specialist in the list: anyone can take it, human reviews
    load: dict[int, int] = {}
    for a in session.query(ScheduleAssignment).filter(
            ScheduleAssignment.visit_date == visit_date).all():
        load[a.technician_id] = load.get(a.technician_id, 0) + 1
    return sorted(matched, key=lambda t: (load.get(t.id, 0), t.id))


def _occupied(session, visit_date: date, exclude_visit_id: int | None) -> set[tuple[int, int]]:
    rows = session.query(ScheduleAssignment).filter(
        ScheduleAssignment.visit_date == visit_date).all()
    return {(a.technician_id, a.slot_start.hour) for a in rows if a.visit_id != exclude_visit_id}


def find_slot(session, visit_date: date, appliance: str | None, window: str | None,
              exclude_visit_id: int | None = None):
    """Return (technician, start_hour, kind) — kind is 'preferred' or 'next_available'."""
    occupied = _occupied(session, visit_date, exclude_visit_id)
    techs = _techs_for(session, visit_date, appliance)
    for start in WINDOW_SLOTS.get(window or "", []):
        for tech in techs:
            if (tech.id, start) not in occupied:
                return tech, start, "preferred"
    for start in SLOT_STARTS:  # next available anywhere that day, earliest first
        for tech in techs:
            if (tech.id, start) not in occupied:
                return tech, start, "next_available"
    return None


def assign_slot(session, visit: Visit, tech: Technician, start_hour: int) -> None:
    existing = session.query(ScheduleAssignment).filter_by(visit_id=visit.id).first()
    if existing:
        existing.technician_id = tech.id
        existing.visit_date = visit.visit_date
        existing.slot_start = time(start_hour, 0)
        existing.slot_end = _slot_end(start_hour)
        existing.status = "BOOKED"
    else:
        session.add(ScheduleAssignment(
            visit_id=visit.id, technician_id=tech.id, visit_date=visit.visit_date,
            slot_start=time(start_hour, 0), slot_end=_slot_end(start_hour), status="BOOKED",
        ))
    session.flush()


def release_slot(session, visit_id: int) -> None:
    session.query(ScheduleAssignment).filter_by(visit_id=visit_id).delete()
    session.flush()


def _apply_extracted(visit: Visit, extracted: dict | None) -> None:
    if not extracted:
        return
    for field in ("appliance", "problem", "landmark", "preferred_slot_raw", "time_window"):
        value = extracted.get(field)
        if value:
            setattr(visit, {"appliance": "appliance_type", "problem": "problem_summary"}.get(field, field), value)


def decide_visit(session, visit: Visit, outcome: str, extracted: dict | None,
                 flags: dict, rag_abstain: bool) -> dict:
    """Decide one visit. Flushes only — caller commits. Returns the decision log doc."""
    rules: list[str] = []

    def done(decision, reason, escalated):
        return {"decision": decision, "reason_one_line": reason,
                "escalated": escalated, "rules_triggered": rules}

    if flags.get("opt_out") or outcome == "OPT_OUT":
        rules.append("OPT_OUT")
        customer = session.query(Customer).filter_by(id=visit.customer_id).first()
        if customer:
            customer.do_not_call = True
        visit.status = "OPTED_OUT"
        release_slot(session, visit.id)
        return done("OPTED_OUT", "Customer said do not call again; opted out, slot freed, no further calls.", True)

    if flags.get("safety") or (extracted or {}).get("urgency") == "urgent":
        rules.append("SAFETY")
        visit.status = "NEEDS_HUMAN"
        return done("URGENT_HUMAN", "Burning smell reported; urgent human follow-up, routine flow stopped.", True)

    if outcome == "INVALID_KEY":
        rules.append("INVALID_KEY")
        visit.status = "NEEDS_HUMAN"
        return done("NEEDS_HUMAN", "Wrong key pressed repeatedly; human to follow up.", True)

    if outcome == "NO_ANSWER":
        rules.append("NO_ANSWER")
        visit.status = "UNCONFIRMED"  # held until the final pass (silence != cancel)
        return done("NO_RESPONSE_HELD", "No answer; slot held pending final pass, not treated as cancellation.", False)

    if outcome == "CANCEL":
        rules.append("CANCELLED")
        visit.status = "CANCELLED"
        release_slot(session, visit.id)
        return done("CANCELLED", "Customer cancelled; slot freed for the waiting list.", False)

    # CONFIRM / RESCHEDULE path
    _apply_extracted(visit, extracted)
    missing = [f for f in ("appliance_type", "problem_summary", "landmark", "preferred_slot_raw")
               if not getattr(visit, f)]
    if missing:
        rules.append("MISSING_DETAILS")
        visit.status = "NEEDS_HUMAN"
        return done("NEEDS_HUMAN", f"Missing details ({', '.join(missing)}); human to follow up.", True)
    if (extracted or {}).get("confidence", 1.0) < 0.6:
        rules.append("VAGUE_TIME")
        visit.status = "NEEDS_HUMAN"
        return done("NEEDS_HUMAN",
                    f"Preferred time is vague ('{visit.preferred_slot_raw}'); human to confirm an exact slot.", True)
    if rag_abstain:
        rules.append("RAG_ABSTAIN")
        visit.status = "NEEDS_HUMAN"
        return done("NEEDS_HUMAN", "Customer asked a cost question we could not answer; passed to a human.", True)

    found = find_slot(session, visit.visit_date, visit.appliance_type, visit.time_window,
                      exclude_visit_id=visit.id)
    if not found:
        rules.append("NO_SLOT")
        visit.status = "NEEDS_HUMAN"
        return done("NEEDS_HUMAN", "No technician slot available tomorrow; human to rearrange.", True)
    tech, start, kind = found
    assign_slot(session, visit, tech, start)
    visit.status = "RESCHEDULED" if outcome == "RESCHEDULE" else "CONFIRMED"
    if kind == "preferred":
        rules.append("CONFIRMED_PREFERRED")
        return done("CONFIRMED",
                    f"Confirmed {visit.appliance_type} visit with {tech.name} at {start:02d}:00 "
                    f"({visit.time_window or 'default'} preference).", False)
    rules.append("SLOT_FULL_MOVED")
    return done("CONFIRMED",
                f"Requested {visit.time_window or 'preferred'} slot full for {visit.appliance_type}; "
                f"booked next available {start:02d}:00 with {tech.name}.", False)


def promote_waiting(session, visit_date: date, mongo_db=None) -> list[dict]:
    """Fill freed slots from the waiting list (priority order, skill-matched). Caller commits after."""
    logs = []
    waiting = (session.query(WaitingListEntry)
               .filter(WaitingListEntry.status == "WAITING")
               .order_by(WaitingListEntry.priority, WaitingListEntry.created_at).all())
    for entry in waiting:
        window, _ = classify_window(entry.preferred_slot_raw or "")
        found = find_slot(session, visit_date, entry.appliance_type, window)
        if not found:
            continue
        tech, start, kind = found
        customer = session.query(Customer).filter_by(id=entry.customer_id).first()
        visit = Visit(
            customer_id=entry.customer_id, appliance_type=entry.appliance_type,
            problem_summary=entry.problem_summary, preferred_slot_raw=entry.preferred_slot_raw,
            time_window=window, visit_date=visit_date, status="CONFIRMED",
        )
        session.add(visit)
        session.flush()
        assign_slot(session, visit, tech, start)
        entry.status = "PROMOTED"
        reason = (f"Promoted from waiting list into freed {start:02d}:00 slot with {tech.name}."
                  if kind == "preferred" else
                  f"Promoted from waiting list; booked next available {start:02d}:00 with {tech.name}.")
        logs.append({"visit_id": visit.id, "decision": "PROMOTED_FROM_WAITING",
                     "reason_one_line": reason, "escalated": False,
                     "rules_triggered": ["WAITING_PROMOTION"], "customer": customer.name if customer else None})
    session.flush()
    return logs


def release_no_responses(session, mongo_db=None) -> list[dict]:
    """Final-pass rule: exhausted no-answers release their held slots."""
    logs = []
    held = session.query(Visit).filter(Visit.status == "UNCONFIRMED").all()
    for visit in held:
        release_slot(session, visit.id)
        visit.status = "NO_RESPONSE"
        logs.append({"visit_id": visit.id, "decision": "NO_RESPONSE_RELEASED",
                     "reason_one_line": "No answer after retries; held slot released to waiting list in final pass.",
                     "escalated": False, "rules_triggered": ["NO_ANSWER_RELEASED"]})
    session.flush()
    return logs


def build_final_schedule(session, visit_date: date, mongo_db=None) -> dict:
    """After all calls: release no-response slots, promote waiting list, report schedule."""
    logs = release_no_responses(session, mongo_db) + promote_waiting(session, visit_date, mongo_db)
    session.commit()
    for doc in logs:
        save_decision_log(mongo_db, doc)
    return {"released": len([l for l in logs if l["decision"] == "NO_RESPONSE_RELEASED"]),
            "promoted": len([l for l in logs if l["decision"] == "PROMOTED_FROM_WAITING"]),
            "rows": get_schedule_rows(session, visit_date), "logs": logs}
