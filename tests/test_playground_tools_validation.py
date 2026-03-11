import uuid
import unittest

from app.schemas.tool_run import ToolRunRequest
from app.services.playground_tools import validate_tool_request


class TestPlaygroundToolValidation(unittest.TestCase):
    def _request(self, **kwargs) -> ToolRunRequest:
        payload = {
            "session_id": uuid.uuid4(),
            "query": "graph neural network pruning",
            "params": {},
        }
        payload.update(kwargs)
        return ToolRunRequest(**payload)

    def test_source_search_defaults_are_applied(self):
        req = self._request()
        normalized = validate_tool_request("source-search", req)
        self.assertEqual(normalized["limit"], 20)
        self.assertEqual(normalized["sort_by"], "relevance")
        self.assertIsNone(normalized["providers"])

    def test_source_search_limit_is_clamped(self):
        req = self._request(params={"limit": 999, "sort_by": "year"})
        normalized = validate_tool_request("source-search", req)
        self.assertEqual(normalized["limit"], 50)
        self.assertEqual(normalized["sort_by"], "year")

    def test_source_search_rejects_invalid_provider_list(self):
        req = self._request(params={"providers": ["invalid_provider"]})
        with self.assertRaises(ValueError):
            validate_tool_request("source-search", req)

    def test_source_search_rejects_short_query(self):
        req = self._request(query="x")
        with self.assertRaises(ValueError):
            validate_tool_request("source-search", req)

    def test_source_search_rejects_bad_year_range(self):
        req = self._request(year_from=2026, year_to=2020)
        with self.assertRaises(ValueError):
            validate_tool_request("source-search", req)

    def test_unknown_tool_rejected(self):
        req = self._request()
        with self.assertRaises(ValueError):
            validate_tool_request("unknown-tool", req)


if __name__ == "__main__":
    unittest.main()
