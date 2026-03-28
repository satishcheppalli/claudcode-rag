"""Configuration loader — reads settings.yaml, connects to Azure Key Vault,
and provides cached secret access for the entire application."""

from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

# ── Local dev helpers ─────────────────────────────────


def _env_secret(name: str) -> str:
    """Map a Key Vault secret name to an env var and return its value."""
    key = "SECRET_" + name.upper().replace("-", "_")
    val = os.environ.get(key)
    if not val:
        raise RuntimeError(
            f"Missing env var '{key}' (maps to secret '{name}'). "
            f"Check your .env.local file.")
    return val


def _startup_local() -> None:
    """Populate config + secret cache from .env.local — no Azure required."""
    global _config, _secret_cache, _teams

    try:
        from dotenv import load_dotenv
        load_dotenv(".env.local", override=False)
    except ImportError:
        raise RuntimeError(
            "python-dotenv is required for LOCAL_DEV mode. "
            "Run: pip install python-dotenv")

    _config = _load_yaml()
    logger.info("local_dev_mode", config="settings.yaml", secrets=".env.local")

    global_secrets = [
        _config["azure"]["openai"]["endpoint_secret_name"],
        _config["azure"]["openai"]["api_key_secret_name"],
        _config["azure"]["openai"]["embedding_model_secret_name"],
        _config["azure"]["openai"]["chat_model_secret_name"],
        _config["azure"]["openai"]["vision_model_secret_name"],
        _config["azure"]["openai"]["api_version_secret_name"],
        _config["azure"]["storage"]["connection_string_secret_name"],
        _config["azure"]["search"]["endpoint_secret_name"],
        _config["azure"]["search"]["api_key_secret_name"],
        _config["auth"]["jwt_secret_name"],
        _config["auth"]["admin_password_secret_name"],
    ]
    for name in global_secrets:
        _secret_cache[name] = _env_secret(name)

    teams_secret_name = _config["auth"]["teams_secret_name"]
    teams_raw = _env_secret(teams_secret_name)
    _teams = [t.strip() for t in teams_raw.split(",") if t.strip()]
    if not _teams:
        raise RuntimeError("No team slugs found in .env.local teams secret.")

    for team in _teams:
        for suffix in ["welcome-message", "show-sources", "enabled",
                       "max-results", "top-searches-count", "session-version",
                       "upload-password"]:
            key = f"{team}-{suffix}"
            env_key = "SECRET_" + key.upper().replace("-", "_")
            val = os.environ.get(env_key)
            if val:
                _secret_cache[key] = val

    logger.info("local_startup_complete", teams=_teams)


def _init_tables_local() -> None:
    """Create Azure Table Storage tables via Azurite (local emulator)."""
    global _table_service
    try:
        conn_str = _secret_cache.get(
            _config["azure"]["storage"]["connection_string_secret_name"])
        if not conn_str:
            logger.warning("local_table_init_skipped", reason="no connection string")
            return
        from azure.data.tables import TableServiceClient
        _table_service = TableServiceClient.from_connection_string(conn_str)
        tables = [
            _config["azure"]["table_storage"]["analytics_table"],
            _config["azure"]["table_storage"]["feedback_table"],
            _config["azure"]["table_storage"]["audit_table"],
            _config["azure"]["table_storage"]["top_searches_table"],
            _config["azure"]["table_storage"]["ratelimit_table"],
        ]
        for table_name in tables:
            try:
                _table_service.create_table_if_not_exists(table_name)
                logger.info("table_ensured", table=table_name)
            except Exception as e:
                logger.warning("local_table_create_failed", table=table_name, error=str(e))
    except Exception as e:
        logger.warning("local_table_init_failed", error=str(e))
        _table_service = None

import structlog
import yaml
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
)
from azure.data.tables import TableServiceClient
from azure.identity import DefaultAzureCredential
from azure.keyvault.secrets import SecretClient

from backend.exceptions import (
    KeyVaultException,
    TeamDisabledException,
    TeamNotFoundException,
)

logger = structlog.get_logger(__name__)

# ── Module-level singletons ──────────────────────────

