"""File management, stats, feedback, and config routes."""

from __future__ import annotations

import os
import uuid
from datetime import datetime, timezone

import structlog
from fastapi import APIRouter, Header, Request, UploadFile, File
from typing import Optional

from backend.config import loader
from backend.exceptions import (
    AnalyticsException,
    AppException,
    DuplicateFileException,
    ExtractionException,
    FileTooLargeException,
    OpenAIServiceException,
    SearchServiceException,
    StorageServiceException,
    UnsupportedFileTypeException,
)
from backend.models import (
    ChatResponse,
    DeleteRequest,
    DeleteResponse,
    DeleteResult,
    FeaturesResponse,
    FeedbackListResponse,
    FeedbackRequest,
    FeedbackResponse,
    FileInfo,
    FileListResponse,
    SuppressQueryRequest,
    TeamConfig,
    TeamConfigUpdate,
    TeamStats,
    TopQuestionsResponse,
    TopSearchesResponse,
    UploadResponse,
    UploadResult,
)
from backend.services.analytics_service import AnalyticsService
from backend.services.document_service import DocumentService
from backend.services.embedding_service import EmbeddingService
from backend.services.indexing_service import IndexingService
from backend.services.storage_service import StorageService
from backend.services.vision_service import VisionService

logger = structlog.get_logger(__name__)
router = APIRouter()

# Services injected at startup
_storage: StorageService = None
_indexing: IndexingService = None
_embedding: EmbeddingService = None
_documents: DocumentService = None
_vision: VisionService = None
_analytics: AnalyticsService = None


def init_services(storage: StorageService, indexing: IndexingService,
                  embedding: EmbeddingService, documents: DocumentService,
                  vision: VisionService, analytics: AnalyticsService):
    global _storage, _indexing, _embedding, _documents, _vision, _analytics
    _storage = storage
    _indexing = indexing
    _embedding = embedding
    _documents = documents
    _vision = vision
    _analytics = analytics


def _require_jwt(authorization: Optional[str], team: str) -> dict:
    """Extract and verify JWT, check team scope."""
    token = loader.extract_bearer_token(authorization)
    claims = loader.verify_jwt(token)
    loader.team_scope_check(claims.get("team", ""), team)
    return claims


