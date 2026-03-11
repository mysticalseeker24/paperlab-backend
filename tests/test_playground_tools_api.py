import uuid
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routers.playground import router as playground_router
from app.db.session import get_db_session


class TestPlaygroundToolsApi(unittest.TestCase):
    def setUp(self) -> None:
        self.app = FastAPI()
        self.app.include_router(playground_router)

        async def _fake_db_session():
            yield object()

        self.app.dependency_overrides[get_db_session] = _fake_db_session
        self.client = TestClient(self.app)
        self.session_id = str(uuid.uuid4())

    def tearDown(self) -> None:
        self.app.dependency_overrides.clear()

    def test_list_tools_returns_payload(self):
        expected = [{"id": "source-search", "label": "Source Search"}]
        with patch("app.api.routers.playground.list_available_tools", return_value=expected):
            response = self.client.get("/api/playground/tools")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"tools": expected})

    def test_run_tool_validation_error_returns_400(self):
        payload = {
            "session_id": self.session_id,
            "query": "x",
            "params": {},
        }
        with patch(
            "app.api.routers.playground.execute_tool_run",
            new=AsyncMock(side_effect=ValueError("source-search requires query with at least 2 characters")),
        ):
            response = self.client.post("/api/playground/tools/source-search", json=payload)

        self.assertEqual(response.status_code, 400)
        self.assertIn("at least 2 characters", response.json().get("detail", ""))

    def test_run_tool_maps_result_payload_to_result(self):
        payload = {
            "session_id": self.session_id,
            "query": "graph retrieval",
            "params": {"limit": 5},
        }

        mock_run = SimpleNamespace(
            id=uuid.uuid4(),
            session_id=uuid.UUID(self.session_id),
            tool_id="source-search",
            status="completed",
            result_payload={"total": 1, "results": []},
            error_message=None,
            model_used="internal-playground-tools",
            tokens_used=0,
            cost_usd=0.0,
            duration_ms=12,
            created_at="2026-03-11T00:00:00Z",
            completed_at="2026-03-11T00:00:01Z",
        )

        with patch("app.api.routers.playground.execute_tool_run", new=AsyncMock(return_value=mock_run)):
            response = self.client.post("/api/playground/tools/source-search", json=payload)

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["tool_id"], "source-search")
        self.assertEqual(body["result"], {"total": 1, "results": []})

    def test_list_runs_returns_404_when_session_missing(self):
        with patch("app.api.routers.playground.get_session", new=AsyncMock(return_value=None)):
            response = self.client.get(f"/api/playground/tools/runs/{self.session_id}")

        self.assertEqual(response.status_code, 404)
        self.assertIn("Playground session not found", response.json().get("detail", ""))

    def test_get_run_returns_404_when_missing(self):
        with patch("app.api.routers.playground.get_session", new=AsyncMock(return_value=object())), patch(
            "app.api.routers.playground.get_tool_run", new=AsyncMock(return_value=None)
        ):
            run_id = str(uuid.uuid4())
            response = self.client.get(f"/api/playground/tools/runs/{self.session_id}/{run_id}")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json().get("detail"), "Tool run not found")


if __name__ == "__main__":
    unittest.main()
