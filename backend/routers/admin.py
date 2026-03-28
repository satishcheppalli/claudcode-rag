"""Admin routes — team management, audit, health."""

from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Optional

import structlog
from fastapi import APIRouter, Header, Request

from backend.config import loader
from backend.exceptions import AppException
from backend.models import (
    AdminOverview,
    AuditLogResponse,
    CreateTeamRequest,
    DeleteResponse,
    HealthResponse,
    HealthService,
    ReindexResponse,
    RenameTeamRequest,
    ResetPasswordRequest,
    SuppressQueryRequest,
    TeamInfo,
    TeamListResponse,
    TopSearchesResponse,
    UpdateTeamRequest,
)
from backend.services.admin_service import AdminService
from backend.services.analytics_service import AnalyticsService
from backend.services.embedding_service import EmbeddingService
from backend.services.indexing_service import IndexingService
from backend.services.storage_service import StorageService

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/admin")

# Services injected at startup
_admin: AdminService = None
_analytics: AnalyticsService = None
_storage: StorageService = None
_indexing: IndexingService = None
_embedding: EmbeddingService = None


def init_services(admin: AdminService, analytics: AnalyticsService,
                  storage: StorageService, indexing: IndexingService,
                  embedding: EmbeddingService):
    global _admin, _analytics, _storage, _indexing, _embedding
    _admin = admin
    _analytics = analytics
    _storage = storage
    _indexing = indexing
    _embedding = embedding


def _require_admin(authorization: Optional[str]) -> dict:
    token = loader.extract_bearer_token(authorization)
    return loader.verify_admin_jwt(token)


def _get_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.get("/overview")
async def overview(authorization: Optional[str] = Header(None)):
    """Admin dashboard overview."""
    try:
        claims = _require_admin(authorization)
        teams = loader.get_teams()
        team_infos = []
        total_docs = 0
        total_queries = 0
        total_active = 0

        for slug in teams:
            try:
                stats = _analytics.get_team_stats(slug)
                enabled_str = loader.get_team_secret(slug, "enabled")
                enabled = enabled_str != "false" if enabled_str else True
                info = TeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title(),
                    enabled=enabled,
                    document_count=stats.total_documents,
                    total_size=stats.total_size,
                    active_users=stats.active_users,
                    total_queries=stats.total_queries,
                )
                team_infos.append(info)
                total_docs += stats.total_documents
                total_queries += stats.total_queries
                total_active += stats.active_users
            except Exception as e:
                logger.warning("overview_team_stats_failed", team=slug,
                               error=str(e))
                team_infos.append(TeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title(),
                    enabled=True))

        return AdminOverview(
            total_teams=len(teams),
            total_documents=total_docs,
            total_queries=total_queries,
            active_users=total_active,
            teams=team_infos)
    except AppException:
        raise
    except Exception as e:
        logger.error("overview_unexpected", error=str(e), exc_info=True)
        raise AppException(message="Could not load overview.", status_code=500)


@router.get("/teams")
async def list_teams(authorization: Optional[str] = Header(None)):
    """List all teams with details."""
    try:
        _require_admin(authorization)
        teams = loader.get_teams()
        team_infos = []
        for slug in teams:
            try:
                stats = _analytics.get_team_stats(slug)
                enabled_str = loader.get_team_secret(slug, "enabled")
                enabled = enabled_str != "false" if enabled_str else True
                team_infos.append(TeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title(),
                    enabled=enabled,
                    document_count=stats.total_documents,
                    total_size=stats.total_size,
                    active_users=stats.active_users,
                    total_queries=stats.total_queries))
            except Exception:
                team_infos.append(TeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title(),
                    enabled=True))
        return TeamListResponse(teams=team_infos)
    except AppException:
        raise
    except Exception as e:
        logger.error("list_teams_unexpected", error=str(e), exc_info=True)
        raise AppException(message="Could not load teams.", status_code=500)


@router.post("/teams")
async def create_team(body: CreateTeamRequest, request: Request,
                      authorization: Optional[str] = Header(None)):
    """Create a new team."""
    try:
        claims = _require_admin(authorization)
        _admin.create_team(
            slug=body.slug,
            display_name=body.display_name,
            password=body.password,
            confirm_password=body.confirm_password,
            welcome_message=body.welcome_message,
            show_sources=body.show_sources,
            max_results=body.max_results,
            top_searches_count=body.top_searches_count,
            enabled=body.enabled)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="create_team",
                target_team=body.slug,
                detail=f"Created team '{body.slug}' ({body.display_name})",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": f"Team '{body.slug}' created.",
                "slug": body.slug}
    except AppException:
        raise
    except Exception as e:
        logger.error("create_team_unexpected", error=str(e), exc_info=True)
        raise AppException(message="Could not create team.", status_code=500)