@router.post("/{team}/upload")
async def upload_files(
    team: str,
    files: list[UploadFile] = File(...),
    authorization: Optional[str] = Header(None),
):
    """Upload files with per-file error handling."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        config = loader.get_config()
        max_size = config["features"]["max_file_size_mb"] * 1024 * 1024
        supported = set(config["supported_file_types"])
        chunk_size = config["features"]["chunk_size"]
        chunk_overlap = config["features"]["chunk_overlap"]

        results = []
        for file in files:
            filename = file.filename or "unknown"
            try:
                # Check file type
                ext = os.path.splitext(filename)[1].lower()
                if ext not in supported:
                    raise UnsupportedFileTypeException(filename, ext)

                # Read file
                file_bytes = await file.read()

                # Check file size
                if len(file_bytes) > max_size:
                    raise FileTooLargeException(
                        filename, config["features"]["max_file_size_mb"])

                # Check duplicate
                if _storage.blob_exists(team, filename):
                    raise DuplicateFileException(filename)

                # Extract text
                if _documents.is_image_file(ext):
                    mime_map = {
                        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                        ".png": "image/png", ".gif": "image/gif",
                        ".bmp": "image/bmp", ".tiff": "image/tiff",
                        ".svg": "image/svg+xml",
                    }
                    mime = mime_map.get(ext, "image/png")
                    text = _vision.describe_image(file_bytes, filename, mime)
                elif _documents.is_text_file(ext):
                    text = _documents.extract_text(file_bytes, filename, ext)
                else:
                    text = ""

                # Save blob
                metadata = {
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                    "content_type": file.content_type or "application/octet-stream",
                    "index_status": "processing",
                    "chunk_count": "0",
                    "original_filename": filename,
                }
                _storage.save_blob(team, filename, file_bytes, metadata)

                # Chunk and index
                chunk_count = 0
                if text and text.strip():
                    chunks = _documents.chunk_text(text, chunk_size, chunk_overlap)
                    if chunks:
                        embeddings = _embedding.embed_chunks(
                            [c[:8000] for c in chunks])
                        docs = []
                        for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                            docs.append({
                                "id": f"{team}-{filename}-{i}",
                                "content": chunk,
                                "source": filename,
                                "chunk_index": i,
                                "team": team,
                                "embedding": emb,
                            })
                        _indexing.upsert_chunks(team, docs)
                        chunk_count = len(chunks)

                # Update metadata to indexed
                try:
                    _storage.update_blob_metadata(team, filename, {
                        **metadata,
                        "index_status": "indexed",
                        "chunk_count": str(chunk_count),
                    })
                except Exception:
                    pass

                results.append(UploadResult(
                    filename=filename, status="success",
                    message="File uploaded and indexed successfully.",
                    chunk_count=chunk_count))

            except DuplicateFileException as e:
                results.append(UploadResult(
                    filename=filename, status="duplicate",
                    message=e.message))
            except UnsupportedFileTypeException as e:
                results.append(UploadResult(
                    filename=filename, status="error", message=e.message))
            except FileTooLargeException as e:
                results.append(UploadResult(
                    filename=filename, status="error", message=e.message))
            except ExtractionException as e:
                # Still save original file
                try:
                    _storage.save_blob(team, filename, file_bytes, {
                        "uploaded_at": datetime.now(timezone.utc).isoformat(),
                        "content_type": file.content_type or "application/octet-stream",
                        "index_status": "failed",
                        "chunk_count": "0",
                    })
                except Exception:
                    pass
                results.append(UploadResult(
                    filename=filename, status="error", message=e.message))
            except StorageServiceException as e:
                results.append(UploadResult(
                    filename=filename, status="error",
                    message="Could not save this file. Please try again."))
            except SearchServiceException as e:
                results.append(UploadResult(
                    filename=filename, status="error",
                    message="File was saved but could not be indexed. "
                            "Please try re-uploading."))
            except OpenAIServiceException as e:
                results.append(UploadResult(
                    filename=filename, status="error",
                    message="File could not be processed by the AI service "
                            "right now. Please try again in a moment."))
            except Exception as e:
                logger.error("file_upload_unexpected", filename=filename,
                             team=team, error=str(e), exc_info=True)
                results.append(UploadResult(
                    filename=filename, status="error",
                    message="An unexpected error occurred with this file. "
                            "Please try again."))

        success_count = sum(1 for r in results if r.status == "success")
        error_count = len(results) - success_count
        return UploadResponse(
            results=results,
            success_count=success_count,
            error_count=error_count)

    except AppException:
        raise
    except Exception as e:
        logger.error("upload_unexpected", team=team, error=str(e),
                     exc_info=True)
        raise AppException(
            message="Something went wrong while processing your request. "
                    "Please try again.",
            status_code=500)


@router.get("/{team}/files")
async def list_files(team: str, authorization: Optional[str] = Header(None)):
    """List all files for a team."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        blobs = _storage.list_blobs(team)
        files = []
        total_size = 0
        for b in blobs:
            meta = b.get("metadata", {})
            size = b.get("size", 0)
            total_size += size
            files.append(FileInfo(
                filename=b["filename"],
                size=size,
                uploaded_at=meta.get("uploaded_at", ""),
                content_type=meta.get("content_type", "application/octet-stream"),
                index_status=meta.get("index_status", "unknown"),
                chunk_count=int(meta.get("chunk_count", "0")),
            ))
        return FileListResponse(
            files=files,
            total_count=len(files),
            total_size=total_size)
    except AppException:
        raise
    except Exception as e:
        logger.error("list_files_unexpected", team=team, error=str(e),
                     exc_info=True)
        raise AppException(
            message="Something went wrong while loading files. Please try again.",
            status_code=500)


@router.delete("/{team}/delete")
async def delete_files(team: str, body: DeleteRequest,
                       authorization: Optional[str] = Header(None)):
    """Delete files for a team."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        results = []
        for filename in body.filenames:
            try:
                # Delete from search index
                try:
                    _indexing.delete_by_source(team, filename)
                except Exception as e:
                    logger.warning("delete_index_failed", team=team,
                                   filename=filename, error=str(e))
                # Delete blob
                _storage.delete_blob(team, filename)
                results.append(DeleteResult(
                    filename=filename, status="success",
                    message="File deleted successfully."))
            except Exception as e:
                logger.error("delete_file_failed", team=team,
                             filename=filename, error=str(e))
                results.append(DeleteResult(
                    filename=filename, status="error",
                    message="Could not delete this file. Please try again."))
        success_count = sum(1 for r in results if r.status == "success")
        return DeleteResponse(
            results=results,
            success_count=success_count,
            error_count=len(results) - success_count)
    except AppException:
        raise
    except Exception as e:
        logger.error("delete_unexpected", team=team, error=str(e),
                     exc_info=True)
        raise AppException(
            message="Something went wrong. Please try again.",
            status_code=500)


@router.get("/{team}/stats")
async def get_stats(team: str):
    """Get team statistics — open endpoint."""
    try:
        loader.validate_team(team)
        stats = _analytics.get_team_stats(team)
        return stats
    except AppException:
        raise
    except Exception as e:
        logger.error("stats_unexpected", team=team, error=str(e))
        return TeamStats()


@router.post("/{team}/feedback")
async def submit_feedback(team: str, body: FeedbackRequest):
    """Submit feedback for a chat response — open endpoint."""
    try:
        loader.validate_team(team)
        _analytics.record_feedback(
            team=team,
            session_id=body.session_id,
            user_name=body.user_name,
            question=body.question[:500],
            answer_excerpt=body.answer_excerpt[:500],
            rating=body.rating,
            comment=(body.comment or "")[:500],
        )
        # Update suppression check
        try:
            from backend.services.analytics_service import AnalyticsService
            normalised = _analytics.normalise_query(body.question)
            _analytics.update_suppression(team, normalised)
        except Exception as e:
            logger.warning("suppression_update_failed", team=team,
                           error=str(e))
        return FeedbackResponse(success=True)
    except AppException:
        raise
    except Exception as e:
        logger.error("feedback_unexpected", team=team, error=str(e))
        return FeedbackResponse(success=True,
                                message="Thank you for your feedback!")


@router.get("/{team}/top-searches")
async def get_top_searches(team: str):
    """Get top searches for welcome page — always returns 200."""
    try:
        loader.validate_team(team)
        config = loader.get_config()
        limit = config["features"]["default_top_searches_count"]
        team_limit = loader.get_team_secret(team, "top-searches-count")
        if team_limit:
            try:
                limit = int(team_limit)
            except ValueError:
                pass
        groups = _analytics.get_top_searches(team, limit)
        total = sum(len(g.searches) for g in groups)
        return TopSearchesResponse(groups=groups, total_shown=total, limit=limit)
    except Exception as e:
        logger.error("top_searches_fetch_failed", team=team, error=str(e))
        return TopSearchesResponse(groups=[], total_shown=0, limit=5)


@router.get("/{team}/top-questions")
async def get_top_questions(team: str,
                            days: int = 7, limit: int = 20,
                            authorization: Optional[str] = Header(None)):
    """Get top questions — JWT required."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        questions = _analytics.get_top_questions(team, days, limit)
        return TopQuestionsResponse(questions=questions, total=len(questions))
    except AppException:
        raise
    except Exception as e:
        logger.error("top_questions_unexpected", team=team, error=str(e))
        return TopQuestionsResponse(questions=[], total=0)


