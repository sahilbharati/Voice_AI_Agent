"""Calling Agent (Task 1): the 1/2/3 keypad prompt and suitable replies.

Every attempt — confirm, cancel, reschedule, wrong key, no answer, opt-out —
is saved to Postgres `call_responses` before routing.
"""
from voice_agent.agents.guardrails import SAFETY_MESSAGE, scan_text
from voice_agent.orchestration.state import AgentState, new_turn
from voice_agent.storage.postgres import CallResponse, utcnow

CALL_PROMPT = "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule: "


def _save_call(session_factory, visit_id: int, attempt: int, raw_key, outcome: str, started) -> None:
    session = session_factory()
    try:
        session.add(CallResponse(visit_id=visit_id, attempt_no=attempt, raw_key=raw_key,
                                 outcome=outcome, started_at=started, ended_at=utcnow()))
        session.commit()
    finally:
        session.close()


def build_calling_node(channel, session_factory):
    """Return the LangGraph calling node bound to a channel + DB sessions."""

    def calling_node(state: AgentState) -> AgentState:
        turns = state.get("transcript_turns", [])
        flags = dict(state.get("flags", {}))
        outcome, last_raw = "NO_ANSWER", None
        for attempt in (1, 2, 3):
            started = utcnow()
            channel.say(CALL_PROMPT.strip())
            turns = [*turns, new_turn("agent", CALL_PROMPT.strip())] if attempt == 1 else turns
            raw = channel.press_key(CALL_PROMPT)
            last_raw = raw or None
            turns = [*turns, new_turn("customer", raw)]
            scanned = scan_text(raw)
            if scanned["opt_out"]:
                outcome = "OPT_OUT"
                flags["opt_out"] = True
                _save_call(session_factory, state["visit_id"], attempt, raw[:20], outcome, started)
                channel.say("Understood. We will not call you again.")
                break
            if scanned["safety"]:
                outcome = "CONFIRM"  # they engaged; safety handled as flag downstream
                flags["safety"] = True
                _save_call(session_factory, state["visit_id"], attempt, raw[:20], "SAFETY", started)
                channel.say(SAFETY_MESSAGE)
                break
            if not raw:
                outcome = "NO_ANSWER"
                _save_call(session_factory, state["visit_id"], attempt, None, outcome, started)
                if attempt < 2:
                    continue  # one retry, then give up for this run
                break
            if raw == "1":
                outcome = "CONFIRM"
                _save_call(session_factory, state["visit_id"], attempt, raw, outcome, started)
                channel.say("Thank you — your visit tomorrow is confirmed. A few quick details please.")
                break
            if raw == "2":
                outcome = "CANCEL"
                _save_call(session_factory, state["visit_id"], attempt, raw, outcome, started)
                channel.say("Okay, I've cancelled tomorrow's visit and freed the slot.")
                break
            if raw == "3":
                outcome = "RESCHEDULE"
                _save_call(session_factory, state["visit_id"], attempt, raw, outcome, started)
                channel.say("Of course, let's pick a new time for tomorrow.")
                break
            outcome = "INVALID_KEY"
            _save_call(session_factory, state["visit_id"], attempt, raw, outcome, started)
            if attempt < 3:
                channel.say("Sorry, I didn't get that.")
                continue
            channel.say("I'll hand this to our team to follow up.")
        return {"outcome": outcome, "dtmf_raw": last_raw, "flags": flags, "transcript_turns": turns}


    return calling_node
