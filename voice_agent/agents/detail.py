"""Detail Agent extraction: free text (Hindi/English) -> structured JSON.

Mock mode (default): deterministic rule-based parser — instant, testable,
zero quota. Real mode: LangChain + Gemini structured output, with automatic
fallback to the Mock parser if anything fails (never silently pretend).
The output schema is the single DetailExtraction model used everywhere,
including the JSONL fine-tuning samples.
"""
from pydantic import BaseModel

from voice_agent.agents.guardrails import (
    SAFETY_MESSAGE,
    UNKNOWN_MESSAGE,
    classify_window,
    detect_appliance,
    is_not_home,
    is_question,
    scan_text,
)
from voice_agent.orchestration.state import AgentState, new_turn


class DetailExtraction(BaseModel):
    appliance: str | None = None
    problem: str | None = None
    landmark: str | None = None
    preferred_slot_raw: str | None = None  # customer's own words, kept verbatim
    time_window: str | None = None  # morning | afternoon | evening | None (never invented)
    urgency: str = "normal"  # normal | urgent
    confidence: float = 0.0


REQUIRED_FIELDS = ("appliance", "problem", "landmark", "preferred_slot_raw")


def mock_extract(qa: dict) -> DetailExtraction:
    """Rule-based extraction from accumulated Q&A replies."""
    problem_text = (qa.get("problem") or "").strip()
    slot_text = (qa.get("slot") or qa.get("clarification") or "").strip()
    combined = " ".join(str(v) for v in qa.values() if v)

    # A reply that is a question ("How much...?") is not a problem statement.
    problem = None if (not problem_text or is_question(problem_text)) else problem_text
    if qa.get("clarification") and not problem:
        problem = qa["clarification"].strip() or None

    window, vague = classify_window(slot_text)
    confidence = 0.95
    if not problem:
        confidence -= 0.25
    if not (qa.get("landmark") or "").strip():
        confidence -= 0.25
    if not slot_text:
        confidence -= 0.25
    elif not window:
        confidence -= 0.20
    if vague:
        confidence -= 0.45  # vague time ("sometime after lunch, maybe") must land well below the 0.6 human threshold

    return DetailExtraction(
        appliance=detect_appliance(combined),
        problem=problem,
        landmark=(qa.get("landmark") or "").strip() or None,
        preferred_slot_raw=slot_text or None,
        time_window=window,
        urgency="urgent" if scan_text(combined)["safety"] else "normal",
        confidence=round(max(0.05, min(0.99, confidence)), 2),
    )


def real_extract(qa: dict, api_key: str, model: str) -> DetailExtraction:
    """LangChain + Gemini structured extraction. Falls back to Mock on any error."""
    try:
        from langchain_core.messages import HumanMessage
        from langchain_google_genai import ChatGoogleGenerativeAI

        chat_history = "\n".join(f"{k}: {v}" for k, v in qa.items() if v)
        prompt = (
            "Extract repair-visit details from this customer conversation (Hindi, "
            "Hinglish or English). Keep preferred_slot_raw in the customer's own "
            "words. Set time_window only if clearly stated (morning/afternoon/"
            "evening); if the time is vague like 'sometime after lunch, maybe', "
            "set time_window='afternoon' and confidence below 0.6. Never invent "
            "a landmark, appliance or exact time.\n\n" + chat_history
        )
        llm = ChatGoogleGenerativeAI(model=model, google_api_key=api_key)
        structured = llm.with_structured_output(DetailExtraction)
        result = structured.invoke([HumanMessage(content=prompt)])
        extraction = result if isinstance(result, DetailExtraction) else DetailExtraction(**result)
        # Canonicalise appliance names ("washing machine" -> "washing_machine") so
        # skill matching behaves identically in Mock and Real modes.
        canonical = detect_appliance(f"{extraction.appliance or ''} {extraction.problem or ''}")
        if canonical:
            extraction.appliance = canonical
        return extraction
    except Exception as exc:  # noqa: BLE001 — fall back loudly, demo must not die
        print(f"  [real extraction failed ({exc}); falling back to Mock extractor]")
        return mock_extract(qa)


