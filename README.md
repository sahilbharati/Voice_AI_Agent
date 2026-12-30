# Voice AI Agent (Intern Assignment)

Simulates calling 10 customers booked for tomorrow, confirming/cancelling/rescheduling
their appliance-repair visits, collecting details in Hindi/English, and rebuilding a
conflict-free technician schedule (3 technicians, 4 on the waiting list).

**Status:** complete implementation (M1–M8), live Real-mode + LangSmith traces verified
(links below). Architecture: `docs/ARCHITECTURE.md`. Python 3.11+ required.
All data is mock data with fake phone numbers; no real calls are made.

## Setup
```bash
docker compose up -d                      # Postgres 16 + MongoDB 7 (local)
python3 -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                      # defaults already match docker-compose
python -m voice_agent.simulation.seed                        # tables + mock data (10 visits tomorrow, 3 techs, 4 waiting)
pytest -q                                 # 21 tests: DB, RAG, extraction, all 8 brief cases
```
## Run the simulation
```bash
python -m voice_agent.main              # interactive: call all 10 visits (throwaway typing as customer)
python -m voice_agent.main --visit 3    # interactive: one visit
python -m voice_agent.main --case 5     # scripted: run brief test case 5 (+ final schedule pass)
```
Interactive calling: press `1` confirm / `2` cancel / `3` reschedule (Enter = no answer),
then answer the agent's questions in Hindi or English. Mode is Mock by default
(`LLM_MODE=mock` in `.env`) — deterministic, no API key needed.

## How it works
```mermaid
flowchart LR
    CLI[CLI / Scripted customer] --> G[LangGraph state + routing]
    G --> C[Calling Agent: 1/2/3]
    C -->|confirm/reschedule| D[Detail Agent → JSON]
    D --> R[RAG: FAQ/price or abstain]
    R --> Dec[Decision Agent: scheduler]
    C --> Dec
    Dec -->|escalated| H[Human handoff]
    Dec --> PG[(PostgreSQL)]
    H --> PG & MG[(MongoDB)]
    Dec --> MG
```
- **Calling Agent (Task 1):** asks *"Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule"* with a suitable reply per choice; *every* attempt saved to
  `call_responses` — including no-answers and wrong keys (reprompt ×2, then human).
- **Detail Agent (Task 2):** asks appliance problem, landmark, preferred slot;
  accumulates replies (guardrail-scanned per turn), then one extraction into
  `{appliance, problem, landmark, preferred_slot_raw, time_window, urgency, confidence}`
  (Pydantic). Mock = rule parser; Real = LangChain/Gemini structured output with
  Mock fallback. One clarification turn if fields are missing or confidence < 0.6.
- **Decision Agent (Task 3):** deterministic rules only — skill match → free slot →
  waiting-list promotion (urgency → skill → FIFO) in the final pass → **one-line
  reason for every outcome** logged in Mongo. Slot full → next available offered.
  Unclear/urgent/unsafe → human handoff. The LLM never assigns slots.
- **Guardrails first:** burning smell → safety script + urgent human; "do not call
  me again" → opt-out forever; vague time → clarifies once, then human (no invented times).
- **RAG:** `data/faq.md` (visit fee ₹299, services, warranty…) via local TF-IDF
  retrieval. No confident match — or any total-repair-cost question, which is
  deliberately unlisted — → *"I don't have that information…"* + human flag.
- **LangSmith traces (Real mode, shared):**
  - Successful trace — Case 5 (slot full → next available, `CONFIRMED`):
    https://smith.langchain.com/public/0029f97b-aded-4c3d-82a3-f38eaf0329e5/r/01a2c232-5c5c-704f-8908-eab949daae86
  - Failed/expected-handling trace — Case 7 (unknown cost → RAG abstains → `NEEDS_HUMAN`):
    https://smith.langchain.com/public/855f1336-ee37-401f-a372-5b6033642f54/r/01a2c234-66c9-7738-adf2-8f9d409c2778

## Why two databases?
- **PostgreSQL — commitments:** customers, visits, technicians, waiting list, call
  responses, final schedule. Needs joins, transactions, and the constraint
  `UNIQUE(technician_id, visit_date, slot_start)` that makes double-booking impossible.
- **MongoDB — evidence:** call transcripts (turn arrays), extracted JSON, decision
  logs. Nested evolving documents; if Mongo is down, the Postgres schedule is still correct.

