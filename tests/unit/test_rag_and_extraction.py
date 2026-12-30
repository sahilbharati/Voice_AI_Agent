"""RAG answers/abstention, Mock extraction (Hindi/English), and the JSONL samples."""
import json
from pathlib import Path

from voice_agent.agents.detail import DetailExtraction, mock_extract

DATA = Path(__file__).resolve().parents[2] / "data"


def test_rag_answers_known_visit_charge(rag):
    answer, score = rag.answer_question("What is the visit charge?")
    assert answer and "299" in answer and score > 0.2


def test_rag_answers_hinglish_visit_charge(rag):
    answer, _ = rag.answer_question("Visit ka charge kitna hai?")
    assert answer and "299" in answer


def test_rag_answers_warranty(rag):
    answer, _ = rag.answer_question("Do we get any warranty after the repair?")
    assert answer and "90" in answer


def test_rag_abstains_on_total_repair_cost(rag):
    answer, score = rag.answer_question("How much will the repair cost?")
    assert answer is None and score == 0.0


def test_rag_abstains_on_unknown_topic(rag):
    answer, _ = rag.answer_question("Do you also repair bicycles and cars?")
    assert answer is None


def test_mock_extraction_english():
    ex = mock_extract({"problem": "My fridge is not cooling at all",
                       "landmark": "opposite the railway station",
                       "slot": "tomorrow morning"})
    assert ex.appliance == "refrigerator"
    assert ex.time_window == "morning"
    assert ex.confidence > 0.8


def test_mock_extraction_hindi():
    ex = mock_extract({"problem": "Meri washing machine paani nahi nikaal rahi hai",
                       "landmark": "City Mall ke paas",
                       "slot": "kal subah"})
    assert ex.appliance == "washing_machine"
    assert ex.time_window == "morning"
    assert ex.confidence > 0.8


def test_mock_extraction_vague_time_is_low_confidence():
    ex = mock_extract({"problem": "Washing machine is not draining",
                       "landmark": "Near FC Road chowk",
                       "slot": "Come sometime after lunch, maybe"})
    assert ex.time_window == "afternoon"
    assert ex.confidence < 0.6


def test_jsonl_samples():
    lines = (DATA / "extracted_examples.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 10  # brief: exactly 10 samples
    hindi_markers = ("kal", "subah", "dopahar", "shaam", "nahi", "meri", "hai", "ke paas", "kabhi")
    hindi_count = 0
    for line in lines:
        ex = json.loads(line)
        assert set(ex) == {"input", "output"}
        DetailExtraction(**ex["output"])  # outputs must match the Detail schema exactly
        if any(w in ex["input"].lower() for w in hindi_markers):
            hindi_count += 1
    assert hindi_count >= 4  # mixed Hindi/Hinglish + English, per brief
