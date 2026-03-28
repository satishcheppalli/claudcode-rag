"""Authentication routes — admin and team login."""

from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone

import bcrypt
import structlog
from azure.core.exceptions import ResourceNotFoundError
from fastapi import APIRouter, Request
from jose import jwt as jose_jwt

from backend.config import loader
from backend.exceptions import (
    AdminAuthenticationException,
    AdminLockoutException,
    AppException,
    AuthenticationException,
    RateLimitException,
)
from backend.models import AdminAuthResponse, AuthRequest, AuthResponse

logger = structlog.get_logger(__name__)
router = APIRouter()

# ── Distributed rate limiting via Azure Table Storage ──────────────────────────
# Works correctly across multiple instances / containers.
# PartitionKey="rl", RowKey="a:{ip}" (admin) or "t:{team}:{ip}" (team)
# Fields: fails (int), window_start (float epoch), lockout_until (float epoch, 0=none)

def _rl_table():
    config = loader.get_config()
    return loader.get_table_client(
        config["azure"]["table_storage"]["ratelimit_table"])


def _rl_get(key: str) -> dict | None:
    try:
        return _rl_table().get_entity("rl", key)
    except ResourceNotFoundError:
        return None
    except Exception as e:
        logger.warning("ratelimit_read_failed", key=key, error=str(e))
        return None


def _rl_save(key: str, fails: int, window_start: float, lockout_until: float) -> None:
    try:
        _rl_table().upsert_entity({
            "PartitionKey": "rl",
            "RowKey": key,
            "fails": fails,
            "window_start": window_start,
            "lockout_until": lockout_until,
        })
    except Exception as e:
        logger.warning("ratelimit_write_failed", key=key, error=str(e))


def _rl_clear(key: str) -> None:
    try:
        _rl_table().delete_entity("rl", key)
    except ResourceNotFoundError:
        pass
    except Exception as e:
        logger.warning("ratelimit_clear_failed", key=key, error=str(e))


def _check_rate_limit(key: str, max_attempts: int, window_minutes: int,
                      lockout_attempts: int, lockout_hours: int) -> None:
    """Read rate limit state and raise if blocked. Call before verifying password."""
    entity = _rl_get(key)
    now = time.time()

    if entity is None:
        return  # No history — allow

    lockout_until = float(entity.get("lockout_until", 0))
    if lockout_until and now < lockout_until:
        raise AdminLockoutException()

    window_start = float(entity.get("window_start", 0))
    if now - window_start > window_minutes * 60:
        return  # Window expired — allow (stale entry, will be reset on next failure)

    fails = int(entity.get("fails", 0))
    if fails >= max_attempts:
        raise RateLimitException(wait_minutes=window_minutes)


def _record_failure(key: str, max_attempts: int, window_minutes: int,
                    lockout_attempts: int, lockout_hours: int) -> None:
    """Increment failure count and apply lockout if threshold reached."""
    entity = _rl_get(key)
    now = time.time()

    if entity is None:
        fails = 1
        window_start = now
        lockout_until = 0.0
    else:
        window_start = float(entity.get("window_start", now))
        lockout_until = float(entity.get("lockout_until", 0))
        if now - window_start > window_minutes * 60:
            # Window expired — start fresh
            fails = 1
            window_start = now
            lockout_until = 0.0
        else:
            fails = int(entity.get("fails", 0)) + 1

    if fails >= lockout_attempts:
        lockout_until = now + lockout_hours * 3600
        logger.warning("ratelimit_lockout_triggered", key=key)

    _rl_save(key, fails, window_start, lockout_until)

    if lockout_until and time.time() < lockout_until:
        raise AdminLockoutException()


# ── Routes ────────────────────────────────────────────

@router.post("/admin/auth")
async def admin_auth(body: AuthRequest, request: Request):
    """Admin login with distributed rate limiting and lockout."""
    try:
        config = loader.get_config()
        ip = request.client.host if request.client else "unknown"
        rate_cfg = config["auth"]
        max_attempts = rate_cfg["admin_rate_limit_attempts"]
        window_minutes = rate_cfg["admin_rate_limit_window_minutes"]
        lockout_attempts = rate_cfg["admin_lockout_attempts"]
        lockout_hours = rate_cfg["admin_lockout_duration_hours"]
        key = f"a:{ip}"

        _check_rate_limit(key, max_attempts, window_minutes,
                          lockout_attempts, lockout_hours)

        stored_hash = loader.get_secret(config["auth"]["admin_password_secret_name"])
        if not bcrypt.checkpw(body.password.encode(), stored_hash.encode()):
            _record_failure(key, max_attempts, window_minutes,
                            lockout_attempts, lockout_hours)
            raise AdminAuthenticationException()

        _rl_clear(key)

        jwt_secret = loader.get_secret(config["auth"]["jwt_secret_name"])
        expiry_hours = config["auth"]["admin_jwt_expiry_hours"]
        exp = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
        token = jose_jwt.encode(
            {"role": "admin", "exp": exp, "iat": datetime.now(timezone.utc)},
            jwt_secret, algorithm="HS256")

        logger.info("admin_login_success", ip=ip)
        return AdminAuthResponse(token=token, expires_in=expiry_hours * 3600)

    except AppException:
        raise
    except Exception as e:
        logger.error("admin_auth_unexpected", error=str(e), exc_info=True)
        raise AppException(
            message="Authentication is temporarily unavailable. Please try again.",
            status_code=503)


@router.post("/{team}/auth")
async def team_auth(team: str, body: AuthRequest, request: Request):
    """Team login with distributed rate limiting."""
    try:
        loader.validate_team(team)
        config = loader.get_config()
        ip = request.client.host if request.client else "unknown"
        key = f"t:{team}:{ip}"
        rate_cfg = config["auth"]
        max_attempts = rate_cfg["admin_rate_limit_attempts"]
        window_minutes = rate_cfg["admin_rate_limit_window_minutes"]
        lockout_attempts = rate_cfg["admin_lockout_attempts"]
        lockout_hours = rate_cfg["admin_lockout_duration_hours"]

        _check_rate_limit(key, max_attempts, window_minutes,
                          lockout_attempts, lockout_hours)

        stored_hash = loader.get_team_secret(team, "upload-password")
        if not stored_hash:
            logger.error("team_password_not_configured", team=team)
            raise AppException(
                message="Authentication is temporarily unavailable. Please try again.",
                status_code=503,
                internal_detail=f"No upload-password secret for team '{team}'")

        if not bcrypt.checkpw(body.password.encode(), stored_hash.encode()):
            _record_failure(key, max_attempts, window_minutes,
                            lockout_attempts, lockout_hours)
            raise AuthenticationException()

        _rl_clear(key)

        session_version = loader.get_team_session_version(team) or str(
            __import__("uuid").uuid4())

        jwt_secret = loader.get_secret(config["auth"]["jwt_secret_name"])
        expiry_hours = config["auth"]["jwt_expiry_hours"]
        exp = datetime.now(timezone.utc) + timedelta(hours=expiry_hours)
        token = jose_jwt.encode(
            {
                "team": team,
                "exp": exp,
                "iat": datetime.now(timezone.utc),
                "session_version": session_version,
            },
            jwt_secret, algorithm="HS256")

        logger.info("team_login_success", team=team)
        return AuthResponse(token=token, expires_in=expiry_hours * 3600, team=team)

    except AppException:
        raise
    except Exception as e:
        logger.error("team_auth_unexpected", team=team, error=str(e), exc_info=True)
        raise AppException(
            message="Authentication is temporarily unavailable. Please try again.",
            status_code=503)