Postgres schema: `technicians(id, name, skills, is_active)` ·
`customers(id, name, phone, language_pref, do_not_call)` ·
`visits(id, customer_id, appliance_type, problem_summary, landmark, preferred_slot_raw, time_window, visit_date, status)` ·
`waiting_list(id, customer_id, appliance_type, problem_summary, preferred_slot_raw, priority, status)` ·
`call_responses(id, visit_id, attempt_no, raw_key, outcome, started_at, ended_at)` ·
`schedule_assignments(id, visit_id UNIQUE, technician_id, visit_date, slot_start, slot_end, status)` +
`UNIQUE(technician_id, visit_date, slot_start)`.

**Demo SQL — tomorrow's schedule by technician:**
```sql
SELECT t.name AS technician, s.slot_start, s.slot_end, c.name AS customer,
       v.appliance_type, v.landmark, s.status
FROM schedule_assignments s
JOIN technicians t ON t.id = s.technician_id
JOIN visits v      ON v.id = s.visit_id
JOIN customers c   ON c.id = v.customer_id
WHERE s.visit_date = CURRENT_DATE + 1
ORDER BY t.name, s.slot_start;
```
**Demo Mongo:** one saved `call_transcripts` document looks like:
```json
{"visit_id": 1, "call_id": "visit-1-run",
 "turns": [{"speaker": "agent", "text": "Press 1 to confirm...", "language": "en", "ts": "..."},
           {"speaker": "customer", "text": "1", "language": "en", "ts": "..."}],
 "final_outcome": "CONFIRMED"}
```
and `db.agent_decision_logs.find({ escalated: true })` lists every human case.

## Integration design (Task 4 — design only, no code)
Existing booking platform stays the master for bookings/customers; this service
stores its own tables keyed by external `booking_id` (never two masters per slot).
Inbound: `POST /campaigns` (start a confirmation run), `GET /visits/{id}/status`,
technician-availability sync; Twilio/Exotel webhooks (call status, DTMF,
speech transcript) feed the same graph nodes.
Outbound webhooks: `visit.confirmed / .cancelled / .rescheduled / .needs_human /
call.completed`, each with `event_id` idempotency key, HMAC signature,
exponential-backoff retries and a dead-letter queue. Failure handling: LLM
timeout → retry → rule fallback → human · slot conflict → rollback → next slot ·
Mongo down → Postgres already saved, transcript queued · webhook 5xx → retry/DLQ ·
LangSmith down → non-blocking. Privacy: masked phones in logs, opt-out honoured
before every campaign, secrets only in `.env`.

## The 8 test cases (run any with `--case N`; all covered by pytest)
| # | Behaviour | System does |
|---|---|---|
| 1 | Presses 7 | Reprompts, saves every wrong key, escalates `INVALID_KEY` → human |
| 2 | No answer | Retries, holds slot; final pass releases it, waiting list promoted |
| 3 | "Actually, I will not be home" | Asks cancel-or-new-time → cancels, frees slot |
| 4 | "Sometime after lunch, maybe" | window=afternoon, low confidence → clarify → human (no invented time) |
| 5 | Slot already full | Books next available skill-matched slot, reason logged |
| 6 | Burning smell | Safety script (switch off/unplug) → urgent human |
| 7 | "How much will the repair cost?" | RAG abstains (unlisted) + human; no invented price |
| 8 | "Do not call me again" | Opt-out: `do_not_call=true`, slot freed, never called again |

Fine-tuning samples: `data/extracted_examples.jsonl` — 10 Hindi/English replies →
the Detail JSON schema above (also extraction test fixtures).

## Layout
```
voice_agent/
  config.py            settings from .env
  main.py              CLI: interactive calls, --visit, scripted --case 1-8
  agents/              calling · detail (extraction) · decision (scheduler) · guardrails
  orchestration/       state · graph (LangGraph wiring + routing)
  rag/                 retriever (TF-IDF over data/faq.md, abstention)
  storage/             postgres (6 tables) · mongo · mongo_store (transcripts/decisions)
  channels/            cli (typed) · simulated (scripted)
  simulation/          seed (3/10/4 mock data) · test_cases (brief scripts)
data/    faq.md · extracted_examples.jsonl (10 samples)
docs/    ARCHITECTURE.md
tests/   unit/ (RAG, extraction, JSONL) · integration/ (DB seed, end-to-end 8 cases)
```
