"""End-to-end graph tests: the brief's 8 test cases + one clean confirmation.
Everything runs in Mock mode through the real LangGraph on seeded SQLite data.
"""
from datetime import date, timedelta

from voice_agent.agents.decision import build_final_schedule
from voice_agent.channels.simulated import ScriptedChannel
from voice_agent.orchestration.graph import build_graph, invoke_visit
from voice_agent.simulation.test_cases import CASES
from voice_agent.storage.postgres import (
    CallResponse,
    Customer,
    ScheduleAssignment,
    Visit,
    WaitingListEntry,
)


def run_script(session_factory, settings, rag, mongo, presses, replies, visit_id=1):
    channel = ScriptedChannel(presses=list(presses), replies=list(replies))
    graph = build_graph(channel, session_factory, mongo, settings, rag)
    session = session_factory()
    try:
        visit = session.query(Visit).filter_by(id=visit_id).first()
        name = session.query(Customer).filter_by(id=visit.customer_id).first().name
    finally:
        session.close()
    final = invoke_visit(graph, settings, visit_id, name)
    return channel, final


def get_visit(session_factory, visit_id):
    session = session_factory()
    try:
        v = session.query(Visit).filter_by(id=visit_id).first()
        return v.status, v
    finally:
        session.close()


def test_clean_confirmation(session_factory, settings, rag, mongo):
    _ch, final = run_script(session_factory, settings, rag, mongo,
                            ["1"], ["My washing machine is not draining water",
                                    "Near City Mall, FC Road", "Tomorrow morning"])
    assert final["outcome"] == "CONFIRM"
    assert final["decision"]["decision"] == "CONFIRMED"
    assert final["decision"]["escalated"] is False
    status, _ = get_visit(session_factory, 1)
    assert status == "CONFIRMED"
    session = session_factory()
    try:
        a = session.query(ScheduleAssignment).filter_by(visit_id=1).first()
        assert (a.slot_start.hour, a.slot_end.hour) == (9, 11)  # her original morning slot
    finally:
        session.close()
    dec = mongo["agent_decision_logs"].docs
    assert dec and dec[0]["escalated"] is False and dec[0]["reason_one_line"]


def test_case1_wrong_key(session_factory, settings, rag, mongo):
    case = CASES[1]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["outcome"] == "INVALID_KEY"
    assert final["decision"]["escalated"] is True
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "NEEDS_HUMAN"
    session = session_factory()
    try:
        rows = session.query(CallResponse).filter_by(visit_id=case.visit_id).all()
        assert [r.outcome for r in rows] == ["INVALID_KEY"] * 3  # every wrong key saved
        assert all(r.raw_key == "7" for r in rows)
    finally:
        session.close()


def test_case2_no_answer_then_final_release_and_promotion(session_factory, settings, rag, mongo):
    case = CASES[2]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["outcome"] == "NO_ANSWER"
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "UNCONFIRMED"  # held, not cancelled
    session = session_factory()
    try:
        build_final_schedule(session, date.today() + timedelta(days=1), mongo)
        status, _ = get_visit(session_factory, case.visit_id)
        assert status == "NO_RESPONSE"
        w = session.query(WaitingListEntry).filter_by(priority=1).first()
        assert w.status == "PROMOTED"
    finally:
        session.close()


def test_case3_confirm_then_not_home(session_factory, settings, rag, mongo):
    case = CASES[3]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["outcome"] == "CANCEL"
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "CANCELLED"
    session = session_factory()
    try:
        build_final_schedule(session, date.today() + timedelta(days=1), mongo)
        w = session.query(WaitingListEntry).filter_by(priority=1).first()
        assert w.status == "PROMOTED"  # freed slot filled from waiting list
    finally:
        session.close()


def test_case4_vague_time(session_factory, settings, rag, mongo):
    case = CASES[4]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["extracted"]["time_window"] == "afternoon"
    assert final["extracted"]["confidence"] < 0.6
    assert final["decision"]["escalated"] is True
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "NEEDS_HUMAN"


def test_case5_slot_full_moves_to_next_available(session_factory, settings, rag, mongo):
    case = CASES[5]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["decision"]["decision"] == "CONFIRMED"
    assert "full" in final["decision"]["reason_one_line"]
    session = session_factory()
    try:
        a = session.query(ScheduleAssignment).filter_by(visit_id=case.visit_id).first()
        assert a.slot_start.hour == 13  # earliest free washing-machine slot (Suresh)
    finally:
        session.close()


def test_case6_burning_smell(session_factory, settings, rag, mongo):
    case = CASES[6]
    channel, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["flags"].get("safety") is True
    assert final["decision"]["decision"] == "URGENT_HUMAN"
    assert any("unplug" in m for m in channel.messages)  # safety instruction given
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "NEEDS_HUMAN"


def test_case7_unknown_cost_rag_abstains(session_factory, settings, rag, mongo):
    case = CASES[7]
    channel, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["rag_abstain"] is True
    assert final["decision"]["escalated"] is True
    assert any("I don't have that information" in m for m in channel.messages)  # no invented price
    status, _ = get_visit(session_factory, case.visit_id)
    assert status == "NEEDS_HUMAN"


def test_case8_do_not_call(session_factory, settings, rag, mongo):
    case = CASES[8]
    _ch, final = run_script(session_factory, settings, rag, mongo, case.presses, case.replies, case.visit_id)
    assert final["outcome"] == "OPT_OUT"
    status, visit = get_visit(session_factory, case.visit_id)
    assert status == "OPTED_OUT"
    session = session_factory()
    try:
        customer = session.query(Customer).filter_by(id=visit.customer_id).first()
        assert customer.do_not_call is True
        assert session.query(ScheduleAssignment).filter_by(visit_id=case.visit_id).first() is None
    finally:
        session.close()


def test_mongo_availability_check_uses_db_command(monkeypatch):
    """Regression: ping must use db.command('ping'), not db.admin.command (AttributeError)."""
    from voice_agent.storage import mongo_store

    class FakeHandle:
        def command(self, cmd):
            assert cmd == "ping"
            return {"ok": 1}

    monkeypatch.setattr(mongo_store, "get_database", lambda *a, **k: FakeHandle())
    assert mongo_store.get_database_if_available() is not None


def test_appliance_only_problem_then_clarification_keeps_appliance(session_factory, settings, rag, mongo):
    """Regression (live-run find): problem reply naming only the appliance, then
    clarification, must not lose the appliance to a seeded-value fallback."""
    _ch, final = run_script(session_factory, settings, rag, mongo,
                            ["1"], ["Washing machine", "Near City Mall", "Tomorrow morning",
                                    "It is not draining water"])
    assert final["extracted"]["appliance"] == "washing_machine"
    assert final["decision"]["decision"] == "CONFIRMED"
