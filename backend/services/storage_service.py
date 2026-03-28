from __future__ import annotations

from datetime import datetime, timezone

import structlog
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
)
from azure.storage.blob import BlobServiceClient, ContainerClient

from backend.exceptions import StorageServiceException

logger = structlog.get_logger(__name__)


class StorageService:
    """Wrapper around Azure Blob Storage that enforces team-level isolation
    and translates every SDK exception into a typed StorageServiceException."""

    def __init__(self, connection_string: str, container_name: str) -> None:
        try:
            self._blob_service_client: BlobServiceClient = (
                BlobServiceClient.from_connection_string(connection_string)
            )
            self._container_name = container_name
            self._container_client: ContainerClient = (
                self._blob_service_client.get_container_client(container_name)
            )
            if not self._container_client.exists():
                self._container_client.create_container()
                logger.info(
                    "container_created", container_name=container_name
                )
            else:
                logger.info(
                    "container_exists", container_name=container_name
                )
        except HttpResponseError as e:
            logger.error(
                "container_http_error",
                container_name=container_name,
                status=e.status_code,
                error=str(e),
            )
            raise StorageServiceException(
                f"Failed to initialise container '{container_name}'"
            )
        except ServiceRequestError as e:
            logger.error(
                "container_network_error",
                container_name=container_name,
                error=str(e),
            )
            raise StorageServiceException(
                f"Failed to initialise container '{container_name}' — network"
            )
        except Exception as e:
            logger.error(
                "container_unexpected",
                container_name=container_name,
                error=str(e),
                exc_info=True,
            )
            raise StorageServiceException(
                f"Failed to initialise container '{container_name}' — unexpected"
            )

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _blob_path(team: str, filename: str) -> str:
        return f"{team}/{filename}"

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def save_blob(
        self,
        team: str,
        filename: str,
        data: bytes,
        metadata: dict | None = None,
    ) -> None:
        """Upload *data* as a blob at ``{team}/{filename}``.

        The blob always carries ``uploaded_at`` and ``content_type`` in its
        metadata.  Extra entries supplied via *metadata* are merged in.
        """
        path = self._blob_path(team, filename)
        try:
            blob_metadata: dict[str, str] = {
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
                "content_type": (metadata or {}).get(
                    "content_type", "application/octet-stream"
                ),
            }
            if metadata:
                blob_metadata.update(
                    {k: str(v) for k, v in metadata.items()}
                )

            content_type = blob_metadata["content_type"]

            blob_client = self._container_client.get_blob_client(path)
            blob_client.upload_blob(
                data,
                overwrite=True,
                metadata=blob_metadata,
                content_settings=_content_settings(content_type),
            )
            logger.info("blob_saved", path=path, size=len(data))
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(f"save_blob: blob not found at '{path}'")
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(f"save_blob: HTTP error for '{path}'")
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(f"save_blob — network: '{path}'")
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(f"save_blob — unexpected: '{path}'")

    def delete_blob(self, team: str, filename: str) -> None:
        """Delete a single blob at ``{team}/{filename}``."""
        path = self._blob_path(team, filename)
        try:
            blob_client = self._container_client.get_blob_client(path)
            blob_client.delete_blob()
            logger.info("blob_deleted", path=path)
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(f"delete_blob: blob not found at '{path}'")
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(f"delete_blob: HTTP error for '{path}'")
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(f"delete_blob — network: '{path}'")
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(f"delete_blob — unexpected: '{path}'")

    def list_blobs(self, team: str) -> list[dict]:
        """Return metadata dicts for every blob under the *team/* prefix.

        Each dict contains: ``filename``, ``size``, ``uploaded_at``,
        ``content_type``, and ``metadata``.  Results are sorted by filename.
        """
        prefix = f"{team}/"
        try:
            blobs: list[dict] = []
            for blob_properties in self._container_client.list_blobs(
                name_starts_with=prefix, include=["metadata"]
            ):
                metadata = blob_properties.metadata or {}
                blobs.append(
                    {
                        "filename": blob_properties.name.removeprefix(prefix),
                        "size": blob_properties.size,
                        "uploaded_at": metadata.get(
                            "uploaded_at",
                            (
                                blob_properties.last_modified.isoformat()
                                if blob_properties.last_modified
                                else None
                            ),
                        ),
                        "content_type": metadata.get(
                            "content_type",
                            (
                                blob_properties.content_settings.content_type
                                if blob_properties.content_settings
                                else "application/octet-stream"
                            ),
                        ),
                        "metadata": metadata,
                    }
                )
            blobs.sort(key=lambda b: b["filename"])
            logger.info("blobs_listed", team=team, count=len(blobs))
            return blobs
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=prefix, error=str(e))
            raise StorageServiceException(
                f"list_blobs: not found for prefix '{prefix}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=prefix, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"list_blobs: HTTP error for prefix '{prefix}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=prefix, error=str(e))
            raise StorageServiceException(f"list_blobs — network: '{prefix}'")
        except Exception as e:
            logger.error(
                "blob_unexpected", path=prefix, error=str(e), exc_info=True
            )
            raise StorageServiceException(f"list_blobs — unexpected: '{prefix}'")

    def blob_exists(self, team: str, filename: str) -> bool:
        """Return ``True`` if a blob exists at ``{team}/{filename}``."""
        path = self._blob_path(team, filename)
        try:
            blob_client = self._container_client.get_blob_client(path)
            return blob_client.exists()
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(
                f"blob_exists: not found at '{path}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"blob_exists: HTTP error for '{path}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(f"blob_exists — network: '{path}'")
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(f"blob_exists — unexpected: '{path}'")

    def update_blob_metadata(
        self, team: str, filename: str, metadata: dict
    ) -> None:
        """Merge *metadata* into the existing metadata of the blob."""
        path = self._blob_path(team, filename)
        try:
            blob_client = self._container_client.get_blob_client(path)
            existing = blob_client.get_blob_properties().metadata or {}
            existing.update({k: str(v) for k, v in metadata.items()})
            blob_client.set_blob_metadata(existing)
            logger.info("blob_metadata_updated", path=path)
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(
                f"update_blob_metadata: not found at '{path}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"update_blob_metadata: HTTP error for '{path}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(
                f"update_blob_metadata — network: '{path}'"
            )
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(
                f"update_blob_metadata — unexpected: '{path}'"
            )

    def get_blob_metadata(self, team: str, filename: str) -> dict:
        """Return the metadata dict for the blob at ``{team}/{filename}``."""
        path = self._blob_path(team, filename)
        try:
            blob_client = self._container_client.get_blob_client(path)
            properties = blob_client.get_blob_properties()
            logger.info("blob_metadata_fetched", path=path)
            return dict(properties.metadata or {})
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(
                f"get_blob_metadata: not found at '{path}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"get_blob_metadata: HTTP error for '{path}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(
                f"get_blob_metadata — network: '{path}'"
            )
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(
                f"get_blob_metadata — unexpected: '{path}'"
            )

    def delete_prefix(self, team: str) -> int:
        """Delete every blob under the ``{team}/`` prefix.  Returns the count
        of blobs deleted."""
        prefix = f"{team}/"
        try:
            count = 0
            for blob_properties in self._container_client.list_blobs(
                name_starts_with=prefix
            ):
                self._container_client.delete_blob(blob_properties.name)
                count += 1
            logger.info("prefix_deleted", prefix=prefix, count=count)
            return count
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=prefix, error=str(e))
            raise StorageServiceException(
                f"delete_prefix: not found for '{prefix}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=prefix, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"delete_prefix: HTTP error for '{prefix}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=prefix, error=str(e))
            raise StorageServiceException(
                f"delete_prefix — network: '{prefix}'"
            )
        except Exception as e:
            logger.error(
                "blob_unexpected", path=prefix, error=str(e), exc_info=True
            )
            raise StorageServiceException(
                f"delete_prefix — unexpected: '{prefix}'"
            )

    def copy_prefix(self, old_team: str, new_team: str) -> int:
        """Copy every blob from ``{old_team}/`` to ``{new_team}/``.

        Returns the count of blobs copied.  Each blob retains its metadata.
        """
        old_prefix = f"{old_team}/"
        new_prefix = f"{new_team}/"
        try:
            count = 0
            for blob_properties in self._container_client.list_blobs(
                name_starts_with=old_prefix, include=["metadata"]
            ):
                relative_name = blob_properties.name.removeprefix(old_prefix)
                new_blob_name = f"{new_prefix}{relative_name}"

                source_client = self._container_client.get_blob_client(
                    blob_properties.name
                )
                dest_client = self._container_client.get_blob_client(
                    new_blob_name
                )

                # Download source content
                download_stream = source_client.download_blob()
                data = download_stream.readall()

                # Preserve metadata from source
                metadata = blob_properties.metadata or {}

                # Preserve content type
                content_type = "application/octet-stream"
                if blob_properties.content_settings:
                    content_type = (
                        blob_properties.content_settings.content_type
                        or content_type
                    )

                dest_client.upload_blob(
                    data,
                    overwrite=True,
                    metadata=metadata,
                    content_settings=_content_settings(content_type),
                )
                count += 1

            logger.info(
                "prefix_copied",
                old_prefix=old_prefix,
                new_prefix=new_prefix,
                count=count,
            )
            return count
        except ResourceNotFoundError as e:
            logger.error(
                "blob_op_not_found", path=old_prefix, error=str(e)
            )
            raise StorageServiceException(
                f"copy_prefix: not found for '{old_prefix}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error",
                path=old_prefix,
                status=e.status_code,
                error=str(e),
            )
            raise StorageServiceException(
                f"copy_prefix: HTTP error for '{old_prefix}'"
            )
        except ServiceRequestError as e:
            logger.error(
                "blob_network_error", path=old_prefix, error=str(e)
            )
            raise StorageServiceException(
                f"copy_prefix — network: '{old_prefix}'"
            )
        except Exception as e:
            logger.error(
                "blob_unexpected",
                path=old_prefix,
                error=str(e),
                exc_info=True,
            )
            raise StorageServiceException(
                f"copy_prefix — unexpected: '{old_prefix}'"
            )

    def download_blob(self, team: str, filename: str) -> bytes:
        """Download and return the raw bytes of the blob at
        ``{team}/{filename}``."""
        path = self._blob_path(team, filename)
        try:
            blob_client = self._container_client.get_blob_client(path)
            stream = blob_client.download_blob()
            data = stream.readall()
            logger.info("blob_downloaded", path=path, size=len(data))
            return data
        except ResourceNotFoundError as e:
            logger.error("blob_op_not_found", path=path, error=str(e))
            raise StorageServiceException(
                f"download_blob: not found at '{path}'"
            )
        except HttpResponseError as e:
            logger.error(
                "blob_http_error", path=path, status=e.status_code, error=str(e)
            )
            raise StorageServiceException(
                f"download_blob: HTTP error for '{path}'"
            )
        except ServiceRequestError as e:
            logger.error("blob_network_error", path=path, error=str(e))
            raise StorageServiceException(
                f"download_blob — network: '{path}'"
            )
        except Exception as e:
            logger.error(
                "blob_unexpected", path=path, error=str(e), exc_info=True
            )
            raise StorageServiceException(
                f"download_blob — unexpected: '{path}'"
            )


# ------------------------------------------------------------------
# Module-level helper
# ------------------------------------------------------------------

def _content_settings(content_type: str):
    """Build a ``ContentSettings`` object for the given MIME type."""
    from azure.storage.blob import ContentSettings

    return ContentSettings(content_type=content_type)