def extract_details(qa: dict, mode: str = "mock", api_key: str = "", model: str = "") -> DetailExtraction:
    """Single entry point used by the graph: Mock by default, Real if configured."""
    if mode == "real" and api_key:
        return real_extract(qa, api_key, model)
    return mock_extract(qa)


def missing_fields(extraction: DetailExtraction) -> list[str]:
    return [f for f in REQUIRED_FIELDS if not getattr(extraction, f)]


def build_detail_node(channel, settings=None, rag=None):
    """Return the LangGraph detail node bound to a channel, settings and RAG index."""

    def _rag_reply(state: AgentState, text: str, turns: list[dict]) -> tuple[list[dict], bool]:
        if rag is None or not is_question(text):
            return turns, False
        answer, _score = rag.answer_question(text)
        if answer:
            channel.say(f"About that: {answer}")
            return [*turns, new_turn("agent", answer)], False
        channel.say(UNKNOWN_MESSAGE)
        return [*turns, new_turn("agent", UNKNOWN_MESSAGE)], True

    def detail_node(state: AgentState) -> AgentState:
        turns = state.get("transcript_turns", [])
        flags = dict(state.get("flags", {}))
        rag_abstain = bool(state.get("rag_abstain", False))
        qa: dict = {}
        questions = [
            ("problem", "What is the appliance problem?"),
            ("landmark", "What is a landmark near your address?"),
            ("slot", "What time tomorrow suits you — morning, afternoon or evening?"),
        ]
        cancelled_by_contradiction = False
        for key, question in questions:
            channel.say(question)
            turns = [*turns, new_turn("agent", question)]
            answer = channel.reply("")
            turns = [*turns, new_turn("customer", answer)]
            scanned = scan_text(answer)
            if scanned["safety"]:
                flags["safety"] = True
                channel.say(SAFETY_MESSAGE)
                break
            if scanned["opt_out"]:
                flags["opt_out"] = True
                channel.say("Understood. We will not call you again.")
                break
            qa[key] = answer
            turns, abstained = _rag_reply(state, answer, turns)
            rag_abstain = rag_abstain or abstained
            if key == "problem" and is_not_home(answer):
                follow = channel.reply("I'm sorry — should I cancel tomorrow's visit, or pick a new time?")
                turns = [*turns, new_turn("customer", follow)]
                follow_scan = scan_text(follow)
                if follow_scan["opt_out"]:
                    flags["opt_out"] = True
                elif "cancel" in follow.lower():
                    cancelled_by_contradiction = True
                else:
                    qa["slot"] = follow  # reschedule: treat follow-up as the new slot preference
                break

        outcome = "CANCEL" if cancelled_by_contradiction else state.get("outcome", "CONFIRM")
        extracted = None
        if not flags.get("safety") and not flags.get("opt_out"):
            mode = getattr(settings, "llm_mode", "mock") if settings else "mock"
            api_key = getattr(settings, "gemini_api_key", "") if settings else ""
            model = getattr(settings, "gemini_model", "") if settings else ""
            result = extract_details(qa, mode, api_key, model)
            # One clarification turn only if something is missing or the time is vague.
            if missing_fields(result) or result.confidence < 0.6:
                missing = missing_fields(result)
                ask = ("Could you tell me more — " + ", ".join(missing) + "?") if missing else \
                    "Could you pick a clearer time — morning, afternoon or evening?"
                channel.say(ask)
                extra = channel.reply("")
                turns = [*turns, new_turn("agent", ask), new_turn("customer", extra)]
                scanned = scan_text(extra)
                if scanned["safety"]:
                    flags["safety"] = True
                    channel.say(SAFETY_MESSAGE)
                elif scanned["opt_out"]:
                    flags["opt_out"] = True
                    channel.say("Understood. We will not call you again.")
                else:
                    if "problem" in missing:
                        qa["problem"] = f"{qa.get('problem', '')} {extra}".strip()  # keep original reply (appliance may be only in it)
                    elif "landmark" in missing:
                        qa["landmark"] = extra
                    elif extra:
                        qa["slot"] = extra
                    qa["clarification"] = extra
                    result = extract_details(qa, mode, api_key, model)
            extracted = result.model_dump()
        return {"qa": qa, "extracted": extracted, "flags": flags,
                "rag_abstain": rag_abstain, "outcome": outcome, "transcript_turns": turns}

    return detail_node