@router.patch("/teams/{slug}")
async def update_team(slug: str, body: UpdateTeamRequest, request: Request,
                      authorization: Optional[str] = Header(None)):
    """Update team configuration."""
    try:
        claims = _require_admin(authorization)
        _admin.update_team_config(
            slug=slug,
            welcome_message=body.welcome_message,
            show_sources=body.show_sources,
            max_results=body.max_results,
            top_searches_count=body.top_searches_count,
            enabled=body.enabled)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="update_team",
                target_team=slug,
                detail=f"Updated config for '{slug}'",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": "Team updated."}
    except AppException:
        raise
    except Exception as e:
        logger.error("update_team_unexpected", slug=slug, error=str(e),
                     exc_info=True)
        raise AppException(message="Could not update team.", status_code=500)


@router.post("/teams/{slug}/rename")
async def rename_team(slug: str, body: RenameTeamRequest, request: Request,
                      authorization: Optional[str] = Header(None)):
    """Rename a team."""
    try:
        claims = _require_admin(authorization)
        _admin.rename_team(slug, body.new_slug, body.new_display_name)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="rename_team",
                target_team=slug,
                detail=f"Renamed '{slug}' to '{body.new_slug}'",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": f"Team renamed to '{body.new_slug}'."}
    except AppException:
        raise
    except Exception as e:
        logger.error("rename_unexpected", slug=slug, error=str(e),
                     exc_info=True)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="rename_team",
                target_team=slug,
                detail=f"Rename failed: {slug} -> {body.new_slug}",
                ip_address=_get_ip(request),
                success=False)
        except Exception:
            pass
        raise AppException(
            message="Team rename failed. See audit log for details.",
            status_code=500)


@router.post("/teams/{slug}/reset-password")
async def reset_password(slug: str, body: ResetPasswordRequest,
                         request: Request,
                         authorization: Optional[str] = Header(None)):
    """Reset team upload password."""
    try:
        claims = _require_admin(authorization)
        _admin.reset_team_password(slug, body.new_password, body.confirm_password)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="reset_password",
                target_team=slug,
                detail=f"Password reset for '{slug}'",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": "Password reset. All sessions invalidated."}
    except AppException:
        raise
    except Exception as e:
        logger.error("reset_password_unexpected", slug=slug, error=str(e))
        raise AppException(message="Could not reset password.", status_code=500)


@router.post("/teams/{slug}/invalidate-sessions")
async def invalidate_sessions(slug: str, request: Request,
                              authorization: Optional[str] = Header(None)):
    """Force all team sessions to re-authenticate."""
    try:
        claims = _require_admin(authorization)
        _admin.invalidate_team_sessions(slug)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="invalidate_sessions",
                target_team=slug,
                detail=f"Sessions invalidated for '{slug}'",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": "All sessions invalidated."}
    except AppException:
        raise
    except Exception as e:
        logger.error("invalidate_unexpected", slug=slug, error=str(e))
        raise AppException(message="Could not invalidate sessions.",
                           status_code=500)


@router.post("/teams/{slug}/reindex")
async def reindex_team(slug: str, request: Request,
                       authorization: Optional[str] = Header(None)):
    """Reindex all documents for a team."""
    try:
        claims = _require_admin(authorization)
        loader.validate_team(slug)
        result = _admin.reindex_team(slug)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="reindex_team",
                target_team=slug,
                detail=f"Reindexed: {result['success_count']}/{result['total_files']} success",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return ReindexResponse(**result)
    except AppException:
        raise
    except Exception as e:
        logger.error("reindex_unexpected", slug=slug, error=str(e),
                     exc_info=True)
        raise AppException(message="Reindex failed.", status_code=500)


@router.post("/teams/{slug}/suppress-query")
async def admin_suppress_query(slug: str, body: SuppressQueryRequest,
                               request: Request,
                               authorization: Optional[str] = Header(None)):
    """Admin suppress/unsuppress a search query."""
    try:
        claims = _require_admin(authorization)
        _analytics.suppress_query(slug, body.normalised_query, body.suppress)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="suppress_query",
                target_team=slug,
                detail=f"{'Suppressed' if body.suppress else 'Unsuppressed'}: "
                       f"{body.normalised_query}",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True}
    except AppException:
        raise
    except Exception as e:
        logger.error("suppress_unexpected", slug=slug, error=str(e))
        raise AppException(message="Could not update. Try again.",
                           status_code=500)