@router.post("/{team}/suppress-query")
async def suppress_query(team: str, body: SuppressQueryRequest,
                         authorization: Optional[str] = Header(None)):
    """Suppress/unsuppress a query — JWT required."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        _analytics.suppress_query(team, body.normalised_query, body.suppress)
        return {"success": True}
    except AppException:
        raise
    except Exception as e:
        logger.error("suppress_unexpected", team=team, error=str(e))
        raise AppException(message="Could not update. Try again.",
                           status_code=500)


@router.patch("/{team}/config")
async def update_config(team: str, body: TeamConfigUpdate,
                        authorization: Optional[str] = Header(None)):
    """Update team config — JWT required."""
    try:
        loader.validate_team(team)
        _require_jwt(authorization, team)
        if body.welcome_message is not None:
            loader.set_secret(f"{team}-welcome-message", body.welcome_message)
        if body.show_sources is not None:
            loader.set_secret(f"{team}-show-sources",
                              str(body.show_sources).lower())
        if body.max_results is not None:
            loader.set_secret(f"{team}-max-results", str(body.max_results))
        if body.top_searches_count is not None:
            loader.set_secret(f"{team}-top-searches-count",
                              str(body.top_searches_count))
        return {"success": True, "message": "Configuration updated."}
    except AppException:
        raise
    except Exception as e:
        logger.error("config_update_unexpected", team=team, error=str(e))
        raise AppException(message="Could not update configuration.",
                           status_code=500)


@router.get("/config/features/{team}")
async def get_features(team: str):
    """Get team features config — open endpoint."""
    try:
        loader.validate_team(team)
        config = loader.get_config()

        welcome = loader.get_team_secret(team, "welcome-message") or \
            config["features"]["default_welcome_message"]
        show_sources_str = loader.get_team_secret(team, "show-sources")
        show_sources = show_sources_str != "false" if show_sources_str else True
        max_results_str = loader.get_team_secret(team, "max-results")
        max_results = int(max_results_str) if max_results_str else \
            config["features"]["default_max_results"]
        top_searches_str = loader.get_team_secret(team, "top-searches-count")
        top_searches_count = int(top_searches_str) if top_searches_str else \
            config["features"]["default_top_searches_count"]

        return FeaturesResponse(
            team=team,
            config=TeamConfig(
                welcome_message=welcome,
                show_sources=show_sources,
                max_results=max_results,
                top_searches_count=top_searches_count,
            ),
            supported_file_types=config["supported_file_types"],
            max_file_size_mb=config["features"]["max_file_size_mb"],
            conversation_history_turns=config["features"]["conversation_history_turns"],
        )
    except AppException:
        raise
    except Exception as e:
        logger.error("features_unexpected", team=team, error=str(e))
        config = loader.get_config()
        return FeaturesResponse(
            team=team,
            config=TeamConfig(
                welcome_message=config["features"]["default_welcome_message"],
                show_sources=True,
                max_results=config["features"]["default_max_results"],
                top_searches_count=config["features"]["default_top_searches_count"],
            ),
            supported_file_types=config["supported_file_types"],
            max_file_size_mb=config["features"]["max_file_size_mb"],
            conversation_history_turns=config["features"]["conversation_history_turns"],
        )
