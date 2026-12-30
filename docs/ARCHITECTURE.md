# Architecture (simple, assignment-aligned)

Built strictly to the assignment brief.
Status: implemented per the brief (see README).

## Flow
```
CLI simulation (typed keys 1/2/3 + typed Hindi/English replies)
  → LangGraph (state per visit, conditional routing, human handoff node)
      ├─ Calling Agent   Task 1: press 1/2/3, suitable reply, save EVERY outcome
      ├─ Detail Agent    Task 2: problem / landmark / preferred slot → validated JSON
      ├─ RAG             FAQ + price list → answer, or abstain → human
      └─ Decision Agent  Task 3: deterministic scheduler, waiting-list promotion,
                                 one-line reason per choice, escalate unclear/urgent
  → PostgreSQL (customers, visits, technicians, waiting list, call responses, schedule)
  → MongoDB (call transcripts, extracted JSON, agent decision logs)
  → LangSmith traces when enabled (1 success + 1 labelled expected-handling trace)
```
Principle: **the LLM extracts, code decides.** A scheduler + the database
`UNIQUE(technician_id, visit_date, slot_start)` constraint prevent double-booking;
the LLM never assigns slots or invents prices/times.

## Components (one reference block per major component)
- **Config (`voice_agent/config.py`)** — all settings from `.env`; defaults match docker-compose. Mock LLM unless `LLM_MODE=real`.
- **Main (`voice_agent/main.py`)** — CLI entry point: interactive calls, `--visit N`, scripted `--case 1-8`; always runs the final schedule pass.
- **Calling Agent (`agents/calling.py`, Task 1)** — 1/2/3 prompt with a suitable reply each; saves every attempt; reprompts wrong keys twice, then human.
- **Detail Agent (`agents/detail.py`, Task 2)** — collects problem/landmark/slot, one extraction to the Detail JSON schema (Mock rules / Real LangChain), one clarification turn if missing or confidence < 0.6.
- **Decision Agent (`agents/decision.py`, Task 3)** — deterministic scheduler only: skill match → free slot → waiting promotion → templated one-line reason; escalates unclear/urgent/vague cases.
- **Guardrails (`agents/guardrails.py`)** — rule-first scan of every customer text (EN/Hinglish/Hindi): opt-out, burning smell/safety, not-home contradiction, time-window classification.
- **Orchestration (`orchestration/graph.py` + `state.py`)** — LangGraph wiring, per-visit state, conditional routing Calling→Detail→Decision→Human→Persist.
- **RAG (`rag/retriever.py`)** — TF-IDF retrieval over `data/faq.md`; answers only above threshold, otherwise abstains and flags human (total repair cost deliberately unlisted).
- **Postgres storage (`storage/postgres.py`)** — 6 commitment tables; `UNIQUE(technician, date, slot)` prevents double-booking.
- **Mongo storage (`storage/mongo.py`, `mongo_store.py`)** — transcripts, extracted JSON, decision logs incl. `escalated=true` human cases; never blocks the Postgres schedule.
- **Channels (`channels/`)** — `CliChannel` (typed input) and `ScriptedChannel` (queued answers for tests/`--case`); same interface, graph unchanged.
- **Simulation (`simulation/`)** — `seed.py` mock data (3 techs/10 visits/4 waiting) and `test_cases.py` the brief's 8 scripted customers.

## Guardrails (before any LLM)
Burning smell → safety message + urgent human. "Do not call me again" → stop,
`do_not_call=true`, never retry. Vague time ("after lunch, maybe") → store raw
words + low confidence → clarify once → human; never invent an exact time.

## Data
Postgres = commitments (joins, transactions, anti-double-booking constraint).
Mongo = evidence (transcript turn arrays, evolving extracted JSON, decision logs).
Demo artifacts: SQL tomorrow-schedule-by-technician query and Mongo
`agent_decision_logs.find({escalated: true})` — both in README.

## Integration (Task 4, design only — one page in README)
Booking platform stays master for bookings; this service keyed by external
`booking_id`. Inbound campaign/status APIs + telephony webhooks;
outbound `visit.*` webhooks with idempotency keys, retries and a DLQ.
Failures: LLM timeout → retry → rules → human · slot conflict → next slot ·
Mongo down → Postgres already saved · LangSmith down → never blocks the call.

## LLM modes
Mock (default): deterministic, no key, all tests. Real: one free LLM (Gemini
Flash-Lite via LangChain structured output) for demo traces only, with
automatic Mock fallback on any failure. RAG uses local TF-IDF over a tiny
corpus — deterministic, offline, zero quota.