@router.delete("/teams/{slug}")
async def delete_team(slug: str, request: Request,
                      authorization: Optional[str] = Header(None)):
    """Delete a team and all its data."""
    try:
        claims = _require_admin(authorization)
        _admin.delete_team(slug)
        try:
            _analytics.record_audit(
                session_id=claims.get("jti", ""),
                action="delete_team",
                target_team=slug,
                detail=f"Deleted team '{slug}'",
                ip_address=_get_ip(request))
        except Exception:
            pass
        return {"success": True, "message": f"Team '{slug}' deleted."}
    except AppException:
        raise
    except Exception as e:
        logger.error("delete_unexpected", slug=slug, error=str(e),
                     exc_info=True)
        try:
            _analytics.record_audit(
                session_id="",
                action="delete_team",
                target_team=slug,
                detail=f"Delete failed for '{slug}'",
                ip_address=_get_ip(request),
                success=False)
        except Exception:
            pass
        raise AppException(
            message="Team deletion encountered an error. Some data may remain.",
            status_code=500)


@router.get("/audit-log")
async def get_audit_log(limit: int = 100, offset: int = 0,
                        authorization: Optional[str] = Header(None)):
    """Get admin audit log."""
    try:
        _require_admin(authorization)
        entries, total = _analytics.get_audit_log(limit, offset)
        return AuditLogResponse(entries=entries, total=total)
    except AppException:
        raise
    except Exception as e:
        logger.error("audit_log_unexpected", error=str(e))
        raise AppException(
            message="Could not load the audit log. Please try again.",
            status_code=500)


@router.get("/top-searches")
async def admin_top_searches(limit: int = 20,
                             authorization: Optional[str] = Header(None)):
    """Global top searches across all teams."""
    try:
        _require_admin(authorization)
        searches = _analytics.get_global_top_searches(limit)
        return {"searches": searches, "total": len(searches)}
    except AppException:
        raise
    except Exception as e:
        logger.error("admin_top_searches_unexpected", error=str(e))
        return {"searches": [], "total": 0}


@router.get("/health")
async def health_check(authorization: Optional[str] = Header(None)):
    """Detailed health check of all Azure services."""
    try:
        _require_admin(authorization)
        services = []
        overall = "healthy"

        # Key Vault
        try:
            start = time.time()
            loader.get_secret(loader.get_config()["auth"]["jwt_secret_name"])
            latency = (time.time() - start) * 1000
            services.append(HealthService(
                name="Azure Key Vault", status="healthy",
                latency_ms=round(latency, 1)))
        except Exception as e:
            services.append(HealthService(
                name="Azure Key Vault", status="unhealthy",
                detail=str(e)[:100]))
            overall = "unhealthy"

        # Blob Storage
        try:
            start = time.time()
            teams = loader.get_teams()
            if teams:
                _storage.list_blobs(teams[0])
            latency = (time.time() - start) * 1000
            services.append(HealthService(
                name="Azure Blob Storage", status="healthy",
                latency_ms=round(latency, 1)))
        except Exception as e:
            services.append(HealthService(
                name="Azure Blob Storage", status="unhealthy",
                detail=str(e)[:100]))
            overall = "degraded" if overall == "healthy" else overall

        # AI Search
        try:
            start = time.time()
            if teams:
                _indexing.ensure_index_exists(teams[0])
            latency = (time.time() - start) * 1000
            services.append(HealthService(
                name="Azure AI Search", status="healthy",
                latency_ms=round(latency, 1)))
        except Exception as e:
            services.append(HealthService(
                name="Azure AI Search", status="unhealthy",
                detail=str(e)[:100]))
            overall = "degraded" if overall == "healthy" else overall

        # OpenAI
        try:
            start = time.time()
            _embedding.embed("health check")
            latency = (time.time() - start) * 1000
            services.append(HealthService(
                name="Azure OpenAI", status="healthy",
                latency_ms=round(latency, 1)))
        except Exception as e:
            services.append(HealthService(
                name="Azure OpenAI", status="unhealthy",
                detail=str(e)[:100]))
            overall = "degraded" if overall == "healthy" else overall

        # Table Storage
        try:
            start = time.time()
            config = loader.get_config()
            client = loader.get_table_client(
                config["azure"]["table_storage"]["analytics_table"])
            list(client.query_entities("PartitionKey eq 'health-check'",
                                       results_per_page=1))
            latency = (time.time() - start) * 1000
            services.append(HealthService(
                name="Azure Table Storage", status="healthy",
                latency_ms=round(latency, 1)))
        except Exception as e:
            services.append(HealthService(
                name="Azure Table Storage", status="degraded",
                detail=str(e)[:100]))
            if overall == "healthy":
                overall = "degraded"

        return HealthResponse(
            status=overall,
            services=services,
            timestamp=datetime.now(timezone.utc).isoformat())
    except AppException:
        raise
    except Exception as e:
        logger.error("health_unexpected", error=str(e), exc_info=True)
        raise AppException(message="Health check failed.", status_code=500)
