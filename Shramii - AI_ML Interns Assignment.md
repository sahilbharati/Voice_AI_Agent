

# AI/ML Intern Assignment: Voice AI Agent 

Build a small AI agent system that calls a customer, confirms a repair visit, collects details and decides the next step. Time: 2 days. 

## Scenario 

A home appliance repair service has 10 visits booked for tomorrow. It wants to confirm each one by phone, so technicians do not reach locked or unready homes. It has 3 technicians and a waiting list of 4 customers. Use mock data only. 

## Tasks 

1. **Calling agent.** Call the customer and say: “Press 1 to confirm tomorrow’s visit, 2 to cancel, 3 to reschedule.” Reply to each choice with a suitable message. Save every response, including no answer and wrong key. 

2. **Detail agent.** Follow up with customers who confirm or reschedule. Ask for the appliance problem, address landmark and preferred time slot. Accept free text or speech, in Hindi or English, and convert it to structured JSON. 

3. **Decision agent.** Build tomorrow’s technician schedule. Fill freed slots from the waiting list, send unclear or urgent cases to a human and give a one-line reason for each choice. 

4. **Integration design (no code).** On one page, show how this would plug into an existing booking platform: APIs, webhooks, database tables and failure handling. 

## Required tools 

- **LangGraph:** connect the three agents as a graph with state, conditional routing and a human handoff. 

- **LangChain:** use it for model calls, prompts and structured output. 

- **RAG:** answer customer questions from a short FAQ and price list that you write. If the answer is not there, say so and pass it to a human. 

- **LangSmith:** trace your runs and share one successful and one failed trace. 

With only 2 days, a text simulation is enough and the integration design can be one diagram with short notes. 

1 / 3 

## Database use 



|Database|Store in it|Show in your demo|
|---|---|---|
|PostgreSQL|Customers, visits, technicians, waiting<br>list, call responses, final schedule|Table schema and one SQL query<br>listing tomorrow’s schedule by<br>technician|
|MongoDB|Call transcripts, extracted JSON,<br>agent decision logs|One saved document and one query<br>finding cases sent to a human|



In the README, explain why each kind of data belongs in that database. Make sure the same technician slot cannot be booked twice. 

A telephony trial account (such as Twilio or Exotel) is welcome, but a text or voice simulation is acceptable. Call only your own phone or numbers whose owners have agreed. 

## Test cases 

Show what your system does in each case. 

|Case|Customer behaviour|
|---|---|
|1|Presses 7|
|2|Does not answer|
|3|Presses 1, then says “Actually, I will not be home”|
|4|Says “Come sometime after lunch, maybe”|
|5|Asks for a slot that is already full|
|6|Reports a burning smell from the appliance|
|7|Asks “How much will the repair cost?”, which the agent does not know|
|8|Says “Do not call me again”|



### Fine-tuning data 

No model training is required. Include 10 sample training examples in JSONL that turn Hindi or English replies into your JSON format. 

2 / 3 

## What to submit 



- Code repository with a README and setup steps 

- A 3 minute demo video and two LangSmith traces 

- A flow diagram and the integration design page 

- Results for the 8 test cases and the JSONL samples 

AI coding tools are allowed. You must be able to explain every part in a 20-minute review. 

## Evaluation 

|Area|Marks|
|---|---|
|Logic and handling of the test cases|30|
|Working agent flow|25|
|Use of LangGraph, RAG and databases|20|
|Integration design|15|
|Code clarity and documentation|10|
|**Total**|**100**|



3 / 3 

