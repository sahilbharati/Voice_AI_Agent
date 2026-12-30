"""Shared fixtures: in-memory SQLite (StaticPool so every session sees the
same DB) seeded with mock data, a fake Mongo, Mock settings, and the RAG index.
No Docker, network or API keys needed for any test.
"""
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from voice_agent.config import Settings
from voice_agent.rag.retriever import RagIndex
from voice_agent.simulation.seed import seed_database
from voice_agent.storage.postgres import Base


class FakeCollection:
    def __init__(self):
        self.docs: list[dict] = []

    def insert_one(self, doc):
        self.docs.append(dict(doc))

    def find(self, query=None):
        query = query or {}
        return [d for d in self.docs if all(d.get(k) == v for k, v in query.items())]


class FakeDB:
    def __init__(self):
        self.collections: dict[str, FakeCollection] = {}

    def __getitem__(self, name):
        return self.collections.setdefault(name, FakeCollection())

    def command(self, command, **kwargs):
        return {"ok": 1}


@pytest.fixture()
def session_factory():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False},
                           poolclass=StaticPool)
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine)
    session = factory()
    seed_database(session)
    session.close()
    yield factory
    engine.dispose()


@pytest.fixture()
def mongo():
    return FakeDB()


@pytest.fixture()
def settings():
    return Settings(llm_mode="mock")


@pytest.fixture()
def rag():
    return RagIndex.from_file()
