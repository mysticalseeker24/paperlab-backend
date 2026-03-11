import asyncio
import os
import tempfile
import unittest
import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.api.routers.playground import router as playground_router
from app.db.base import Base
from app.db.models import PlaygroundChunk, PlaygroundSession, PlaygroundSource
from app.db.session import get_db_session


class TestPlaygroundToolsDbIntegration(unittest.TestCase):
    def setUp(self) -> None:
        fd, db_path = tempfile.mkstemp(prefix="paperlab_playground_test_", suffix=".db")
        os.close(fd)
        self.db_path = db_path
        self.db_url = f"sqlite+aiosqlite:///{db_path}"

        self.engine = create_async_engine(self.db_url, future=True, echo=False)
        self.session_maker = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
        asyncio.run(self._create_schema())

        self.app = FastAPI()
        self.app.include_router(playground_router)

        async def _override_db():
            async with self.session_maker() as session:
                yield session

        self.app.dependency_overrides[get_db_session] = _override_db
        self.client = TestClient(self.app)

    def tearDown(self) -> None:
        self.client.close()
        self.app.dependency_overrides.clear()
        asyncio.run(self.engine.dispose())
        if os.path.exists(self.db_path):
            os.remove(self.db_path)

    async def _create_schema(self) -> None:
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def _seed_session_data(self, session_id: str) -> None:
        source_id = str(uuid.uuid4())
        async with self.session_maker() as db:
            db.add(
                PlaygroundSession(
                    id=session_id,
                    user_id="default-user",
                    title="Integration Session",
                    stage="sources",
                )
            )
            db.add(
                PlaygroundSource(
                    id=source_id,
                    session_id=session_id,
                    external_id="seed-1",
                    provider="openalex",
                    title="Seed Paper",
                    authors=["A. Researcher"],
                    citations_count=5,
                )
            )
            db.add(
                PlaygroundChunk(
                    id=str(uuid.uuid4()),
                    source_id=source_id,
                    session_id=session_id,
                    chunk_index=0,
                    content="Seed chunk content",
                    token_count=3,
                )
            )
            await db.commit()

    def test_source_stats_tool_persists_run_and_returns_counts(self):
        session_id = str(uuid.uuid4())
        asyncio.run(self._seed_session_data(session_id))

        run_response = self.client.post(
            "/api/playground/tools/source-stats",
            json={
                "session_id": session_id,
                "query": "",
                "params": {},
            },
        )

        self.assertEqual(run_response.status_code, 200)
        run_body = run_response.json()
        self.assertEqual(run_body["status"], "completed")
        self.assertEqual(run_body["result"]["source_count"], 1)
        self.assertEqual(run_body["result"]["chunk_count"], 1)

        run_id = run_body["id"]
        fetch_run = self.client.get(f"/api/playground/tools/runs/{session_id}/{run_id}")
        self.assertEqual(fetch_run.status_code, 200)
        self.assertEqual(fetch_run.json()["tool_id"], "source-stats")

        list_runs = self.client.get(f"/api/playground/tools/runs/{session_id}")
        self.assertEqual(list_runs.status_code, 200)
        self.assertGreaterEqual(len(list_runs.json()), 1)


if __name__ == "__main__":
    unittest.main()
