"""Admin service — team lifecycle management."""

from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone

import bcrypt
import structlog

from backend.config import loader
from backend.exceptions import (
    AppException,
    InvalidPasswordException,
    InvalidSlugException,
    KeyVaultException,
    PasswordMismatchException,
    SearchServiceException,
    StorageServiceException,
    TeamAlreadyExistsException,
    TeamRenameException,
)

logger = structlog.get_logger(__name__)

SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9-]{0,28}[a-z0-9]$")
PASSWORD_PATTERN = re.compile(r"^(?=.*[a-z])(?=.*[A-Z])(?=.*\d).{8,}$")


class AdminService:
    def __init__(self, storage_service, indexing_service, embedding_service,
                 document_service, vision_service, analytics_service):
        self._storage = storage_service
        self._indexing = indexing_service
        self._embedding = embedding_service
        self._documents = document_service
        self._vision = vision_service
        self._analytics = analytics_service

    def validate_slug(self, slug: str) -> None:
        if not slug or len(slug) < 2 or len(slug) > 30:
            raise InvalidSlugException()
        if not SLUG_PATTERN.match(slug):
            raise InvalidSlugException()

    def validate_password(self, password: str) -> None:
        if not PASSWORD_PATTERN.match(password):
            raise InvalidPasswordException()

    def create_team(self, slug: str, display_name: str, password: str,
                    confirm_password: str, welcome_message: str = None,
                    show_sources: bool = True, max_results: int = 5,
                    top_searches_count: int = 5, enabled: bool = True) -> None:
        """Create a new team with all Key Vault secrets and search index."""
        self.validate_slug(slug)
        self.validate_password(password)
        if password != confirm_password:
            raise PasswordMismatchException()

        # Check if team already exists
        existing_teams = loader.get_teams()
        if slug in existing_teams:
            raise TeamAlreadyExistsException(slug)

        try:
            # Hash password
            hashed = bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()

            # Set per-team secrets
            loader.set_secret(f"{slug}-upload-password", hashed)
            loader.set_secret(f"{slug}-welcome-message",
                              welcome_message or loader.get_config()["features"]["default_welcome_message"])
            loader.set_secret(f"{slug}-show-sources", str(show_sources).lower())
            loader.set_secret(f"{slug}-enabled", str(enabled).lower())
            loader.set_secret(f"{slug}-max-results", str(max_results))
            loader.set_secret(f"{slug}-top-searches-count", str(top_searches_count))
            loader.set_secret(f"{slug}-session-version", str(uuid.uuid4()))

            # Update app-teams list
            new_teams = existing_teams + [slug]
            loader.set_secret("app-teams", ",".join(new_teams))
            loader.refresh_teams()

            # Create search index
            try:
                self._indexing.ensure_index_exists(slug)
            except SearchServiceException as e:
                logger.warning("create_team_index_failed", team=slug,
                               error=e.internal_detail)
                # Non-fatal — index can be created later

            logger.info("team_created", team=slug)

        except (KeyVaultException, AppException):
            raise
        except Exception as e:
            logger.error("create_team_failed", team=slug, error=str(e),
                         exc_info=True)
            raise KeyVaultException(f"create_team({slug}): {e}")

    def rename_team(self, old_slug: str, new_slug: str,
                    new_display_name: str) -> None:
        """Rename a team — copy data, update secrets, delete old."""
        self.validate_slug(new_slug)

        existing_teams = loader.get_teams()
        if old_slug not in existing_teams:
            from backend.exceptions import TeamNotFoundException
            raise TeamNotFoundException(old_slug)
        if new_slug in existing_teams:
            raise TeamAlreadyExistsException(new_slug)

        stage = "init"
        try:
            # Stage 1: Copy blobs
            stage = "copy_blobs"
            blob_count = self._storage.copy_prefix(old_slug, new_slug)
            logger.info("rename_blobs_copied", old=old_slug, new=new_slug,
                        count=blob_count)

            # Stage 2: Copy search index
            stage = "copy_index"
            try:
                self._indexing.ensure_index_exists(new_slug)
                # Reindex from new blob location
                self._reindex_team_internal(new_slug)
            except Exception as e:
                logger.warning("rename_reindex_failed", new=new_slug,
                               error=str(e))

            # Stage 3: Copy secrets
            stage = "copy_secrets"
            for suffix in ["upload-password", "welcome-message", "show-sources",
                           "enabled", "max-results", "top-searches-count"]:
                try:
                    value = loader.get_team_secret(old_slug, suffix)
                    if value is not None:
                        loader.set_secret(f"{new_slug}-{suffix}", value)
                except Exception as e:
                    logger.warning("rename_secret_copy_failed",
                                   suffix=suffix, error=str(e))

            loader.set_secret(f"{new_slug}-session-version", str(uuid.uuid4()))

            # Stage 4: Update teams list
            stage = "update_teams_list"
            new_teams = [new_slug if t == old_slug else t for t in existing_teams]
            loader.set_secret("app-teams", ",".join(new_teams))
            loader.refresh_teams()

            # Stage 5: Clean up old team data
            stage = "cleanup_old"
            try:
                self._storage.delete_prefix(old_slug)
            except Exception:
                logger.warning("rename_old_blob_cleanup_failed", team=old_slug)
            try:
                self._indexing.delete_index(old_slug)
            except Exception:
                logger.warning("rename_old_index_cleanup_failed", team=old_slug)
            for suffix in ["upload-password", "welcome-message", "show-sources",
                           "enabled", "max-results", "top-searches-count",
                           "session-version"]:
                try:
                    loader.delete_secret(f"{old_slug}-{suffix}")
                except Exception:
                    pass

            logger.info("team_renamed", old=old_slug, new=new_slug)

        except (AppException,):
            raise
        except Exception as e:
            logger.critical("rename_failed", old=old_slug, new=new_slug,
                            stage=stage, error=str(e), exc_info=True)
            # Attempt rollback — re-enable old team
            try:
                loader.set_secret(f"{old_slug}-enabled", "true")
                teams = loader.get_teams()
                if old_slug not in teams:
                    teams.append(old_slug)
                    loader.set_secret("app-teams", ",".join(teams))
                    loader.refresh_teams()
            except Exception:
                logger.critical("rename_rollback_failed", old=old_slug)
            raise TeamRenameException(stage)

    def delete_team(self, slug: str) -> None:
        """Delete a team and all its data."""
        existing_teams = loader.get_teams()
        if slug not in existing_teams:
            from backend.exceptions import TeamNotFoundException
            raise TeamNotFoundException(slug)

        errors = []

        # Delete blobs
        try:
            self._storage.delete_prefix(slug)
        except Exception as e:
            errors.append(f"blob deletion: {e}")
            logger.error("delete_team_blobs_failed", team=slug, error=str(e))

        # Delete search index
        try:
            self._indexing.delete_index(slug)
        except Exception as e:
            errors.append(f"index deletion: {e}")
            logger.error("delete_team_index_failed", team=slug, error=str(e))

        # Delete secrets
        for suffix in ["upload-password", "welcome-message", "show-sources",
                       "enabled", "max-results", "top-searches-count",
                       "session-version"]:
            try:
                loader.delete_secret(f"{slug}-{suffix}")
            except Exception as e:
                errors.append(f"secret {suffix}: {e}")

        # Update teams list
        try:
            new_teams = [t for t in existing_teams if t != slug]
            loader.set_secret("app-teams", ",".join(new_teams))
            loader.refresh_teams()
        except Exception as e:
            errors.append(f"teams list: {e}")
            logger.error("delete_team_list_update_failed", team=slug,
                         error=str(e))

        if errors:
            logger.error("delete_team_partial", team=slug, errors=errors)
            raise AppException(
                message="Team deletion encountered an error. Some data may "
                        "remain. Please check the audit log and retry.",
                status_code=500,
                internal_detail=f"Delete team '{slug}' errors: {errors}")

        logger.info("team_deleted", team=slug)

    def reset_team_password(self, slug: str, new_password: str,
                            confirm_password: str) -> None:
        """Reset a team's upload password."""
        self.validate_password(new_password)
        if new_password != confirm_password:
            raise PasswordMismatchException()

        try:
            hashed = bcrypt.hashpw(new_password.encode(), bcrypt.gensalt()).decode()
            loader.set_secret(f"{slug}-upload-password", hashed)
            # Invalidate existing sessions
            loader.set_secret(f"{slug}-session-version", str(uuid.uuid4()))
            logger.info("team_password_reset", team=slug)
        except KeyVaultException:
            raise
        except Exception as e:
            logger.error("reset_password_failed", team=slug, error=str(e))
            raise KeyVaultException(f"reset_password({slug})")

    def update_team_config(self, slug: str, welcome_message: str = None,
                           show_sources: bool = None, max_results: int = None,
                           top_searches_count: int = None,
                           enabled: bool = None) -> None:
        """Update team configuration in Key Vault."""
        try:
            if welcome_message is not None:
                loader.set_secret(f"{slug}-welcome-message", welcome_message)
            if show_sources is not None:
                loader.set_secret(f"{slug}-show-sources", str(show_sources).lower())
            if max_results is not None:
                loader.set_secret(f"{slug}-max-results", str(max_results))
            if top_searches_count is not None:
                loader.set_secret(f"{slug}-top-searches-count", str(top_searches_count))
            if enabled is not None:
                loader.set_secret(f"{slug}-enabled", str(enabled).lower())
            logger.info("team_config_updated", team=slug)
        except KeyVaultException:
            raise
        except Exception as e:
            logger.error("update_config_failed", team=slug, error=str(e))
            raise KeyVaultException(f"update_config({slug})")

    def invalidate_team_sessions(self, slug: str) -> None:
        """Force all team sessions to re-authenticate."""
        try:
            loader.set_secret(f"{slug}-session-version", str(uuid.uuid4()))
            logger.info("sessions_invalidated", team=slug)
        except KeyVaultException:
            raise
        except Exception as e:
            logger.error("invalidate_sessions_failed", team=slug, error=str(e))
            raise KeyVaultException(f"invalidate_sessions({slug})")

    def reindex_team(self, slug: str) -> dict:
        """Reindex all documents for a team. Returns results summary."""
        return self._reindex_team_internal(slug)

    def _reindex_team_internal(self, slug: str) -> dict:
        """Internal reindex — processes all blobs for a team."""
        config = loader.get_config()
        chunk_size = config["features"]["chunk_size"]
        chunk_overlap = config["features"]["chunk_overlap"]

        # Ensure index exists
        self._indexing.ensure_index_exists(slug)

        # Delete existing index data
        try:
            self._indexing.delete_index(slug)
            self._indexing.ensure_index_exists(slug)
        except Exception as e:
            logger.warning("reindex_clear_failed", team=slug, error=str(e))

        # List all blobs
        blobs = self._storage.list_blobs(slug)
        total = len(blobs)
        success = 0
        errors = []

        for blob_info in blobs:
            filename = blob_info["filename"]
            try:
                ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""

                # Download file
                file_bytes = self._storage.download_blob(slug, filename)

                # Extract text
                if self._documents.is_image_file(ext):
                    mime_map = {
                        ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                        ".png": "image/png", ".gif": "image/gif",
                        ".bmp": "image/bmp", ".tiff": "image/tiff",
                        ".svg": "image/svg+xml",
                    }
                    mime = mime_map.get(ext, "image/png")
                    text = self._vision.describe_image(file_bytes, filename, mime)
                elif self._documents.is_text_file(ext):
                    text = self._documents.extract_text(file_bytes, filename, ext)
                else:
                    continue

                if not text.strip():
                    continue

                # Chunk
                chunks = self._documents.chunk_text(text, chunk_size, chunk_overlap)

                # Embed
                embeddings = self._embedding.embed_chunks(
                    [c[:8000] for c in chunks])

                # Index
                docs = []
                for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                    docs.append({
                        "id": f"{slug}-{filename}-{i}",
                        "content": chunk,
                        "source": filename,
                        "chunk_index": i,
                        "team": slug,
                        "embedding": emb,
                    })
                self._indexing.upsert_chunks(slug, docs)

                # Update blob metadata
                try:
                    self._storage.update_blob_metadata(slug, filename, {
                        "index_status": "indexed",
                        "chunk_count": str(len(chunks)),
                    })
                except Exception:
                    pass

                success += 1

            except Exception as e:
                logger.error("reindex_file_failed", team=slug,
                             filename=filename, error=str(e))
                errors.append(f"{filename}: {str(e)}")
                try:
                    self._storage.update_blob_metadata(slug, filename, {
                        "index_status": "failed",
                    })
                except Exception:
                    pass

        logger.info("reindex_complete", team=slug, total=total,
                    success=success, errors=len(errors))
        return {
            "total_files": total,
            "success_count": success,
            "error_count": len(errors),
            "errors": errors,
        }
