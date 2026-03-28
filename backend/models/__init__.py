"""Pydantic models for request/response schemas."""

from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


# ── Auth ──────────────────────────────────────────────

class AuthRequest(BaseModel):
    password: str


class AuthResponse(BaseModel):
    token: str
    expires_in: int  # seconds
    team: str


class AdminAuthResponse(BaseModel):
    token: str
    expires_in: int  # seconds


# ── Chat ──────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str  # "user" or "assistant"
    content: str


class ChatRequest(BaseModel):
    query: str
    user_name: str
    session_id: str
    history: list[ChatMessage] = Field(default_factory=list)
    image_data: Optional[str] = None  # base64
    image_type: Optional[str] = None  # mime type


class Source(BaseModel):
    filename: str
    excerpt: str
    score: float


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source] = Field(default_factory=list)
    followups: list[str] = Field(default_factory=list)
    show_sources: bool = True


# ── Files ─────────────────────────────────────────────

class FileInfo(BaseModel):
    filename: str
    size: int  # bytes
    uploaded_at: str
    content_type: str
    index_status: str  # "indexed" | "processing" | "failed"
    chunk_count: int = 0


class FileListResponse(BaseModel):
    files: list[FileInfo]
    total_count: int
    total_size: int  # bytes


class UploadResult(BaseModel):
    filename: str
    status: str  # "success" | "duplicate" | "error"
    message: str = ""
    chunk_count: int = 0


class UploadResponse(BaseModel):
    results: list[UploadResult]
    success_count: int
    error_count: int


class DeleteRequest(BaseModel):
    filenames: list[str]


class DeleteResult(BaseModel):
    filename: str
    status: str  # "success" | "error"
    message: str = ""


class DeleteResponse(BaseModel):
    results: list[DeleteResult]
    success_count: int
    error_count: int


# ── Stats ─────────────────────────────────────────────

class TeamStats(BaseModel):
    total_documents: int = 0
    total_chunks: int = 0
    total_size: int = 0  # bytes
    active_users: int = 0
    total_queries: int = 0


# ── Feedback ──────────────────────────────────────────

class FeedbackRequest(BaseModel):
    session_id: str
    user_name: str
    question: str
    answer_excerpt: str
    rating: str  # "up" | "down"
    comment: Optional[str] = None


class FeedbackResponse(BaseModel):
    success: bool
    message: str = "Thank you for your feedback!"


class FeedbackEntry(BaseModel):
    id: str
    session_id: str
    user_name: str
    question: str
    answer_excerpt: str
    rating: str
    comment: Optional[str] = None
    created_at: str
    team: str


class FeedbackListResponse(BaseModel):
    entries: list[FeedbackEntry]
    total: int


# ── Top Searches ──────────────────────────────────────

class TopSearch(BaseModel):
    query: str
    normalised_query: str
    count: int
    is_trending: bool = False
    is_suppressed: bool = False
    topic: str = "General"
    team: Optional[str] = None  # populated in admin global view


class TopSearchGroup(BaseModel):
    topic: str
    searches: list[TopSearch]


class TopSearchesResponse(BaseModel):
    groups: list[TopSearchGroup]
    total_shown: int
    limit: int


class SuppressQueryRequest(BaseModel):
    normalised_query: str
    suppress: bool


# ── Top Questions ─────────────────────────────────────

class TopQuestion(BaseModel):
    question: str
    count: int
    last_asked: str


class TopQuestionsResponse(BaseModel):
    questions: list[TopQuestion]
    total: int


# ── Admin ─────────────────────────────────────────────

class TeamInfo(BaseModel):
    slug: str
    display_name: str
    enabled: bool
    document_count: int = 0
    total_size: int = 0
    active_users: int = 0
    total_queries: int = 0


class TeamListResponse(BaseModel):
    teams: list[TeamInfo]


class CreateTeamRequest(BaseModel):
    slug: str
    display_name: str
    password: str
    confirm_password: str
    welcome_message: Optional[str] = None
    show_sources: bool = True
    max_results: int = 5
    top_searches_count: int = 5
    enabled: bool = True


class UpdateTeamRequest(BaseModel):
    welcome_message: Optional[str] = None
    show_sources: Optional[bool] = None
    max_results: Optional[int] = None
    top_searches_count: Optional[int] = None
    enabled: Optional[bool] = None


class RenameTeamRequest(BaseModel):
    new_slug: str
    new_display_name: str


class ResetPasswordRequest(BaseModel):
    new_password: str
    confirm_password: str


class TeamConfigUpdate(BaseModel):
    welcome_message: Optional[str] = None
    show_sources: Optional[bool] = None
    max_results: Optional[int] = None
    top_searches_count: Optional[int] = None


class AdminOverview(BaseModel):
    total_teams: int
    total_documents: int
    total_queries: int
    active_users: int
    teams: list[TeamInfo]


class AuditEntry(BaseModel):
    id: str
    action: str
    target_team: str
    detail: str
    performed_at: str
    ip_address: str
    success: bool


class AuditLogResponse(BaseModel):
    entries: list[AuditEntry]
    total: int


class HealthService(BaseModel):
    name: str
    status: str  # "healthy" | "unhealthy" | "degraded"
    latency_ms: float = 0.0
    detail: str = ""


class HealthResponse(BaseModel):
    status: str  # "healthy" | "unhealthy" | "degraded"
    services: list[HealthService]
    timestamp: str


class ReindexResponse(BaseModel):
    total_files: int
    success_count: int
    error_count: int
    errors: list[str] = Field(default_factory=list)


# ── Config ────────────────────────────────────────────

class TeamConfig(BaseModel):
    welcome_message: str
    show_sources: bool
    max_results: int
    top_searches_count: int


class FeaturesResponse(BaseModel):
    team: str
    config: TeamConfig
    supported_file_types: list[str]
    max_file_size_mb: int
    conversation_history_turns: int


# ── Public Teams ──────────────────────────────────────

class PublicTeamInfo(BaseModel):
    slug: str
    display_name: str
    document_count: int = 0


class TeamsListResponse(BaseModel):
    teams: list[PublicTeamInfo]
