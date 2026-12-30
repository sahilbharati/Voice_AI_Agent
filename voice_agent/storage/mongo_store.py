"""Mongo persistence for one finished visit run (transcript, extracted JSON,
decision log). Postgres is written first by the graph nodes; Mongo is the
evidence copy — a Mongo failure must never fail the schedule, so errors are
reported here; the Postgres schedule is unaffected.
"""
from datetime import UTC, datetime

from voice_agent.storage.mongo import DECISIONS, EXTRACTED, TRANSCRIPTS, get_database


def _now() -> str:
    return datetime.now(UTC).isoformat()


def save_decision_log(db, doc: dict) -> bool:
    if db is None:
        return False
    try:
        db[DECISIONS].insert_one({**doc, "logged_at": _now()})
        return True
    except Exception as exc:  # noqa: BLE001 — evidence store must not break the flow
        print(f"  [Mongo unavailable ({exc}); decision kept in Postgres only]")
        return False


def save_run(db, visit_id: int, transcript: list[dict], extracted: dict | None, decision: dict) -> bool:
    """Write transcript + extracted JSON + decision log for one visit. Returns success."""
    if db is None:
        return False
    call_id = f"visit-{visit_id}-run"
    ok = True
    try:
        db[TRANSCRIPTS].insert_one({
            "visit_id": visit_id, "call_id": call_id,
            "turns": transcript, "final_outcome": decision.get("decision"),
            "logged_at": _now(),
        })
        if extracted:
            db[EXTRACTED].insert_one({
                "visit_id": visit_id, "call_id": call_id,
                "structured": extracted, "logged_at": _now(),
            })
        ok = save_decision_log(db, {"visit_id": visit_id, "call_id": call_id, **decision})
    except Exception as exc:  # noqa: BLE001
        print(f"  [Mongo unavailable ({exc}); run kept in Postgres only]")
        return False
    return ok


def list_human_cases(db) -> list[dict]:
    """The demo query: agent_decision_logs.find({escalated: true})."""
    if db is None:
        return []
    return list(db[DECISIONS].find({"escalated": True}))


def get_database_if_available():
    """Return a Mongo database handle, or None if Mongo is not reachable."""
    try:
        db = get_database()
        db.command("ping")
        return db
    except Exception:  # noqa: BLE001 — optional evidence store; Postgres still works
        return None
