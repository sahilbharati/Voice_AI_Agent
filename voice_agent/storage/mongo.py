"""MongoDB layer: documents that are evidence, not commitments.

Mongo stores call transcripts, extracted JSON and agent decision logs —
nested, evolving documents that fit Mongo better than Postgres.
Postgres stays the source of truth if a Mongo write ever fails.
"""
from pymongo import MongoClient

from voice_agent.config import get_settings

# Collection names (one place, used everywhere)
TRANSCRIPTS = "call_transcripts"
EXTRACTED = "extracted_details"
DECISIONS = "agent_decision_logs"


def get_database(db_name: str | None = None, uri: str | None = None):
    settings = get_settings()
    client = MongoClient(uri or settings.mongo_uri, serverSelectionTimeoutMS=3000)
    return client[db_name or settings.mongo_db_name]


def ping() -> bool:
    """True if Mongo answers. Used by the seed script / health display."""
    try:
        get_database().command("ping")
        return True
    except Exception:  # noqa: BLE001 — health check: any failure means "not reachable"
        return False
