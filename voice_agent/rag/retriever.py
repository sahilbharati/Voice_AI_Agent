"""RAG over our own FAQ + price list (data/faq.md).

Tiny corpus (a handful of chunks), so local TF-IDF cosine retrieval is used:
deterministic, offline, zero quota, millisecond queries.

Abstention is a feature: if nothing matches well enough — or the customer
asks for a total repair cost, which by design is not listed because it
depends on the appliance/part — we say we don't know and flag a human.
"""
from dataclasses import dataclass
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

REPAIR_COST_PATTERNS = [
    "repair cost", "total cost", "how much will the repair",
    "how much will it cost", "kitna kharcha", "kitna lagega",
    "exact cost", "final cost", "repair kitne",
]
SIMILARITY_THRESHOLD = 0.20
DEFAULT_FAQ_PATH = Path(__file__).resolve().parents[2] / "data" / "faq.md"


@dataclass
class Chunk:
    title: str
    text: str


def load_chunks(path: Path = DEFAULT_FAQ_PATH) -> list[Chunk]:
    chunks: list[Chunk] = []
    title, body = None, []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            if title:
                chunks.append(Chunk(title, " ".join(body).strip()))
            title, body = line[3:].strip(), []
        elif title is not None and line.strip():
            body.append(line.strip())
    if title:
        chunks.append(Chunk(title, " ".join(body).strip()))
    return chunks


class RagIndex:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.vectorizer = TfidfVectorizer(ngram_range=(1, 2), lowercase=True)
        self.matrix = self.vectorizer.fit_transform([f"{c.title}. {c.text}" for c in chunks])

    @classmethod
    def from_file(cls, path: Path = DEFAULT_FAQ_PATH) -> "RagIndex":
        return cls(load_chunks(path))

    def answer_question(self, question: str) -> tuple[str | None, float]:
        """Return (answer, score). Answer is None when we must abstain."""
        q = (question or "").lower()
        if any(p in q for p in REPAIR_COST_PATTERNS):
            return None, 0.0  # total repair cost is deliberately not listed
        scores = cosine_similarity(self.vectorizer.transform([question]), self.matrix)[0]
        best = int(scores.argmax())
        score = float(scores[best])
        if score < SIMILARITY_THRESHOLD:
            return None, score
        return self.chunks[best].text, score
