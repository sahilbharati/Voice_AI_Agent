"""Shared LangGraph state and transcript-turn helper."""
from datetime import UTC, datetime
from typing import TypedDict


class AgentState(TypedDict, total=False):
    visit_id: int
    customer_name: str
    outcome: str
    transcript_turns: list[dict]
    qa: dict
    extracted: dict | None
    flags: dict
    rag_abstain: bool
    decision: dict


def new_turn(speaker: str, text: str) -> dict:
    lowered = (text or "").lower()
    hindi_words = (" kal ", " dopahar", " subah", " shaam", " hai", "nahi", "kya", "kaise")
    is_hindi = any("\u0900" <= ch <= "\u097f" for ch in text) or any(w in f" {lowered} " for w in hindi_words)
    return {"speaker": speaker, "text": text, "language": "hi" if is_hindi else "en",
            "ts": datetime.now(UTC).isoformat()}
