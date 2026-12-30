"""LangGraph orchestration: Calling → Detail → Decision → (Human) → Persist.

This module only wires nodes and routing. Agent behaviour lives in
Agents live in `voice_agent.agents`, storage in `voice_agent.storage`.
"""
from langgraph.graph import END, START, StateGraph

from voice_agent.agents.calling import build_calling_node
from voice_agent.agents.decision import decide_visit
from voice_agent.agents.detail import build_detail_node
from voice_agent.orchestration.state import AgentState
from voice_agent.storage import mongo_store
from voice_agent.storage.postgres import Visit


def build_graph(channel, session_factory, mongo_db=None, settings=None, rag=None):
    """Build the compiled LangGraph with injected channel/services."""

    def decision_node(state: AgentState) -> AgentState:
        session = session_factory()
        try:
            visit = session.query(Visit).filter_by(id=state["visit_id"]).first()
            decision = decide_visit(session, visit, state.get("outcome", ""),
                                    state.get("extracted"), state.get("flags", {}),
                                    bool(state.get("rag_abstain", False)))
            session.commit()
        finally:
            session.close()
        channel.say(f"Decision: {decision['reason_one_line']}")
        return {"decision": decision}

    def human_node(state: AgentState) -> AgentState:
        session = session_factory()
        try:
            visit = session.query(Visit).filter_by(id=state["visit_id"]).first()
            if visit and visit.status not in ("OPTED_OUT", "CANCELLED"):
                visit.status = "NEEDS_HUMAN"
                session.commit()
        finally:
            session.close()
        if state.get("flags", {}).get("opt_out"):
            channel.say("Your number is marked do-not-call. Sorry for the trouble.")
        elif state.get("flags", {}).get("safety"):
            channel.say("Our team will contact you urgently about this.")
        else:
            channel.say("I'm passing this to a member of our team who will follow up.")
        return {}

    def persist_node(state: AgentState) -> AgentState:
        mongo_store.save_run(mongo_db, state["visit_id"], state.get("transcript_turns", []),
                             state.get("extracted"), state.get("decision", {}))
        return {}

    def route_after_calling(state: AgentState) -> str:
        if state.get("outcome") in ("CONFIRM", "RESCHEDULE") and not state.get("flags"):
            return "detail"
        return "decision"

    def route_after_decision(state: AgentState) -> str:
        return "human" if state.get("decision", {}).get("escalated") else "persist"

    builder = StateGraph(AgentState)
    builder.add_node("calling", build_calling_node(channel, session_factory))
    builder.add_node("detail", build_detail_node(channel, settings, rag))
    builder.add_node("decision", decision_node)
    builder.add_node("human", human_node)
    builder.add_node("persist", persist_node)
    builder.add_edge(START, "calling")
    builder.add_conditional_edges("calling", route_after_calling, ["detail", "decision"])
    builder.add_edge("detail", "decision")
    builder.add_conditional_edges("decision", route_after_decision, ["human", "persist"])
    builder.add_edge("human", "persist")
    builder.add_edge("persist", END)
    return builder.compile()


def invoke_visit(graph, settings, visit_id: int, customer_name: str) -> dict:
    """Run one visit through the graph (LangSmith-traced when enabled in env)."""
    initial: AgentState = {
        "visit_id": visit_id, "customer_name": customer_name,
        "transcript_turns": [], "qa": {}, "flags": {}, "rag_abstain": False,
    }
    if settings is not None and getattr(settings, "langsmith_enabled", False):
        from langsmith import tracing_context
        with tracing_context(enabled=True, project_name=settings.langsmith_project):
            return graph.invoke(initial)
    return graph.invoke(initial)