_config: Optional[dict] = None
_secret_client: Optional[SecretClient] = None
_table_service: Optional[TableServiceClient] = None
_secret_cache: dict[str, str] = {}
_teams: list[str] = []


# ── Settings dataclass ───────────────────────────────

def _load_yaml() -> dict:
    path = Path(__file__).resolve().parent.parent / "settings.yaml"
    if not path.exists():
        raise RuntimeError(
            f"Application cannot start: settings.yaml not found at {path}")
    with open(path) as f:
        return yaml.safe_load(f)


# ── Startup ──────────────────────────────────────────

def startup() -> None:
    """Initialise config, Key Vault client, Table Storage, and cache secrets."""
    global _config, _secret_client, _table_service, _teams

    if os.environ.get("LOCAL_DEV") == "true":
        _startup_local()
        _init_tables_local()
        return

    # 1. Load settings.yaml
    try:
        _config = _load_yaml()
        logger.info("settings_loaded", path="settings.yaml")
    except Exception as e:
        logger.critical("settings_load_failed", error=str(e))
        raise RuntimeError(f"Application cannot start: {e}")

    # 2. Init Key Vault client
    # URL comes from AZURE_KEY_VAULT_URL env var (set in App Service Application
    # Settings). This is the only value that cannot live inside Key Vault itself.
    try:
        kv_url = os.environ.get("AZURE_KEY_VAULT_URL")
        if not kv_url:
            raise RuntimeError(
                "AZURE_KEY_VAULT_URL environment variable is not set. "
                "Add it to Azure App Service → Configuration → Application Settings.")
        credential = DefaultAzureCredential()
        _secret_client = SecretClient(vault_url=kv_url, credential=credential)
        logger.info("keyvault_connected", url=kv_url)
    except RuntimeError:
        raise
    except Exception as e:
        logger.critical("keyvault_connection_failed", error=str(e))
        raise RuntimeError(
            "Application cannot start: Cannot connect to Azure Key Vault. "
            "Check that AZURE_KEY_VAULT_URL is correct and the Managed "
            "Identity has 'Key Vault Secrets Officer' role assigned.")

    # 3. Init Table Storage — non-fatal
    try:
        conn_str = _fetch_secret(
            _config["azure"]["storage"]["connection_string_secret_name"])
        _table_service = TableServiceClient.from_connection_string(conn_str)
        logger.info("table_storage_connected")
    except Exception as e:
        logger.error("table_storage_init_failed", error=str(e))
        _table_service = None

    # 4. Cache global secrets
    global_secrets = [
        _config["azure"]["openai"]["endpoint_secret_name"],
        _config["azure"]["openai"]["api_key_secret_name"],
        _config["azure"]["openai"]["embedding_model_secret_name"],
        _config["azure"]["openai"]["chat_model_secret_name"],
        _config["azure"]["openai"]["vision_model_secret_name"],
        _config["azure"]["openai"]["api_version_secret_name"],
        _config["azure"]["storage"]["connection_string_secret_name"],
        _config["azure"]["search"]["endpoint_secret_name"],
        _config["azure"]["search"]["api_key_secret_name"],
        _config["auth"]["jwt_secret_name"],
        _config["auth"]["admin_password_secret_name"],
    ]
    for name in global_secrets:
        try:
            _secret_cache[name] = _fetch_secret(name)
        except Exception as e:
            logger.critical("startup_missing_secret", secret_name=name, error=str(e))
            raise RuntimeError(
                f"Application cannot start: required secret '{name}' "
                f"is missing from Azure Key Vault. "
                f"See README_AZURE_SETUP.md for the complete secrets list.")

    # 5. Load teams list
    teams_secret_name = _config["auth"]["teams_secret_name"]
    try:
        teams_raw = _fetch_secret(teams_secret_name)
    except Exception:
        raise RuntimeError(
            "Application cannot start: 'app-teams' Key Vault secret "
            "is missing. Create this secret with a comma-separated "
            "list of team slugs, e.g. 'lhl,asset'.")

    _teams = [t.strip() for t in teams_raw.split(",") if t.strip()]
    if not _teams:
        raise RuntimeError(
            "Application cannot start: 'app-teams' secret contains "
            "no valid team slugs after parsing.")
    logger.info("teams_loaded", teams=_teams)

    # Cache per-team secrets (except upload-password which is always live)
    for team in _teams:
        for suffix in ["welcome-message", "show-sources", "enabled",
                       "max-results", "top-searches-count", "session-version"]:
            key = f"{team}-{suffix}"
            try:
                _secret_cache[key] = _fetch_secret(key)
            except Exception:
                # Non-fatal — team may not have all optional secrets
                logger.debug("team_secret_not_found", team=team, suffix=suffix)

    # 6. Create tables — non-fatal
    if _table_service:
        tables = [
            _config["azure"]["table_storage"]["analytics_table"],
            _config["azure"]["table_storage"]["feedback_table"],
            _config["azure"]["table_storage"]["audit_table"],
            _config["azure"]["table_storage"]["top_searches_table"],
            _config["azure"]["table_storage"]["ratelimit_table"],
        ]
        for table_name in tables:
            try:
                _table_service.create_table_if_not_exists(table_name)
                logger.info("table_ensured", table=table_name)
            except Exception as e:
                logger.error("startup_table_creation_failed",
                             table=table_name, error=str(e))

    logger.info("startup_complete", team_count=len(_teams))


