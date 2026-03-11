"""Playground-oriented API schema package for staged backend integration."""

from app.schemas.chat import ChatMessageResponse, ChatSendRequest, ChatStreamEvent, CitationSpan
from app.schemas.readiness import (
    HandoffRequest,
    HandoffResponse,
    ReadinessCheckResponse,
    ReadinessOverview,
    ReadinessUpdateRequest,
)
from app.schemas.session import (
    HypothesisItem,
    IdeaRefineRequest,
    IdeaRefineResponse,
    ProgressResponse,
    SessionCreate,
    SessionResponse,
    SessionUpdate,
    StageUpdate,
)
from app.schemas.source import PaperSearchResult, SearchResponse, SourceAddRequest, SourceResponse, SourceSearchRequest
from app.schemas.tool_run import ToolRunRequest, ToolRunResponse

__all__ = [
    "ChatMessageResponse",
    "ChatSendRequest",
    "ChatStreamEvent",
    "CitationSpan",
    "HandoffRequest",
    "HandoffResponse",
    "HypothesisItem",
    "IdeaRefineRequest",
    "IdeaRefineResponse",
    "PaperSearchResult",
    "ProgressResponse",
    "ReadinessCheckResponse",
    "ReadinessOverview",
    "ReadinessUpdateRequest",
    "SearchResponse",
    "SessionCreate",
    "SessionResponse",
    "SessionUpdate",
    "SourceAddRequest",
    "SourceResponse",
    "SourceSearchRequest",
    "StageUpdate",
    "ToolRunRequest",
    "ToolRunResponse",
]
