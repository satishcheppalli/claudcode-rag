"""Azure AI Search indexing service for RAG document management."""

from __future__ import annotations

import structlog
from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
)
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import VectorizedQuery

from backend.exceptions import SearchServiceException

logger = structlog.get_logger(__name__)


class IndexingService:
    """Manages Azure AI Search indexes and document operations for RAG."""

    def __init__(self, endpoint: str, api_key: str, index_prefix: str) -> None:
        self.endpoint = endpoint
        self.api_key = api_key
        self.index_prefix = index_prefix
        self.credential = AzureKeyCredential(api_key)
        self.index_client = SearchIndexClient(
            endpoint=endpoint, credential=self.credential
        )

    def _index_name(self, team: str) -> str:
        return f"rag-index-{team}"

    def _get_search_client(self, team: str) -> SearchClient:
        return SearchClient(
            endpoint=self.endpoint,
            index_name=self._index_name(team),
            credential=self.credential,
        )

    def ensure_index_exists(self, team: str) -> None:
        """Create the search index for a team if it does not already exist.

        The index schema includes fields for content, source metadata,
        chunk ordering, team filtering, and a 1536-dimension embedding
        vector with HNSW search.
        """
        index_name = self._index_name(team)
        try:
            self.index_client.get_index(index_name)
            logger.info("index_already_exists", index=index_name, team=team)
            return
        except ResourceNotFoundError:
            logger.info("index_not_found_creating", index=index_name, team=team)
        except HttpResponseError as e:
            logger.error(
                "ensure_index_exists_check_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to check index existence for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "ensure_index_exists_check_failed_network",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to check index existence for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "ensure_index_exists_check_failed_unexpected",
                index=index_name,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to check index existence for team '{team}' — unexpected"
            ) from e

        try:
            fields = [
                SimpleField(
                    name="id",
                    type=SearchFieldDataType.String,
                    key=True,
                ),
                SearchableField(
                    name="content",
                    type=SearchFieldDataType.String,
                ),
                SimpleField(
                    name="source",
                    type=SearchFieldDataType.String,
                    filterable=True,
                ),
                SimpleField(
                    name="chunk_index",
                    type=SearchFieldDataType.Int32,
                    filterable=True,
                ),
                SimpleField(
                    name="team",
                    type=SearchFieldDataType.String,
                    filterable=True,
                ),
                SearchField(
                    name="embedding",
                    type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    vector_search_dimensions=1536,
                    vector_search_profile_name="default-profile",
                ),
            ]

            vector_search = VectorSearch(
                algorithms=[HnswAlgorithmConfiguration(name="default-hnsw")],
                profiles=[
                    VectorSearchProfile(
                        name="default-profile",
                        algorithm_configuration_name="default-hnsw",
                    )
                ],
            )

            index = SearchIndex(
                name=index_name,
                fields=fields,
                vector_search=vector_search,
            )

            self.index_client.create_index(index)
            logger.info("index_created", index=index_name, team=team)
        except ResourceNotFoundError as e:
            logger.error(
                "ensure_index_exists_create_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to create index for team '{team}'"
            ) from e
        except HttpResponseError as e:
            logger.error(
                "ensure_index_exists_create_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to create index for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "ensure_index_exists_create_failed_network",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to create index for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "ensure_index_exists_create_failed_unexpected",
                index=index_name,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to create index for team '{team}' — unexpected"
            ) from e

    def upsert_chunks(self, team: str, chunks: list[dict]) -> None:
        """Upsert document chunks into the team's search index.

        Each chunk dict must contain: id, content, source, chunk_index,
        team, and embedding.
        """
        index_name = self._index_name(team)
        try:
            client = self._get_search_client(team)
            client.merge_or_upload_documents(documents=chunks)
            logger.info(
                "chunks_upserted",
                index=index_name,
                team=team,
                count=len(chunks),
            )
        except ResourceNotFoundError as e:
            logger.error(
                "upsert_chunks_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to upsert chunks for team '{team}'"
            ) from e
        except HttpResponseError as e:
            logger.error(
                "upsert_chunks_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to upsert chunks for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "upsert_chunks_failed_network",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to upsert chunks for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "upsert_chunks_failed_unexpected",
                index=index_name,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to upsert chunks for team '{team}' — unexpected"
            ) from e

    def search(
        self,
        team: str,
        query: str,
        embedding: list[float],
        top: int = 5,
    ) -> list[dict]:
        """Perform hybrid search combining text and vector queries.

        Returns a list of dicts with content, source, and score.
        """
        index_name = self._index_name(team)
        try:
            client = self._get_search_client(team)
            results = client.search(
                search_text=query,
                vector_queries=[
                    VectorizedQuery(
                        vector=embedding,
                        k_nearest_neighbors=top,
                        fields="embedding",
                    )
                ],
                top=top,
                select=["content", "source"],
            )

            output: list[dict] = []
            for result in results:
                output.append(
                    {
                        "content": result["content"],
                        "source": result["source"],
                        "score": result["@search.score"],
                    }
                )

            logger.info(
                "search_completed",
                index=index_name,
                team=team,
                query_length=len(query),
                results_count=len(output),
            )
            return output
        except ResourceNotFoundError as e:
            logger.error(
                "search_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to search for team '{team}'"
            ) from e
        except HttpResponseError as e:
            logger.error(
                "search_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to search for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "search_failed_network",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to search for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "search_failed_unexpected",
                index=index_name,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to search for team '{team}' — unexpected"
            ) from e

    def delete_by_source(self, team: str, source: str) -> None:
        """Delete all documents matching a given source from the team's index."""
        index_name = self._index_name(team)
        try:
            client = self._get_search_client(team)

            # Find all document IDs matching the source filter
            results = client.search(
                search_text="*",
                filter=f"source eq '{source}'",
                select=["id"],
            )

            doc_ids = [{"id": result["id"]} for result in results]

            if doc_ids:
                client.delete_documents(documents=doc_ids)
                logger.info(
                    "documents_deleted_by_source",
                    index=index_name,
                    team=team,
                    source=source,
                    count=len(doc_ids),
                )
            else:
                logger.info(
                    "no_documents_found_for_source",
                    index=index_name,
                    team=team,
                    source=source,
                )
        except ResourceNotFoundError as e:
            logger.error(
                "delete_by_source_failed",
                index=index_name,
                source=source,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to delete documents by source for team '{team}'"
            ) from e
        except HttpResponseError as e:
            logger.error(
                "delete_by_source_failed",
                index=index_name,
                source=source,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to delete documents by source for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "delete_by_source_failed_network",
                index=index_name,
                source=source,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to delete documents by source for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "delete_by_source_failed_unexpected",
                index=index_name,
                source=source,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to delete documents by source for team '{team}' — unexpected"
            ) from e

    def delete_index(self, team: str) -> None:
        """Delete the entire search index for a team. Idempotent."""
        index_name = self._index_name(team)
        try:
            self.index_client.delete_index(index_name)
            logger.info("index_deleted", index=index_name, team=team)
        except ResourceNotFoundError:
            logger.info(
                "index_not_found_skipping_delete", index=index_name, team=team
            )
        except HttpResponseError as e:
            logger.error(
                "delete_index_failed",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to delete index for team '{team}'"
            ) from e
        except ServiceRequestError as e:
            logger.error(
                "delete_index_failed_network",
                index=index_name,
                error=str(e),
            )
            raise SearchServiceException(
                f"Failed to delete index for team '{team}' — network"
            ) from e
        except Exception as e:
            logger.error(
                "delete_index_failed_unexpected",
                index=index_name,
                error=str(e),
                exc_info=True,
            )
            raise SearchServiceException(
                f"Failed to delete index for team '{team}' — unexpected"
            ) from e