# ── Secret helpers ───────────────────────────────────

def _fetch_secret(name: str) -> str:
    """Raw fetch from Key Vault — no caching."""
    try:
        secret = _secret_client.get_secret(name)
        return secret.value
    except ResourceNotFoundError:
        raise
    except HttpResponseError as e:
        raise KeyVaultException(f"HTTP error fetching '{name}': {e}")
    except ServiceRequestError as e:
        raise KeyVaultException(f"Network error fetching '{name}': {e}")
    except Exception as e:
        raise KeyVaultException(f"Unexpected error fetching '{name}': {e}")


def get_secret(name: str) -> str:
    """Get a cached global secret."""
    if name in _secret_cache:
        return _secret_cache[name]
    try:
        value = _fetch_secret(name)
        _secret_cache[name] = value
        return value
    except Exception as e:
        logger.error("get_secret_failed", name=name, error=str(e))
        raise KeyVaultException(f"get_secret({name})")


def get_team_secret(team: str, suffix: str) -> Optional[str]:
    """Get a per-team secret. 'upload-password' is always fetched live."""
    key = f"{team}-{suffix}"
    if suffix == "upload-password":
        try:
            return _fetch_secret(key)
        except ResourceNotFoundError:
            return None
        except Exception as e:
            logger.error("team_secret_live_fetch_failed",
                         team=team, suffix=suffix, error=str(e))
            raise KeyVaultException(f"get_team_secret({key})")
    if key in _secret_cache:
        return _secret_cache[key]
    try:
        value = _fetch_secret(key)
        _secret_cache[key] = value
        return value
    except ResourceNotFoundError:
        return None
    except Exception as e:
        logger.error("team_secret_fetch_failed",
                     team=team, suffix=suffix, error=str(e))
        raise KeyVaultException(f"get_team_secret({key})")


def set_secret(name: str, value: str) -> None:
    """Set a Key Vault secret and update cache."""
    try:
        _secret_client.set_secret(name, value)
        _secret_cache[name] = value
        logger.info("secret_set", name=name)
    except HttpResponseError as e:
        logger.error("set_secret_http_error", name=name, error=str(e))
        raise KeyVaultException(f"set_secret({name})")
    except ServiceRequestError as e:
        logger.error("set_secret_network_error", name=name, error=str(e))
        raise KeyVaultException(f"set_secret({name})")
    except Exception as e:
        logger.error("set_secret_unexpected", name=name, error=str(e))
        raise KeyVaultException(f"set_secret({name})")


def delete_secret(name: str) -> None:
    """Delete a Key Vault secret (idempotent)."""
    try:
        _secret_client.begin_delete_secret(name).wait()
        _secret_cache.pop(name, None)
        logger.info("secret_deleted", name=name)
    except ResourceNotFoundError:
        _secret_cache.pop(name, None)
    except HttpResponseError as e:
        logger.error("delete_secret_http_error", name=name, error=str(e))
        raise KeyVaultException(f"delete_secret({name})")
    except Exception as e:
        logger.error("delete_secret_unexpected", name=name, error=str(e))
        raise KeyVaultException(f"delete_secret({name})")


