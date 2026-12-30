"""Command-line simulation of the calling campaign.

Interactive (default): you type the key (1/2/3) and replies as the customer.
    python -m voice_agent.main                 # call all 10 visits, then build the schedule
    python -m voice_agent.main --visit 3       # call one visit interactively
Scripted (for demo/testing, no typing):
    python -m voice_agent.main --case 5        # run brief test case 5, then final schedule pass
Run `python -m voice_agent.simulation.seed` first. LLM_MODE=mock by default (no API key needed).
"""
import argparse
from datetime import date, timedelta

from voice_agent.agents.decision import build_final_schedule
from voice_agent.channels.cli import CliChannel
from voice_agent.channels.simulated import ScriptedChannel
from voice_agent.config import get_settings
from voice_agent.orchestration.graph import build_graph, invoke_visit
from voice_agent.rag.retriever import RagIndex
from voice_agent.simulation.test_cases import CASES
from voice_agent.storage.mongo_store import get_database_if_available, list_human_cases
from voice_agent.storage.postgres import (
    Customer,
    Visit,
    create_tables,
    get_session_factory,
)


def _visit_label(session, visit_id: int) -> str:
    visit = session.query(Visit).filter_by(id=visit_id).first()
    customer = session.query(Customer).filter_by(id=visit.customer_id).first()
    return customer.name if customer else f"visit {visit_id}"


def _print_result(label: str, final: dict) -> None:
    decision = final.get("decision", {})
    print(f"[{label}] outcome={final.get('outcome')} "
          f"decision={decision.get('decision')} escalated={decision.get('escalated', False)}")
    if decision.get("reason_one_line"):
        print(f"  reason: {decision['reason_one_line']}")


def _print_schedule(session, visit_date: date, mongo_db) -> None:
    summary = build_final_schedule(session, visit_date, mongo_db)
    print(f"\nFinal pass: released {summary['released']} no-response slot(s), "
          f"promoted {summary['promoted']} from waiting list.")
    print(f"Tomorrow's schedule ({visit_date}):")
    for tech, start, end, cust, appliance, landmark, status in summary["rows"]:
        print(f"  {tech:<15} {start:%H:%M}-{end:%H:%M}  {cust:<16} {appliance:<16} {landmark or '-'}  [{status}]")
    human = list_human_cases(mongo_db)
    if mongo_db is not None:
        print(f"\nHuman cases in Mongo (escalated=true): {len(human)}")
        for doc in human:
            print(f"  visit {doc.get('visit_id')}: {doc.get('reason_one_line')}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Voice agent simulation")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--visit", type=int, help="call one visit interactively")
    group.add_argument("--case", type=int, choices=sorted(CASES), help="run a scripted brief test case (1-8)")
    group.add_argument("--all", action="store_true", help="call all 10 visits interactively (default)")
    args = parser.parse_args()

    settings = get_settings()
    create_tables(settings.postgres_url)
    session_factory = get_session_factory(settings.postgres_url)
    mongo_db = get_database_if_available()
    rag = RagIndex.from_file()
    visit_date = date.today() + timedelta(days=1)
    print(f"LLM mode: {settings.llm_mode} | Mongo: {'connected' if mongo_db is not None else 'unavailable (Postgres only)'}")

    def run(channel, visit_id: int) -> dict:
        graph = build_graph(channel, session_factory, mongo_db, settings, rag)
        session = session_factory()
        try:
            name = _visit_label(session, visit_id)
        finally:
            session.close()
        print(f"\n--- Calling {name} (visit {visit_id}) ---")
        final = invoke_visit(graph, settings, visit_id, name)
        _print_result(name, final)
        return final

    if args.case:
        case = CASES[args.case]
        print(f"Test case {args.case}: {case.description}")
        channel = ScriptedChannel(presses=case.presses, replies=case.replies)
        run(channel, case.visit_id)
    elif args.visit:
        run(CliChannel(), args.visit)
    else:
        session = session_factory()
        try:
            visit_ids = [v.id for v in session.query(Visit)
                         .filter(Visit.visit_date == visit_date, Visit.status == "BOOKED")
                         .order_by(Visit.id).all()]
        finally:
            session.close()
        if not visit_ids:
            print("No BOOKED visits for tomorrow. Run `python -m voice_agent.simulation.seed` first.")
            return
        channel = CliChannel()
        for visit_id in visit_ids:
            run(channel, visit_id)

    session = session_factory()
    try:
        _print_schedule(session, visit_date, mongo_db)
    finally:
        session.close()


if __name__ == "__main__":
    main()
