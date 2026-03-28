"""Public routes — team listing and basic health check."""

from __future__ import annotations

import structlog
from fastapi import APIRouter

from backend.config import loader
from backend.exceptions import AppException
from backend.models import PublicTeamInfo, TeamsListResponse
from backend.services.analytics_service import AnalyticsService
from backend.services.storage_service import StorageService

logger = structlog.get_logger(__name__)
router = APIRouter()

_storage: StorageService = None
_analytics: AnalyticsService = None


def init_services(storage: StorageService, analytics: AnalyticsService):
    global _storage, _analytics
    _storage = storage
    _analytics = analytics


@router.get("/teams")
async def list_teams():
    """Public endpoint — list all enabled teams."""
    try:
        teams = loader.get_teams()
        result = []
        for slug in teams:
            try:
                enabled_str = loader.get_team_secret(slug, "enabled")
                if enabled_str and enabled_str.lower() == "false":
                    continue
                blobs = _storage.list_blobs(slug)
                result.append(PublicTeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title(),
                    document_count=len(blobs)))
            except Exception as e:
                logger.warning("team_info_failed", team=slug, error=str(e))
                result.append(PublicTeamInfo(
                    slug=slug,
                    display_name=slug.replace("-", " ").title()))
        return TeamsListResponse(teams=result)
    except Exception as e:
        logger.error("list_teams_unexpected", error=str(e), exc_info=True)
        raise AppException(
            message="We couldn't load the team list right now. Please try again.",
            status_code=500)


@router.get("/health")
async def basic_health():
    """Basic health check — public."""
    return {"status": "ok", "service": "rag-platform"}