# ── Config access ────────────────────────────────────

def get_config() -> dict:
    """Return the parsed settings.yaml config."""
    if _config is None:
        raise RuntimeError("Config not loaded — call startup() first.")
    return _config


def get_teams() -> list[str]:
    """Return the current list of team slugs."""
    return list(_teams)


def refresh_teams() -> None:
    """Re-fetch 'app-teams' from Key Vault and clear team secret cache."""
    global _teams
    teams_secret_name = get_config()["auth"]["teams_secret_name"]
    raw = _fetch_secret(teams_secret_name)
    new_teams = [t.strip() for t in raw.split(",") if t.strip()]
    _teams = new_teams
    # Clear per-team cache so new teams get fresh secrets
    keys_to_remove = [k for k in _secret_cache
                      if any(k.startswith(f"{t}-") for t in _teams)]
    for k in keys_to_remove:
        _secret_cache.pop(k, None)
    logger.info("teams_refreshed", teams=_teams)


def validate_team(team: str) -> None:
    """Raise TeamNotFoundException or TeamDisabledException if invalid."""
    if team not in _teams:
        raise TeamNotFoundException(team)
    enabled = get_team_secret(team, "enabled")
    if enabled is not None and enabled.lower() == "false":
        raise TeamDisabledException(team)


def get_table_client(table_name: str):
    """Return an Azure TableClient for the given table."""
    if _table_service is None:
        raise KeyVaultException("Table Storage not available")
    return _table_service.get_table_client(table_name)


def get_team_session_version(team: str) -> Optional[str]:
    """Fetch the current session version for a team (always live)."""
    key = f"{team}-session-version"
    try:
        return _fetch_secret(key)
    except ResourceNotFoundError:
        return None
    except Exception as e:
        logger.error("session_version_fetch_failed", team=team, error=str(e))
        return None


# ── JWT helpers ──────────────────────────────────────

def verify_jwt(token: str) -> dict:
    """Decode and verify a team JWT token. Returns claims dict."""
    from jose import JWTError, jwt as jose_jwt, ExpiredSignatureError

    secret = get_secret(get_config()["auth"]["jwt_secret_name"])
    try:
        payload = jose_jwt.decode(token, secret, algorithms=["HS256"])
    except ExpiredSignatureError:
        from backend.exceptions import TokenExpiredException
        raise TokenExpiredException()
    except JWTError:
        from backend.exceptions import TokenInvalidException
        raise TokenInvalidException()

    # Check session version
    team = payload.get("team")
    session_version = payload.get("session_version")
    if team and session_version:
        current_version = get_team_session_version(team)
        if current_version and current_version != session_version:
            from backend.exceptions import SessionInvalidatedException
            raise SessionInvalidatedException()

    return payload


def verify_admin_jwt(token: str) -> dict:
    """Decode and verify an admin JWT token. Returns claims dict."""
    from jose import JWTError, jwt as jose_jwt, ExpiredSignatureError

    secret = get_secret(get_config()["auth"]["jwt_secret_name"])
    try:
        payload = jose_jwt.decode(token, secret, algorithms=["HS256"])
    except ExpiredSignatureError:
        from backend.exceptions import AdminTokenExpiredException
        raise AdminTokenExpiredException()
    except JWTError:
        from backend.exceptions import AdminTokenInvalidException
        raise AdminTokenInvalidException()

    if payload.get("role") != "admin":
        from backend.exceptions import AdminTokenInvalidException
        raise AdminTokenInvalidException()

    return payload


def team_scope_check(jwt_team: str, url_team: str) -> None:
    """Ensure JWT team claim matches URL team parameter."""
    if jwt_team != url_team:
        from backend.exceptions import TokenTeamMismatchException
        raise TokenTeamMismatchException()


def extract_bearer_token(authorization: Optional[str]) -> str:
    """Extract token from Authorization header."""
    if not authorization or not authorization.startswith("Bearer "):
        from backend.exceptions import TokenInvalidException
        raise TokenInvalidException()
    return authorization[7:]
